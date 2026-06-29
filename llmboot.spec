# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：生成 Windows 单文件可执行程序。

打包命令：pyinstaller llmboot.spec
输出：dist/llmboot.exe

说明：
- 单文件模式（EXE 直接包含 binaries/datas，不 split()），生成单个 exe
- llama-cpp-python 是可选依赖，**不打包进 exe**（用户按需安装 GPU 版本）
- 打包后的 exe 在 llama-cpp-python 未安装时应正常工作（引擎不可用时友好提示）
- hiddenimports 列上 llmboot 所有子模块，避免动态 import 在打包后丢失
- 用 upx 压缩减小体积（如系统有 upx）
"""

block_cipher = None

a = Analysis(
    ['llmboot/cli/main.py'],
    pathex=[],
    binaries=[],
    datas=[
        # 打包内置数据（如有模板、默认配置等）。当前无内置数据文件。
    ],
    hiddenimports=[
        # llmboot 包自身及所有子模块（CLI 通过延迟 import 加载，需显式声明）
        'llmboot',
        'llmboot.cli',
        'llmboot.cli.main',
        'llmboot.core',
        'llmboot.core.hardware',
        'llmboot.core.config',
        'llmboot.core.model_manager',
        'llmboot.core.engine',
        'llmboot.core.process',
        'llmboot.core.service',
        'llmboot.core.exceptions',
        'llmboot.core.error_handler',
        'llmboot.api',
        'llmboot.api.server',
        'llmboot.utils',
        'llmboot.utils.console',
        # 第三方依赖（确保打包进去，部分模块 PyInstaller 静态分析可能漏检）
        'typer',
        'click',
        'rich',
        'pydantic',
        'pydantic._internal._validators',
        'yaml',
        'psutil',
        'fastapi',
        'uvicorn',
        'uvicorn.logging',
        'uvicorn.loops',
        'uvicorn.loops.auto',
        'uvicorn.protocols',
        'uvicorn.protocols.http',
        'uvicorn.protocols.http.auto',
        'uvicorn.protocols.websockets',
        'uvicorn.protocols.websockets.auto',
        'uvicorn.lifespan',
        'uvicorn.lifespan.on',
        'httpx',
        'tqdm',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[
        # 在 exe 启动最早期强制 stdout/stderr 为 UTF-8，
        # 避免 Windows 中文系统下 rich 输出 ℹ/✓/✗ 等 Unicode 字符报 UnicodeEncodeError
        'scripts/pyi_runtime_hook.py',
    ],
    excludes=[
        # 排除不必要的大模块，减小体积
        'matplotlib', 'numpy', 'pandas', 'scipy', 'PIL', 'tkinter',
        # llama-cpp-python 是可选依赖，不打包进 exe
        'llama_cpp',
        'llama',
        # 测试与开发依赖
        'pytest', 'pytest_cov', 'sphinx',
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='llmboot',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,  # CLI 工具保留控制台窗口
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    # icon='assets/llmboot.ico',  # 如有图标可加
)
