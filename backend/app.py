#!/usr/bin/env python3
"""Tool Tạo Video Whiteboard Hand — MVP v0.1.

Web app local, 1 người dùng. Backend FastAPI + SQLite (stdlib sqlite3),
frontend tĩnh ở ../frontend. Không đăng thật, không lưu credential.
Chạy:  ./start.sh   rồi mở http://localhost:8090
"""
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import uuid

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from render import versions as VS

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.environ.get("VIDEO_TOOL_DATA_DIR") or os.path.join(BASE, "data")  # đổi để thử trên bản sao
# Chủ sở hữu của job / lượt chat chạy trong thread của server này. PID giữ nguyên sau os.execv
# (khởi động lại tại chỗ) nên kèm mã phiên ngẫu nhiên để phân biệt.
SERVER_OWNER = f"srv:{os.getpid()}:{uuid.uuid4().hex[:8]}"
DB_PATH = os.path.join(DATA, "video_tool.db")
FRONTEND = os.path.join(BASE, "frontend")
SEED_PATH = os.path.join(DATA, "seed_topics.json")
YOUR_FILES = os.environ.get("VIDEO_TOOL_EXPORT_DIR") or os.path.join(DATA, "exports")

app = FastAPI(title="Tool Tạo Video — Whiteboard Hand v0.4")

# ---------------- DB ----------------

def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    os.makedirs(DATA, exist_ok=True)
    os.makedirs(os.path.join(DATA, "projects"), exist_ok=True)
    con = db()
    con.executescript("""
    CREATE TABLE IF NOT EXISTS projects(
      id TEXT PRIMARY KEY, day INTEGER, title TEXT, hook TEXT, status TEXT,
      script_json TEXT, dsl_json TEXT, voice_status TEXT, video_path TEXT,
      duration_s REAL, scheduled_at TEXT, created_at REAL,
      template_id TEXT DEFAULT 't1');
    CREATE TABLE IF NOT EXISTS jobs(
      id TEXT PRIMARY KEY, project_id TEXT, step TEXT, status TEXT,
      progress INTEGER, message TEXT, error TEXT, created_at REAL, updated_at REAL);
    CREATE TABLE IF NOT EXISTS job_events(
      id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT, t REAL, step TEXT, message TEXT);
    CREATE INDEX IF NOT EXISTS idx_job_events_job ON job_events(job_id, id);
    CREATE TABLE IF NOT EXISTS posts(
      project_id TEXT, platform TEXT, caption TEXT, status TEXT,
      posted_at TEXT, PRIMARY KEY(project_id, platform));
    CREATE TABLE IF NOT EXISTS settings(
      key TEXT PRIMARY KEY, value TEXT);
    CREATE TABLE IF NOT EXISTS series(
      id TEXT PRIMARY KEY, name TEXT, description TEXT, unit TEXT DEFAULT 'Tập',
      template_id TEXT DEFAULT 't1', schedule_time TEXT DEFAULT '19:30',
      hashtags TEXT DEFAULT '', kind TEXT DEFAULT 'plan', position INTEGER,
      created_at REAL);
    CREATE TABLE IF NOT EXISTS episodes(
      id TEXT PRIMARY KEY, series_id TEXT, n INTEGER, title TEXT, hook TEXT,
      ideas_json TEXT, created_at REAL);
    CREATE TABLE IF NOT EXISTS ai_outlines(
      episode_id TEXT PRIMARY KEY, status TEXT, scenes_json TEXT, note TEXT, error TEXT,
      format_json TEXT, updated_at REAL);
    CREATE TABLE IF NOT EXISTS chats(
      id TEXT PRIMARY KEY, title TEXT, context_label TEXT, created_at REAL, updated_at REAL);
    CREATE TABLE IF NOT EXISTS chat_messages(
      id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id TEXT, role TEXT, content TEXT,
      status TEXT DEFAULT 'done', error TEXT, proposals_json TEXT, visual_fixes_json TEXT,
      project_id TEXT, saw_images INTEGER DEFAULT 0, fixes_applied INTEGER DEFAULT 0,
      request_json TEXT, created_at REAL, updated_at REAL);
    CREATE INDEX IF NOT EXISTS idx_chat_messages_chat ON chat_messages(chat_id, id);
    """)
    con.commit()
    # migration v0.4: DB cũ chưa có cột template_id
    cols = [r[1] for r in con.execute("PRAGMA table_info(projects)").fetchall()]
    if "template_id" not in cols:
        con.execute("ALTER TABLE projects ADD COLUMN template_id TEXT DEFAULT 't1'")
        con.execute("UPDATE projects SET template_id='t1' WHERE template_id IS NULL")
        con.commit()
    # migration v0.6: project thuộc 1 tập của 1 series
    for col in ("series_id", "episode_id"):
        if col not in cols:
            con.execute(f"ALTER TABLE projects ADD COLUMN {col} TEXT")
    # migration v0.7: lịch sử dựng — ghi lại máy dựng và phong cách của từng lần chạy
    jcols = [r[1] for r in con.execute("PRAGMA table_info(jobs)").fetchall()]
    for col in ("renderer", "template_id"):
        if col not in jcols:
            con.execute(f"ALTER TABLE jobs ADD COLUMN {col} TEXT")
    # migration v0.8: định dạng video (số cảnh + thời lượng) theo series / từng video;
    # script_locked = kịch bản đã sửa riêng (AI/tay) → "Tạo lại video" giữ nguyên, không viết lại từ khuôn
    scols = [r[1] for r in con.execute("PRAGMA table_info(series)").fetchall()]
    if "format_json" not in scols:
        con.execute("ALTER TABLE series ADD COLUMN format_json TEXT")
    pcols = [r[1] for r in con.execute("PRAGMA table_info(projects)").fetchall()]
    if "format_json" not in pcols:
        con.execute("ALTER TABLE projects ADD COLUMN format_json TEXT")
    if "script_locked" not in pcols:
        con.execute("ALTER TABLE projects ADD COLUMN script_locked INTEGER DEFAULT 0")
    # migration v1.2: trao đổi với AI về dàn ý ở màn Tạo video (lưu theo tập, cùng bản dàn ý AI)
    ocols = [r[1] for r in con.execute("PRAGMA table_info(ai_outlines)").fetchall()]
    for col in ("chat_json", "chat_status", "chat_error", "source"):
        if col not in ocols:
            con.execute(f"ALTER TABLE ai_outlines ADD COLUMN {col} TEXT")
    # migration v1.0: cấu hình dựng (máy dựng, giọng, tốc độ, model AI) theo series / từng video / từng lần dựng
    if "build_json" not in scols:
        con.execute("ALTER TABLE series ADD COLUMN build_json TEXT")
    if "build_json" not in pcols:
        con.execute("ALTER TABLE projects ADD COLUMN build_json TEXT")
    if "build_json" not in [r[1] for r in con.execute("PRAGMA table_info(jobs)").fetchall()]:
        con.execute("ALTER TABLE jobs ADD COLUMN build_json TEXT")
    # migration v0.9: trợ lý Toàn quyền (agent) + chủ sở hữu của việc đang chạy
    con.executescript("""
    CREATE TABLE IF NOT EXISTS agent_events(
      id INTEGER PRIMARY KEY AUTOINCREMENT, message_id INTEGER, t REAL, kind TEXT, text TEXT);
    CREATE INDEX IF NOT EXISTS idx_agent_events_msg ON agent_events(message_id, id);
    """)
    if "owner" not in [r[1] for r in con.execute("PRAGMA table_info(jobs)").fetchall()]:
        con.execute("ALTER TABLE jobs ADD COLUMN owner TEXT")
    # migration v1.1: đăng bài tự động qua Chrome DevTools MCP
    pcols = [r[1] for r in con.execute("PRAGMA table_info(posts)").fetchall()]
    for col in ("due_at", "post_url", "message", "error", "owner", "updated_at"):
        if col not in pcols:
            con.execute(f"ALTER TABLE posts ADD COLUMN {col} TEXT")
    if "agent_session" not in [r[1] for r in con.execute("PRAGMA table_info(chats)").fetchall()]:
        con.execute("ALTER TABLE chats ADD COLUMN agent_session TEXT")
    mcols = [r[1] for r in con.execute("PRAGMA table_info(chat_messages)").fetchall()]
    for col, typ in (("mode", "TEXT DEFAULT 'chat'"), ("owner", "TEXT"), ("agent_json", "TEXT")):
        if col not in mcols:
            con.execute(f"ALTER TABLE chat_messages ADD COLUMN {col} {typ}")
    mcols = [r[1] for r in con.execute("PRAGMA table_info(chat_messages)").fetchall()]
    for col, typ in (("script_update_json", "TEXT"), ("series_format_json", "TEXT"),
                     ("script_applied", "INTEGER DEFAULT 0"), ("series_format_applied", "INTEGER DEFAULT 0")):
        if col not in mcols:
            con.execute(f"ALTER TABLE chat_messages ADD COLUMN {col} {typ}")
    con.commit()
    # defaults: tự chọn AI CLI thực sự có sẵn trên máy thay vì mặc định mù sang claude
    from render import ai_provider as AP
    default_ai = "claude" if AP.claude_bin() else ("agy" if AP.agy_bin() else "claude")
    for k, v in [("voice_provider", "edge_tts_draft"),
                 ("voice_name", "vi-VN-NamMinhNeural"),
                 ("schedule_time", "19:30"),
                 ("renderer", "local"),
                 ("ai_provider", default_ai),
                 ("agy_model", ""),
                 ("museai_url", ""),
                 ("publish_note", "Đăng bài chạy qua trình duyệt riêng của xưởng — chưa nối tài khoản nào.")]:
        con.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (k, v))
    # chỉ seed Day 1 + Day 2 là "done" khi thực sự có file video.mp4 trên máy (tránh thẻ ma)
    seed = json.load(open(SEED_PATH, encoding="utf-8"))
    for t in seed["topics"]:
        if t["day"] not in (1, 2):
            continue
        src = os.path.join(YOUR_FILES, t["video"])
        if not os.path.exists(src):
            continue
        pid = f"day{t['day']}"
        row = con.execute("SELECT id FROM projects WHERE id=?", (pid,)).fetchone()
        if row:
            continue
        pdir = os.path.join(DATA, "projects", pid)
        os.makedirs(pdir, exist_ok=True)
        shutil.copy2(src, os.path.join(pdir, "video.mp4"))
        video_rel = f"data/projects/{pid}/video.mp4"
        con.execute(
            "INSERT INTO projects(id,day,title,hook,status,script_json,dsl_json,"
            "voice_status,video_path,duration_s,created_at,template_id)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (pid, t["day"], t["title"], t["hook"], "done", "[]", "[]", "ronan",
             video_rel, t.get("duration_s"), time.time(), "t1"))
    con.commit()
    migrate_series(con, seed)
    recover_stuck_jobs(con)
    con.close()


def pid_alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, ValueError, TypeError):
        return False


def owner_alive(owner):
    """'srv:<pid>:<phiên>' = thread trong 1 server; 'agent:<pid>' = tiến trình agent tách riêng.
    NULL (bản cũ) = coi như đã chết."""
    parts = str(owner or "").split(":")
    if len(parts) < 2 or not parts[1].isdigit():
        return False
    pid = int(parts[1])
    if pid == os.getpid():  # chính tiến trình này: chỉ sống nếu đúng phiên hiện tại
        return owner == SERVER_OWNER
    return pid_alive(pid)


def recover_stuck_jobs(con):
    """Job chạy trong thread nền — server tắt/khởi động lại thì thread mất, job kẹt
    "running" mãi và chặn luôn việc dựng lại. Khi khởi động: đánh dấu lỗi rõ ràng — nhưng CHỈ
    việc mà chủ sở hữu đã chết (server khác còn chạy trên cùng DB thì để yên việc của nó)."""
    now = time.time()
    con.execute("UPDATE ai_outlines SET status='error', error='Server khởi động lại giữa chừng — thử lại.' "
                "WHERE status='running'")
    con.execute("UPDATE ai_outlines SET chat_status='error', chat_error='Server khởi động lại giữa chừng — gửi lại.' "
                "WHERE chat_status='pending'")
    dead = [r["id"] for r in con.execute("SELECT id, owner FROM jobs WHERE status='running'").fetchall()
            if not owner_alive(r["owner"])]
    for jid in dead:
        con.execute("INSERT INTO job_events(job_id,t,step,message) VALUES(?,?,?,?)",
                    (jid, now, "error", "Server đã tắt hoặc khởi động lại khi đang dựng"))
        con.execute("UPDATE jobs SET status='failed', step='error', progress=0, updated_at=?,"
                    " message='Server tắt giữa chừng', error='Server đã tắt hoặc khởi động lại khi đang dựng"
                    " — bấm Tạo lại video.' WHERE id=?", (now, jid))
    live = {r["project_id"] for r in con.execute("SELECT project_id FROM jobs WHERE status='running'").fetchall()}
    for r in con.execute("SELECT id, video_path FROM projects WHERE status='rendering'").fetchall():
        if r["id"] in live:
            continue
        has_video = r["video_path"] and os.path.exists(os.path.join(BASE, r["video_path"]))
        con.execute("UPDATE projects SET status=? WHERE id=?", ("done" if has_video else "failed", r["id"]))
    # Đang đăng dở mà server tắt: KHÔNG tự đăng lại (có thể bài đã lên) — báo để người dùng kiểm tra.
    for r in con.execute("SELECT project_id, platform, owner FROM posts WHERE status='publishing'").fetchall():
        if not owner_alive(r["owner"]):
            con.execute("UPDATE posts SET status='failed', updated_at=?, error=? WHERE project_id=? AND platform=?",
                        (time.strftime("%Y-%m-%d %H:%M"), "Server tắt khi đang đăng — chưa chắc bài đã lên, "
                         "kiểm tra trên nền tảng trước khi đăng lại.", r["project_id"], r["platform"]))
    # Lượt trợ lý AI đang trả lời dở khi chủ của nó đã chết → báo lỗi để người dùng bấm Thử lại.
    # Agent Toàn quyền chạy tiến trình riêng nên vẫn sống qua lần khởi động lại server.
    for r in con.execute("SELECT id, owner FROM chat_messages WHERE status='pending'").fetchall():
        if not owner_alive(r["owner"]):
            con.execute("UPDATE chat_messages SET status='error', updated_at=?, error='Server đã tắt hoặc"
                        " khởi động lại khi AI đang trả lời — bấm Thử lại.' WHERE id=?", (now, r["id"]))
    con.commit()


SERIES1 = "s1"        # series khoa học 30 ngày có sẵn (từ seed_topics.json)
LOOSE = "le"          # series "Chủ đề lẻ": video ngoài mọi kế hoạch


def migrate_series(con, seed):
    """v0.6: tạo series từ seed 30 ngày + series Chủ đề lẻ, gắn project cũ vào tập.
    Chạy mỗi lần khởi động nhưng chỉ làm phần còn thiếu (an toàn khi chạy lại)."""
    now = time.time()
    if not con.execute("SELECT 1 FROM series WHERE id=?", (SERIES1,)).fetchone():
        st = con.execute("SELECT value FROM settings WHERE key='schedule_time'").fetchone()
        con.execute("INSERT INTO series(id,name,description,unit,template_id,schedule_time,"
                    "hashtags,kind,position,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (SERIES1, "Khoa học 30 ngày",
                     "30 câu hỏi “Vì sao…?” về khoa học đời thường, mỗi ngày 1 video.",
                     "Ngày", "t1", st["value"] if st else "19:30",
                     "#khoahoc #visao #khoahocvui #giaithich #shorts", "plan", 1, now))
        for t in seed["topics"]:
            con.execute("INSERT OR IGNORE INTO episodes(id,series_id,n,title,hook,ideas_json,created_at)"
                        " VALUES(?,?,?,?,?,?,?)",
                        (f"s1e{t['day']}", SERIES1, t["day"], t["title"], t.get("hook", ""),
                         json.dumps(t.get("ideas", []), ensure_ascii=False), now))
    if not con.execute("SELECT 1 FROM series WHERE id=?", (LOOSE,)).fetchone():
        con.execute("INSERT INTO series(id,name,description,unit,template_id,schedule_time,"
                    "hashtags,kind,position,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (LOOSE, "Chủ đề lẻ", "Video làm riêng, ngoài các series có kế hoạch.",
                     "Tập", "t1", "19:30", "", "loose", 9999, now))
    seed_days = {t["day"] for t in seed["topics"]}
    for r in con.execute("SELECT * FROM projects WHERE series_id IS NULL").fetchall():
        if r["day"] in seed_days:
            con.execute("UPDATE projects SET series_id=?, episode_id=? WHERE id=?",
                        (SERIES1, f"s1e{r['day']}", r["id"]))
            continue
        # Chủ đề tự nhập v0.5 (ngày > 30) → 1 tập trong Chủ đề lẻ; ý chính lấy lại từ kịch bản
        scenes = json.loads(r["script_json"] or "[]")
        ideas = [sc.get("caption", "") for sc in scenes[1:4]
                 if sc.get("caption") and sc.get("caption") != r["title"]]
        n = (con.execute("SELECT MAX(n) FROM episodes WHERE series_id=?", (LOOSE,)).fetchone()[0] or 0) + 1
        eid = "e" + uuid.uuid4().hex[:8]
        con.execute("INSERT INTO episodes(id,series_id,n,title,hook,ideas_json,created_at)"
                    " VALUES(?,?,?,?,?,?,?)",
                    (eid, LOOSE, n, r["title"], r["hook"] or "", json.dumps(ideas, ensure_ascii=False),
                     r["created_at"] or now))
        con.execute("UPDATE projects SET series_id=?, episode_id=?, day=? WHERE id=?",
                    (LOOSE, eid, n, r["id"]))
    con.commit()


def project_poster_path(pid):
    """Ảnh bìa ưu tiên cho thẻ video: cover_9x16.jpg, sau đó frames/frame1.jpg."""
    if not pid or os.path.basename(str(pid)) != str(pid) or str(pid) in (".", ".."):
        return None
    pdir = os.path.join(DATA, "projects", str(pid))
    for rel in ("cover_9x16.jpg", "frames/frame1.jpg"):
        if os.path.isfile(os.path.join(pdir, rel)):
            return f"data/projects/{pid}/{rel}"
    return None


def row_to_project(r):
    d = dict(r)
    d["script"] = json.loads(d.pop("script_json") or "[]")
    d["dsl"] = json.loads(d.pop("dsl_json") or "[]")
    d["captions"] = {}
    fo = d.pop("format_json", None)
    d["format_override"] = json.loads(fo) if fo else None
    from render import buildcfg as B
    d["build_override"] = B.load(d.pop("build_json", None))
    d["script_locked"] = bool(d.get("script_locked"))
    d["poster_path"] = project_poster_path(d.get("id"))
    return d


def series_format(srow):
    from render import auto as A
    keys = srow.keys() if hasattr(srow, "keys") else srow
    return A.norm_format(srow["format_json"] if "format_json" in keys else None)


def project_format(con, r):
    """Định dạng hiệu lực của 1 video: đè riêng của video → của series → mặc định kênh."""
    from render import auto as A
    if r["format_json"]:
        return A.norm_format(r["format_json"])
    srow = con.execute("SELECT * FROM series WHERE id=?", (r["series_id"],)).fetchone() if r["series_id"] else None
    return series_format(srow) if srow else A.norm_format(None)


def settings_dict(con):
    return {k: v for k, v in con.execute("SELECT key,value FROM settings").fetchall()}


def project_build(con, r):
    """Cấu hình dựng hiệu lực của 1 video: riêng video → series → Cài đặt chung. Trả (eff, nguồn)."""
    from render import buildcfg as B
    srow = con.execute("SELECT build_json FROM series WHERE id=?", (r["series_id"],)).fetchone() \
        if r["series_id"] else None
    return B.resolve(settings_dict(con), srow["build_json"] if srow else None, r["build_json"])


def build_body(raw):
    """Đọc 'build' từ body: 'series' / {} = bỏ hết đè riêng; dict = các mục chọn khác. Sai → 400."""
    from render import buildcfg as B
    if raw == "series":
        return None
    try:
        b = B.norm(raw)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return json.dumps(b) if b else None


def format_info(fmt, scenes=None):
    from render import auto as A
    wmin, wmax = A.word_range(fmt)
    out = {"format": fmt, "format_label": A.format_label(fmt), "word_min": wmin, "word_max": wmax}
    if scenes is not None:
        wc = A.word_count(scenes)
        out.update(word_count=wc, est_seconds=A.est_seconds(wc), in_range=wmin <= wc <= wmax)
    return out


def get_project_or_404(pid):
    con = db()
    r = con.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
    con.close()
    if not r:
        raise HTTPException(404, "Không tìm thấy video")
    return r


# ---------------- helpers ----------------

STATUS_RANK = {"scheduled": 6, "done": 5, "rendering": 4, "qc_fail": 3, "failed": 2, "draft": 1}


def series_or_404(con, sid):
    r = con.execute("SELECT * FROM series WHERE id=?", (sid,)).fetchone()
    if not r:
        con.close()
        raise HTTPException(404, "Không tìm thấy series")
    return dict(r)


def episode_dict(r):
    d = dict(r)
    d["ideas"] = json.loads(d.pop("ideas_json") or "[]")
    return d


def episodes_of(con, sid):
    return [episode_dict(r) for r in con.execute(
        "SELECT * FROM episodes WHERE series_id=? ORDER BY n", (sid,)).fetchall()]


def best_projects(con, sid=None):
    """{episode_id: project tốt nhất} — 1 tập có thể có vài bản làm lại."""
    q = "SELECT * FROM projects" + (" WHERE series_id=?" if sid else "")
    best = {}
    for r in con.execute(q, (sid,) if sid else ()).fetchall():
        p = dict(r)
        cur = best.get(p["episode_id"])
        if not cur or STATUS_RANK.get(p["status"], 0) > STATUS_RANK.get(cur["status"], 0):
            best[p["episode_id"]] = p
    return best


def topic_of(ep):
    """Tập → dict topic mà render/auto + render/suggest dùng ("day" = số thứ tự tập)."""
    return {"day": ep["n"], "title": ep["title"], "hook": ep.get("hook") or "",
            "ideas": ep.get("ideas") or [], "episode_id": ep["id"]}


def clean_episode(e):
    title = str((e or {}).get("title") or "").strip()[:120]
    if not title:
        return None
    ideas = [str(x).strip()[:160] for x in ((e or {}).get("ideas") or []) if str(x).strip()][:3]
    return {"title": title, "hook": str(e.get("hook") or "").strip()[:200], "ideas": ideas}


def add_episodes(con, sid, items):
    n = (con.execute("SELECT MAX(n) FROM episodes WHERE series_id=?", (sid,)).fetchone()[0] or 0)
    ids = []
    for e in items:
        e = clean_episode(e)
        if not e:
            continue
        n += 1
        eid = "e" + uuid.uuid4().hex[:8]
        con.execute("INSERT INTO episodes(id,series_id,n,title,hook,ideas_json,created_at)"
                    " VALUES(?,?,?,?,?,?,?)",
                    (eid, sid, n, e["title"], e["hook"], json.dumps(e["ideas"], ensure_ascii=False),
                     time.time()))
        ids.append(eid)
    return ids


def series_stats(con, srow):
    eps = con.execute("SELECT id FROM episodes WHERE series_id=?", (srow["id"],)).fetchall()
    best = best_projects(con, srow["id"])
    sts = [best[e["id"]]["status"] for e in eps if e["id"] in best]
    nxt = con.execute("SELECT n FROM episodes WHERE series_id=? AND id NOT IN "
                      "(SELECT episode_id FROM projects WHERE episode_id IS NOT NULL) ORDER BY n LIMIT 1",
                      (srow["id"],)).fetchone()
    from render import auto as A
    fmt = series_format(srow)
    srow = dict(srow)
    srow.pop("format_json", None)
    from render import buildcfg as B
    srow["build"] = B.load(srow.pop("build_json", None))
    return dict(srow, format=fmt, format_label=A.format_label(fmt), episode_count=len(eps),
                done_count=sum(s in ("done", "scheduled") for s in sts),
                scheduled_count=sum(s == "scheduled" for s in sts),
                working_count=sum(s in ("draft", "rendering", "failed", "qc_fail") for s in sts),
                next_n=nxt["n"] if nxt else None)

