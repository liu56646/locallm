"""API 服务集成测试。

使用 FastAPI TestClient + mock 引擎测试 ``llmboot.api.server`` 的
健康检查、模型列表、chat completions（流式 / 非流式）、引擎未加载、
API Key 鉴权等场景。
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import llmboot.api.server as server_mod


# ---------------------------------------------------------------------------
# 公共 fixture
# ---------------------------------------------------------------------------

@pytest.fixture
def api_client(mock_engine, monkeypatch):
    """创建带 mock 引擎的 TestClient。

    每个测试自动获得一个已加载 mock 引擎、无鉴权的客户端，
    测试结束后 monkeypatch 自动还原模块级全局状态。
    """
    monkeypatch.setattr(server_mod, "_engine", mock_engine)
    monkeypatch.setattr(server_mod, "_api_key", None)
    return TestClient(server_mod.app)


@pytest.fixture
def no_engine_client(monkeypatch):
    """创建引擎未加载的 TestClient（_engine=None）。"""
    monkeypatch.setattr(server_mod, "_engine", None)
    monkeypatch.setattr(server_mod, "_api_key", None)
    return TestClient(server_mod.app)


# ---------------------------------------------------------------------------
# /health
# ---------------------------------------------------------------------------

def test_health_endpoint(api_client):
    """GET /health 返回 200，json 含 status=ok。"""
    response = api_client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"


# ---------------------------------------------------------------------------
# /v1/models
# ---------------------------------------------------------------------------

def test_models_endpoint(api_client):
    """GET /v1/models 返回 200，json 含 data 列表。"""
    response = api_client.get("/v1/models")
    assert response.status_code == 200
    data = response.json()
    assert "data" in data
    assert isinstance(data["data"], list)


# ---------------------------------------------------------------------------
# /v1/chat/completions —— 非流式
# ---------------------------------------------------------------------------

def test_chat_completion_non_stream(api_client):
    """POST /v1/chat/completions stream=False 返回 200，含 content 与 usage。"""
    response = api_client.post(
        "/v1/chat/completions",
        json={
            "model": "test-model",
            "messages": [{"role": "user", "content": "你好"}],
            "stream": False,
        },
    )
    assert response.status_code == 200
    data = response.json()
    # choices[0].message.content 应为字符串
    choices = data.get("choices", [])
    assert len(choices) > 0, "响应应包含至少一个 choice"
    content = choices[0]["message"]["content"]
    assert isinstance(content, str), "content 应为字符串"
    # 应包含 usage 字段
    assert "usage" in data, "响应应包含 usage 字段"


# ---------------------------------------------------------------------------
# /v1/chat/completions —— 流式
# ---------------------------------------------------------------------------

def test_chat_completion_stream(api_client):
    """POST stream=True 返回 200，响应体含 data: 前缀 SSE 行与 [DONE] 结尾。"""
    response = api_client.post(
        "/v1/chat/completions",
        json={
            "model": "test-model",
            "messages": [{"role": "user", "content": "你好"}],
            "stream": True,
        },
    )
    assert response.status_code == 200
    text = response.text
    # 应包含 SSE data: 前缀行
    assert "data: " in text, "流式响应应包含 data: 前缀的 SSE 行"
    # 应以 [DONE] 结尾
    assert "data: [DONE]" in text, "流式响应应以 data: [DONE] 结尾"


# ---------------------------------------------------------------------------
# 引擎未加载
# ---------------------------------------------------------------------------

def test_chat_completion_engine_not_loaded(no_engine_client):
    """引擎未初始化时 POST /v1/chat/completions 应返回 503。"""
    response = no_engine_client.post(
        "/v1/chat/completions",
        json={
            "model": "test-model",
            "messages": [{"role": "user", "content": "你好"}],
        },
    )
    assert response.status_code == 503


# ---------------------------------------------------------------------------
# API Key 鉴权
# ---------------------------------------------------------------------------

def test_auth_required(mock_engine, monkeypatch):
    """设置 _api_key 后无 Authorization 头返回 401，正确头返回 200。"""
    # 注入 mock 引擎并设置 API Key
    monkeypatch.setattr(server_mod, "_engine", mock_engine)
    monkeypatch.setattr(server_mod, "_api_key", "secret-key")
    client = TestClient(server_mod.app)

    request_body = {
        "model": "test-model",
        "messages": [{"role": "user", "content": "你好"}],
    }

    # 无 Authorization 头 → 401
    response_no_auth = client.post("/v1/chat/completions", json=request_body)
    assert response_no_auth.status_code == 401, "无 Authorization 头应返回 401"

    # 错误的 Authorization 头 → 401
    response_wrong_auth = client.post(
        "/v1/chat/completions",
        json=request_body,
        headers={"Authorization": "Bearer wrong-key"},
    )
    assert response_wrong_auth.status_code == 401, "错误的 API Key 应返回 401"

    # 正确的 Authorization 头 → 200
    response_ok = client.post(
        "/v1/chat/completions",
        json=request_body,
        headers={"Authorization": "Bearer secret-key"},
    )
    assert response_ok.status_code == 200, "正确的 API Key 应返回 200"
