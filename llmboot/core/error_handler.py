"""llmboot 统一错误处理工具。

提供三个核心能力：

1. :data:`ERROR_TEMPLATES` / 一组工厂函数：构造标准场景的错误消息与
   恢复建议（message + hint），保证 CLI 输出文案一致；
2. :func:`format_error`：把任意异常（自定义 ``LlmbotError`` 或第三方异常）
   格式化为友好的中文提示字符串；
3. :func:`handle_cli_error`：CLI 层统一兜底，打印提示并以 ``exit(1)`` 退出；
4. :func:`check_port_available`：通过 socket 绑定检测端口是否被占用。

设计原则：
    - 所有提示为中文，且 actionable（给出具体可执行命令）；
    - 不在异常转译时丢失原始异常链（``raise ... from err``）；
    - import 异常类使用 try/except 防循环依赖。
"""

from __future__ import annotations

import socket
from typing import Callable

# ---------------------------------------------------------------------------
# 延迟 / 容错导入异常类
# ---------------------------------------------------------------------------
# 异常类位于 llmboot.core.exceptions，本模块与之无循环依赖风险，
# 但仍用 try/except 兜底，避免在打包 / 部分安装场景下 import 失败影响整体可用。

try:
    from llmboot.core.exceptions import (
        ConfigValidationError,
        DownloadError,
        EngineNotAvailableError,
        GpuDriverError,
        InsufficientVramError,
        LlmbotError,
        ModelNotFoundError,
        PortInUseError,
    )
except ImportError:  # pragma: no cover - 极端兜底
    LlmbotError = Exception  # type: ignore[assignment, misc]
    ModelNotFoundError = EngineNotAvailableError = InsufficientVramError = (
        PortInUseError
    ) = DownloadError = ConfigValidationError = GpuDriverError = Exception  # type: ignore[assignment, misc]


# ---------------------------------------------------------------------------
# 错误消息模板（工厂函数）
# ---------------------------------------------------------------------------
# 每个函数返回一个对应的 LlmbotError 子类实例，调用方直接 raise。
# 这样可以集中维护文案，避免散落在各模块。

def model_not_found_error(model_name: str, quant: str = "") -> ModelNotFoundError:
    """构造"模型未下载"异常。

    Args:
        model_name: 模型名，如 ``qwen2.5-7b-instruct``。
        quant: 量化档位（可选），如 ``q4_k_m``；用于拼出完整可执行命令。
    """
    spec = f"{model_name}:{quant}" if quant else model_name
    message = f"模型 {model_name} 尚未下载"
    hint = f"请先运行：llmboot download {spec}"
    return ModelNotFoundError(message, hint=hint)


def engine_not_available_error() -> EngineNotAvailableError:
    """构造"推理引擎未安装"异常。"""
    message = "推理引擎 llama-cpp-python 未安装"
    hint = (
        "CPU 安装：pip install llama-cpp-python\n"
        "NVIDIA GPU 加速安装参考："
        "https://github.com/abetlen/llama-cpp-python#installation-with-hardware-acceleration"
    )
    return EngineNotAvailableError(message, hint=hint)


def insufficient_vram_error(
    required_gb: float = 0.0,
    available_gb: float = 0.0,
) -> InsufficientVramError:
    """构造"显存不足"异常。

    Args:
        required_gb: 模型大致显存需求（GB），未知时传 0。
        available_gb: 当前可用显存（GB），未知时传 0。
    """
    if required_gb > 0 and available_gb > 0:
        message = (
            f"显存不足以加载该模型"
            f"（需要约 {required_gb:.1f}GB，当前可用 {available_gb:.1f}GB）"
        )
    elif required_gb > 0:
        message = f"显存不足以加载该模型（需要约 {required_gb:.1f}GB）"
    else:
        message = "显存不足以加载该模型"
    hint = (
        "建议：\n"
        "  1) 换用更小量化档位（q4_k_m → q3_k_m）\n"
        "  2) 换用更小模型\n"
        "  3) 减小 --ctx 上下文长度"
    )
    return InsufficientVramError(message, hint=hint)


