"""Render video qua MuseAI, do Claude Code CLI điều khiển Chrome bằng Chrome DevTools MCP.

Luồng:
  1. Backend ghi "brief" (kịch bản 6 cảnh + yêu cầu định dạng) vào data/projects/dayN/museai_brief.md
  2. Bật Chrome riêng của tool (profile data/museai_chrome, cổng debug 9222) — giữ đăng nhập
     MuseAI giữa các lần chạy, tải file vào data/museai_downloads/
  3. Chạy `claude -p` với MCP chrome-devtools nối vào Chrome đó (--browserUrl), chỉ cho dùng
     tool chrome-devtools. Claude mở MuseAI, nhập kịch bản, bấm render, chờ xong, bấm tải mp4.
     Trả JSON {status, message}.
  4. Backend nhặt file mp4 mới trong thư mục tải, chuẩn hoá về 1080×1920/30fps/H.264+AAC nếu
     MuseAI xuất khác cỡ nhưng đúng tỉ lệ 9:16, rồi đặt thành video.mp4. Bước QC chạy như cũ.

Không API key: dùng gói Claude Code + tài khoản MuseAI Hoang đã đăng nhập trên Chrome riêng.
Cách thao tác trên giao diện MuseAI nằm ở render/museai_prompt.md — sửa file đó khi giao diện
MuseAI đổi, không cần sửa code.

Env:
  VIDEO_TOOL_CLAUDE_BIN      lệnh claude (dùng chung với ideas_chat)
  Tài khoản Claude: một tài khoản cho cả tool, chọn trong Cài đặt (render/claude_profiles.py)
  VIDEO_TOOL_MUSEAI_MODEL    model điều khiển trình duyệt (mặc định: sonnet)
  VIDEO_TOOL_MUSEAI_TIMEOUT  giây tối đa cho 1 lượt render (mặc định: 1800)
  VIDEO_TOOL_CHROME          đường dẫn Chrome (mặc định: Google Chrome trong /Applications)
  VIDEO_TOOL_CHROME_PORT     cổng remote debugging (mặc định: 9222)
  VIDEO_TOOL_NPX             đường dẫn npx (mặc định: tìm trong PATH)
  VIDEO_TOOL_DEVTOOLS_MCP    package MCP (mặc định: chrome-devtools-mcp@latest)
"""
import glob
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.request

from render import claude_profiles, proc_ctl
from render.ideas_chat import claude_bin

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
PROFILE_DIR = os.path.join(DATA, "museai_chrome")
DOWNLOAD_ROOT = os.path.join(DATA, "museai_downloads")
PROMPT_PATH = os.path.join(ROOT, "render", "museai_prompt.md")

TIMEOUT_S = int(os.environ.get("VIDEO_TOOL_MUSEAI_TIMEOUT", "1800"))
IDLE_S = int(os.environ.get("VIDEO_TOOL_MUSEAI_IDLE", "300"))  # không có sự kiện nào trong ngần này giây → coi như treo
def find_chrome() -> str:
    env_chrome = os.environ.get("VIDEO_TOOL_CHROME")
    if env_chrome:
        return env_chrome
    if os.name == "nt":
        candidates = [
            os.path.join(os.environ.get("PROGRAMFILES", r"C:\Program Files"), "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"), "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(os.environ.get("LOCALAPPDATA", ""), "Google", "Chrome", "Application", "chrome.exe"),
        ]
        for c in candidates:
            if c and os.path.exists(c):
                return c
        return candidates[0]
    return "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


PORT = int(os.environ.get("VIDEO_TOOL_CHROME_PORT", "9222"))
CHROME = find_chrome()

SCHEMA = {
    "type": "object",
    "properties": {
        "status": {"type": "string", "enum": ["downloaded", "need_login", "failed"]},
        "message": {"type": "string"},
        "museai_project_url": {"type": "string"},
    },
    "required": ["status", "message"],
}


class MuseAIError(Exception):
    pass


# ---------------- Chrome riêng của tool ----------------

def _debug_alive():
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/version", timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


