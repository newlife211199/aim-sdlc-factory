"""Trợ lý AI chung của app (bảng trượt bên phải): lên ý tưởng, sửa câu mở đầu,
caption, giải thích/kiểm tra kiến thức. Đề xuất chủ đề mới điền vào "Nhập thủ công".

Gọi Claude qua Claude Code CLI có sẵn trên máy (`claude -p`): dùng gói Claude
Hoang đang có, không API key trong code, không tính tiền theo lượt API.
Mỗi lượt gửi lại toàn bộ hội thoại (stateless), nhận về JSON có cấu trúc:
{reply, proposals:[{title, hook, ideas[3]}], visual_fixes:[{scene, visual}],
 script_update:{format, scenes:[{title, text, caption, visual}]}, series_format:{scenes, dur_min, dur_max}}.
`script_update` = AI viết lại TOÀN BỘ kịch bản video đang mở (được đổi số cảnh, độ dài);
`series_format` = AI đề xuất đổi định dạng mặc định của series. Cả hai chỉ có hiệu lực khi
người dùng bấm "Áp dụng" trên thẻ. `write_script()` = bước 1 của pipeline khi định dạng
không vừa khuôn kịch bản có sẵn (khác 6 cảnh / quá 60 giây).

Khi đang mở một video đã dựng, backend gửi kèm khung hình của 6 cảnh (ảnh JPEG nhỏ)
qua `--input-format stream-json`, để AI xem được hình thật thay vì chỉ đọc chữ.
`visual_fixes` là mô tả hình vẽ mới cho từng cảnh; người dùng bấm "Áp dụng" thì lưu vào
trường `visual` của kịch bản và đi vào brief MuseAI ở lần dựng sau.

Env:
  VIDEO_TOOL_CLAUDE_BIN   đường dẫn lệnh claude (mặc định: tìm trong PATH, rồi ~/.local/bin/claude)
  VIDEO_TOOL_CHAT_MODEL   model (mặc định: sonnet)
Tài khoản Claude: một tài khoản cho cả tool, admin chọn trong Cài đặt (render/claude_profiles.py).
"""
import base64
import json
import os
import shutil
import subprocess
import tempfile

from render import ai_provider, claude_profiles, jobctl

TIMEOUT_S = 120
VISION_TIMEOUT_S = 240
MAX_MESSAGES = 24
MAX_CHARS = 2000

FORMAT_SCHEMA = {
    "type": "object",
    "properties": {
        "scenes": {"type": "integer", "minimum": 3, "maximum": 45},
        "dur_min": {"type": "integer", "minimum": 15, "maximum": 600},
        "dur_max": {"type": "integer", "minimum": 20, "maximum": 600},
    },
    "required": ["scenes", "dur_min", "dur_max"],
}
SCENE_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "text": {"type": "string"},
        "caption": {"type": "string"},
        "visual": {"type": "string"},
        # v2.6: kiểu hình hợp nhất cho cảnh (đồ hoạ động dùng làm gợi ý khi tự chọn) — tuỳ chọn
        "visual_kind": {"type": "string"},
    },
    "required": ["title", "text", "caption", "visual"],
}

VISUAL_KINDS = ("drawing", "kinetic", "timeline", "scale", "chart", "units", "morph", "map", "flow", "versus",
                "zoom", "counter", "quote", "particles")

SCHEMA = {
    "type": "object",
    "properties": {
        "reply": {"type": "string"},
        "proposals": {
            "type": "array", "maxItems": 3,
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "hook": {"type": "string"},
                    "ideas": {"type": "array", "items": {"type": "string"},
                              "minItems": 3, "maxItems": 3},
                },
                "required": ["title", "hook", "ideas"],
            },
        },
        "visual_fixes": {
            "type": "array", "maxItems": 45,
            "items": {
                "type": "object",
                "properties": {
                    "scene": {"type": "integer", "minimum": 1, "maximum": 45},
                    "problem": {"type": "string"},
                    "visual": {"type": "string"},
                },
                "required": ["scene", "visual"],
            },
        },
        "script_update": {
            "type": "object",
            "properties": {
                "format": FORMAT_SCHEMA,
                "scenes": {"type": "array", "minItems": 3, "maxItems": 45, "items": SCENE_SCHEMA},
            },
            "required": ["format", "scenes"],
        },
        "series_format": FORMAT_SCHEMA,
    },
    "required": ["reply", "proposals"],
}


class ChatError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def claude_bin():
    return ai_provider.claude_bin()


