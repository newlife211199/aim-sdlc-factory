#!/usr/bin/env python3
"""Auto pipeline step 1-2: script + Scene DSL from a topic.

Day 3 (Moon) has a hand-written script (based on the 3 key ideas in the
30-day plan); other topics get a template script built from their hook +
ideas, always 6 scenes, always 130-150 words target. Scene DSL shapes are
generic (moon phases / earth / sun / waves) — the Moon topic gets real
moon-phase shapes, others get a sensible generic set.
"""
import json
import re
import unicodedata


def cap1(s):
    """Viết hoa chữ cái đầu, giữ nguyên phần còn lại (không làm hỏng tên riêng)."""
    s = (s or "").strip()
    return s[:1].upper() + s[1:]


def low1(s):
    """Hạ chữ cái đầu để ghép giữa câu, trừ khi từ đầu là tên riêng/viết tắt
    (từ thứ 2 cũng viết hoa, vd "Vua Hùng", "Mặt Trăng", "AI")."""
    s = (s or "").strip()
    w = s.split()
    if len(w) > 1 and w[1][:1].isupper() or (w and w[0].isupper() and len(w[0]) > 1):
        return s
    return s[:1].lower() + s[1:]

MOON_SCRIPT = [
    {"title": "MẶT TRĂNG LÚC TRÒN LÚC KHUYẾT?", "text": "Mặt Trăng không tự đổi hình. Thứ thay đổi chỉ là phần Mặt Trăng được Mặt Trời chiếu sáng mà ta nhìn thấy từ Trái Đất.", "caption": "Mặt Trăng không tự đổi hình"},
    {"title": "CHU KỲ 29,5 NGÀY", "text": "Mặt Trăng quay quanh Trái Đất hết 29,5 ngày. Trong hành trình đó, góc giữa Mặt Trời, Trái Đất và Mặt Trăng thay đổi.", "caption": "29,5 ngày cho một vòng"},
    {"title": "TRĂNG NON", "text": "Trăng non khi Mặt Trăng ở giữa Trái Đất và Mặt Trời. Mặt tối quay về phía ta, nên ta không thấy gì.", "caption": "Trăng non: mặt tối quay về ta"},
    {"title": "TRĂNG LỚN DẦN", "text": "Rồi ta thấy trăng lưỡi liềm, rồi trăng bán nguyệt. Phần sáng lớn dần mỗi đêm, như ai đó đang mở đèn từ từ.", "caption": "Phần sáng lớn dần mỗi đêm"},
    {"title": "TRĂNG TRÒN", "text": "Đến trăng tròn, Mặt Trăng ở phía đối diện Mặt Trời. Cả mặt hướng về Trái Đất được chiếu sáng, nên ta thấy một vòng tròn sáng rực.", "caption": "Trăng tròn: sáng rực cả bầu trời"},
    {"title": "NHỚ NHÉ!", "text": "Nhớ nhé: Mặt Trăng lúc tròn lúc khuyết vì góc chiếu sáng thay đổi, không phải nó đổi hình. Bạn thích trăng nào hơn?", "caption": "Góc sáng đổi, không phải Trăng đổi hình"},
]

