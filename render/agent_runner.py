"""Trợ lý AI chế độ "Toàn quyền": chạy Claude Code như một agent NGAY TRONG repo này — đọc/sửa
mã nguồn, chạy lệnh, gọi API của app — để tự nâng cấp hệ thống hoặc làm mọi việc người dùng nhờ.

Chạy TÁCH khỏi server (tiến trình riêng, phiên riêng) để server khởi động lại / tự sửa chính nó
không giết agent. Tiến trình + kết quả ghi thẳng vào DB:
  chat_messages (hàng assistant, mode='agent')  — trạng thái, câu trả lời, agent_json
  agent_events                                  — nhật ký từng bước (đọc file, sửa file, chạy lệnh)

Trước mỗi lượt: chụp mã nguồn (mọi file ngoài data/, .venv, __pycache__…) vào
data/upgrades/<run_id>/; sau lượt: so sánh để biết file nào đổi/thêm/xoá. Hoàn tác:
  .venv/bin/python -m render.agent_runner --rollback <run_id>
(chạy được cả khi server đã hỏng vì bản sửa).

Gọi:  python -m render.agent_runner --message <id hàng assistant>
Env:  VIDEO_TOOL_AGENT_MODEL (mặc định: model mặc định của tài khoản Claude),
      VIDEO_TOOL_AGENT_TIMEOUT (giây, mặc định 3600), VIDEO_TOOL_DATA_DIR (thư mục data, để thử trên bản sao).
"""
import argparse
import hashlib
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import threading
import time
import uuid

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.environ.get("VIDEO_TOOL_DATA_DIR") or os.path.join(BASE, "data")
DB_PATH = os.path.join(DATA, "video_tool.db")
SNAP_ROOT = os.path.join(DATA, "upgrades")
TIMEOUT_S = int(os.environ.get("VIDEO_TOOL_AGENT_TIMEOUT", "3600"))

# Không chụp/không so sánh: dữ liệu, môi trường, rác build
SKIP_DIRS = {"data", ".venv", "venv", ".git", "__pycache__", "node_modules", "dist", "shots", ".pytest_cache"}
MAX_FILE = 5 * 1024 * 1024

ALLOWED_TOOLS = ["Read", "Edit", "Write", "Glob", "Grep", "Bash", "TodoWrite"]
# Chặn cứng vài việc nguy hiểm / ngoài phạm vi — phần còn lại agent được làm
DISALLOWED_TOOLS = ["Bash(sudo:*)", "Bash(su:*)", "Bash(git push:*)", "Bash(rm -rf /:*)", "Bash(rm -rf ~:*)",
                    "Bash(shutdown:*)", "Bash(reboot:*)", "Bash(launchctl:*)", "Bash(osascript:*)",
                    "Bash(kill:*)", "Bash(pkill:*)", "Bash(killall:*)"]

RESULT_SCHEMA = {
    "type": "object",
    "properties": {
        "reply": {"type": "string"},
        "needs_restart": {"type": "boolean"},
    },
    "required": ["reply", "needs_restart"],
}


def db():
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    return con


# ---------------- chụp / so sánh / hoàn tác mã nguồn ----------------

def code_files():
    out = []
    for root, dirs, files in os.walk(BASE):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
        for f in files:
            if f.endswith((".pyc", ".DS_Store")) or f == ".DS_Store":
                continue
            p = os.path.join(root, f)
            try:
                if os.path.getsize(p) <= MAX_FILE:
                    out.append(os.path.relpath(p, BASE))
            except OSError:
                pass
    return sorted(out)