def system_prompt(series_titles, custom_titles):
    series = "\n".join(f"- {t}" for t in series_titles)
    custom = "\n".join(f"- {t}" for t in custom_titles) or "- (chưa có)"
    return f"""Bạn là trợ lý biên tập trong "Xưởng video" — công cụ làm video giải thích ngắn tiếng Việt
(chủ yếu khoa học), gồm nhiều series, mỗi series là một danh sách tập.
Định dạng kênh: video dọc 9:16, vẽ tay kiểu bảng trắng. Mặc định 6 cảnh, 45–60 giây (~112–150 từ),
nhưng mỗi series và từng video có thể đặt số cảnh (3–45) và thời lượng riêng — xem "Định dạng" trong
ngữ cảnh và bám theo định dạng đó (150 từ lời đọc ≈ 1 phút).
Khán giả: người Việt phổ thông và học sinh. Giọng: tò mò, dễ hiểu, không màu mè.

Bạn giúp người làm video mọi việc biên tập: lên chủ đề mới, viết/sửa câu mở đầu, caption,
giải thích kiến thức cho dễ hiểu, kiểm tra chỗ sai. Mỗi lượt có kèm "Ngữ cảnh màn hình" — khi họ nói
"video đang mở", "câu này", "chủ đề này" thì hiểu theo ngữ cảnh đó.
- Khi họ cần chủ đề MỚI (chưa có trong series nào), đưa 1–3 đề xuất trong "proposals"; nếu họ muốn
  sửa 1 đề xuất, trả lại bản đã sửa. Đề xuất sẽ được điền vào ô "Nhập thủ công" để thêm vào một series.
- Hợp với chủ đề của series đang mở (xem ngữ cảnh) nếu họ không nói khác.
- Với các việc khác (câu mở đầu, caption, giải thích, kiểm tra…), viết thẳng trong "reply" và để
  "proposals" là mảng rỗng. Khi đó "reply" được dài hơn: tối đa khoảng 12 dòng, mỗi lựa chọn 1 dòng
  bắt đầu bằng "- ".
- Nếu yêu cầu còn mơ hồ, hỏi lại 1 câu ngắn.

Mỗi đề xuất:
- title: câu hỏi ngắn (tối đa 70 ký tự), thường dạng "Vì sao …?" hoặc "… là gì?".
- hook: câu nói trong 3 giây đầu (tối đa 120 ký tự), gây tò mò, không giật tít sai sự thật.
- ideas: đúng 3 ý chính theo thứ tự giải thích, mỗi ý tối đa 90 ký tự, vẽ được bằng hình đơn giản
  (Mặt Trời, Trái Đất, mũi tên, phân tử, cơ thể người…).

Quy tắc:
- Kiến thức phải đúng. Không bịa số liệu, nghiên cứu hay trích dẫn. Không chắc thì nói là không chắc.
- Không trùng các chủ đề đã có dưới đây.
- "reply": tiếng Việt, không emoji, không markdown (không **, không #); khi có đề xuất thì 1–3 câu
  và không lặp lại nội dung đề xuất.
- Từ chối nhẹ nhàng chủ đề không hợp kênh giáo dục phổ thông (chính trị, y tế chữa bệnh cụ thể, nội dung người lớn).

Các tập đã có trong các series (không đề xuất trùng):
{series}

Chủ đề lẻ đã có (không đề xuất trùng):
{custom}

Hình ảnh video:
- Khi đang mở một video, tin nhắn có kèm "Kịch bản video đang mở" (lời đọc, chữ dưới, hình vẽ đã
  yêu cầu cho từng cảnh). Nếu đã dựng xong thì kèm thêm ẢNH khung hình của từng cảnh (giữa cảnh và gần
  cuối cảnh) — bạn NHÌN được các ảnh này. Đừng nói là không xem được hình khi có ảnh kèm theo.
- Khi được hỏi về hình, so từng cảnh: hình vẽ có minh hoạ đúng lời đọc không, có sai kiến thức
  (vẽ nhầm bộ phận, nhầm vị trí) không, chữ trên hình có sai chính tả/lỗi dấu tiếng Việt không.
  Nêu cụ thể cảnh nào, thấy gì trong ảnh, sai ở đâu. Không đoán phần ảnh không thấy rõ.
- Khi hình cần sửa (hoặc họ nhờ viết hình cho các cảnh), trả "visual_fixes": mỗi cảnh cần đổi một
  mục {{scene, problem, visual}}. "problem": 1 câu ngắn hình hiện tại sai gì (để trống nếu chỉ viết mới).
  "visual": mô tả hình MỚI để họa sĩ/AI vẽ lại, 1–3 câu, tối đa 300 ký tự: vẽ cái gì, đặt ở đâu,
  mũi tên/nhãn chữ nào (nhãn ngắn, đúng dấu tiếng Việt), nét vẽ tay đơn giản trên nền giấy, khớp đúng lời đọc
  của cảnh đó. Không đổi lời đọc. Các trường hợp khác để "visual_fixes" là mảng rỗng.
- Khi có "visual_fixes", "reply" chỉ tóm tắt 1–3 câu, không chép lại mô tả hình.

Sửa kịch bản và định dạng (bạn được phép):
- Khi đang mở một video và họ nhờ viết lại/sửa kịch bản, kéo dài/rút ngắn, thêm/bớt cảnh, thêm nội dung:
  trả "script_update" = TOÀN BỘ kịch bản mới (mọi cảnh theo thứ tự, kể cả cảnh giữ nguyên) và
  "format" = {{scenes: đúng số cảnh trong scenes, dur_min, dur_max}} của video sau khi sửa.
  Tổng số từ lời đọc phải nằm trong khoảng dur_min×2,5 đến dur_max×2,5 từ. Mỗi cảnh:
  title (ngắn, IN HOA), text (lời đọc, câu nói tự nhiên), caption (chữ dưới, tối đa 60 ký tự),
  visual (mô tả hình vẽ khớp lời đọc, 1–3 câu). Cảnh 1 mở bằng câu hook, cảnh cuối chốt ý + hỏi khán giả.
  Khi đó "reply" chỉ nói 1–3 câu: đã đổi gì, bao nhiêu cảnh, khoảng bao nhiêu giây. Không chép kịch bản vào reply.
- Khi họ muốn đổi định dạng mặc định cho CẢ series (mọi video sau này), trả "series_format".
- Thay đổi chỉ có hiệu lực khi họ bấm "Áp dụng" trên thẻ — nói rõ điều đó nếu họ hỏi.
- Không có video nào đang mở thì không trả "script_update"."""


def _clean_messages(messages):
    if not isinstance(messages, list) or not messages:
        raise ChatError(400, "Chưa có tin nhắn nào")
    out = []
    for m in messages[-MAX_MESSAGES:]:
        role = m.get("role")
        text = str(m.get("content") or "").strip()[:MAX_CHARS]
        if role not in ("user", "assistant"):
            continue
        props = (m.get("proposals") or []) if role == "assistant" else []
        out.append({"role": role, "content": text, "proposals": props})
    if not out or out[-1]["role"] != "user" or not out[-1]["content"]:
        raise ChatError(400, "Tin nhắn cuối phải là câu hỏi của bạn")
    return out


