"""模型管理模块测试。

测试 ``llmboot.core.model_manager`` 中的模型标识解析、本地模型列举、
删除、路径查询与已知模型表结构。
"""

from __future__ import annotations

from llmboot.core.model_manager import (
    DEFAULT_QUANT,
    KNOWN_MODELS,
    delete_model,
    get_model_path,
    list_local_models,
    parse_model_spec,
)


# ---------------------------------------------------------------------------
# parse_model_spec
# ---------------------------------------------------------------------------

def test_parse_model_spec_with_quant():
    """带量化后缀的模型标识应正确解析。"""
    name, quant = parse_model_spec("qwen2.5-7b-instruct:q8_0")
    assert name == "qwen2.5-7b-instruct"
    assert quant == "q8_0"


def test_parse_model_spec_default_quant():
    """不带量化后缀时应返回默认量化档位 q4_k_m。"""
    name, quant = parse_model_spec("qwen2.5-7b-instruct")
    assert name == "qwen2.5-7b-instruct"
    assert quant == DEFAULT_QUANT
    assert quant == "q4_k_m"


# ---------------------------------------------------------------------------
# list_local_models
# ---------------------------------------------------------------------------

def test_list_local_models_empty(tmp_models_dir):
    """空模型目录应返回空列表。"""
    result = list_local_models()
    assert result == [], "空目录的 list_local_models 应返回空列表"


# ---------------------------------------------------------------------------
# delete_model
# ---------------------------------------------------------------------------

def test_delete_nonexistent(tmp_models_dir):
    """删除不存在的模型应返回 False。"""
    result = delete_model("nonexistent-model:q4_k_m")
    assert result is False, "删除不存在的模型应返回 False"


# ---------------------------------------------------------------------------
# get_model_path
# ---------------------------------------------------------------------------

def test_get_model_path_nonexistent(tmp_models_dir):
    """查询不存在的模型路径应返回 None。"""
    result = get_model_path("nonexistent-model")
    assert result is None, "不存在的模型路径应返回 None"


# ---------------------------------------------------------------------------
# KNOWN_MODELS 结构
# ---------------------------------------------------------------------------

def test_known_models_has_sources():
    """KNOWN_MODELS 每个模型应含 sources 映射，每个源含 repo 字段。

    与 Task 11 修复后的多源结构一致：每个模型含 filename_template 与
    sources 字典，sources 内每个源（如 huggingface / modelscope）含 repo。
    """
    assert len(KNOWN_MODELS) > 0, "KNOWN_MODELS 应至少包含一个内置模型"
    for name, entry in KNOWN_MODELS.items():
        assert isinstance(entry, dict), f"模型 {name} 的条目应为 dict"
        assert "sources" in entry, f"模型 {name} 缺少 sources 字段"
        sources = entry["sources"]
        assert isinstance(sources, dict), f"模型 {name} 的 sources 应为 dict"
        assert len(sources) > 0, f"模型 {name} 的 sources 应至少含一个源"
        for src_name, src_info in sources.items():
            assert isinstance(src_info, dict), (
                f"模型 {name} 的源 {src_name} 应为 dict"
            )
            assert "repo" in src_info, (
                f"模型 {name} 的源 {src_name} 缺少 repo 字段"
            )