MOON_SHAPES = [
    [{"kind": "moon", "cx": 540, "cy": 700, "r": 180, "lit": 0.5},
     {"kind": "text", "x": 90, "y": 1000, "text": "Trăng không tự đổi hình", "size": 56}],
    [{"kind": "earth", "cx": 350, "cy": 700, "r": 140, "continents": [(300, 660, 380, 720), (320, 760, 400, 820)]},
     {"kind": "moon", "cx": 800, "cy": 700, "r": 90, "lit": 0.5},
     {"kind": "arrow", "x0": 480, "y0": 700, "x1": 680, "y1": 700},
     {"kind": "text", "x": 90, "y": 1000, "text": "29,5 ngày một vòng", "size": 56}],
    [{"kind": "sun", "cx": 250, "cy": 600, "r": 80},
     {"kind": "earth", "cx": 540, "cy": 700, "r": 120, "continents": [(500, 660, 570, 710)]},
     {"kind": "moon", "cx": 830, "cy": 700, "r": 80, "lit": 0.0},
     {"kind": "text", "x": 90, "y": 1000, "text": "Mặt tối quay về phía ta", "size": 52}],
    [{"kind": "moon", "cx": 300, "cy": 700, "r": 90, "lit": 0.2},
     {"kind": "moon", "cx": 540, "cy": 700, "r": 90, "lit": 0.5},
     {"kind": "moon", "cx": 780, "cy": 700, "r": 90, "lit": 0.8},
     {"kind": "arrow", "x0": 400, "y0": 700, "x1": 450, "y1": 700},
     {"kind": "arrow", "x0": 640, "y0": 700, "x1": 690, "y1": 700}],
    [{"kind": "moon", "cx": 540, "cy": 650, "r": 190, "lit": 1.0}],
    [{"kind": "moon", "cx": 350, "cy": 650, "r": 110, "lit": 1.0},
     {"kind": "moon", "cx": 750, "cy": 650, "r": 110, "lit": 0.2},
     {"kind": "highlight", "text": "GÓC SÁNG ĐỔI, TRĂNG KHÔNG ĐỔI", "size": 48, "cx": 540, "y": 950}],
]


def word_count(scenes):
    from . import voicetags as T   # thẻ [nghỉ]/[cười]… không phải chữ đọc
    return sum(len(T.strip(s.get("text") or "").split()) for s in scenes)


# ---------------- Định dạng video (số cảnh + thời lượng) ----------------
# Mặc định của kênh: 6 cảnh, 45–60 giây. Series có định dạng riêng (series.format_json),
# từng video có thể đè (projects.format_json). Số từ suy ra từ thời lượng: 150 từ/phút.
DEFAULT_FORMAT = {"scenes": 6, "dur_min": 45, "dur_max": 60}
WORDS_PER_SEC = 2.5
MIN_SCENES, MAX_SCENES = 3, 45   # v2.4 (Hoang 13/11/2026): phim tài liệu 35–45 cảnh, 4–6 phút
MIN_DUR, MAX_DUR = 15, 600


def norm_format(f, base=None):
    """Chuẩn hoá {scenes, dur_min, dur_max}; thiếu trường nào lấy từ base (mặc định kênh)."""
    base = dict(base or DEFAULT_FORMAT)
    if isinstance(f, str):
        try:
            f = json.loads(f)
        except ValueError:
            f = None
    f = f if isinstance(f, dict) else {}

    def num(k, lo, hi):
        try:
            return max(lo, min(hi, int(round(float(f.get(k, base[k]))))))
        except (TypeError, ValueError):
            return base[k]
    scenes = num("scenes", MIN_SCENES, MAX_SCENES)
    dmin = num("dur_min", MIN_DUR, MAX_DUR)
    dmax = max(dmin + 5, num("dur_max", MIN_DUR, MAX_DUR))
    return {"scenes": scenes, "dur_min": dmin, "dur_max": min(MAX_DUR, dmax)}


def word_range(fmt):
    fmt = norm_format(fmt)
    # làm tròn .5 lên (giống Math.round bên giao diện), không làm tròn kiểu ngân hàng của round()
    return int(fmt["dur_min"] * WORDS_PER_SEC + 0.5), int(fmt["dur_max"] * WORDS_PER_SEC + 0.5)


def est_seconds(words):
    return round(words / WORDS_PER_SEC)


def template_fits(fmt):
    """Khuôn kịch bản có sẵn chỉ viết được 6 cảnh ~130–150 từ (≤ 60 giây)."""
    fmt = norm_format(fmt)
    return fmt["scenes"] == 6 and fmt["dur_max"] <= 60 and fmt["dur_min"] >= 40


def format_label(fmt):
    fmt = norm_format(fmt)
    a, b = word_range(fmt)
    return f"{fmt['scenes']} cảnh, {fmt['dur_min']}–{fmt['dur_max']} giây (~{a}–{b} từ)"


# Bảng màu luân phiên: mỗi cảnh một màu nhấn chính khác nhau → video không đơn điệu.
VISUAL_COLORS = ["cam", "xanh dương", "xanh lá", "đỏ", "tím", "vàng"]