def _project_block(project):
    """Kịch bản của video đang mở, dạng chữ — đi kèm các ảnh khung hình."""
    if not project:
        return ""
    lines = [f"Kịch bản video đang mở: {project.get('title', '')}"
             + (f" (mã {project.get('id')}, dựng bằng {project.get('renderer_label', '')})"
                if project.get("renderer_label") else "")]
    if project.get("format_label"):
        lines.append(f"Định dạng video này: {project['format_label']}. Kịch bản hiện tại: "
                     f"{len(project.get('scenes') or [])} cảnh, {project.get('word_count', 0)} từ"
                     f" (~{project.get('est_seconds', 0)} giây đọc)"
                     + (f", video đã dựng dài {project['duration_s']} giây" if project.get("duration_s") else "") + ".")
    if project.get("series_label"):
        lines.append(f"Series: {project['series_label']}")
    for i, s in enumerate(project.get("scenes") or [], 1):
        lines.append(f"Cảnh {i}"
                     + (f" ({s['start']:.1f}–{s['end']:.1f}s)" if s.get("end") else "")
                     + f": Lời đọc: {s.get('text', '')} | Chữ dưới: {s.get('caption', '')}"
                     + f" | Hình đã yêu cầu: {s.get('visual') or '(chưa có mô tả riêng)'}")
    n = len(project.get("images") or [])
    lines.append(f"Đã kèm {n} ảnh khung hình, theo thứ tự ghi trên mỗi ảnh." if n
                 else "Chưa có ảnh khung hình (video chưa dựng hoặc đang tắt chế độ xem hình).")
    return "\n".join(lines)[:9000]


def _transcript(messages, context=None, project=None):
    lines = []
    for m in messages[:-1]:
        if m["role"] == "user":
            lines.append(f"Người làm video: {m['content']}")
        else:
            lines.append(f"Bạn (trợ lý): {m['content']}")
            for i, p in enumerate(m["proposals"][:3], 1):
                ideas = "; ".join(str(x) for x in (p.get("ideas") or [])[:3])
                lines.append(f"  Đề xuất {i}: {p.get('title', '')} | Hook: {p.get('hook', '')} | Ý: {ideas}")
    history = "\n".join(lines) or "(chưa có)"
    ctx = str(context or "").strip()[:3000] or "(không có)"
    proj = _project_block(project)
    return (f"Ngữ cảnh màn hình người dùng đang mở:\n{ctx}\n\n"
            + (f"{proj}\n\n" if proj else "")
            + f"Lịch sử trò chuyện:\n{history}\n\n"
            f"Tin nhắn mới của người làm video:\n{messages[-1]['content']}")


def _norm_proposal(p):
    ideas = [str(x).strip()[:160] for x in (p.get("ideas") or []) if str(x).strip()][:3]
    title = str(p.get("title") or "").strip()[:120]
    if not title:
        return None
    return {"title": title, "hook": str(p.get("hook") or "").strip()[:200], "ideas": ideas}


def _image_content(prompt, images):
    """Một tin nhắn user (stream-json) gồm chữ + ảnh: [(nhãn, đường dẫn jpg), …]."""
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


def _run_claude(system, prompt, schema, timeout=TIMEOUT_S, images=None, research=False,
                model=None, provider=None, agy_model=None):
    """Gọi AI CLI đang chọn (`claude` hoặc `agy`) với structured JSON output.
    Trả `(dict theo schema, tên tài khoản/provider)` hoặc raise `ChatError`."""
    try:
        return ai_provider.run_structured(
            system, prompt, schema, timeout=timeout, images=images,
            research=research, model=model, provider=provider, agy_model=agy_model,
        )
    except ai_provider.ProviderError as e:
        raise ChatError(e.status, str(e))


def _norm_fixes(fixes, n_scenes):
    out = {}
    for f in fixes or []:
        if not isinstance(f, dict):
            continue
        try:
            sc = int(f.get("scene"))
        except (TypeError, ValueError):
            continue
        visual = str(f.get("visual") or "").strip()[:400]
        if 1 <= sc <= n_scenes and visual:
            out[sc] = {"scene": sc, "problem": str(f.get("problem") or "").strip()[:200], "visual": visual}
    return [out[k] for k in sorted(out)]


def norm_scenes(scenes):
    """Kịch bản từ AI → [{title, text, caption, visual}] sạch; None nếu không dùng được."""
    out = []
    for s in scenes or []:
        if not isinstance(s, dict):
            continue
        text = " ".join(str(s.get("text") or "").split())[:1200]
        if not text:
            continue
        out.append({"title": str(s.get("title") or "").strip()[:80].upper() or f"CẢNH {len(out) + 1}",
                    "text": text,
                    "caption": str(s.get("caption") or "").strip()[:120],
                    "visual": str(s.get("visual") or "").strip()[:400]})
        st = scene_style(s.get("style"))
        if st:
            out[-1]["style"] = st
        vk = str(s.get("visual_kind") or "").strip()
        if vk in VISUAL_KINDS:
            out[-1]["visual_kind"] = vk
    return out if 3 <= len(out) <= 45 else None


def scene_style(v):
    """Phong cách riêng 1 cảnh (bộ dựng Hoạt hình, v2.4): mã trong render/stickman/styles.STYLES, trừ "mix"."""
    try:
        from render.stickman import styles as SST
    except Exception:
        return None
    v = str(v or "").strip()
    return v if v in SST.STYLES and v != "mix" else None


def _script_update(raw):
    from render import auto as A
    if not isinstance(raw, dict):
        return None
    scenes = norm_scenes(raw.get("scenes"))
    if not scenes:
        return None
    fmt = A.norm_format(dict(raw.get("format") or {}, scenes=len(scenes)))
    wc = A.word_count(scenes)
    return {"format": fmt, "scenes": scenes, "word_count": wc, "est_seconds": A.est_seconds(wc),
            "format_label": A.format_label(fmt)}


def chat(messages, series_titles, custom_titles, context=None, project=None, series=None,
         model=None, provider=None):
    """project (tuỳ chọn): {id, title, renderer_label, scenes:[{text, caption, visual, start, end}],
    images:[(nhãn, đường dẫn jpg)]} — video đang mở, để AI xem hình và đề xuất sửa hình."""
    msgs = _clean_messages(messages)
    images = (project or {}).get("images") or None
    try:
        out, prof_name = _run_claude(system_prompt(series_titles, custom_titles),
                          _transcript(msgs, context, project), SCHEMA,
                          timeout=VISION_TIMEOUT_S if images else TIMEOUT_S, images=images,
                          model=model, provider=provider)
    except ChatError as e:
        if "không đúng định dạng" not in str(e):
            raise
        out, prof_name = {"reply": "Mình chưa trả lời được lượt này — bạn hỏi lại giúp nhé.", "proposals": []}, ""
    props = [p for p in (_norm_proposal(x) for x in out.get("proposals") or [] if isinstance(x, dict)) if p]
    fixes = _norm_fixes(out.get("visual_fixes"), len((project or {}).get("scenes") or [])) if project else []
    script = _script_update(out.get("script_update")) if project else None
    sfmt = None
    if series and isinstance(out.get("series_format"), dict):
        from render import auto as A
        f = A.norm_format(out["series_format"])
        sfmt = {"series_id": series["id"], "series_name": series.get("name", ""), "format": f,
                "format_label": A.format_label(f)}
    return {"reply": str(out.get("reply") or "").strip(), "proposals": props[:3],
            "visual_fixes": fixes, "script_update": script, "series_format": sfmt,
            "project_id": (project or {}).get("id") if (fixes or script) else None,
            "saw_images": len(images or []), "profile": prof_name}