def _set_download_dir(path):
    """Ghi thư mục tải mặc định vào Preferences của profile (chỉ có tác dụng khi Chrome chưa chạy)."""
    pref_dir = os.path.join(PROFILE_DIR, "Default")
    os.makedirs(pref_dir, exist_ok=True)
    pref_file = os.path.join(pref_dir, "Preferences")
    prefs = {}
    if os.path.exists(pref_file):
        try:
            prefs = json.load(open(pref_file))
        except ValueError:
            prefs = {}
    prefs.setdefault("download", {}).update(
        {"default_directory": path, "prompt_for_download": False, "directory_upgrade": True})
    prefs.setdefault("savefile", {})["default_directory"] = path
    json.dump(prefs, open(pref_file, "w"))


def ensure_chrome(open_url=None):
    """Bật Chrome riêng (nếu chưa chạy). Trả True nếu cổng debug sẵn sàng."""
    if _debug_alive():
        if open_url:
            try:
                req = urllib.request.Request(
                    f"http://127.0.0.1:{PORT}/json/new?{open_url}", method="PUT")
                urllib.request.urlopen(req, timeout=5).close()
            except Exception:
                pass
        return True
    if not os.path.exists(CHROME):
        raise MuseAIError(f"Không thấy Chrome ở {CHROME}. Đặt VIDEO_TOOL_CHROME cho đúng.")
    os.makedirs(DOWNLOAD_ROOT, exist_ok=True)
    _set_download_dir(DOWNLOAD_ROOT)
    args = [CHROME, f"--remote-debugging-port={PORT}", f"--user-data-dir={PROFILE_DIR}",
            "--no-first-run", "--no-default-browser-check"]
    if open_url:
        args.append(open_url)
    subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     **proc_ctl.spawn_kwargs(detached=True, no_window=False))
    for _ in range(40):
        if _debug_alive():
            return True
        time.sleep(0.5)
    raise MuseAIError(f"Chrome không mở cổng debug {PORT}. Có Chrome khác đang dùng profile "
                      f"{PROFILE_DIR}? Đóng nó rồi thử lại.")


# ---------------- Brief + prompt ----------------

# Giọng đọc bắt buộc khi Muse làm video (tên hiển thị + id giọng trong Muse).
MUSEAI_VOICE = os.environ.get("VIDEO_TOOL_MUSEAI_VOICE", "Ronan")
MUSEAI_VOICE_ID = os.environ.get("VIDEO_TOOL_MUSEAI_VOICE_ID", "avocado_v2:ronan")

def _fmt(fmt, scenes):
    from render import auto as A
    return A.norm_format(dict(A.norm_format(fmt), scenes=len(scenes)))


def write_brief(pdir, project, scenes, dsl, fmt=None):
    f = _fmt(fmt, scenes)
    lines = [f"# {project['title']}", ""]
    if project.get("hook"):
        lines += [f"Hook: {project['hook']}", ""]
    lines += ["Định dạng bắt buộc: video dọc 9:16, 1080×1920, 30 fps, MP4 (H.264 + AAC), "
              f"phong cách vẽ tay trên bảng trắng / giấy, {f['scenes']} cảnh, tổng {f['dur_min']}–{f['dur_max']} giây, giọng đọc "
              f"tiếng Việt, BẮT BUỘC dùng giọng {MUSEAI_VOICE} (id: {MUSEAI_VOICE_ID}). Hình mỗi cảnh phải vẽ khớp nội dung lời đọc, không được để một màu trơn. Không viền khung, không nhãn \"CẢNH n/{f['scenes']}\", không chân trang.", ""]
    dsl_scenes = (dsl or {}).get("scenes") if isinstance(dsl, dict) else dsl
    for i, s in enumerate(scenes):
        d = (dsl_scenes[i] if dsl_scenes and i < len(dsl_scenes) else {}) or {}
        lines.append(f"## Cảnh {i + 1}")
        from . import voicetags as T   # MuseAI tự đọc giọng: bỏ thẻ [nghỉ]/[cười]… kẻo bị đọc thành chữ
        lines.append(f"Lời đọc: {T.strip(s.get('text', ''))}")
        cap = d.get("caption") or s.get("caption")
        if cap:
            lines.append(f"Chữ dưới: {cap}")
        visual = str(s.get("visual") or d.get("visual") or "").strip()
        if visual:  # mô tả hình riêng của cảnh (người dùng / trợ lý AI viết) — ưu tiên hơn hình mẫu
            lines.append(f"Hình vẽ (bắt buộc theo đúng mô tả này): {visual}")
            lines.append("")
            continue
        if d.get("shapes_generic"):
            lines.append("Hình vẽ: tự chọn hình minh hoạ đúng nội dung lời đọc của cảnh này.")
            lines.append("")
            continue
        kinds = []
        for sh in d.get("shapes", []):
            if not isinstance(sh, dict):
                continue
            t = str(sh.get("text") or "").strip()
            if sh.get("kind") == "text":
                if len(t) > 1:
                    kinds.append(f'chữ "{t}"')
            elif sh.get("kind"):
                kinds.append(str(sh["kind"]) + (f' ("{t}")' if len(t) > 1 else ""))
        if kinds:
            lines.append("Hình vẽ gợi ý: " + ", ".join(str(k) for k in kinds))
        lines.append("")
    path = os.path.join(pdir, "museai_brief.md")
    with open(path, "w") as f:
        f.write("\n".join(lines))
    return path, "\n".join(lines)


