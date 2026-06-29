"""系统服务化模块。

负责把推理服务注册为系统后台服务（开机自启），支持三平台：

- **Windows**：
    - 注册表 Run 键（``HKCU\\...\\Run``，用户级，无需管理员权限，默认方式）；
    - 计划任务（``schtasks``，更正规，需要管理员权限可选）。
- **Linux**：systemd 用户级 unit（``~/.config/systemd/user/llmboot-<model>.service``）。
- **macOS**：launchd LaunchAgent（``~/Library/LaunchAgents/com.llmboot.<model>.plist``）。

所有已注册服务的元数据存放在 ``~/.llmboot/services/<model_name>.json``，
卸载时读取此文件获取清理所需信息（注册表值名 / unit 文件路径 / plist 路径等）。

跨平台注册表操作仅使用 ``winreg`` 标准库（不依赖 pywin32）。
"""

from __future__ import annotations

import json
import platform
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional


# ---------------------------------------------------------------------------
# 目录与常量
# ---------------------------------------------------------------------------

SERVICES_DIR: Path = Path.home() / ".llmboot" / "services"

# Windows 注册表 Run 键路径（用户级，无需管理员权限）
_WIN_RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
# 注册表值名前缀，最终值名为 ``llmboot_<model_name>``
_WIN_VALUE_PREFIX = "llmboot_"
# 计划任务名前缀
_WIN_TASK_PREFIX = "llmboot_"


# ---------------------------------------------------------------------------
# 平台检测
# ---------------------------------------------------------------------------

def _get_platform() -> str:
    """返回当前平台标识：``windows`` / ``linux`` / ``macos`` / ``unknown``。"""
    system = platform.system()
    if system == "Windows":
        return "windows"
    if system == "Linux":
        return "linux"
    if system == "Darwin":
        return "macos"
    return "unknown"


# ---------------------------------------------------------------------------
# 元数据文件读写
# ---------------------------------------------------------------------------

def _ensure_services_dir() -> None:
    """确保服务元数据目录存在。"""
    SERVICES_DIR.mkdir(parents=True, exist_ok=True)


def _get_meta_file(model_name: str) -> Path:
    """返回某模型的服务元数据文件路径 ``{services_dir}/{model_name}.json``。"""
    return SERVICES_DIR / f"{model_name}.json"


