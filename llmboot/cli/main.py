"""llmboot CLI 主入口。

基于 Typer 构建命令行应用，注册所有子命令。各模块命令已落地实现：
doctor/search/download/list/delete/run/status/stop/restart/logs/config/service。

运行方式：
    python -m llmboot.cli.main --help
    llmboot --help   （安装后）
"""

from __future__ import annotations

import os
import time
from typing import Optional

import typer

from llmboot.utils.console import print_info

# 主应用
app = typer.Typer(
    name="llmboot",
    help="本地AI一键部署工具 - 纯CLI版",
    no_args_is_help=True,
    add_completion=False,
)

# 配置管理子应用
config_app = typer.Typer(help="配置管理：初始化、查看、校验配置文件", no_args_is_help=True)
# 系统服务子应用
service_app = typer.Typer(help="系统服务：注册/卸载开机自启服务", no_args_is_help=True)


# ---------------------------------------------------------------------------
# 基础命令
# ---------------------------------------------------------------------------
@app.command()
def doctor() -> None:
    """检测硬件并输出推荐配置。"""
    from llmboot.core.hardware import (
        detect_hardware,
        get_recommended_config,
        get_recommended_models,
    )
    from llmboot.utils.console import (
        get_console,
        print_hardware_report,
        print_success,
    )

    hw = detect_hardware()
    config = get_recommended_config(hw)
    models = get_recommended_models(hw)

    print_success("硬件检测完成")
    print_hardware_report(hw, config)

    console = get_console()
    console.print()
    console.print("[bold]推荐模型:[/bold]")
    for m in models:
        name = m.get("name", "")
        status = m.get("status", "")
        status_color = "green" if status == "流畅运行" else "yellow"
        console.print(
            f"  \u25b6 {name}  [[{status_color}]{status}[/{status_color}]]"
        )

    console.print()
    console.print(f"[dim]性能预期：{config.get('performance_hint', '')}[/dim]")


@app.command()
def search(
    keyword: str = typer.Argument(..., help="搜索关键词，如 qwen / deepseek"),
    source: str = typer.Option("modelscope", "--source", "-s", help="模型源：modelscope / huggingface"),
) -> None:
    """搜索模型（默认使用 ModelScope 源）。"""
    from llmboot.core.model_manager import search_models
    from llmboot.utils.console import (
        get_console,
        print_error,
        print_info,
    )
    from rich.table import Table

    print_info(f"正在搜索 '{keyword}'（源：{source}）...")
    results = search_models(keyword, source)
    if not results:
        print_error(f"未在 {source} 找到 '{keyword}' 相关模型，或网络异常")
        return

    console = get_console()
    table = Table(title=f"搜索结果（共 {len(results)} 条）", show_lines=False)
    table.add_column("模型名称", style="cyan", overflow="fold")
    table.add_column("量化", style="magenta")
    table.add_column("大小(GB)", justify="right")
    table.add_column("来源", style="green")
    table.add_column("仓库", overflow="fold")
    table.add_column("描述", overflow="fold")

    for m in results:
        table.add_row(
            str(m.get("name", "")),
            str(m.get("quant", "")),
            f"{m.get('size_gb', 0.0):.2f}",
            str(m.get("source", "")),
            str(m.get("repo", "")),
            str(m.get("description", ""))[:60],
        )
    console.print(table)


@app.command()
def download(
    model_spec: str = typer.Argument(..., help="模型标识，如 qwen2.5-7b-instruct:q4_k_m"),
    source: str = typer.Option(
        "modelscope", "--source", "-s", help="模型源：modelscope / huggingface"
    ),
) -> None:
    """下载模型（默认使用 ModelScope 国内源，可用 --source 切换）。"""
    from llmboot.core.error_handler import handle_cli_error
    from llmboot.core.exceptions import LlmbotError
    from llmboot.core.model_manager import download_model
    from llmboot.utils.console import print_info, print_success

    print_info(f"开始下载模型：{model_spec}（源：{source}）")
    try:
        meta = download_model(model_spec, source)
    except LlmbotError as e:
        # 自定义异常：走统一格式化（含 message + hint）
        handle_cli_error(e)
    except Exception as e:  # noqa: BLE001 - 兜底，避免 CLI 崩溃
        handle_cli_error(e)

    size_mb = meta.get("size_bytes", 0) / (1024 * 1024)
    print_success(
        f"下载完成：{meta.get('name')}:{meta.get('quant')} "
        f"({size_mb:.1f} MB)"
    )
    print_info(f"文件路径：{meta.get('file_path')}")