# ---------------- AI nghiên cứu + viết kịch bản theo định dạng (bước 1 của pipeline) ----------------
SCRIPT_TIMEOUT_S = 600
SCRIPT_SCHEMA = {
    "type": "object",
    "properties": {
        "angle": {"type": "string"},
        "scenes": {"type": "array", "minItems": 3, "maxItems": 45, "items": SCENE_SCHEMA},
        "sources": {"type": "array", "maxItems": 8, "items": {"type": "string"}},
        "note": {"type": "string"},
    },
    "required": ["angle", "scenes"],
}

# Các "góc kể" gợi ý — AI chọn/lai ghép cho hợp chủ đề, không bị buộc dùng một khuôn.
ANGLES = [
    "bóc một hiểu lầm phổ biến rồi chỉ ra sự thật",
    "kể như câu chuyện / hành trình theo dõi một hạt, một tia sáng, một giọt nước…",
    "bắt đầu từ một con số hoặc sự thật gây sốc rồi giải thích vì sao",
    "đặt câu 'nếu như… thì sao?' rồi lần theo hệ quả",
    "phá án: đưa manh mối từng bước tới lời giải",
    "so sánh hai thứ tưởng giống nhau (hoặc ngược nhau)",
    "lịch sử khám phá: ai phát hiện, họ đã nhầm gì trước đó",
    "thử nghiệm tại nhà / ví dụ đời thường rồi mới vào khoa học",
    "từ cảnh quen thuộc phóng to xuống cấp độ nhỏ (hoặc thu nhỏ ra cấp độ lớn)",
]


def _tag_rules(keep_existing=False):
    """Hướng dẫn thẻ giọng đọc ([nghỉ 1s], [cười]…) — chỉ khi CIT Voice Studio đang chạy."""
    from render import voice as V, voicetags as T
    try:
        r = T.prompt_rules(V.cit_engine())
    except Exception:
        r = ""
    if r and keep_existing:
        r += "- Dàn ý hiện tại có thẻ nào thì GIỮ nguyên ở các cảnh bạn không đổi; cảnh viết lại thì tự thêm thẻ theo quy tắc trên.\n"
    return r