def build_prompt(museai_url, brief_text, download_dir, fmt=None, n_scenes=6):
    from render import auto as A
    f = A.norm_format(dict(A.norm_format(fmt), scenes=n_scenes))
    tpl = open(PROMPT_PATH).read()
    return (tpl.replace("{{MUSEAI_URL}}", museai_url)
               .replace("{{SCENES}}", str(f["scenes"]))
               .replace("{{DURATION}}", f"{f['dur_min']}–{f['dur_max']} giây")
               .replace("{{DOWNLOAD_DIR}}", download_dir)
               .replace("{{VOICE}}", MUSEAI_VOICE).replace("{{VOICE_ID}}", MUSEAI_VOICE_ID)
               .replace("{{BRIEF}}", brief_text))


# ---------------- Chạy Claude CLI ----------------

def _mcp_config(port=None):
    npx = os.environ.get("VIDEO_TOOL_NPX") or shutil.which("npx")
    if not npx:
        nvm = sorted(glob.glob(os.path.expanduser("~/.nvm/versions/node/*/bin/npx")))
        npx = nvm[-1] if nvm else None
    if not npx:
        raise MuseAIError("Không tìm thấy npx (Node.js) — cần để chạy chrome-devtools-mcp. "
                          "Cài Node hoặc đặt VIDEO_TOOL_NPX.")
    pkg = os.environ.get("VIDEO_TOOL_DEVTOOLS_MCP", "chrome-devtools-mcp@latest")
    node_bin = os.path.dirname(npx)
    return {"mcpServers": {"chrome-devtools": {
        "command": npx,
        "args": ["-y", pkg, f"--browserUrl=http://127.0.0.1:{port or PORT}"],
        "env": {"PATH": node_bin + os.pathsep + os.environ.get("PATH", "/usr/bin:/bin")},
    }}}


TOOL_VI = {
    "navigate_page": "Mở trang", "new_page": "Mở tab mới", "select_page": "Chuyển tab",
    "list_pages": "Xem các tab đang mở", "close_page": "Đóng tab",
    "take_snapshot": "Đọc nội dung trang MuseAI", "take_screenshot": "Chụp màn hình để kiểm tra",
    "click": "Bấm trên trang", "hover": "Di chuột trên trang", "drag": "Kéo thả trên trang",
    "fill": "Gõ yêu cầu cho Muse", "fill_form": "Điền form", "press_key": "Nhấn phím",
    "upload_file": "Tải tệp lên", "handle_dialog": "Đóng hộp thoại",
    "evaluate_script": "Kiểm tra trạng thái trang", "wait_for": "Chờ Muse trả lời",
    "list_network_requests": "Kiểm tra tệp tải về", "get_network_request": "Kiểm tra tệp tải về",
    "list_console_messages": "Đọc nhật ký trang",
}


def _describe_tool(name, inp):
    """Tên công cụ MCP → câu tiếng Việt cho thanh tiến trình (không lộ tên kỹ thuật)."""
    short = name.replace("mcp__chrome-devtools__", "")
    label = TOOL_VI.get(short, "Thao tác trên trình duyệt")
    if short == "navigate_page" and inp.get("url"):
        host = re.sub(r"^https?://", "", str(inp["url"])).split("/")[0]
        return f"{label} {host}"
    if short == "wait_for" and inp.get("text"):
        return f"{label} (đợi chữ “{str(inp['text'])[:40]}”)"
    return label


