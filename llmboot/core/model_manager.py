"""模型管理模块。

负责模型的搜索、下载、列举、删除等生命周期管理。支持 ModelScope /
HuggingFace 双源切换，默认使用 ModelScope 以加速国内下载，并支持断点续传。

模型存储目录约定：``~/.llmboot/models/``。
模型文件命名：``{model_name}__{quant}.gguf``（双下划线分隔，避免与冒号冲突）。
元数据文件：每个模型下载后在同目录写 ``{model_name}__{quant}.json``。
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import httpx
from tqdm import tqdm

from llmboot.core.exceptions import DownloadError, ModelNotFoundError
from llmboot.utils.console import print_warn


# ---------------------------------------------------------------------------
# 常量与配置
# ---------------------------------------------------------------------------

# 本地模型存储根目录
MODELS_DIR: Path = Path.home() / ".llmboot" / "models"

# 默认量化档位
DEFAULT_QUANT: str = "q4_k_m"

# 量化档位到文件名后缀的映射
QUANT_SUFFIX: dict[str, str] = {
    "q4_k_m": "q4_k_m",
    "q8_0": "q8_0",
    "q5_k_m": "q5_k_m",
    "f16": "fp16",
}

# 内置已知模型下载映射表
# key 为 model_name，value 包含文件名模板 / 多源仓库映射。
# sources 内每个源对应一个独立的 repo，便于按用户传入 --source 切换。
# 默认国内优先 ModelScope（与 HF 仓库名一致，ModelScope 会镜像同名仓库）。
KNOWN_MODELS: dict[str, dict] = {
    # ============ Qwen 2.5 系列（阿里通义）============
    "qwen2.5-7b-instruct": {
        "filename_template": "qwen2.5-7b-instruct-{quant}.gguf",
        "sources": {
            "huggingface": {"repo": "Qwen/Qwen2.5-7B-Instruct-GGUF"},
            "modelscope": {"repo": "Qwen/Qwen2.5-7B-Instruct-GGUF"},
        },
    },
    "qwen2.5-3b-instruct": {
        "filename_template": "qwen2.5-3b-instruct-{quant}.gguf",
        "sources": {
            "huggingface": {"repo": "Qwen/Qwen2.5-3B-Instruct-GGUF"},
            "modelscope": {"repo": "Qwen/Qwen2.5-3B-Instruct-GGUF"},
        },
    },
    "qwen2.5-1.5b-instruct": {
        "filename_template": "qwen2.5-1.5b-instruct-{quant}.gguf",
        "sources": {
            "huggingface": {"repo": "Qwen/Qwen2.5-1.5B-Instruct-GGUF"},
            "modelscope": {"repo": "Qwen/Qwen2.5-1.5B-Instruct-GGUF"},
        },
    },
    "qwen2.5-14b-instruct": {
        "filename_template": "qwen2.5-14b-instruct-{quant}.gguf",
        "sources": {
            "huggingface": {"repo": "Qwen/Qwen2.5-14B-Instruct-GGUF"},
            "modelscope": {"repo": "Qwen/Qwen2.5-14B-Instruct-GGUF"},
        },
    },
    "qwen2.5-32b-instruct": {
        "filename_template": "qwen2.5-32b-instruct-{quant}.gguf",
        "sources": {
            "huggingface": {"repo": "Qwen/Qwen2.5-32B-Instruct-GGUF"},
            "modelscope": {"repo": "Qwen/Qwen2.5-32B-Instruct-GGUF"},
        },
    },
    "qwen2.5-72b-instruct": {
        "filename_template": "qwen2.5-72b-instruct-{quant}.gguf",
        "sources": {
            "huggingface": {"repo": "Qwen/Qwen2.5-72B-Instruct-GGUF"},
            "modelscope": {"repo": "Qwen/Qwen2.5-72B-Instruct-GGUF"},
        },
    },
    # Qwen 2.5 Coder（代码专用）
    "qwen2.5-coder-7b-instruct": {
        "filename_template": "qwen2.5-coder-7b-instruct-{quant}.gguf",
        "sources": {
            "huggingface": {"repo": "Qwen/Qwen2.5-Coder-7B-Instruct-GGUF"},
            "modelscope": {"repo": "Qwen/Qwen2.5-Coder-7B-Instruct-GGUF"},
        },
    },
    "qwen2.5-coder-3b-instruct": {
        "filename_template": "qwen2.5-coder-3b-instruct-{quant}.gguf",
        "sources": {
            "huggingface": {"repo": "Qwen/Qwen2.5-Coder-3B-Instruct-GGUF"},
            "modelscope": {"repo": "Qwen/Qwen2.5-Coder-3B-Instruct-GGUF"},
        },
    },
    "qwen2.5-coder-14b-instruct": {
        "filename_template": "qwen2.5-coder-14b-instruct-{quant}.gguf",
        "sources": {
            "huggingface": {"repo": "Qwen/Qwen2.5-Coder-14B-Instruct-GGUF"},
            "modelscope": {"repo": "Qwen/Qwen2.5-Coder-14B-Instruct-GGUF"},
        },
    },
    # Qwen 3（最新代）
    "qwen3-8b": {
        "filename_template": "Qwen3-8B-{quant}.gguf",
        "sources": {
            "huggingface": {"repo": "Qwen/Qwen3-8B-GGUF"},
            "modelscope": {"repo": "Qwen/Qwen3-8B-GGUF"},
        },
    },
    "qwen3-4b": {
        "filename_template": "Qwen3-4B-{quant}.gguf",
        "sources": {
            "huggingface": {"repo": "Qwen/Qwen3-4B-GGUF"},
            "modelscope": {"repo": "Qwen/Qwen3-4B-GGUF"},
        },
    },
    "qwen3-1.7b": {
        "filename_template": "Qwen3-1.7B-{quant}.gguf",
        "sources": {
            "huggingface": {"repo": "Qwen/Qwen3-1.7B-GGUF"},
            "modelscope": {"repo": "Qwen/Qwen3-1.7B-GGUF"},
        },
    },
    "qwen3-32b": {
        "filename_template": "Qwen3-32B-{quant}.gguf",
        "sources": {
            "huggingface": {"repo": "Qwen/Qwen3-32B-GGUF"},
            "modelscope": {"repo": "Qwen/Qwen3-32B-GGUF"},
        },
    },
    # ============ Llama 3.x 系列（Meta）============
    "llama-3.1-8b-instruct": {
        "filename_template": "Meta-Llama-3.1-8B-Instruct-{quant}.gguf",
        "sources": {
            "huggingface": {"repo": "meta-llama/Llama-3.1-8B-Instruct-GGUF"},
            "modelscope": {"repo": "LLM-Research/Meta-Llama-3.1-8B-Instruct-GGUF"},
        },
    },
    "llama-3.1-70b-instruct": {
        "filename_template": "Meta-Llama-3.1-70B-Instruct-{quant}.gguf",
        "sources": {
            "huggingface": {"repo": "meta-llama/Llama-3.1-70B-Instruct-GGUF"},
            "modelscope": {"repo": "LLM-Research/Meta-Llama-3.1-70B-Instruct-GGUF"},
        },
    },
    "llama-3.2-1b-instruct": {
        "filename_template": "Llama-3.2-1B-Instruct-{quant}.gguf",
        "sources": {
            "huggingface": {"repo": "meta-llama/Llama-3.2-1B-Instruct-GGUF"},
            "modelscope": {"repo": "LLM-Research/Llama-3.2-1B-Instruct-GGUF"},
        },
    },
    "llama-3.2-3b-instruct": {
        "filename_template": "Llama-3.2-3B-Instruct-{quant}.gguf",
        "sources": {
            "huggingface": {"repo": "meta-llama/Llama-3.2-3B-Instruct-GGUF"},
            "modelscope": {"repo": "LLM-Research/Llama-3.2-3B-Instruct-GGUF"},
        },
    },
    "llama-3.3-70b-instruct": {
        "filename_template": "Llama-3.3-70B-Instruct-{quant}.gguf",
        "sources": {
            "huggingface": {"repo": "meta-llama/Llama-3.3-70B-Instruct-GGUF"},
            "modelscope": {"repo": "LLM-Research/Llama-3.3-70B-Instruct-GGUF"},
        },
    },
    # ============ DeepSeek 系列 ============
    "deepseek-llm-7b-chat": {
        "filename_template": "deepseek-llm-7b-chat.{quant}.gguf",
        "sources": {
            "huggingface": {"repo": "TheBloke/deepseek-llm-7B-chat-GGUF"},
            "modelscope": {"repo": "deepseek-ai/deepseek-llm-7b-chat-GGUF"},
        },
    },
    "deepseek-coder-6.7b-instruct": {
        "filename_template": "deepseek-coder-6.7b-instruct.{quant}.gguf",
        "sources": {
            "huggingface": {"repo": "TheBloke/deepseek-coder-6.7B-instruct-GGUF"},
            "modelscope": {"repo": "deepseek-ai/deepseek-coder-6.7b-instruct-GGUF"},
        },
    },
    "deepseek-coder-v2-lite-instruct": {
        "filename_template": "DeepSeek-Coder-V2-Lite-Instruct-{quant}.gguf",
        "sources": {
            "huggingface": {"repo": "TheBloke/DeepSeek-Coder-V2-Lite-Instruct-GGUF"},
            "modelscope": {"repo": "deepseek-ai/DeepSeek-Coder-V2-Lite-Instruct-GGUF"},
        },
    },
    "deepseek-r1-distill-qwen-7b": {
        "filename_template": "DeepSeek-R1-Distill-Qwen-7B-{quant}.gguf",
        "sources": {
            "huggingface": {"repo": "deepseek-ai/DeepSeek-R1-Distill-Qwen-7B-GGUF"},
            "modelscope": {"repo": "deepseek-ai/DeepSeek-R1-Distill-Qwen-7B-GGUF"},
        },
    },
    "deepseek-r1-distill-llama-8b": {
        "filename_template": "DeepSeek-R1-Distill-Llama-8B-{quant}.gguf",
        "sources": {
            "huggingface": {"repo": "deepseek-ai/DeepSeek-R1-Distill-Llama-8B-GGUF"},
            "modelscope": {"repo": "deepseek-ai/DeepSeek-R1-Distill-Llama-8B-GGUF"},
        },
    },
    # ============ Yi 系列（零一万物）============
    "yi-1.5-9b-chat": {
        "filename_template": "Yi-1.5-9B-Chat-{quant}.gguf",
        "sources": {
            "huggingface": {"repo": "TheBloke/Yi-1.5-9B-Chat-GGUF"},
            "modelscope": {"repo": "01ai/Yi-1.5-9B-Chat-GGUF"},
        },
    },
    "yi-1.5-6b-chat": {
        "filename_template": "Yi-1.5-6B-Chat-{quant}.gguf",
        "sources": {
            "huggingface": {"repo": "TheBloke/Yi-1.5-6B-Chat-GGUF"},
            "modelscope": {"repo": "01ai/Yi-1.5-6B-Chat-GGUF"},
        },
    },
    # ============ Baichuan 系列（百川）============
    "baichuan2-7b-chat": {
        "filename_template": "Baichuan2-7B-Chat-{quant}.gguf",
        "sources": {
            "huggingface": {"repo": "TheBloke/Baichuan2-7B-Chat-GGUF"},
            "modelscope": {"repo": "baichuan-inc/Baichuan2-7B-Chat-GGUF"},
        },
    },
    # ============ Mistral / Mixtral 系列 ============
    "mistral-7b-instruct": {
        "filename_template": "mistral-7b-instruct-v0.2.{quant}.gguf",
        "sources": {
            "huggingface": {"repo": "TheBloke/Mistral-7B-Instruct-v0.2-GGUF"},
            "modelscope": {"repo": "AI-ModelScope/Mistral-7B-Instruct-v0.2-GGUF"},
        },
    },
    "mistral-nemo-12b-instruct": {
        "filename_template": "Mistral-Nemo-Instruct-2407-{quant}.gguf",
        "sources": {
            "huggingface": {"repo": "mistralai/Mistral-Nemo-Instruct-2407-GGUF"},
            "modelscope": {"repo": "AI-ModelScope/Mistral-Nemo-Instruct-2407-GGUF"},
        },
    },
    "mixtral-8x7b-instruct": {
        "filename_template": "mixtral-8x7b-instruct-v0.1.{quant}.gguf",
        "sources": {
            "huggingface": {"repo": "TheBloke/Mixtral-8x7B-Instruct-v0.1-GGUF"},
            "modelscope": {"repo": "AI-ModelScope/Mixtral-8x7B-Instruct-v0.1-GGUF"},
        },
    },
    # ============ Gemma 系列（Google）============
    "gemma-2-9b-instruct": {
        "filename_template": "gemma-2-9b-it-{quant}.gguf",
        "sources": {
            "huggingface": {"repo": "google/gemma-2-9b-it-GGUF"},
            "modelscope": {"repo": "google/gemma-2-9b-it-GGUF"},
        },
    },
    "gemma-2-2b-instruct": {
        "filename_template": "gemma-2-2b-it-{quant}.gguf",
        "sources": {
            "huggingface": {"repo": "google/gemma-2-2b-it-GGUF"},
            "modelscope": {"repo": "google/gemma-2-2b-it-GGUF"},
        },
    },
    # ============ Phi 系列（Microsoft）============
    "phi-3-mini-4k-instruct": {
        "filename_template": "Phi-3-mini-4k-instruct-{quant}.gguf",
        "sources": {
            "huggingface": {"repo": "microsoft/Phi-3-mini-4k-instruct-gguf"},
            "modelscope": {"repo": "LLM-Research/Phi-3-mini-4k-instruct-gguf"},
        },
    },
    "phi-3-medium-4k-instruct": {
        "filename_template": "Phi-3-medium-4k-instruct-{quant}.gguf",
        "sources": {
            "huggingface": {"repo": "microsoft/Phi-3-medium-4k-instruct-gguf"},
            "modelscope": {"repo": "LLM-Research/Phi-3-medium-4k-instruct-gguf"},
        },
    },
    # ============ CodeLlama（代码专用）============
    "codellama-7b-instruct": {
        "filename_template": "codellama-7b-instruct.{quant}.gguf",
        "sources": {
            "huggingface": {"repo": "TheBloke/CodeLlama-7B-Instruct-GGUF"},
            "modelscope": {"repo": "codellama/CodeLlama-7B-Instruct-GGUF"},
        },
    },
    # ============ Chinese 指令模型 ============
    "glm-4-9b-chat": {
        "filename_template": "glm-4-9b-chat-{quant}.gguf",
        "sources": {
            "huggingface": {"repo": "TheBloke/glm-4-9b-chat-GGUF"},
            "modelscope": {"repo": "ZhipuAI/glm-4-9b-chat-GGUF"},
        },
    },
    "internlm2.5-7b-chat": {
        "filename_template": "internlm2_5-7b-chat-{quant}.gguf",
        "sources": {
            "huggingface": {"repo": "TheBloke/internlm2_5-7b-chat-GGUF"},
            "modelscope": {"repo": "Shanghai_AI_Laboratory/internlm2_5-7b-chat-GGUF"},
        },
    },
}

# 网络请求超时（秒）
SEARCH_TIMEOUT: float = 10.0
DOWNLOAD_CONNECT_TIMEOUT: float = 30.0


# ---------------------------------------------------------------------------
# 内部工具函数
# ---------------------------------------------------------------------------

def _ensure_models_dir() -> Path:
    """确保模型存储目录存在，返回该目录 Path。"""
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    return MODELS_DIR


def _model_filename(model_name: str, quant: str) -> str:
    """构造模型文件名（不含路径）。"""
    return f"{model_name}__{quant}.gguf"


def _meta_filename(model_name: str, quant: str) -> str:
    """构造元数据文件名（不含路径）。"""
    return f"{model_name}__{quant}.json"


def _build_hf_url(repo: str, filename: str) -> str:
    """构造 HuggingFace 文件下载 URL。"""
    return f"https://huggingface.co/{repo}/resolve/main/{filename}"


def _build_modelscope_url(repo: str, filename: str) -> str:
    """构造 ModelScope 文件下载 URL。"""
    return (
        f"https://modelscope.cn/api/v1/models/{repo}/repo"
        f"?Revision=master&FilePath={filename}"
    )


def _resolve_quant_suffix(quant: str) -> str:
    """将量化档位映射为文件名后缀，未匹配时原样返回。"""
    return QUANT_SUFFIX.get(quant, quant)


# ---------------------------------------------------------------------------
# 公开 API
# ---------------------------------------------------------------------------

def parse_model_spec(model_spec: str) -> tuple[str, str]:
    """解析模型标识。

    格式：``{model_name}:{quant}``，未带量化时默认 ``q4_k_m``。

    Args:
        model_spec: 模型标识字符串，如 ``qwen2.5-7b-instruct:q4_k_m``。

    Returns:
        ``(model_name, quant)`` 二元组。

    Examples:
        >>> parse_model_spec("qwen2.5-7b-instruct:q8_0")
        ('qwen2.5-7b-instruct', 'q8_0')
        >>> parse_model_spec("qwen2.5-7b-instruct")
        ('qwen2.5-7b-instruct', 'q4_k_m')
    """
    if ":" in model_spec:
        name, quant = model_spec.split(":", 1)
        name = name.strip()
        quant = quant.strip().lower() or DEFAULT_QUANT
        return name, quant
    return model_spec.strip(), DEFAULT_QUANT


def search_models(keyword: str, source: str = "modelscope") -> list[dict]:
    """在线搜索模型。

    Args:
        keyword: 搜索关键词，如 ``qwen``。
        source: 模型源，``modelscope`` 或 ``huggingface``。

    Returns:
        模型信息字典列表，每项包含：
        ``name / quant / size_gb / description / source / repo``。
        网络异常或无结果时返回空列表（同时打印警告）。
    """
    source = (source or "modelscope").lower()
    if source == "huggingface":
        return _search_huggingface(keyword)
    return _search_modelscope(keyword)


def _search_modelscope(keyword: str) -> list[dict]:
    """从 ModelScope 搜索模型仓库。

    ModelScope 的 ``/api/v1/models`` 接口实际为 PUT 方法，搜索参数以 JSON
    形式放在请求体中。返回结构为 ``{"Data": {"Models": [...]}}``。
    """
    url = "https://modelscope.cn/api/v1/models"
    payload = {"Name": keyword, "PageSize": 20, "PageNumber": 1}
    headers = {"Content-Type": "application/json"}
    try:
        resp = httpx.put(url, json=payload, headers=headers, timeout=SEARCH_TIMEOUT)
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:  # noqa: BLE001 - 任何网络/解析异常都要优雅降级
        print_warn(f"访问 ModelScope 搜索接口失败：{e}")
        return []

    models = (((data or {}).get("Data") or {}).get("Models") or [])
    results: list[dict] = []
    for m in models:
        try:
            # ModelScope 仓库 Path 字段形如 "namespace/name"
            path = m.get("Path") or ""
            name = m.get("Name") or (path.split("/")[-1] if path else "")
            chinese_name = m.get("ChineseName") or ""
            description = m.get("Description") or chinese_name or ""
            repo = path or name
            results.append({
                "name": name,
                "quant": DEFAULT_QUANT,
                "size_gb": 0.0,
                "description": description,
                "source": "modelscope",
                "repo": repo,
            })
        except Exception:  # noqa: BLE001
            continue
    return results


def _search_huggingface(keyword: str) -> list[dict]:
    """从 HuggingFace 搜索模型仓库。"""
    url = "https://huggingface.co/api/models"
    params = {"search": keyword, "limit": 20}
    try:
        resp = httpx.get(url, params=params, timeout=SEARCH_TIMEOUT)
        resp.raise_for_status()
        items = resp.json()
    except Exception as e:  # noqa: BLE001
        print_warn(f"访问 HuggingFace 搜索接口失败：{e}")
        return []

    if not isinstance(items, list):
        return []

    results: list[dict] = []
    for m in items:
        try:
            model_id = m.get("id") or ""
            downloads = m.get("downloads") or 0
            description = f"下载量: {downloads}"
            results.append({
                "name": model_id,
                "quant": DEFAULT_QUANT,
                "size_gb": 0.0,
                "description": description,
                "source": "huggingface",
                "repo": model_id,
            })
        except Exception:  # noqa: BLE001
            continue
    return results


def download_model(model_spec: str, source: str = "modelscope") -> dict:
    """下载模型并写入元数据。

    Args:
        model_spec: 模型标识，如 ``qwen2.5-7b-instruct:q4_k_m``。
        source: 优先使用的模型源；若该模型在 KNOWN_MODELS 中未配置此源，
            则回退到 sources 中的任意可用源。

    Returns:
        模型元数据 dict。

    Raises:
        ModelNotFoundError: 模型不在 KNOWN_MODELS 中。
        DownloadError: 下载失败 / 网络异常 / 流式写入出错 / 无可用源。
    """
    model_name, quant = parse_model_spec(model_spec)

    # 确定仓库 / 文件名 / 实际下载源
    entry = KNOWN_MODELS.get(model_name)
    if entry is None:
        # 未知模型：抛 ModelNotFoundError，提示用户检查拼写或手动下载
        raise ModelNotFoundError(
            f"模型 '{model_name}' 不在内置已知模型列表中",
            hint=(
                "请检查模型名拼写，或手动从浏览器下载后放入 "
                f"{MODELS_DIR}，再使用 llmboot run 启动"
            ),
        )

    # 选择源：优先用户指定，不存在则回退到 sources 中的第一个
    sources = entry.get("sources") or {}
    if not sources:
        raise DownloadError(
            f"模型 '{model_name}' 未配置任何下载源",
            hint="请联系开发者补充该模型的下载源映射",
        )
    source = (source or "modelscope").lower()
    actual_source = source if source in sources else next(iter(sources))
    repo = sources[actual_source]["repo"]
    filename = entry["filename_template"].format(quant=_resolve_quant_suffix(quant))

    if actual_source == "huggingface":
        download_url = _build_hf_url(repo, filename)
    else:
        download_url = _build_modelscope_url(repo, filename)

    _ensure_models_dir()
    local_path = MODELS_DIR / _model_filename(model_name, quant)
    meta_path = MODELS_DIR / _meta_filename(model_name, quant)

    # 执行带断点续传的下载
    try:
        total_size = _download_with_resume(download_url, local_path)
    except DownloadError:
        # 已经是 DownloadError，清理空占位文件后直接向上抛
        if local_path.exists() and local_path.stat().st_size == 0:
            try:
                local_path.unlink()
            except OSError:
                pass
        raise
    except httpx.ConnectError as e:
        # 网络连接异常：清理空占位文件，转译为 DownloadError
        if local_path.exists() and local_path.stat().st_size == 0:
            try:
                local_path.unlink()
            except OSError:
                pass
        raise DownloadError(
            f"模型下载中断：网络连接失败（{e}）",
            hint=(
                f"请检查网络连接后重试；已保存部分文件，"
                f"重新运行 llmboot download {model_spec} 可断点续传"
            ),
        ) from e
    except httpx.TimeoutException as e:
        # 网络超时：清理空占位文件，转译为 DownloadError
        if local_path.exists() and local_path.stat().st_size == 0:
            try:
                local_path.unlink()
            except OSError:
                pass
        raise DownloadError(
            f"模型下载中断：网络超时（{e}）",
            hint=(
                f"请检查网络连接后重试；已保存部分文件，"
                f"重新运行 llmboot download {model_spec} 可断点续传"
            ),
        ) from e
    except Exception as e:  # noqa: BLE001 - 其它下载失败统一转译
        # 清理空的占位文件，避免半损坏状态；非空文件保留以便下次续传
        if local_path.exists() and local_path.stat().st_size == 0:
            try:
                local_path.unlink()
            except OSError:
                pass
        raise DownloadError(
            f"模型下载中断：{e}",
            hint=(
                f"已保存部分文件，重新运行 llmboot download {model_spec} 可断点续传"
            ),
        ) from e

    # 写入元数据
    meta = {
        "name": model_name,
        "quant": quant,
        "file_path": str(local_path),
        "size_bytes": total_size,
        "downloaded_at": datetime.now().isoformat(timespec="seconds"),
        "source": actual_source,
        "remote_repo": repo,
        "remote_url": download_url,
        "filename": filename,
    }
    try:
        meta_path.write_text(
            json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except OSError as e:
        print_warn(f"写入元数据文件失败：{e}")

    return meta


def _download_with_resume(url: str, local_path: Path) -> int:
    """带断点续传的下载，返回最终文件总大小（字节）。"""
    # 先 HEAD 请求获取远端大小
    head_timeout = httpx.Timeout(SEARCH_TIMEOUT)
    remote_size: int | None = None
    try:
        head = httpx.head(url, timeout=head_timeout, follow_redirects=True)
        head.raise_for_status()
        remote_size = int(head.headers.get("Content-Length", "0") or 0)
    except Exception as e:  # noqa: BLE001
        # HEAD 不支持也能继续，只是没有断点续传能力
        print_warn(f"无法获取远端文件大小（断点续传可能受限）：{e}")
        remote_size = 0

    local_size = local_path.stat().st_size if local_path.exists() else 0

    # 若本地已完整，跳过下载
    if remote_size and local_size >= remote_size:
        print_warn(f"本地文件已存在且大小匹配，跳过下载：{local_path.name}")
        return local_size

    # 构造 Range 请求头
    headers: dict[str, str] = {}
    if local_size > 0:
        headers["Range"] = f"bytes={local_size}-"

    # 连接超时 30s，无读取超时（大文件）
    timeout = httpx.Timeout(
        connect=DOWNLOAD_CONNECT_TIMEOUT,
        read=None,
        write=DOWNLOAD_CONNECT_TIMEOUT,
        pool=DOWNLOAD_CONNECT_TIMEOUT,
    )

    # 模式：续传时追加；否则覆盖写
    mode = "ab" if local_size > 0 else "wb"

    try:
        with httpx.stream(
            "GET", url, headers=headers, timeout=timeout, follow_redirects=True
        ) as resp:
            resp.raise_for_status()

            # 若服务器忽略 Range，从头返回 200，则需覆盖写
            if local_size > 0 and resp.status_code == 200:
                mode = "wb"
                local_size = 0

            # 计算总大小用于进度条
            content_length = resp.headers.get("Content-Length")
            if content_length:
                if mode == "ab":
                    total_for_bar = local_size + int(content_length)
                else:
                    total_for_bar = int(content_length)
            elif remote_size:
                total_for_bar = remote_size
            else:
                total_for_bar = 0

            # 下载并显示进度条
            with open(local_path, mode) as f, tqdm(
                total=total_for_bar or None,
                initial=local_size if mode == "ab" else 0,
                unit="B",
                unit_scale=True,
                unit_divisor=1024,
                desc=local_path.name,
                ascii=False,
            ) as bar:
                for chunk in resp.iter_bytes(chunk_size=1024 * 256):
                    if not chunk:
                        continue
                    f.write(chunk)
                    bar.update(len(chunk))
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(f"下载流式写入失败：{e}") from e

    final_size = local_path.stat().st_size if local_path.exists() else 0
    return final_size


def list_local_models() -> list[dict]:
    """扫描本地模型元数据，返回所有已下载模型的元数据列表。"""
    if not MODELS_DIR.exists():
        return []

    results: list[dict] = []
    for meta_file in MODELS_DIR.glob("*.json"):
        try:
            data = json.loads(meta_file.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                results.append(data)
        except Exception:  # noqa: BLE001
            continue
    return results


def delete_model(model_spec: str) -> bool:
    """删除本地模型及其元数据。

    Args:
        model_spec: 模型标识，如 ``qwen2.5-7b-instruct:q4_k_m``。

    Returns:
        是否删除成功；文件不存在时返回 False。
    """
    model_name, quant = parse_model_spec(model_spec)
    local_path = MODELS_DIR / _model_filename(model_name, quant)
    meta_path = MODELS_DIR / _meta_filename(model_name, quant)

    if not local_path.exists() and not meta_path.exists():
        return False

    deleted_any = False
    for p in (local_path, meta_path):
        if p.exists():
            try:
                p.unlink()
                deleted_any = True
            except OSError as e:
                print_warn(f"删除文件失败 {p}: {e}")
    return deleted_any


def get_model_path(model_name: str, quant: str = "q4_k_m") -> str | None:
    """返回本地模型文件路径，不存在返回 None。"""
    local_path = MODELS_DIR / _model_filename(model_name, quant)
    if local_path.exists():
        return str(local_path)
    return None


__all__ = [
    "MODELS_DIR",
    "DEFAULT_QUANT",
    "KNOWN_MODELS",
    "parse_model_spec",
    "search_models",
    "download_model",
    "list_local_models",
    "delete_model",
    "get_model_path",
]