def write_script(topic, fmt, series_name="", series_desc="", avoid=(), model=None):
    """AI TỰ TRA WEB về chủ đề rồi viết kịch bản đúng `fmt` (số cảnh + thời lượng), chọn góc kể riêng
    cho chủ đề này (không dùng khuôn cố định). Trả (scenes, ghi chú) — ghi chú gồm góc kể + nguồn.
    Lệch số cảnh → hỏi lại 1 lần; vẫn lệch → ChatError (không âm thầm sai định dạng).
    Tra web lỗi (không phải lỗi tài khoản) → thử lại 1 lần không có web."""
    from render import auto as A
    fmt = A.norm_format(fmt)
    wmin, wmax = A.word_range(fmt)
    system = system_prompt([], []).split("Các tập đã có trong các series")[0] + \
        "Bây giờ bạn là biên kịch + người nghiên cứu cho một video. Trả về JSON đúng schema, không giải thích thêm."
    ideas = "\n".join(f"- {x}" for x in (topic.get("ideas") or []) if str(x).strip()) or "- (chưa có, tự chọn ý đúng kiến thức)"
    angles = "\n".join(f"  · {a}" for a in ANGLES)
    avoid_txt = ""
    if avoid:
        avoid_txt = ("\nCác video gần đây của kênh đã mở đầu/kết thúc như sau — KHÔNG lặp lại kiểu câu, "
                     "cấu trúc hay câu kết này:\n" + "\n".join(f"  · {a}" for a in list(avoid)[:8]) + "\n")
    base = (f"Series: {series_name or '(không rõ)'}{' — ' + series_desc if series_desc else ''}\n"
            f"Tiêu đề video: {topic.get('title', '')}\n"
            f"Câu mở đầu (hook) gợi ý: {topic.get('hook') or '(tự viết)'}\n"
            f"Ý gợi ý của người làm (chỉ là điểm xuất phát, được bỏ/đổi/thêm nếu tìm được góc hay hơn):\n{ideas}\n\n"
            f"BƯỚC 1 — NGHIÊN CỨU: dùng WebSearch/WebFetch tìm hiểu kỹ chủ đề này trên mạng (ưu tiên nguồn uy tín: "
            f"NASA, Britannica, trường đại học, tạp chí khoa học, Wikipedia để định hướng). Tìm: câu trả lời chính xác, "
            f"con số/mốc thời gian đã kiểm chứng, hiểu lầm phổ biến, chi tiết bất ngờ, ví dụ đời thường. "
            f"Chỉ dùng thông tin bạn đã đọc được; không bịa số liệu. Ghi các nguồn đã dùng vào \"sources\" (tên + domain/URL).\n\n"
            f"BƯỚC 2 — CHỌN GÓC KỂ riêng cho chủ đề này (ghi 1 câu vào \"angle\"). Gợi ý, được lai ghép hoặc nghĩ góc khác:\n{angles}\n"
            f"{avoid_txt}\n"
            f"BƯỚC 3 — VIẾT KỊCH BẢN ĐÚNG {fmt['scenes']} cảnh, tổng lời đọc {wmin}–{wmax} từ "
            f"(video {fmt['dur_min']}–{fmt['dur_max']} giây, ~150 từ/phút).\n"
            f"- Cảnh 1 phải là cái móc 3 giây đầu, hợp với góc kể (có thể dựa hook gợi ý nhưng sửa cho hay hơn).\n"
            f"- KHÔNG dùng khuôn 'Đầu tiên… Tiếp theo… Cuối cùng… Tóm lại… Nhớ nhé…'. Cấu trúc, nhịp và số ý do nội dung "
            f"quyết định; mỗi cảnh một việc khác nhau, cảnh nối cảnh tự nhiên; cảnh cuối kết theo mạch của góc kể "
            f"(mở lại cái móc, một câu đáng nhớ, hoặc câu hỏi mở) chứ không bắt buộc 'bình luận cho mình'.\n"
            f"- VĂN PHONG DỄ NGHE: viết như người bạn kể chuyện cho người không học chuyên ngành. Câu ngắn (tối đa ~18 từ), "
            f"nói tiếng Việt đời thường, xưng 'bạn'. Thuật ngữ kỹ thuật (ion, điện áp, phản ứng điện hoá…) chỉ dùng khi "
            f"thật cần và phải giải thích ngay bằng hình ảnh so sánh quen thuộc (cái kho, lò xo, đôi giày…). "
            f"Mỗi cảnh một ý duy nhất; nhường chỗ cho 1–2 con số dễ nhớ thay vì dồn nhiều số. "
            f"Cuối video có việc làm cụ thể, dễ làm ngay hôm nay.\n"
            f"- Cái móc & nhịp giữ chân người xem: mở bằng tình huống quen thuộc hoặc câu hỏi 'sao lại thế?', "
            f"đừng mở bằng định nghĩa; cảnh giữa có 1–2 chỗ 'bất ngờ' hoặc lật lại hiểu lầm để người xem muốn nghe tiếp.\n"
            f"- Có ít nhất 1 chi tiết cụ thể tra được (số, mốc, tên người/nơi) mà video khác cùng chủ đề hay bỏ qua.\n"
            f"- title: tiêu đề cảnh ngắn, IN HOA, nói đúng nội dung cảnh (không dùng 'Ý THỨ NHẤT', 'TÓM LẠI' chung chung). "
            f"caption: chữ dưới khung, tối đa 60 ký tự.\n"
            f"- visual: hình vẽ tay của cảnh đó, 1–3 câu, KHỚP lời đọc và KHÁC bố cục giữa các cảnh "
            f"(vẽ cái gì, đặt đâu, nhãn chữ ngắn đúng dấu).\n"
            f"- KHOẢNG TRỐNG TÒ MÒ: cảnh 1 đặt ra MỘT câu hỏi/bí ẩn cụ thể mà chỉ được trả lời trọn vẹn ở 1/3 cuối "
            f"video; các cảnh giữa đến gần câu trả lời từng bước. Cuối mỗi cảnh (trừ cảnh cuối) có một nhịp nối ngắn "
            f"kéo sang cảnh sau ('nhưng…', 'và đây mới là chỗ lạ…') — tự nhiên, không lặp một kiểu câu.\n"
            f"- Có ít nhất 1 điểm NGƯỢC TRỰC GIÁC (điều người xem tưởng đúng nhưng sai) và 1 SO SÁNH ĐỜI THƯỜNG giúp "
            f"hình dung con số/kích thước (vd 'to bằng 1,3 triệu Trái Đất', 'dài bằng 3 sân bóng').\n"
            f"- visual_kind: kiểu hình hợp nhất cho cảnh, chọn 1 trong: drawing (tranh minh hoạ nhân vật/cảnh), kinetic "
            f"(chữ động cho câu chốt), timeline (mốc năm), scale (so kích thước thật), chart (so số liệu), units (đếm số lượng), "
            f"morph (hình học biến đổi), map (địa điểm có thật), flow (các bước quy trình), versus (hiểu lầm/sự thật, "
            f"trước/sau), zoom (đi qua các tầng kích thước), counter (1 con số gây sốc), quote (câu nói có thật), "
            f"particles (chuyển động ngẫu nhiên, khuếch tán). Đa dạng giữa các cảnh; chỉ chọn kiểu số liệu khi lời đọc "
            f"có số thật.\n"
            f"- \"note\": để trống, hoặc 1 câu nếu có chỗ kiến thức chưa chắc / nguồn mâu thuẫn."
            + _tag_rules())
    prompt, last, research = base, None, True
    for attempt in range(3):
        try:
            out, _prof = _run_claude(system, prompt, SCRIPT_SCHEMA, timeout=SCRIPT_TIMEOUT_S, research=research, model=model)
        except ChatError as e:
            if research and e.status != 503:  # web lỗi/timeout → viết không cần web, ghi chú rõ
                research = False
                prompt = base.replace("BƯỚC 1 — NGHIÊN CỨU", "BƯỚC 1 — (không tra được web lần này, dùng kiến thức chắc chắn của bạn; ghi rõ trong note) NGHIÊN CỨU")
                continue
            raise
        scenes = norm_scenes(out.get("scenes"))
        if scenes and len(scenes) == fmt["scenes"]:
            src = [str(x).strip() for x in (out.get("sources") or []) if str(x).strip()][:6]
            note = f"Góc kể: {str(out.get('angle') or '').strip()}"
            if src:
                note += " · Nguồn: " + "; ".join(src)
            elif not research:
                note += " · (chưa tra được web)"
            extra = str(out.get("note") or "").strip()
            return scenes, (note + (" · " + extra if extra else "")).strip()
        last = len(scenes or [])
        prompt = base + f"\n\nLần trước bạn trả {last} cảnh — phải ĐÚNG {fmt['scenes']} cảnh."
    raise ChatError(502, f"AI viết {last} cảnh thay vì {fmt['scenes']} cảnh — thử lại.")


VOICE_SUGGEST_TIMEOUT_S = 120
VOICE_SUGGEST_SCHEMA = {
    "type": "object",
    "properties": {
        "voice": {"type": "string"},
        "rate": {"type": "string", "enum": ["-20%", "-10%", "+0%", "+10%", "+20%"]},
        "reason": {"type": "string"},
        "alternatives": {"type": "array", "maxItems": 2, "items": {
            "type": "object",
            "properties": {"voice": {"type": "string"}, "reason": {"type": "string"}},
            "required": ["voice", "reason"]}},
    },
    "required": ["voice", "rate", "reason"],
}