def set_job(job_id, **kw):
    """Cập nhật job + ghi nhật ký (job_events) mỗi khi đổi bước hoặc có thông điệp mới.
    Job đã bấm "Dừng" thì luồng dựng không được ghi đè trạng thái nữa."""
    from render import jobctl as JC
    if JC.is_cancelled(job_id):
        return
    now = time.time()
    con = db()
    sets = ", ".join(f"{k}=?" for k in kw)
    # Chỉ ghi khi job còn chạy: job đã dừng/xong thì giữ nguyên kết quả cuối
    cur = con.execute(f"UPDATE jobs SET {sets}, updated_at=? WHERE id=? AND status='running'",
                      (*kw.values(), now, job_id))
    if cur.rowcount and ("step" in kw or "message" in kw or "error" in kw):
        j = con.execute("SELECT step, message, error FROM jobs WHERE id=?", (job_id,)).fetchone()
        last = con.execute("SELECT step, message FROM job_events WHERE job_id=? ORDER BY id DESC LIMIT 1",
                           (job_id,)).fetchone()
        msg = (j["error"] if kw.get("error") else j["message"]) or ""
        if j and (not last or (last["step"], last["message"]) != (j["step"], msg)):
            con.execute("INSERT INTO job_events(job_id,t,step,message) VALUES(?,?,?,?)",
                        (job_id, now, j["step"], msg))
    con.commit()
    con.close()


# ---------------- Kết quả từng bước trong lúc dựng (v2.5) ----------------
# Hoang 14/11/2026: "muốn xem được kết quả của từng step, xong tới đâu view tới đó".
# Chỉ giữ trong bộ nhớ (job chết theo server): kịch bản, hình từng cảnh (để vẽ ảnh xem trước khi
# được hỏi), số cảnh đã có giọng / đã dựng xong. Ảnh xem trước nằm ở data/projects/<id>/live/.
LIVE = {}
LIVE_LOCK = threading.Lock()


def live_start(job_id, project_id, scenes, wc, renderer, look):
    LIVE[job_id] = {"pid": project_id, "n": len(scenes), "renderer": renderer, "look": look, "words": wc,
                    "script": [{"title": s.get("title", ""), "text": s.get("text", ""),
                                "caption": s.get("caption", ""), "visual": s.get("visual", "")} for s in scenes],
                    "draw": {}, "voice": 0, "voice_status": [], "render": 0, "clips": renderer == "local",
                    "seq": 0}
    for old in list(LIVE)[:-8]:   # chỉ giữ vài lượt gần nhất
        LIVE.pop(old, None)
    d = os.path.join(DATA, "projects", project_id, "live")
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d, exist_ok=True)
    return LIVE[job_id]


def live_draw(L, n, payload, ai):
    L["seq"] += 1
    L["draw"][n] = {"payload": payload, "ai": bool(ai), "v": L["seq"]}


def job_steps(events, end_t):
    """Từ nhật ký → [{step, start, end}] theo thứ tự lần đầu gặp mỗi bước."""
    out = []
    for e in events:
        if e["step"] in ("done", "error"):
            break
        if not out or out[-1]["step"] != e["step"]:
            if out:
                out[-1]["end"] = e["t"]
            out.append({"step": e["step"], "start": e["t"], "end": None})
    if out and end_t:
        out[-1]["end"] = end_t
    return out


def ffprobe_info(path):
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height",
         "-show_entries", "format=duration",
         "-of", "json", path]).decode()
    j = json.loads(out)
    st = j["streams"][0] if j.get("streams") else {}
    audio = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a",
                            "-show_entries", "stream=codec_type", "-of", "csv=p=0", path],
                           capture_output=True, text=True)
    return {"width": st.get("width"), "height": st.get("height"),
            "duration_s": round(float(j["format"]["duration"]), 2),
            "has_audio": "audio" in audio.stdout}


# ---------------- auto pipeline (background thread) ----------------

def frame_is_flat(fp, thresh=6.0):
    """True nếu frame gần như một màu (độ lệch chuẩn độ sáng rất thấp)."""
    try:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", fp, "-vf", "scale=96:54,format=gray",
                              "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    except Exception:
        return False
    if not raw:
        return False
    m = sum(raw) / len(raw)
    return (sum((b - m) ** 2 for b in raw) / len(raw)) ** 0.5 < thresh


def finish_qc(job_id, project_id, pdir, out_path, durations, extra, voice_status, done_msg):
    """Bước QC chung cho cả render tại máy và MuseAI. durations=None → chia đều theo số cảnh
    (extra["scene_count"], mặc định 6). Thời lượng lệch định dạng chỉ ghi chú, không đánh trượt."""
    n = (len(durations) if durations else int(extra.get("scene_count") or 6))
    set_job(job_id, step="qc", status="running", progress=85,
            message=f"Đang kiểm tra QC: ffprobe + {n} frame giữa cảnh…")
    info = ffprobe_info(out_path)
    ok = (info["width"] == 1080 and info["height"] == 1920 and info["has_audio"])
    if not durations:
        durations = [info["duration_s"] / n] * n
    fmt = extra.get("format")
    if fmt:
        extra = dict(extra, duration_ok=fmt["dur_min"] - 5 <= info["duration_s"] <= fmt["dur_max"] + 5)
    frames, flat, t0 = [], [], 0.0
    for i, d in enumerate(durations):
        mid = t0 + d / 2
        fp = os.path.join(pdir, "frames", f"frame{i + 1}.jpg")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(mid),
                        "-i", out_path, "-frames:v", "1", "-q:v", "3", fp],
                       check=True)
        frames.append(f"data/projects/{project_id}/frames/frame{i + 1}.jpg")
        if frame_is_flat(fp):
            flat.append(i + 1)
        t0 += d
    if len(flat) >= 2:  # nhiều cảnh trống/một màu → hình không khớp nội dung
        ok = False
    from render import jobctl as JC
    JC.check(job_id)
    qc = {"info": info, "ok": ok, "frames": frames,
          "scene_durations": [round(d, 2) for d in durations],
          "flat_scenes": flat, **extra, "job_id": job_id}  # lần dựng tạo ra video này (lịch sử ↔ video)
    with open(os.path.join(pdir, "qc.json"), "w") as f:
        json.dump(qc, f, ensure_ascii=False, indent=2)
    con = db()
    con.execute("UPDATE projects SET status=?, voice_status=?, video_path=?,"
                " duration_s=? WHERE id=?",
                ("done" if ok else "qc_fail", voice_status,
                 f"data/projects/{project_id}/video.mp4",
                 info["duration_s"], project_id))
    con.commit()
    con.close()
    if not ok:
        why = (f"cảnh {flat} gần như một màu, không có hình vẽ theo nội dung"
               if len(flat) >= 2 else str(info))
        raise RuntimeError(f"QC không đạt: {why}")
    set_job(job_id, step="done", status="done", progress=100,
            message=done_msg.replace("Xong! ", f"Xong! {info['duration_s']}s, ", 1))


def run_museai(job_id, project_id, r, pdir, scenes, dsl, wc, src, cfg, fmt=None, build=None):
    """Bước draw+voice+render giao cho MuseAI qua Claude CLI + Chrome DevTools MCP."""
    from render import museai as M
    set_job(job_id, step="render", status="running", progress=30,
            message="Đang mở MuseAI trên Chrome (Claude điều khiển)…")

    def progress(msg):
        set_job(job_id, message=msg[:200])

    out_path = os.path.join(pdir, "video.mp4")
    project = {"title": r["title"], "hook": r["hook"]}
    result, note = M.render(pdir, project, scenes, dsl, cfg.get("museai_url", "").strip(),
                            job_id, out_path, on_progress=progress, fmt=fmt,
                            model=(build or {}).get("museai_model"))
    finish_qc(job_id, project_id, pdir, out_path, None, {
        "word_count": wc, "script_source": src, "voice_status": "museai", "format": fmt,
        "scene_count": len(scenes),
        "renderer": "museai", "museai_note": note, "build": build,
        "museai_project_url": result.get("museai_project_url", "")},
        "museai", f"Xong! {wc} từ, render bằng MuseAI ({note})")


def archive_video(pid, title=None, exclude_job=None):
    """Chụp video hiện tại vào versions/ (render/versions.py), kèm thông tin lần dựng đã tạo ra nó."""
    from render import buildcfg as B
    con = db()
    j = con.execute("SELECT id, build_json FROM jobs WHERE project_id=? AND status='done' AND id<>?"
                    " ORDER BY created_at DESC LIMIT 1", (pid, exclude_job or "")).fetchone()
    con.close()
    extra = {"title": title}
    if j:
        extra["job_id"] = j["id"]
        if j["build_json"]:
            extra["build_summary"] = B.summary(dict(B.defaults(), **B.load(j["build_json"])))
    try:
        return VS.snapshot(os.path.join(DATA, "projects", pid), extra)
    except OSError:
        return None


def run_auto(job_id, project_id):
    import contextlib
    from render import ai_provider as AP
    from render import gateway as GW
    from render import jobctl as JC
    snap = None
    _t0 = time.monotonic()
    _trace_id = uuid.uuid4().hex[:16]
    _model_id = "unknown"
    _phash = ""
    _retries_used = 0
    _stack = contextlib.ExitStack()
    JC.bind(job_id)  # mọi lệnh con (claude, agy, ffmpeg) của luồng này dừng được bằng nút "Dừng"
    try:
        # Import trong try: render.generic có thể lỗi ngay khi import (đường dẫn
        # build_v2 cứng); nếu để ngoài, thread chết im lặng và job treo "running" mãi.
        from render import auto as A
        con = db()
        cfg = {k: v for k, v in con.execute("SELECT key,value FROM settings").fetchall()}
        r = con.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
        con.close()
        topic = {"day": r["day"], "title": r["title"], "hook": r["hook"]}
        pdir = os.path.join(DATA, "projects", project_id)
        os.makedirs(os.path.join(pdir, "narr"), exist_ok=True)
        os.makedirs(os.path.join(pdir, "frames"), exist_ok=True)
        snap = archive_video(project_id, r["title"], exclude_job=job_id)  # giữ video cũ, không thay mất

        con = db()
        fmt = project_format(con, r)
        from render import buildcfg as B
        jb = con.execute("SELECT build_json FROM jobs WHERE id=?", (job_id,)).fetchone()
        # Dùng đúng cấu hình đã chốt lúc bấm Tạo (ghi trong job), không phải bản sửa giữa chừng
        build = dict(B.defaults(cfg), **B.load(jb["build_json"])) if jb and jb["build_json"] \
            else project_build(con, r)[0]
        srow = con.execute("SELECT * FROM series WHERE id=?", (r["series_id"],)).fetchone() if r["series_id"] else None
        con.close()
        _stack.enter_context(AP.use(build.get("ai_provider"), build.get("agy_model")))
        set_job(job_id, step="script", status="running", progress=5,
                message=f"Đang chuẩn bị kịch bản {A.format_label(fmt)} · {B.summary(build)}…")
        # v0.2 fix: dùng lại kịch bản đã áp từ đề xuất (đủ ý chính + hook đã chọn),
        # thay vì viết lại từ topic không có ideas (ra kịch bản khác, sai số từ).
        stored = json.loads(r["script_json"] or "[]")
        if stored:
            scenes, src = stored, "stored_script"
        else:
            con = db()
            ep = con.execute("SELECT * FROM episodes WHERE id=?", (r["episode_id"],)).fetchone()
            con.close()
            if ep:
                topic = topic_of(episode_dict(ep))
                topic["hook"] = r["hook"] or topic.get("hook", "")
            from render import ideas_chat as IC
            con = db()
            oc = con.execute("SELECT * FROM ai_outlines WHERE episode_id=? AND status='done'",
                             (r["episode_id"],)).fetchone()
            avoid = recent_openings(con, r["series_id"], r["episode_id"])
            con.close()
            cached = json.loads(oc["scenes_json"] or "[]") if oc else []
            if cached and len(cached) == fmt["scenes"]:
                # Dàn ý AI đã nghiên cứu sẵn khi mở chủ đề → không gọi AI lần nữa
                scenes, src = cached, "ai_script"
                set_job(job_id, message=("Dùng dàn ý AI đã nghiên cứu · " + (oc["note"] or ""))[:480])
            else:
                set_job(job_id, message=f"AI đang tra cứu web và lập dàn ý {A.format_label(fmt)} — khoảng 1–5 phút…")
                try:
                    scenes, note = IC.write_script(topic, fmt, srow["name"] if srow else "",
                                                   (srow["description"] or "") if srow else "", avoid,
                                                   model=build["script_model"])
                    src = "ai_script"
                    set_job(job_id, message=("Dàn ý do AI nghiên cứu · " + note)[:480])
                except IC.ChatError as e:
                    if e.status == 503 or not A.template_fits(fmt):
                        raise RuntimeError(f"AI chưa viết được kịch bản: {e}")
                    # Lỗi AI tạm thời: dùng khung dự phòng để không mất cả lượt dựng — nói rõ trong job
                    scenes, src = A.build_script(topic)
                    set_job(job_id, message=f"AI lỗi ({e}) — tạm dùng khung dự phòng có sẵn, nên tạo lại sau.")
        JC.check(job_id)
        wc = A.word_count(scenes)
        dsl = A.build_dsl(topic, scenes)
        con = db()
        con.execute("UPDATE projects SET script_json=?, dsl_json=? WHERE id=?",
                    (json.dumps(scenes, ensure_ascii=False),
                     json.dumps(dsl, ensure_ascii=False), project_id))
        con.commit()
        con.close()

        L = live_start(job_id, project_id, scenes, wc, build["renderer"],
                       {"stick_style": build.get("stick_style"),
                        "template_id": r["template_id"] if "template_id" in r.keys() else ""})
        if build["renderer"] == "museai":
            return run_museai(job_id, project_id, r, pdir, scenes, dsl, wc, src, cfg, fmt, build)

        from render import voice as V
        stick = build["renderer"] == "stickman"
        if stick:
            # Bộ dựng Người que (render/stickman/): Claude vẽ SVG nhiều lớp theo phong cách, không dùng template
            from render.stickman import art as SA, styles as SST, userphoto as UPH
            sid = build.get("stick_style") or SST.DEFAULT_STYLE
            ups = UPH.arts(pdir, scenes)   # cảnh có ảnh Hoang tự tải lên → dùng đúng ảnh đó
            set_job(job_id, step="draw", status="running", progress=25,
                    message=f"Claude đang vẽ người que kiểu “{SST.get(sid)['name']}”…")
            arts, n_sk, sk_err = SA.make(scenes, pdir, sid, model=build["script_model"],
                                         on_msg=lambda m: set_job(job_id, message=m),
                                         review=build.get("art_review", "on") == "on",
                                         pool=SST.parse_pool(build.get("stick_mix")),
                                         scene_map=SST.parse_scene_map(build.get("scene_styles")),
                                         actor=build.get("actor", "off") == "auto",
                                         user_photos=ups,
                                         on_scene=lambda n, a, ai: live_draw(L, n, a, ai))
            JC.check(job_id)
            set_job(job_id, message=(f"Claude đã vẽ {n_sk}/{len(scenes)} cảnh người que"
                                     + (f" — cảnh còn lại dùng hình dự phòng ({sk_err[:200]})" if n_sk < len(scenes) else "")))
        else:
            from render import generic as G
            set_job(job_id, step="draw", status="running", progress=25,
                    message="Đang vẽ Scene DSL (hình vẽ tay)…")
            # Hình theo đúng mô tả "visual"/lời đọc từng cảnh (AI phác nét), thay hình mẫu chung
            from render import sketch as SK
            n_sk, sk_err = SK.apply(dsl, pdir, model=build["script_model"],
                                    on_msg=lambda m: set_job(job_id, message=m),
                                    on_scene=lambda n, sc, ai: live_draw(L, n, sc, ai))
            JC.check(job_id)
            con = db()
            con.execute("UPDATE projects SET dsl_json=? WHERE id=?",
                        (json.dumps(dsl, ensure_ascii=False), project_id))
            con.commit()
            con.close()
            set_job(job_id, message=(f"Đã phác hình theo nội dung {n_sk}/{len(dsl)} cảnh"
                                     + (f" — cảnh còn lại dùng hình mẫu ({sk_err[:200]})" if n_sk < len(dsl) else "")))

        set_job(job_id, step="voice", status="running", progress=40,
                message=("Không giọng (theo cấu hình) — tạo track im lặng…" if build["voice"] == "silent" else
                         f"Đang tạo giọng đọc ({'CIT Voice Studio' if build['voice'].startswith('cit:') else 'Edge-TTS'} · {B.label('voice', build['voice']).split(' —')[0]}"
                         f"{'' if build['voice_rate'] == '+0%' else ' ' + build['voice_rate']})…"))
        audio_paths, voice_status = [], None
        _model_id = f"{build.get('ai_provider', 'claude')}:{build.get('agy_model') or build.get('script_model') or 'default'}"
        _phash = GW.prompt_hash(json.dumps(scenes, ensure_ascii=False))
        _v_budget = GW.RunRetryBudget(planned_calls=max(6, len(scenes) * 3), max_retries=max(6, len(scenes) * 2))
        for i, s in enumerate(scenes):
            JC.check(job_id)
            mp3 = os.path.join(pdir, "narr", f"s{i + 1:02d}.mp3")
            st, _ = V.make_voice(s["text"], mp3, build["voice"], build["voice_rate"], retry_budget=_v_budget)
            voice_status = st
            audio_paths.append(mp3)
            L["voice_status"].append(st)
            L["voice"] = i + 1
        _retries_used = _v_budget.summary()["used_retries"]
        if build["voice"] != "silent" and "silent_sample" in L["voice_status"]:
            voice_status = "silent_sample"

        out_path = os.path.join(pdir, "video.mp4")
        if stick:
            from render.stickman import anim as SN
            set_job(job_id, step="render", status="running", progress=55,
                    message="Đang dựng hoạt hình người que (30fps, 1080×1920)…")
            label = (f"{srow['name']} · {srow['unit'] or 'Tập'} {r['day']}" if srow else r["title"]) or ""
            smeta = {"label": label}
            # v2.6: lưới phách của bài nhạc sẽ ghép (cắt cảnh đúng phách) + thẻ kết "Tập sau"
            beat_grid, beat_bpm = [], None
            if build.get("beat_sync", "on") == "on":
                try:
                    from render import beats as BT, music as MU0
                    trk = MU0.pick(build.get("music"), project_id)
                    binf = BT.info(trk) if trk else None
                    if binf:
                        beat_grid, beat_bpm = BT.grid(binf, 3600), binf["bpm"]
                except Exception:
                    beat_grid = []
            outro = None
            if build.get("outro", "on") == "on":
                nxt = None
                if srow and r["episode_id"]:
                    con = db()
                    ep0 = con.execute("SELECT n FROM episodes WHERE id=?", (r["episode_id"],)).fetchone()
                    if ep0 and srow["kind"] != "loose":
                        nxt = con.execute("SELECT title FROM episodes WHERE series_id=? AND n>? ORDER BY n LIMIT 1",
                                          (srow["id"], ep0["n"])).fetchone()
                    con.close()
                outro = {"next_title": nxt["title"] if nxt else "",
                         "series": srow["name"] if srow and srow["kind"] != "loose" else "",
                         "unit": (srow["unit"] if srow else "") or "Tập"}
            set_job(job_id, message="Đang căn thời gian từng chữ với giọng đọc (phụ đề karaoke)…"
                    if build.get("captions", "karaoke") == "karaoke" else "Đang dựng hoạt hình…")
            durations = SN.render_project(
                pdir, scenes, arts, audio_paths, out_path, sid, meta=smeta,
                on_progress=lambda i, n: (L.__setitem__("render", i),
                                          set_job(job_id, progress=55 + int(24 * i / max(1, n)),
                                                  message=f"Đang dựng hoạt hình cảnh {i + 1}/{n}…")),
                sfx=build.get("sfx", "light"), captions=build.get("captions", "karaoke"),
                cam=build.get("camera", "on"), trans=build.get("transition", "auto"),
                physics=build.get("anim_physics", "on"),
                ambient=build.get("ambient", "off"), mood_light=build.get("mood_light", "off"),
                actor_seed=actor_seed_for(r["series_id"], project_id, build.get("actor_variant", "0")),
                beats=beat_grid, outro=outro)
            look = {"template_id": "", "template_name": SST.get(sid)["name"], "renderer": "stickman",
                    "stick_style": sid, "stick_ai_scenes": n_sk,
                    "scene_styles": [a.get("sid") or sid for a in arts], "sfx_count": smeta.get("sfx_count", 0),
                    "align": smeta.get("align"), "beat_bpm": beat_bpm, "beat_hits": smeta.get("beat_hits", 0),
                    "outro": bool(outro), "moods": smeta.get("moods"), "ambient": smeta.get("ambient"),
                    "actor_scenes": sum(1 for a in arts if a.get("actor")), "persona": smeta.get("persona"),
                    "photo_credits": smeta.get("photo_credits"),
                    "photo_scenes": sum(1 for a in arts if a.get("photo"))}
        else:
            set_job(job_id, step="render", status="running", progress=55,
                    message="Đang render video (tay vẽ 30fps, 1080×1920)…")
            from render import templates as TPL
            tid = r["template_id"] if "template_id" in r.keys() else "t1"
            tpl = TPL.get_template(tid or "t1") or \
                TPL.get_template(TPL.DEFAULT_TEMPLATE_ID)
            L["look"]["template_id"] = tpl["id"]
            durations, _ = G.render_project(pdir, dsl, audio_paths, out_path, tpl,
                                            on_scene=lambda i: L.__setitem__("render", i + 1))
            look = {"template_id": tpl["id"], "template_name": tpl["name"], "renderer": "local"}

        L["render"] = len(scenes)
        # Nhạc nền miễn phí bản quyền (render/music.py) — lỗi nhạc không làm hỏng video đã dựng
        from render import music as MU
        music, track = None, MU.pick(build.get("music"), project_id)
        try:  # bản chỉ có giọng → ghép lại / đổi nhạc sau khi dựng mà không phải dựng lại
            MU.save_voice_only(out_path)
        except OSError as e:
            set_job(job_id, message=f"Không lưu được bản chỉ có giọng ({e}) — vẫn tiếp tục.")
        if track:
            set_job(job_id, progress=80, message=f"Đang trộn nhạc nền “{MU.label_of(track)}”…")
            try:
                MU.mix(out_path, track, build.get("music_volume", "medium"))
                music = {"track": track, "title": MU.label_of(track), "credit": MU.credit(track),
                         "volume": MU.percent(build.get("music_volume", "medium"))}
            except Exception as e:
                JC.check(job_id)
                set_job(job_id, message=f"Không trộn được nhạc nền ({str(e)[:200]}) — video giữ bản không nhạc.")
        elif build.get("music") not in (None, "none"):
            set_job(job_id, message="Thư viện nhạc nền (data/music/) trống hoặc thiếu bài đã chọn — video không có nhạc.")

        finish_qc(job_id, project_id, pdir, out_path, durations, {
            "word_count": wc, "script_source": src, "voice_status": voice_status, "format": fmt,
            **look, "build": build, "music": music, "trace_id": _trace_id,
            "prompt_version": GW.PROMPT_VERSION, "prompt_hash": _phash},
            voice_status,
            f"Xong! {wc} từ, giọng: "
            f"{'Edge-TTS nháp' if voice_status == 'edge_tts' else 'CIT Voice Studio' if voice_status == 'cit_voice' else 'không giọng (theo cấu hình)' if voice_status == 'silent_chosen' else 'mẫu im lặng (chưa có giọng)'}"
            + (f", nhạc nền “{music['title']}”" if music else ""))
        GW.append_trace_event(
            DATA, event="pipeline_run",
            status="warn" if voice_status == "silent_sample" else "done",
            trace_id=_trace_id, job_id=job_id, project_id=project_id, step="done",
            model_id=_model_id, prompt_text_hash=_phash,
            duration_ms=(time.monotonic() - _t0) * 1000,
            retries_used=_retries_used,
            error_kind="silent_voice_fallback" if voice_status == "silent_sample" else "",
            detail=f"{wc} từ, voice_status={voice_status}",
        )
    except Exception as e:
        if JC.is_cancelled(job_id):
            GW.append_trace_event(
                DATA, event="pipeline_run", status="blocked",
                trace_id=_trace_id, job_id=job_id, project_id=project_id, step="cancelled",
                model_id=_model_id, prompt_text_hash=_phash,
                duration_ms=(time.monotonic() - _t0) * 1000,
                retries_used=_retries_used, error_kind="user_cancelled", detail="Cancelled",
            )
            return  # cancel_job() đã ghi trạng thái job + video
        GW.append_trace_event(
            DATA, event="pipeline_run", status="failed",
            trace_id=_trace_id, job_id=job_id, project_id=project_id, step="error",
            model_id=_model_id, prompt_text_hash=_phash,
            duration_ms=(time.monotonic() - _t0) * 1000,
            retries_used=_retries_used, error_kind=type(e).__name__, detail=str(e),
        )
        set_job(job_id, step="error", status="failed", progress=0,
                message="Lỗi ở bước render", error=str(e))
        con = db()
        con.execute("UPDATE projects SET status='failed' WHERE id=?", (project_id,))
        con.commit()
        con.close()
    finally:
        if snap:  # dựng lỗi/dừng trước khi có video mới → bản chụp trùng video hiện tại, bỏ đi
            try:
                VS.discard_if_unchanged(os.path.join(DATA, "projects", project_id), snap)
            except OSError:
                pass
        _stack.close()
        JC.bind(None)
        JC.forget(job_id)


