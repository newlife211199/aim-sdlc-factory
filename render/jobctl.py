"""Dừng một lượt dựng video đang chạy (v1.5, Hoang 09/11/2026: "cho phép dừng khi đang tạo video").

Luồng dựng (run_auto) gắn job_id vào thread bằng bind(); mọi tiến trình con chạy qua popen()/run()
được ghi lại theo job, mỗi tiến trình một process group riêng. cancel(job_id) đánh dấu job đã dừng
và kill cả nhóm (claude -p + MCP con, ffmpeg…); các điểm check() trong pipeline ném Cancelled.
Gọi ngoài một job (chat, đăng bài…) thì popen()/run() hoạt động như subprocess bình thường."""
import contextvars
import os
import subprocess
import threading

from render import proc_ctl

_local = threading.local()
_lock = threading.Lock()
_cancelled = set()
_procs = {}  # job_id -> set(Popen)

CANCEL_MSG = "Đã dừng theo yêu cầu"


class Cancelled(Exception):
    def __init__(self, msg=CANCEL_MSG):
        super().__init__(msg)


def bind(job_id):
    _local.job = job_id


def current():
    return getattr(_local, "job", None)


def wrap(fn):
    """Bọc hàm chạy trong thread khác (ThreadPoolExecutor) để giữ job_id và contextvars của thread gọi."""
    jid = current()
    ctx = contextvars.copy_context()

    def inner(*a, **kw):
        bind(jid)
        try:
            return ctx.run(fn, *a, **kw)
        finally:
            bind(None)
    return inner


def is_cancelled(job_id=None):
    jid = job_id or current()
    return bool(jid) and jid in _cancelled


def check(job_id=None):
    if is_cancelled(job_id):
        raise Cancelled()


def _kill(proc):
    proc_ctl.kill_tree(proc.pid, force=True)
    try:
        if proc.poll() is None:
            proc.kill()
    except OSError:
        pass


def cancel(job_id):
    """Đánh dấu dừng + kill mọi tiến trình con đang chạy của job. Trả số tiến trình đã kill."""
    with _lock:
        _cancelled.add(job_id)
        procs = list(_procs.get(job_id, ()))
    for p in procs:
        if p.poll() is None:
            _kill(p)
    return len(procs)


def forget(job_id):
    with _lock:
        _procs.pop(job_id, None)


def popen(cmd, **kw):
    """subprocess.Popen; trong một job thì chạy ở nhóm tiến trình riêng và được ghi lại để dừng."""
    jid = current()
    if not jid:
        return subprocess.Popen(cmd, **kw)
    check(jid)
    for k, v in proc_ctl.spawn_kwargs().items():
        kw.setdefault(k, v)
    p = subprocess.Popen(cmd, **kw)
    with _lock:
        _procs.setdefault(jid, set()).add(p)
        late = jid in _cancelled
    if late:
        _kill(p)
    return p


def done(proc):
    jid = current()
    if jid:
        with _lock:
            _procs.get(jid, set()).discard(proc)


def run(cmd, input=None, timeout=None, check=False, capture_output=False, text=False, **kw):
    """Như subprocess.run nhưng dừng được theo job. Job bị dừng → ném Cancelled."""
    if capture_output:
        kw["stdout"] = kw["stderr"] = subprocess.PIPE
    if input is not None:
        kw["stdin"] = subprocess.PIPE
    p = popen(cmd, text=text, **kw)
    try:
        try:
            out, err = p.communicate(input, timeout=timeout)
        except subprocess.TimeoutExpired:
            _kill(p)
            p.communicate()
            raise
    finally:
        done(p)
    if is_cancelled():
        raise Cancelled()
    if check and p.returncode:
        raise subprocess.CalledProcessError(p.returncode, cmd, out, err)
    return subprocess.CompletedProcess(cmd, p.returncode, out, err)