@app.command("list")
def list_models() -> None:
    """列出本地已下载的模型。"""
    from llmboot.core.model_manager import list_local_models
    from llmboot.utils.console import get_console
    from rich.table import Table

    models = list_local_models()
    console = get_console()

    if not models:
        console.print("[dim]暂无本地模型，使用 llmboot download 下载。[/dim]")
        return

    table = Table(title=f"本地模型列表（共 {len(models)} 个）", show_lines=False)
    table.add_column("模型名称", style="cyan", no_wrap=True)
    table.add_column("量化档位", style="magenta")
    table.add_column("大小(MB)", justify="right")
    table.add_column("下载时间", style="dim")
    table.add_column("来源", style="green")
    table.add_column("路径", overflow="fold")

    for m in models:
        size_mb = (m.get("size_bytes") or 0) / (1024 * 1024)
        table.add_row(
            str(m.get("name", "")),
            str(m.get("quant", "")),
            f"{size_mb:.1f}",
            str(m.get("downloaded_at", "")),
            str(m.get("source", "")),
            str(m.get("file_path", "")),
        )
    console.print(table)


@app.command()
def delete(
    model_spec: str = typer.Argument(..., help="模型标识，如 qwen2.5-7b-instruct:q4_k_m"),
) -> None:
    """删除本地模型。"""
    from llmboot.core.model_manager import delete_model
    from llmboot.utils.console import print_success, print_warn

    ok = delete_model(model_spec)
    if ok:
        print_success(f"已删除本地模型：{model_spec}")
    else:
        print_warn(f"本地未找到模型：{model_spec}，无需删除")


# ---------------------------------------------------------------------------
# 推理服务命令
# ---------------------------------------------------------------------------
def _run_server(model_name: str, config: dict, daemon_internal: bool = False) -> None:
    """实际加载引擎并启动 uvicorn 服务。

    前台模式：直接启动，打印启动信息，Ctrl+C 退出。
    daemon-internal 模式：作为 daemon 子进程运行，启动信息与日志写入文件，
    服务运行直到被 stop 命令终止。

    Args:
        model_name: 模型名，仅用于日志输出与提示。
        config: :func:`llmboot.core.config.generate_config` 返回的扁平 dict。
        daemon_internal: 是否为 daemon 子进程模式。
    """
    from llmboot.core.engine import is_engine_available
    from llmboot.core.error_handler import (
        check_port_available,
        handle_cli_error,
    )
    from llmboot.core.exceptions import EngineNotAvailableError, PortInUseError
    from llmboot.api.server import create_app, print_startup_info

    if not is_engine_available():
        # 引擎未安装：抛 EngineNotAvailableError，交由 handle_cli_error 统一处理
        handle_cli_error(
            EngineNotAvailableError(
                "推理引擎 llama-cpp-python 未安装",
                hint=(
                    "CPU 安装：pip install llama-cpp-python\n"
                    "NVIDIA GPU 加速安装参考："
                    "https://github.com/abetlen/llama-cpp-python"
                    "#installation-with-hardware-acceleration"
                ),
            )
        )

    # 端口预检：在创建 app 之前用 socket 检测，避免 uvicorn 启动后才报错
    port = int(config.get("port", 8000))
    host = config.get("host") or "127.0.0.1"
    if not check_port_available(port, host):
        handle_cli_error(
            PortInUseError(
                f"端口 {port} 已被占用",
                hint=(
                    f"请换用其他端口：llmboot run {model_name} --port {port + 1}\n"
                    "或停止占用进程后重试"
                ),
            )
        )

    try:
        app = create_app(config)  # 内部会初始化引擎
    except Exception as e:  # noqa: BLE001 - 引擎加载失败统一兜底
        # 涵盖 ModelNotFoundError / InsufficientVramError / 其它 RuntimeError
        handle_cli_error(e)

    # 延迟 import uvicorn，避免在引擎未安装场景下也成为阻塞
    import uvicorn

    if daemon_internal:
        # daemon 子进程：打印的启动信息也会经 stdout 进入日志文件
        print_startup_info(config)
        # 关闭 uvicorn 默认的彩色日志（写入文件时 ANSI 转义无意义），
        # 使用 logging 默认配置即可。
        uvicorn.run(
            app,
            host=config["host"],
            port=config["port"],
            log_level="info",
            access_log=True,
        )
    else:
        print_startup_info(config)
        uvicorn.run(app, host=config["host"], port=config["port"])


