"""终端输出格式化工具。

基于 rich 库封装统一的终端输出样式，包含成功 / 错误 / 信息 / 警告提示，
以及硬件信息树形输出和模型列表表格输出，保证全 CLI 输出风格一致。
"""

from __future__ import annotations

from typing import Any

from rich.console import Console
from rich.table import Table
from rich.tree import Tree

# 全局 Console 实例，避免重复创建
_console: Console | None = None


def get_console() -> Console:
    """返回全局 rich Console 实例（懒加载单例）。"""
    global _console
    if _console is None:
        _console = Console()
    return _console


def print_success(msg: str) -> None:
    """输出成功信息（绿色 ✓ 前缀）。"""
    get_console().print(f"[bold green]\u2713[/bold green] {msg}")


def print_error(msg: str) -> None:
    """输出错误信息（红色 ✗ 前缀）。"""
    get_console().print(f"[bold red]\u2717[/bold red] {msg}")


def print_info(msg: str) -> None:
    """输出普通信息（蓝色 ℹ 前缀）。"""
    get_console().print(f"[bold blue]\u2139[/bold blue] {msg}")


def print_warn(msg: str) -> None:
    """输出警告信息（黄色 ⚠ 前缀）。"""
    get_console().print(f"[bold yellow]\u26a0[/bold yellow] {msg}")


def print_hardware_report(hw: dict, config: dict | None = None) -> None:
    """以树形结构输出硬件检测报告。

    Args:
        hw: detect_hardware() 返回的扁平硬件字典，包含
            cpu_physical_cores / cpu_logical_cores / memory_gb /
            gpu_type / gpu_name / vram_gb 等字段。
        config: 可选，get_recommended_config() 返回的推荐配置字典。
            传入时会在树末尾追加"推荐配置"分支。
    """
    console = get_console()
    tree = Tree("\U0001f50d 硬件检测报告")

    physical = hw.get("cpu_physical_cores", 0)
    logical = hw.get("cpu_logical_cores", 0)
    tree.add(f"[cyan]CPU[/cyan]: {physical}核 {logical}线程")

    mem_gb = hw.get("memory_gb", 0.0)
    tree.add(f"[cyan]内存[/cyan]: {mem_gb:.1f}GB")

    gpu_type = hw.get("gpu_type", "cpu")
    gpu_name = hw.get("gpu_name", "") or ""
    vram_gb = hw.get("vram_gb", 0.0)
    if gpu_type == "cpu":
        tree.add("[cyan]GPU[/cyan]: 仅 CPU（未检测到独立显卡）")
    else:
        tree.add(f"[cyan]GPU[/cyan]: {gpu_name} ({vram_gb:.1f}GB 显存)")

    if config is not None:
        n_ctx = config.get("n_ctx", 2048)
        n_gpu_layers = config.get("n_gpu_layers", 0)
        quant = str(config.get("recommended_quant", "q4_k_m")).upper()
        if n_gpu_layers == -1:
            offload_desc = "全量GPU卸载"
        elif n_gpu_layers == 0:
            offload_desc = "纯CPU推理"
        else:
            offload_desc = f"部分GPU卸载({n_gpu_layers}层)"
        tree.add(
            f"[cyan]推荐配置[/cyan]: {quant}量化, "
            f"{offload_desc}, 上下文{n_ctx}"
        )

    console.print(tree)


def print_model_list(models: list) -> None:
    """以表格形式输出本地模型列表。

    Args:
        models: 模型信息字典列表，预期每个元素至少包含 name / quant / size_mb 字段。
    """
    console = get_console()
    table = Table(title="本地模型列表", show_lines=False)
    table.add_column("模型名称", style="cyan", no_wrap=True)
    table.add_column("量化档位", style="magenta")
    table.add_column("大小(MB)", justify="right")
    table.add_column("路径", overflow="fold")

    if not models:
        console.print("[dim]暂无本地模型，使用 llmboot download 下载。[/dim]")
        return

    for m in models:
        table.add_row(
            str(m.get("name", "")),
            str(m.get("quant", "")),
            str(m.get("size_mb", "")),
            str(m.get("path", "")),
        )

    console.print(table)


__all__ = [
    "get_console",
    "print_success",
    "print_error",
    "print_info",
    "print_warn",
    "print_hardware_report",
    "print_model_list",
]
