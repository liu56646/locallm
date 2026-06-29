"""配置管理模块测试。

测试 ``llmboot.core.config`` 中的默认配置、配置生成、优先级链、
校验与读写功能。
"""

from __future__ import annotations

import yaml

from llmboot.core.config import (
    LlmbotConfig,
    generate_config,
    get_default_config,
    load_config,
    save_config,
    validate_config,
)


# ---------------------------------------------------------------------------
# 默认配置
# ---------------------------------------------------------------------------

def test_default_config():
    """get_default_config() 返回 LlmbotConfig 实例，default_port=8000。"""
    config = get_default_config()
    assert isinstance(config, LlmbotConfig)
    assert config.default_port == 8000


# ---------------------------------------------------------------------------
# 配置生成
# ---------------------------------------------------------------------------

def test_generate_config_nvidia(tmp_config_path, mock_hardware, monkeypatch):
    """RTX 4070 上 generate_config 应返回 n_gpu_layers=-1, n_ctx=8192。"""
    # mock 硬件检测，返回 RTX 4070 12GB
    monkeypatch.setattr(
        "llmboot.core.hardware.detect_hardware", lambda: mock_hardware
    )

    result = generate_config("qwen2.5-7b-instruct")
    assert result["n_gpu_layers"] == -1, "RTX 4070 应全量 GPU 卸载"
    assert result["n_ctx"] == 8192, "12GB 显存应推导出 8192 上下文"
    assert "model_path" in result
    assert "port" in result
    assert "host" in result


def test_generate_config_overrides_priority(
    tmp_config_path, mock_hardware, monkeypatch
):
    """验证优先级链：CLI overrides > 模型覆盖 > 硬件推导 > 全局默认。

    构造临时配置文件设置 models["test-model"].n_ctx=16384，
    硬件推导值为 8192（RTX 4070），CLI overrides n_ctx=32768，
    最终应返回 32768。
    """
    # mock 硬件检测，返回 RTX 4070（推导出 n_ctx=8192）
    monkeypatch.setattr(
        "llmboot.core.hardware.detect_hardware", lambda: mock_hardware
    )

    # 写入临时配置：模型覆盖 n_ctx=16384
    config_data = {
        "models": {
            "test-model": {
                "n_ctx": 16384,
            }
        }
    }
    tmp_config_path.write_text(
        yaml.safe_dump(config_data, allow_unicode=True), encoding="utf-8"
    )

    # CLI overrides n_ctx=32768，应具有最高优先级
    result = generate_config("test-model", overrides={"n_ctx": 32768})
    assert result["n_ctx"] == 32768, "CLI overrides 应优先于模型覆盖与硬件推导"


# ---------------------------------------------------------------------------
# 配置校验
# ---------------------------------------------------------------------------

def test_validate_config_valid():
    """默认配置 validate_config 应返回空列表（无错误）。"""
    config = get_default_config()
    errors = validate_config(config)
    assert errors == [], f"默认配置应合法，但发现错误：{errors}"


def test_validate_config_invalid_port():
    """default_port=-1 时 validate_config 应返回含端口错误的列表。"""
    config = get_default_config()
    config.default_port = -1
    errors = validate_config(config)
    assert len(errors) > 0, "非法端口应产生校验错误"
    # 错误信息应包含 default_port 关键字
    assert any("default_port" in e for e in errors), "错误信息应提及 default_port"


# ---------------------------------------------------------------------------
# 配置读写
# ---------------------------------------------------------------------------

def test_save_and_load_config(tmp_config_path):
    """save_config 后 load_config 应得到相同配置。"""
    config = get_default_config()
    config.default_port = 9999
    config.api_key = "test-secret-key"
    config.default_n_ctx = 8192

    # 保存
    saved_path = save_config(config)
    assert saved_path.exists(), "配置文件应已写入磁盘"

    # 重新加载
    loaded = load_config()
    assert loaded.default_port == 9999
    assert loaded.api_key == "test-secret-key"
    assert loaded.default_n_ctx == 8192
