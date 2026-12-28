"""Nhập kịch bản có sẵn (Hoang 12/11/2026: "AI gen đúng theo dàn ý user đã cung cấp mới đúng").

Kịch bản dán vào thường có: tiêu đề, thời lượng ("120 giây", "Thời lượng 2 phút"), phần LỜI THOẠI
voice-over liền một khối, và phần PHÂN CẢNH ("Cảnh 1 – Câu hỏi mở đầu", "00:00–00:12", "- Hình ảnh: …",
"- Chữ: …", "- Chuyển động: …", "- Cảm xúc: …"). Module này đọc cấu trúc đó BẰNG CODE:
  - số cảnh, tên cảnh, mốc thời gian, hình ảnh, chữ trên màn hình giữ đúng như người dùng viết;
  - lời đọc giữ NGUYÊN VĂN; chỉ việc chia câu nào thuộc cảnh nào là cần suy luận → Claude chỉ trả về
    số thứ tự câu bắt đầu mỗi cảnh (không viết lại chữ nào), code ghép lại nên không thể sai lời;
    Claude lỗi → chia theo mốc thời gian của từng cảnh (tỉ lệ số chữ).
Cảnh có lời đọc riêng ("- Lời đọc: …"/"- Lời thoại: …") thì dùng thẳng, không cần chia.

v2.4 (Hoang 13/11/2026: phim tài liệu 35–45 cảnh, 4–6 phút) — còn đọc được kịch bản chia PHẦN:
"Phần N. … (0:00–0:35)", trong mỗi phần các cảnh dạng "Cảnh 01 – …", "06. Tên cảnh", dòng bảng
"11<tab>Nội dung<tab>6 giây", "Cảnh 37: …", dòng mô tả + "7 giây" dưới tên cảnh, và một khối "Lời dẫn:"
riêng của phần đó → lời dẫn của phần nào chỉ chia cho các cảnh của phần đó.
"""
import re
from concurrent.futures import ThreadPoolExecutor

from render.auto import MAX_SCENES, MIN_SCENES

_SCENE = re.compile(r"^\s*(?:#+\s*)?(?:cảnh|canh|scene|phân cảnh)\s*(\d{1,2})\s*(?:[–—:\-.)]\s*(.*))?$", re.I)
_TIME = re.compile(r"(\d{1,2}):(\d{2})\s*[–—\-]+\s*(\d{1,2}):(\d{2})")
_SECTION = re.compile(r"^\s*(?:#+\s*)?(\d{1,2})[.)]\s+\S")
_VO_HEAD = re.compile(r"lời thoại|lời đọc|voice[\s-]*over|bản đọc|lời dẫn|thuyết minh", re.I)
_SCENES_HEAD = re.compile(r"phân cảnh|phan canh|storyboard|kịch bản hình|timeline", re.I)
_BULLET = re.compile(r"^\s*[-•*+]\s*([^:：]{1,40})[:：]\s*(.*)$")
_PART = re.compile(r"^\s*(?:#+\s*)?(?:phần|phan|part|chương)\s+(\d{1,2}|[ivx]+)\b[.:)\s–—-]*(.*)$", re.I)
_VO_LINE = re.compile(r"^\s*(?:#+\s*)?(?:lời dẫn|lời thoại|lời đọc|voice[\s-]*over|thuyết minh)\s*[:：]?\s*(.*)$", re.I)
_ROW = re.compile(r"^(\d{1,2})[.)]?\t+(.+?)(?:\t+(\d+(?:[.,]\d+)?)\s*(?:giây|s))?\s*$")
_SECS_LINE = re.compile(r"^(\d+(?:[.,]\d+)?)\s*(?:giây|s)$", re.I)
_TITLE = re.compile(r"(?:^|\s)(?:kịch bản|kich ban|tiêu đề video|title)(?:\s+[^\s:：]+){0,2}\s*[:：]\s*(.+)$", re.I)


def _clean_quote(s):
    s = s.strip()
    if s[-1:] == "." and s[-2:-1] in ('"', "”"):   # "CHỮ". → CHỮ
        s = s[:-1]
    return s.strip('"“”').strip()