@app.command()
def run(
    model_name: str = typer.Argument(..., help="模型名称，如 qwen2.5-7b-instruct"),
    port: int = typer.Option(8000, "--port", "-p", help="API 服务端口"),
    daemon: bool = typer.Option(False, "--daemon", "-d", help="是否后台常驻运行"),
    ctx: Optional[int] = typer.Option(None, "--ctx", help="上下文长度，如 8192；不传则自动"),
    gpu_layers: Optional[int] = typer.Option(None, "--gpu-layers", help="GPU 卸载层数，-1 表示全卸载"),
    threads: Optional[int] = typer.Option(None, "--threads", help="CPU 线程数，不传则按核心数自动"),
    daemon_internal: bool = typer.Option(
        False,
        "--daemon-internal",
        help="内部参数：daemon 子进程运行模式（用户不直接使用）",
        hidden=True,
    ),
) -> None:
    """启动推理服务（自动加载最优配置并暴露 OpenAI 兼容 API）。"""
    from llmboot.core.config import generate_config
    from llmboot.core.error_handler import handle_cli_error
    from llmboot.core.exceptions import (
        EngineNotAvailableError,
        LlmbotError,
        PortInUseError,
    )
    from llmboot.core.process import is_running, start_daemon, write_pid_file
    from llmboot.core.engine import is_engine_available
    from llmboot.utils.console import (
        print_error,
        print_success,
        print_info,
    )

    # 生成配置（CLI 参数作为 overrides）
    try:
        config = generate_config(
            model_name,
            overrides={
                "n_ctx": ctx,
                "n_gpu_layers": gpu_layers,
                "n_threads": threads,
            },
        )
    except LlmbotError as e:
        handle_cli_error(e)
    except Exception as e:  # noqa: BLE001
        handle_cli_error(e)
    config["port"] = port  # port 单独覆盖

    # ------------------------------------------------------------------
    # 子进程模式：daemon 子进程实际运行服务，写 PID 文件后启动 uvicorn
    # ------------------------------------------------------------------
    if daemon_internal:
        write_pid_file(model_name, os.getpid(), port)
        _run_server(model_name, config, daemon_internal=True)
        return

    # ------------------------------------------------------------------
    # 父进程模式：先检查引擎可用性（避免无意义地拉起子进程）
    # ------------------------------------------------------------------
    if not is_engine_available():
        # 引擎未安装：统一抛 EngineNotAvailableError，给出可执行安装命令
        handle_cli_error(
            EngineNotAvailableError(
                "推理引擎 llama-cpp-python 未安装",
                hint=(
                    "CPU 安装：pip install llama-cpp-python\n"
                    "NVIDIA GPU 加速安装参考："
                    "https://github.com/abetlen/llama-cpp-python"
                    "#installation-with-hardware-acceleration"
                ),
            )
        )

    if daemon:
        # 后台 daemon 模式：启动 detached 子进程
        if is_running(model_name):
            print_error(f"模型 {model_name} 服务已在运行，请先 stop")
            raise typer.Exit(1)
        try:
            pid = start_daemon(model_name, config)
        except PortInUseError as e:
            # 端口被占用：start_daemon 已预检并抛 PortInUseError
            handle_cli_error(e)
        except LlmbotError as e:
            handle_cli_error(e)
        except RuntimeError as e:
            # 子进程启动失败的旧式 RuntimeError
            print_error(str(e))
            raise typer.Exit(1)
        except Exception as e:  # noqa: BLE001
            handle_cli_error(e)
        print_success(f"服务已后台启动，端口 {port}，PID {pid}")
        print_info("日志：llmboot logs -f")
        return

    # ------------------------------------------------------------------
    # 前台模式
    # ------------------------------------------------------------------
    if is_running(model_name):
        print_error(f"模型 {model_name} 服务已在运行，请先 stop")
        raise typer.Exit(1)
    # _run_server 内部已做端口预检、引擎加载异常兜底
    _run_server(model_name, config, daemon_internal=False)