def _write_meta(meta: dict) -> Path:
    """写入服务元数据 JSON，返回路径。"""
    _ensure_services_dir()
    path = _get_meta_file(meta["model_name"])
    path.write_text(
        json.dumps(meta, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return path


def _read_meta(model_name: str) -> Optional[dict]:
    """读取服务元数据，文件不存在或损坏返回 None。"""
    path = _get_meta_file(model_name)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and "model_name" in data:
            return data
    except (OSError, json.JSONDecodeError):
        pass
    return None


def _remove_meta(model_name: str) -> None:
    """删除服务元数据文件（不存在不报错）。"""
    try:
        _get_meta_file(model_name).unlink()
    except FileNotFoundError:
        pass


# ---------------------------------------------------------------------------
# 启动命令构造
# ---------------------------------------------------------------------------

def _get_pythonw_exe() -> str:
    """返回无控制台窗口的 Python 解释器路径。

    Windows 上优先使用同目录下的 ``pythonw.exe``；找不到则回退到当前解释器。
    POSIX 系统直接返回当前解释器。
    """
    if sys.platform.startswith("win"):
        exe = sys.executable
        # python.exe -> pythonw.exe
        cand = Path(exe).with_name("pythonw.exe")
        if cand.exists():
            return str(cand)
        return exe
    return sys.executable


def _build_start_command(model_name: str, port: int) -> str:
    """构造后台启动命令字符串。

    命令格式：``<pythonw> -m llmboot.cli.main run <model> --port <port> --daemon``

    ``--daemon`` 模式下父进程会拉起 detached 子进程后立即退出，
    适合被注册表 Run 键 / schtasks / systemd / launchd 调用。
    """
    python_exe = _get_pythonw_exe()
    # 用引号包裹解释器路径，避免路径含空格
    return (
        f'"{python_exe}" -m llmboot.cli.main run '
        f'{model_name} --port {int(port)} --daemon'
    )


# ---------------------------------------------------------------------------
# 公共接口
# ---------------------------------------------------------------------------

def install_service(
    model_name: str,
    port: int = 8000,
    autostart: bool = True,
    method: str = "auto",
) -> dict:
    """注册系统服务。

    自动检测平台并选择实现：
        - Windows：``method=auto/run`` -> 注册表 Run 键；``method=task`` -> schtasks；
        - Linux：systemd 用户级 unit；
        - macOS：launchd LaunchAgent。

    Args:
        model_name: 模型名，如 ``qwen2.5-7b-instruct``。
        port: 服务端口。
        autostart: 是否立即启用自启（Windows Run 键本身就是开机自启，
            此参数对 Run 键无额外动作；task/systemd/launchd 会触发对应 start）。
        method: 安装方式（``auto`` / ``run`` / ``task``，仅 Windows 生效）。

    Returns:
        ``{"platform": str, "method": str, "path": str, "autostarted": bool,
           "command": str, "model_name": str, "port": int}``

    Raises:
        RuntimeError: 平台不支持或注册失败。
    """
    pf = _get_platform()
    if pf == "windows":
        return _install_windows(model_name, port, autostart, method)
    if pf == "linux":
        return _install_linux(model_name, port, autostart)
    if pf == "macos":
        return _install_macos(model_name, port, autostart)
    raise RuntimeError(f"不支持的平台：{platform.system()}")


def uninstall_service(model_name: Optional[str] = None) -> dict:
    """卸载系统服务。

    Args:
        model_name: 要卸载的模型名。``None`` 时卸载所有已注册服务。

    Returns:
        ``{"uninstalled": [list of model names], "errors": [list of error messages]}``
    """
    if model_name is not None:
        targets = [model_name]
    else:
        # 扫描元数据目录，列出所有已注册模型
        targets = []
        if SERVICES_DIR.exists():
            for mf in sorted(SERVICES_DIR.glob("*.json")):
                targets.append(mf.stem)

    uninstalled: list[str] = []
    errors: list[str] = []
    for name in targets:
        try:
            done = _uninstall_one(name)
            if done:
                uninstalled.append(name)
        except Exception as e:  # noqa: BLE001 - 卸载要尽可能继续
            errors.append(f"{name}: {e}")
    return {"uninstalled": uninstalled, "errors": errors}


def list_services() -> list[dict]:
    """列出所有已注册的系统服务（扫描 ``~/.llmboot/services/*.json``）。"""
    results: list[dict] = []
    if not SERVICES_DIR.exists():
        return results
    for mf in sorted(SERVICES_DIR.glob("*.json")):
        try:
            data = json.loads(mf.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(data, dict):
            results.append(data)
    return results


def is_service_installed(model_name: str) -> bool:
    """检查是否已注册（仅检查元数据文件是否存在）。"""
    return _get_meta_file(model_name).exists()


def _uninstall_one(model_name: str) -> bool:
    """卸载单个模型的服务。

    Returns:
        True 表示实际执行了卸载（元数据存在并已清理）；
        False 表示该模型未注册（无操作）。
    """
    meta = _read_meta(model_name)
    if meta is None:
        # 元数据不存在，视作未注册，无操作
        return False
    pf = meta.get("platform", _get_platform())
    method = meta.get("method", "")
    if pf == "windows":
        _uninstall_windows(model_name, method, meta)
    elif pf == "linux":
        _uninstall_linux(model_name)
    elif pf == "macos":
        _uninstall_macos(model_name, meta)
    # 删除元数据文件
    _remove_meta(model_name)
    return True


# ---------------------------------------------------------------------------
# Windows 实现
# ---------------------------------------------------------------------------

def _install_windows(
    model_name: str,
    port: int,
    autostart: bool,
    method: str,
) -> dict:
    """Windows 服务注册。

    - ``method=auto`` 或 ``run``：注册表 Run 键（默认，无需管理员）。
    - ``method=task``：计划任务（``schtasks``，更适合长期运行）。

    注册表 Run 键本身就是开机自启；``autostart=False`` 时仅注册但不影响
    开机自启行为（Run 键要么有要么无，无法"注册但不自启"）。
    此种情况下仍写入元数据，并在返回中标记 ``autostarted=False``。

    Args:
        method: ``auto`` / ``run`` / ``task``。

    Raises:
        RuntimeError: 注册失败。
        ValueError: method 取值非法。
    """
    command = _build_start_command(model_name, port)

    if method not in ("auto", "run", "task"):
        raise ValueError(f"不支持的 Windows 安装方式：{method!r}（可选 auto/run/task）")

    # 选择实际方式：auto -> run
    actual_method = "run" if method in ("auto", "run") else "task"

    if actual_method == "run":
        path = _win_install_run_key(model_name, command)
    else:
        path = _win_install_schtasks(model_name, command)

    meta = {
        "platform": "windows",
        "method": "run_key" if actual_method == "run" else "schtasks",
        "model_name": model_name,
        "port": int(port),
        "command": command,
        "installed_at": datetime.now().isoformat(timespec="seconds"),
        "autostart": bool(autostart),
        "value_name": f"{_WIN_VALUE_PREFIX}{model_name}",
        "task_name": f"{_WIN_TASK_PREFIX}{model_name}",
    }
    meta_path = _write_meta(meta)

    autostarted = bool(autostart)
    return {
        "platform": "windows",
        "method": meta["method"],
        "path": str(meta_path),
        "autostarted": autostarted,
        "command": command,
        "model_name": model_name,
        "port": int(port),
    }


def _win_install_run_key(model_name: str, command: str) -> str:
    """写注册表 Run 键，返回键路径描述。"""
    import winreg  # 仅 Windows 可用

    value_name = f"{_WIN_VALUE_PREFIX}{model_name}"
    try:
        # 打开 HKCU\Software\Microsoft\Windows\CurrentVersion\Run（不存在则创建）
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, _WIN_RUN_KEY_PATH, 0,
                                 winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, value_name, 0, winreg.REG_SZ, command)
    except PermissionError as e:
        raise RuntimeError(
            f"无法写入注册表 Run 键（权限不足）：{e}\n"
            f"请确认当前用户对 HKCU\\{_WIN_RUN_KEY_PATH} 有写权限。"
        ) from e
    except OSError as e:
        raise RuntimeError(f"写注册表 Run 键失败：{e}") from e
    return f"HKCU\\{_WIN_RUN_KEY_PATH}\\{value_name}"


def _win_install_schtasks(model_name: str, command: str) -> str:
    """创建计划任务，返回任务名。"""
    task_name = f"{_WIN_TASK_PREFIX}{model_name}"
    cmd = [
        "schtasks", "/create",
        "/tn", task_name,
        "/tr", command,
        "/sc", "onlogon",
        "/rl", "limited",
        "/f",
    ]
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError as e:
        raise RuntimeError(
            "找不到 schtasks 命令，请确认系统为 Windows 且 PATH 正常"
        ) from e
    if result.returncode != 0:
        raise RuntimeError(
            f"schtasks 创建失败（exit={result.returncode}）："
            f"{result.stderr.strip() or result.stdout.strip()}"
        )
    return task_name


def _uninstall_windows(model_name: str, method: str, meta: dict) -> None:
    """Windows 卸载：根据 method 清理注册表值或计划任务。"""
    if method == "schtasks":
        task_name = meta.get("task_name") or f"{_WIN_TASK_PREFIX}{model_name}"
        _win_uninstall_schtasks(task_name)
    else:
        # 默认 / run_key
        value_name = meta.get("value_name") or f"{_WIN_VALUE_PREFIX}{model_name}"
        _win_uninstall_run_key(value_name)


def _win_uninstall_run_key(value_name: str) -> None:
    """删除注册表 Run 键下的指定值。"""
    import winreg

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            _WIN_RUN_KEY_PATH,
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            winreg.DeleteValue(key, value_name)
    except FileNotFoundError:
        # 键或值不存在，视作已清理
        pass
    except PermissionError as e:
        raise RuntimeError(
            f"无法删除注册表值（权限不足）：{e}"
        ) from e
    except OSError as e:
        raise RuntimeError(f"删除注册表值失败：{e}") from e


def _win_uninstall_schtasks(task_name: str) -> None:
    """删除计划任务。"""
    cmd = ["schtasks", "/delete", "/tn", task_name, "/f"]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    except FileNotFoundError as e:
        raise RuntimeError("找不到 schtasks 命令") from e
    # 任务不存在也算成功（已清理）
    if result.returncode != 0:
        msg = (result.stderr or result.stdout or "").strip()
        if "cannot find" in msg.lower() or "找不到" in msg or "does not exist" in msg.lower():
            return
        raise RuntimeError(
            f"schtasks 删除失败（exit={result.returncode}）：{msg}"
        )


# ---------------------------------------------------------------------------
# Linux systemd 实现
# ---------------------------------------------------------------------------

def _install_linux(model_name: str, port: int, autostart: bool) -> dict:
    """Linux systemd 用户级 unit 注册。"""
    unit_dir = Path.home() / ".config" / "systemd" / "user"
    unit_dir.mkdir(parents=True, exist_ok=True)
    unit_file = unit_dir / f"llmboot-{model_name}.service"

    python_exe = sys.executable
    exec_start = (
        f"{python_exe} -m llmboot.cli.main run "
        f"{model_name} --port {int(port)} --daemon-internal"
    )
    unit_content = (
        "[Unit]\n"
        f"Description=llmboot inference service for {model_name}\n"
        "After=network.target\n"
        "\n"
        "[Service]\n"
        "Type=simple\n"
        f"ExecStart={exec_start}\n"
        "Restart=on-failure\n"
        "RestartSec=5\n"
        "\n"
        "[Install]\n"
        "WantedBy=default.target\n"
    )
    unit_file.write_text(unit_content, encoding="utf-8")

    # daemon-reload + enable
    subprocess.run(
        ["systemctl", "--user", "daemon-reload"],
        check=False,
        capture_output=True,
    )
    subprocess.run(
        ["systemctl", "--user", "enable", f"llmboot-{model_name}.service"],
        check=False,
        capture_output=True,
    )
    autostarted = False
    if autostart:
        r = subprocess.run(
            ["systemctl", "--user", "start", f"llmboot-{model_name}.service"],
            check=False,
            capture_output=True,
        )
        autostarted = (r.returncode == 0)

    meta = {
        "platform": "linux",
        "method": "systemd",
        "model_name": model_name,
        "port": int(port),
        "command": exec_start,
        "installed_at": datetime.now().isoformat(timespec="seconds"),
        "autostart": bool(autostart),
        "unit_file": str(unit_file),
    }
    meta_path = _write_meta(meta)
    return {
        "platform": "linux",
        "method": "systemd",
        "path": str(meta_path),
        "autostarted": autostarted,
        "command": exec_start,
        "model_name": model_name,
        "port": int(port),
    }


def _uninstall_linux(model_name: str) -> None:
    """Linux systemd 卸载。"""
    unit_name = f"llmboot-{model_name}.service"
    subprocess.run(
        ["systemctl", "--user", "disable", "--now", unit_name],
        check=False,
        capture_output=True,
    )
    unit_file = Path.home() / ".config" / "systemd" / "user" / unit_name
    if unit_file.exists():
        unit_file.unlink()
    subprocess.run(
        ["systemctl", "--user", "daemon-reload"],
        check=False,
        capture_output=True,
    )


# ---------------------------------------------------------------------------
# macOS launchd 实现
# ---------------------------------------------------------------------------

def _install_macos(model_name: str, port: int, autostart: bool) -> dict:
    """macOS launchd LaunchAgent 注册。"""
    agents_dir = Path.home() / "Library" / "LaunchAgents"
    agents_dir.mkdir(parents=True, exist_ok=True)
    plist_file = agents_dir / f"com.llmboot.{model_name}.plist"

    python_exe = sys.executable
    program_args = [
        python_exe,
        "-m", "llmboot.cli.main",
        "run", model_name,
        "--port", str(int(port)),
        "--daemon-internal",
    ]
    # 用 plistlib 生成标准 plist
    import plistlib
    plist_data = {
        "Label": f"com.llmboot.{model_name}",
        "ProgramArguments": program_args,
        "RunAtLoad": bool(autostart),
        "KeepAlive": False,
        "StandardOutPath": str(Path.home() / ".llmboot" / "logs" / f"{model_name}.log"),
        "StandardErrorPath": str(Path.home() / ".llmboot" / "logs" / f"{model_name}.log"),
    }
    with open(plist_file, "wb") as f:
        plistlib.dump(plist_data, f)

    command = " ".join(program_args)
    autostarted = False
    if autostart:
        r = subprocess.run(
            ["launchctl", "load", str(plist_file)],
            check=False,
            capture_output=True,
        )
        autostarted = (r.returncode == 0)

    meta = {
        "platform": "macos",
        "method": "launchd",
        "model_name": model_name,
        "port": int(port),
        "command": command,
        "installed_at": datetime.now().isoformat(timespec="seconds"),
        "autostart": bool(autostart),
        "plist_file": str(plist_file),
        "label": f"com.llmboot.{model_name}",
    }
    meta_path = _write_meta(meta)
    return {
        "platform": "macos",
        "method": "launchd",
        "path": str(meta_path),
        "autostarted": autostarted,
        "command": command,
        "model_name": model_name,
        "port": int(port),
    }


def _uninstall_macos(model_name: str, meta: dict) -> None:
    """macOS launchd 卸载。"""
    plist_file = meta.get("plist_file")
    if not plist_file:
        plist_file = str(
            Path.home() / "Library" / "LaunchAgents" / f"com.llmboot.{model_name}.plist"
        )
    plist_path = Path(plist_file)
    if plist_path.exists():
        subprocess.run(
            ["launchctl", "unload", str(plist_path)],
            check=False,
            capture_output=True,
        )
        try:
            plist_path.unlink()
        except OSError:
            pass


__all__ = [
    "SERVICES_DIR",
    "install_service",
    "uninstall_service",
    "list_services",
    "is_service_installed",
]
