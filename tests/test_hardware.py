"""硬件检测模块测试。

测试 ``llmboot.core.hardware`` 中的 ``detect_hardware`` /
``get_recommended_config`` / ``get_recommended_models`` 函数。
"""

from __future__ import annotations

from llmboot.core.hardware import (
    detect_hardware,
    get_recommended_config,
    get_recommended_models,
)


# ---------------------------------------------------------------------------
# detect_hardware
# ---------------------------------------------------------------------------

def test_detect_hardware_returns_required_fields():
    """detect_hardware() 返回的 dict 应包含所有必需字段。"""
    hw = detect_hardware()
    required_fields = [
        "cpu_physical_cores",
        "cpu_logical_cores",
        "memory_gb",
        "gpu_type",
        "gpu_name",
        "vram_gb",
        "vram_total_bytes",
        "vram_used_bytes",
    ]
    for field in required_fields:
        assert field in hw, f"硬件字典缺少必需字段：{field}"


def test_detect_hardware_no_crash():
    """detect_hardware() 在任何环境下都不应崩溃，返回值必须是 dict。"""
    hw = detect_hardware()
    assert isinstance(hw, dict), "detect_hardware 返回值必须是 dict"

    # 字段类型断言（保证最坏情况下也有合理默认值）
    assert isinstance(hw["cpu_physical_cores"], int)
    assert isinstance(hw["cpu_logical_cores"], int)
    assert isinstance(hw["memory_gb"], (int, float))
    assert isinstance(hw["gpu_type"], str)
    assert hw["gpu_type"] in ("nvidia", "apple", "cpu")
    assert isinstance(hw["vram_gb"], (int, float))


# ---------------------------------------------------------------------------
# get_recommended_config
# ---------------------------------------------------------------------------

def test_get_recommended_config_nvidia(mock_hardware):
    """RTX 4070 12GB 硬件应推荐全量 GPU 卸载、8192 上下文、f16_kv。"""
    cfg = get_recommended_config(mock_hardware)
    assert cfg["n_gpu_layers"] == -1, "NVIDIA GPU 应全量卸载（n_gpu_layers=-1）"
    assert cfg["n_ctx"] == 8192, "12GB 显存应推荐 8192 上下文"
    assert cfg["f16_kv"] is True, "有 GPU 时应启用 f16_kv"


def test_get_recommended_config_cpu():
    """无 GPU 硬件（vram_gb=0, gpu_type=cpu）应推荐不卸载、f16_kv 关闭。"""
    hw = {
        "cpu_physical_cores": 4,
        "cpu_logical_cores": 8,
        "memory_gb": 16.0,
        "gpu_type": "cpu",
        "gpu_name": "",
        "vram_gb": 0.0,
        "vram_total_bytes": 0,
        "vram_used_bytes": 0,
    }
    cfg = get_recommended_config(hw)
    assert cfg["n_gpu_layers"] == 0, "纯 CPU 应不卸载（n_gpu_layers=0）"
    assert cfg["f16_kv"] is False, "纯 CPU 应关闭 f16_kv"


def test_get_recommended_config_vram_4gb():
    """4GB 显存应推荐 4096 上下文。"""
    hw = {
        "cpu_physical_cores": 4,
        "cpu_logical_cores": 8,
        "memory_gb": 16.0,
        "gpu_type": "nvidia",
        "gpu_name": "NVIDIA GeForce GTX 1650",
        "vram_gb": 4.0,
        "vram_total_bytes": 4 * 1024 * 1024 * 1024,
        "vram_used_bytes": 0,
    }
    cfg = get_recommended_config(hw)
    assert cfg["n_ctx"] == 4096, "4GB 显存应推荐 4096 上下文"


# ---------------------------------------------------------------------------
# get_recommended_models
# ---------------------------------------------------------------------------

def test_get_recommended_models(mock_hardware):
    """12GB 显存应返回非空模型列表，每项含 name 和 status。"""
    models = get_recommended_models(mock_hardware)
    assert isinstance(models, list)
    assert len(models) > 0, "12GB 显存应能推荐至少一个模型"
    for m in models:
        assert "name" in m, "每个模型应含 name 字段"
        assert "status" in m, "每个模型应含 status 字段"