@app.command()
def status() -> None:
    """查看运行中的推理服务状态。"""
    from llmboot.core.process import list_running
    from llmboot.utils.console import get_console, print_info
    from rich.table import Table

    running = list_running()
    if not running:
        print_info("暂无运行中的服务")
        return

    console = get_console()
    table = Table(title=f"运行中的推理服务（共 {len(running)} 个）", show_lines=False)
    table.add_column("模型名称", style="cyan", no_wrap=True)
    table.add_column("PID", justify="right")
    table.add_column("端口", justify="right")
    table.add_column("启动时间", style="dim")
    for item in running:
        table.add_row(
            str(item.get("model_name", "")),
            str(item.get("pid", "")),
            str(item.get("port", "")),
            str(item.get("started_at", "")),
        )
    console.print(table)


@app.command()
def stop(
    model_name: str = typer.Argument(..., help="模型名称，如 qwen2.5-7b-instruct"),
) -> None:
    """停止运行中的推理服务。"""
    from llmboot.core.process import stop_process, is_running
    from llmboot.utils.console import print_error, print_success, print_warn

    if not is_running(model_name):
        print_warn(f"模型 {model_name} 未在运行")
        return
    if stop_process(model_name):
        print_success(f"已停止 {model_name} 服务")
    else:
        print_error(f"停止 {model_name} 失败")


@app.command()
def restart(
    model_name: str = typer.Argument(..., help="模型名称，如 qwen2.5-7b-instruct"),
) -> None:
    """重启推理服务。

    实现：读取 PID 文件中的端口 -> stop -> 用同端口 + 同模型默认配置
    通过 ``start_daemon`` 重新拉起。如果原服务未运行，则提示用户直接 run。
    """
    from llmboot.core.process import (
        is_running,
        stop_process,
        start_daemon,
        _read_pid_file,
    )
    from llmboot.core.config import generate_config
    from llmboot.core.engine import is_engine_available
    from llmboot.core.error_handler import handle_cli_error
    from llmboot.core.exceptions import EngineNotAvailableError, LlmbotError
    from llmboot.utils.console import print_error, print_info, print_success, print_warn

    if not is_engine_available():
        # 引擎未安装：统一抛 EngineNotAvailableError，给出可执行安装命令
        handle_cli_error(
            EngineNotAvailableError(
                "推理引擎 llama-cpp-python 未安装",
                hint=(
                    "CPU 安装：pip install llama-cpp-python\n"
                    "NVIDIA GPU 加速安装参考："
                    "https://github.com/abetlen/llama-cpp-python"
                    "#installation-with-hardware-acceleration"
                ),
            )
        )

    # 读 PID 文件拿 port（在 stop 之前读，否则文件会被删）
    data = _read_pid_file(model_name)
    port = (data or {}).get("port")

    if not is_running(model_name):
        print_warn(f"模型 {model_name} 未在运行，将直接以默认配置启动")
    else:
        if not stop_process(model_name):
            print_error(f"停止 {model_name} 失败，放弃重启")
            raise typer.Exit(1)
        print_success(f"已停止 {model_name}，正在重启...")

    # 重新生成配置；若有原端口则沿用
    try:
        config = generate_config(model_name)
    except LlmbotError as e:
        handle_cli_error(e)
    except Exception as e:  # noqa: BLE001
        handle_cli_error(e)
    if port is not None:
        config["port"] = int(port)

    try:
        pid = start_daemon(model_name, config)
    except LlmbotError as e:
        # 端口被占用等 LlmbotError 子类：统一格式化
        handle_cli_error(e)
    except RuntimeError as e:
        # 子进程启动失败的旧式 RuntimeError
        print_error(str(e))
        raise typer.Exit(1)
    except Exception as e:  # noqa: BLE001
        handle_cli_error(e)
    print_success(f"服务已重新后台启动，端口 {config['port']}，PID {pid}")
    print_info("日志：llmboot logs -f")


