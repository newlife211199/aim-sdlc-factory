"""Tài khoản Claude Code mà CẢ tool dùng cho mọi lệnh `claude -p` (Trợ lý AI, AI lập danh sách
tập, MuseAI).

Mỗi tài khoản là một thư mục cấu hình Claude Code riêng (biến `CLAUDE_CONFIG_DIR`), ví dụ
`~/.claude-work`. Admin chọn ĐÚNG MỘT tài khoản trong Cài đặt; tool chỉ chạy bằng tài khoản đó,
không bao giờ tự chuyển sang tài khoản khác (kể cả khi hết lượt hay mất đăng nhập — khi đó báo lỗi
rõ để admin xử lý). Mặc định: `VIDEO_TOOL_CLAUDE_CONFIG_DIR` hoặc `~/.claude`.

`~/.claude` (mặc định của máy) chạy KHÔNG đặt CLAUDE_CONFIG_DIR — đúng như gõ `claude` trong
Terminal; đặt biến này thành ~/.claude sẽ đọc chỗ lưu đăng nhập khác.

Cấu hình: data/claude_profiles.json — chỉ tên + đường dẫn thư mục, không có mật khẩu/token:
  {"profiles": [{"id", "name", "config_dir"}], "active": id}

Thêm tài khoản: trong Terminal chạy `CLAUDE_CONFIG_DIR=~/.claude-ten-moi claude auth login`
rồi bấm "Quét lại máy" trong Cài đặt.
"""
import json
import os
import re
import subprocess
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(BASE, "data", "claude_profiles.json")
HOME = os.path.expanduser("~")
DEFAULT_DIR = os.path.join(HOME, ".claude")
PREFERRED_DIR = os.environ.get("VIDEO_TOOL_CLAUDE_CONFIG_DIR") or DEFAULT_DIR   # tài khoản mặc định của tool
_lock = threading.Lock()

# Lỗi do tài khoản (hết lượt, mất đăng nhập) — để báo admin, KHÔNG để đổi tài khoản.
ACCOUNT_ERROR = re.compile(
    r"usage limit|limit reached|hit your limit|rate.?limit|quota|out of (extra )?usage|credit|"
    r"/login|not logged in|log ?in again|please run|oauth|token.{0,20}expir|authenticat|"
    r"invalid api key|unauthori[sz]ed|\b401\b|\b429\b", re.I)


class ProfileError(Exception):
    pass


def _norm_dir(path):
    p = os.path.abspath(os.path.expanduser(str(path or "").strip()))
    return p.rstrip("/") or p


def _short(path):
    return "~" + path[len(HOME):] if path.startswith(HOME + "/") or path == HOME else path


def _pid(path):
    if path == DEFAULT_DIR:
        return "main"
    name = re.sub(r"[^a-z0-9]+", "-", os.path.basename(path).lower().lstrip(".")).strip("-")
    return name or "p"


def detect_dirs():
    """Các thư mục cấu hình Claude Code có trên máy: ~/.claude và ~/.claude-* (có dấu vết dùng)."""
    found = []
    try:
        names = sorted(os.listdir(HOME))
    except OSError:
        return found
    for n in names:
        if n != ".claude" and not n.startswith(".claude-"):
            continue
        p = os.path.join(HOME, n)
        if not os.path.isdir(p):
            continue
        if p == DEFAULT_DIR or any(os.path.exists(os.path.join(p, f))
                                   for f in (".claude.json", ".credentials.json", "settings.json", "projects")):
            found.append(p)
    return found


def _default_name(path, i):
    if path == DEFAULT_DIR:
        return "Tài khoản chính"
    m = re.search(r"(\d+)$", path)
    return f"Tài khoản {m.group(1)}" if m else f"Tài khoản {i}"


def _default_active(profs):
    pref = next((p for p in profs if p["config_dir"] == PREFERRED_DIR), None)
    return (pref or profs[0])["id"]


def _fresh():
    dirs = detect_dirs() or [DEFAULT_DIR]
    profs = [{"id": _pid(d), "name": _default_name(d, i + 1), "config_dir": d} for i, d in enumerate(dirs)]
    return {"profiles": profs, "active": _default_active(profs)}


def _clean(cfg):
    seen, profs = set(), []
    for p in cfg.get("profiles") or []:
        if not isinstance(p, dict):
            continue
        d = _norm_dir(p.get("config_dir"))
        if not d or d in {x["config_dir"] for x in profs}:
            continue
        pid = str(p.get("id") or _pid(d))[:40]
        while pid in seen:
            pid += "x"
        seen.add(pid)
        profs.append({"id": pid, "name": str(p.get("name") or _short(d)).strip()[:40] or _short(d),
                      "config_dir": d})
    if not profs:
        return _fresh()
    ids = [p["id"] for p in profs]
    return {"profiles": profs,
            "active": cfg.get("active") if cfg.get("active") in ids else _default_active(profs)}


