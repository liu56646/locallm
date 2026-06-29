"""进程管理模块。

负责推理服务的进程生命周期管理，包括：

- 后台常驻（daemon）子进程的启动与停止；
- 基于 PID 文件的运行状态查询；
- 多服务状态列举；
- 日志文件路径管理。

PID 文件目录：``~/.llmboot/run/``，命名 ``{model_name}.pid``。
日志文件目录：``~/.llmboot/logs/``，命名 ``{model_name}.log``。

PID 文件内容采用 JSON 格式，包含字段：
    ``pid`` / ``port`` / ``model_name`` / ``started_at``（ISO 字符串）。

跨平台进程管理统一使用 psutil，避免 Windows 与 POSIX 在信号语义上的差异。
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

import psutil

from llmboot.core.exceptions import PortInUseError
from llmboot.core.error_handler import check_port_available

# ---------------------------------------------------------------------------
# 目录常量
# ---------------------------------------------------------------------------

PID_DIR: Path = Path.home() / ".llmboot" / "run"
LOG_DIR: Path = Path.home() / ".llmboot" / "logs"


# ---------------------------------------------------------------------------
# 路径工具
# ---------------------------------------------------------------------------

def get_pid_file(model_name: str) -> Path:
    """返回 ``{pid_dir}/{model_name}.pid`` 路径。"""
    return PID_DIR / f"{model_name}.pid"


def get_log_file(model_name: str) -> Path:
    """返回 ``{log_dir}/{model_name}.log`` 路径。"""
    return LOG_DIR / f"{model_name}.log"


def _ensure_pid_dir() -> None:
    """确保 PID 目录存在。"""
    PID_DIR.mkdir(parents=True, exist_ok=True)


def _ensure_log_dir() -> None:
    """确保日志目录存在。"""
    LOG_DIR.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------------
# PID 文件读写
# ---------------------------------------------------------------------------

def write_pid_file(model_name: str, pid: int, port: int) -> None:
    """写入 PID 文件（JSON 格式，含 started_at 时间戳）。

    自动确保 PID 目录存在。
    """
    _ensure_pid_dir()
    payload = {
        "pid": int(pid),
        "port": int(port),
        "model_name": model_name,
        "started_at": datetime.now().isoformat(timespec="seconds"),
    }
    get_pid_file(model_name).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def remove_pid_file(model_name: str) -> None:
    """删除 PID 文件（不存在不报错）。"""
    try:
        get_pid_file(model_name).unlink()
    except FileNotFoundError:
        pass


def _read_pid_file(model_name: str) -> Optional[dict]:
    """读取 PID 文件并返回字典；文件不存在或解析失败返回 None。"""
    pf = get_pid_file(model_name)
    if not pf.exists():
        return None
    try:
        data = json.loads(pf.read_text(encoding="utf-8"))
        if isinstance(data, dict) and "pid" in data:
            return data
    except (OSError, json.JSONDecodeError):
        # 损坏的 PID 文件视作不存在
        pass
    return None


# ---------------------------------------------------------------------------
# 运行状态查询
# ---------------------------------------------------------------------------

def is_running(model_name: str) -> bool:
    """检查指定模型的服务是否在运行。

    读取 PID 文件，用 ``psutil.pid_exists`` 检查进程存活。
    PID 文件不存在或进程已死则返回 False；进程已死时清理过期 PID 文件。
    """
    data = _read_pid_file(model_name)
    if data is None:
        return False
    pid = data.get("pid")
    if not isinstance(pid, int):
        remove_pid_file(model_name)
        return False
    if psutil.pid_exists(pid):
        return True
    # 进程已死，清理过期 PID 文件
    remove_pid_file(model_name)
    return False


def get_running_pid(model_name: str) -> Optional[int]:
    """返回运行中 PID，未运行返回 None。"""
    if not is_running(model_name):
        return None
    data = _read_pid_file(model_name)
    return data.get("pid") if data else None


def list_running() -> list[dict]:
    """列出所有运行中的服务。

    扫描 ``pid_dir`` 下所有 ``.pid`` 文件，返回形如
    ``[{"model_name": str, "pid": int, "port": int, "started_at": str}, ...]``
    的列表。已死的 PID 文件会被跳过并清理。
    """
    if not PID_DIR.exists():
        return []
    results: list[dict] = []
    for pf in sorted(PID_DIR.glob("*.pid")):
        try:
            data = json.loads(pf.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            # 损坏的 PID 文件直接清理
            try:
                pf.unlink()
            except OSError:
                pass
            continue
        if not isinstance(data, dict):
            continue
        pid = data.get("pid")
        if not isinstance(pid, int) or not psutil.pid_exists(pid):
            # 进程已死，清理
            try:
                pf.unlink()
            except OSError:
                pass
            continue
        results.append({
            "model_name": str(data.get("model_name", pf.stem)),
            "pid": int(pid),
            "port": int(data.get("port", 0)),
            "started_at": str(data.get("started_at", "")),
        })
    return results


# ---------------------------------------------------------------------------
# 进程启停
# ---------------------------------------------------------------------------

def stop_process(model_name: str) -> bool:
    """停止指定模型的后台进程。

    读 PID，用 psutil 取进程，发送终止信号：
    - Windows: ``proc.kill()``（POSIX 信号不可用）；
    - POSIX: ``proc.terminate()`` 后 ``wait(timeout=5)``，超时再 ``kill()``。

    成功后删除 PID 文件。返回是否成功停止。
    进程不存在或已死返回 False。
    """
    data = _read_pid_file(model_name)
    if data is None:
        return False
    pid = data.get("pid")
    if not isinstance(pid, int):
        remove_pid_file(model_name)
        return False
    if not psutil.pid_exists(pid):
        remove_pid_file(model_name)
        return False

    try:
        proc = psutil.Process(pid)
    except psutil.NoSuchProcess:
        remove_pid_file(model_name)
        return False

    try:
        # 同时终止子进程（uvicorn worker 等）
        children = proc.children(recursive=True)
        if sys.platform.startswith("win"):
            # Windows 无 SIGTERM 语义，直接 kill
            proc.kill()
            for child in children:
                try:
                    child.kill()
                except psutil.NoSuchProcess:
                    pass
            proc.wait(timeout=5)
        else:
            proc.terminate()
            for child in children:
                try:
                    child.terminate()
                except psutil.NoSuchProcess:
                    pass
            try:
                proc.wait(timeout=5)
            except psutil.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
    except psutil.NoSuchProcess:
        # 在终止过程中进程已退出，视作成功
        pass
    except Exception:  # noqa: BLE001 - 其它异常视作失败
        remove_pid_file(model_name)
        return False

    remove_pid_file(model_name)
    return True


def start_daemon(model_name: str, config: dict) -> int:
    """以守护进程方式启动服务。

    父进程通过 ``subprocess.Popen`` 重新调用自身（
    ``python -m llmboot.cli.main run <model> ... --daemon-internal``），detached。

    父进程职责：
        1. （调用方应先 ``is_running`` 检查，本函数不再重复检查）
        2. 用 ``subprocess.Popen`` 启动子进程，Windows 上组合
           ``CREATE_NO_WINDOW | DETACHED_PROCESS``，POSIX 上用 ``start_new_session=True``；
        3. 等待 0.5s 确认子进程存活，读取其 PID 写入 PID 文件；
        4. 返回子进程 PID。

    Args:
        model_name: 模型名。
        config: :func:`llmboot.core.config.generate_config` 返回的扁平 dict，
            必须包含 ``port`` / ``n_ctx`` / ``n_gpu_layers`` / ``n_threads`` 字段。

    Returns:
        子进程 PID。

    Raises:
        PortInUseError: 指定端口已被占用。
        RuntimeError: 子进程启动后立即退出（启动失败）。
    """
    _ensure_log_dir()

    port = int(config.get("port", 8000))

    # 端口占用预检：在拉起子进程前用 socket 绑定测试，
    # 避免子进程启动后 uvicorn 才报错导致日志噪音。
    host = config.get("host") or "127.0.0.1"
    if not check_port_available(port, host):
        raise PortInUseError(
            f"端口 {port} 已被占用",
            hint=(
                f"请换用其他端口：llmboot run {model_name} --port {port + 1}\n"
                "或停止占用进程后重试"
            ),
        )

    n_ctx = config.get("n_ctx")
    n_gpu_layers = config.get("n_gpu_layers")
    n_threads = config.get("n_threads")

    cmd = [
        sys.executable,
        "-m", "llmboot.cli.main",
        "run", model_name,
        "--port", str(port),
        "--daemon-internal",
    ]
    if n_ctx is not None:
        cmd.extend(["--ctx", str(n_ctx)])
    if n_gpu_layers is not None:
        cmd.extend(["--gpu-layers", str(n_gpu_layers)])
    if n_threads is not None:
        cmd.extend(["--threads", str(n_threads)])

    # 日志文件：子进程 stdout/stderr 重定向到此文件
    log_file = get_log_file(model_name)
    try:
        log_fp = open(log_file, "a", encoding="utf-8", buffering=1)
    except OSError as e:
        raise RuntimeError(f"无法打开日志文件 {log_file}：{e}") from e

    popen_kwargs: dict = {
        "stdout": log_fp,
        "stderr": subprocess.STDOUT,
        "stdin": subprocess.DEVNULL,
        "close_fds": True,
    }

    if sys.platform.startswith("win"):
        # Windows: CREATE_NO_WINDOW=0x08000000, DETACHED_PROCESS=0x00000008
        CREATE_NO_WINDOW = 0x08000000
        DETACHED_PROCESS = 0x00000008
        popen_kwargs["creationflags"] = CREATE_NO_WINDOW | DETACHED_PROCESS
    else:
        popen_kwargs["start_new_session"] = True

    try:
        proc = subprocess.Popen(cmd, **popen_kwargs)
    except OSError as e:
        log_fp.close()
        raise RuntimeError(f"启动守护进程失败：{e}") from e

    pid = proc.pid

    # 等待一小段时间确认子进程存活
    import time
    time.sleep(0.5)
    if proc.poll() is not None:
        # 子进程已退出
        log_fp.close()
        raise RuntimeError(
            f"守护进程启动后立即退出（exit code={proc.returncode}），"
            f"请查看日志：{log_file}"
        )

    # 写入 PID 文件
    write_pid_file(model_name, pid, port)
    # 注意：log_fp 不能在这里 close，否则子进程的 stdout 会被关闭。
    # 但父进程持有的 fd 在父进程退出时会自动关闭，子进程已 dup 了写入端，
    # 因此安全。这里显式 close 父进程侧的 fd（不影响子进程）。
    log_fp.close()

    return pid


__all__ = [
    "PID_DIR",
    "LOG_DIR",
    "get_pid_file",
    "get_log_file",
    "is_running",
    "get_running_pid",
    "list_running",
    "write_pid_file",
    "remove_pid_file",
    "stop_process",
    "start_daemon",
]