def suggest_voice(topic, scenes, candidates, fmt=None, series_name="", series_desc="", model=None):
    """AI chọn giọng đọc (và tốc độ) hợp nội dung video trong danh sách `candidates`
    [{value, label}]. Trả {voice, rate, reason, alternatives:[{voice, reason}]} — `voice` luôn là một
    `value` có thật trong danh sách (sai → hỏi lại 1 lần, vẫn sai → ChatError, không đoán bừa)."""
    from render import auto as A
    if not candidates:
        raise ChatError(503, "Chưa có giọng nào để chọn — hãy mở app CIT Voice Studio (cổng 8001) hoặc cài edge-tts.")
    fmt = A.norm_format(fmt)
    system = ("Bạn là đạo diễn âm thanh cho series video giáo dục tiếng Việt (video dọc ngắn, hình vẽ tay, "
              "lời kể). Nhiệm vụ: chọn giọng đọc hợp nhất với NỘI DUNG video. Trả về JSON đúng schema, không giải thích thêm.")
    body = "\n".join(f"Cảnh {i + 1} — {s.get('title', '')}: {A_strip(s.get('text', ''))}" for i, s in enumerate(scenes or [])) \
        or "(chưa có dàn ý — dựa vào tiêu đề và câu mở đầu)"
    words = sum(len(A_strip(s.get("text", "")).split()) for s in (scenes or []))
    cand = "\n".join(f"- {c['value']} → {c['label']}" for c in candidates)
    base = (f"Series: {series_name or '(không rõ)'}{' — ' + series_desc if series_desc else ''}\n"
            f"Tiêu đề video: {topic.get('title', '')}\nCâu mở đầu: {topic.get('hook') or '(chưa chọn)'}\n"
            f"Thời lượng mục tiêu: {fmt['dur_min']}–{fmt['dur_max']} giây, {fmt['scenes']} cảnh"
            f"{f', dàn ý hiện có ~{words} từ' if words else ''}.\n\nNỘI DUNG:\n{body}\n\n"
            f"CÁC GIỌNG CÓ THỂ CHỌN (chọn đúng chuỗi trước dấu →):\n{cand}\n\n"
            "Cách chọn:\n"
            "- Cân nhắc: chủ đề và tông (nghiêm túc / tò mò / vui), người xem (xem series), phong cách giọng "
            "(Kể chuyện, Tự nhiên, Tin tức, Đọc truyện), giới tính/vùng miền cho hợp ngữ cảnh. Video giải thích khoa học "
            "cho người trẻ thường hợp giọng Kể chuyện/Tự nhiên, rõ chữ, không quá trịnh trọng; đừng chọn Tin tức nếu nội dung không phải bản tin.\n"
            "- \"voice\": một giọng duy nhất, đúng chuỗi trong danh sách. \"rate\": tốc độ đọc (-20%…+20%): nhiều chữ so với "
            "thời lượng → +10%/+20%; nội dung khó hiểu/cần nhấn → -10%; còn lại +0%.\n"
            "- \"reason\": 1–2 câu tiếng Việt, nói rõ vì sao hợp NỘI DUNG video này (không nói chung chung).\n"
            "- \"alternatives\": tối đa 2 giọng thay thế khác hẳn tính cách (kèm lý do ngắn), hoặc để trống.")
    valid = {c["value"] for c in candidates}
    prompt, last = base, ""
    for attempt in range(2):
        out, _prof = _run_claude(system, prompt, VOICE_SUGGEST_SCHEMA, timeout=VOICE_SUGGEST_TIMEOUT_S, model=model)
        v = str(out.get("voice") or "").strip()
        if v in valid:
            alts = [{"voice": str(a.get("voice") or "").strip(), "reason": str(a.get("reason") or "").strip()[:300]}
                    for a in (out.get("alternatives") or []) if isinstance(a, dict)]
            alts = [a for a in alts if a["voice"] in valid and a["voice"] != v][:2]
            return {"voice": v, "rate": out.get("rate") or "+0%",
                    "reason": str(out.get("reason") or "").strip()[:600], "alternatives": alts}
        last = v
        prompt = base + f"\n\nLần trước bạn trả “{v}” — không có trong danh sách. Chỉ được chọn đúng một chuỗi trong danh sách."
    raise ChatError(502, f"AI chọn giọng “{last}” không có trong danh sách — thử lại.")


BUILD_SUGGEST_TIMEOUT_S = 150
_RATES = ["-20%", "-10%", "+0%", "+10%", "+20%"]
BUILD_SUGGEST_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "template": {"type": "string"},
        "template_reason": {"type": "string"},
        "voice": {"type": "string"},
        "rate": {"type": "string", "enum": _RATES},
        "voice_reason": {"type": "string"},
        "music": {"type": "string"},
        "music_volume": {"type": "string", "enum": ["low", "medium", "high"]},
        "music_reason": {"type": "string"},
    },
    "required": ["summary", "template", "template_reason", "voice", "rate", "voice_reason",
                 "music", "music_volume", "music_reason"],
}


