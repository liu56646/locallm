"""llmboot 统一异常层次定义。

所有自定义异常均继承自 :class:`LlmbotError`，携带两类信息：
    - ``message``：错误描述（中文，面向用户）
    - ``hint``：可执行的恢复建议（中文，给出具体命令或下一步动作）

CLI 层通过 :func:`llmboot.core.error_handler.format_error` 把这些异常
统一格式化为带 ``✗`` / ``💡`` 前缀的友好提示，避免直接打印 traceback。

设计要点：
    - 异常类不依赖任何第三方库，避免循环导入；
    - 仅持有字符串字段，不在异常对象上挂载复杂状态；
    - 子类只覆盖 ``__init__`` 接收场景化参数，构造标准 message/hint。
"""

from __future__ import annotations


class LlmbotError(Exception):
    """所有 llmboot 异常基类。

    Args:
        message: 错误描述，中文，简明说明发生了什么。
        hint: 恢复建议，中文，给出具体可执行的命令或下一步动作；可空。

    Attributes:
        message: 错误描述。
        hint: 恢复建议（可能为空串）。
    """

    def __init__(self, message: str, hint: str = "") -> None:
        super().__init__(message)
        self.message: str = message
        self.hint: str = hint

    def __str__(self) -> str:  # pragma: no cover - 仅供调试
        return self.message


class ModelNotFoundError(LlmbotError):
    """模型未下载 / 不存在。"""


class EngineNotAvailableError(LlmbotError):
    """推理引擎未安装 / 不可用。"""


class InsufficientVramError(LlmbotError):
    """显存不足以加载该模型。"""


class PortInUseError(LlmbotError):
    """端口被占用。"""


class DownloadError(LlmbotError):
    """下载失败 / 中断 / 网络异常。"""


class ConfigValidationError(LlmbotError):
    """配置文件非法 / 校验失败。"""


class GpuDriverError(LlmbotError):
    """GPU 驱动异常 / nvidia-smi 不可用。"""


__all__ = [
    "LlmbotError",
    "ModelNotFoundError",
    "EngineNotAvailableError",
    "InsufficientVramError",
    "PortInUseError",
    "DownloadError",
    "ConfigValidationError",
    "GpuDriverError",
]