@app.command()
def logs(
    model_name: Optional[str] = typer.Argument(
        None, help="模型名称；不指定时列出可用的日志文件"
    ),
    follow: bool = typer.Option(False, "-f", "--follow", help="是否实时跟踪日志输出"),
    lines: int = typer.Option(100, "-n", "--lines", help="输出最后 N 行"),
) -> None:
    """查看推理服务日志。"""
    from llmboot.core.process import get_log_file, LOG_DIR
    from llmboot.utils.console import get_console, print_error, print_info

    console = get_console()

    # 未指定模型名：列出可用的日志文件
    if model_name is None:
        if not LOG_DIR.exists():
            print_info("暂无日志文件")
            return
        log_files = sorted(LOG_DIR.glob("*.log"))
        if not log_files:
            print_info("暂无日志文件")
            return
        print_info(f"可用日志文件（{LOG_DIR}）：")
        for lf in log_files:
            size_kb = lf.stat().st_size / 1024
            console.print(f"  \u25b6 {lf.stem}  [dim]({size_kb:.1f} KB)[/dim]")
        console.print("[dim]使用 `llmboot logs <模型名>` 查看具体日志[/dim]")
        return

    log_file = get_log_file(model_name)
    if not log_file.exists():
        print_error(f"日志文件不存在：{log_file}")
        raise typer.Exit(1)

    # follow=False：输出最后 N 行
    if not follow:
        try:
            all_lines = log_file.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError as e:
            print_error(f"读取日志失败：{e}")
            raise typer.Exit(1)
        tail = all_lines[-lines:] if len(all_lines) > lines else all_lines
        for ln in tail:
            console.print(ln, highlight=False, markup=False)
        return

    # follow=True：循环读取新内容（每 0.5s），Ctrl+C 退出
    print_info(f"实时跟踪日志：{log_file}（Ctrl+C 退出）")
    try:
        with open(log_file, "r", encoding="utf-8", errors="replace") as f:
            # 先输出当前已有内容的最后 N 行
            all_lines = f.read().splitlines()
            tail = all_lines[-lines:] if len(all_lines) > lines else all_lines
            for ln in tail:
                console.print(ln, highlight=False, markup=False)
            # 然后持续跟踪
            while True:
                line = f.readline()
                if line:
                    # 去掉行末换行，console.print 会自动加
                    console.print(line.rstrip("\n"), highlight=False, markup=False)
                else:
                    time.sleep(0.5)
    except KeyboardInterrupt:
        console.print("\n[dim]已停止跟踪[/dim]")


# ---------------------------------------------------------------------------
# 配置管理子命令
# ---------------------------------------------------------------------------
@config_app.command("init")
def config_init() -> None:
    """生成默认配置文件到 ~/.llmboot/config.yaml。"""
    from llmboot.core.config import CONFIG_PATH, get_default_config, save_config
    from llmboot.utils.console import print_error, print_info, print_success

    if CONFIG_PATH.exists():
        overwrite = typer.confirm(
            f"配置文件已存在：{CONFIG_PATH}，是否覆盖？",
            default=False,
        )
        if not overwrite:
            print_info("已取消，未做任何修改")
            return

    try:
        path = save_config(get_default_config())
    except OSError as e:
        print_error(f"写入配置文件失败：{e}")
        raise typer.Exit(code=1)

    print_success(f"已生成默认配置文件：{path}")