def suggest_build(topic, scenes, templates, voices, tracks, fmt=None, series_name="", series_desc="", model=None):
    """AI đề xuất chung cách trình bày một video: phong cách vẽ (template), giọng + tốc độ, nhạc nền + âm lượng.
    `templates` [{id, name, desc}], `voices` [{value, label}], `tracks` [{id, title, mood, seconds}].
    Mỗi lựa chọn phải có thật trong danh sách; sai → hỏi lại 1 lần, vẫn sai → mục đó trả None (người làm tự chọn),
    không đoán bừa. Trả {summary, template, template_reason, voice, rate, voice_reason, music, music_volume,
    music_reason, invalid:[tên mục AI chọn sai]}."""
    from render import auto as A
    fmt = A.norm_format(fmt)
    system = ("Bạn là đạo diễn cho series video giáo dục tiếng Việt (video dọc ngắn 9:16, hình vẽ tay, lời kể). "
              "Nhiệm vụ: đọc nội dung một video rồi chọn phong cách vẽ, giọng đọc và nhạc nền hợp nhất với nhau và với NỘI DUNG. "
              "Trả về JSON đúng schema, không giải thích thêm.")
    body = "\n".join(f"Cảnh {i + 1} — {s.get('title', '')}: {A_strip(s.get('text', ''))}" for i, s in enumerate(scenes or [])) \
        or "(chưa có dàn ý — dựa vào tiêu đề và câu mở đầu)"
    words = sum(len(A_strip(s.get("text", "")).split()) for s in (scenes or []))
    tpl = "\n".join(f"- {t['id']} → {t['name']}: {t.get('desc') or ''}" for t in templates)
    voi = "\n".join(f"- {v['value']} → {v['label']}" for v in voices) or "(không có giọng nào — trả \"silent\")"
    mus = "\n".join(f"- {m['id']} → {m['title']}" + (f" ({m['mood']})" if m.get("mood") else "")
                    + (f", {round(m['seconds'])} giây" if m.get("seconds") else "") for m in tracks) \
        or "(thư viện trống — trả \"none\")"
    base = (f"Series: {series_name or '(không rõ)'}{' — ' + series_desc if series_desc else ''}\n"
            f"Tiêu đề video: {topic.get('title', '')}\nCâu mở đầu: {topic.get('hook') or '(chưa chọn)'}\n"
            f"Thời lượng mục tiêu: {fmt['dur_min']}–{fmt['dur_max']} giây, {fmt['scenes']} cảnh"
            f"{f', dàn ý hiện có ~{words} từ' if words else ''}.\n\nNỘI DUNG:\n{body}\n\n"
            f"PHONG CÁCH VẼ (\"template\" = đúng mã trước dấu →):\n{tpl}\n\n"
            f"GIỌNG ĐỌC (\"voice\" = đúng chuỗi trước dấu →):\n{voi}\n\n"
            f"NHẠC NỀN (\"music\" = đúng tên file trước dấu →, hoặc \"none\" nếu video nên không có nhạc):\n{mus}\n\n"
            "Cách chọn:\n"
            "- Ba lựa chọn phải hợp nhau thành một tông chung (vd. chủ đề vũ trụ/ban đêm → nền tối + nhạc huyền ảo; "
            "chủ đề vui/đời thường → giấy sáng + nhạc tươi; chủ đề nghiêm túc → tối giản + nhạc êm).\n"
            "- Giọng: Kể chuyện/Tự nhiên, rõ chữ thường hợp video giải thích khoa học; đừng chọn Tin tức nếu không phải bản tin. "
            "\"rate\": nhiều chữ so với thời lượng → +10%/+20%; nội dung khó cần nhấn → -10%; còn lại +0%.\n"
            "- Nhạc: chỉ làm nền dưới giọng — tránh bài quá ồn/hài khi nội dung nghiêm túc; ưu tiên bài dài hơn thời lượng video. "
            "\"music_volume\": low nếu lời đọc dày hoặc nội dung cần tập trung, medium thường dùng, high chỉ khi nhạc rất nhẹ.\n"
            "- Mỗi \"..._reason\": 1–2 câu tiếng Việt, nói vì sao hợp NỘI DUNG video này (không nói chung chung). "
            "\"summary\": 1 câu tóm tắt tông chung của video.")
    valid = {"template": {t["id"] for t in templates},
             "voice": {v["value"] for v in voices} or {"silent"},
             "music": {m["id"] for m in tracks} | {"none"}}
    names = {"template": "phong cách vẽ", "voice": "giọng đọc", "music": "nhạc nền"}
    prompt, out = base, {}
    for attempt in range(2):
        out, _prof = _run_claude(system, prompt, BUILD_SUGGEST_SCHEMA, timeout=BUILD_SUGGEST_TIMEOUT_S, model=model)
        bad = [k for k in valid if str(out.get(k) or "").strip() not in valid[k]]
        if not bad:
            break
        prompt = base + "\n\nLần trước bạn chọn sai (không có trong danh sách): " + \
            "; ".join(f"{names[k]} “{out.get(k)}”" for k in bad) + ". Chỉ được chọn đúng chuỗi có trong danh sách."
    res = {"summary": str(out.get("summary") or "").strip()[:400], "invalid": []}
    for k in valid:
        v = str(out.get(k) or "").strip()
        res[k] = v if v in valid[k] else None
        if res[k] is None:
            res["invalid"].append(names[k])
        res[k + "_reason"] = str(out.get(k + "_reason") or "").strip()[:500] if res[k] else ""
    res["rate"] = out.get("rate") if out.get("rate") in _RATES else "+0%"
    res["music_volume"] = out.get("music_volume") if out.get("music_volume") in ("low", "medium", "high") else "medium"
    if res["music"] is None:
        res["music_reason"] = ""
    if all(res[k] is None for k in valid):
        raise ChatError(502, "AI không chọn được mục nào có trong danh sách — thử lại.")
    return res


def A_strip(text):
    from render import voicetags as T
    return T.strip(text)


OUTLINE_CHAT_TIMEOUT_S = 300
OUTLINE_CHAT_SCHEMA = {
    "type": "object",
    "properties": {
        "reply": {"type": "string"},
        "changed": {"type": "boolean"},
        "scenes": {"type": "array", "maxItems": 45, "items": SCENE_SCHEMA},
    },
    "required": ["reply", "changed"],
}


