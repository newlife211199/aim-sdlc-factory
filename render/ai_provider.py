"""Lớp gọi AI CLI dùng chung cho toàn Xưởng video (v3.5).

Hỗ trợ 2 provider cục bộ (không cần paid API key):
  - `claude`: Claude Code CLI (`claude -p`), dùng profile chọn trong Cài đặt (`render/claude_profiles.py`).
  - `agy`:    Antigravity CLI (`agy -p`), dùng đăng nhập sẵn của Antigravity trên máy.

Kế thừa ngữ cảnh qua `contextvars` (`use(provider, agy_model)`) — tự động đi theo cả các thread
chạy song song thông qua `jobctl.wrap()`.
"""
import base64
import contextlib
import contextvars
import json
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import time

from render import claude_profiles, jobctl

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROVIDERS = ("claude", "agy")
CLAUDE_ALIASES = ("sonnet", "opus", "haiku")
MODEL_RE = re.compile(r"^[a-zA-Z0-9._:/-]{1,80}$")

_ctx_provider = contextvars.ContextVar("vtf_ai_provider", default=None)
_ctx_agy_model = contextvars.ContextVar("vtf_agy_model", default=None)

_agy_models_cache = {"at": 0.0, "models": [], "error": ""}


class ProviderError(Exception):
    def __init__(self, status, msg):
        super().__init__(msg)
        self.status = status


def _db_path():
    data = os.environ.get("VIDEO_TOOL_DATA_DIR") or os.path.join(BASE, "data")
    return os.path.join(data, "video_tool.db")


def db_defaults():
    """Đọc ai_provider & agy_model mặc định từ bảng settings (fallback về env/claude)."""
    prov = os.environ.get("VIDEO_TOOL_AI_PROVIDER", "claude")
    amod = os.environ.get("VIDEO_TOOL_AGY_MODEL", "")
    path = _db_path()
    if os.path.exists(path):
        try:
            con = sqlite3.connect(path, timeout=5)
            rows = dict(con.execute(
                "SELECT key, value FROM settings WHERE key IN ('ai_provider', 'agy_model')"
            ).fetchall())
            con.close()
            if rows.get("ai_provider") in PROVIDERS:
                prov = rows["ai_provider"]
            if rows.get("agy_model") is not None:
                amod = str(rows["agy_model"]).strip()
        except sqlite3.Error:
            pass
    return prov if prov in PROVIDERS else "claude", amod


def default_provider_from_db():
    return db_defaults()[0]


def claude_bin():
    for c in (os.environ.get("VIDEO_TOOL_CLAUDE_BIN"), shutil.which("claude"),
              os.path.expanduser("~/.local/bin/claude"), "/opt/homebrew/bin/claude", "/usr/local/bin/claude"):
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return None


def agy_bin():
    for c in (os.environ.get("VIDEO_TOOL_AGY_BIN"), shutil.which("agy"),
              os.path.expanduser("~/.local/bin/agy"), "/opt/homebrew/bin/agy", "/usr/local/bin/agy"):
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return None


def valid_model(val):
    return isinstance(val, str) and bool(MODEL_RE.match(val.strip()))


@contextlib.contextmanager
def use(provider=None, agy_model=None):
    """Đặt provider / agy_model cho luồng hiện tại (và các thread con qua jobctl.wrap)."""
    t1 = _ctx_provider.set(provider if provider in PROVIDERS else _ctx_provider.get())
    t2 = _ctx_agy_model.set(str(agy_model).strip() if agy_model is not None else _ctx_agy_model.get())
    try:
        yield
    finally:
        _ctx_provider.reset(t1)
        _ctx_agy_model.reset(t2)


def current_provider(default=None):
    p = _ctx_provider.get()
    if p in PROVIDERS:
        return p
    if default in PROVIDERS:
        return default
    return db_defaults()[0]


def current_agy_model(default=None):
    m = _ctx_agy_model.get()
    if m is not None:
        return m
    if default is not None:
        return str(default).strip()
    return db_defaults()[1]


def _image_content_claude(prompt, images):
    content = [{"type": "text", "text": prompt}]
    for label, path in images:
        try:
            with open(path, "rb") as f:
                data = base64.b64encode(f.read()).decode()
        except OSError:
            continue
        content.append({"type": "text", "text": label})
        content.append({"type": "image",
                        "source": {"type": "base64", "media_type": "image/jpeg", "data": data}})
    msg = {"type": "user", "message": {"role": "user", "content": content}}
    return json.dumps(msg, ensure_ascii=False) + "\n"