def run_claude(prompt, on_progress=None, model=None, schema=None, port=None):
    """Chạy Claude điều khiển Chrome bằng tài khoản Claude admin chọn trong Cài đặt
    (một tài khoản cho cả tool, không tự đổi sang tài khoản khác)."""
    exe = claude_bin()
    if not exe:
        raise MuseAIError("Không tìm thấy lệnh claude (Claude Code). Cài Claude Code hoặc đặt "
                          "VIDEO_TOOL_CLAUDE_BIN.")
    try:
        prof = claude_profiles.active()
    except claude_profiles.ProfileError as e:
        raise MuseAIError(str(e))
    if on_progress:
        on_progress(f"Dùng tài khoản Claude: {prof['name']}")
    try:
        return _run_claude_once(exe, prof, prompt, on_progress, model, schema, port)
    except MuseAIError as e:
        raise MuseAIError(claude_profiles.account_hint(prof, e))


def _run_claude_once(exe, prof, prompt, on_progress, model=None, schema=None, port=None):
    cfg = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
    json.dump(_mcp_config(port), cfg)
    cfg.close()
    cmd = [exe, "-p",
           "--model", model or os.environ.get("VIDEO_TOOL_MUSEAI_MODEL", "sonnet"),
           "--mcp-config", cfg.name, "--strict-mcp-config",
           "--tools", "",                       # không Bash/Read/Write — chỉ trình duyệt
           "--allowedTools", "mcp__chrome-devtools",
           "--permission-mode", "dontAsk",
           "--output-format", "stream-json", "--verbose",
           "--json-schema", json.dumps(schema or SCHEMA),
           "--no-session-persistence",
           "--setting-sources", ""]
    from render import jobctl
    proc = jobctl.popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE, text=True, cwd=tempfile.gettempdir(),
                        env=claude_profiles.env_for(prof))
    timer = threading.Timer(TIMEOUT_S, proc.kill)
    timer.start()
    last_event = [time.time()]
    stalled = threading.Event()
    done = threading.Event()

    def _watch_idle():
        # Không thấy sự kiện nào từ claude trong IDLE_S giây → Chrome/MCP có thể đã treo.
        while not done.wait(5):
            if time.time() - last_event[0] > IDLE_S:
                stalled.set()
                proc.kill()
                return

    threading.Thread(target=_watch_idle, daemon=True).start()
    result, tail = None, []
    try:
        proc.stdin.write(prompt)
        proc.stdin.close()
        for line in proc.stdout:
            last_event[0] = time.time()
            line = line.strip()
            if not line:
                continue
            tail = (tail + [line])[-5:]
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            if ev.get("type") == "assistant" and on_progress:
                for c in (ev.get("message") or {}).get("content", []):
                    if c.get("type") == "tool_use":
                        on_progress(_describe_tool(c.get("name", ""), c.get("input") or {}))
                    elif c.get("type") == "text" and c.get("text", "").strip():
                        on_progress("Claude ghi chú: " + c["text"].strip()[:100])
            elif ev.get("type") == "result":
                result = ev
        proc.wait()
    finally:
        done.set()
        timer.cancel()
        jobctl.done(proc)
        os.unlink(cfg.name)
    jobctl.check()
    if result is None:
        if stalled.is_set():
            raise MuseAIError(f"MuseAI không phản hồi quá {IDLE_S // 60} phút (trình duyệt có "
                              "thể đang treo ở ô nhập). Đã dừng — bấm tạo lại.")
        if proc.returncode in (-9, 137):
            raise MuseAIError(f"MuseAI render quá {TIMEOUT_S // 60} phút — đã dừng.")
        err = (proc.stderr.read() or "").strip().splitlines()[-1:] or tail[-1:] or ["không rõ"]
        raise MuseAIError(f"Claude Code dừng giữa chừng (mã {proc.returncode}): {err[0][:300]}")
    if result.get("is_error") or result.get("subtype") != "success":
        raise MuseAIError("Claude Code báo lỗi: " +
                          str(result.get("result") or result.get("subtype"))[:300])
    out = result.get("structured_output")
    if not isinstance(out, dict):
        try:
            out = json.loads(result.get("result") or "")
        except (ValueError, TypeError):
            raise MuseAIError("Claude Code không trả JSON trạng thái: " +
                              str(result.get("result"))[:300])
    return out


