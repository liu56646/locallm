"""推理引擎模块。

封装 llama-cpp-python 等推理后端，对外提供统一的加载、推理、流式输出接口，
并根据硬件配置自动选择最优后端与参数。

设计要点：
- 顶层 try-import llama-cpp-python，未安装时降级为占位状态，不阻塞模块加载；
- :func:`is_engine_available` 暴露可用状态，供 CLI / API 层做优雅降级；
- :class:`InferenceEngine` 在不可用时抛出含中文安装提示的 ``RuntimeError``；
- chat / stream 接口返回 OpenAI 兼容格式 dict，屏蔽 llama-cpp-python 版本差异。
"""

from __future__ import annotations

import gc
import time
import uuid
from pathlib import Path
from typing import Any, Iterator

# ---------------------------------------------------------------------------
# 延迟 / 容错导入 llama-cpp-python
# ---------------------------------------------------------------------------
#
# llama-cpp-python 是原生扩展，可能未安装或编译失败。这里在顶层 try-import，
# 失败时仅把可用性标记为 False，绝不抛异常，保证 engine 模块本身始终可加载。
# 真正的 Llama 类引用延迟到 __init__ 中再取，避免在不可用时引用到 None。

_LAMA_CPP_MODULE: Any = None
_LLAMA_AVAILABLE: bool = False

try:  # noqa: SIM105 - 故意用 try/except import 而非 importlib
    import llama_cpp as _LAMA_CPP_MODULE  # type: ignore
    # 部分安装可能 import 成功但 Llama 类缺失，做一次属性校验更稳妥
    if hasattr(_LAMA_CPP_MODULE, "Llama"):
        _LLAMA_AVAILABLE = True
    else:
        _LAMA_CPP_MODULE = None
        _LLAMA_AVAILABLE = False
except ImportError:
    _LAMA_CPP_MODULE = None
    _LLAMA_AVAILABLE = False


# ---------------------------------------------------------------------------
# 统一异常类（容错导入，避免循环依赖）
# ---------------------------------------------------------------------------
try:
    from llmboot.core.exceptions import (
        EngineNotAvailableError,
        InsufficientVramError,
        ModelNotFoundError,
    )
except ImportError:  # pragma: no cover - 极端兜底
    class EngineNotAvailableError(RuntimeError):  # type: ignore[no-redef]
        pass

    class InsufficientVramError(RuntimeError):  # type: ignore[no-redef]
        pass

    class ModelNotFoundError(FileNotFoundError):  # type: ignore[no-redef]
        pass


# ---------------------------------------------------------------------------
# 安装提示文案（中英文混合，包含 CPU 与 CUDA 两种路径）
# ---------------------------------------------------------------------------

_INSTALL_HINT_CPU = "pip install llama-cpp-python"

_INSTALL_HINT_CUDA = (
    "如需 NVIDIA GPU 加速，使用 CUDA 预编译 wheel 安装：\n"
    "    pip install llama-cpp-python "
    "--extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cu121\n"
    "或从源码编译：\n"
    '    set CMAKE_ARGS=-DGGML_CUDA=on\n'
    "    pip install llama-cpp-python --upgrade --force-reinstall "
    "--no-cache-dir\n"
    "CUDA 加速安装文档：https://github.com/abetlen/llama-cpp-python"
    "#installation-with-hardware-acceleration"
)


def _build_unavailable_error() -> EngineNotAvailableError:
    """构造 llama-cpp-python 不可用时的异常，包含中文安装提示。

    返回类型为 :class:`EngineNotAvailableError`（``LlmbotError`` 子类），
    便于 CLI 层统一格式化。保留旧调用方（捕获 RuntimeError）的兼容性，
    因为 ``EngineNotAvailableError`` 同时也是 ``RuntimeError`` 子类。
    """
    message = "推理引擎 llama-cpp-python 未安装"
    hint = (
        f"CPU 安装：{_INSTALL_HINT_CPU}\n"
        "NVIDIA GPU 加速安装参考："
        "https://github.com/abetlen/llama-cpp-python#installation-with-hardware-acceleration"
    )
    return EngineNotAvailableError(message, hint=hint)


# ---------------------------------------------------------------------------
# 公开 API
# ---------------------------------------------------------------------------

def is_engine_available() -> bool:
    """返回 llama-cpp-python 推理后端是否可用。"""
    return _LLAMA_AVAILABLE


def select_backend() -> dict:
    """检测硬件并返回推荐的后端信息。

    Returns:
        dict: 包含 ``backend`` / ``n_gpu_layers`` / ``hint`` 三个字段。
        - ``backend``: "cuda" / "metal" / "cpu"
        - ``n_gpu_layers``: 推荐的 GPU 卸载层数，-1 表示全量卸载，0 表示不卸载
        - ``hint``: 中文说明
    """
    from llmboot.core.hardware import detect_hardware

    hw = detect_hardware()
    if hw["gpu_type"] == "nvidia":
        return {
            "backend": "cuda",
            "n_gpu_layers": -1,
            "hint": "NVIDIA GPU 检测到，建议全量 GPU 卸载",
        }
    elif hw["gpu_type"] == "apple":
        return {
            "backend": "metal",
            "n_gpu_layers": -1,
            "hint": "Apple Silicon，使用 Metal 加速",
        }
    else:
        return {
            "backend": "cpu",
            "n_gpu_layers": 0,
            "hint": "无 GPU，纯 CPU 推理",
        }


# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------

def _infer_model_name(model_path: str) -> str:
    """从模型文件路径推断模型展示名。

    规则：取文件名，去掉 ``.gguf`` 后缀，再去掉 ``__<quant>`` 量化后缀。
    例如 ``qwen2.5-7b-instruct__q4_k_m.gguf`` -> ``qwen2.5-7b-instruct``。
    """
    stem = Path(model_path).stem  # 已去掉 .gguf
    if "__" in stem:
        stem = stem.split("__", 1)[0]
    return stem


def _coerce_content_to_str(content: Any) -> str:
    """把 llama-cpp-python 不同版本的 message.content 归一为字符串。

    新版可能返回 ``[{"type":"text","text":"..."}]`` 列表结构，
    旧版直接返回字符串。这里统一拍平为纯文本。
    """
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                # 常见键：text / content
                text = item.get("text") or item.get("content") or ""
                if text:
                    parts.append(str(text))
            else:
                parts.append(str(item))
        return "".join(parts)
    # 其它类型兜底转字符串
    return str(content)


def _new_completion_id() -> str:
    """生成 OpenAI 风格的 completion id。"""
    return f"chatcmpl-{uuid.uuid4().hex[:8]}"


# ---------------------------------------------------------------------------
# InferenceEngine
# ---------------------------------------------------------------------------