def _strip_json_fence(text):
    s = str(text or "").strip()
    if not s:
        return None
    try:
        v = json.loads(s)
        if isinstance(v, dict):
            return v
    except (ValueError, TypeError):
        pass
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", s, re.S)
    if m:
        try:
            v = json.loads(m.group(1))
            if isinstance(v, dict):
                return v
        except (ValueError, TypeError):
            pass
    # Fallback: tìm JSON object lớn nhất từ '{' đầu tiên đến '}' cuối cùng
    i, j = s.find("{"), s.rfind("}")
    if 0 <= i < j:
        try:
            v = json.loads(s[i:j + 1])
            if isinstance(v, dict):
                return v
        except (ValueError, TypeError):
            pass
    return None


def parse_agy_json(stdout, schema=None):
    """Bóc dict theo schema từ đầu ra `--output-format json` của Antigravity CLI."""
    text = str(stdout or "").strip()
    if not text:
        raise ProviderError(502, "Antigravity CLI không trả dữ liệu.")
    data = None
    try:
        data = json.loads(text)
    except ValueError:
        # stdout có thể chứa log khởi động hoặc nhiều dòng NDJSON — lấy JSON hợp lệ cuối cùng
        for ln in reversed(text.splitlines()):
            ln = ln.strip()
            if not ln.startswith("{"):
                continue
            try:
                obj = json.loads(ln)
            except ValueError:
                continue
            if isinstance(obj, dict):
                data = obj
                if any(k in obj for k in ("structured_output", "response", "result", "is_error", "status")):
                    break
    if not isinstance(data, dict):
        parsed = _strip_json_fence(text)
        if isinstance(parsed, dict):
            return parsed
        raise ProviderError(502, "Antigravity CLI trả kết quả không đúng JSON.")

    if data.get("is_error") or str(data.get("status") or "").lower() in ("error", "failed"):
        msg = data.get("error") or data.get("result") or data.get("response") or data.get("status")
        raise ProviderError(502, f"Antigravity CLI báo lỗi: {str(msg)[:300]}")

    for key in ("structured_output",):
        if isinstance(data.get(key), dict):
            return data[key]
    for key in ("response", "result", "output", "text"):
        val = data.get(key)
        if isinstance(val, dict):
            return val
        if isinstance(val, str) and val.strip():
            parsed = _strip_json_fence(val)
            if isinstance(parsed, dict):
                return parsed
    # Nếu chính `data` không phải envelope mà đã chứa các trường yêu cầu của schema
    req_keys = (schema or {}).get("required") or []
    if req_keys and all(k in data for k in req_keys):
        return data
    raise ProviderError(502, "Antigravity CLI trả lời không đúng định dạng — thử lại.")


def _run_claude_once(exe, prof, system, prompt, schema, timeout, images, research=False, model=None):
    cmd = [exe, "-p",
           "--model", model or os.environ.get("VIDEO_TOOL_CHAT_MODEL", "sonnet"),
           "--system-prompt", system,
           "--tools", "WebSearch,WebFetch" if research else "",
           "--json-schema", json.dumps(schema),
           "--no-session-persistence", "--strict-mcp-config",
           "--setting-sources", ""]
    if research:
        cmd += ["--allowedTools", "WebSearch", "WebFetch", "--permission-mode", "dontAsk"]
    if images:
        cmd += ["--input-format", "stream-json", "--output-format", "stream-json", "--verbose"]
        stdin = _image_content_claude(prompt, images)
    else:
        cmd += ["--output-format", "json"]
        stdin = prompt
    try:
        r = jobctl.run(cmd, input=stdin, capture_output=True, text=True,
                       timeout=timeout, cwd=tempfile.gettempdir(),
                       env=claude_profiles.env_for(prof))
    except subprocess.TimeoutExpired:
        raise ProviderError(504, f"AI trả lời quá {timeout} giây — thử lại hoặc hỏi ngắn hơn.")
    except OSError as e:
        raise ProviderError(503, f"Không chạy được lệnh claude: {e}")
    try:
        if images:
            data = next(d for d in (json.loads(x) for x in r.stdout.splitlines() if x.strip())
                        if d.get("type") == "result")
        else:
            data = json.loads(r.stdout)
    except (ValueError, TypeError, StopIteration):
        detail = (r.stderr or r.stdout or "").strip().splitlines()[-1:] or ["không có thông tin"]
        if claude_profiles.account_error(r.stderr) or claude_profiles.account_error(r.stdout[-2000:]):
            detail = [ln for ln in (r.stderr + "\n" + r.stdout).splitlines()
                      if claude_profiles.account_error(ln)][-1:] or detail
        raise ProviderError(502, f"Claude Code không trả kết quả (mã {r.returncode}): {detail[0][:300]}")
    if data.get("is_error") or data.get("subtype") != "success":
        raise ProviderError(502, "Claude Code báo lỗi: " + str(data.get("result") or data.get("subtype"))[:300])
    out = data.get("structured_output")
    if not isinstance(out, dict):
        try:
            out = json.loads(data.get("result") or "")
        except (ValueError, TypeError):
            out = None
    if not isinstance(out, dict):
        raise ProviderError(502, "AI trả lời không đúng định dạng — thử lại.")
    return out