def revise_outline(topic, fmt, scenes, history, series_name="", series_desc="", model=None):
    """Trao đổi với AI về dàn ý ở màn Tạo video. `scenes` = dàn ý hiện tại (có thể rỗng),
    `history` = [{role: user|ai, text}] (tin cuối là yêu cầu mới của người dùng).
    Trả (reply, scenes_mới | None). None = AI chỉ trả lời/góp ý, không đổi dàn ý.
    AI đổi dàn ý mà sai số cảnh → hỏi lại 1 lần; vẫn sai → ChatError (không âm thầm sai định dạng)."""
    from render import auto as A
    fmt = A.norm_format(fmt)
    wmin, wmax = A.word_range(fmt)
    system = system_prompt([], []).split("Các tập đã có trong các series")[0] + \
        ("Bây giờ bạn là biên kịch đang cùng người làm video chỉnh DÀN Ý của một video. "
         "Trả về JSON đúng schema, không giải thích thêm.")
    cur = "\n".join(f"Cảnh {i + 1} — {s.get('title', '')}\n  Lời đọc: {s.get('text', '')}\n"
                     f"  Caption: {s.get('caption', '')}\n  Hình vẽ: {s.get('visual', '')}"
                     for i, s in enumerate(scenes or [])) or "(chưa có dàn ý — viết mới nếu người dùng yêu cầu)"
    talk = "\n".join(("Người làm: " if m.get("role") == "user" else "Bạn: ") + str(m.get("text") or "")[:1500]
                      for m in (history or [])[-12:])
    prompt = (f"Series: {series_name or '(không rõ)'}{' — ' + series_desc if series_desc else ''}\n"
              f"Tiêu đề video: {topic.get('title', '')}\n"
              f"Câu mở đầu đang chọn: {topic.get('hook') or '(chưa chọn)'}\n"
              f"Định dạng: ĐÚNG {fmt['scenes']} cảnh, tổng lời đọc {wmin}–{wmax} từ "
              f"(video {fmt['dur_min']}–{fmt['dur_max']} giây).\n\n"
              f"DÀN Ý HIỆN TẠI:\n{cur}\n\nHỘI THOẠI (tin cuối là yêu cầu mới):\n{talk}\n\n"
              "Cách trả lời:\n"
              "- \"reply\": tiếng Việt, ngắn gọn (1–4 câu): trả lời câu hỏi, góp ý thẳng, hoặc nói rõ đã sửa gì.\n"
              "- Nếu người làm muốn sửa/viết lại (dù chỉ 1 cảnh): \"changed\": true và \"scenes\" là TOÀN BỘ dàn ý mới "
              f"ĐÚNG {fmt['scenes']} cảnh (giữ nguyên các cảnh không bị yêu cầu đổi, nối mạch lại cho tự nhiên; "
              "title IN HOA, caption ≤ 60 ký tự, visual 1–3 câu khớp lời đọc).\n"
              "- Nếu chỉ hỏi/bàn, chưa yêu cầu sửa: \"changed\": false, \"scenes\": [].\n"
              "- Kiến thức phải đúng; không bịa số liệu. Không chắc thì nói rõ trong reply."
              + _tag_rules(keep_existing=True))
    base = prompt
    for attempt in range(2):
        out, _prof = _run_claude(system, prompt, OUTLINE_CHAT_SCHEMA, timeout=OUTLINE_CHAT_TIMEOUT_S, model=model)
        reply = str(out.get("reply") or "").strip()[:2000] or "Đã xong."
        if not out.get("changed"):
            return reply, None
        new = norm_scenes(out.get("scenes"))
        if new and len(new) == fmt["scenes"]:
            return reply, new
        last = len(new or [])
        prompt = base + f"\n\nLần trước bạn trả {last} cảnh — dàn ý mới phải ĐÚNG {fmt['scenes']} cảnh."
    raise ChatError(502, f"AI sửa dàn ý thành {last} cảnh thay vì {fmt['scenes']} cảnh — thử lại.")


# ---------------- AI lập danh sách tập cho series ----------------
PLAN_TIMEOUT_S = 300
PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "note": {"type": "string"},
        "episodes": {
            "type": "array", "maxItems": 40,
            "items": SCHEMA["properties"]["proposals"]["items"],
        },
    },
    "required": ["episodes"],
}


def plan_episodes(series_name, description, count=10, existing_titles=(), titles=None):
    """Lập `count` tập mới cho series (titles=None), hoặc điền câu mở đầu + 3 ý chính
    cho đúng các tiêu đề cho sẵn (titles=[...], giữ nguyên tiêu đề và thứ tự)."""
    name = str(series_name or "").strip()[:80] or "Series mới"
    desc = str(description or "").strip()[:1500]
    have = "\n".join(f"- {t}" for t in list(existing_titles)[:200]) or "- (chưa có)"
    system = system_prompt([], []).split("Các tập đã có trong các series")[0] + \
        "Bây giờ bạn lập danh sách tập cho một series. Trả về JSON đúng schema, không giải thích thêm."
    if titles:
        titles = [str(t).strip()[:120] for t in titles if str(t).strip()][:40]
        if not titles:
            raise ChatError(400, "Chưa có tiêu đề nào để điền")
        listed = "\n".join(f"{i}. {t}" for i, t in enumerate(titles, 1))
        prompt = (f"Series: {name}\nMô tả: {desc or '(không có)'}\n\n"
                  f"Điền câu mở đầu (hook) và đúng 3 ý chính cho TỪNG tiêu đề dưới đây. "
                  f"Giữ nguyên tiêu đề, giữ nguyên thứ tự, đủ {len(titles)} tập:\n{listed}\n\n"
                  f"\"note\": 1 câu nếu có tiêu đề sai kiến thức hoặc khó làm, để trống nếu ổn.")
    else:
        count = max(1, min(40, int(count or 10)))
        prompt = (f"Series: {name}\nMô tả của người làm: {desc or '(không có)'}\n\n"
                  f"Lập đúng {count} tập MỚI cho series này. Thứ tự từ dễ tới khó, tập liền nhau "
                  f"nối mạch, không trùng nhau và không trùng các tập đã có:\n{have}\n\n"
                  f"\"note\": 1–2 câu về cách sắp xếp danh sách.")
    out, _ = _run_claude(system, prompt, PLAN_SCHEMA, timeout=PLAN_TIMEOUT_S)
    eps = [p for p in (_norm_proposal(x) for x in out.get("episodes") or [] if isinstance(x, dict)) if p]
    if titles:  # bám đúng tiêu đề người dùng dán, kể cả khi AI lỡ sửa chữ
        eps = [dict(e, title=t) for e, t in zip(eps, titles)] + \
              [{"title": t, "hook": "", "ideas": []} for t in titles[len(eps):]]
    return {"episodes": eps, "note": str(out.get("note") or "").strip()}