def _secs(m, i):
    return int(m.group(i)) * 60 + int(m.group(i + 1))


def _duration(text):
    head = text[:1500]
    m = re.search(r"thời lượng[^\n\d]{0,20}(\d+(?:[.,]\d+)?)\s*(phút|giây|s\b)", head, re.I)
    if not m:
        m = re.search(r"(\d+(?:[.,]\d+)?)\s*(phút|giây)\b", head, re.I)
    if not m:
        return None
    v = float(m.group(1).replace(",", "."))
    return int(round(v * 60 if m.group(2).lower() == "phút" else v))


def _is_subheader(line):
    """Dòng tiêu đề phụ trong phần lời thoại (vd "BẢN ĐỌC DÀNH CHO AI VOICE / TTS") — không đọc."""
    s = line.strip()
    letters = [c for c in s if c.isalpha()]
    if not letters:
        return True
    upper = sum(c.isupper() for c in letters) / len(letters)
    return upper > 0.85 and not re.search(r"[.?!…\"”]$", s) and bool(re.search(r"voice|tts|bản đọc|lời thoại|lời đọc", s, re.I))


def parse(text):
    """Đọc cấu trúc kịch bản. Trả dict; scenes rỗng nếu không thấy phần phân cảnh."""
    lines = (text or "").replace("\r\n", "\n").split("\n")
    title = ""
    for ln in lines:
        m = _TITLE.search(ln)
        if m:
            title = _clean_quote(m.group(1))
            break
    if not title:
        title = next((_clean_quote(ln) for ln in lines if ln.strip()), "")[:150]

    # Chia khối theo mục lớn "1. …", "2. …" (hoặc "Phần 1. …", mỗi phần có "Lời dẫn:" riêng)
    vo_lines, scenes, extras, mode, cur = [], [], [], None, None
    parts, part = [], None   # part = {"vo": [...], "end": giây} — kịch bản chia phần

    def new_scene(n, title):
        sc = {"n": n, "title": _clean_quote(title or ""), "start": None, "end": None, "secs": None,
              "visual": [], "caption": "", "text": "", "notes": [], "part": len(parts) - 1 if parts else None}
        scenes.append(sc)
        return sc

    for ln in lines:
        s = ln.strip()
        pm = _PART.match(s)
        if pm and len(s) < 150:
            part = {"vo": [], "end": None}
            tm = _TIME.search(s)
            if tm:
                part["end"] = _secs(tm, 3)
            parts.append(part)
            mode, cur = "part", None
            continue
        vm = _VO_LINE.match(s)
        if vm and len(s) < 40 and not _SCENE.match(s):
            mode, cur = "vo", None
            if vm.group(1).strip():
                (part["vo"] if part is not None else vo_lines).append(vm.group(1).strip())
            continue
        sm = _SCENE.match(s)
        sec = _SECTION.match(s) if not sm else None
        last_n = scenes[-1]["n"] if scenes else 0
        rm = _ROW.match(ln.strip(" ")) if not sm else None
        if rm and int(rm.group(1)) == last_n + 1 and mode in ("scenes", "part", "vo") and (parts or mode == "scenes"):
            cur = new_scene(int(rm.group(1)), rm.group(2).strip())
            if rm.group(3):
                cur["secs"] = float(rm.group(3).replace(",", "."))
            mode = "scenes"
            continue
        if sec and parts and int(sec.group(1)) == last_n + 1 and len(s) < 80 \
                and not _VO_HEAD.search(s) and not _SCENES_HEAD.search(s):
            cur, mode = new_scene(int(sec.group(1)), re.sub(r"^\s*(?:#+\s*)?\d{1,2}[.)]\s*", "", s)), "scenes"
            continue
        if sec:
            if _VO_HEAD.search(s):
                mode = "vo"
            elif _SCENES_HEAD.search(s):
                mode = "scenes"
            else:
                mode = "extra"
                extras.append(s)
            cur = None
            continue
        if sm and (mode != "vo" or len(s) < 80):
            mode = "scenes"
            st = sm.group(2) or ""
            cur = new_scene(int(sm.group(1)), st if len(st) <= 80 else "")
            if len(st) > 80:   # "Cảnh 37: <mô tả dài>" → mô tả là hình ảnh, tên cảnh = câu đầu
                cur["visual"].append(st)
                cur["title"] = _clean_quote(re.split(r"(?<=[.:;])\s", st)[0])[:80]
            continue
        if mode == "vo":
            if s and not _is_subheader(s):
                s = re.sub(r'^["“]|["”]$', "", s).strip()   # ngoặc kép bao cả đoạn lời dẫn
                if s:
                    (part["vo"] if part is not None else vo_lines).append(s)
            continue
        if mode == "scenes" and cur is not None:
            if not s or re.fullmatch(r"\d{1,3}", s) or re.match(r"(?:cảnh|scene)\s*\t", s, re.I):
                continue   # số lẻ loi / dòng tiêu đề bảng "Cảnh<tab>Nội dung"
            sm2 = _SECS_LINE.match(s)
            if sm2 and cur["secs"] is None:
                cur["secs"] = float(sm2.group(1).replace(",", "."))
                continue
            tm = _TIME.search(s)
            if tm and cur["start"] is None and len(s) < 30:
                cur["start"], cur["end"] = _secs(tm, 1), _secs(tm, 3)
                continue
            bm = _BULLET.match(s)
            if bm:
                key, val = bm.group(1).strip().lower(), bm.group(2).strip()
                if key.startswith(("lời đọc", "lời thoại", "voice", "thoại", "lời dẫn")):
                    cur["text"] = (cur["text"] + " " + _clean_quote(val)).strip()
                elif key.startswith(("chữ", "text", "tiêu đề", "chữ xuất hiện", "chữ cuối")):
                    cur["caption"] = _clean_quote(val)
                elif key.startswith(("hình", "chuyển động", "cảnh", "góc", "bố cục")):
                    cur["visual"].append(val)
                else:   # cảm xúc, nhạc, âm thanh… → ghi chú (gửi kèm cho AI vẽ, không đọc)
                    cur["notes"].append(f"{bm.group(1).strip()}: {val}")
            elif s.startswith(("-", "•", "*")):
                item = s.lstrip("-•*+ ").strip()
                if re.match(r"(nhạc|âm thanh|tiếng|sfx|giọng|đây là đoạn)", item, re.I):
                    cur["notes"].append(item)
                else:
                    cur["visual"].append(item)
            elif not cur["title"] and len(s) < 80:
                cur["title"] = _clean_quote(s)
            elif parts and "\t" not in ln:   # dòng mô tả dưới tên cảnh (kịch bản chia phần)
                cur["visual"].append(s)
            continue
        if mode == "extra" and s:
            extras.append(s)

    # Lời thoại không có tiêu đề mục riêng: lấy các đoạn văn trước phần phân cảnh (bỏ dòng bảng thông số)
    if not vo_lines and scenes and not any(sc["text"] for sc in scenes):
        first_scene_idx = next(i for i, ln in enumerate(lines) if _SCENE.match(ln.strip()))
        for ln in lines[1:first_scene_idx]:
            s = ln.strip()
            if len(s) > 25 and re.search(r"[.?!…]", s) and "\t" not in ln and not re.search(r"\s{3,}", ln):
                vo_lines.append(s)

    part_ends = [pt["end"] for pt in parts if pt["end"]]
    dur = max(part_ends) if part_ends else _duration(text)
    ends = [sc["end"] for sc in scenes if sc["end"]]
    if not dur and ends:
        dur = max(ends)
    for sc in scenes:
        sc["visual"] = " ".join(v for v in sc["visual"] if v)
        if not sc["title"]:
            sc["title"] = f"Cảnh {sc['n']}"
    if parts and not vo_lines:
        vo_lines = [ln for pt in parts for ln in pt["vo"]]
    return {"title": title, "duration_s": dur, "voiceover": "\n".join(vo_lines), "scenes": scenes,
            "extras": "\n".join(extras).strip(), "parts": [{"vo": "\n".join(pt["vo"])} for pt in parts]}


