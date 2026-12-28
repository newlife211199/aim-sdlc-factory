"""Đăng video lên mạng xã hội: Claude Code điều khiển Chrome bằng Chrome DevTools MCP.

Giống render/museai.py nhưng dùng Chrome RIÊNG cho việc đăng bài (profile data/publish_chrome,
cổng debug 9223) — đăng nhập Facebook / YouTube / TikTok một lần ở đó, các lần sau giữ nguyên.
Không lưu mật khẩu hay token ở đâu cả. Claude chỉ có tool chrome-devtools (không Bash/Read),
không bao giờ gõ mật khẩu; gặp màn hình đăng nhập/captcha thì trả need_login.

Cách thao tác trên từng nền tảng nằm ở PLATFORMS bên dưới + render/publish_prompt.md — sửa khi
giao diện nền tảng đổi, không cần sửa logic.

Env:
  VIDEO_TOOL_PUBLISH_PORT     cổng remote debugging của Chrome đăng bài (mặc định 9223)
  VIDEO_TOOL_PUBLISH_MODEL    model điều khiển trình duyệt (mặc định sonnet)
  VIDEO_TOOL_PUBLISH_TIMEOUT  giây tối đa cho 1 lần đăng (mặc định 900)
  VIDEO_TOOL_CHROME           đường dẫn Chrome (dùng chung với MuseAI)
"""
import json
import os
import subprocess
import time
import urllib.parse
import urllib.request

from render import museai as M
from render import proc_ctl

ROOT = M.ROOT
PROFILE_DIR = os.path.join(ROOT, "data", "publish_chrome")
PROMPT_PATH = os.path.join(ROOT, "render", "publish_prompt.md")
PORT = int(os.environ.get("VIDEO_TOOL_PUBLISH_PORT", "9223"))
MODEL = os.environ.get("VIDEO_TOOL_PUBLISH_MODEL", "sonnet")

SCHEMA = {
    "type": "object",
    "properties": {
        "status": {"type": "string", "enum": ["posted", "need_login", "failed"]},
        "message": {"type": "string"},
        "post_url": {"type": "string"},
    },
    "required": ["status", "message"],
}

PLATFORMS = {
    "facebook": {
        "name": "Facebook (Reels)", "host": "facebook.com",
        "login_url": "https://www.facebook.com/",
        "url": "https://www.facebook.com/reels/create",
        "steps": ("1. Mở https://www.facebook.com/reels/create (nếu bị chuyển sang trang khác thì vào "
                  "Reels → Tạo thước phim / Create reel).\n"
                  "2. Tải video lên, bấm Tiếp (Next) qua các màn chỉnh sửa cho tới màn nhập mô tả.\n"
                  "3. Điền caption vào ô mô tả, đặt đối tượng là Công khai (Public).\n"
                  "4. Bấm Đăng (Publish/Post) đúng một lần rồi chờ tới khi thấy xác nhận."),
    },
    "youtube": {
        "name": "YouTube Shorts", "host": "studio.youtube.com",
        "login_url": "https://studio.youtube.com/",
        "url": "https://studio.youtube.com/",
        "steps": ("1. Mở https://studio.youtube.com/ → nút Tạo (Create) → Tải video lên (Upload videos).\n"
                  "2. Tải file video lên (video dọc ≤ 3 phút sẽ thành Shorts).\n"
                  "3. Tiêu đề: dùng tiêu đề ở trên và thêm #Shorts nếu chưa có (≤ 100 ký tự). Mô tả: caption. "
                  "Chọn 'Không, video này không dành cho trẻ em'.\n"
                  "4. Bấm Tiếp qua các bước tới Chế độ hiển thị, chọn Công khai (Public), bấm Đăng (Publish/Save)."),
    },
    "tiktok": {
        "name": "TikTok", "host": "tiktok.com",
        "login_url": "https://www.tiktok.com/login",
        "url": "https://www.tiktok.com/tiktokstudio/upload",
        "steps": ("1. Mở https://www.tiktok.com/tiktokstudio/upload.\n"
                  "2. Tải video lên (có thể nằm trong iframe — dùng snapshot để tìm ô chọn file).\n"
                  "3. Điền caption, đặt quyền xem là Mọi người (Everyone), bật 'Nội dung do AI tạo' nếu có.\n"
                  "4. Bấm Đăng (Post) đúng một lần; nếu hiện hộp thoại kiểm tra bản quyền/nội dung thì bấm Đăng ngay."),
    },
}


