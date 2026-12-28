"""Helper đa nền tảng (macOS/Linux + Windows) để tạo và dừng tiến trình con."""
import os
import signal
import subprocess


def spawn_kwargs(detached: bool = True, no_window: bool = True) -> dict:
    """Trả về kwargs phù hợp cho subprocess.Popen trên POSIX và Windows."""
    if os.name == "nt":
        flags = 0
        if detached:
            flags |= getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
        if no_window:
            flags |= getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        return {"creationflags": flags} if flags else {}
    return {"start_new_session": True} if detached else {}


def kill_tree(pid: int, force: bool = False) -> None:
    """Dừng tiến trình theo PID cùng toàn bộ tiến trình con của nó."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return
    if pid <= 0:
        return
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
                **spawn_kwargs(detached=False, no_window=True),
            )
            return
        except (OSError, subprocess.SubprocessError):
            pass
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
        return

    sig = signal.SIGKILL if force else signal.SIGTERM
    try:
        os.killpg(pid, sig)
    except (OSError, ProcessLookupError):
        try:
            os.kill(pid, sig)
        except OSError:
            pass