def sentences(vo):
    """Tách lời thoại thành câu, giữ nguyên chữ (chỉ chuẩn hoá khoảng trắng)."""
    out = []
    for para in [p.strip() for p in vo.split("\n") if p.strip()]:
        parts = re.split(r"(?<=[.!?…])\s+(?=[\"“'(]?[A-ZÀ-ỸĐ0-9])", " ".join(para.split()))
        out += [p for p in parts if p]
    return out


def _by_time(sents, scenes, dur):
    """Chia câu theo mốc thời gian từng cảnh (tỉ lệ số chữ ~ thời gian đọc)."""
    n = len(scenes)
    if all(sc["start"] is not None for sc in scenes) and dur:
        bounds = [sc["start"] / max(1, dur) for sc in scenes]
    elif all(sc.get("secs") for sc in scenes):
        tot, acc, bounds = sum(sc["secs"] for sc in scenes), 0, []
        for sc in scenes:
            bounds.append(acc / tot)
            acc += sc["secs"]
    else:
        bounds = [i / n for i in range(n)]
    words = [len(s.split()) for s in sents]
    tot = max(1, sum(words))
    mids, acc = [], 0
    for w in words:
        mids.append((acc + w / 2) / tot)
        acc += w
    starts = []
    for k in range(n):
        idx = next((i for i, m in enumerate(mids) if m >= bounds[k]), len(sents) - 1)
        lo = (starts[-1] + 1) if starts else 0
        starts.append(max(lo, min(idx, len(sents) - (n - k))))
    return starts