# ---------------- API ----------------

@app.get("/api/health")
def health():
    return {"ok": True, "version": "0.6", "format": "1080x1920 30fps v3", "server": SERVER_OWNER, "pid": os.getpid()}


# ---------------- templates (v0.4) ----------------

# Cảnh demo cố định cho ảnh preview template: cảnh 1 Ngày 5 "Vì sao có 4 mùa?"
DEMO_SCENE = {
    "title": "VÌ SAO CÓ 4 MÙA?",
    "caption": "Trục Trái Đất nghiêng 23,5°",
    "shapes": [
        {"kind": "sun", "cx": 250, "cy": 600, "r": 80},
        {"kind": "earth", "cx": 540, "cy": 700, "r": 120,
         "continents": [(500, 660, 570, 710)]},
        {"kind": "arrow", "x0": 400, "y0": 700, "x1": 650, "y1": 700},
        {"kind": "text", "x": 90, "y": 1000,
         "text": "Nghiêng 23,5° — không phải gần xa", "size": 52},
    ],
}


@app.get("/api/templates")
def list_templates():
    from render import templates as TPL
    con = db()
    used = {}
    for r in con.execute("SELECT id,name,template_id FROM series").fetchall():
        used.setdefault(r["template_id"], []).append({"id": r["id"], "name": r["name"]})
    con.close()
    out = []
    for t in TPL.all_templates():
        d = TPL.public_template(t)
        d["used_by"] = used.get(t["id"], [])
        out.append(d)
    return {"default_id": TPL.DEFAULT_TEMPLATE_ID, "templates": out}


@app.post("/api/templates")
def create_template(body: dict):
    """Tạo template mới — nhân bản từ base_id rồi áp các trường sửa."""
    from render import templates as TPL
    body = body or {}
    if body.get("base_id") and not TPL.get_template(body["base_id"]):
        raise HTTPException(400, "Không có template gốc này")
    try:
        t = TPL.create_template(body, body.get("base_id"))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return TPL.public_template(t)


@app.put("/api/templates/{tid}")
def update_template(tid: str, body: dict):
    from render import templates as TPL
    if TPL.is_builtin(tid):
        raise HTTPException(403, "Template có sẵn chỉ xem — nhân bản để sửa")
    try:
        t = TPL.update_template(tid, body or {})
    except KeyError:
        raise HTTPException(404, "Không tìm thấy template")
    except ValueError as e:
        raise HTTPException(400, str(e))
    return TPL.public_template(t)


@app.delete("/api/templates/{tid}")
def delete_template(tid: str):
    from render import templates as TPL
    if TPL.is_builtin(tid):
        raise HTTPException(403, "Không xoá được template có sẵn")
    con = db()
    users = [r["name"] for r in con.execute("SELECT name FROM series WHERE template_id=?", (tid,))]
    if users:
        con.close()
        raise HTTPException(409, "Template đang là mặc định của series: " + ", ".join(users)
                            + ". Đổi template cho các series đó trước.")
    try:
        TPL.delete_template(tid)
    except KeyError:
        con.close()
        raise HTTPException(404, "Không tìm thấy template")
    # Video đã gắn template này quay về template của series (render lần sau)
    con.execute("UPDATE projects SET template_id=(SELECT template_id FROM series "
                "WHERE series.id=projects.series_id) WHERE template_id=?", (tid,))
    con.commit()
    con.close()
    return {"ok": True}


def actor_seed_for(series_id, project_id, variant="0"):
    """Seed nhân vật (C4): id series thường, id video nếu là chủ đề lẻ; + "#n" khi chọn "Nhân vật khác n".
    Dùng chung cho lúc dựng và ảnh xem trước — đổi ở đây thì cả hai đổi theo."""
    srow = None
    if series_id:
        con = db()
        srow = con.execute("SELECT id, kind FROM series WHERE id=?", (series_id,)).fetchone()
        con.close()
    seed = srow["id"] if srow and srow["kind"] != "loose" else (project_id or series_id or "new")
    v = str(variant or "0")
    return seed + ("" if v in ("", "0") else "#" + v)


def _persona_args(style, series_id, project_id, variant):
    from render.stickman import styles as SST, rig as RG
    if not SST.has_rig(style):
        raise HTTPException(400, "Phong cách này không có nhân vật diễn — chọn Nét tối giản, Cổ điển nền trắng, "
                                 "Mực đen giấy kem hoặc Nét mực")
    if project_id and not series_id:
        con = db()
        r = con.execute("SELECT series_id FROM projects WHERE id=?", (project_id,)).fetchone()
        con.close()
        series_id = r["series_id"] if r else None
    st = SST.get(style)
    seed = actor_seed_for(series_id, project_id, variant)
    return RG, st, seed, RG.persona(seed, st["rig"], st.get("palette"))


@app.get("/api/stickman/persona")
def stickman_persona(style: str = "b1", series_id: str = "", project_id: str = "", variant: str = "0"):
    """Nhân vật của series/video (C4): mô tả + đường dẫn ảnh xem trước."""
    from urllib.parse import urlencode
    RG, st, seed, p = _persona_args(style, series_id, project_id, variant)
    q = urlencode({"style": style, "series_id": series_id, "project_id": project_id, "variant": variant})
    return {"persona": p, "text": RG.persona_text(p), "seed": seed, "image": f"/api/stickman/persona.jpg?{q}"}


@app.get("/api/stickman/persona.jpg")
def stickman_persona_img(style: str = "b1", series_id: str = "", project_id: str = "", variant: str = "0"):
    import hashlib
    RG, st, seed, p = _persona_args(style, series_id, project_id, variant)
    d = os.path.join(DATA, "previews", "persona")
    os.makedirs(d, exist_ok=True)
    key = hashlib.sha1(json.dumps([2, style, p], sort_keys=True).encode()).hexdigest()[:14]   # 2 = khung cắt v3.2
    path = os.path.join(d, f"{key}.jpg")
    if not os.path.exists(path):
        RG.persona_preview(p, st, path + ".tmp.jpg")
        os.replace(path + ".tmp.jpg", path)
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "max-age=86400"})


@app.get("/api/stickman/styles")
def stickman_styles():
    """Phong cách của bộ dựng Người que (render/stickman/styles.py) — để chọn như lưới template."""
    from render.stickman import styles as SST, anim as SN
    return {"default_id": SST.DEFAULT_STYLE, "styles": [
        {"id": k, "name": v["name"], "desc": v["desc"], "group": v.get("group", "stick"), "rig": v.get("rig"),
         "preview": f"/api/stickman/styles/{k}/preview?v={SN.PREVIEW_VERSION}"} for k, v in SST.STYLES.items()]}


@app.get("/api/stickman/styles/{sid}/preview")
def stickman_style_preview(sid: str, title: str = ""):
    from render.stickman import styles as SST, anim as SN
    if sid not in SST.STYLES:
        raise HTTPException(400, "Không có phong cách người que này — xem GET /api/stickman/styles")
    prev_dir = os.path.join(DATA, "previews")
    os.makedirs(prev_dir, exist_ok=True)
    title = " ".join(title.split())[:80]
    if title and sid != "mix":   # v2.7: xem trước có tiêu đề tập đang mở (hình mẫu Claude vẽ nếu có)
        import hashlib
        tdir = os.path.join(prev_dir, "titled")
        os.makedirs(tdir, exist_ok=True)
        tp = os.path.join(tdir, f"{sid}-{hashlib.sha1(title.encode()).hexdigest()[:10]}-v{SN.PREVIEW_VERSION}.jpg")
        if not os.path.exists(tp):
            art = None
            try:
                with open(os.path.join(prev_dir, "stick_demo", sid, "stickman", "art.json"), encoding="utf-8") as f:
                    art = next(iter(json.load(f).values()), None)
            except (OSError, ValueError):
                art = None
            try:
                SN.preview_frame(sid, tp + ".tmp.jpg", art, heading=title)
                os.replace(tp + ".tmp.jpg", tp)
            except Exception:
                tp = None
        if tp:
            return FileResponse(tp, media_type="image/jpeg")
    ai = os.path.join(prev_dir, f"stick-{sid}-ai.jpg")   # cảnh mẫu Claude vẽ (python -m render.stickman.previews)
    if os.path.exists(ai):
        return FileResponse(ai, media_type="image/jpeg")
    path = os.path.join(prev_dir, f"stick-{sid}-v{SN.PREVIEW_VERSION}.jpg")
    if not os.path.exists(path):
        try:
            SN.preview_frame(sid, path + ".tmp.jpg")
            os.replace(path + ".tmp.jpg", path)
        except Exception as e:
            raise HTTPException(404, f"Chưa render được ảnh xem trước: {e}")
    return FileResponse(path, media_type="image/jpeg")


@app.get("/api/templates/{tid}/preview")
def template_preview(tid: str):
    from render import templates as TPL
    tpl = TPL.get_template(tid)
    if not tpl:
        raise HTTPException(400, "Không có template này — xem GET /api/templates")
    prev_dir = os.path.join(DATA, "previews")
    os.makedirs(prev_dir, exist_ok=True)
    stamp = tpl.get("updated_at")
    path = os.path.join(prev_dir, f"{tid}-{stamp}.jpg" if stamp else f"{tid}.jpg")
    if not os.path.exists(path):
        # Render ảnh thật cần render.generic (build_v2.py). Máy chưa có thì trả 404 —
        # giao diện tự vẽ bản xem trước gần đúng bằng SVG.
        try:
            from render import generic as G
            G.render_preview_frame(tpl, DEMO_SCENE, path)
        except Exception as e:
            raise HTTPException(404, f"Chưa render được ảnh xem trước trên máy này: {e}")
    return FileResponse(path, media_type="image/jpeg")


@app.post("/api/projects/{pid}/template")
def set_project_template(pid: str, body: dict):
    from render import templates as TPL
    get_project_or_404(pid)
    tid = (body or {}).get("template_id")
    if not TPL.get_template(tid):
        raise HTTPException(400, "Không có template này — xem GET /api/templates")
    con = db()
    con.execute("UPDATE projects SET template_id=? WHERE id=?", (tid, pid))
    con.commit()
    con.close()
    return {"ok": True, "project_id": pid, "template_id": tid}


# ---------------- series (v0.6) ----------------

@app.get("/api/series")
def list_series():
    con = db()
    rows = con.execute("SELECT * FROM series ORDER BY position, created_at").fetchall()
    out = [series_stats(con, dict(r)) for r in rows]
    con.close()
    return out


def series_detail(con, sid):
    srow = series_or_404(con, sid)
    best = best_projects(con, sid)
    eps = []
    for e in episodes_of(con, sid):
        p = best.get(e["id"])
        e["project"] = ({k: p[k] for k in ("id", "status", "video_path", "scheduled_at",
                                           "duration_s", "voice_status", "template_id")}
                        if p else None)
        eps.append(e)
    return dict(series_stats(con, srow), episodes=eps)


@app.get("/api/series/{sid}")
def get_series(sid: str):
    con = db()
    out = series_detail(con, sid)
    con.close()
    return out


def _series_fields(body, partial=False):
    from render import templates as TPL
    f = {}
    if "name" in body or not partial:
        name = str(body.get("name") or "").strip()[:80]
        if not name:
            raise HTTPException(400, "Series cần có tên")
        f["name"] = name
    if "description" in body:
        f["description"] = str(body.get("description") or "").strip()[:500]
    if "unit" in body:
        f["unit"] = "Ngày" if body.get("unit") == "Ngày" else "Tập"
    if "template_id" in body:
        if not TPL.get_template(body.get("template_id")):
            raise HTTPException(400, "Không có template này")
        f["template_id"] = body["template_id"]
    if "schedule_time" in body:
        t = str(body.get("schedule_time") or "")
        if len(t) != 5 or t[2] != ":" or not (t[:2] + t[3:]).isdigit():
            raise HTTPException(400, "Giờ đăng dạng HH:MM")
        f["schedule_time"] = t
    if "hashtags" in body:
        f["hashtags"] = str(body.get("hashtags") or "").strip()[:200]
    if "format" in body:
        from render import auto as A
        f["format_json"] = json.dumps(A.norm_format(body.get("format")))
    if "build" in body:
        f["build_json"] = build_body(body.get("build"))
    return f


@app.post("/api/series")
def create_series(body: dict):
    body = body or {}
    f = _series_fields(body)
    sid = "s" + uuid.uuid4().hex[:7]
    con = db()
    pos = (con.execute("SELECT MAX(position) FROM series WHERE kind='plan'").fetchone()[0] or 0) + 1
    con.execute("INSERT INTO series(id,name,description,unit,template_id,schedule_time,hashtags,"
                "kind,position,created_at,format_json,build_json) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (sid, f["name"], f.get("description", ""), f.get("unit", "Tập"),
                 f.get("template_id", "t1"), f.get("schedule_time", "19:30"),
                 f.get("hashtags", ""), "plan", pos, time.time(), f.get("format_json"),
                 f.get("build_json")))
    add_episodes(con, sid, body.get("episodes") or [])
    con.commit()
    out = series_detail(con, sid)
    con.close()
    return out


@app.put("/api/series/{sid}")
def update_series(sid: str, body: dict):
    f = _series_fields(body or {}, partial=True)
    con = db()
    series_or_404(con, sid)
    if f:
        con.execute(f"UPDATE series SET {', '.join(k + '=?' for k in f)} WHERE id=?", (*f.values(), sid))
        con.commit()
    out = series_detail(con, sid)
    con.close()
    return out


@app.delete("/api/series/{sid}")
def delete_series(sid: str):
    con = db()
    srow = series_or_404(con, sid)
    if srow["kind"] == "loose":
        con.close()
        raise HTTPException(403, "Không xoá được series Chủ đề lẻ")
    n = con.execute("SELECT COUNT(*) FROM projects WHERE series_id=?", (sid,)).fetchone()[0]
    if n:
        con.close()
        raise HTTPException(409, f"Series đã có {n} video — không xoá để tránh mất video.")
    con.execute("DELETE FROM episodes WHERE series_id=?", (sid,))
    con.execute("DELETE FROM series WHERE id=?", (sid,))
    con.commit()
    con.close()
    return {"ok": True}


@app.post("/api/series/{sid}/episodes")
def append_episodes(sid: str, body: dict):
    con = db()
    series_or_404(con, sid)
    ids = add_episodes(con, sid, (body or {}).get("episodes") or [])
    if not ids:
        con.close()
        raise HTTPException(400, "Chưa có tập nào có tiêu đề")
    con.commit()
    out = series_detail(con, sid)
    con.close()
    return dict(out, added=ids)


@app.post("/api/series/{sid}/reorder")
def reorder_episodes(sid: str, body: dict):
    order = (body or {}).get("order") or []
    con = db()
    series_or_404(con, sid)
    have = [e["id"] for e in episodes_of(con, sid)]
    if sorted(order) != sorted(have):
        con.close()
        raise HTTPException(400, "Danh sách thứ tự không khớp các tập của series")
    for i, eid in enumerate(order, 1):
        con.execute("UPDATE episodes SET n=? WHERE id=?", (i, eid))
        con.execute("UPDATE projects SET day=? WHERE episode_id=?", (i, eid))
    con.commit()
    out = series_detail(con, sid)
    con.close()
    return out


@app.put("/api/episodes/{eid}")
def update_episode(eid: str, body: dict):
    con = db()
    ep = con.execute("SELECT * FROM episodes WHERE id=?", (eid,)).fetchone()
    if not ep:
        con.close()
        raise HTTPException(404, "Không tìm thấy tập")
    cur = episode_dict(ep)
    e = clean_episode({**cur, **(body or {})})
    if not e:
        con.close()
        raise HTTPException(400, "Tập cần có tiêu đề")
    con.execute("UPDATE episodes SET title=?, hook=?, ideas_json=? WHERE id=?",
                (e["title"], e["hook"], json.dumps(e["ideas"], ensure_ascii=False), eid))
    # Tập chưa dựng xong: bỏ kịch bản nháp để lần tạo sau viết lại theo nội dung mới
    con.execute("UPDATE projects SET title=?, script_json=NULL WHERE episode_id=? "
                "AND status IN ('draft','failed','qc_fail')", (e["title"], eid))
    con.execute("UPDATE projects SET title=? WHERE episode_id=?", (e["title"], eid))
    con.commit()
    out = series_detail(con, cur["series_id"])
    con.close()
    return out


@app.delete("/api/episodes/{eid}")
def delete_episode(eid: str):
    con = db()
    ep = con.execute("SELECT * FROM episodes WHERE id=?", (eid,)).fetchone()
    if not ep:
        con.close()
        raise HTTPException(404, "Không tìm thấy tập")
    if con.execute("SELECT 1 FROM projects WHERE episode_id=?", (eid,)).fetchone():
        con.close()
        raise HTTPException(409, "Tập này đã có video — không xoá để tránh mất video.")
    sid = ep["series_id"]
    con.execute("DELETE FROM episodes WHERE id=?", (eid,))
    for i, e in enumerate(episodes_of(con, sid), 1):  # đánh số lại liền mạch
        con.execute("UPDATE episodes SET n=? WHERE id=?", (i, e["id"]))
        con.execute("UPDATE projects SET day=? WHERE episode_id=?", (i, e["id"]))
    con.commit()
    out = series_detail(con, sid)
    con.close()
    return out


@app.post("/api/series/plan")
def plan_series(body: dict):
    """AI lập danh sách tập (mode plan) hoặc điền hook + 3 ý chính cho tiêu đề dán sẵn."""
    from render import ideas_chat as IC
    body = body or {}
    con = db()
    existing = [r["title"] for r in con.execute(
        "SELECT title FROM episodes WHERE series_id=?", (body.get("series_id") or "",))]
    con.close()
    try:
        return IC.plan_episodes(body.get("series_name"), body.get("description"),
                                body.get("count") or 10, existing, body.get("titles"))
    except IC.ChatError as e:
        raise HTTPException(e.status, str(e))


def suggestion_for(con, sid, n=None):
    from render import suggest as S
    srow = series_or_404(con, sid)
    eps = episodes_of(con, sid)
    if not eps:
        return {"empty": True, "series_id": sid, "message": "Series chưa có tập nào — thêm tập ở trang Series."}
    topics = [topic_of(e) for e in eps]
    best = best_projects(con, sid)
    projects = [dict(p, day=next(e["n"] for e in eps if e["id"] == eid)) for eid, p in best.items()
                if any(e["id"] == eid for e in eps)]
    if n is None:
        n = S.next_undone_day(topics, projects)
        if n is None:
            return {"done_all": True, "series_id": sid,
                    "message": f"Đã xong cả {len(eps)} video của series “{srow['name']}” — chúc mừng!"}
    sug = S.build_suggestion(n, topics, projects, srow["schedule_time"] or "19:30",
                             srow["name"], srow["unit"] or "Tập", srow["hashtags"], series_format(srow))
    if not sug:
        raise HTTPException(404, "Không có tập này trong series")
    ep = next(e for e in eps if e["n"] == n)
    alt_ids = {e["n"]: e["id"] for e in eps}
    for a in sug["alternates"]:
        a["episode_id"] = alt_ids.get(a["day"])
    from render import auto as A
    fmt = series_format(srow)
    return dict(sug, series_id=sid, series_name=srow["name"], unit=srow["unit"] or "Tập",
                episode_id=ep["id"], ideas=ep["ideas"], template_id=srow["template_id"],
                total=len(eps), series_format=fmt, series_format_label=A.format_label(fmt),
                template_fits=A.template_fits(fmt))


@app.get("/api/series/{sid}/suggest")
def suggest_series(sid: str, episode: str = None):
    con = db()
    n = None
    if episode:
        r = con.execute("SELECT n FROM episodes WHERE id=? AND series_id=?", (episode, sid)).fetchone()
        if not r:
            con.close()
            raise HTTPException(404, "Không tìm thấy tập")
        n = r["n"]
    out = suggestion_for(con, sid, n)
    con.close()
    return out


def recent_openings(con, series_id, episode_id, limit=6):
    """Lời mở đầu + câu kết các video gần đây (cùng series trước) để AI né lặp."""
    out = []
    rows = con.execute("SELECT script_json FROM projects WHERE script_json IS NOT NULL AND script_json!='' "
                       "AND (episode_id IS NULL OR episode_id!=?) "
                       "ORDER BY (series_id=?) DESC, created_at DESC LIMIT ?",
                       (episode_id or "", series_id or "", limit)).fetchall()
    for r in rows:
        try:
            sc = json.loads(r["script_json"] or "[]")
        except ValueError:
            continue
        if len(sc) >= 2:
            out.append(f"mở: “{sc[0].get('text', '')[:90]}” … kết: “{sc[-1].get('text', '')[:90]}”")
    return out