def _parts(idea):
    """Tách một ý thành các thành phần riêng (để biết cần vẽ bao nhiêu hình)."""
    ps = [x.strip(" .") for x in re.split(r",\s|;| và | với | rồi | → | – | — ", idea or "") if x.strip(" .")]
    return ps[:4] or [idea or ""]


def short_title(ideas, i, default):
    """Tiêu đề cảnh = vài từ đầu của ý (in hoa) để dàn ý/kịch bản nói đúng nội dung chủ đề."""
    if i >= len(ideas) or not ideas[i].strip():
        return default
    head = re.split(r",\s|;| thì | vì | nên ", ideas[i].strip().rstrip("."))[0]
    return " ".join(head.split()[:6]).upper()


def scene_visuals(topic):
    """6 mô tả hình vẽ theo ĐÚNG nội dung chủ đề: số hình mỗi cảnh phụ thuộc số thành phần
    của ý, mỗi cảnh một màu nhấn khác nhau, bố cục thay đổi (hình lớn / so sánh / chuỗi / sơ đồ)."""
    title = topic.get("title", "").rstrip("?")
    hook = topic.get("hook", "")
    ideas = (topic.get("ideas", []) or [])[:3]
    C = VISUAL_COLORS
    out = [f"Một hình lớn ở giữa minh hoạ trực tiếp \u201c{title}\u201d (vẽ đúng vật/hiện tượng được nhắc), "
           f"thêm dấu hỏi lớn màu {C[0]}; nhân vật hoặc vật thể phụ phản ứng với câu hỏi: {hook}"]
    layouts = ["hai hình đặt cạnh nhau để so sánh, có mũi tên giữa", "chuỗi các bước nối bằng mũi tên từ trái sang phải",
               "một hình lớn ở giữa có các nhãn chữ chỉ vào từng bộ phận"]
    for i, idea in enumerate(ideas):
        ps = _parts(idea)
        col = C[(i + 1) % len(C)]
        if len(ps) >= 2:
            items = "; ".join(f"hình {j + 1}: {x}" for j, x in enumerate(ps))
            out.append(f"{len(ps)} hình minh hoạ riêng, mỗi hình một ý ({items}), bố cục {layouts[i % 3]}; "
                       f"màu nhấn {col}, mỗi hình có nhãn chữ ngắn.")
        else:
            out.append(f"1 hình lớn vẽ đúng ý \u201c{idea}\u201d, kèm 2–3 nhãn chữ chỉ vào chi tiết quan trọng, "
                       f"có mũi tên nhấn; màu nhấn {col}.")
    while len(out) < 4:
        out.append(f"Hình minh hoạ cận cảnh một chi tiết của \u201c{title}\u201d, màu nhấn {C[len(out) % len(C)]}.")
    n = len(ideas) or 3
    out.append(f"Sơ đồ gộp {n} ý thành 1 kết luận: {n} hình nhỏ (mỗi hình tượng trưng một ý ở các cảnh trước) "
               f"cùng mũi tên dồn về một hình kết quả ở giữa; màu nhấn {C[4]}.")
    out.append(f"Nhân vật que đang suy nghĩ hoặc giơ tay hỏi, kèm dấu hỏi và biểu tượng của \u201c{title}\u201d; "
               f"màu nhấn {C[5]}.")
    return out