def port_in_use_error(port: int, model: str = "", alt_port: int = 0) -> PortInUseError:
    """构造"端口被占用"异常。

    Args:
        port: 被占用的端口。
        model: 模型名（用于拼建议命令）。
        alt_port: 建议的备用端口；为 0 时自动给出 port+1。
    """
    suggest = alt_port if alt_port else port + 1
    model_part = f"{model} " if model else ""
    message = f"端口 {port} 已被占用"
    hint = (
        f"请换用其他端口：llmboot run {model_part}--port {suggest}\n"
        "或停止占用进程后重试"
    )
    return PortInUseError(message, hint=hint)


def download_error(model_spec: str, reason: str = "") -> DownloadError:
    """构造"下载中断 / 失败"异常。

    Args:
        model_spec: 模型标识，如 ``qwen2.5-7b-instruct:q4_k_m``。
        reason: 失败原因（已格式化的人类可读字符串）。
    """
    reason_part = f"：{reason}" if reason else ""
    message = f"模型下载中断{reason_part}"
    hint = f"已保存部分文件，重新运行 llmboot download {model_spec} 可断点续传"
    return DownloadError(message, hint=hint)


def config_validation_error(detail: str = "") -> ConfigValidationError:
    """构造"配置非法"异常。

    Args:
        detail: 字段级错误详情（多行字符串），可空。
    """
    detail_part = f"\n{detail}" if detail else ""
    message = f"配置文件校验失败{detail_part}"
    hint = (
        "运行 llmboot config validate 查看详细错误，"
        "或 llmboot config init 重置默认配置"
    )
    return ConfigValidationError(message, hint=hint)


def gpu_driver_error(detail: str = "") -> GpuDriverError:
    """构造"GPU 驱动异常"异常。

    Args:
        detail: 附加详情（如 nvidia-smi 输出片段），可空。
    """
    detail_part = f"\n{detail}" if detail else ""
    message = f"NVIDIA GPU 驱动异常或 nvidia-smi 不可用{detail_part}"
    hint = "请检查显卡驱动是否正常安装，或访问 NVIDIA 官网下载最新驱动"
    return GpuDriverError(message, hint=hint)


# 错误消息模板字典：键为场景名，值为对应工厂函数。
# 便于在文档 / 测试中按名引用，也方便后续扩展。
ERROR_TEMPLATES: dict[str, Callable[..., LlmbotError]] = {
    "model_not_found": model_not_found_error,
    "engine_not_available": engine_not_available_error,
    "insufficient_vram": insufficient_vram_error,
    "port_in_use": port_in_use_error,
    "download": download_error,
    "config_validation": config_validation_error,
    "gpu_driver": gpu_driver_error,
}


# ---------------------------------------------------------------------------
# 异常格式化
# ---------------------------------------------------------------------------