def apply_episode_core(eid, hook=None, template_id=None, fmt=None, rebuild=False, build=None):
    """Tập → project (tạo mới hoặc dùng lại) với kịch bản viết lại theo câu mở đầu đã chọn.
    fmt: định dạng riêng cho video này (None = giữ như cũ / theo series; {} hoặc "series" = bỏ đè).
    Kịch bản đã sửa riêng (script_locked) được giữ nguyên trừ khi rebuild=True hoặc đổi định dạng.
    Định dạng không vừa khuôn (khác 6 cảnh / quá 60 giây) → để trống, bước 1 của job gọi AI viết.
    build: cấu hình dựng riêng (None = giữ như cũ; "series"/{} = theo series; dict = các mục chọn khác)."""
    from render import auto as A
    build_json = build_body(build) if build is not None else False
    from render import templates as TPL
    con = db()
    ep = con.execute("SELECT * FROM episodes WHERE id=?", (eid,)).fetchone()
    if not ep:
        con.close()
        raise HTTPException(404, "Không tìm thấy tập")
    ep = episode_dict(ep)
    srow = series_or_404(con, ep["series_id"])
    tid = template_id or srow["template_id"] or "t1"
    if not TPL.get_template(tid):
        con.close()
        raise HTTPException(400, "Không có template này — xem GET /api/templates")
    topic = topic_of(ep)
    if hook:
        topic["hook"] = str(hook).strip()[:200]
    row = best_projects(con, ep["series_id"]).get(eid)
    prow = con.execute("SELECT * FROM projects WHERE id=?", (row["id"],)).fetchone() if row else None
    # Định dạng: đè riêng (nếu gửi) → giữ đè cũ → series
    if fmt == "series" or fmt == {}:
        fmt_json = None
    elif isinstance(fmt, dict):
        fmt_json = json.dumps(A.norm_format(fmt, series_format(srow)))
    else:
        fmt_json = prow["format_json"] if prow else None
    eff = A.norm_format(fmt_json) if fmt_json else series_format(srow)
    old_eff = project_format(con, prow) if prow else None
    old_scenes = json.loads(prow["script_json"] or "[]") if prow else []
    keep = (prow and prow["script_locked"] and old_scenes and not rebuild and old_eff == eff
            and (not hook or topic["hook"] == (prow["hook"] or "")))
    uo = con.execute("SELECT * FROM ai_outlines WHERE episode_id=? AND status='done' AND source='user'",
                     (eid,)).fetchone()
    user_scenes = json.loads(uo["scenes_json"] or "[]") if uo else []
    if user_scenes and not rebuild:
        # Dàn ý người dùng đưa (dán kịch bản / nhờ Hỏi AI sửa): dựng đúng số cảnh, lời đọc, định dạng của nó
        ufmt = A.norm_format(json.loads(uo["format_json"]) if uo["format_json"] else
                             {"scenes": len(user_scenes)}, series_format(srow))
        ufmt["scenes"] = len(user_scenes)
        fmt_json, eff = json.dumps(ufmt), ufmt
        scenes, src, locked = user_scenes, "user_outline", 1
    elif keep:
        scenes, src, locked = old_scenes, "stored_script", 1
    else:
        # Không dựng sẵn từ khuôn nữa: job bước 1 để AI tra web + chọn góc kể riêng cho chủ đề
        scenes, src, locked = [], "ai_pending", 0
    dsl = A.build_dsl(topic, scenes) if scenes else []
    sj = json.dumps(scenes, ensure_ascii=False) if scenes else None
    dj = json.dumps(dsl, ensure_ascii=False) if scenes else None
    if build_json is False:
        build_json = prow["build_json"] if prow else None
    if src == "user_outline" and not row:
        locked_new = 1
    else:
        locked_new = 0
    if row:
        pid = row["id"]
        con.execute("UPDATE projects SET hook=?, script_json=?, dsl_json=?, template_id=?, title=?, day=?,"
                    " format_json=?, script_locked=?, build_json=? WHERE id=?",
                    (topic["hook"], sj, dj, tid, ep["title"], ep["n"], fmt_json, locked, build_json, pid))
    else:
        # Series khoa học giữ id cũ day{N} cho quen; series khác dùng id ngẫu nhiên
        pid = f"day{ep['n']}" if ep["series_id"] == SERIES1 else "p" + uuid.uuid4().hex[:8]
        if con.execute("SELECT 1 FROM projects WHERE id=?", (pid,)).fetchone():
            pid = "p" + uuid.uuid4().hex[:8]
        con.execute("INSERT INTO projects(id,day,title,hook,status,script_json,dsl_json,created_at,"
                    "template_id,series_id,episode_id,format_json,script_locked,build_json)"
                    " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (pid, ep["n"], ep["title"], topic["hook"], "draft", sj, dj, time.time(), tid,
                     ep["series_id"], eid, fmt_json, locked_new, build_json))
    con.commit()
    con.close()
    return dict(format_info(eff, scenes), id=pid, already_exists=bool(row), episode_id=eid,
                series_id=ep["series_id"], day=ep["n"], script_source=src, script=scenes,
                template_id=tid, script_locked=bool(locked))


@app.post("/api/episodes/{eid}/apply")
def apply_episode(eid: str, body: dict = None):
    body = body or {}
    return apply_episode_core(eid, body.get("hook"), body.get("template_id"),
                              body.get("format"), bool(body.get("rebuild_script")), body.get("build"))


def _outline_worker(eid, topic, fmt, sname, sdesc, avoid):
    from render import ideas_chat as IC
    con = db()
    try:
        scenes, note = IC.write_script(topic, fmt, sname, sdesc, avoid)
        con.execute("UPDATE ai_outlines SET status='done', scenes_json=?, note=?, error=NULL, updated_at=? "
                    "WHERE episode_id=?", (json.dumps(scenes, ensure_ascii=False), note, time.time(), eid))
    except Exception as e:  # noqa
        con.execute("UPDATE ai_outlines SET status='error', error=?, updated_at=? WHERE episode_id=?",
                    (str(e)[:400], time.time(), eid))
    con.commit()
    con.close()


def _outline_row(r):
    if not r:
        return {"status": "none"}
    return {"status": r["status"], "scenes": json.loads(r["scenes_json"] or "[]"),
            "note": r["note"] or "", "error": r["error"] or "",
            "format": json.loads(r["format_json"]) if r["format_json"] else None,
            "chat": json.loads(r["chat_json"] or "[]"), "chat_status": r["chat_status"] or "",
            "chat_error": r["chat_error"] or "",
            "source": (r["source"] if "source" in r.keys() else None) or "ai"}


@app.post("/api/voice/suggest")
def voice_suggest(body: dict):
    """AI đề xuất giọng đọc hợp nội dung video: {title, hook, scenes:[{title,text}], series_id, format}.
    Chỉ chọn trong các giọng đang dùng được (CIT nếu app mở, Edge-TTS)."""
    from render import ideas_chat as IC, voice as V, buildcfg as B, auto as A
    scenes = [{"title": str(x.get("title") or "")[:120], "text": str(x.get("text") or "")[:1200]}
              for x in (body.get("scenes") or [])[:A.MAX_SCENES] if isinstance(x, dict)]
    title = str(body.get("title") or "").strip()[:200]
    if not title and not scenes:
        raise HTTPException(400, "Chưa có nội dung để AI đề xuất giọng")
    cands = [{"value": "cit:" + v["id"], "label": f"{v['name']} — {v['description'] or 'CIT Voice Studio'}"}
             for v in V.cit_voices()]
    if not cands:  # CIT tắt → chỉ còn Edge-TTS
        cands = [{"value": v, "label": l} for v, l in B.OPTIONS["voice"]["choices"] if v != "silent"]
    con = db()
    srow = con.execute("SELECT * FROM series WHERE id=?", (body.get("series_id"),)).fetchone() if body.get("series_id") else None
    con.close()
    try:
        out = IC.suggest_voice({"title": title, "hook": str(body.get("hook") or "")[:300]}, scenes, cands,
                               body["format"] if isinstance(body.get("format"), dict) else None, srow["name"] if srow else "", (srow["description"] or "") if srow else "")
    except IC.ChatError as e:
        raise HTTPException(e.status, str(e))
    label = {c["value"]: c["label"] for c in cands}
    out["label"] = label[out["voice"]]
    for a in out["alternatives"]:
        a["label"] = label[a["voice"]]
    out["rate_label"] = B.label("voice_rate", out["rate"])
    return out


@app.post("/api/build/suggest")
def build_suggest(body: dict):
    """AI đề xuất chung cho một video: phong cách vẽ + giọng/tốc độ + nhạc nền/âm lượng
    {title, hook, scenes:[{title,text}], series_id, format}. Chỉ là đề xuất — không lưu gì;
    người làm sửa rồi bấm áp dụng ở giao diện (lưu khi Tạo video như mọi lựa chọn khác)."""
    from render import ideas_chat as IC, voice as V, buildcfg as B, music as MU
    from render import templates as T, auto as A
    scenes = [{"title": str(x.get("title") or "")[:120], "text": str(x.get("text") or "")[:1200]}
              for x in (body.get("scenes") or [])[:A.MAX_SCENES] if isinstance(x, dict)]
    title = str(body.get("title") or "").strip()[:200]
    if not title and not scenes:
        raise HTTPException(400, "Chưa có nội dung để AI đề xuất")
    voices = [{"value": "cit:" + v["id"], "label": f"{v['name']} — {v['description'] or 'CIT Voice Studio'}"}
              for v in V.cit_voices()]
    if not voices:  # CIT tắt → chỉ còn Edge-TTS
        voices = [{"value": v, "label": l} for v, l in B.OPTIONS["voice"]["choices"] if v != "silent"]
    templates = [{"id": t["id"], "name": "Vẽ tay · " + t.get("name", t["id"]), "desc": t.get("desc", "")} for t in T.all_templates()]
    from render.stickman import styles as SST   # v2.4: AI chọn được cả phong cách hoạt hình / đồ hoạ động
    templates = [{"id": "stick:" + k, "name": ("Đồ hoạ động · " if v.get("group") == "motion" else "Hoạt hình · ") + v["name"],
                  "desc": v["desc"]} for k, v in SST.STYLES.items()] + templates
    tracks = []
    for t in MU.library():
        try:
            sec = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                        MU.file_path(t["id"])], capture_output=True, text=True, timeout=5).stdout.strip())
        except Exception:  # noqa
            sec = None
        tracks.append({"id": t["id"], "title": t["title"], "mood": t["mood"], "seconds": sec})
    con = db()
    srow = con.execute("SELECT * FROM series WHERE id=?", (body.get("series_id"),)).fetchone() if body.get("series_id") else None
    con.close()
    try:
        out = IC.suggest_build({"title": title, "hook": str(body.get("hook") or "")[:300]}, scenes, templates, voices,
                               tracks, body["format"] if isinstance(body.get("format"), dict) else None,
                               srow["name"] if srow else "", (srow["description"] or "") if srow else "")
    except IC.ChatError as e:
        raise HTTPException(e.status, str(e))
    tname = {t["id"]: t["name"] for t in templates}
    vlabel = {v["value"]: v["label"] for v in voices}
    out["template_label"] = tname.get(out["template"], "")
    out["voice_label"] = vlabel.get(out["voice"], "")
    out["music_label"] = "Không nhạc nền" if out["music"] == "none" else (B.label("music", out["music"]) if out["music"] else "")
    out["rate_label"] = B.label("voice_rate", out["rate"])
    out["music_volume_label"] = B.label("music_volume", out["music_volume"])
    return out


@app.post("/api/voice/preview")
def voice_preview(body: dict):
    """Nghe thử giọng: đọc một đoạn ngắn (cảnh trong dàn ý) bằng giọng/tốc độ đang chọn. Trả mp3, có cache."""
    import hashlib
    from pathlib import Path
    from render import voice as V, buildcfg as B
    text = " ".join(str(body.get("text") or "").split())[:700]
    voice = body.get("voice") or V.EDGE_VOICE
    rate = body.get("rate") or "+0%"
    if not text:
        raise HTTPException(400, "Không có nội dung để đọc thử")
    if voice == "silent":
        raise HTTPException(400, "Video này đang chọn “Không giọng” — chọn một giọng đọc để nghe thử")
    if not B._valid("voice", voice) or rate not in [v for v, _ in B.OPTIONS["voice_rate"]["choices"]]:
        raise HTTPException(400, "Giọng hoặc tốc độ không hợp lệ")
    d = os.path.join(DATA, "previews", "voice")
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, hashlib.sha1(f"{voice}|{rate}|{text}".encode()).hexdigest()[:20] + ".mp3")
    if not os.path.exists(path):
        tmp = path + ".part.mp3"
        st, _ = V.make_voice(text, tmp, voice, rate)
        if st not in ("cit_voice", "edge_tts"):
            Path(tmp).unlink(missing_ok=True)
            raise HTTPException(502, "Không tạo được giọng đọc thử" + (
                " — hãy mở app CIT Voice Studio (cổng 8001)" if voice.startswith("cit:") else
                " — Edge-TTS không dùng được (cần mạng; nếu Microsoft báo 403 thì chạy `pipx upgrade edge-tts`). "
                "Hoặc chọn một giọng CIT Voice Studio"))
        os.replace(tmp, path)
    return FileResponse(path, media_type="audio/mpeg")


@app.get("/api/music")
def music_list(pid: str = ""):
    """Thư viện nhạc nền (data/music/) — để nghe trước, chọn, tải lên, xoá.
    ?pid= → auto_pick: bài mà “Tự chọn” sẽ dùng cho video đó."""
    from render import music as MU
    return {"tracks": MU.library(), "max_mb": MU.MAX_UPLOAD // 1024 // 1024,
            "exts": [e[1:] for e in MU.EXTS], "auto_pick": MU.pick("auto", pid) if pid else None}


@app.get("/api/music/{tid}/file")
def music_file(tid: str):
    from render import music as MU
    path = MU.file_path(tid)
    if not path:
        raise HTTPException(404, "Không có bài nhạc này")
    return FileResponse(path)


@app.post("/api/music")
async def music_upload(request: Request, name: str, title: str = "", mood: str = "",
                       credit: str = "", auto: int = 1):
    """Tải nhạc lên: thân yêu cầu là nguyên file (không cần multipart), tên file ở ?name=."""
    require_local(request)
    from render import music as MU
    data = await request.body()
    try:
        tid = await run_in_threadpool(MU.add_upload, name, data, title, mood, credit, bool(auto))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True, "track": MU.info(tid)}


@app.delete("/api/music/{tid}")
def music_delete(tid: str, request: Request):
    require_local(request)
    from render import music as MU
    if not MU.remove(tid):
        raise HTTPException(400, "Chỉ xoá được bài do bạn tải lên (bài có sẵn giữ lại)")
    return {"ok": True}


@app.get("/api/episodes/{eid}/outline")
def get_outline(eid: str):
    con = db()
    r = con.execute("SELECT * FROM ai_outlines WHERE episode_id=?", (eid,)).fetchone()
    con.close()
    return _outline_row(r)


@app.post("/api/episodes/{eid}/outline")
def start_outline(eid: str, body: dict = None):
    """Mở một chủ đề → AI tra web + lập dàn ý ở nền (lưu cache theo tập; job dựng sẽ dùng lại).
    Đã có bản 'done' đúng định dạng và không force → trả luôn, không tốn lượt AI."""
    from render import auto as A
    body = body or {}
    con = db()
    ep = con.execute("SELECT * FROM episodes WHERE id=?", (eid,)).fetchone()
    if not ep:
        con.close()
        raise HTTPException(404, "Không tìm thấy tập")
    ep = episode_dict(ep)
    srow = series_or_404(con, ep["series_id"])
    f = body.get("format")
    fmt = A.norm_format(f, series_format(srow)) if isinstance(f, dict) else series_format(srow)
    cur = con.execute("SELECT * FROM ai_outlines WHERE episode_id=?", (eid,)).fetchone()
    if cur and (cur["status"] == "running" or cur["chat_status"] == "pending"):
        con.close()
        return _outline_row(cur)
    if cur and cur["status"] == "done" and not body.get("force") and len(json.loads(cur["scenes_json"] or "[]")) == fmt["scenes"]:
        con.close()
        return _outline_row(cur)
    if cur and cur["status"] == "done" and not body.get("force") and (cur["source"] or "") == "user":
        con.close()   # dàn ý người dùng đưa: giữ nguyên số cảnh/định dạng của nó, không tra web viết lại
        return _outline_row(cur)
    keep_chat = cur["chat_json"] if cur and not body.get("force") else None  # "Lập dàn ý khác" = bắt đầu trao đổi mới
    con.execute("INSERT OR REPLACE INTO ai_outlines(episode_id,status,scenes_json,note,error,format_json,updated_at,"
                "chat_json,source) VALUES(?,?,?,?,?,?,?,?,?)",
                (eid, "running", None, None, None, json.dumps(fmt), time.time(), keep_chat, "ai"))
    con.commit()
    avoid = recent_openings(con, ep["series_id"], eid)
    con.close()
    topic = topic_of(ep)
    threading.Thread(target=_outline_worker, daemon=True,
                     args=(eid, topic, fmt, srow["name"], srow["description"] or "", avoid)).start()
    return {"status": "running", "scenes": [], "note": "", "error": "", "format": fmt,
            "chat": [], "chat_status": "", "chat_error": ""}


def _outline_chat_worker(eid, topic, fmt, scenes, chat, sname, sdesc):
    from render import ideas_chat as IC
    try:
        reply, new = IC.revise_outline(topic, fmt, scenes, chat, sname, sdesc)
        err = None
    except Exception as e:  # noqa
        reply, new, err = None, None, str(e)[:400]
    con = db()
    cur = con.execute("SELECT * FROM ai_outlines WHERE episode_id=?", (eid,)).fetchone()
    if not cur or cur["chat_status"] != "pending":  # đã lập dàn ý mới giữa chừng → bỏ kết quả cũ
        con.close()
        return
    now = time.time()
    if err:
        con.execute("UPDATE ai_outlines SET chat_status='error', chat_error=?, updated_at=? WHERE episode_id=?",
                    (err, now, eid))
    else:
        chat = chat + [{"role": "ai", "text": reply, "changed": bool(new), "t": now}]
        if new:
            note = cur["note"] or ""
            note = note if "Đã chỉnh qua trao đổi" in note else (note + " · Đã chỉnh qua trao đổi với AI").strip(" ·")
            con.execute("UPDATE ai_outlines SET status='done', scenes_json=?, format_json=?, note=?, error=NULL, "
                        "chat_json=?, chat_status='', chat_error=NULL, updated_at=? WHERE episode_id=?",
                        (json.dumps(new, ensure_ascii=False), json.dumps(fmt), note,
                         json.dumps(chat, ensure_ascii=False), now, eid))
        else:
            con.execute("UPDATE ai_outlines SET chat_json=?, chat_status='', chat_error=NULL, updated_at=? "
                        "WHERE episode_id=?", (json.dumps(chat, ensure_ascii=False), now, eid))
    con.commit()
    con.close()


@app.post("/api/episodes/{eid}/outline/chat")
def outline_chat(eid: str, body: dict = None):
    """Trao đổi với AI về dàn ý của tập (màn Tạo video). AI trả lời và, nếu được yêu cầu sửa, viết lại
    toàn bộ dàn ý đúng định dạng — bản mới thay dàn ý AI đã lưu, nên bấm "Tạo video" dựng đúng bản này.
    Chạy nền; frontend hỏi lại GET /api/episodes/{eid}/outline."""
    from render import auto as A
    body = body or {}
    msg = " ".join(str(body.get("message") or "").split())[:1500]
    if not msg:
        raise HTTPException(400, "Nhập nội dung muốn trao đổi về dàn ý")
    con = db()
    ep = con.execute("SELECT * FROM episodes WHERE id=?", (eid,)).fetchone()
    if not ep:
        con.close()
        raise HTTPException(404, "Không tìm thấy tập")
    ep = episode_dict(ep)
    srow = series_or_404(con, ep["series_id"])
    f = body.get("format")
    fmt = A.norm_format(f, series_format(srow)) if isinstance(f, dict) else series_format(srow)
    cur = con.execute("SELECT * FROM ai_outlines WHERE episode_id=?", (eid,)).fetchone()
    if cur and cur["status"] == "running":
        con.close()
        raise HTTPException(409, "AI đang lập dàn ý — chờ xong rồi trao đổi tiếp.")
    if cur and cur["chat_status"] == "pending":
        con.close()
        raise HTTPException(409, "AI đang trả lời tin trước — chờ một chút.")
    scenes = json.loads(cur["scenes_json"] or "[]") if cur and cur["status"] == "done" else []
    chat = json.loads(cur["chat_json"] or "[]") if cur else []
    chat = chat + [{"role": "user", "text": msg, "t": time.time()}]
    if cur:
        con.execute("UPDATE ai_outlines SET chat_json=?, chat_status='pending', chat_error=NULL, updated_at=? "
                    "WHERE episode_id=?", (json.dumps(chat, ensure_ascii=False), time.time(), eid))
    else:
        con.execute("INSERT INTO ai_outlines(episode_id,status,scenes_json,note,error,format_json,updated_at,"
                    "chat_json,chat_status) VALUES(?,?,?,?,?,?,?,?,?)",
                    (eid, "none", None, None, None, json.dumps(fmt), time.time(),
                     json.dumps(chat, ensure_ascii=False), "pending"))
    con.commit()
    row = con.execute("SELECT * FROM ai_outlines WHERE episode_id=?", (eid,)).fetchone()
    con.close()
    topic = topic_of(ep)
    if body.get("hook"):
        topic["hook"] = str(body["hook"]).strip()[:200]
    if not scenes and isinstance(body.get("base_scenes"), list):  # chưa có dàn ý AI → sửa từ khung đang hiện
        scenes = [{"title": str(x.get("title") or ""), "text": str(x.get("text") or "")}
                  for x in body["base_scenes"][:A.MAX_SCENES] if isinstance(x, dict)]
    threading.Thread(target=_outline_chat_worker, daemon=True,
                     args=(eid, topic, fmt, scenes, chat, srow["name"], srow["description"] or "")).start()
    return _outline_row(row)


@app.delete("/api/episodes/{eid}/outline/chat")
def outline_chat_clear(eid: str):
    con = db()
    con.execute("UPDATE ai_outlines SET chat_json=NULL, chat_status='', chat_error=NULL WHERE episode_id=? "
                "AND COALESCE(chat_status,'')!='pending'", (eid,))
    con.commit()
    row = con.execute("SELECT * FROM ai_outlines WHERE episode_id=?", (eid,)).fetchone()
    con.close()
    return _outline_row(row)


@app.put("/api/episodes/{eid}/outline")
def put_outline(eid: str, body: dict):
    """Ghi thẳng dàn ý của 1 tập (trợ lý "Hỏi AI" dùng khi được nhờ sửa dàn ý tập chưa có video).
    Body: {scenes:[{title,text,caption?,visual?}], format?}. Số cảnh phải khớp định dạng (body.format → định
    dạng đã lưu của dàn ý → series); "Tạo video" sẽ dựng đúng bản này."""
    from render import auto as A
    body = body or {}
    raw = body.get("scenes")
    if not isinstance(raw, list) or not raw:
        raise HTTPException(400, "Thiếu danh sách cảnh (scenes)")
    scenes = []
    for x in raw[:A.MAX_SCENES]:
        if not isinstance(x, dict) or not str(x.get("title") or "").strip() or not str(x.get("text") or "").strip():
            raise HTTPException(400, "Mỗi cảnh cần có title và text")
        s = {"title": str(x["title"]).strip()[:120], "text": str(x["text"]).strip()[:1200]}
        if str(x.get("caption") or "").strip():
            s["caption"] = str(x["caption"]).strip()[:120]
        if str(x.get("visual") or "").strip():
            s["visual"] = str(x["visual"]).strip()[:600]
        from render import ideas_chat as IC
        if IC.scene_style(x.get("style")):   # phong cách riêng của cảnh (bộ dựng Hoạt hình)
            s["style"] = IC.scene_style(x.get("style"))
        if str(x.get("visual_kind") or "") in IC.VISUAL_KINDS:   # gợi ý kiểu hình của biên kịch (v2.6)
            s["visual_kind"] = x["visual_kind"]
        scenes.append(s)
    con = db()
    ep = con.execute("SELECT * FROM episodes WHERE id=?", (eid,)).fetchone()
    if not ep:
        con.close()
        raise HTTPException(404, "Không tìm thấy tập")
    srow = series_or_404(con, episode_dict(ep)["series_id"])
    cur = con.execute("SELECT * FROM ai_outlines WHERE episode_id=?", (eid,)).fetchone()
    if cur and (cur["status"] == "running" or cur["chat_status"] == "pending"):
        con.close()
        raise HTTPException(409, "AI đang lập/sửa dàn ý tập này — chờ xong rồi ghi.")
    f = body.get("format")
    if not isinstance(f, dict) and cur and cur["format_json"]:
        f = json.loads(cur["format_json"])
    fmt = A.norm_format(f, series_format(srow)) if isinstance(f, dict) else series_format(srow)
    if len(scenes) != fmt["scenes"]:
        con.close()
        raise HTTPException(400, f"Dàn ý có {len(scenes)} cảnh nhưng định dạng là {fmt['scenes']} cảnh — "
                                 "gửi kèm \"format\" với đúng số cảnh")
    note = (cur["note"] or "") if cur else ""
    note = note if "Đã sửa qua Hỏi AI" in note else (note + " · Đã sửa qua Hỏi AI").strip(" ·")
    row = save_user_outline(con, eid, scenes, fmt, str(body.get("note") or note)[:300])
    con.close()
    return _outline_row(row)