def _run_agy_once(exe, system, prompt, schema, timeout, images=None, research=False, model=None):
    cmd = [exe,
           "--output-format", "json",
           "--json-schema", json.dumps(schema),
           "--disable-slash-commands",
           "--sandbox"]
    if model and model not in CLAUDE_ALIASES and valid_model(model):
        cmd += ["--model", model]
    img_lines = []
    if images:
        dirs = []
        for label, path in images:
            ap = os.path.abspath(path)
            if not os.path.isfile(ap):
                continue
            d = os.path.dirname(ap)
            if d not in dirs:
                dirs.append(d)
            img_lines.append(f"- {label}: {ap}")
        for d in dirs:
            cmd += ["--add-dir", d]
        cmd += ["--mode", "auto"]
    elif research:
        cmd += ["--mode", "auto"]

    parts = [f"[HƯỚNG DẪN HỆ THỐNG — TUÂN THỦ TUYỆT ĐỐI]\n{system}",
             f"[YÊU CẦU]\n{prompt}"]
    if img_lines:
        parts.append("[ẢNH CẦN XEM]\nHãy dùng công cụ đọc file ảnh (read_file) để xem trực tiếp các ảnh sau trước khi trả lời JSON:\n"
                     + "\n".join(img_lines))
    parts.append("Chỉ trả về JSON hợp lệ theo schema đã yêu cầu. Không sửa hay tạo file nào trên đĩa.")
    full_prompt = "\n\n".join(parts)
    cmd.append(f"-p={full_prompt}")

    try:
        r = jobctl.run(cmd, input="", capture_output=True, text=True,
                       timeout=timeout, cwd=tempfile.gettempdir())
    except subprocess.TimeoutExpired:
        raise ProviderError(504, f"Antigravity CLI trả lời quá {timeout} giây — thử lại hoặc hỏi ngắn hơn.")
    except OSError as e:
        raise ProviderError(503, f"Không chạy được lệnh agy: {e}")

    if r.returncode != 0 and not (r.stdout or "").strip():
        tail = (r.stderr or "").strip().splitlines()[-1:] or ["không rõ nguyên nhân"]
        msg = tail[0][:300]
        if claude_profiles.account_error(r.stderr):
            raise ProviderError(503, f"Antigravity CLI hết lượt hoặc chưa đăng nhập ({msg}). Chạy `agy` trong Terminal để đăng nhập hoặc kiểm tra `agy usage`.")
        raise ProviderError(502, f"Antigravity CLI không trả kết quả (mã {r.returncode}): {msg}")

    try:
        return parse_agy_json(r.stdout, schema=schema)
    except ProviderError as e:
        if claude_profiles.account_error(str(e)) or claude_profiles.account_error(r.stderr):
            raise ProviderError(503, f"{e} — Kiểm tra `agy usage` hoặc đăng nhập lại bằng lệnh `agy` trong Terminal.")
        raise


def run_structured(system, prompt, schema, *, timeout=120, images=None, research=False,
                   model=None, provider=None, agy_model=None):
    """Chạy structured JSON output trên provider đang chọn (`claude` | `agy`).
    Trả `(dict, nhãn_nguồn)` hoặc raise `ProviderError`.
    """
    eff_provider = provider if provider in PROVIDERS else current_provider()
    if eff_provider == "agy":
        exe = agy_bin()
        if not exe:
            raise ProviderError(503, "Không tìm thấy lệnh agy (Antigravity CLI) trên máy này. "
                                     "Cài Antigravity CLI hoặc đặt VIDEO_TOOL_AGY_BIN.")
        # Bỏ qua alias riêng của Claude (sonnet/opus/haiku), ưu tiên agy_model
        eff_model = agy_model if agy_model is not None else (
            model if (model and model not in CLAUDE_ALIASES) else current_agy_model()
        )
        eff_model = str(eff_model or "").strip()
        out = _run_agy_once(exe, system, prompt, schema, timeout, images=images,
                            research=research, model=eff_model or None)
        who = f"Antigravity CLI ({eff_model})" if eff_model else "Antigravity CLI"
        return out, who

    exe = claude_bin()
    if not exe:
        raise ProviderError(503, "Không tìm thấy lệnh claude (Claude Code) trên máy này. "
                                 "Cài Claude Code hoặc đặt VIDEO_TOOL_CLAUDE_BIN.")
    try:
        prof = claude_profiles.active()
    except claude_profiles.ProfileError as e:
        raise ProviderError(503, str(e))
    try:
        eff_claude_model = model if (model in CLAUDE_ALIASES) else (model if model else None)
        out = _run_claude_once(exe, prof, system, prompt, schema, timeout, images,
                               research=research, model=eff_claude_model)
        return out, prof["name"]
    except ProviderError as e:
        raise ProviderError(503 if claude_profiles.account_error(e) else e.status,
                            claude_profiles.account_hint(prof, e))