def format_error(err: Exception) -> str:
    """把任意异常格式化为友好的中文提示字符串。

    规则（按优先级）：
        1. ``LlmbotError`` 子类：直接使用 ``message`` / ``hint``；
        2. ``FileNotFoundError`` 且路径含 ``.gguf``：转译为"模型未下载"；
        3. ``ImportError`` 且消息含 ``llama_cpp`` / ``llama-cpp-python``：
           转译为"引擎未安装"；
        4. ``OSError`` 且 errno 为端口占用（POSIX EADDRINUSE=48 / 98，
           Windows WSAEADDRINUSE=10048）：转译为"端口占用"；
        5. ``httpx.ConnectError`` / ``httpx.TimeoutException`` / ``httpx.HTTPError``：
           转译为"网络异常 / 下载失败"；
        6. 其它：返回"✗ 发生未知错误：{err}"。
    """
    # 1. 自定义异常：直接用 message/hint
    #    注意：ImportError 兜底场景下 LlmbotError 被替换为 Exception，
    #    此时 isinstance 恒真，但 getattr 仍能安全取到 message/hint 字段。
    if isinstance(err, LlmbotError):
        msg = getattr(err, "message", str(err))
        hint = getattr(err, "hint", "") or ""
        if hint:
            return f"✗ {msg}\n💡 {hint}"
        return f"✗ {msg}"

    # 2. gguf 文件不存在 -> 模型未下载
    if isinstance(err, FileNotFoundError):
        path_str = str(err)
        if ".gguf" in path_str.lower():
            # 尝试从路径推断模型名：取文件名 stem，去掉 __<quant>
            import os
            base = os.path.basename(path_str)
            name = base.replace(".gguf", "")
            if "__" in name:
                name = name.split("__", 1)[0]
            spec = name or "模型"
            ne = model_not_found_error(spec)
            return f"✗ {ne.message}\n💡 {ne.hint}"

    # 3. llama-cpp-python 未安装 -> 引擎未安装
    if isinstance(err, ImportError):
        msg_lower = str(err).lower()
        if "llama" in msg_lower:
            ne = engine_not_available_error()
            return f"✗ {ne.message}\n💡 {ne.hint}"

    # 4. 端口占用（errno 检测）
    if isinstance(err, OSError):
        # POSIX EADDRINUSE 通常是 98 (Linux) / 48 (macOS)；
        # Windows 上 socket 绑定冲突会抛 OSError，errno 通常为 10048 (WSAEADDRINUSE)
        errno = getattr(err, "errno", None)
        win_error = getattr(err, "winerror", None)
        if errno in (48, 98, 10048) or win_error == 10048:
            # 端口号未知时给出通用文案
            return "✗ 端口已被占用\n💡 请换用其他端口，或停止占用进程后重试"

    # 5. httpx 网络异常 -> 下载失败
    try:
        import httpx as _httpx_mod
        if isinstance(err, (_httpx_mod.ConnectError, _httpx_mod.TimeoutException)):
            return (
                f"✗ 模型下载中断：网络异常：{err}\n"
                "💡 请检查网络连接后重试；下载支持断点续传"
            )
        if isinstance(err, _httpx_mod.HTTPError):
            return (
                f"✗ 模型下载中断：HTTP 错误：{err}\n"
                "💡 请检查网络连接后重试；下载支持断点续传"
            )
    except ImportError:  # pragma: no cover - httpx 为硬依赖，缺失时跳过
        pass

    # 6. 其它未知错误
    return f"✗ 发生未知错误：{err}"


# ---------------------------------------------------------------------------
# CLI 层兜底处理
# ---------------------------------------------------------------------------

def handle_cli_error(err: Exception) -> None:
    """CLI 层统一错误处理：打印友好提示并以 ``exit(1)`` 退出。

    在 CLI 命令的 ``try/except`` 中调用，避免 traceback 直接暴露给用户。

    注意：:func:`format_error` 返回的字符串已带 ``✗`` / ``💡`` 前缀，
    这里直接通过 console 输出，不再调用 :func:`print_error`（避免重复前缀）。

    Args:
        err: 捕获到的任意异常。
    """
    import typer

    from llmboot.utils.console import get_console

    msg = format_error(err)
    # 第一行（✗ 开头）用红色，后续行（💡 等）用默认色；
    # 简单起见整体以红色渲染首行，其余原样输出。
    console = get_console()
    # 按 newline 分割，首行用红色加粗前缀样式，其余行原样打印
    lines = msg.split("\n")
    if lines:
        console.print(f"[bold red]{lines[0]}[/bold red]")
        for ln in lines[1:]:
            console.print(ln)
    raise typer.Exit(1)


# ---------------------------------------------------------------------------
# 端口占用检测
# ---------------------------------------------------------------------------

def check_port_available(port: int, host: str = "127.0.0.1") -> bool:
    """检测端口是否可用（未被占用）。

    通过尝试 socket 绑定 ``host:port`` 判断：能绑定则可用，否则被占用。
    绑定后立即释放，设置 ``SO_REUSEADDR`` 避免影响后续真实服务。

    Args:
        port: 待检测端口。
        host: 绑定地址，默认 ``127.0.0.1``。

    Returns:
        端口可用返回 ``True``，被占用返回 ``False``。
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind((host, port))
        return True
    except OSError:
        return False
    finally:
        sock.close()


__all__ = [
    "ERROR_TEMPLATES",
    "model_not_found_error",
    "engine_not_available_error",
    "insufficient_vram_error",
    "port_in_use_error",
    "download_error",
    "config_validation_error",
    "gpu_driver_error",
    "format_error",
    "handle_cli_error",
    "check_port_available",
]
