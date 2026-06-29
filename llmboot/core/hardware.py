"""硬件检测模块。

负责识别 CPU、内存、GPU（NVIDIA / Apple Silicon）等信息，
为后续自动生成推理参数（n_gpu_layers / n_ctx / n_threads）提供依据。

实现要点：
- 使用 psutil 获取 CPU 物理核心数、内存容量；
- 通过 nvidia-smi 子进程获取 NVIDIA 显卡型号与显存（带 5 秒超时兜底）；
- 在 macOS 上识别 Apple Silicon 统一内存；
- 所有系统调用都有 try/except 兜底，保证在任何环境下都不崩溃，最坏返回纯 CPU 配置。
"""

from __future__ import annotations

import platform
import subprocess
from typing import Any

import psutil


def detect_hardware() -> dict:
    """检测本机硬件信息并返回扁平结构字典。

    Returns:
        dict: 包含以下字段：
            - cpu_physical_cores (int): 物理核数
            - cpu_logical_cores (int): 逻辑线程数
            - memory_gb (float): 内存大小（GB，保留1位小数）
            - gpu_type (str): "nvidia" / "apple" / "cpu"
            - gpu_name (str): GPU 型号，无则空串
            - vram_gb (float): 显存大小（GB），无 GPU 则 0
            - vram_total_bytes (int): 显存总字节数
            - vram_used_bytes (int): 已用显存字节数
    """
    result: dict[str, Any] = {
        "cpu_physical_cores": 0,
        "cpu_logical_cores": 0,
        "memory_gb": 0.0,
        "gpu_type": "cpu",
        "gpu_name": "",
        "vram_gb": 0.0,
        "vram_total_bytes": 0,
        "vram_used_bytes": 0,
    }

    # --- CPU 检测 ---
    try:
        physical = psutil.cpu_count(logical=False)
        logical = psutil.cpu_count(logical=True)
        result["cpu_physical_cores"] = int(physical) if physical else 0
        result["cpu_logical_cores"] = int(logical) if logical else 0
    except Exception:
        pass

    # --- 内存检测 ---
    try:
        mem_bytes = psutil.virtual_memory().total
        result["memory_gb"] = round(mem_bytes / (1024 ** 3), 1)
    except Exception:
        pass

    # --- Apple Silicon 检测（macOS arm64）---
    try:
        if platform.system() == "Darwin" and platform.machine() == "arm64":
            result["gpu_type"] = "apple"
            result["gpu_name"] = "Apple Silicon (统一内存架构)"
            # Apple Silicon 统一内存与 RAM 共享，用内存总量估算可用显存
            unified_bytes = psutil.virtual_memory().total
            result["vram_total_bytes"] = int(unified_bytes)
            result["vram_gb"] = round(unified_bytes / (1024 ** 3), 1)
            try:
                result["vram_used_bytes"] = int(psutil.virtual_memory().used)
            except Exception:
                result["vram_used_bytes"] = 0
            return result
    except Exception:
        pass

    # --- NVIDIA GPU 检测 ---
    nvidia = _detect_nvidia()
    if nvidia is not None:
        result["gpu_type"] = "nvidia"
        result["gpu_name"] = nvidia["name"]
        result["vram_gb"] = nvidia["vram_gb"]
        result["vram_total_bytes"] = nvidia["vram_total_bytes"]
        result["vram_used_bytes"] = nvidia["vram_used_bytes"]

    return result


