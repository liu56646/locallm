"""pytest 公共 fixture。

提供以下 fixture 供所有测试模块复用：
    - tmp_models_dir：把模型目录重定向到临时目录，避免污染真实 ~/.llmboot
    - mock_hardware：返回固定的硬件字典（模拟 RTX 4070 12GB）
    - mock_engine：返回 Mock 引擎对象，chat_completion 返回固定 OpenAI 格式响应，
                   chat_stream yield 固定 chunk
    - tmp_config_path：把配置文件路径重定向到临时目录
"""

from __future__ import annotations

from unittest.mock import Mock

import pytest


# ---------------------------------------------------------------------------
# 模型目录重定向
# ---------------------------------------------------------------------------

@pytest.fixture
def tmp_models_dir(tmp_path, monkeypatch):
    """把模型目录重定向到临时目录，避免污染真实 ~/.llmboot。

    通过 monkeypatch 替换 ``llmboot.core.model_manager.MODELS_DIR``，
    测试结束后自动还原。临时目录已创建，且为空。
    """
    models_dir = tmp_path / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("llmboot.core.model_manager.MODELS_DIR", models_dir)
    return models_dir


# ---------------------------------------------------------------------------
# 配置文件路径重定向
# ---------------------------------------------------------------------------

@pytest.fixture
def tmp_config_path(tmp_path, monkeypatch):
    """把配置文件路径重定向到临时目录，避免读写真实 ~/.llmboot/config.yaml。

    返回临时配置文件的 Path（尚未存在）。同时重定向 MODELS_DIR，
    防止 generate_config 中的 get_model_path 找到真实文件。
    """
    config_path = tmp_path / "config.yaml"
    monkeypatch.setattr("llmboot.core.config.CONFIG_PATH", config_path)
    # 同时重定向模型目录，避免 get_model_path 命中真实文件
    models_dir = tmp_path / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("llmboot.core.model_manager.MODELS_DIR", models_dir)
    return config_path


# ---------------------------------------------------------------------------
# 硬件 mock
# ---------------------------------------------------------------------------

@pytest.fixture
def mock_hardware():
    """返回固定的硬件字典（模拟 RTX 4070 12GB）。"""
    return {
        "cpu_physical_cores": 8,
        "cpu_logical_cores": 16,
        "memory_gb": 32.0,
        "gpu_type": "nvidia",
        "gpu_name": "NVIDIA GeForce RTX 4070",
        "vram_gb": 12.0,
        "vram_total_bytes": 12 * 1024 * 1024 * 1024,
        "vram_used_bytes": 1 * 1024 * 1024 * 1024,
    }


# ---------------------------------------------------------------------------
# 引擎 mock
# ---------------------------------------------------------------------------

@pytest.fixture
def mock_engine():
    """返回 Mock 引擎对象。

    - ``model_name`` 属性为 ``"test-model"``
    - ``chat_completion(...)`` 返回固定 OpenAI 格式响应 dict
    - ``chat_stream(...)`` 返回可迭代的固定 chunk 列表
    """
    engine = Mock()
    engine.model_name = "test-model"

    # 非流式：返回固定 OpenAI 格式响应
    engine.chat_completion.return_value = {
        "id": "chatcmpl-test1234",
        "object": "chat.completion",
        "created": 1700000000,
        "model": "test-model",
        "choices": [
            {
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": "你好！我是测试模型。",
                },
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": 10,
            "completion_tokens": 8,
            "total_tokens": 18,
        },
    }

    # 流式：返回固定 chunk 列表（可迭代）
    engine.chat_stream.return_value = [
        {
            "id": "chatcmpl-test1234",
            "object": "chat.completion.chunk",
            "created": 1700000000,
            "model": "test-model",
            "choices": [
                {
                    "index": 0,
                    "delta": {"content": "你好"},
                    "finish_reason": None,
                }
            ],
        },
        {
            "id": "chatcmpl-test1234",
            "object": "chat.completion.chunk",
            "created": 1700000000,
            "model": "test-model",
            "choices": [
                {
                    "index": 0,
                    "delta": {},
                    "finish_reason": "stop",
                }
            ],
        },
    ]

    return engine