def save_user_outline(con, eid, scenes, fmt, note):
    """Lưu dàn ý do người dùng đưa/nhờ sửa (source='user'): mở tập không cho AI lập lại, "Tạo video" dựng
    đúng các cảnh + định dạng này (apply_episode_core). Trả hàng ai_outlines."""
    cur = con.execute("SELECT chat_json FROM ai_outlines WHERE episode_id=?", (eid,)).fetchone()
    con.execute("INSERT INTO ai_outlines(episode_id,status,scenes_json,note,error,format_json,updated_at,chat_json,source) "
                "VALUES(?,?,?,?,?,?,?,?,'user') ON CONFLICT(episode_id) DO UPDATE SET status='done', "
                "scenes_json=excluded.scenes_json, note=excluded.note, error=NULL, "
                "format_json=excluded.format_json, updated_at=excluded.updated_at, source='user'",
                (eid, "done", json.dumps(scenes, ensure_ascii=False), note, None, json.dumps(fmt), time.time(),
                 cur["chat_json"] if cur else None))
    con.commit()
    return con.execute("SELECT * FROM ai_outlines WHERE episode_id=?", (eid,)).fetchone()


@app.post("/api/script/parse")
def script_parse(body: dict):
    """Đọc kịch bản dán vào (render/script_import.py) → xem trước, chưa lưu gì. {text, model?}.
    Giữ nguyên số cảnh/tên cảnh/hình/chữ của người dùng; lời đọc nguyên văn, Claude chỉ chọn chỗ chia câu."""
    from render import script_import as SI
    text = str((body or {}).get("text") or "")
    if len(text.strip()) < 40:
        raise HTTPException(400, "Dán toàn bộ kịch bản (lời thoại + phân cảnh) vào ô trước.")
    try:
        return SI.build(text[:60000], model=(body or {}).get("model") or None)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/script/import")
def script_import(body: dict):
    """Lưu kịch bản của người dùng thành dàn ý KHOÁ của một tập: {parsed (kết quả /api/script/parse) | text,
    series_id? (mặc định Chủ đề lẻ), episode_id? (ghi vào tập có sẵn)}. "Tạo video" sẽ dựng đúng bản này."""
    from render import auto as A, script_import as SI
    body = body or {}
    parsed = body.get("parsed")
    if not isinstance(parsed, dict):
        text = str(body.get("text") or "")
        if len(text.strip()) < 40:
            raise HTTPException(400, "Thiếu kịch bản (text) hoặc bản đã đọc (parsed).")
        try:
            parsed = SI.build(text[:60000], model=body.get("model") or None)
        except ValueError as e:
            raise HTTPException(400, str(e))
    scenes = []
    for x in (parsed.get("scenes") or [])[:SI.MAX_SCENES]:
        if not isinstance(x, dict) or not str(x.get("text") or "").strip():
            raise HTTPException(400, "Mỗi cảnh cần có lời đọc (text)")
        s = {"title": str(x.get("title") or "").strip()[:120] or f"Cảnh {len(scenes) + 1}",
             "text": str(x["text"]).strip()[:1200]}
        for k, lim in (("caption", 120), ("visual", 600)):
            if str(x.get(k) or "").strip():
                s[k] = str(x[k]).strip()[:lim]
        scenes.append(s)
    if len(scenes) < SI.MIN_SCENES:
        raise HTTPException(400, f"Kịch bản cần ít nhất {SI.MIN_SCENES} cảnh")
    fmt = A.norm_format(parsed.get("format") or {}, A.DEFAULT_FORMAT)
    fmt["scenes"] = len(scenes)
    title = str(parsed.get("title") or "").strip()[:120] or scenes[0]["title"]
    con = db()
    eid = body.get("episode_id")
    if eid:
        ep = con.execute("SELECT * FROM episodes WHERE id=?", (eid,)).fetchone()
        if not ep:
            con.close()
            raise HTTPException(404, "Không tìm thấy tập")
        sid = ep["series_id"]
    else:
        sid = body.get("series_id") or "le"
        series_or_404(con, sid)
        first = scenes[0]["text"].split("?")[0].split(".")[0][:200]
        eid = add_episodes(con, sid, [{"title": title, "hook": first, "ideas": [s["title"] for s in scenes[:3]]}])[0]
    split = {"ai": "Claude chia câu theo cảnh", "time": "chia câu theo mốc thời gian",
             "per_scene": "lời đọc ghi riêng từng cảnh"}.get(parsed.get("split"), "")
    row = save_user_outline(con, eid, scenes, fmt,
                            f"Kịch bản của bạn — {len(scenes)} cảnh, lời đọc nguyên văn" + (f" ({split})" if split else ""))
    con.close()
    return {"ok": True, "episode_id": eid, "series_id": sid, "title": title, "outline": _outline_row(row)}


@app.post("/api/episodes/{eid}/ai-outline")
def ai_outline(eid: str, body: dict = None):
    """AI tra web về chủ đề, chọn góc kể riêng và viết dàn ý/kịch bản đầy đủ; lưu (khoá) vào video
    để bấm "Tạo video" dùng đúng bản này. Có thể mất 1–5 phút."""
    from render import ideas_chat as IC
    body = body or {}
    r = apply_episode_core(eid, body.get("hook"), body.get("template_id"), body.get("format"), True)
    pid = r["id"]
    con = db()
    ep = episode_dict(con.execute("SELECT * FROM episodes WHERE id=?", (eid,)).fetchone())
    srow = series_or_404(con, ep["series_id"])
    prow = con.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
    fmt = project_format(con, prow)
    avoid = recent_openings(con, ep["series_id"], eid)
    con.close()
    topic = topic_of(ep)
    topic["hook"] = str(body.get("hook") or topic["hook"]).strip()[:200]
    try:
        scenes, note = IC.write_script(topic, fmt, srow["name"], srow["description"] or "", avoid)
    except IC.ChatError as e:
        raise HTTPException(e.status, str(e))
    out = put_script(pid, {"scenes": scenes})
    return dict(out, id=pid, scenes=scenes, note=note)


# --- API cũ (v0.1–v0.5) giữ lại, trỏ vào series khoa học 30 ngày ---

@app.get("/api/topics")
def topics():
    con = db()
    best = best_projects(con, SERIES1)
    eps = episodes_of(con, SERIES1)
    con.close()
    return {"topics": [dict(topic_of(e), project_id=(best.get(e["id"]) or {}).get("id")) for e in eps]}


@app.get("/api/suggest/today")
def suggest_today():
    con = db()
    out = suggestion_for(con, SERIES1)
    con.close()
    return out


@app.get("/api/suggest/{day}")
def suggest_day(day: int):
    con = db()
    out = suggestion_for(con, SERIES1, day)
    con.close()
    return out


@app.post("/api/suggest/{day}/apply")
def apply_suggestion(day: int, body: dict = None):
    body = body or {}
    return apply_episode_core(f"s1e{day}", body.get("hook"), body.get("template_id"))


@app.get("/api/projects")
def list_projects(series_id: str = None):
    con = db()
    rows = con.execute(
        "SELECT p.*, s.name AS series_name, s.unit AS series_unit FROM projects p "
        "LEFT JOIN series s ON s.id=p.series_id " + ("WHERE p.series_id=? " if series_id else "") +
        "ORDER BY s.position, p.day", (series_id,) if series_id else ()).fetchall()
    con.close()
    return [row_to_project(r) for r in rows]


@app.post("/api/projects")
def create_project(body: dict):
    """Tạo video từ chủ đề tự nhập: thêm 1 tập vào series (mặc định Chủ đề lẻ) rồi tạo project.
    Tương thích cũ: {"day": N} = tập N của series khoa học."""
    body = body or {}
    if body.get("day") and not body.get("title"):
        return apply_episode_core(f"s1e{int(body['day'])}", None, body.get("template_id"))
    sid = body.get("series_id") or LOOSE
    con = db()
    series_or_404(con, sid)
    ids = add_episodes(con, sid, [body])
    if not ids:
        con.close()
        raise HTTPException(400, "Thiếu tiêu đề video")
    con.commit()
    con.close()
    return dict(apply_episode_core(ids[0], body.get("hook"), body.get("template_id"), body.get("format"),
                                   build=body.get("build")), custom=True)


@app.get("/api/projects/{pid}")
def get_project(pid: str):
    r = get_project_or_404(pid)
    con = db()
    fmt = project_format(con, r)
    beff, bsrc = project_build(con, r)
    con.close()
    d = row_to_project(r)
    return dict(d, build=beff, build_source=bsrc, **format_info(fmt, d["script"]))


@app.get("/api/build/options")
def build_options(series_id: str = None):
    """Các lựa chọn cấu hình dựng + mặc định (Cài đặt chung, hoặc của series nếu gửi series_id)."""
    from render import buildcfg as B
    con = db()
    st = settings_dict(con)
    out = B.options_payload(st)
    if series_id:
        srow = series_or_404(con, series_id)
        out["series_defaults"], out["series_source"] = B.resolve(st, srow["build_json"])
    con.close()
    return out


@app.put("/api/projects/{pid}/build")
def put_project_build(pid: str, body: dict):
    """Đổi cấu hình dựng riêng của 1 video ({build: {...}} hoặc {build: "series"} = theo series).
    Áp dụng từ lần dựng sau; video đã dựng không đổi."""
    get_project_or_404(pid)
    bj = build_body((body or {}).get("build") or "series")
    con = db()
    con.execute("UPDATE projects SET build_json=? WHERE id=?", (bj, pid))
    con.commit()
    beff, bsrc = project_build(con, con.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone())
    con.close()
    return {"ok": True, "build": beff, "build_source": bsrc}


@app.put("/api/projects/{pid}/script")
def put_script(pid: str, body: dict):
    """Lưu kịch bản sửa riêng (tay hoặc trợ lý AI): 3–45 cảnh, số cảnh tuỳ ý.
    `format` (tuỳ chọn) = định dạng riêng của video này. Khoá kịch bản để "Tạo lại video" không ghi đè."""
    from render import auto as A
    from render import ideas_chat as IC
    r = get_project_or_404(pid)
    scenes = IC.norm_scenes((body or {}).get("scenes"))
    if not scenes:
        raise HTTPException(400, f"Kịch bản cần {A.MIN_SCENES}–{A.MAX_SCENES} cảnh, cảnh nào cũng có lời đọc")
    con = db()
    if isinstance((body or {}).get("format"), dict):
        fmt_json = json.dumps(A.norm_format(dict(body["format"], scenes=len(scenes))))
    else:
        cur = project_format(con, r)
        fmt_json = r["format_json"] if cur["scenes"] == len(scenes) else \
            json.dumps(dict(cur, scenes=len(scenes)))
    con.execute("UPDATE projects SET script_json=?, dsl_json=NULL, format_json=?, script_locked=1 WHERE id=?",
                (json.dumps(scenes, ensure_ascii=False), fmt_json, pid))
    con.commit()
    prow = con.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
    fmt = project_format(con, prow)
    renderer = project_build(con, prow)[0]["renderer"]
    con.close()
    return dict(format_info(fmt, scenes), ok=True, renderer=renderer)


@app.put("/api/projects/{pid}/format")
def put_project_format(pid: str, body: dict):
    """Đổi định dạng riêng của 1 video ({format: {...}} hoặc {format: null} = theo series).
    Kịch bản cũ không còn khớp số cảnh → xoá để lần dựng sau viết lại đúng định dạng."""
    from render import auto as A
    r = get_project_or_404(pid)
    con = db()
    f = (body or {}).get("format")
    fmt_json = json.dumps(A.norm_format(f)) if isinstance(f, dict) else None
    con.execute("UPDATE projects SET format_json=? WHERE id=?", (fmt_json, pid))
    fmt = project_format(con, con.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone())
    scenes = json.loads(r["script_json"] or "[]")
    if scenes and len(scenes) != fmt["scenes"]:
        con.execute("UPDATE projects SET script_json=NULL, dsl_json=NULL, script_locked=0 WHERE id=?", (pid,))
        scenes = []
    con.commit()
    con.close()
    return dict(format_info(fmt, scenes), ok=True, script_cleared=not scenes)


@app.post("/api/projects/{pid}/auto")
def start_auto(pid: str):
    from render import gateway as GW
    ks = GW.kill_switch_state(DATA)
    if ks["enabled"]:
        GW.append_trace_event(DATA, event="pipeline_run", status="blocked", project_id=pid,
                              step="kill_switch", error_kind="kill_switch", detail=ks["reason"] or ks["source"])
        raise HTTPException(503, f"Kill switch đang bật — tạm dừng chạy job dựng mới ({ks['reason'] or ks['source']})")
    get_project_or_404(pid)
    con = db()
    running = con.execute(
        "SELECT id FROM jobs WHERE project_id=? AND status='running'", (pid,)).fetchone()
    if running:
        con.close()
        return {"job_id": running["id"], "already_running": True}
    jid = uuid.uuid4().hex[:12]
    now = time.time()
    prow = con.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
    beff, _ = project_build(con, prow)
    tpl = prow["template_id"]
    con.execute("INSERT INTO jobs(id,project_id,step,status,progress,message,created_at,updated_at,"
                "renderer,template_id,owner,build_json) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (jid, pid, "script", "running", 0, "Bắt đầu…", now, now, beff["renderer"], tpl,
                 SERVER_OWNER, json.dumps(beff)))
    con.execute("INSERT INTO job_events(job_id,t,step,message) VALUES(?,?,?,?)",
                (jid, now, "script", "Bắt đầu…"))
    PREV_STATUS[jid] = prow["status"]  # để "Dừng" trả video về trạng thái trước khi dựng
    con.execute("UPDATE projects SET status='rendering' WHERE id=?", (pid,))
    con.commit()
    con.close()
    threading.Thread(target=run_auto, args=(jid, pid), daemon=True).start()
    return {"job_id": jid}


PREV_STATUS = {}


@app.post("/api/jobs/{jid}/cancel")
def cancel_job(jid: str):
    """Dừng lượt dựng đang chạy: kill lệnh con (claude/ffmpeg), ghi job "Đã dừng theo yêu cầu",
    video trở về trạng thái trước (còn video cũ thì giữ nguyên, chưa có thì về nháp)."""
    from render import jobctl as JC
    con = db()
    r = con.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
    if not r:
        con.close()
        raise HTTPException(404, "Không tìm thấy job")
    if r["status"] != "running":
        con.close()
        return {"ok": True, "already_finished": True, "status": r["status"]}
    killed = JC.cancel(jid)
    now = time.time()
    con.execute("UPDATE jobs SET step='error', status='failed', progress=0, message=?, error=?,"
                " updated_at=? WHERE id=?", ("Đã dừng", JC.CANCEL_MSG, now, jid))
    con.execute("INSERT INTO job_events(job_id,t,step,message) VALUES(?,?,?,?)",
                (jid, now, "error", JC.CANCEL_MSG))
    p = con.execute("SELECT * FROM projects WHERE id=?", (r["project_id"],)).fetchone()
    if p and p["status"] == "rendering":
        prev = PREV_STATUS.pop(jid, None)
        has_video = os.path.exists(os.path.join(DATA, "projects", p["id"], "video.mp4"))
        st = prev if has_video and prev in ("done", "scheduled", "qc_fail") else \
            ("done" if has_video and p["video_path"] else "draft")
        con.execute("UPDATE projects SET status=? WHERE id=?", (st, p["id"]))
    con.commit()
    con.close()
    return {"ok": True, "killed": killed}


def job_summary(con, r, with_events=False, after=0):
    """Một lần dựng: thông tin job + thời gian từng bước (+ nhật ký nếu cần)."""
    evs = [dict(e) for e in con.execute(
        "SELECT id, t, step, message FROM job_events WHERE job_id=? ORDER BY id", (r["id"],)).fetchall()]
    finished = r["status"] in ("done", "failed")
    end_t = r["updated_at"] if finished else None
    out = dict(r)
    bj = out.pop("build_json", None)
    if bj:
        from render import buildcfg as B
        out["build"] = json.loads(bj)
        out["build_summary"] = B.summary(dict(B.defaults(), **B.load(bj)))
    out.update(now=time.time(), finished_at=end_t,
               duration_s=round((end_t or time.time()) - r["created_at"], 1),
               steps=job_steps(evs, end_t), event_count=len(evs))
    if with_events:
        out["events"] = [e for e in evs if e["id"] > after]
    return out


@app.get("/api/jobs/running")
def running_jobs():
    """Job đang chạy — để giao diện nối lại tiến trình sau khi tải lại trang."""
    con = db()
    rows = con.execute("SELECT j.*, p.episode_id FROM jobs j JOIN projects p ON p.id=j.project_id"
                       " WHERE j.status='running' ORDER BY j.created_at DESC").fetchall()
    out = [job_summary(con, r, with_events=True) for r in rows]
    con.close()
    return out


@app.get("/api/jobs/{jid}")
def get_job(jid: str, events: int = 0, after: int = 0):
    con = db()
    r = con.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
    if not r:
        con.close()
        raise HTTPException(404, "Không tìm thấy job")
    out = job_summary(con, r, with_events=bool(events), after=after)
    con.close()
    return out


def _live_of(jid):
    con = db()
    r = con.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
    con.close()
    if not r:
        raise HTTPException(404, "Không tìm thấy job")
    return r, LIVE.get(jid)


@app.get("/api/jobs/{jid}/live")
def job_live(jid: str):
    """Kết quả từng bước của một lượt dựng, có tới đâu trả tới đó: kịch bản, hình từng cảnh,
    giọng từng cảnh, đoạn video từng cảnh. Lượt cũ (server đã khởi động lại) chỉ còn kịch bản."""
    r, L = _live_of(jid)
    if not L:
        p = get_project_or_404(r["project_id"])
        sc = json.loads(p["script_json"] or "[]") if r["step"] not in ("script",) else []
        return {"job_id": jid, "kept": False, "n": len(sc), "renderer": r["renderer"],
                "script": [{"title": s.get("title", ""), "text": s.get("text", ""),
                            "caption": s.get("caption", ""), "visual": s.get("visual", "")} for s in sc],
                "words": None, "draw": [], "voice": 0, "voice_status": [], "render": 0, "clips": False}
    return {"job_id": jid, "kept": True, "n": L["n"], "renderer": L["renderer"], "script": L["script"],
            "words": L["words"],
            "draw": [{"n": n, "ai": d["ai"], "v": d["v"]} for n, d in sorted(L["draw"].items())],
            "voice": L["voice"], "voice_status": L["voice_status"], "render": L["render"],
            "clips": L["clips"]}


LIVE_SEM = None


@app.get("/api/jobs/{jid}/live/{kind}/{n}")
async def job_live_file(jid: str, kind: str, n: int, v: int = 0):
    # async + hàng đợi 1: 40 ảnh xin cùng lúc không chiếm hết luồng của server (poll vẫn chạy)
    global LIVE_SEM
    import asyncio
    if LIVE_SEM is None:
        LIVE_SEM = asyncio.Semaphore(1)
    if kind != "draw":
        return await run_in_threadpool(_job_live_file, jid, kind, n)
    async with LIVE_SEM:
        return await run_in_threadpool(_job_live_file, jid, kind, n)


def _job_live_file(jid, kind, n):
    """draw = ảnh xem trước hình cảnh n (vẽ khi được hỏi, nhớ đệm), voice = giọng cảnh n,
    clip = đoạn video cảnh n (chỉ bộ dựng vẽ tay)."""
    r, L = _live_of(jid)
    pdir = os.path.join(DATA, "projects", r["project_id"])
    if kind == "voice":
        if not L or n < 1 or n > L["voice"]:
            raise HTTPException(404, "Cảnh này chưa có giọng")
        return FileResponse(os.path.join(pdir, "narr", f"s{n:02d}.mp3"), media_type="audio/mpeg",
                            headers={"Cache-Control": "no-store"})
    if kind == "clip":
        if not L or not L["clips"] or n < 1 or n > L["render"]:
            raise HTTPException(404, "Cảnh này chưa dựng xong")
        return FileResponse(os.path.join(pdir, "segs", f"s{n:02d}.mp4"), media_type="video/mp4",
                            headers={"Cache-Control": "no-store"})
    if kind != "draw":
        raise HTTPException(404, "Không có loại này")
    d = (L or {}).get("draw", {}).get(n)
    if not d:
        raise HTTPException(404, "Cảnh này chưa vẽ xong")
    out = os.path.join(pdir, "live", f"draw-{jid[:8]}-s{n:02d}-{d['v']}.jpg")
    if not os.path.exists(out):
        with LIVE_LOCK:   # mỗi lần vẽ 1 ảnh, không tranh CPU với bước dựng
            if not os.path.exists(out):
                os.makedirs(os.path.dirname(out), exist_ok=True)
                tmp = out + ".part.jpg"
                try:
                    if L["renderer"] == "stickman":
                        from render.stickman import anim as SN
                        art = d["payload"]
                        sc = dict(L["script"][n - 1])
                        SN.still(sc, art, art.get("sid") or L["look"].get("stick_style"), tmp, width=360)
                    else:
                        from render import generic as G, templates as TPL
                        from PIL import Image
                        tpl = TPL.get_template(L["look"].get("template_id") or "t1") or \
                            TPL.get_template(TPL.DEFAULT_TEMPLATE_ID)
                        G.render_preview_frame(tpl, d["payload"], tmp)
                        im = Image.open(tmp)
                        im.convert("RGB").resize((360, 640), Image.LANCZOS).save(tmp, quality=82)
                    os.replace(tmp, out)
                except Exception as e:
                    raise HTTPException(500, f"Không vẽ được ảnh xem trước: {str(e)[:200]}")
    return FileResponse(out, media_type="image/jpeg", headers={"Cache-Control": "max-age=3600"})


@app.get("/api/projects/{pid}/jobs")
def project_jobs(pid: str, limit: int = 20):
    """Lịch sử dựng của một video, mới nhất trước."""
    get_project_or_404(pid)
    con = db()
    rows = con.execute("SELECT * FROM jobs WHERE project_id=? ORDER BY created_at DESC LIMIT ?",
                       (pid, max(1, min(limit, 100)))).fetchall()
    out = [job_summary(con, r) for r in rows]
    con.close()
    return out


@app.get("/api/projects/{pid}/job")
def latest_job(pid: str):
    con = db()
    r = con.execute("SELECT * FROM jobs WHERE project_id=? ORDER BY created_at DESC LIMIT 1",
                    (pid,)).fetchone()
    con.close()
    return dict(r) if r else None


@app.get("/api/projects/{pid}/qc")
def get_qc(pid: str):
    p = os.path.join(DATA, "projects", pid, "qc.json")
    if not os.path.exists(p):
        raise HTTPException(404, "Chưa có kết quả QC")
    return json.load(open(p))


# ---------------- các bản video cũ (v2.3, render/versions.py) ----------------

def _project_busy(pid):
    con = db()
    busy = con.execute("SELECT id FROM jobs WHERE project_id=? AND status='running'", (pid,)).fetchone()
    con.close()
    return bool(busy)


