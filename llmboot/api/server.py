"""FastAPI 服务模块。

对外提供 OpenAI 兼容的 REST 接口，支持流式输出，可被 OpenAI SDK
直接替换 base_url 使用。

实现要点：
- :func:`init_engine` / :func:`get_engine` 维护模块级全局引擎状态；
- :func:`create_app` 作为工厂函数，供 ``llmboot run`` 命令调用；
- ``/v1/chat/completions`` 同时支持流式（SSE）与非流式（JSON）响应；
- ``/v1/models`` 与 ``/health`` 满足 OpenAI SDK 与运维探活需求；
- API Key 鉴权通过 HTTP 中间件实现，未设置 key 时跳过鉴权。
"""

from __future__ import annotations

import json
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel

from llmboot.core.engine import InferenceEngine


# ---------------------------------------------------------------------------
# 请求 / 响应模型（Pydantic v2）
# ---------------------------------------------------------------------------

class ChatMessage(BaseModel):
    """单条对话消息，OpenAI 风格。"""

    role: str
    content: str


class ChatCompletionRequest(BaseModel):
    """chat/completions 请求体。

    ``model_config`` 设置 ``extra="allow"`` 以兼容 OpenAI SDK 可能附带的
    额外字段（如 ``frequency_penalty`` / ``user`` 等），这些字段会被忽略。
    """

    model: str
    messages: list[ChatMessage]
    max_tokens: Optional[int] = 512
    temperature: Optional[float] = 0.7
    top_p: Optional[float] = 0.9
    stream: Optional[bool] = False

    model_config = {"extra": "allow"}


# ---------------------------------------------------------------------------
# 全局引擎管理
# ---------------------------------------------------------------------------

# 模块级状态：在 init_engine 调用前保持 None / 空 dict
_engine: Optional[InferenceEngine] = None
_config: dict = {}
_api_key: Optional[str] = None


def init_engine(config: dict) -> None:
    """初始化全局推理引擎。

    由 ``llmboot run`` 命令在启动服务前调用一次。重复调用会用新引擎
    覆盖旧引擎（旧引擎需由调用方自行 ``unload``）。

    Args:
        config: :func:`llmboot.core.config.generate_config` 返回的扁平 dict。
    """
    global _engine, _config, _api_key
    _config = config or {}
    _api_key = _config.get("api_key")
    _engine = InferenceEngine(config)


def get_engine() -> InferenceEngine:
    """返回当前全局引擎实例，未初始化时抛 RuntimeError。"""
    if _engine is None:
        raise RuntimeError("推理引擎未初始化")
    return _engine


# ---------------------------------------------------------------------------
# FastAPI app 与中间件
# ---------------------------------------------------------------------------

app = FastAPI(title="llmboot API", version="0.1.0")

# CORS 中间件：允许所有来源，方便本地调试与 OpenAI SDK 直接调用
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def auth_middleware(request: Request, call_next):
    """API Key 鉴权中间件。

    - ``_api_key`` 为 None 时跳过鉴权（开放访问）；
    - 否则要求请求头 ``Authorization: Bearer <key>`` 与配置 key 完全匹配，
      不匹配返回 401。

    /health 路径始终放行，方便探活。
    """
    # 健康检查始终放行
    if request.url.path == "/health":
        return await call_next(request)

    if _api_key is not None:
        auth_header = request.headers.get("Authorization", "")
        expected = f"Bearer {_api_key}"
        if auth_header != expected:
            return JSONResponse(
                status_code=401,
                content={
                    "error": {
                        "message": "无效或缺失的 API Key",
                        "type": "authentication_error",
                    }
                },
            )
    return await call_next(request)


# ---------------------------------------------------------------------------
# 接口实现
# ---------------------------------------------------------------------------

@app.get("/v1/models")
def list_models():
    """返回模型列表（OpenAI 兼容格式）。

    引擎未初始化时返回空列表（避免阻塞 SDK 列模型调用）。
    """
    model_id = "unknown"
    try:
        engine = get_engine()
        model_id = getattr(engine, "model_name", "unknown")
    except RuntimeError:
        # 引擎未加载，返回空列表
        return {"object": "list", "data": []}

    return {
        "object": "list",
        "data": [
            {
                "id": model_id,
                "object": "model",
                "owned_by": "llmboot",
            }
        ],
    }


@app.post("/v1/chat/completions")
async def chat_completions(req: ChatCompletionRequest):
    """OpenAI 兼容的 chat completions 接口。

    - ``stream=False``：返回 JSONResponse；
    - ``stream=True``：返回 SSE StreamingResponse，每条事件形如
      ``data: {chunk_json}\\n\\n``，最后追加 ``data: [DONE]\\n\\n``。
    """
    try:
        engine = get_engine()
    except RuntimeError:
        return JSONResponse(
            status_code=503,
            content={
                "error": {
                    "message": "推理引擎未加载",
                    "type": "engine_error",
                }
            },
        )

    messages = [m.model_dump() for m in req.messages]

    # 非流式
    if not req.stream:
        result = engine.chat_completion(
            messages=messages,
            max_tokens=req.max_tokens,
            temperature=req.temperature,
            top_p=req.top_p,
        )
        return JSONResponse(content=result)

    # 流式：使用同步生成器，FastAPI 的 StreamingResponse 原生支持
    def stream_generator():
        for chunk in engine.chat_stream(
            messages=messages,
            max_tokens=req.max_tokens,
            temperature=req.temperature,
            top_p=req.top_p,
        ):
            yield f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(
        stream_generator(),
        media_type="text/event-stream",
    )


@app.get("/health")
def health():
    """健康检查接口，返回引擎加载状态。"""
    return {"status": "ok", "engine_loaded": _engine is not None}


# ---------------------------------------------------------------------------
# 工厂函数与启动提示
# ---------------------------------------------------------------------------

def create_app(config: dict) -> FastAPI:
    """工厂函数：用给定配置初始化引擎并返回 app。

    Args:
        config: :func:`llmboot.core.config.generate_config` 返回的扁平 dict。

    Returns:
        已初始化引擎的 FastAPI 应用实例（模块级全局 ``app``）。
    """
    init_engine(config)
    return app


def print_startup_info(config: dict) -> None:
    """启动后输出 API 地址、Key 状态、兼容性提示。

    使用 console 工具保持输出风格统一。
    """
    from llmboot.utils.console import print_success, print_info

    host = config.get("host", "127.0.0.1")
    port = config.get("port", 8000)
    api_key = config.get("api_key")

    print_success("模型已加载完成")
    print_info(f"API 地址: http://{host}:{port}/v1")
    if api_key:
        print_info(f"API Key: {api_key}（请求需带 Authorization: Bearer {api_key}）")
    else:
        print_info("API Key: 未设置（可在配置中开启）")
    print_info("兼容 OpenAI SDK，直接替换 base_url 即可使用")


__all__ = [
    "app",
    "ChatMessage",
    "ChatCompletionRequest",
    "init_engine",
    "get_engine",
    "create_app",
    "print_startup_info",
]