def _parse_models_output(text):
    """Parse đầu ra của `agy models` thành danh sách [{value, label}]."""
    out, seen = [], set()
    for raw in str(text or "").splitlines():
        ln = raw.strip()
        if not ln or ln.startswith(("I", "E", "W", "ERROR:", "Failed", "Available", "Models", "---", "===")):
            continue
        # Loại bỏ các dấu bullet/đánh dấu active (*, •, -, >)
        clean = re.sub(r"^[\*\•\-\>\s]+", "", ln)
        if not clean:
            continue
        # Dạng "model-id   Display Name" hoặc "model-id (label)"
        parts = re.split(r"\s{2,}|\t", clean, maxsplit=1)
        mid = parts[0].split()[0].strip("()[]")
        if not mid or not valid_model(mid) or mid.lower() in ("model", "id", "name", "default"):
            continue
        if mid in seen:
            continue
        seen.add(mid)
        lbl = f"{parts[1].strip()} ({mid})" if len(parts) > 1 and parts[1].strip() else mid
        out.append({"value": mid, "label": lbl})
    return out


def agy_models(force=False):
    now = time.time()
    if not force and now - _agy_models_cache["at"] < 300:
        return list(_agy_models_cache["models"])
    exe = agy_bin()
    if not exe:
        _agy_models_cache.update(at=now, models=[], error="Không tìm thấy lệnh agy")
        return []
    try:
        r = subprocess.run([exe, "models"], capture_output=True, text=True,
                           timeout=10, cwd=tempfile.gettempdir())
        models = _parse_models_output(r.stdout)
        err = "" if r.returncode == 0 else ((r.stderr or r.stdout or "").strip().splitlines()[-1:] or [""])[0][:240]
        _agy_models_cache.update(at=now, models=models, error=err)
        return list(models)
    except (subprocess.TimeoutExpired, OSError) as e:
        _agy_models_cache.update(at=now, models=[], error=str(e)[:200])
        return []


def agy_status():
    exe = agy_bin()
    if not exe:
        return {"installed": False, "path": "", "models": [], "usage_text": "",
                "error": "Không tìm thấy lệnh agy (Antigravity CLI) trên máy này."}
    models = agy_models(force=True)
    usage_text, err = "", _agy_models_cache.get("error", "")
    try:
        r = subprocess.run([exe, "usage"], capture_output=True, text=True,
                           timeout=12, cwd=tempfile.gettempdir())
        raw = (r.stdout or "").strip()
        if r.returncode == 0 and raw:
            usage_text = "\n".join(ln for ln in raw.splitlines()
                                   if not ln.startswith(("I", "E", "ERROR:"))).strip()[:1200]
        elif not err:
            err = ((r.stderr or r.stdout or "").strip().splitlines()[-1:] or [""])[0][:240]
    except (subprocess.TimeoutExpired, OSError) as e:
        if not err:
            err = str(e)[:200]
    return {"installed": True, "path": exe, "models": models,
            "usage_text": usage_text, "error": err}


def providers_summary(settings=None):
    s = settings or {}
    def_prov = s.get("ai_provider") if s.get("ai_provider") in PROVIDERS else db_defaults()[0]
    def_amod = str(s.get("agy_model") or "").strip()
    c_exe = claude_bin()
    a_exe = agy_bin()
    c_active = ""
    try:
        c_active = claude_profiles.active()["name"]
    except Exception:
        pass
    return {
        "default_provider": def_prov,
        "agy_model": def_amod,
        "claude": {"installed": bool(c_exe), "path": c_exe or "", "active_name": c_active},
        "agy": {"installed": bool(a_exe), "path": a_exe or "", "models": agy_models(force=False) if a_exe else []},
    }