def build_script(topic):
    """Returns (scenes, source). scenes: [{title, text, caption}]."""
    # Kịch bản viết tay chỉ cho đúng chủ đề Mặt Trăng (Ngày 3 series khoa học) —
    # không dựa vào số ngày vì series khác cũng có tập 3.
    if "mặt trăng lúc tròn lúc khuyết" in unicodedata.normalize("NFC", topic.get("title", "")).lower():
        scenes = [dict(s) for s in MOON_SCRIPT]
        return scenes, "handwritten_day3"
    hook = topic.get("hook", "")
    ideas = topic.get("ideas", []) or []
    title = topic.get("title", "")
    scenes = [
        {"title": title.upper(), "text": f"{hook} Hôm nay, mình giải thích ngắn gọn trong một phút nhé.",
         "caption": hook},
        {"title": short_title(ideas, 0, "Ý THỨ NHẤT"), "text": f"Đầu tiên: {ideas[0] if len(ideas) > 0 else 'hiện tượng này có nguyên nhân rõ ràng'} — đó là chìa khóa để hiểu cả câu chuyện.",
         "caption": ideas[0] if len(ideas) > 0 else title},
        {"title": short_title(ideas, 1, "Ý THỨ HAI"), "text": f"Tiếp theo: {ideas[1] if len(ideas) > 1 else 'hãy nhìn kỹ hơn một chút'} — và điều này giải thích vì sao ta thấy nó mỗi ngày.",
         "caption": ideas[1] if len(ideas) > 1 else title},
        {"title": short_title(ideas, 2, "Ý THỨ BA"), "text": f"Cuối cùng: {ideas[2] if len(ideas) > 2 else 'mọi mảnh ghép khớp lại với nhau'} — ba ý này gộp lại là toàn bộ câu trả lời.",
         "caption": ideas[2] if len(ideas) > 2 else title},
        {"title": "TÓM LẠI", "text": f"Tóm lại: {low1(title)} không phải điều bí ẩn. Chỉ cần nhớ ba ý vừa rồi, bạn đã hiểu hơn rất nhiều người.",
         "caption": "Ba ý — một câu trả lời"},
        {"title": "NHỚ NHÉ!", "text": f"Nhớ nhé: {low1(title)} — hiểu rồi thì khó quên lắm. Bạn còn thắc mắc gì về chủ đề này? Bình luận cho mình biết nhé!",
         "caption": "Bạn còn thắc mắc gì?"},
    ]
    for sc, v in zip(scenes, scene_visuals(topic)):
        sc["visual"] = v
    return scenes, "template"


def build_dsl(topic, scenes):
    """Attach shapes to scenes. Returns list of scene dicts with 'shapes'."""
    out = []
    # Hình pha Mặt Trăng cho mọi chủ đề nói về Mặt Trăng (không dựa số ngày)
    if "mặt trăng" in unicodedata.normalize("NFC", topic.get("title", "")).lower() and len(scenes) == len(MOON_SHAPES):
        for i, s in enumerate(scenes):
            d = dict(s)
            d["shapes"] = MOON_SHAPES[i]
            out.append(d)
        return out
    generic = [
        [{"kind": "text", "x": 90, "y": 600, "text": "?", "size": 220, "color": [230, 126, 34]}],
        [{"kind": "sun", "cx": 540, "cy": 650, "r": 110}],
        [{"kind": "earth", "cx": 540, "cy": 700, "r": 160, "continents": [(480, 650, 570, 720), (500, 770, 600, 840)]}],
        [{"kind": "waves", "ys": [600, 700, 800]}],
        [{"kind": "arrow", "x0": 150, "y0": 700, "x1": 930, "y1": 700}],
        [{"kind": "highlight", "text": "NHỚ NHÉ!", "size": 56, "cx": 540, "y": 700}],
    ]
    for i, s in enumerate(scenes):
        d = dict(s)
        # Số cảnh tuỳ định dạng: cảnh đầu "?", cảnh cuối "NHỚ NHÉ!", giữa xoay vòng các hình mẫu
        d["shapes"] = generic[0] if i == 0 else generic[-1] if i == len(scenes) - 1 \
            else generic[1 + (i - 1) % 4]
        # Hình mẫu chung (Mặt Trời, Trái Đất…) không theo nội dung — đừng đưa làm "gợi ý" cho MuseAI
        d["shapes_generic"] = True
        out.append(d)
    return out


DEFAULT_HASHTAGS = "#khoahoc #visao #khoahocvui #giaithich #shorts"


def captions_for(topic, hashtags=None):
    tags = (hashtags or "").strip() or DEFAULT_HASHTAGS
    base = (f"{topic.get('title', '')} — bạn đã biết chưa? "
            f"{topic.get('hook', '')} Xem hết 1 phút để hiểu nhé! {tags}")
    return {
        "facebook": base + "\n\nVideo vẽ tay bằng AI, giọng đọc AI — đã gắn nhãn AI.",
        "youtube": base + " #Shorts",
        "tiktok": base,
        "instagram": base,
    }