@app.get("/api/projects/{pid}/versions")
def list_project_versions(pid: str):
    """Các bản video cũ của video này (mỗi lần "Tạo lại video" giữ lại bản trước), mới nhất trước."""
    get_project_or_404(pid)
    pdir = os.path.join(DATA, "projects", pid)
    rel = f"data/projects/{pid}"
    items = VS.list_versions(pdir, rel)
    for it in items:
        it.pop("sig", None)
    current = None
    if os.path.isfile(os.path.join(pdir, "video.mp4")):
        try:
            qc = json.load(open(os.path.join(pdir, "qc.json"), encoding="utf-8"))
        except (OSError, ValueError):
            qc = {}
        jid = qc.get("job_id")
        if not jid:  # video dựng trước v2.3: coi là của lần dựng thành công mới nhất
            con = db()
            j = con.execute("SELECT id FROM jobs WHERE project_id=? AND status='done'"
                            " ORDER BY created_at DESC LIMIT 1", (pid,)).fetchone()
            con.close()
            jid = j["id"] if j else None
        frames = qc.get("frames") or []
        current = {"job_id": jid, "video": f"{rel}/video.mp4", "poster": frames[0] if frames else None,
                   "duration_s": (qc.get("info") or {}).get("duration_s"),
                   "made_at": os.path.getmtime(os.path.join(pdir, "video.mp4"))}
    return {"items": items, "current": current,
            "total_mb": round(sum(i["size"] or 0 for i in items) / 1e6, 1)}


@app.post("/api/projects/{pid}/versions/{vid}/restore")
def restore_project_version(pid: str, vid: str):
    """Dùng lại một bản cũ làm video chính; bản đang dùng được giữ lại thành bản cũ."""
    r = get_project_or_404(pid)
    if _project_busy(pid):
        raise HTTPException(409, "Video đang được dựng — đợi dựng xong (hoặc dừng) rồi mới đổi bản")
    pdir = os.path.join(DATA, "projects", pid)
    con = db()
    j = con.execute("SELECT id, build_json FROM jobs WHERE project_id=? AND status='done'"
                    " ORDER BY created_at DESC LIMIT 1", (pid,)).fetchone()
    con.close()
    from render import buildcfg as B
    extra = {"title": r["title"]}
    if j:
        extra["job_id"] = j["id"]
        if j["build_json"]:
            extra["build_summary"] = B.summary(dict(B.defaults(), **B.load(j["build_json"])))
    try:
        qc = VS.restore(pdir, vid, extra)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))
    info = ffprobe_info(os.path.join(pdir, "video.mp4"))
    if qc is not None:
        qc["info"] = info
        with open(os.path.join(pdir, "qc.json"), "w") as f:
            json.dump(qc, f, ensure_ascii=False, indent=2)
    ok = bool(qc and qc.get("ok"))
    con = db()
    status = r["status"] if r["status"] in ("scheduled", "posted") else ("done" if ok else "qc_fail")
    con.execute("UPDATE projects SET status=?, video_path=?, duration_s=?, voice_status=COALESCE(?, voice_status)"
                " WHERE id=?", (status, f"data/projects/{pid}/video.mp4", info["duration_s"],
                                (qc or {}).get("voice_status"), pid))
    con.commit()
    con.close()
    return {"ok": True, "video": f"data/projects/{pid}/video.mp4", "duration_s": info["duration_s"]}


@app.delete("/api/projects/{pid}/versions/{vid}")
def delete_project_version(pid: str, vid: str):
    get_project_or_404(pid)
    try:
        VS.delete(os.path.join(DATA, "projects", pid), vid)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))
    return {"ok": True}


# ---------------- ghép nhạc nền sau khi dựng (v2.2) ----------------

MUSIC_LOCK = threading.Lock()


@app.get("/api/projects/{pid}/music")
def get_project_music(pid: str):
    """Nhạc đang có trong video + mức âm lượng (%) cho thanh kéo."""
    from render import music as MU
    r = get_project_or_404(pid)
    pdir = os.path.join(DATA, "projects", pid)
    try:
        qc = json.load(open(os.path.join(pdir, "qc.json"), encoding="utf-8"))
    except (OSError, ValueError):
        raise HTTPException(404, "Video chưa được tạo")
    con = db()
    beff, _ = project_build(con, r)
    con.close()
    m = qc.get("music")
    return {"music": m, "track": (m or {}).get("track") or "none",
            "volume": (m or {}).get("volume") if (m or {}).get("volume") is not None
            else MU.percent(beff.get("music_volume", "medium")),
            "has_voice_only": os.path.isfile(os.path.join(pdir, MU.VOICE_ONLY)),
            "renderer": qc.get("renderer") or "local"}


@app.post("/api/projects/{pid}/music")
def post_project_music(pid: str, body: dict):
    """Ghép (lại) nhạc nền vào video đã dựng, không dựng lại hình/giọng:
    {track: "none" | "auto" | tên file, volume: 0–100}. Luôn trộn từ bản chỉ có giọng,
    rồi ghi vào cấu hình dựng của video để lần “Tạo lại video” sau giữ đúng lựa chọn."""
    from render import music as MU, buildcfg as B
    r = get_project_or_404(pid)
    body = body or {}
    choice = str(body.get("track") or "none")
    try:
        vol = int(body.get("volume", 40))
    except (TypeError, ValueError):
        raise HTTPException(400, "Âm lượng phải là số 0–100")
    if not 0 <= vol <= 100:
        raise HTTPException(400, "Âm lượng phải trong khoảng 0–100")
    track = None if choice == "none" else MU.pick(choice, pid)
    if choice != "none" and not track:
        raise HTTPException(400, "Không có bài nhạc này trong thư viện")
    pdir = os.path.join(DATA, "projects", pid)
    if not os.path.isfile(os.path.join(pdir, "qc.json")):
        raise HTTPException(409, "Video chưa được tạo")
    con = db()
    busy = con.execute("SELECT id FROM jobs WHERE project_id=? AND status='running'", (pid,)).fetchone()
    con.close()
    if busy:
        raise HTTPException(409, "Video đang được dựng — đợi dựng xong rồi ghép nhạc")
    if not MUSIC_LOCK.acquire(blocking=False):
        raise HTTPException(409, "Đang ghép nhạc cho một video khác — thử lại sau vài giây")
    try:
        music = MU.remix(pdir, track, str(vol))
    except ValueError as e:
        raise HTTPException(409, str(e))
    except Exception as e:
        raise HTTPException(500, f"Không ghép được nhạc: {str(e)[:300]}")
    finally:
        MUSIC_LOCK.release()
    qp = os.path.join(pdir, "qc.json")
    qc = json.load(open(qp, encoding="utf-8"))
    qc["music"] = music
    qc["info"] = ffprobe_info(os.path.join(pdir, "video.mp4"))
    with open(qp + ".part", "w") as f:
        json.dump(qc, f, ensure_ascii=False, indent=2)
    os.replace(qp + ".part", qp)
    con = db()
    cur = B.load(r["build_json"])
    cur["music"] = track or "none"
    cur["music_volume"] = str(vol)
    con.execute("UPDATE projects SET build_json=? WHERE id=?", (json.dumps(B.norm(cur)), pid))
    con.commit()
    con.close()
    return {"ok": True, "music": music, "track": track or "none", "volume": vol,
            "video": f"data/projects/{pid}/video.mp4"}


# ---------------- tạo lại giọng nhanh & xoá dự án ----------------

def _audio_is_silent(path):
    """True nếu file âm thanh gần như im lặng (max_volume <= -65 dB hoặc -inf)."""
    try:
        res = subprocess.run(
            ["ffmpeg", "-hide_banner", "-i", path, "-af", "volumedetect", "-f", "null", "-"],
            capture_output=True, text=True, timeout=30)
        m = re.search(r"max_volume:\s*([-\d.inf]+)\s*dB", res.stderr or "")
        if not m:
            return True
        val = m.group(1)
        return val == "-inf" or float(val) <= -65.0
    except Exception:
        return True


def _media_dur(path):
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", path], timeout=30).decode().strip()
    return float(out or 0.0)


@app.post("/api/projects/{pid}/voice-rebuild")
def post_project_voice_rebuild(pid: str, body: dict = None):
    """Tạo lại giọng đọc và ghép nhanh lại audio vào segs/sNN.mp4 (~15–30s) mà không vẽ lại hình.
    Mặc định giữ nguyên cảnh đã có giọng thật và chỉ tạo lại cảnh im lặng (trừ khi force_all=true hoặc đổi giọng)."""
    from render import generic as G, music as MU, voice as V, buildcfg as B, gateway as GW
    ks = GW.kill_switch_state(DATA)
    if ks["enabled"]:
        GW.append_trace_event(DATA, event="voice_rebuild", status="blocked", project_id=pid,
                              step="kill_switch", error_kind="kill_switch", detail=ks["reason"] or ks["source"])
        raise HTTPException(503, f"Kill switch đang bật — tạm dừng tạo lại giọng ({ks['reason'] or ks['source']})")
    _t0 = time.monotonic()
    _trace_id = uuid.uuid4().hex[:16]
    if not pid or os.path.basename(pid) != pid or pid in (".", ".."):
        raise HTTPException(400, "Mã video không hợp lệ")
    r = get_project_or_404(pid)
    body = body or {}
    scenes = json.loads(r["script_json"] or "[]")
    if not scenes:
        raise HTTPException(409, "Video chưa có kịch bản để tạo lại giọng")
    pdir = os.path.join(DATA, "projects", pid)
    segs_dir = os.path.join(pdir, "segs")
    narr_dir = os.path.join(pdir, "narr")
    seg_files = [os.path.join(segs_dir, f"s{i + 1:02d}.mp4") for i in range(len(scenes))]
    if not all(os.path.isfile(s) for s in seg_files):
        raise HTTPException(409, "Video này thiếu đoạn hình gốc (segs/) — hãy bấm Tạo lại video")
    con = db()
    busy = con.execute("SELECT id FROM jobs WHERE project_id=? AND status='running'", (pid,)).fetchone()
    beff, _ = project_build(con, r)
    con.close()
    if busy:
        raise HTTPException(409, "Video đang được dựng — đợi dựng xong rồi tạo lại giọng")
    req_voice = str(body.get("voice") or "").strip()
    voice = req_voice or beff.get("voice") or V.EDGE_VOICE
    rate = str(body.get("voice_rate") or beff.get("voice_rate") or "+0%").strip()
    if voice == "silent":
        raise HTTPException(400, "Cấu hình đang chọn không giọng — hãy chọn một giọng đọc trước")
    if not MUSIC_LOCK.acquire(blocking=False):
        raise HTTPException(409, "Đang xử lý âm thanh cho một video khác — thử lại sau vài giây")
    tmp_files = []
    try:
        os.makedirs(narr_dir, exist_ok=True)
        qp = os.path.join(pdir, "qc.json")
        qc = {}
        if os.path.isfile(qp):
            try:
                with open(qp, encoding="utf-8") as f:
                    qc = json.load(f)
            except (OSError, ValueError):
                qc = {}
        prev_music = qc.get("music")
        prev_voice = (qc.get("build") or {}).get("voice")
        force_all = bool(body.get("force_all")) or bool(req_voice and req_voice != prev_voice)

        statuses, silent_scenes, reused_scenes, new_durs = [], [], [], []
        extended = False
        _v_budget = GW.RunRetryBudget(planned_calls=max(6, len(scenes) * 3), max_retries=max(6, len(scenes) * 2))
        _phash = GW.prompt_hash(json.dumps(scenes, ensure_ascii=False))
        for i, s in enumerate(scenes):
            mp3 = os.path.join(narr_dir, f"s{i + 1:02d}.mp3")
            if not force_all and os.path.isfile(mp3) and os.path.getsize(mp3) > 1000 and not _audio_is_silent(mp3):
                reused_scenes.append(i + 1)
                st = "cit_voice" if voice.startswith(V.CIT_PREFIX) else "edge_tts"
            else:
                mp3_tmp = mp3 + ".revoice.mp3"
                tmp_files.append(mp3_tmp)
                st, _ = V.make_voice(s.get("text", ""), mp3_tmp, voice, rate, retry_budget=_v_budget)
                if st != "silent_sample":
                    os.replace(mp3_tmp, mp3)
                else:
                    if not os.path.isfile(mp3):
                        os.replace(mp3_tmp, mp3)
                    elif os.path.exists(mp3_tmp):
                        os.remove(mp3_tmp)
                    silent_scenes.append(i + 1)
            statuses.append(st)

        # Ghép tiếng mới vào từng segs/sNN.mp4; chỉ kéo dài frame cuối khi tiếng dài hơn hình
        for i, seg in enumerate(seg_files):
            mp3 = os.path.join(narr_dir, f"s{i + 1:02d}.mp3")
            vid_dur = _media_dur(seg)
            aud_dur = G.audio_dur(mp3)
            seg_tmp = seg + ".revoice.mp4"
            tmp_files.append(seg_tmp)
            if aud_dur + 0.05 <= vid_dur:
                cmd = ["ffmpeg", "-v", "error", "-y", "-i", seg, "-i", mp3,
                       "-map", "0:v:0", "-map", "1:a:0",
                       "-c:v", "copy",
                       "-af", f"apad,atrim=0:{vid_dur:.3f}",
                       "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
                       "-t", f"{vid_dur:.3f}", "-f", "mp4", seg_tmp]
                seg_dur = round(vid_dur, 2)
            else:
                target = round(aud_dur + 0.5, 2)
                extra = round(max(0.05, target - vid_dur), 3)
                cmd = ["ffmpeg", "-v", "error", "-y", "-i", seg, "-i", mp3,
                       "-map", "0:v:0", "-map", "1:a:0",
                       "-vf", f"tpad=stop_mode=clone:stop_duration={extra:.3f},scale=1080:1920",
                       "-af", f"apad,atrim=0:{target:.3f}",
                       "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", "30",
                       "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
                       "-t", f"{target:.3f}", "-f", "mp4", seg_tmp]
                seg_dur = target
                extended = True
            subprocess.run(cmd, check=True, capture_output=True)
            os.replace(seg_tmp, seg)
            new_durs.append(seg_dur)

        list_path = os.path.join(segs_dir, "list.txt")
        with open(list_path, "w") as f:
            for seg in seg_files:
                f.write(f"file '{seg}'\n")

        voice_only_path = os.path.join(pdir, MU.VOICE_ONLY)
        voice_only_tmp = voice_only_path + ".part"
        tmp_files.append(voice_only_tmp)
        vcodec = (["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", "30"]
                  if extended else ["-c:v", "copy"])
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", list_path,
             *vcodec, "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
             "-movflags", "+faststart", "-f", "mp4", voice_only_tmp],
            check=True, capture_output=True)
        os.replace(voice_only_tmp, voice_only_path)

        video_path = os.path.join(pdir, "video.mp4")
        video_tmp = video_path + ".revoice.part"
        tmp_files.append(video_tmp)
        shutil.copyfile(voice_only_path, video_tmp)
        os.replace(video_tmp, video_path)

        music_out = None
        if prev_music and prev_music.get("track") and MU.exists(prev_music["track"]):
            try:
                music_out = MU.remix(pdir, prev_music["track"], str(prev_music.get("volume", 40)))
            except Exception as e:
                sys.stderr.write(f"[voice-rebuild] remix music failed for {pid}: {str(e)[:240]}\n")

        overall = "silent_sample" if silent_scenes else (statuses[-1] if statuses else "silent_sample")
        info = ffprobe_info(video_path)
        flat = qc.get("flat_scenes") or []
        ok = (info["width"] == 1080 and info["height"] == 1920 and info["has_audio"] and len(flat) < 2)
        qc["info"] = info
        qc["ok"] = ok
        qc["voice_status"] = overall
        qc["silent_scenes"] = silent_scenes
        qc["scene_durations"] = [round(d, 2) for d in new_durs]
        qc["music"] = music_out
        if req_voice and isinstance(qc.get("build"), dict):
            qc["build"]["voice"] = voice
        if isinstance(qc.get("format"), dict):
            fmt = qc["format"]
            qc["duration_ok"] = fmt["dur_min"] - 5 <= info["duration_s"] <= fmt["dur_max"] + 5
        with open(qp + ".part", "w", encoding="utf-8") as f:
            json.dump(qc, f, ensure_ascii=False, indent=2)
        os.replace(qp + ".part", qp)

        con = db()
        new_status = r["status"] if r["status"] in ("scheduled", "posted") else ("done" if ok else "qc_fail")
        if req_voice:
            cur = B.load(r["build_json"])
            cur["voice"] = voice
            con.execute("UPDATE projects SET voice_status=?, duration_s=?, status=?, build_json=? WHERE id=?",
                        (overall, info["duration_s"], new_status, json.dumps(B.norm(cur)), pid))
        else:
            con.execute("UPDATE projects SET voice_status=?, duration_s=?, status=? WHERE id=?",
                        (overall, info["duration_s"], new_status, pid))
        con.commit()
        con.close()
        GW.append_trace_event(
            DATA, event="voice_rebuild",
            status="warn" if silent_scenes else "done",
            trace_id=_trace_id, project_id=pid, step="voice_rebuild",
            model_id=voice, prompt_text_hash=_phash,
            duration_ms=(time.monotonic() - _t0) * 1000,
            retries_used=_v_budget.summary()["used_retries"],
            error_kind="silent_voice_fallback" if silent_scenes else "",
            detail=f"reused={reused_scenes} silent={silent_scenes}",
        )
        return {"ok": True, "voice_status": overall, "silent_scenes": silent_scenes,
                "reused_scenes": reused_scenes, "total_scenes": len(scenes),
                "duration_s": info["duration_s"], "trace_id": _trace_id,
                "retry_budget": _v_budget.summary(),
                "video": f"data/projects/{pid}/video.mp4",
                "poster_path": project_poster_path(pid)}
    except subprocess.CalledProcessError as e:
        err = (e.stderr or b"").decode(errors="replace").strip() if isinstance(e.stderr, bytes) else str(e.stderr or e)
        GW.append_trace_event(DATA, event="voice_rebuild", status="failed", trace_id=_trace_id,
                              project_id=pid, step="mux", model_id=voice,
                              duration_ms=(time.monotonic() - _t0) * 1000,
                              error_kind="ffmpeg_error", detail=err)
        raise HTTPException(500, f"Không ghép lại được giọng: {err[:300]}")
    except HTTPException:
        raise
    except Exception as e:
        GW.append_trace_event(DATA, event="voice_rebuild", status="failed", trace_id=_trace_id,
                              project_id=pid, step="voice_rebuild", model_id=voice,
                              duration_ms=(time.monotonic() - _t0) * 1000,
                              error_kind=type(e).__name__, detail=str(e))
        raise HTTPException(500, f"Không tạo lại được giọng: {str(e)[:300]}")
    finally:
        for tp in tmp_files:
            if os.path.exists(tp):
                try:
                    os.remove(tp)
                except OSError:
                    pass
        MUSIC_LOCK.release()


@app.delete("/api/projects/{pid}")
def delete_project(pid: str):
    """Xoá một video (chặn nếu đang dựng hoặc đang đăng) và dọn thư mục data/projects/{pid}/."""
    if not pid or os.path.basename(pid) != pid or pid in (".", ".."):
        raise HTTPException(400, "Mã video không hợp lệ")
    r = get_project_or_404(pid)
    con = db()
    busy = con.execute("SELECT id FROM jobs WHERE project_id=? AND status='running'", (pid,)).fetchone()
    if busy:
        con.close()
        raise HTTPException(409, "Video đang được dựng — dừng dựng trước khi xoá")
    pub = con.execute("SELECT platform FROM posts WHERE project_id=? AND status='publishing'", (pid,)).fetchone()
    if pub:
        con.close()
        raise HTTPException(409, "Video đang được đăng — đợi xong rồi xoá")
    jids = [row["id"] for row in con.execute("SELECT id FROM jobs WHERE project_id=?", (pid,)).fetchall()]
    for jid in jids:
        con.execute("DELETE FROM job_events WHERE job_id=?", (jid,))
    con.execute("DELETE FROM jobs WHERE project_id=?", (pid,))
    con.execute("DELETE FROM posts WHERE project_id=?", (pid,))
    con.execute("DELETE FROM projects WHERE id=?", (pid,))
    ep_id = r["episode_id"]
    sid = r["series_id"]
    if ep_id and sid:
        srow = con.execute("SELECT kind FROM series WHERE id=?", (sid,)).fetchone()
        if srow and srow["kind"] == "loose":
            other = con.execute("SELECT 1 FROM projects WHERE episode_id=?", (ep_id,)).fetchone()
            if not other:
                con.execute("DELETE FROM episodes WHERE id=?", (ep_id,))
    con.commit()
    con.close()
    projects_root = os.path.realpath(os.path.join(DATA, "projects"))
    target = os.path.realpath(os.path.join(projects_root, pid))
    if os.path.commonpath([projects_root, target]) == projects_root and target != projects_root and os.path.isdir(target):
        shutil.rmtree(target, ignore_errors=True)
    return {"ok": True, "id": pid}


# ---------------- ảnh bìa (render/cover.py) ----------------

def _cover_ctx(pid):
    """(thư mục video, file video, thời lượng từng cảnh, opts mặc định) của một video."""
    from render import cover as CV
    r = get_project_or_404(pid)
    pdir = os.path.join(DATA, "projects", pid)
    video = os.path.join(pdir, "video.mp4")
    try:
        with open(os.path.join(pdir, "qc.json"), encoding="utf-8") as f:
            durs = json.load(f).get("scene_durations") or []
    except (OSError, ValueError):
        durs = []
    con = db()
    s = con.execute("SELECT name, unit FROM series WHERE id=?", (r["series_id"],)).fetchone()
    con.close()
    tag = f"{s['name']} · {s['unit'] or 'Tập'} {r['day']}" if s and s["name"] else ""
    return pdir, video, durs, CV.default_opts(r["title"], tag, len(durs))


@app.get("/api/projects/{pid}/cover")
def get_cover(pid: str):
    from render import cover as CV
    pdir, video, durs, dflt = _cover_ctx(pid)
    out = CV.state(pdir, BASE, dflt, len(durs))
    out["has_video"] = os.path.exists(video)
    out["max_mb"] = CV.MAX_UPLOAD_MB
    return out


@app.put("/api/projects/{pid}/cover")
async def put_cover(pid: str, body: dict):
    """Vẽ lại 2 ảnh bìa (dọc 9:16 + ngang 16:9) theo chữ/cảnh admin chọn."""
    from render import cover as CV
    pdir, video, durs, dflt = _cover_ctx(pid)
    if not os.path.exists(video):
        raise HTTPException(400, "Video chưa dựng xong — tạo video trước rồi mới làm ảnh bìa")
    opts = CV.norm_opts({**dflt, **(body.get("opts") or {})}, len(durs))
    try:
        await run_in_threadpool(CV.make, pdir, video, durs, opts)
    except Exception as e:  # ffmpeg/PIL lỗi → nói rõ, ảnh cũ giữ nguyên
        raise HTTPException(500, f"Không tạo được ảnh bìa: {e}")
    return CV.state(pdir, BASE, dflt, len(durs))


@app.post("/api/projects/{pid}/cover/upload")
async def upload_cover(pid: str, request: Request, kind: str):
    """Thay ảnh bìa bằng ảnh tự làm (thân yêu cầu = nguyên file ảnh, ?kind=v|h)."""
    require_local(request)
    from render import cover as CV
    pdir, video, durs, dflt = _cover_ctx(pid)
    data = await request.body()
    try:
        await run_in_threadpool(CV.upload, pdir, kind, data)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return CV.state(pdir, BASE, dflt, len(durs))


def _user_photos_state(pid):
    """Ảnh người dùng tải lên cho từng cảnh (render/stickman/userphoto.py) + số cảnh hiện tại của video."""
    from render.stickman import userphoto as UPH
    r = get_project_or_404(pid)
    pdir = os.path.join(DATA, "projects", pid)
    try:
        n = len(json.loads(r["script_json"] or "[]"))
    except (ValueError, TypeError):
        n = 0
    if not n:
        con = db()
        n = project_format(con, r)["scenes"]
        con.close()
    rel = os.path.relpath(pdir, BASE)
    items = {k: [dict(x, url=f"/files/{rel}/{x['file']}") for x in v] for k, v in UPH.load(pdir).items()}
    return {"scenes": n, "items": items, "max_mb": UPH.MAX_MB, "max_per_scene": UPH.MAX_PER_SCENE}


