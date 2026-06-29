# -*- coding: utf-8 -*-
"""PyInstaller 运行时 hook：强制 stdout/stderr 使用 UTF-8 编码。

PyInstaller 打包后的 exe 在 Windows 中文系统下默认使用 GBK 编码，
而 llmboot 的 rich 输出包含 ℹ、✓、✗ 等 Unicode 字符，会触发
UnicodeEncodeError。此 hook 在 exe 启动最早期将标准流切换为 UTF-8。

通过 spec 文件 runtime_hooks=['scripts/pyi_runtime_hook.py'] 引入。
"""

import sys

for _stream_name in ("stdout", "stderr", "stdin"):
    _stream = getattr(sys, _stream_name, None)
    if _stream is None:
        continue
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        # 某些流（如被重定向到文件）可能不支持 reconfigure，忽略
        pass