def _by_ai(sents, scenes, model=None):
    from render import ideas_chat as IC
    n = len(scenes)
    lines = ["Lời thoại đã đánh số câu:"] + [f"[{i + 1}] {s}" for i, s in enumerate(sents)]
    lines.append(f"\nPhân cảnh của tác giả ({n} cảnh, theo thứ tự):")
    for i, sc in enumerate(scenes):
        t = f" ({sc['start']}s–{sc['end']}s)" if sc["start"] is not None else (f" (~{sc['secs']:g}s)" if sc.get("secs") else "")
        lines.append(f"Cảnh {i + 1}: {sc['title']}{t}. Hình: {sc['visual'][:300]}. Chữ: {sc['caption']}")
    system = ("Bạn chia lời thoại voice-over (đã đánh số câu) vào đúng các cảnh tác giả đã phân, theo thứ tự. "
              "Mỗi cảnh nhận một đoạn câu LIÊN TIẾP khớp nghĩa với hình ảnh và mốc thời gian của cảnh đó. "
              f"Trả về starts: mảng đúng {n} số — số thứ tự câu bắt đầu mỗi cảnh; phần tử đầu là 1, tăng dần, "
              f"mỗi cảnh ít nhất 1 câu, phần tử cuối ≤ {len(sents)}. Không viết lại hay thêm bớt câu nào.")
    schema = {"type": "object", "properties": {"starts": {"type": "array", "items": {"type": "integer"}}},
              "required": ["starts"]}
    out, _ = IC._run_claude(system, "\n".join(lines), schema, timeout=180, model=model)
    st = [int(x) - 1 for x in out.get("starts") or []]
    ok = (len(st) == n and st[0] == 0 and all(b > a for a, b in zip(st, st[1:])) and st[-1] < len(sents))
    if not ok:
        raise ValueError(f"AI chia câu không hợp lệ: {out.get('starts')}")
    return st


def _assign(sents, scenes, dur, model, use_ai, warnings, label=""):
    """Chia câu (nguyên văn) cho các cảnh: đúng số câu = số cảnh → 1 câu/cảnh; không thì AI → mốc thời gian."""
    n = len(scenes)
    starts, how = None, "time"
    if len(sents) == n:
        starts, how = list(range(n)), "1:1"
    elif use_ai:
        try:
            starts, how = _by_ai(sents, scenes, model), "ai"
        except Exception as e:  # noqa — AI lỗi thì chia theo thời gian, vẫn giữ nguyên văn
            warnings.append(f"{label}AI chưa chia được câu theo cảnh ({str(e)[:160]}) — đã chia theo thời lượng cảnh.")
    if starts is None:
        starts = _by_time(sents, scenes, dur)
    for k, sc in enumerate(scenes):
        end = starts[k + 1] if k + 1 < n else len(sents)
        sc["text"] = " ".join(sents[starts[k]:end])
    return how