@app.get("/api/projects/{pid}/user-photos")
def get_user_photos(pid: str):
    return _user_photos_state(pid)


@app.post("/api/projects/{pid}/user-photos")
async def upload_user_photo(pid: str, request: Request, scene: int, credit: str = "", label: str = ""):
    """Thêm ảnh của người dùng cho cảnh `scene` (thân yêu cầu = nguyên file ảnh). Dùng khi dựng lại video
    (kiểu Hoạt hình): cảnh đó thành cảnh ảnh thật với đúng các ảnh này."""
    require_local(request)
    from render.stickman import userphoto as UPH
    st = _user_photos_state(pid)
    if not 1 <= scene <= st["scenes"]:
        raise HTTPException(400, f"Video này có {st['scenes']} cảnh — chọn cảnh từ 1 tới {st['scenes']}")
    data = await request.body()
    try:
        await run_in_threadpool(UPH.add, os.path.join(DATA, "projects", pid), scene, data, credit, label)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return _user_photos_state(pid)


@app.delete("/api/projects/{pid}/user-photos/{scene}/{fid}")
def delete_user_photo(pid: str, scene: int, fid: str, request: Request):
    require_local(request)
    from render.stickman import userphoto as UPH
    get_project_or_404(pid)
    try:
        UPH.delete(os.path.join(DATA, "projects", pid), scene, fid)
    except KeyError:
        raise HTTPException(404, "Không thấy ảnh này")
    return _user_photos_state(pid)


def with_music_credit(pid, caption):
    """Nhạc CC BY và ảnh thật CC BY / BY-SA (v3.3) bắt buộc ghi nguồn: thêm các dòng ghi nguồn (từ qc.json của
    video) vào cuối caption."""
    try:
        with open(os.path.join(DATA, "projects", pid, "qc.json"), encoding="utf-8") as f:
            qc = json.load(f)
        cr = ((qc.get("music") or {}).get("credit") or "").strip()
        photos = [re.sub(r"\s*\(https?://[^)]*\)\s*$", "", x).strip() for x in (qc.get("photo_credits") or [])]
    except (OSError, ValueError, AttributeError, TypeError):
        cr, photos = "", []
    caption = caption or ""
    if cr and cr not in caption:
        caption = (caption.rstrip() + "\n\n" + cr).strip()
    if photos and "Nguồn ảnh:" not in caption:
        caption = (caption.rstrip() + "\n\nNguồn ảnh: " + "; ".join(photos)).strip()
    return caption


@app.post("/api/projects/{pid}/schedule")
def schedule(pid: str, body: dict):
    get_project_or_404(pid)
    when = body.get("scheduled_at", "19:30")
    platforms = body.get("platforms", ["facebook"])
    from render import auto as A
    con = db()
    r = con.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
    srow = con.execute("SELECT hashtags FROM series WHERE id=?", (r["series_id"],)).fetchone()
    caps = A.captions_for({"title": r["title"], "hook": r["hook"]}, srow["hashtags"] if srow else None)
    due = next_due(when)
    for pf in platforms:
        old = con.execute("SELECT status FROM posts WHERE project_id=? AND platform=?", (pid, pf)).fetchone()
        if old and old["status"] in ("posted", "publishing"):
            continue  # đã đăng / đang đăng thì không hẹn lại
        con.execute("INSERT OR REPLACE INTO posts(project_id,platform,caption,status,due_at)"
                    " VALUES(?,?,?,?,?)", (pid, pf, with_music_credit(pid, caps.get(pf, caps["facebook"])),
                                           "scheduled", due))
    con.execute("UPDATE projects SET scheduled_at=?, status='scheduled' WHERE id=?",
                (when, pid))
    con.commit()
    con.close()
    auto = get_setting("auto_publish") == "1"
    return {"ok": True, "scheduled_at": when, "due_at": due, "platforms": platforms,
            "note": (f"Tool sẽ tự đăng lúc {due} qua Chrome DevTools MCP (giữ server chạy)." if auto else
                     "Đã hẹn trong tool. Bật \"Tự đăng đúng giờ\" trong Cài đặt để tool tự đăng, "
                     "hoặc bấm Đăng ngay.")}


@app.get("/api/projects/{pid}/posts")
def get_posts(pid: str):
    con = db()
    rows = con.execute("SELECT * FROM posts WHERE project_id=?", (pid,)).fetchall()
    con.close()
    return [dict(r) for r in rows]


@app.post("/api/projects/{pid}/posts")
def mark_post(pid: str, body: dict):
    """Đánh dấu đã đăng thủ công (v0.1 chưa đăng tự động)."""
    get_project_or_404(pid)
    con = db()
    con.execute("INSERT OR REPLACE INTO posts(project_id,platform,caption,status,posted_at)"
                " VALUES(?,?,?,?,?)",
                (pid, body["platform"], body.get("caption", ""), body.get("status", "posted"),
                 time.strftime("%Y-%m-%d %H:%M")))
    con.commit()
    con.close()
    return {"ok": True}


# ---------------- Đăng bài tự động (Chrome DevTools MCP) ----------------

PUBLISH_LOCK = threading.Lock()   # chỉ một Chrome đăng bài → đăng lần lượt từng nền tảng


def get_setting(key, default=""):
    con = db()
    r = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    con.close()
    return r["value"] if r else default


def next_due(hhmm):
    """'19:30' → 'YYYY-MM-DD 19:30' của lần tới (hôm nay nếu chưa qua giờ, không thì ngày mai)."""
    try:
        h, m = [int(x) for x in str(hhmm).split(":")[:2]]
        assert 0 <= h < 24 and 0 <= m < 60
    except Exception:
        raise HTTPException(400, "Giờ đăng phải dạng HH:MM")
    t = time.localtime()
    cand = time.mktime((t.tm_year, t.tm_mon, t.tm_mday, h, m, 0, 0, 0, -1))
    if cand <= time.time():
        cand += 86400
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(cand))


def _post_set(pid, platform, **kw):
    kw["updated_at"] = time.strftime("%Y-%m-%d %H:%M")
    con = db()
    con.execute(f"UPDATE posts SET {', '.join(k + '=?' for k in kw)} WHERE project_id=? AND platform=?",
                (*kw.values(), pid, platform))
    con.commit()
    con.close()


def claim_post(pid, platform, caption=None, force=False):
    """Giành quyền đăng (nguyên tử): chặn đăng trùng. Trả True nếu giành được."""
    from render import auto as A
    con = db()
    r = con.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
    if not r:
        con.close()
        return False
    con.execute("INSERT OR IGNORE INTO posts(project_id,platform,caption,status) VALUES(?,?,?,?)",
                (pid, platform, "", "draft"))
    blocked = ("publishing",) if force else ("publishing", "posted")
    cur = con.execute(
        f"UPDATE posts SET status='publishing', owner=?, error=NULL, post_url=NULL, message='Chờ tới lượt…',"
        f" updated_at=? WHERE project_id=? AND platform=? AND status NOT IN ({','.join('?' * len(blocked))})",
        (SERVER_OWNER, time.strftime("%Y-%m-%d %H:%M"), pid, platform, *blocked))
    ok = cur.rowcount == 1
    if ok:
        row = con.execute("SELECT caption FROM posts WHERE project_id=? AND platform=?", (pid, platform)).fetchone()
        cap = (caption or "").strip() or (row["caption"] if row else "")
        if not cap:
            srow = con.execute("SELECT hashtags FROM series WHERE id=?", (r["series_id"],)).fetchone()
            caps = A.captions_for({"title": r["title"], "hook": r["hook"]}, srow["hashtags"] if srow else None)
            cap = caps.get(platform, caps["facebook"])
        cap = with_music_credit(pid, cap)
        con.execute("UPDATE posts SET caption=? WHERE project_id=? AND platform=?", (cap, pid, platform))
    con.commit()
    con.close()
    return ok


def run_publish(pid, platforms):
    """Đăng lần lượt lên các nền tảng (đã claim). Chạy trong thread nền."""
    from render import publish as PB
    for pf in platforms:
        with PUBLISH_LOCK:
            con = db()
            p = con.execute("SELECT title, video_path FROM projects WHERE id=?", (pid,)).fetchone()
            po = con.execute("SELECT caption FROM posts WHERE project_id=? AND platform=?", (pid, pf)).fetchone()
            con.close()
            try:
                video = os.path.join(BASE, p["video_path"] or "")
                if not p["video_path"] or not os.path.isfile(video):
                    raise PB.PublishError("Video chưa dựng xong — chưa có file để đăng.")
                _post_set(pid, pf, message="Bắt đầu…")
                out = PB.publish(pf, video, p["title"], po["caption"],
                                 on_progress=lambda m, _pf=pf: _post_set(pid, _pf, message=str(m)[:160]))
                _post_set(pid, pf, status="posted", posted_at=time.strftime("%Y-%m-%d %H:%M"),
                          post_url=out.get("post_url") or None, message=str(out.get("message") or "")[:200],
                          error=None)
            except PB.PublishError as e:
                _post_set(pid, pf, status="need_login" if getattr(e, "need_login", False) else "failed",
                          error=str(e)[:500])
            except Exception as e:  # đừng để thread chết im lặng
                _post_set(pid, pf, status="failed", error=f"Lỗi không rõ: {e}"[:500])


def start_publish(pid, platforms, caption=None, force=False):
    from render import publish as PB
    todo = [pf for pf in platforms if pf in PB.PLATFORMS and claim_post(pid, pf, caption, force)]
    if todo:
        threading.Thread(target=run_publish, args=(pid, todo), daemon=True).start()
    return todo


def publish_scheduler():
    """Mỗi 30 giây: bài 'scheduled' đã tới giờ → đăng (chỉ khi bật 'Tự đăng đúng giờ')."""
    while True:
        time.sleep(30)
        try:
            if get_setting("auto_publish") != "1":
                continue
            now = time.strftime("%Y-%m-%d %H:%M")
            con = db()
            due = con.execute("SELECT project_id, platform FROM posts WHERE status='scheduled'"
                              " AND due_at IS NOT NULL AND due_at<=? ORDER BY due_at", (now,)).fetchall()
            con.close()
            by = {}
            for r in due:
                by.setdefault(r["project_id"], []).append(r["platform"])
            for pid, pfs in by.items():
                start_publish(pid, pfs)
        except Exception:
            pass


@app.post("/api/projects/{pid}/publish")
def publish_now(pid: str, body: dict, request: Request):
    """Đăng NGAY lên các nền tảng đã chọn. Chạy trên Chrome riêng của tool (cần đăng nhập sẵn)."""
    require_local(request)
    from render import gateway as GW
    ks = GW.kill_switch_state(DATA)
    if ks["enabled"]:
        GW.append_trace_event(DATA, event="publish", status="blocked", project_id=pid,
                              step="kill_switch", error_kind="kill_switch", detail=ks["reason"] or ks["source"])
        raise HTTPException(503, f"Kill switch đang bật — tạm dừng đăng bài ({ks['reason'] or ks['source']})")
    r = get_project_or_404(pid)
    if not r["video_path"] or not os.path.isfile(os.path.join(BASE, r["video_path"])):
        raise HTTPException(400, "Video chưa dựng xong.")
    from render import publish as PB
    pfs = [p for p in (body.get("platforms") or []) if p in PB.PLATFORMS]
    if not pfs:
        raise HTTPException(400, "Chọn ít nhất một nền tảng (facebook, youtube, tiktok).")
    started = start_publish(pid, pfs, body.get("caption"), bool(body.get("force")))
    if not started:
        raise HTTPException(409, "Các nền tảng này đang đăng hoặc đã đăng rồi (muốn đăng lại thì gửi force).")
    return {"ok": True, "started": started}


@app.post("/api/publish/open")
def publish_open(body: dict, request: Request):
    """Mở Chrome đăng bài tại trang đăng nhập của nền tảng để Hoang đăng nhập một lần."""
    require_local(request)
    from render import publish as PB
    try:
        pf = PB.open_login(str(body.get("platform") or ""))
    except PB.PublishError as e:
        raise HTTPException(503, str(e))
    return {"ok": True, "platform": pf["name"], "profile": "data/publish_chrome"}


@app.get("/api/publish/platforms")
def publish_platforms():
    from render import publish as PB
    return [{"id": k, "name": v["name"]} for k, v in PB.PLATFORMS.items()]


AI_FRAME_W = 540  # ảnh gửi cho trợ lý AI: nhỏ cho nhanh, vẫn đọc được tiêu đề trên hình


def ai_frames(pid, video, durations):
    """2 khung hình mỗi cảnh (giữa cảnh, gần cuối cảnh — lúc hình đã vẽ gần xong) để trợ lý AI xem.
    Cache trong frames/ai/, làm lại khi file video đổi. Trả [(nhãn, đường dẫn)]; lỗi ffmpeg → []."""
    adir = os.path.join(DATA, "projects", pid, "frames", "ai")
    stamp = str(int(os.path.getmtime(video)))
    mark = os.path.join(adir, "stamp.txt")
    plan, t0 = [], 0.0
    # Nhiều cảnh → 1 ảnh/cảnh (gần cuối) cho đỡ nặng; ≤ 8 cảnh → 2 ảnh/cảnh
    picks = (("giữa", 0.5, "mid"), ("gần cuối", 0.85, "end")) if len(durations) <= 8 else (("gần cuối", 0.85, "end"),)
    for i, d in enumerate(durations):
        for tag, frac, name in picks:
            plan.append((f"Ảnh cảnh {i + 1} — {tag} cảnh (giây {t0 + d * frac:.1f})",
                         t0 + d * frac, os.path.join(adir, f"s{i + 1}_{name}.jpg")))
        t0 += d
    fresh = os.path.exists(mark) and open(mark).read().strip() == stamp
    if fresh and all(os.path.exists(p) for _, _, p in plan):
        return [(label, path) for label, _, path in plan]
    os.makedirs(adir, exist_ok=True)
    try:
        for _, t, path in plan:
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", video,
                            "-frames:v", "1", "-vf", f"scale={AI_FRAME_W}:-2", "-q:v", "4", path],
                           check=True, timeout=30)
    except (subprocess.SubprocessError, OSError):
        return []
    with open(mark, "w") as f:
        f.write(stamp)
    return [(label, path) for label, _, path in plan if os.path.exists(path)]


def chat_project(pid, with_images=True):
    """Video đang mở → kịch bản + khung hình cho trợ lý AI. Không có/không đọc được → None."""
    con = db()
    r = con.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
    con.close()
    if not r:
        return None
    scenes = json.loads(r["script_json"] or "[]")
    if not scenes:
        return None
    pdir = os.path.join(DATA, "projects", pid)
    qc = {}
    try:
        qc = json.load(open(os.path.join(pdir, "qc.json")))
    except (OSError, ValueError):
        pass
    durs = qc.get("scene_durations") or []
    t0, out_scenes = 0.0, []
    for i, sc in enumerate(scenes):
        d = durs[i] if i < len(durs) else 0
        out_scenes.append({"text": sc.get("text", ""), "caption": sc.get("caption", ""),
                           "visual": sc.get("visual", ""), "start": t0, "end": t0 + d if d else 0})
        t0 += d
    video = os.path.join(BASE, r["video_path"]) if r["video_path"] else ""
    images = []
    if with_images and video and os.path.exists(video) and len(durs) == len(scenes):
        images = ai_frames(pid, video, durs)
    renderer = qc.get("renderer") or ("museai" if r["voice_status"] == "museai" else "local")
    from render import auto as A
    con = db()
    fmt = project_format(con, r)
    srow = con.execute("SELECT * FROM series WHERE id=?", (r["series_id"],)).fetchone() if r["series_id"] else None
    con.close()
    wc = A.word_count(scenes)
    return {"id": pid, "title": r["title"], "scenes": out_scenes, "images": images,
            "renderer_label": {"museai": "MuseAI", "stickman": "bộ dựng Người que (Claude vẽ SVG)"}.get(renderer, "máy vẽ tại máy"),
            "format_label": A.format_label(fmt) + (" (riêng video này)" if r["format_json"] else " (theo series)"),
            "word_count": wc, "est_seconds": A.est_seconds(wc), "duration_s": r["duration_s"],
            "series_label": f"{srow['name']} — mặc định {A.format_label(series_format(srow))}" if srow else ""}


def chat_series(sid):
    con = db()
    r = con.execute("SELECT * FROM series WHERE id=?", (sid,)).fetchone() if sid else None
    con.close()
    return {"id": r["id"], "name": r["name"]} if r else None


def _chat_titles():
    con = db()
    rows = con.execute("SELECT s.name, s.kind, e.title FROM episodes e JOIN series s "
                       "ON s.id=e.series_id ORDER BY s.position, e.n").fetchall()
    con.close()
    planned = [f"{r['name']}: {r['title']}" for r in rows if r["kind"] != "loose"]
    loose = [r["title"] for r in rows if r["kind"] == "loose"]
    return planned, loose


@app.post("/api/ideas/chat")
def ideas_chat(body: dict):
    """Bản cũ (đồng bộ, không lưu) — giữ cho tương thích. Giao diện dùng /api/chats."""
    from render import ideas_chat as IC
    body = body or {}
    planned, loose = _chat_titles()
    project = None
    if body.get("project_id"):
        project = chat_project(str(body["project_id"]), with_images=body.get("see_frames", True) is not False)
    try:
        return IC.chat(body.get("messages"), planned, loose,
                       context=body.get("context"), project=project)
    except IC.ChatError as e:
        raise HTTPException(e.status, str(e))


# ---------------- Trợ lý AI: hội thoại lưu trong DB, trả lời chạy nền ----------------
# Trình duyệt chỉ gửi tin rồi hỏi lại kết quả → reload/đóng tab giữa chừng không mất câu trả lời.

def chat_msg_dict(r):
    return {"id": r["id"], "role": r["role"], "content": r["content"] or "",
            "status": r["status"], "error": r["error"],
            "proposals": json.loads(r["proposals_json"] or "[]"),
            "visual_fixes": json.loads(r["visual_fixes_json"] or "[]"),
            "project_id": r["project_id"], "saw_images": r["saw_images"] or 0,
            "fixes_applied": bool(r["fixes_applied"]), "created_at": r["created_at"],
            "script_update": json.loads(r["script_update_json"] or "null"),
            "series_format": json.loads(r["series_format_json"] or "null"),
            "script_applied": bool(r["script_applied"]),
            "series_format_applied": bool(r["series_format_applied"]),
            "mode": r["mode"] or "chat", "agent": json.loads(r["agent_json"] or "null"),
            "updated_at": r["updated_at"]}


def chat_or_404(con, cid):
    r = con.execute("SELECT * FROM chats WHERE id=?", (cid,)).fetchone()
    if not r:
        raise HTTPException(404, "Không tìm thấy cuộc trò chuyện")
    return r


def chat_full(con, cid):
    c = dict(chat_or_404(con, cid))
    c.pop("agent_session", None)
    c["messages"] = [chat_msg_dict(r) for r in con.execute(
        "SELECT * FROM chat_messages WHERE chat_id=? ORDER BY id", (cid,)).fetchall()]
    for m in c["messages"]:
        if m["mode"] == "agent":  # nhật ký từng bước (đọc/sửa file, chạy lệnh) — 80 bước gần nhất
            m["events"] = [dict(e) for e in con.execute(
                "SELECT t, kind, text FROM (SELECT * FROM agent_events WHERE message_id=? ORDER BY id DESC"
                " LIMIT 80) ORDER BY t", (m["id"],)).fetchall()]
    c["pending"] = any(m["status"] == "pending" for m in c["messages"])
    return c


def run_chat_turn(cid, mid):
    """Thread nền: gọi Claude cho lượt `mid` (hàng assistant đang pending), ghi kết quả vào DB."""
    from render import ideas_chat as IC
    con = db()
    req = json.loads(con.execute("SELECT request_json FROM chat_messages WHERE id=?", (mid,))
                     .fetchone()["request_json"] or "{}")
    hist = []
    for r in con.execute("SELECT * FROM chat_messages WHERE chat_id=? AND id<? AND status='done'"
                         " ORDER BY id", (cid, mid)).fetchall():
        m = chat_msg_dict(r)
        content = m["content"]
        if m["visual_fixes"]:
            content += "\n[Đã đề xuất hình mới] " + " | ".join(
                f"Cảnh {f['scene']}: {f['visual']}" for f in m["visual_fixes"])
        if m["script_update"]:
            su = m["script_update"]
            content += (f"\n[Đã đề xuất kịch bản mới {su.get('format_label', '')}"
                        f"{' — người dùng ĐÃ áp dụng' if m['script_applied'] else ' — chưa áp dụng'}] "
                        + " | ".join(f"Cảnh {i}: {x['text']}" for i, x in enumerate(su.get("scenes") or [], 1)))[:1900]
        if m["series_format"]:
            content += (f"\n[Đã đề xuất định dạng series: {m['series_format'].get('format_label', '')}"
                        f"{' — đã áp dụng' if m['series_format_applied'] else ''}]")
        hist.append({"role": m["role"], "content": content, "proposals": m["proposals"]})
    con.close()
    try:
        planned, loose = _chat_titles()
        project = None
        if req.get("project_id"):
            project = chat_project(str(req["project_id"]), with_images=req.get("see_frames", True) is not False)
        out = IC.chat(hist, planned, loose, context=req.get("context"), project=project,
                      series=chat_series(req.get("series_id")), model=req.get("model"),
                      provider=req.get("provider"))
        dump = lambda v: json.dumps(v, ensure_ascii=False) if v else None  # noqa: E731
        fields = ("done", None, out["reply"], json.dumps(out["proposals"], ensure_ascii=False),
                  json.dumps(out["visual_fixes"], ensure_ascii=False), out.get("project_id"),
                  out.get("saw_images") or 0, dump(out.get("script_update")), dump(out.get("series_format")))
    except IC.ChatError as e:
        fields = ("error", str(e), "", "[]", "[]", None, 0, None, None)
    except Exception as e:  # noqa: BLE001 — lỗi gì cũng phải ghi ra, không để pending mãi
        fields = ("error", f"Lỗi không lường trước: {e}", "", "[]", "[]", None, 0, None, None)
    con = db()
    now = time.time()
    con.execute("UPDATE chat_messages SET status=?, error=?, content=?, proposals_json=?,"
                " visual_fixes_json=?, project_id=?, saw_images=?, script_update_json=?,"
                " series_format_json=?, updated_at=? WHERE id=?",
                (*fields, now, mid))
    con.execute("UPDATE chats SET updated_at=? WHERE id=?", (now, cid))
    con.commit()
    con.close()


def start_chat_turn(con, cid, req):
    now = time.time()
    cur = con.execute("INSERT INTO chat_messages(chat_id,role,content,status,request_json,"
                      "created_at,updated_at,mode,owner) VALUES(?,?,?,?,?,?,?,?,?)",
                      (cid, "assistant", "", "pending", json.dumps(req, ensure_ascii=False), now, now,
                       "chat", SERVER_OWNER))
    mid = cur.lastrowid
    con.execute("UPDATE chats SET updated_at=? WHERE id=?", (now, cid))
    con.commit()
    threading.Thread(target=run_chat_turn, args=(cid, mid), daemon=True).start()
    return mid


@app.get("/api/chats")
def list_chats(limit: int = 50):
    con = db()
    rows = con.execute(
        "SELECT c.*, (SELECT COUNT(*) FROM chat_messages m WHERE m.chat_id=c.id AND m.role='user') AS n,"
        " (SELECT COUNT(*) FROM chat_messages m WHERE m.chat_id=c.id AND m.status='pending') AS pending"
        " FROM chats c ORDER BY c.updated_at DESC LIMIT ?", (max(1, min(200, limit)),)).fetchall()
    con.close()
    return [{"id": r["id"], "title": r["title"], "context_label": r["context_label"],
             "updated_at": r["updated_at"], "created_at": r["created_at"],
             "turns": r["n"], "pending": bool(r["pending"])} for r in rows]