@config_app.command("show")
def config_show() -> None:
    """查看当前生效配置。"""
    from pathlib import Path

    from llmboot.core.config import CONFIG_PATH, load_config
    from llmboot.core.hardware import detect_hardware, get_recommended_config
    from llmboot.utils.console import get_console
    from rich.table import Table
    from rich.tree import Tree

    config = load_config()
    hw = detect_hardware()
    hw_cfg = get_recommended_config(hw)

    console = get_console()

    # 全局配置表
    table = Table(title="当前生效配置", show_lines=False)
    table.add_column("配置项", style="cyan", no_wrap=True)
    table.add_column("值", overflow="fold")
    table.add_row("配置文件路径", str(CONFIG_PATH))
    table.add_row("默认 n_ctx", str(config.default_n_ctx))
    table.add_row("默认 n_gpu_layers", str(config.default_n_gpu_layers))
    table.add_row("默认 n_threads", str(config.default_n_threads))
    table.add_row("默认 f16_kv", str(config.default_f16_kv))
    table.add_row("API host", config.api_host)
    table.add_row("默认端口", str(config.default_port))
    table.add_row("API Key", "（未设置，不鉴权）" if config.api_key is None else "***")
    table.add_row("默认模型源", config.default_source)
    table.add_row("模型目录", str(Path(config.models_dir).expanduser()))
    table.add_row("PID 目录", str(Path(config.pid_dir).expanduser()))
    table.add_row("日志目录", str(Path(config.log_dir).expanduser()))
    console.print(table)

    # 硬件自动推导值（参考）
    console.print()
    hw_tree = Tree("[bold]硬件自动推导值（参考）[/bold]")
    hw_tree.add(f"[cyan]GPU[/cyan]: {hw.get('gpu_name', '')} ({hw.get('vram_gb', 0.0):.1f}GB)")
    hw_tree.add(f"[cyan]n_ctx[/cyan]: {hw_cfg.get('n_ctx')}")
    n_gpu = hw_cfg.get("n_gpu_layers", 0)
    if n_gpu == -1:
        offload_desc = "全量 GPU 卸载"
    elif n_gpu == 0:
        offload_desc = "纯 CPU 推理"
    else:
        offload_desc = f"部分 GPU 卸载（{n_gpu} 层）"
    hw_tree.add(f"[cyan]n_gpu_layers[/cyan]: {n_gpu}（{offload_desc}）")
    hw_tree.add(f"[cyan]n_threads[/cyan]: {hw_cfg.get('n_threads')}")
    hw_tree.add(f"[cyan]f16_kv[/cyan]: {hw_cfg.get('f16_kv')}")
    hw_tree.add(f"[cyan]性能预期[/cyan]: {hw_cfg.get('performance_hint', '')}")
    console.print(hw_tree)

    # 单模型覆盖
    console.print()
    if not config.models:
        console.print("[dim]暂无单模型覆盖配置。[/dim]")
    else:
        mo_table = Table(title=f"单模型覆盖（共 {len(config.models)} 个）", show_lines=False)
        mo_table.add_column("模型名", style="cyan", no_wrap=True)
        mo_table.add_column("n_ctx", justify="right")
        mo_table.add_column("n_gpu_layers", justify="right")
        mo_table.add_column("n_threads", justify="right")
        mo_table.add_column("f16_kv", justify="center")
        mo_table.add_column("port", justify="right")
        mo_table.add_column("extra_args", overflow="fold")
        for name, mo in config.models.items():
            mo_table.add_row(
                name,
                _fmt_opt(mo.n_ctx),
                _fmt_opt(mo.n_gpu_layers),
                _fmt_opt(mo.n_threads),
                _fmt_opt(mo.f16_kv),
                _fmt_opt(mo.port),
                str(mo.extra_args) if mo.extra_args else "",
            )
        console.print(mo_table)


