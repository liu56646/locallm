"""配置管理模块。

负责配置文件的读取、写入、校验与默认值生成。配置文件采用 YAML 格式，
默认位于 ``~/.llmboot/config.yaml``。支持全局默认配置 + 单模型覆盖。

配置层级与优先级（高到低）：
    CLI overrides > 单模型覆盖 > 硬件自动推导 > 全局默认

实现要点：
- 使用 Pydantic v2 定义配置模型并校验；
- 根据硬件检测结果自动生成最优推理参数；
- 支持用户参数覆盖（如 --ctx / --gpu-layers）。
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import yaml
from pydantic import BaseModel, Field

from llmboot.core.exceptions import ConfigValidationError
from llmboot.utils.console import print_error


# ---------------------------------------------------------------------------
# 配置文件路径
# ---------------------------------------------------------------------------

CONFIG_PATH: Path = Path.home() / ".llmboot" / "config.yaml"


# ---------------------------------------------------------------------------
# Pydantic 配置模型
# ---------------------------------------------------------------------------

class ModelOverride(BaseModel):
    """单模型覆盖配置。

    所有字段均可选，``None`` 表示不覆盖（沿用上层默认）。
    ``extra_args`` 中的键值对会原样透传给 llama-cpp-python。
    """

    n_ctx: Optional[int] = None
    n_gpu_layers: Optional[int] = None
    n_threads: Optional[int] = None
    f16_kv: Optional[bool] = None
    port: Optional[int] = None
    extra_args: dict = Field(default_factory=dict)


class LlmbotConfig(BaseModel):
    """全局配置。

    默认推理参数会被硬件自动推导值覆盖，再被单模型覆盖覆盖。
    路径字段允许包含 ``~``，读取时通过 ``Path.expanduser`` 展开。
    """

    # 默认推理参数（被硬件自动推导值覆盖，再被单模型覆盖覆盖）
    default_n_ctx: int = 4096
    default_n_gpu_layers: int = 0
    default_n_threads: int = 4
    default_f16_kv: bool = False

    # API 服务
    api_host: str = "127.0.0.1"
    default_port: int = 8000
    api_key: Optional[str] = None  # None 表示不鉴权

    # 模型源
    default_source: str = "modelscope"  # modelscope / huggingface
    models_dir: str = "~/.llmboot/models"

    # 守护进程
    pid_dir: str = "~/.llmboot/run"
    log_dir: str = "~/.llmboot/logs"

    # 单模型覆盖；key 为模型名，如 "qwen2.5-7b-instruct"
    models: dict[str, ModelOverride] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# 配置文件读写
# ---------------------------------------------------------------------------

def get_default_config() -> LlmbotConfig:
    """返回默认配置实例。"""
    return LlmbotConfig()


def load_config() -> LlmbotConfig:
    """读取 YAML 配置文件并返回 :class:`LlmbotConfig`。

    文件不存在时返回默认实例；YAML 解析或字段校验失败时，
    通过 console 打印错误并返回默认配置（不抛异常，保证 CLI 可用）。

    若需要在配置损坏时直接抛异常（例如 ``llmboot config validate`` 命令），
    请改用 :func:`load_config_strict`。
    """
    if not CONFIG_PATH.exists():
        return get_default_config()

    try:
        raw = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as e:
        print_error(f"读取配置文件失败：{CONFIG_PATH}（{e}），使用默认配置")
        return get_default_config()

    if raw is None:
        return get_default_config()
    if not isinstance(raw, dict):
        print_error(f"配置文件根结构应为字典，实际为 {type(raw).__name__}，使用默认配置")
        return get_default_config()

    try:
        return LlmbotConfig.model_validate(raw)
    except Exception as e:  # noqa: BLE001 - 任意校验错误都降级为默认配置
        print_error(f"配置文件校验失败：{e}，使用默认配置")
        return get_default_config()


def load_config_strict() -> LlmbotConfig:
    """严格模式加载配置：YAML 解析或字段校验失败时抛 :class:`ConfigValidationError`。

    与 :func:`load_config` 的区别：
        - 文件不存在：仍返回默认配置（不算错误）；
        - YAML 解析失败 / 根结构非字典 / Pydantic 校验失败：
          抛 ``ConfigValidationError``，包含字段级错误详情。

    供 ``llmboot config validate`` 等需要明确报告配置错误的场景使用。
    """
    if not CONFIG_PATH.exists():
        return get_default_config()

    try:
        raw = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as e:
        raise ConfigValidationError(
            f"配置文件解析失败：{CONFIG_PATH}",
            hint=f"YAML 语法错误：{e}\n运行 llmboot config init 可重置默认配置",
        ) from e

    if raw is None:
        return get_default_config()
    if not isinstance(raw, dict):
        raise ConfigValidationError(
            "配置文件根结构应为字典",
            hint=(
                f"实际为 {type(raw).__name__}，请检查 {CONFIG_PATH} 内容；"
                "运行 llmboot config init 可重置默认配置"
            ),
        )

    try:
        return LlmbotConfig.model_validate(raw)
    except Exception as e:  # noqa: BLE001 - Pydantic 校验失败统一转译
        raise ConfigValidationError(
            "配置文件校验失败",
            hint=f"{e}\n运行 llmboot config validate 查看详细错误，或 llmboot config init 重置默认配置",
        ) from e


def save_config(config: LlmbotConfig) -> Path:
    """把配置写回 YAML 文件，返回写入路径。

    自动确保父目录存在。``config`` 通过 ``model_dump`` 转 dict 再
    ``yaml.safe_dump`` 写入。
    """
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    data = config.model_dump()
    try:
        CONFIG_PATH.write_text(
            yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
    except OSError as e:
        print_error(f"写入配置文件失败：{CONFIG_PATH}（{e}）")
        raise
    return CONFIG_PATH


# ---------------------------------------------------------------------------
# 配置自动生成
# ---------------------------------------------------------------------------

def generate_config(model_name: str, overrides: dict | None = None) -> dict:
    """生成最终推理参数。

    优先级（高到低）：
        CLI overrides > 单模型覆盖 > 硬件自动推导 > 全局默认

    Args:
        model_name: 模型名，如 ``qwen2.5-7b-instruct``（不含量化后缀）。
        overrides: CLI 传入的覆盖参数，仅非 None 字段生效。

    Returns:
        扁平 dict，包含 ``model_path / n_ctx / n_gpu_layers / n_threads /
        f16_kv / port / host / api_key`` 字段。
    """
    # 延迟 import 以避免与 model_manager 形成循环依赖
    from llmboot.core.hardware import detect_hardware, get_recommended_config
    from llmboot.core.model_manager import get_model_path

    overrides = overrides or {}

    # 1. 硬件自动推导值
    hw = detect_hardware()
    hw_cfg = get_recommended_config(hw)

    # 2. 加载用户配置：全局默认 + 该模型的单模型覆盖
    config = load_config()
    model_override = config.models.get(model_name)

    # 3. 合并基础参数：全局默认 ← 硬件推导 ← 单模型覆盖 ← CLI overrides
    #    （优先级由低到高，后者非 None 字段覆盖前者）
    n_ctx = config.default_n_ctx
    n_gpu_layers = config.default_n_gpu_layers
    n_threads = config.default_n_threads
    f16_kv = config.default_f16_kv

    # 硬件自动推导值（覆盖全局默认）
    if hw_cfg.get("n_ctx") is not None:
        n_ctx = hw_cfg["n_ctx"]
    if hw_cfg.get("n_gpu_layers") is not None:
        n_gpu_layers = hw_cfg["n_gpu_layers"]
    if hw_cfg.get("n_threads") is not None:
        n_threads = hw_cfg["n_threads"]
    if hw_cfg.get("f16_kv") is not None:
        f16_kv = hw_cfg["f16_kv"]

    # 单模型覆盖（覆盖硬件推导值）
    if model_override is not None:
        if model_override.n_ctx is not None:
            n_ctx = model_override.n_ctx
        if model_override.n_gpu_layers is not None:
            n_gpu_layers = model_override.n_gpu_layers
        if model_override.n_threads is not None:
            n_threads = model_override.n_threads
        if model_override.f16_kv is not None:
            f16_kv = model_override.f16_kv

    # CLI overrides（最高优先级）
    if overrides.get("n_ctx") is not None:
        n_ctx = overrides["n_ctx"]
    if overrides.get("n_gpu_layers") is not None:
        n_gpu_layers = overrides["n_gpu_layers"]
    if overrides.get("n_threads") is not None:
        n_threads = overrides["n_threads"]
    if overrides.get("f16_kv") is not None:
        f16_kv = overrides["f16_kv"]

    # 4. 端口：CLI overrides > 单模型覆盖 > 全局默认
    port = config.default_port
    if model_override is not None and model_override.port is not None:
        port = model_override.port
    if overrides.get("port") is not None:
        port = overrides["port"]

    # 5. 模型路径：优先本地已下载文件，缺失时给占位路径
    model_path = get_model_path(model_name)
    if model_path is None:
        models_dir = Path(config.models_dir).expanduser()
        model_path = str(models_dir / f"{model_name}__q4_k_m.gguf")

    return {
        "model_path": model_path,
        "n_ctx": n_ctx,
        "n_gpu_layers": n_gpu_layers,
        "n_threads": n_threads,
        "f16_kv": f16_kv,
        "port": port,
        "host": config.api_host,
        "api_key": config.api_key,
    }


# ---------------------------------------------------------------------------
# 配置校验
# ---------------------------------------------------------------------------

def validate_config(
    config: LlmbotConfig, raise_on_error: bool = False
) -> list[str]:
    """校验配置合法性，返回错误信息列表。

    空列表表示合法。校验项：
        - default_port / default_n_ctx / default_n_threads 为正整数；
        - default_source 属于 {modelscope, huggingface}；
        - models_dir / log_dir / pid_dir 可展开为路径；
        - 各 models 覆盖项的端口（若设置）为正整数。

    Args:
        config: 待校验的配置实例。
        raise_on_error: 为 ``True`` 时，发现任何非法字段抛
            :class:`ConfigValidationError`（包含字段级错误详情）；
            为 ``False`` 时（默认）仅返回错误列表，不抛异常。

    Returns:
        错误信息列表，空列表表示配置合法。
    """
    errors: list[str] = []

    if config.default_port <= 0:
        errors.append(f"default_port 必须为正整数，当前为 {config.default_port}")
    if config.default_n_ctx <= 0:
        errors.append(f"default_n_ctx 必须为正整数，当前为 {config.default_n_ctx}")
    if config.default_n_threads <= 0:
        errors.append(
            f"default_n_threads 必须为正整数，当前为 {config.default_n_threads}"
        )

    if config.default_source not in ("modelscope", "huggingface"):
        errors.append(
            f"default_source 必须为 modelscope 或 huggingface，"
            f"当前为 {config.default_source!r}"
        )

    # 路径可展开性检查
    for field_name in ("models_dir", "log_dir", "pid_dir"):
        raw_value = getattr(config, field_name, "")
        try:
            Path(raw_value).expanduser()
        except Exception as e:  # noqa: BLE001
            errors.append(f"{field_name} 无法展开为路径（{raw_value!r}）：{e}")

    # 单模型覆盖端口校验
    for name, mo in config.models.items():
        if mo.port is not None and mo.port <= 0:
            errors.append(
                f"models.{name}.port 必须为正整数，当前为 {mo.port}"
            )
        if mo.n_ctx is not None and mo.n_ctx <= 0:
            errors.append(
                f"models.{name}.n_ctx 必须为正整数，当前为 {mo.n_ctx}"
            )
        if mo.n_threads is not None and mo.n_threads <= 0:
            errors.append(
                f"models.{name}.n_threads 必须为正整数，当前为 {mo.n_threads}"
            )

    if errors and raise_on_error:
        # 把字段级错误拼成多行详情，附在 message 后
        detail = "\n".join(f"  {i}. {m}" for i, m in enumerate(errors, 1))
        raise ConfigValidationError(
            "配置文件校验失败",
            hint=(
                f"发现 {len(errors)} 个问题：\n{detail}\n"
                "运行 llmboot config init 可重置默认配置"
            ),
        )

    return errors


__all__ = [
    "CONFIG_PATH",
    "ModelOverride",
    "LlmbotConfig",
    "get_default_config",
    "load_config",
    "load_config_strict",
    "save_config",
    "generate_config",
    "validate_config",
]