class InferenceEngine:
    """封装 llama-cpp-python ``Llama`` 实例，提供统一推理接口。

    生命周期：
        eng = InferenceEngine(config)   # 加载模型
        eng.chat_completion(messages)   # 同步推理
        eng.chat_stream(messages)       # 流式推理
        eng.unload()                    # 释放资源

    所有接口返回 OpenAI 兼容格式 dict，便于上层 API 直接透传。
    """

    def __init__(self, config: dict) -> None:
        """根据 config 创建底层 Llama 实例。

        Args:
            config: :func:`llmboot.core.config.generate_config` 的输出，
                必须包含 ``model_path / n_ctx / n_gpu_layers / n_threads /
                f16_kv`` 字段。

        Raises:
            EngineNotAvailableError: llama-cpp-python 未安装。
            ModelNotFoundError: ``model_path`` 为空或指向的文件不存在。
            InsufficientVramError: 加载模型时显存不足。
            RuntimeError: 其它加载失败。
        """
        if not _LLAMA_AVAILABLE:
            # 不可用时直接抛出含安装提示的 EngineNotAvailableError，绝不静默
            raise _build_unavailable_error()

        config = config or {}
        model_path = config.get("model_path")

        if not model_path:
            # 推断模型名（config 中可能带 model_name / name），用于 hint
            hint_name = (
                config.get("model_name")
                or config.get("name")
                or "模型"
            )
            raise ModelNotFoundError(
                f"模型 {hint_name} 尚未下载",
                hint=f"请先运行：llmboot download {hint_name}",
            )
        model_path_str = str(model_path)
        if not Path(model_path_str).is_file():
            # 文件不存在：抛 ModelNotFoundError，给出可执行下载命令
            hint_name = (
                config.get("model_name")
                or config.get("name")
                or _infer_model_name(model_path_str)
            )
            raise ModelNotFoundError(
                f"模型 {hint_name} 尚未下载",
                hint=(
                    f"请先运行：llmboot download {hint_name}\n"
                    "或将 .gguf 文件放入 ~/.llmboot/models/ 目录"
                ),
            )

        # 延迟从模块对象上取 Llama 类，避免在模块顶层引用
        LlamaCls = getattr(_LAMA_CPP_MODULE, "Llama")

        try:
            self._llm = LlamaCls(
                model_path=model_path_str,
                n_ctx=int(config.get("n_ctx", 4096)),
                n_gpu_layers=int(config.get("n_gpu_layers", 0)),
                n_threads=int(config.get("n_threads", 4)),
                f16_kv=bool(config.get("f16_kv", False)),
                verbose=False,  # 静默 llama.cpp 内部日志
            )
        except Exception as e:  # noqa: BLE001 - 加载失败统一包装为可读异常
            err_msg = str(e).lower()
            # 显存不足 / CUDA OOM：转译为 InsufficientVramError
            if (
                "out of memory" in err_msg
                or "cuda error" in err_msg
                or "outofmemory" in err_msg
                or "mem alloc failed" in err_msg
            ):
                raise InsufficientVramError(
                    "显存不足以加载该模型",
                    hint=(
                        "建议：\n"
                        "  1) 换用更小量化档位（q4_k_m → q3_k_m）\n"
                        "  2) 换用更小模型\n"
                        "  3) 减小 --ctx 上下文长度"
                    ),
                ) from e
            # 其它加载失败：保留 RuntimeError 包装
            raise RuntimeError(f"加载模型失败：{model_path_str}（{e}）") from e

        # 模型展示名：config 显式指定 > 从路径推断
        self.model_name: str = (
            config.get("model_name")
            or config.get("name")
            or _infer_model_name(model_path_str)
        )
        self._model_path: str = model_path_str

    # ------------------------------------------------------------------
    # 同步推理
    # ------------------------------------------------------------------

    def chat_completion(
        self,
        messages: list[dict],
        max_tokens: int = 512,
        temperature: float = 0.7,
        top_p: float = 0.9,
    ) -> dict:
        """同步推理，返回 OpenAI 兼容的 chat.completion 响应。

        Args:
            messages: OpenAI 风格消息列表，
                ``[{"role":"user","content":"..."}, ...]``。
            max_tokens: 最大生成 token 数。
            temperature: 采样温度。
            top_p: nucleus sampling 概率阈值。

        Returns:
            OpenAI 兼容格式 dict，结构见模块文档。
        """
        if self._llm is None:
            raise RuntimeError("模型已卸载，请重新创建 InferenceEngine 实例。")

        raw = self._llm.create_chat_completion(
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
            top_p=top_p,
            stream=False,
        )

        # llama-cpp-python 返回结构已接近 OpenAI 格式，做字段对齐 / 兜底
        completion_id = _new_completion_id()
        created = int(time.time())

        choices = raw.get("choices") or []
        if choices:
            ch0 = choices[0]
            msg = ch0.get("message") or {}
            content = _coerce_content_to_str(msg.get("content"))
            finish_reason = ch0.get("finish_reason") or "stop"
            aligned_choice = {
                "index": int(ch0.get("index", 0)),
                "message": {
                    "role": msg.get("role", "assistant"),
                    "content": content,
                },
                "finish_reason": finish_reason,
            }
        else:
            aligned_choice = {
                "index": 0,
                "message": {"role": "assistant", "content": ""},
                "finish_reason": "stop",
            }

        usage = raw.get("usage") or {}
        prompt_tokens = int(usage.get("prompt_tokens", 0))
        completion_tokens = int(usage.get("completion_tokens", 0))

        return {
            "id": completion_id,
            "object": "chat.completion",
            "created": created,
            "model": self.model_name,
            "choices": [aligned_choice],
            "usage": {
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": prompt_tokens + completion_tokens,
            },
        }

    # ------------------------------------------------------------------
    # 流式推理
    # ------------------------------------------------------------------

    def chat_stream(
        self,
        messages: list[dict],
        max_tokens: int = 512,
        temperature: float = 0.7,
        top_p: float = 0.9,
    ) -> Iterator[dict]:
        """流式推理生成器，yield OpenAI 兼容的 chat.completion.chunk。

        Args:
            messages: OpenAI 风格消息列表。
            max_tokens: 最大生成 token 数。
            temperature: 采样温度。
            top_p: nucleus sampling 概率阈值。

        Yields:
            OpenAI 兼容的 chunk dict。最后一个 chunk 的 ``delta`` 为空、
            ``finish_reason`` 为 ``"stop"``。
        """
        if self._llm is None:
            raise RuntimeError("模型已卸载，请重新创建 InferenceEngine 实例。")

        completion_id = _new_completion_id()
        created = int(time.time())

        stream = self._llm.create_chat_completion(
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
            top_p=top_p,
            stream=True,
        )

        for raw_chunk in stream:
            choices = raw_chunk.get("choices") or []
            if not choices:
                # 异常 chunk，跳过
                continue
            ch0 = choices[0]
            delta = ch0.get("delta") or {}
            # delta.content 同样可能是 list，归一为字符串
            if "content" in delta and delta["content"] is not None:
                delta = dict(delta)  # 浅拷贝，避免污染原对象
                delta["content"] = _coerce_content_to_str(delta["content"])
            finish_reason = ch0.get("finish_reason")  # 中间 chunk 通常为 None

            yield {
                "id": completion_id,
                "object": "chat.completion.chunk",
                "created": created,
                "model": self.model_name,
                "choices": [
                    {
                        "index": int(ch0.get("index", 0)),
                        "delta": delta,
                        "finish_reason": finish_reason,
                    }
                ],
            }

        # 流式协议要求：最后再发一个空 delta + finish_reason="stop" 的终止 chunk
        yield {
            "id": completion_id,
            "object": "chat.completion.chunk",
            "created": created,
            "model": self.model_name,
            "choices": [
                {
                    "index": 0,
                    "delta": {},
                    "finish_reason": "stop",
                }
            ],
        }

    # ------------------------------------------------------------------
    # 资源管理
    # ------------------------------------------------------------------

    def unload(self) -> None:
        """释放模型资源。

        删除对底层 ``Llama`` 实例的引用并触发 gc，显存 / 内存随 llama.cpp
        内部析构释放。
        """
        self._llm = None
        gc.collect()

    def metrics(self) -> dict:
        """返回性能 / 状态指标（简单实现）。"""
        return {
            "model": self.model_name,
            "model_path": self._model_path,
            "loaded": self._llm is not None,
        }


__all__ = [
    "is_engine_available",
    "select_backend",
    "InferenceEngine",
]