def _split_parts(p, scenes, model, use_ai, warnings):
    """Kịch bản chia phần: lời dẫn phần nào chia cho cảnh của phần đó (các phần chạy song song).
    False nếu không áp dụng được (không có phần, phần thiếu lời dẫn / ít câu hơn số cảnh)."""
    parts = p.get("parts") or []
    if len(parts) < 2 or any(sc["part"] is None for sc in scenes):
        return False
    jobs = []
    for i, pt in enumerate(parts):
        group = [sc for sc in scenes if sc["part"] == i]
        sents = sentences(pt["vo"])
        if not group and not sents:
            continue
        if len(sents) < len(group) or (sents and not group):
            return False
        jobs.append((i, sents, group))
    with ThreadPoolExecutor(max_workers=4) as ex:
        list(ex.map(lambda j: _assign(j[1], j[2], None, model, use_ai, warnings, f"Phần {j[0] + 1}: "), jobs))
    return True


def build(text, model=None, use_ai=True):
    """Kịch bản dán vào → {title, format, scenes:[{title,text,visual,caption}], split, warnings, extras}.
    ValueError (tiếng Việt) khi không đọc được."""
    p = parse(text)
    scenes, warnings = p["scenes"], []
    if not scenes:
        raise ValueError("Không thấy phần phân cảnh (các dòng “Cảnh 1 – …”, “Cảnh 2 – …”). "
                         "Kịch bản cần có danh sách cảnh để tool giữ đúng dàn ý của bạn.")
    if len(scenes) > MAX_SCENES:
        raise ValueError(f"Kịch bản có {len(scenes)} cảnh — tool dựng tối đa {MAX_SCENES} cảnh. Gộp bớt cảnh rồi dán lại.")
    if len(scenes) < MIN_SCENES:
        raise ValueError(f"Kịch bản chỉ có {len(scenes)} cảnh — cần ít nhất {MIN_SCENES} cảnh.")
    split = "per_scene"
    if not all(sc["text"] for sc in scenes) and _split_parts(p, scenes, model, use_ai, warnings):
        split = "parts"
    elif not all(sc["text"] for sc in scenes):
        sents = sentences(p["voiceover"])
        if len(sents) < len(scenes):
            raise ValueError("Không tìm thấy đủ lời thoại voice-over để chia cho các cảnh (cần mục “Lời thoại”/"
                             "“Voice-over”, hoặc dòng “- Lời đọc: …” trong từng cảnh).")
        starts = None
        if use_ai:
            try:
                starts, split = _by_ai(sents, scenes, model), "ai"
            except Exception as e:  # noqa — AI lỗi thì chia theo thời gian, vẫn giữ nguyên văn
                warnings.append(f"AI chưa chia được câu theo cảnh ({str(e)[:160]}) — đã chia theo mốc thời gian.")
        if starts is None:
            starts, split = _by_time(sents, scenes, p["duration_s"]), "time"
        for k, sc in enumerate(scenes):
            end = starts[k + 1] if k + 1 < len(scenes) else len(sents)
            sc["text"] = " ".join(sents[starts[k]:end])
    dur = p["duration_s"] or int(sum(len(sc["text"].split()) for sc in scenes) / 2.5)
    fmt = {"scenes": len(scenes), "dur_min": max(15, int(round(dur * 0.9))), "dur_max": max(20, int(round(dur * 1.1)))}
    out = []
    for sc in scenes:
        vis = sc["visual"]
        if sc["notes"]:
            vis = (vis + " (" + "; ".join(sc["notes"]) + ")").strip()
        o = {"title": sc["title"][:120], "text": sc["text"][:1200]}
        if vis:
            o["visual"] = vis[:600]
        if sc["caption"]:
            o["caption"] = sc["caption"][:120]
        out.append(o)
    return {"title": p["title"], "format": fmt, "scenes": out, "split": split, "warnings": warnings,
            "extras": p["extras"][:3000], "duration_s": dur}