def load():
    with _lock:
        try:
            with open(PATH) as f:
                return _clean(json.load(f))
        except (OSError, ValueError):
            cfg = _fresh()
            _write(cfg)
            return cfg


def _write(cfg):
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    tmp = PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(tmp, PATH)


def _save(cfg):
    cfg = _clean(cfg)
    with _lock:
        _write(cfg)
    return cfg


def set_active(pid):
    """Admin chọn tài khoản cho cả tool."""
    cfg = load()
    if pid not in {p["id"] for p in cfg["profiles"]}:
        raise ProfileError("Không có tài khoản này trong danh sách.")
    cfg["active"] = pid
    return _save(cfg)


def add(path):
    d = _norm_dir(path)
    if not os.path.isdir(d):
        raise ProfileError(f"Không có thư mục {_short(d)} trên máy này.")
    cfg = load()
    if d not in {p["config_dir"] for p in cfg["profiles"]}:
        cfg["profiles"].append({"id": _pid(d), "name": _default_name(d, len(cfg["profiles"]) + 1),
                                "config_dir": d})
    return _save(cfg)


def rescan():
    """Thêm các thư mục ~/.claude* mới thấy trên máy (không đổi tài khoản đang dùng)."""
    cfg = load()
    have = {p["config_dir"] for p in cfg["profiles"]}
    for d in detect_dirs():
        if d not in have:
            cfg["profiles"].append({"id": _pid(d), "name": _default_name(d, len(cfg["profiles"]) + 1),
                                    "config_dir": d})
    return _save(cfg)


def public(cfg=None):
    cfg = cfg or load()
    return dict(cfg, profiles=[dict(p, path=_short(p["config_dir"]), default=p["config_dir"] == DEFAULT_DIR)
                               for p in cfg["profiles"]])


def active():
    """Tài khoản cả tool đang dùng. Thư mục đã mất → lỗi, không thay bằng tài khoản khác."""
    cfg = load()
    prof = next(p for p in cfg["profiles"] if p["id"] == cfg["active"])
    if not os.path.isdir(prof["config_dir"]):
        raise ProfileError(f"Thư mục của {prof['name']} ({_short(prof['config_dir'])}) không còn trên "
                           "máy — admin chọn lại tài khoản trong Cài đặt.")
    return prof


def env_for(profile):
    """Biến môi trường cho tiến trình `claude` chạy bằng tài khoản này."""
    env = dict(os.environ)
    # Server có thể được bật từ trong một phiên Claude Code — không để tiến trình con nhận nhầm
    for k in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_CHILD_SESSION"):
        env.pop(k, None)
    d = _norm_dir(profile["config_dir"])
    if d == DEFAULT_DIR:
        env.pop("CLAUDE_CONFIG_DIR", None)
    else:
        env["CLAUDE_CONFIG_DIR"] = d
    return env


def account_error(text):
    return bool(ACCOUNT_ERROR.search(str(text or "")))


def account_hint(profile, text):
    """Thêm câu hướng dẫn khi lỗi là do tài khoản (hết lượt / mất đăng nhập)."""
    if not account_error(text):
        return str(text)
    return (f"{text} — Tài khoản Claude đang dùng là {profile['name']}. Chờ tài khoản hồi lượt, "
            f"đăng nhập lại (CLAUDE_CONFIG_DIR={_short(profile['config_dir'])} claude auth login) "
            "hoặc admin chọn tài khoản khác trong Cài đặt.")


def status_one(profile, exe):
    out = {"id": profile["id"], "logged_in": False}
    if not exe:
        return dict(out, error="Không tìm thấy lệnh claude")
    if not os.path.isdir(profile["config_dir"]):
        return dict(out, error="Thư mục không còn trên máy")
    try:
        r = subprocess.run([exe, "auth", "status"], capture_output=True, text=True, timeout=20,
                           env=env_for(profile), cwd=tempfile.gettempdir())
        data = json.loads(r.stdout)
    except subprocess.TimeoutExpired:
        return dict(out, error="Kiểm tra quá 20 giây")
    except (OSError, ValueError):
        return dict(out, error="Không đọc được trạng thái đăng nhập")
    return dict(out, logged_in=bool(data.get("loggedIn")), email=data.get("email") or "",
                plan=data.get("subscriptionType") or "", method=data.get("authMethod") or "",
                expires=data.get("loginExpiresAt") or "")


def status_all(exe):
    profs = load()["profiles"]
    with ThreadPoolExecutor(max_workers=max(1, min(6, len(profs)))) as ex:
        return list(ex.map(lambda p: status_one(p, exe), profs))