@app.post("/api/chats")
def create_chat(body: dict = None):
    """Tạo cuộc trò chuyện mới. `messages` (tuỳ chọn): nhập lại lịch sử cũ từ localStorage."""
    body = body or {}
    cid = "c" + uuid.uuid4().hex[:10]
    now = time.time()
    con = db()
    msgs = [m for m in (body.get("messages") or []) if isinstance(m, dict)
            and m.get("role") in ("user", "assistant") and str(m.get("content") or "").strip()][-80:]
    first = next((str(m["content"]).strip() for m in msgs if m["role"] == "user"), "")
    con.execute("INSERT INTO chats(id,title,context_label,created_at,updated_at) VALUES(?,?,?,?,?)",
                (cid, first[:80] or "Trò chuyện mới", str(body.get("context_label") or "")[:200], now, now))
    for i, m in enumerate(msgs):
        con.execute("INSERT INTO chat_messages(chat_id,role,content,status,proposals_json,"
                    "visual_fixes_json,project_id,saw_images,fixes_applied,created_at,updated_at)"
                    " VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    (cid, m["role"], str(m["content"])[:4000], "done",
                     json.dumps(m.get("proposals") or [], ensure_ascii=False),
                     json.dumps(m.get("visual_fixes") or [], ensure_ascii=False),
                     m.get("project_id"), int(m.get("saw_images") or 0),
                     1 if m.get("fixesApplied") else 0, now + i * 0.001, now))
    con.commit()
    out = chat_full(con, cid)
    con.close()
    return out


@app.get("/api/chats/{cid}")
def get_chat(cid: str):
    con = db()
    out = chat_full(con, cid)
    con.close()
    return out


@app.delete("/api/chats/{cid}")
def delete_chat(cid: str):
    con = db()
    chat_or_404(con, cid)
    if con.execute("SELECT 1 FROM chat_messages WHERE chat_id=? AND status='pending'", (cid,)).fetchone():
        con.close()
        raise HTTPException(409, "AI đang trả lời trong cuộc này — đợi xong rồi xoá")
    con.execute("DELETE FROM chat_messages WHERE chat_id=?", (cid,))
    con.execute("DELETE FROM chats WHERE id=?", (cid,))
    con.commit()
    con.close()
    return {"ok": True}


def is_local(request: Request):
    host = (request.client.host if request.client else "") or ""
    return host in ("127.0.0.1", "::1", "localhost") and request.headers.get("x-xuong-agent") == "1"


def require_local(request: Request):
    """Chế độ Toàn quyền = chạy lệnh trên máy. Server mở cho cả Wi-Fi (0.0.0.0) nên chỉ nhận yêu cầu
    từ CHÍNH máy này, kèm header riêng (trang web lạ không gửi được header này mà không bị CORS chặn)."""
    host = (request.client.host if request.client else "") or ""
    if host not in ("127.0.0.1", "::1", "localhost") or request.headers.get("x-xuong-agent") != "1":
        raise HTTPException(403, "Chế độ Toàn quyền chỉ dùng được trên chính máy chạy app "
                                 "(mở http://localhost:<cổng>), không dùng được từ điện thoại hay máy khác.")


CHAT_MODELS = ("sonnet", "opus", "haiku")  # bí danh model của Claude CLI cho trợ lý AI


def start_agent_turn(con, cid, req, mid=None):
    """Tạo (hoặc dùng lại khi Thử lại) hàng assistant mode='agent' và chạy render/agent_runner.py
    ở tiến trình riêng — sống qua lần khởi động lại server."""
    now = time.time()
    if mid is None:
        cur = con.execute("INSERT INTO chat_messages(chat_id,role,content,status,request_json,created_at,"
                          "updated_at,mode) VALUES(?,?,?,?,?,?,?,?)",
                          (cid, "assistant", "", "pending", json.dumps(req, ensure_ascii=False), now, now, "agent"))
        mid = cur.lastrowid
    con.execute("UPDATE chats SET updated_at=? WHERE id=?", (now, cid))
    con.commit()
    logd = os.path.join(DATA, "upgrades")
    os.makedirs(logd, exist_ok=True)
    log = open(os.path.join(logd, f"agent-{mid}.log"), "a")
    env = dict(os.environ, VIDEO_TOOL_DATA_DIR=DATA)
    from render import proc_ctl
    proc = subprocess.Popen([sys.executable, "-m", "render.agent_runner", "--message", str(mid)],
                            cwd=BASE, env=env, stdout=log, stderr=log, stdin=subprocess.DEVNULL,
                            **proc_ctl.spawn_kwargs())
    con.execute("UPDATE chat_messages SET owner=? WHERE id=?", (f"agent:{proc.pid}", mid))
    con.commit()
    return mid


@app.post("/api/chats/{cid}/messages")
def send_chat_message(cid: str, body: dict, request: Request):
    """Gửi 1 tin: lưu tin của người dùng + 1 hàng trả lời 'pending', AI chạy nền.
    Body: {content, context, context_label, project_id, see_frames}."""
    body = body or {}
    # Mặc định Toàn quyền (agent). Mở từ máy khác (điện thoại cùng Wi-Fi) thì không được chạy lệnh
    # trên Mac → tự rơi về trả lời thường, không sửa gì.
    agent = body.get("mode", "agent") != "chat" and is_local(request)
    text = str(body.get("content") or "").strip()[:(60000 if agent else 8000)]
    if not text:
        raise HTTPException(400, "Tin nhắn trống")
    con = db()
    c = chat_or_404(con, cid)
    if con.execute("SELECT 1 FROM chat_messages WHERE chat_id=? AND status='pending'", (cid,)).fetchone():
        con.close()
        raise HTTPException(409, "AI vẫn đang trả lời câu trước — đợi chút nhé")
    # Lượt trước lỗi: bỏ hàng lỗi đó, tin mới thay thế (không để 2 câu hỏi liền nhau không trả lời)
    last = con.execute("SELECT * FROM chat_messages WHERE chat_id=? ORDER BY id DESC LIMIT 2", (cid,)).fetchall()
    if last and last[0]["role"] == "assistant" and last[0]["status"] == "error":
        con.execute("DELETE FROM chat_messages WHERE id=?", (last[0]["id"],))
        if len(last) > 1 and last[1]["role"] == "user":
            con.execute("DELETE FROM chat_messages WHERE id=?", (last[1]["id"],))
    now = time.time()
    con.execute("INSERT INTO chat_messages(chat_id,role,content,status,created_at,updated_at)"
                " VALUES(?,?,?,?,?,?)", (cid, "user", text, "done", now, now))
    if c["title"] in (None, "", "Trò chuyện mới"):
        con.execute("UPDATE chats SET title=? WHERE id=?", (text[:80], cid))
    if body.get("context_label"):
        con.execute("UPDATE chats SET context_label=? WHERE id=?", (str(body["context_label"])[:200], cid))
    req = {"context": str(body.get("context") or "")[:3000], "project_id": body.get("project_id"),
           "series_id": body.get("series_id"), "episode_id": body.get("episode_id"),
           "see_frames": body.get("see_frames", True) is not False}
    # Provider & Model người dùng chọn trong khung Hỏi AI ("" = theo cài đặt chung)
    from render import ai_provider as AP
    prov = str(body.get("provider") or "").strip()
    if prov in AP.PROVIDERS:
        req["provider"] = prov
    raw_model = str(body.get("model") or "").strip()
    eff_prov = prov or AP.default_provider_from_db()
    if raw_model and ((eff_prov == "claude" and raw_model in CHAT_MODELS)
                      or (eff_prov == "agy" and AP.valid_model(raw_model))):
        req["model"] = raw_model
    if agent:
        req.update(content=text, port=request.url.port or int(os.environ.get("PORT", "8001")))
        mid = start_agent_turn(con, cid, req)
    else:
        mid = start_chat_turn(con, cid, req)
    out = chat_full(con, cid)
    con.close()
    return dict(out, pending_id=mid)


@app.post("/api/chats/{cid}/retry")
def retry_chat(cid: str, request: Request):
    """Lượt cuối bị lỗi → chạy lại đúng câu hỏi đó (giữ ngữ cảnh đã gửi lúc đầu)."""
    con = db()
    chat_or_404(con, cid)
    last = con.execute("SELECT * FROM chat_messages WHERE chat_id=? ORDER BY id DESC LIMIT 1", (cid,)).fetchone()
    if not last or last["role"] != "assistant" or last["status"] != "error":
        con.close()
        raise HTTPException(409, "Không có lượt lỗi nào để thử lại")
    now = time.time()
    if last["mode"] == "agent":
        require_local(request)
    con.execute("UPDATE chat_messages SET status='pending', error=NULL, updated_at=?, owner=? WHERE id=?",
                (now, SERVER_OWNER, last["id"]))
    con.commit()
    if last["mode"] == "agent":
        con.execute("DELETE FROM agent_events WHERE message_id=?", (last["id"],))
        start_agent_turn(con, cid, json.loads(last["request_json"] or "{}"), mid=last["id"])
    else:
        threading.Thread(target=run_chat_turn, args=(cid, last["id"]), daemon=True).start()
    out = chat_full(con, cid)
    con.close()
    return out


@app.post("/api/chats/{cid}/messages/{mid}/stop")
def stop_agent(cid: str, mid: int, request: Request):
    """Dừng agent đang chạy (giết cả nhóm tiến trình claude). Bản chụp mã nguồn vẫn còn để hoàn tác."""
    require_local(request)
    con = db()
    r = con.execute("SELECT * FROM chat_messages WHERE id=? AND chat_id=?", (mid, cid)).fetchone()
    if not r or r["mode"] != "agent" or r["status"] != "pending":
        con.close()
        raise HTTPException(409, "Không có agent nào đang chạy ở tin này")
    info = json.loads(r["agent_json"] or "{}")
    con.execute("UPDATE chat_messages SET agent_json=? WHERE id=?",
                (json.dumps(dict(info, stop_requested=True), ensure_ascii=False), mid))
    con.execute("INSERT INTO agent_events(message_id,t,kind,text) VALUES(?,?,?,?)",
                (mid, time.time(), "info", "Bạn đã bấm Dừng"))
    con.commit()
    con.close()
    from render import proc_ctl
    killed = False
    for pid in (info.get("claude_pid"),):
        if pid and pid_alive(pid):
            proc_ctl.kill_tree(int(pid), force=False)
            killed = True
    if not killed:  # chưa kịp mở claude → dừng luôn bộ chạy
        owner = str(r["owner"] or "")
        if owner.startswith("agent:") and pid_alive(owner.split(":")[1]):
            proc_ctl.kill_tree(int(owner.split(":")[1]), force=False)
        con = db()
        con.execute("UPDATE chat_messages SET status='error', error='Agent dừng giữa chừng (bạn đã bấm Dừng).'"
                    " WHERE id=? AND status='pending'", (mid,))
        con.commit()
        con.close()
    return {"ok": True}


@app.post("/api/chats/{cid}/messages/{mid}/rollback")
def rollback_agent(cid: str, mid: int, request: Request):
    """Hoàn tác mã nguồn về lúc trước lượt agent này (không đụng data/)."""
    require_local(request)
    from render import agent_runner as AR
    con = db()
    r = con.execute("SELECT * FROM chat_messages WHERE id=? AND chat_id=?", (mid, cid)).fetchone()
    info = json.loads((r["agent_json"] if r else None) or "{}")
    if not r or r["mode"] != "agent" or not info.get("run_id"):
        con.close()
        raise HTTPException(404, "Lượt này không có bản chụp để hoàn tác")
    if con.execute("SELECT 1 FROM chat_messages WHERE mode='agent' AND status='pending'").fetchone():
        con.close()
        raise HTTPException(409, "Có agent đang chạy — dừng hoặc đợi xong rồi hoàn tác")
    try:
        d = info.get("diff") or {}
        diff = AR.rollback(info["run_id"], only=d.get("changed", []) + d.get("added", []) + d.get("deleted", []))
    except (OSError, ValueError) as e:
        con.close()
        raise HTTPException(500, f"Không hoàn tác được: {e}")
    info.update(rolled_back=True, rolled_back_at=time.time())
    con.execute("UPDATE chat_messages SET agent_json=? WHERE id=?", (json.dumps(info, ensure_ascii=False), mid))
    con.commit()
    con.close()
    touched = diff["changed"] + diff["added"] + diff["deleted"]
    return {"ok": True, "restored": touched, "needs_restart": any(f.endswith(".py") for f in touched)}


@app.post("/api/system/restart")
def system_restart(request: Request, body: dict = None):
    """Khởi động lại server tại chỗ (cùng cửa sổ Terminal, cùng cổng) để chạy mã mới.
    Không làm khi đang dựng video (job chạy trong server sẽ mất) trừ khi force=true.
    Agent Toàn quyền chạy tiến trình riêng nên không bị ảnh hưởng."""
    require_local(request)
    con = db()
    running = [r["project_id"] for r in con.execute("SELECT project_id FROM jobs WHERE status='running'").fetchall()]
    chats = con.execute("SELECT COUNT(*) FROM chat_messages WHERE status='pending' AND mode='chat'").fetchone()[0]
    con.close()
    if (running or chats) and not (body or {}).get("force"):
        what = (f"đang dựng {', '.join(running)}" if running else "") + \
               (" và " if running and chats else "") + ("AI đang trả lời một câu" if chats else "")
        raise HTTPException(409, f"Chưa khởi động lại được: {what}. Đợi xong rồi bấm lại.")
    # Kiểm tra cú pháp trước — mã mới lỗi thì không tự sập server
    bad = []
    for root in ("backend", "render"):
        for dp, dns, fns in os.walk(os.path.join(BASE, root)):
            dns[:] = [d for d in dns if d != "__pycache__"]
            for fn in fns:
                if fn.endswith(".py"):
                    path = os.path.join(dp, fn)
                    try:
                        compile(open(path, encoding="utf-8").read(), path, "exec")
                    except (SyntaxError, UnicodeDecodeError) as e:
                        bad.append(f"{os.path.relpath(path, BASE)}: {e}")
    if bad:
        raise HTTPException(409, "Mã mới có lỗi cú pháp nên chưa khởi động lại (server cũ vẫn chạy): "
                                 + "; ".join(bad)[:500] + " — nhờ AI sửa tiếp hoặc bấm Hoàn tác.")

    def later():
        time.sleep(0.8)
        if "--reload" in sys.argv:  # chế độ dev: chạm file để uvicorn tự nạp lại
            os.utime(os.path.join(BASE, "backend", "app.py"))
            return
        os.execv(sys.executable, [sys.executable] + sys.argv)
    threading.Thread(target=later, daemon=True).start()
    return {"ok": True, "server": SERVER_OWNER}


@app.patch("/api/chats/{cid}/messages/{mid}")
def mark_chat_message(cid: str, mid: int, body: dict):
    """Ghi trạng thái nút trên thẻ đề xuất: {used_proposal: i} hoặc {fixes_applied: true}."""
    con = db()
    r = con.execute("SELECT * FROM chat_messages WHERE id=? AND chat_id=?", (mid, cid)).fetchone()
    if not r:
        con.close()
        raise HTTPException(404, "Không tìm thấy tin nhắn")
    body = body or {}
    if "used_proposal" in body:
        # Chỉ 1 đề xuất "đang dùng" trong cả cuộc
        for row in con.execute("SELECT id, proposals_json FROM chat_messages WHERE chat_id=?", (cid,)).fetchall():
            props = json.loads(row["proposals_json"] or "[]")
            for i, p in enumerate(props):
                p["used"] = (row["id"] == mid and i == body["used_proposal"])
            con.execute("UPDATE chat_messages SET proposals_json=? WHERE id=?",
                        (json.dumps(props, ensure_ascii=False), row["id"]))
    for k in ("fixes_applied", "script_applied", "series_format_applied"):
        if body.get(k):
            con.execute(f"UPDATE chat_messages SET {k}=1 WHERE id=?", (mid,))
    con.commit()
    con.close()
    return {"ok": True}


@app.put("/api/projects/{pid}/visuals")
def put_visuals(pid: str, body: dict):
    """Lưu mô tả hình vẽ mới cho các cảnh (từ trợ lý AI) vào kịch bản: {visuals:[{scene, visual}]}.
    Lần dựng sau, brief MuseAI dùng đúng mô tả này cho từng cảnh."""
    r = get_project_or_404(pid)
    scenes = json.loads(r["script_json"] or "[]")
    if not scenes:
        raise HTTPException(400, "Video này chưa có kịch bản để gắn hình vẽ")
    changed = []
    for v in (body or {}).get("visuals") or []:
        try:
            i = int(v.get("scene")) - 1
        except (TypeError, ValueError, AttributeError):
            continue
        text = str(v.get("visual") or "").strip()[:400]
        if 0 <= i < len(scenes) and text:
            scenes[i]["visual"] = text
            changed.append(i + 1)
    if not changed:
        raise HTTPException(400, "Không có hình vẽ nào hợp lệ để lưu")
    con = db()
    con.execute("UPDATE projects SET script_json=? WHERE id=?",
                (json.dumps(scenes, ensure_ascii=False), pid))
    con.commit()
    renderer = project_build(con, con.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone())[0]["renderer"]
    con.close()
    return {"ok": True, "scenes": changed, "renderer": renderer}


@app.get("/api/library")
def library():
    items = []
    base = os.path.join(DATA, "projects")
    for pid in sorted(os.listdir(base)) if os.path.exists(base) else []:
        v = os.path.join(base, pid, "video.mp4")
        if os.path.exists(v):
            items.append({"project_id": pid, "video": f"data/projects/{pid}/video.mp4",
                          "size": os.path.getsize(v)})
    return items


@app.get("/api/settings")
def get_settings():
    con = db()
    rows = con.execute("SELECT key,value FROM settings").fetchall()
    con.close()
    return {r["key"]: r["value"] for r in rows}


@app.put("/api/settings")
def put_settings(body: dict):
    from render import ai_provider as AP
    allowed = {"voice_provider", "voice_name", "schedule_time", "renderer", "museai_url",
               "auto_publish", "ai_provider", "agy_model"}
    if body.get("renderer") not in (None, "local", "stickman", "museai"):
        raise HTTPException(400, "renderer chỉ nhận local, stickman hoặc museai")
    if body.get("ai_provider") not in (None, "claude", "agy"):
        raise HTTPException(400, "ai_provider chỉ nhận claude hoặc agy")
    amod = body.get("agy_model")
    if amod is not None and str(amod).strip() and not AP.valid_model(str(amod).strip()):
        raise HTTPException(400, "Tên model Antigravity không hợp lệ")
    url = str(body.get("museai_url") or "")
    if url and not url.startswith(("https://", "http://")):
        raise HTTPException(400, "Địa chỉ MuseAI phải bắt đầu bằng https://")
    con = db()
    for k, v in body.items():
        if k in allowed:
            con.execute("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)", (k, str(v).strip() if k == "agy_model" else str(v)))
    con.commit()
    con.close()
    return {"ok": True}


@app.get("/api/providers")
def providers_get():
    """Trạng thái các AI CLI provider (Claude Code CLI & Antigravity CLI)."""
    from render import ai_provider as AP
    con = db()
    cfg = {r["key"]: r["value"] for r in con.execute("SELECT key,value FROM settings").fetchall()}
    con.close()
    return AP.providers_summary(cfg)


@app.get("/api/providers/agy/status")
async def agy_provider_status():
    """Kiểm tra trực tiếp lệnh `agy` (models + usage)."""
    from render import ai_provider as AP
    return await run_in_threadpool(AP.agy_status)


@app.post("/api/museai/open")
def museai_open():
    """Mở Chrome riêng của tool tại trang MuseAI để Hoang đăng nhập một lần."""
    from render import museai as M
    con = db()
    row = con.execute("SELECT value FROM settings WHERE key='museai_url'").fetchone()
    con.close()
    url = (row["value"] if row else "").strip()
    if not url:
        raise HTTPException(400, "Chưa đặt địa chỉ MuseAI trong Cài đặt.")
    try:
        M.ensure_chrome(open_url=url)
    except M.MuseAIError as e:
        raise HTTPException(503, str(e))
    return {"ok": True, "profile": "data/museai_chrome"}


@app.get("/api/claude/profiles")
def claude_profiles_get():
    """Các tài khoản Claude Code (CLAUDE_CONFIG_DIR) trên máy và tài khoản cả tool đang dùng."""
    from render import claude_profiles as CP
    return CP.public()


@app.put("/api/claude/profiles/active")
def claude_profiles_active(body: dict):
    """Admin chọn MỘT tài khoản Claude cho cả tool (Trợ lý AI, lập danh sách tập, MuseAI)."""
    from render import claude_profiles as CP
    try:
        return CP.public(CP.set_active(str(body.get("id") or "")))
    except CP.ProfileError as e:
        raise HTTPException(400, str(e))


@app.post("/api/claude/profiles")
def claude_profiles_add(body: dict):
    """Thêm một thư mục cấu hình Claude Code (không đổi tài khoản đang dùng)."""
    from render import claude_profiles as CP
    try:
        return CP.public(CP.add(body.get("config_dir")))
    except CP.ProfileError as e:
        raise HTTPException(400, str(e))


@app.post("/api/claude/profiles/rescan")
def claude_profiles_rescan():
    from render import claude_profiles as CP
    return CP.public(CP.rescan())


@app.get("/api/claude/profiles/status")
def claude_profiles_status():
    """Chạy `claude auth status` cho từng profile (song song, vài giây)."""
    from render import claude_profiles as CP
    from render.ideas_chat import claude_bin
    return {"status": CP.status_all(claude_bin())}


@app.get("/api/system/readiness")
def system_readiness():
    """Trạng thái sẵn sàng L3a: kill switch, pinned models, SLOs, retry policy, owner, rollback."""
    from render import gateway as GW
    con = db()
    running = con.execute("SELECT COUNT(*) FROM jobs WHERE status='running'").fetchone()[0]
    con.close()
    return GW.build_readiness_snapshot(DATA, running_jobs=running)


@app.get("/api/system/metrics")
def system_metrics(limit: int = 500):
    """Báo cáo độ trễ, tỉ lệ thành công, retry và phân loại lỗi thực đo từ studio-traces.jsonl."""
    from render import gateway as GW
    return GW.summarize_metrics(DATA, limit=max(1, min(2000, int(limit))))


@app.post("/api/system/kill-switch")
def toggle_kill_switch(body: dict, request: Request):
    """Bật/tắt kill switch toàn hệ thống (ghi nguyên tử data/kill_switch.json)."""
    require_local(request)
    from render import gateway as GW
    body = body or {}
    if "enabled" not in body or not isinstance(body["enabled"], bool):
        raise HTTPException(400, "Trường 'enabled' phải là boolean (true/false)")
    ks = GW.set_kill_switch(DATA, body["enabled"], str(body.get("reason") or ""))
    return {"ok": True, "kill_switch": ks}


@app.get("/files/{path:path}")
def serve_file(path: str):
    full = os.path.join(BASE, path)
    if not os.path.abspath(full).startswith(os.path.abspath(BASE)):
        raise HTTPException(403, "Không hợp lệ")
    if not os.path.exists(full):
        raise HTTPException(404, "Không tìm thấy file")
    return FileResponse(full)


init_db()
threading.Thread(target=publish_scheduler, daemon=True).start()
# Mỗi màn của giao diện có đường dẫn riêng (/mine, /series/s1, …) — trả index.html, app.js tự mở đúng màn
SPA_TABS = ("create", "mine", "schedule", "series", "templates", "settings")


@app.get("/", include_in_schema=False)
def spa_index():
    return FileResponse(os.path.join(FRONTEND, "index.html"), headers={"Cache-Control": "no-store"})


for _tab in SPA_TABS:
    app.add_api_route(f"/{_tab}", spa_index, include_in_schema=False)
    app.add_api_route(f"/{_tab}/{{rest:path}}", spa_index, include_in_schema=False)


app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