# ---------------- Nhặt file + chuẩn hoá ----------------

def _wait_for_mp4(folder, since, wait_s=120):
    end = time.time() + wait_s
    while time.time() < end:
        busy = glob.glob(os.path.join(folder, "*.crdownload"))
        mp4s = [p for p in glob.glob(os.path.join(folder, "*.mp4"))
                if os.path.getmtime(p) >= since - 1]
        if mp4s and not busy:
            return max(mp4s, key=os.path.getmtime)
        from render import jobctl
        jobctl.check()
        time.sleep(2)
    return None


def _probe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", path],
                       capture_output=True, text=True, check=True)
    streams = json.loads(r.stdout).get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video"), {})
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    num, den = (v.get("r_frame_rate") or "0/1").split("/")
    fps = float(num) / float(den or 1) if float(den or 1) else 0
    return v.get("width", 0), v.get("height", 0), fps, v.get("codec_name"), \
        (a or {}).get("codec_name")


def normalize(src, dst):
    """Đưa về đúng định dạng cố định. Chỉ co giãn khi đúng tỉ lệ 9:16 (không thêm viền)."""
    w, h, fps, vc, ac = _probe(src)
    if (w, h) == (1080, 1920) and abs(fps - 30) < 0.01 and vc == "h264" and ac == "aac":
        shutil.move(src, dst + ".part")  # .part rồi đổi tên: bản cũ (versions/, hard link) không bị ghi đè
        os.replace(dst + ".part", dst)
        return "giữ nguyên file MuseAI"
    if not h or abs(w / h - 9 / 16) > 0.01:
        shutil.move(src, dst + ".part")  # để QC báo sai cỡ, không bóp méo hình
        os.replace(dst + ".part", dst)
        return f"MuseAI xuất {w}×{h}, không phải 9:16"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src,
                    "-vf", "scale=1080:1920:flags=lanczos,fps=30",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
                    "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-f", "mp4", dst + ".part"],
                   check=True)
    os.replace(dst + ".part", dst)
    os.unlink(src)
    return f"đã chuẩn hoá từ {w}×{h} {fps:.0f}fps"


# ---------------- Điểm vào cho pipeline ----------------

def render(pdir, project, scenes, dsl, museai_url, job_id, out_path, on_progress=None, fmt=None, model=None):
    if not museai_url:
        raise MuseAIError("Chưa đặt địa chỉ MuseAI trong Cài đặt.")
    if not os.path.exists(PROMPT_PATH):
        raise MuseAIError("Thiếu render/museai_prompt.md (hướng dẫn thao tác MuseAI).")
    dl_dir = DOWNLOAD_ROOT
    ensure_chrome()
    _, brief = write_brief(pdir, project, scenes, dsl, fmt)
    started = time.time()
    out = run_claude(build_prompt(museai_url, brief, dl_dir, fmt, len(scenes)), on_progress, model)
    status = out.get("status")
    if status == "need_login":
        raise MuseAIError("MuseAI chưa đăng nhập. Vào Cài đặt → \"Mở MuseAI để đăng nhập\", "
                          "đăng nhập trên cửa sổ Chrome đó rồi bấm tạo lại.")
    if status != "downloaded":
        raise MuseAIError("MuseAI không render được: " + str(out.get("message"))[:300])
    mp4 = _wait_for_mp4(dl_dir, started)
    if not mp4:
        raise MuseAIError("Claude báo đã tải nhưng không thấy file mp4 mới trong "
                          f"{os.path.relpath(dl_dir, ROOT)}.")
    note = normalize(mp4, out_path)
    with open(os.path.join(pdir, "museai.json"), "w") as f:
        json.dump({"result": out, "source_file": os.path.basename(mp4), "normalize": note,
                   "seconds": round(time.time() - started)}, f, ensure_ascii=False, indent=2)
    return out, note