def _detect_nvidia() -> dict | None:
    """通过 nvidia-smi 命令行检测 NVIDIA GPU 信息。

    使用 subprocess 调用 nvidia-smi，带 5 秒超时，避免卡死。
    仅取第一张卡的信息（多卡场景后续扩展）。

    Returns:
        dict | None: 成功返回 {"name", "vram_gb", "vram_total_bytes",
        "vram_used_bytes"}；失败或无 NVIDIA GPU 返回 None。
    """
    cmd = [
        "nvidia-smi",
        "--query-gpu=name,memory.total,memory.used",
        "--format=csv,noheader,nounits",
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
            encoding="utf-8",
            errors="replace",
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return None
    except Exception:
        return None

    if proc.returncode != 0:
        return None

    output = proc.stdout.strip()
    if not output:
        return None

    # 取第一张卡
    first_line = output.splitlines()[0].strip()
    parts = [p.strip() for p in first_line.split(",")]
    if len(parts) < 3:
        return None

    try:
        name = parts[0]
        vram_total_mb = float(parts[1])
        vram_used_mb = float(parts[2])
    except (ValueError, IndexError):
        return None

    return {
        "name": name,
        "vram_gb": round(vram_total_mb / 1024, 1),
        "vram_total_bytes": int(vram_total_mb * 1024 * 1024),
        "vram_used_bytes": int(vram_used_mb * 1024 * 1024),
    }


def get_recommended_config(hw: dict) -> dict:
    """根据硬件信息返回推荐推理配置。

    Args:
        hw: detect_hardware() 返回的硬件字典。

    Returns:
        dict: 包含 n_gpu_layers / n_ctx / n_threads / f16_kv /
              recommended_quant / performance_hint 字段。
    """
    gpu_type = hw.get("gpu_type", "cpu")
    vram_gb = float(hw.get("vram_gb", 0.0) or 0.0)
    cpu_physical_cores = int(hw.get("cpu_physical_cores", 0) or 0)

    # GPU 卸载层数：nvidia/apple 全卸载(-1)，cpu 不卸载(0)
    if gpu_type in ("nvidia", "apple"):
        n_gpu_layers = -1
    else:
        n_gpu_layers = 0

    # 上下文长度：按显存档位
    if vram_gb >= 8:
        n_ctx = 8192
    elif vram_gb >= 4:
        n_ctx = 4096
    else:
        n_ctx = 2048

    # 线程数取物理核数（兜底 4）
    n_threads = cpu_physical_cores if cpu_physical_cores > 0 else 4

    # f16_kv：有 GPU 时启用
    f16_kv = gpu_type != "cpu"

    # 性能预期提示
    if vram_gb >= 8:
        performance_hint = "流畅运行 7B 级别模型"
    elif vram_gb >= 4:
        performance_hint = "可运行 7B 量化模型"
    else:
        performance_hint = "仅 CPU 推理，速度较慢"

    return {
        "n_gpu_layers": n_gpu_layers,
        "n_ctx": n_ctx,
        "n_threads": n_threads,
        "f16_kv": f16_kv,
        "recommended_quant": "q4_k_m",
        "performance_hint": performance_hint,
    }


def get_recommended_models(hw: dict) -> list[dict]:
    """根据显存能力返回推荐模型列表。

    Args:
        hw: detect_hardware() 返回的硬件字典。

    Returns:
        list[dict]: 模型列表，每个元素为
        {"name": str, "status": "流畅运行" | "勉强运行"}。
    """
    vram_gb = float(hw.get("vram_gb", 0.0) or 0.0)

    if vram_gb >= 12:
        return [
            {"name": "qwen2.5-7b-instruct:q4_k_m", "status": "流畅运行"},
            {"name": "qwen2.5-14b-instruct:q4_k_m", "status": "流畅运行"},
            {"name": "deepseek-v2-lite:q4_k_m", "status": "流畅运行"},
        ]
    if vram_gb >= 8:
        return [
            {"name": "qwen2.5-7b-instruct:q4_k_m", "status": "流畅运行"},
            {"name": "deepseek-v2-lite:q4_k_m", "status": "流畅运行"},
            {"name": "qwen2.5-14b-instruct:q4_k_m", "status": "勉强运行"},
        ]
    if vram_gb >= 4:
        return [
            {"name": "qwen2.5-7b-instruct:q4_k_m", "status": "勉强运行"},
            {"name": "qwen2.5-3b-instruct:q4_k_m", "status": "流畅运行"},
        ]
    return [
        {"name": "qwen2.5-3b-instruct:q4_k_m", "status": "勉强运行"},
        {"name": "qwen2.5-1.5b-instruct:q4_k_m", "status": "流畅运行"},
    ]


__all__ = [
    "detect_hardware",
    "get_recommended_config",
    "get_recommended_models",
]