def _hash(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()


def snapshot(run_id):
    d = os.path.join(SNAP_ROOT, run_id)
    files = {}
    for rel in code_files():
        src = os.path.join(BASE, rel)
        dst = os.path.join(d, "files", rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
        files[rel] = _hash(src)
    with open(os.path.join(d, "manifest.json"), "w") as f:
        json.dump({"run_id": run_id, "created_at": time.time(), "files": files}, f, ensure_ascii=False)
    return files


def diff_since(run_id):
    man = json.load(open(os.path.join(SNAP_ROOT, run_id, "manifest.json")))["files"]
    now = {rel: _hash(os.path.join(BASE, rel)) for rel in code_files()}
    changed = sorted(r for r in now if r in man and now[r] != man[r])
    added = sorted(r for r in now if r not in man)
    deleted = sorted(r for r in man if r not in now)
    return {"changed": changed, "added": added, "deleted": deleted}


WRITE_TOOLS = ("Edit", "MultiEdit", "Write", "NotebookEdit", "edit_file", "write_file")
BASH_TOOLS = ("Bash", "run_command")


def parse_session(raw):
    """Tách tiền tố provider khỏi chats.agent_session (`claude:<id>` | `agy:<id>`).
    Chuỗi cũ không có tiền tố mặc định hiểu là `claude` để tương thích ngược."""
    s = str(raw or "").strip()
    if not s:
        return None, None
    for p in ("claude:", "agy:"):
        if s.startswith(p):
            return p[:-1], s[len(p):]
    return "claude", s


def encode_session(provider, sid):
    if not sid:
        return None
    p = provider if provider in ("claude", "agy") else "claude"
    return f"{p}:{sid}"


def extract_agy_result(result, code_py=()):
    """Trích `{reply, needs_restart}` từ event kết quả cuối cùng của Antigravity CLI."""
    from render import ai_provider as AP
    if not isinstance(result, dict):
        return {"reply": "", "needs_restart": bool(code_py)}
    out = result.get("structured_output")
    if not isinstance(out, dict):
        for k in ("response", "result", "text", "output"):
            val = result.get(k)
            if isinstance(val, dict) and "reply" in val:
                out = val
                break
            if isinstance(val, str) and val.strip():
                parsed = AP._strip_json_fence(val)
                if isinstance(parsed, dict) and "reply" in parsed:
                    out = parsed
                    break
                out = {"reply": val.strip(), "needs_restart": bool(code_py)}
                break
    if not isinstance(out, dict):
        out = {"reply": "", "needs_restart": bool(code_py)}
    return {
        "reply": str(out.get("reply") or "").strip(),
        "needs_restart": bool(out.get("needs_restart")) or bool(code_py),
    }


def own_changes(diff, tool_paths, bash_cmds):
    """Tách các file đổi trong lúc chạy thành của agent / của nơi khác.
    Bản chụp so sánh cả thư mục, nên file do phiên Claude Code khác hay trình soạn thảo sửa cùng lúc
    cũng hiện ra — chỉ tính là của agent khi agent đã Edit/Write file đó hoặc nhắc tới nó trong lệnh Bash."""
    def mine(rel):
        if rel in tool_paths:
            return True
        return any(rel in c or os.path.basename(rel) in c for c in bash_cmds)
    own = {k: [f for f in diff.get(k, []) if mine(f)] for k in ("changed", "added", "deleted")}
    outside = sorted(f for k in ("changed", "added", "deleted") for f in diff.get(k, []) if not mine(f))
    return own, outside


def rollback(run_id, only=None):
    """Đưa mã nguồn về đúng lúc trước lượt `run_id`. Không đụng data/.
    Chỉ hoàn tác file của chính agent (`only`, mặc định đọc từ manifest) — không xoá việc của nơi khác."""
    d = os.path.join(SNAP_ROOT, run_id)
    mf = json.load(open(os.path.join(d, "manifest.json")))
    if only is None:
        only = mf.get("agent_files")
    diff = diff_since(run_id)
    if only is not None:
        only = set(only)
        diff = {k: [f for f in v if f in only] for k, v in diff.items()}
    for rel in diff["changed"] + diff["deleted"]:
        dst = os.path.join(BASE, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(os.path.join(d, "files", rel), dst)
    for rel in diff["added"]:
        try:
            os.remove(os.path.join(BASE, rel))
        except OSError:
            pass
    return diff


# ---------------- nhật ký ----------------

def event(mid, kind, text):
    con = db()
    con.execute("INSERT INTO agent_events(message_id,t,kind,text) VALUES(?,?,?,?)",
                (mid, time.time(), kind, str(text)[:600]))
    con.execute("UPDATE chat_messages SET updated_at=? WHERE id=?", (time.time(), mid))
    con.commit()
    con.close()


def _short(p):
    p = str(p or "")
    return os.path.relpath(p, BASE) if p.startswith(BASE) else p


def describe_tool(name, inp):
    inp = inp or {}
    fp = inp.get("file_path") or inp.get("Path") or inp.get("path")
    if name in ("Read", "read_file"):
        return "Đọc " + _short(fp)
    if name in ("Edit", "MultiEdit", "edit_file"):
        return "Sửa " + _short(fp)
    if name in ("Write", "write_file"):
        return "Ghi " + _short(fp)
    if name in ("Glob", "Grep", "find_by_name", "grep_search"):
        return f"Tìm {inp.get('pattern') or inp.get('Query') or ''}"
    if name in ("Bash", "run_command"):
        return "Chạy: " + (inp.get("description") or inp.get("toolSummary") or inp.get("command") or inp.get("CommandLine") or "")[:200]
    if name == "TodoWrite":
        todos = inp.get("todos") or []
        doing = [t.get("content") for t in todos if t.get("status") == "in_progress"]
        return "Kế hoạch: " + (doing[0] if doing else f"{len(todos)} việc")
    return name


# ---------------- prompt ----------------

RULES = """Bạn là trợ lý AI CHẾ ĐỘ TOÀN QUYỀN của "Xưởng video" — app làm video giải thích dọc của Hoang,
chạy trên Mac của Hoang. Thư mục hiện tại chính là mã nguồn của app. Bạn được quyền:
- Đọc, sửa, thêm file mã nguồn để nâng cấp chính app này (backend/app.py, render/*, frontend/*…).
- Chạy lệnh (python, ffmpeg, curl, node --check…).
- Làm mọi việc trong app bằng cách gọi API đang chạy: {api} (tài liệu: {api}/docs) — tạo/sửa series,
  tập, kịch bản, dựng video (POST /api/projects/{{id}}/auto), hẹn đăng…

Quy tắc bắt buộc:
- Đọc CLAUDE.md trước khi sửa mã. Giữ mọi ràng buộc trong đó: giao diện và chữ cho người dùng bằng
  tiếng Việt; không API key/mật khẩu trong mã; không gọi API AI trả tiền; không đẩy lên GitHub; không
  đăng bài thật lên mạng xã hội; không nhập mật khẩu hay thanh toán.
- Server của app đang chạy và đang chạy CHÍNH bạn: KHÔNG tắt/kill/khởi động lại uvicorn, KHÔNG chạy
  server thứ hai trên DB thật (import backend.app sẽ chạy init_db). Muốn thử backend thì
  `.venv/bin/python -m py_compile <file>`, hoặc chạy bản thử với VIDEO_TOOL_DATA_DIR=<bản sao của data>
  trên cổng khác, bằng một script Python tự tắt (subprocess.Popen rồi terminate) — lệnh kill/pkill bị chặn.
  Người dùng sẽ bấm "Khởi động lại" sau khi bạn xong.
- Không xoá/ghi đè dữ liệu trong data/ (video, DB, ảnh) trừ khi người dùng nói rõ; thao tác dữ liệu qua API.
- Mã nguồn đã được chụp lại trước lượt này, người dùng hoàn tác được — nhưng vẫn sửa cẩn thận, gọn,
  đúng phong cách mã sẵn có. Sửa xong: kiểm tra cú pháp (py_compile cho Python, `node --check
  frontend/app.js` cho JS). Đổi kiến trúc/hành vi thì cập nhật CLAUDE.md.
- PHÂN BIỆT NỘI DUNG và MÃ (quan trọng nhất): yêu cầu về nội dung video/tập đang mở — dàn ý, kịch bản,
  lời đọc, câu mở đầu, hình vẽ, caption, "viết lại hay hơn / dễ hiểu hơn / hấp dẫn hơn", "sao chỉ có 6 cảnh" —
  thì CHỈ đọc và sửa DỮ LIỆU qua API, TUYỆT ĐỐI không sửa file mã nguồn (kể cả prompt trong render/*.py) và
  "needs_restart" = false. Chỉ sửa mã khi Hoang nói rõ muốn đổi tính năng, giao diện hoặc cách app hoạt động
  cho MỌI video (ví dụ "sửa app", "thêm nút", "đổi prompt mặc định", "lỗi giao diện"). Không chắc là sửa nội
  dung hay sửa app → hỏi lại 1 câu, không đoán. Câu hỏi "vì sao…" về app thì giải thích, không tự sửa mã.
- Yêu cầu mơ hồ hoặc có rủi ro mất dữ liệu: hỏi lại 1 câu ngắn thay vì đoán.
- Câu hỏi đơn giản (gợi ý ý tưởng, câu mở đầu, caption, giải thích kiến thức) thì trả lời thẳng, nhanh, không
  sửa gì. Kiến thức phải đúng, không bịa số liệu.
- Việc nội dung thì làm luôn qua API, không bắt người dùng chép tay: sửa dàn ý của tập (GET rồi
  PUT /api/episodes/{{eid}}/outline {{"scenes":[{{"title","text","caption","visual"}}], "format":{{"scenes","dur_min","dur_max"}}}}
  — số cảnh phải đúng "format"; mỗi cảnh nên có "caption" (chữ dưới khung, ≤ 60 ký tự, giữ caption cũ nếu
  không đổi cảnh đó — thiếu caption thì video không có chữ dưới); nút Tạo video sẽ dựng đúng bản này; dùng khi tập chưa có video hoặc người dùng
  đang xem dàn ý), sửa kịch bản/hình vẽ từng cảnh của video đã có
  (PUT /api/projects/{{id}}/script — 3–45 cảnh, mỗi cảnh title/text/caption/visual, kèm "format"),
  đổi định dạng video (PUT /api/projects/{{id}}/format) hoặc series (PUT /api/series/{{id}} {{"format": …}}),
  thêm tập (POST /api/series/{{id}}/episodes). Phong cách hình: kiểu "Hoạt hình" = build
  {{"renderer":"stickman","stick_style":<mã>}} (PUT /api/projects/{{id}}/build); danh sách mã ở GET /api/stickman/styles
  (người que/tranh màu, "m_*" = đồ hoạ động số liệu: m_kinetic, m_timeline, m_scale, m_chart, m_units, m_morph,
  m_auto; "mix" = kết hợp nhiều phong cách: thêm "stick_mix":"storybook,comic,m_chart" để chọn bộ trộn, máy chia theo nội
  dung cảnh). Chỉ định riêng cảnh: build "scene_styles":"2=m_chart;4=comic" (số cảnh từ 1). Mỗi cảnh trong outline/script có thể thêm "style": <mã> để đặt phong
  cách riêng cảnh đó (vd cảnh số liệu dùng m_chart, cảnh kể chuyện dùng storybook). Dựng video (POST /api/episodes/{{id}}/apply rồi
  POST /api/projects/{{id}}/auto). Dựng video lâu (vài phút tới ~30 phút với MuseAI): bắt đầu xong thì
  báo mã job, không ngồi chờ.
- Hoang DÁN SẴN MỘT KỊCH BẢN (lời dẫn voice-over + phân cảnh "Cảnh 1 – …", timeline, gợi ý nhạc, caption):
  KHÔNG tự chia cảnh, KHÔNG viết lại, KHÔNG đổi số cảnh hay tên cảnh. Dùng python (json.dumps) ghi body
  {{"text": <toàn bộ kịch bản nguyên văn>, "series_id": <series Hoang nói, mặc định "le" = Chủ đề lẻ>}}
  (hoặc "episode_id" thay series_id để ghi vào tập đang mở) ra file tạm, rồi gửi đúng 1 lệnh
  curl -s -X POST {api}/api/script/import -H 'Content-Type: application/json' --data-binary @<file>. Tool tự đọc đúng N cảnh, tên cảnh, hình ảnh, chữ trên màn hình,
  thời lượng của Hoang, lời đọc nguyên văn từng chữ, và KHOÁ dàn ý (mở tập không bị AI lập lại; Tạo video dựng
  đúng bản này). API báo lỗi 400 (vd thiếu phần phân cảnh, quá 45 cảnh) → báo nguyên văn lỗi cho Hoang, không
  tự chia thay. Được nhờ dựng luôn thì sau đó POST /api/episodes/{{eid}}/apply {{}} rồi POST /api/projects/{{id}}/auto.
  Phần còn lại (giọng, nhạc, caption đăng bài, hashtag) thì báo lại cái gì app làm được và cái gì không.
Kết thúc: "reply" = tiếng Việt ngắn gọn, không markdown nặng: đã làm gì, file nào, đã kiểm tra gì,
còn gì chưa làm. "needs_restart" = true nếu đã sửa mã Python (backend/, render/) cần khởi động lại server."""


def build_prompt(req, port):
    parts = []
    if req.get("context"):
        parts.append("Màn hình người dùng đang mở:\n" + req["context"])
    if req.get("project_id"):
        pid = req["project_id"]
        frames = os.path.join(DATA, "projects", pid, "frames")
        parts.append(f"Video đang mở: mã {pid} — kịch bản, định dạng: GET /api/projects/{pid}; "
                     f"QC + thời lượng từng cảnh: GET /api/projects/{pid}/qc; file video: data/projects/{pid}/video.mp4."
                     + (f" Khung hình giữa mỗi cảnh: {frames}/frame<N>.jpg — dùng Read để XEM ảnh khi được hỏi về "
                        f"hình (cần ảnh lúc khác thì cắt bằng ffmpeg vào thư mục tạm)." if os.path.isdir(frames) else ""))
    if req.get("episode_id"):
        eid = req["episode_id"]
        parts.append(f"Tập đang mở: mã {eid} — dàn ý hiện tại: GET /api/episodes/{eid}/outline; ghi dàn ý mới: "
                     f"PUT /api/episodes/{eid}/outline. Đây là chỗ để sửa khi được nhờ sửa dàn ý/kịch bản của tập này"
                     + ("" if req.get("project_id") else " (tập chưa có video nên chưa có kịch bản riêng)") + ".")
    if req.get("series_id"):
        parts.append(f"Series đang mở: mã {req['series_id']}.")
    parts.append("Yêu cầu của Hoang:\n" + req.get("content", ""))
    return "\n\n".join(parts)


# ---------------- chạy 1 lượt ----------------

def _finish(mid, cid, status, reply="", error=None, info=None, session=None):
    con = db()
    now = time.time()
    con.execute("UPDATE chat_messages SET status=?, content=?, error=?, agent_json=?, updated_at=? WHERE id=?",
                (status, reply, error, json.dumps(info or {}, ensure_ascii=False), now, mid))
    con.execute("UPDATE chats SET updated_at=?" + (", agent_session=?" if session else "") + " WHERE id=?",
                (now, session, cid) if session else (now, cid))
    con.commit()
    con.close()


def run(mid):
    sys.path.insert(0, BASE)
    from render import ai_provider, claude_profiles, proc_ctl

    con = db()
    row = con.execute("SELECT * FROM chat_messages WHERE id=?", (mid,)).fetchone()
    chat = con.execute("SELECT * FROM chats WHERE id=?", (row["chat_id"],)).fetchone()
    con.close()
    cid = row["chat_id"]
    req = json.loads(row["request_json"] or "{}")
    port = req.get("port") or 8090
    api = f"http://127.0.0.1:{port}"
    run_id = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
    provider = req.get("provider") if req.get("provider") in ai_provider.PROVIDERS else ai_provider.default_provider_from_db()
    info = {"run_id": run_id, "provider": provider}

    prof = None
    if provider == "agy":
        exe = ai_provider.agy_bin()
        if not exe:
            return _finish(mid, cid, "error", error="Không tìm thấy lệnh agy (Antigravity CLI) trên máy này.")
    else:
        exe = ai_provider.claude_bin()
        if not exe:
            return _finish(mid, cid, "error", error="Không tìm thấy lệnh claude (Claude Code) trên máy này.")
        try:
            prof = claude_profiles.active()
        except claude_profiles.ProfileError as e:
            return _finish(mid, cid, "error", error=str(e))

    event(mid, "info", "Chụp lại mã nguồn trước khi sửa (để hoàn tác được)…")
    try:
        snapshot(run_id)
    except OSError as e:
        return _finish(mid, cid, "error", error=f"Không chụp được mã nguồn để hoàn tác — dừng cho an toàn: {e}")

    prev_prov, prev_sid = parse_session(chat["agent_session"])
    same_prov_sid = prev_sid if prev_prov == provider else None
    new_session = None

    if provider == "agy":
        cmd = [exe, "--output-format", "stream-json",
               "--mode", "accept-edits",
               "--json-schema", json.dumps(RESULT_SCHEMA)]
        raw_model = req.get("model") or ai_provider.db_defaults()[1] or ""
        model = raw_model if (raw_model and raw_model not in ai_provider.CLAUDE_ALIASES and ai_provider.valid_model(raw_model)) else ""
        if model:
            cmd += ["--model", model]
            info["model"] = model
        if same_prov_sid:
            cmd += ["--resume", same_prov_sid]
        event(mid, "info", f"Bắt đầu (Antigravity CLI, model: {model or 'mặc định'})")
        env = dict(os.environ, VIDEO_TOOL_AGENT="1")
        cmd.append("-p=" + RULES.format(api=api) + "\n\n---\n\n" + build_prompt(req, port))
        stdin_text = ""
    else:
        cmd = [exe, "-p", "--output-format", "stream-json", "--verbose",
               "--permission-mode", "acceptEdits",
               "--allowedTools", *ALLOWED_TOOLS,
               "--disallowedTools", *DISALLOWED_TOOLS,
               "--append-system-prompt", RULES.format(api=api),
               "--json-schema", json.dumps(RESULT_SCHEMA)]
        model = req.get("model") or os.environ.get("VIDEO_TOOL_AGENT_MODEL")
        if model:
            cmd += ["--model", model]
            info["model"] = model
        if same_prov_sid:
            cmd += ["--resume", same_prov_sid]
        else:
            new_session = str(uuid.uuid4())
            cmd += ["--session-id", new_session]
        event(mid, "info", f"Bắt đầu (tài khoản Claude: {prof['name']}, model: {model or 'mặc định'})")
        env = dict(claude_profiles.env_for(prof), VIDEO_TOOL_AGENT="1")
        stdin_text = build_prompt(req, port)

    proc = subprocess.Popen(cmd, cwd=BASE, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, **proc_ctl.spawn_kwargs())
    con = db()
    con.execute("UPDATE chat_messages SET agent_json=? WHERE id=?",
                (json.dumps(dict(info, claude_pid=proc.pid), ensure_ascii=False), mid))
    con.commit()
    con.close()
    proc.stdin.write(stdin_text)
    proc.stdin.close()
    stderr_buf = []
    threading.Thread(target=lambda: stderr_buf.extend(proc.stderr.readlines()), daemon=True).start()
    timer = threading.Timer(TIMEOUT_S, lambda: proc_ctl.kill_tree(proc.pid, force=False))
    timer.start()

    result = None
    last_text = ""
    tool_paths, bash_cmds = set(), []
    try:
        for line in proc.stdout:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if not isinstance(d, dict):
                continue
            sid_seen = d.get("conversation_id") or d.get("session_id")
            if sid_seen and not new_session:
                new_session = str(sid_seen)
            t = d.get("type")
            if t == "assistant":
                for blk in (d.get("message") or {}).get("content") or []:
                    if blk.get("type") == "tool_use" and blk.get("name") != "StructuredOutput":
                        inp = blk.get("input") or {}
                        fp = inp.get("file_path") or inp.get("Path") or inp.get("path")
                        if blk.get("name") in WRITE_TOOLS and fp:
                            tool_paths.add(os.path.relpath(os.path.abspath(os.path.join(BASE, fp)), BASE))
                        elif blk.get("name") in BASH_TOOLS:
                            bash_cmds.append(str(inp.get("command") or inp.get("CommandLine") or ""))
                        event(mid, "tool", describe_tool(blk.get("name"), inp))
                    elif blk.get("type") == "text" and blk.get("text", "").strip():
                        last_text = blk["text"].strip()
                        event(mid, "text", last_text[:400])
            elif t in ("tool_use", "tool_call", "step_update"):
                name = d.get("tool_name") or d.get("name") or (d.get("tool") or {}).get("name") or ""
                inp = d.get("input") or d.get("args") or (d.get("tool") or {}).get("input") or {}
                if name:
                    fp = inp.get("file_path") or inp.get("Path") or inp.get("path") if isinstance(inp, dict) else None
                    if name in WRITE_TOOLS and fp:
                        tool_paths.add(os.path.relpath(os.path.abspath(os.path.join(BASE, fp)), BASE))
                    elif name in BASH_TOOLS and isinstance(inp, dict):
                        bash_cmds.append(str(inp.get("command") or inp.get("CommandLine") or ""))
                    event(mid, "tool", describe_tool(name, inp if isinstance(inp, dict) else {}))
                elif d.get("text"):
                    last_text = str(d["text"]).strip()
                    event(mid, "text", last_text[:400])
            elif t == "result" or any(k in d for k in ("structured_output", "response")):
                result = d
        proc.wait()
    finally:
        timer.cancel()

    try:
        info["diff"], outside = own_changes(diff_since(run_id), tool_paths, bash_cmds)
        if outside:
            info["diff_outside"] = outside
    except (OSError, ValueError) as e:
        info["diff"] = {"changed": [], "added": [], "deleted": [], "error": str(e)}
    touched = info["diff"]["changed"] + info["diff"]["added"] + info["diff"]["deleted"]
    if not touched:
        shutil.rmtree(os.path.join(SNAP_ROOT, run_id), ignore_errors=True)
        info["run_id"] = None
    else:
        try:
            mp = os.path.join(SNAP_ROOT, run_id, "manifest.json")
            mf = json.load(open(mp))
            mf["agent_files"] = touched
            json.dump(mf, open(mp, "w"), ensure_ascii=False)
        except (OSError, ValueError):
            pass
    code_py = [f for f in touched if f.endswith(".py")]
    raw_sess = (result or {}).get("conversation_id") or (result or {}).get("session_id") or new_session or same_prov_sid
    sess = encode_session(provider, raw_sess) if raw_sess else chat["agent_session"]

    if not result:
        if provider == "agy" and proc.returncode == 0 and last_text:
            result = {"response": last_text}
        else:
            tail = "".join(stderr_buf[-5:]).strip()[-400:]
            why = "quá thời gian" if proc.returncode in (-signal.SIGTERM, 143) else f"mã {proc.returncode}"
            con = db()
            stopped = json.loads(con.execute("SELECT agent_json FROM chat_messages WHERE id=?", (mid,))
                                 .fetchone()["agent_json"] or "{}").get("stop_requested")
            con.close()
            if stopped:
                why, tail = "bạn đã bấm Dừng", ""
            elif prof and claude_profiles.account_error(tail):
                why = claude_profiles.account_hint(prof, tail)
            elif provider == "agy" and claude_profiles.account_error(tail):
                why = f"Antigravity CLI hết lượt hoặc chưa đăng nhập ({tail}) — kiểm tra `agy usage`."
                tail = ""
            info["needs_restart"] = bool(code_py)
            return _finish(mid, cid, "error", error=f"Agent dừng giữa chừng ({why}). {tail}".strip(),
                           info=info, session=sess)

    if provider == "agy":
        out = extract_agy_result(result, code_py=code_py)
        info["needs_restart"] = out["needs_restart"]
        info["turns"] = result.get("num_turns")
        if result.get("is_error") or str(result.get("status") or "").lower() in ("error", "failed"):
            err_msg = result.get("error") or result.get("result") or result.get("response") or "lỗi không rõ"
            return _finish(mid, cid, "error", error="Antigravity CLI báo lỗi: " + str(err_msg)[:400],
                           info=info, session=sess)
        return _finish(mid, cid, "done", reply=out["reply"] or "Xong.", info=info, session=sess)

    out = result.get("structured_output")
    if not isinstance(out, dict):
        try:
            out = json.loads(result.get("result") or "")
        except (ValueError, TypeError):
            out = {"reply": str(result.get("result") or "").strip(), "needs_restart": bool(code_py)}
    info["needs_restart"] = bool(out.get("needs_restart")) or bool(code_py)
    info["cost_usd"] = result.get("total_cost_usd")
    info["turns"] = result.get("num_turns")
    if result.get("is_error"):
        return _finish(mid, cid, "error", error="Claude Code báo lỗi: " + str(result.get("result"))[:400],
                       info=info, session=sess)
    _finish(mid, cid, "done", reply=str(out.get("reply") or "").strip() or "Xong.", info=info, session=sess)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--message", type=int)
    ap.add_argument("--rollback")
    a = ap.parse_args()
    if a.rollback:
        d = rollback(a.rollback)
        print("Đã hoàn tác:", json.dumps(d, ensure_ascii=False))
        print("Khởi động lại server (Ctrl+C rồi ./start.sh) để chạy bản cũ.")
        return
    try:
        run(a.message)
    except Exception as e:  # noqa: BLE001 — lỗi gì cũng phải ghi ra, không để pending mãi
        con = db()
        row = con.execute("SELECT chat_id FROM chat_messages WHERE id=?", (a.message,)).fetchone()
        con.close()
        if row:
            _finish(a.message, row["chat_id"], "error", error=f"Lỗi bộ chạy agent: {e}")
        raise


if __name__ == "__main__":
    main()