@config_app.command("validate")
def config_validate() -> None:
    """校验配置文件合法性。"""
    from llmboot.core.config import load_config_strict, validate_config
    from llmboot.core.error_handler import handle_cli_error
    from llmboot.core.exceptions import LlmbotError
    from llmboot.utils.console import print_success

    try:
        # strict 模式：YAML 解析 / Pydantic 校验失败直接抛 ConfigValidationError
        config = load_config_strict()
        # 字段级校验：raise_on_error=True 时非法字段抛 ConfigValidationError
        validate_config(config, raise_on_error=True)
    except LlmbotError as e:
        # ConfigValidationError 也是 LlmbotError：走统一格式化（含 hint）
        handle_cli_error(e)
    except Exception as e:  # noqa: BLE001
        handle_cli_error(e)

    print_success("配置校验通过")


def _fmt_opt(value) -> str:
    """格式化可选字段：None 显示为空串。"""
    return "" if value is None else str(value)


# ---------------------------------------------------------------------------
# 系统服务子命令
# ---------------------------------------------------------------------------
@service_app.command("install")
def service_install(
    model_name: str = typer.Argument(..., help="模型名称，如 qwen2.5-7b-instruct"),
    port: int = typer.Option(8000, "--port", "-p", help="API 服务端口"),
    autostart: bool = typer.Option(
        True,
        "--autostart/--no-autostart",
        help="是否开机自启",
    ),
    method: str = typer.Option(
        "auto",
        "--method",
        help="Windows: auto/run/task；Linux: systemd；macOS: launchd",
    ),
) -> None:
    """注册为系统服务（开机自启）。"""
    from llmboot.core.service import install_service, is_service_installed
    from llmboot.utils.console import print_error, print_info, print_success

    if is_service_installed(model_name):
        print_error(f"{model_name} 服务已注册，请先 uninstall")
        raise typer.Exit(1)
    try:
        result = install_service(model_name, port, autostart, method)
    except (RuntimeError, ValueError) as e:
        print_error(str(e))
        raise typer.Exit(1)
    print_success(
        f"服务已注册（平台：{result['platform']}，方式：{result['method']}）"
    )
    if result.get("autostarted"):
        print_info("已启用开机自启")
    print_info(f"配置文件：{result['path']}")
    print_info(f"启动命令：{result['command']}")


@service_app.command("uninstall")
def service_uninstall(
    model_name: Optional[str] = typer.Argument(
        None, help="要卸载的模型名，不指定则卸载全部"
    ),
) -> None:
    """卸载系统服务。"""
    from llmboot.core.service import uninstall_service
    from llmboot.utils.console import print_error, print_success, print_warn

    result = uninstall_service(model_name)
    if result["uninstalled"]:
        print_success(
            f"已卸载 {len(result['uninstalled'])} 个服务："
            f"{', '.join(result['uninstalled'])}"
        )
    else:
        print_warn("无已注册的服务")
    for err in result["errors"]:
        print_error(err)


@service_app.command("list")
def service_list() -> None:
    """列出所有已注册的系统服务。"""
    from llmboot.core.service import list_services
    from llmboot.utils.console import get_console, print_info
    from rich.table import Table

    services = list_services()
    if not services:
        print_info("暂无已注册的系统服务")
        return

    console = get_console()
    table = Table(
        title=f"已注册系统服务（共 {len(services)} 个）", show_lines=False
    )
    table.add_column("模型名称", style="cyan", no_wrap=True)
    table.add_column("平台", style="magenta")
    table.add_column("方式", style="green")
    table.add_column("端口", justify="right")
    table.add_column("自启", justify="center")
    table.add_column("注册时间", style="dim")
    for s in services:
        table.add_row(
            str(s.get("model_name", "")),
            str(s.get("platform", "")),
            str(s.get("method", "")),
            str(s.get("port", "")),
            "是" if s.get("autostart") else "否",
            str(s.get("installed_at", "")),
        )
    console.print(table)


# 注册子应用
app.add_typer(config_app, name="config", help="配置管理：初始化、查看、校验配置文件")
app.add_typer(service_app, name="service", help="系统服务：注册/卸载开机自启服务")


def main() -> None:
    """CLI 入口函数（供 python -m 调用）。"""
    app()


if __name__ == "__main__":
    main()