class PublishError(Exception):
    pass


# ---------------- Chrome riêng ----------------

def _alive():
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/version", timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


def ensure_chrome(open_url=None):
    """Bật Chrome đăng bài (nếu chưa chạy), tuỳ chọn mở một trang. True nếu cổng debug sẵn sàng."""
    if _alive():
        if open_url:
            try:
                req = urllib.request.Request(
                    f"http://127.0.0.1:{PORT}/json/new?{urllib.parse.quote(open_url, safe=':/?=&')}",
                    method="PUT")
                urllib.request.urlopen(req, timeout=5).close()
            except Exception:
                pass
        return True
    if not os.path.exists(M.CHROME):
        raise PublishError(f"Không thấy Chrome ở {M.CHROME}. Đặt VIDEO_TOOL_CHROME cho đúng.")
    os.makedirs(PROFILE_DIR, exist_ok=True)
    args = [M.CHROME, f"--remote-debugging-port={PORT}", f"--user-data-dir={PROFILE_DIR}",
            "--no-first-run", "--no-default-browser-check"]
    if open_url:
        args.append(open_url)
    subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     **proc_ctl.spawn_kwargs(detached=True, no_window=False))
    for _ in range(40):
        if _alive():
            return True
        time.sleep(0.5)
    raise PublishError(f"Chrome không mở cổng debug {PORT}. Có Chrome khác đang dùng profile "
                       f"{PROFILE_DIR}? Đóng nó rồi thử lại.")


def open_login(platform):
    pf = PLATFORMS.get(platform)
    if not pf:
        raise PublishError("Nền tảng không hợp lệ.")
    ensure_chrome(open_url=pf["login_url"])
    return pf


# ---------------- Đăng ----------------

def build_prompt(platform, video_abs, title, caption):
    pf = PLATFORMS[platform]
    return (open(PROMPT_PATH).read()
            .replace("{{PLATFORM_NAME}}", pf["name"]).replace("{{PLATFORM_HOST}}", pf["host"])
            .replace("{{PLATFORM_STEPS}}", pf["steps"]).replace("{{VIDEO_PATH}}", video_abs)
            .replace("{{TITLE}}", title or "").replace("{{CAPTION}}", caption or ""))


def publish(platform, video_abs, title, caption, on_progress=None):
    """Đăng 1 video lên 1 nền tảng. Trả {status:'posted', message, post_url}; lỗi → PublishError.
    need_login → PublishError có .need_login = True."""
    if platform not in PLATFORMS:
        raise PublishError("Nền tảng không hợp lệ.")
    if not os.path.isfile(video_abs):
        raise PublishError("Chưa có file video để đăng.")
    if not os.path.exists(PROMPT_PATH):
        raise PublishError("Thiếu render/publish_prompt.md (hướng dẫn thao tác đăng bài).")
    try:
        ensure_chrome()
        out = M.run_claude(build_prompt(platform, video_abs, title, caption), on_progress,
                           MODEL, schema=SCHEMA, port=PORT)
    except M.MuseAIError as e:
        raise PublishError(str(e))
    status = out.get("status")
    if status == "need_login":
        err = PublishError(f"Chưa đăng nhập {PLATFORMS[platform]['name']}. Vào Cài đặt → Đăng bài → "
                           "\"Mở để đăng nhập\", đăng nhập trên cửa sổ Chrome đó rồi đăng lại. "
                           + str(out.get("message") or "")[:200])
        err.need_login = True
        raise err
    if status != "posted":
        raise PublishError(str(out.get("message") or "Không đăng được")[:400])
    return out
