"""Hình từng cảnh cho bộ dựng Người que: Claude CLI vẽ SVG nhiều lớp theo phong cách đã chọn.

- Mỗi cảnh: {heading, keywords, svg}. SVG gồm các nhóm <g> (lớp) có data-at/data-enter/data-idle…
  để anim.py cử động theo lời đọc (xem styles.COMMON_RULES).
- SVG do AI viết được LỌC trước khi dùng: chỉ giữ thẻ vẽ, bỏ script/foreignObject/image/style, bỏ mọi
  liên kết không phải "#id" nội bộ, bỏ thuộc tính on*; cairosvg chạy với unsafe=False (không đọc file/URL).
- Nhớ đệm ở data/projects/<id>/stickman/art.json theo khoá băm (phong cách, tiêu đề, lời đọc, visual,
  phiên bản) — dựng lại không đổi cảnh thì không gọi AI.
- AI lỗi một cảnh → cảnh đó dùng hình dự phòng (người que suy nghĩ + chữ tiêu đề) và job ghi rõ.
"""
import hashlib
import io
import json
import os
import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed

from render import voicetags
from render.stickman import photo as PHO
from render.stickman import styles as S

VERSION = 1   # (v2.4 đổi bộ lọc nhưng không đổi khoá nhớ đệm: hình cũ vẫn dùng được)
BATCH = 2            # cảnh mỗi lần gọi Claude (SVG dài → ít cảnh mỗi lần, gọi song song)
TIMEOUT_S = 600
MAX_SVG = 150_000
MAX_NODES = 5000
MAX_LAYERS = 12
W, H = 1080, 1920

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
ET.register_namespace("", SVG_NS)
ET.register_namespace("xlink", XLINK_NS)

ALLOWED = {"svg", "g", "path", "circle", "ellipse", "rect", "line", "polyline", "polygon", "text", "tspan",
           "defs", "lineargradient", "radialgradient", "stop", "clippath", "use", "title", "desc", "marker"}
ENTERS = {"pop", "draw", "fade", "slide-left", "slide-right", "rise", "drop", "cut"}
IDLES = {"none", "bob", "sway", "shake", "pulse", "nod", "breathe"}

SCHEMA = {"type": "object", "properties": {"scenes": {"type": "array", "items": {
    "type": "object", "properties": {
        "scene": {"type": "integer"},
        "heading": {"type": "string"},
        "keywords": {"type": "array", "items": {"type": "string"}},
        "svg": {"type": "string"},
        "ambient": {"type": "string", "enum": ["none", "dust", "float", "clouds", "bubbles", "sparkle", "leaves",
                                               "rain", "stars", "snow"]},
        "mood": {"type": "string", "enum": ["curious", "tense", "sad", "warm", "joyful", "reveal", "calm", "neutral"]}},
    "required": ["scene", "heading", "svg"]}}}, "required": ["scenes"]}


ACTS = ("stand", "explain", "point", "point_up", "surprised", "think", "shrug", "worried", "arms_cross",
        "cheer", "wave", "nod", "no", "walk", "hold", "put")
POSE_ACTS = ACTS[:13]
ACTOR_SCHEMA = {"type": "object", "properties": {
    "side": {"type": "string", "enum": ["left", "right"]},
    "start": {"type": "string", "enum": list(POSE_ACTS)},
    "enter": {"type": "boolean"},
    "actions": {"type": "array", "items": {"type": "object", "properties": {
        "word": {"type": "string"}, "act": {"type": "string", "enum": list(ACTS)},
        "target": {"type": "string"}, "to": {"type": "string"}}, "required": ["word", "act"]}}},
    "required": ["side", "actions"]}
SCHEMA_RIG = json.loads(json.dumps(SCHEMA))
SCHEMA_RIG["properties"]["scenes"]["items"]["properties"]["actor"] = ACTOR_SCHEMA
SCHEMA_RIG["properties"]["scenes"]["items"]["required"] = ["scene", "heading", "svg", "actor"]


def actor_rules(st):
    b = S.actor_box(st)
    g, h, L, R, hw = b["ground"], b["h"], b["left"], b["right"], b["half"]
    return f"""
NHÂN VẬT CHÍNH DO MÁY DIỄN (người que có xương, cử động đúng lúc lời đọc nói tới):
- KHÔNG vẽ nhân vật chính trong SVG. Máy đặt nhân vật cao ≈ {h} px, bàn chân trên mặt đất y={g}, đứng ở
  x≈{L} (side "left") hoặc x≈{R} (side "right"). Chừa TRỐNG phía đó: x {L - hw}–{L + hw} (left) hoặc
  {R - hw}–{R + hw} (right), y {g - h - 60}–{g}. Không đặt chữ, đồ vật trong vùng này.
- Vẽ nét mặt đất ngang tại y={g} (nếu cảnh có mặt đất). Đồ vật, sơ đồ, chữ nhấn đặt ở phía còn lại và phía trên.
  Vật nhân vật sẽ chỉ vào hoặc đi tới phải là MỘT lớp riêng có id rõ ràng.
- Nhân vật phụ (đám đông, người khác, con vật) vẫn vẽ trong SVG, nhỏ hơn nhân vật chính.
- Trả "actor": side; start = tư thế đầu cảnh; actions = 2–5 động tác theo thứ tự lời đọc, mỗi động tác
  {{word: 1–3 từ CÓ THẬT trong lời đọc — đúng lúc giọng đọc tới đó nhân vật đổi tư thế, act, target, to}}.
  act: explain (giảng giải, tay đưa ra), point (chỉ vào lớp target), point_up (chỉ lên, ý tưởng), surprised
  (giơ hai tay ngạc nhiên), think (tay chống cằm), shrug (nhún vai), worried (ôm đầu lo lắng), arms_cross
  (khoanh tay, nghi ngờ), cheer (reo mừng), wave (vẫy chào), nod (gật đầu), no (lắc đầu), stand (đứng),
  walk (đi tới cạnh lớp target, hoặc to = left | center | right), hold (cầm lớp target lên tay giơ cho xem —
  vật nhỏ, cầm được: quả táo, điện thoại, cốc, cuốn sách…; vẽ nó thành MỘT lớp riêng gọn, ≤ 300 px, đặt trên
  bàn/mặt đất gần nhân vật), put (đặt vật đang cầm về chỗ cũ). Diễn đúng cảm xúc của câu được đọc; có "point"
  khi lời đọc nhắc tới vật đang vẽ.
- BẮT BUỘC mỗi cảnh có ÍT NHẤT 1 hold HOẶC 1 walk — nhân vật không được chỉ đứng chỉ tay suốt cảnh:
  · lời đọc nhắc tới vật cầm được (trái cây, đồ ăn, cốc, điện thoại, sách, dụng cụ, chai lọ…) → vẽ vật đó
    thành lớp riêng nhỏ gần nhân vật và dùng hold đúng lúc nhắc tên (sau đó có thể put);
  · nói tới việc đến gần, so sánh hai bên, chuyển sang vật khác → walk (tối đa 1 lần/cảnh);
  · "enter": true (đi từ mép khung vào chỗ đứng trong ~1,5 s đầu) KHÔNG thay cho hold/walk; chỉ dùng cho
    cảnh mở một ý mới, tối đa 1/3 số cảnh."""


class ArtError(ValueError):
    pass


# ---------------- prompt ----------------

def system_prompt(sid, rig=False):
    st = S.get(sid)
    if S.is_motion(sid):
        from render.stickman import motion as MO
        return MO.system_prompt(st)
    x0, y0, x1, y1 = st["stage"]
    area = (f"KHU VỰC: nền cảnh phủ kín cả khung 0–1080 × 0–1920; nhân vật, đồ vật, chữ nhấn trong x {x0}–{x1}, y {y0}–{y1}."
            if st.get("full") else
            f"KHU VỰC VẼ: x {x0}–{x1}, y {y0}–{y1}. Ngoài khu vực này là chỗ của tiêu đề, phụ đề"
            f"{', người dẫn' if st.get('presenter') else ''} — không vẽ gì ở đó.")
    return f"""Bạn là họa sĩ hoạt hình người que (stickman) cho video dọc 9:16 tiếng Việt, khung 1080×1920 px.
Với mỗi cảnh, vẽ MỘT hình SVG nhiều lớp minh hoạ đúng lời đọc, theo phong cách dưới đây.

{st['prompt']}

Bảng màu (chỉ dùng các màu này): {S.palette_text(st)}.
Font chữ trong hình: font-family="{st['svg_font']}".
{area}
{S.common_rules(st)}{actor_rules(st) if rig else ""}
Mỗi cảnh trả về:
- heading: chữ cảnh to (2–5 từ tiếng Việt, ý chính của cảnh, KHÔNG chép nguyên tiêu đề dài).
- keywords: 1–3 từ/cụm từ có thật trong lời đọc cần nhấn mạnh ở phụ đề.
- svg: toàn bộ mã SVG (một chuỗi).
- ambient: lớp nền sống máy tự vẽ phía sau hình (KHÔNG vẽ nó trong SVG): dust (bụi phấn, mặc định),
  float (hạt nhiệt/hơi bay lên), clouds (mây trôi), bubbles (nước, biển, sôi), sparkle (khám phá, điều kỳ
  diệu), leaves (cây, mùa thu), rain, stars (đêm, vũ trụ), snow, none (cảnh đã đông hoặc cần tĩnh).
- mood: cảm xúc của cảnh để máy chỉnh ánh sáng: curious (đặt câu hỏi), tense (nguy hiểm, căng thẳng),
  sad, warm (gần gũi, kết), joyful, reveal (khoảnh khắc giải đáp/vỡ lẽ), calm, neutral (giải thích bình thường).
Trả về đúng số cảnh được hỏi, trường "scene" là số thứ tự cảnh như trong đề bài."""


def _prompt(items):
    lines = ["Vẽ các cảnh sau (mỗi cảnh: tiêu đề, lời đọc, mô tả hình nếu có):"]
    for n, sc in items:
        visual = (sc.get("visual") or "").strip() or "(chưa có — tự nghĩ hình người que hành động đúng ý lời đọc)"
        lines.append(f"\nCảnh {n}: {sc.get('title', '')}\nLời đọc: {voicetags.strip(sc.get('text', ''))}\n"
                     f"Hình gợi ý: {visual}"
                     + (f"\nChữ trên màn hình (máy tự viết làm tiêu đề cảnh — heading trả về đúng chữ này, "
                        f"không vẽ lại trong hình): {sc['caption']}" if sc.get("caption") else "")
                     + (f"\nKiểu hình biên kịch gợi ý: {sc['visual_kind']} (với đồ hoạ động: nên dùng kiểu này nếu dữ "
                        f"liệu có thật; 'drawing' nghĩa là cảnh này nên là chữ động hoặc biến hình)"
                        if sc.get("visual_kind") else "")
                     + (f"\nLẦN TRƯỚC CẢNH NÀY BỊ LỖI — vẽ lại, khắc phục đúng điều sau: {sc['_fix']}" if sc.get("_fix") else ""))
    return "\n".join(lines)


def rig_on(sid, actor):
    """Cảnh này dùng nhân vật xương? (build key `actor` bật + phong cách có `rig`, không phải đồ hoạ động)."""
    return bool(actor) and bool(S.has_rig(sid)) and not S.is_motion(sid)


def norm_actor(a, text, layer_ids):
    """Dữ liệu actor của Claude → {side, start, actions[{word, act, target?, to?}]} đã kiểm tra; hỏng → None."""
    if not isinstance(a, dict):
        return None
    acts = []
    for x in (a.get("actions") or [])[:6]:
        if not isinstance(x, dict) or x.get("act") not in ACTS:
            continue
        it = {"act": x["act"], "word": " ".join(str(x.get("word") or "").split())[:40]}
        tg = str(x.get("target") or "").strip()
        if tg in layer_ids:
            it["target"] = tg
        to = str(x.get("to") or "").strip().lower()
        if x["act"] == "walk":
            if to in ("left", "center", "right"):
                it["to"] = to
            elif "target" not in it:
                continue   # đi mà không có đích → bỏ
        if x["act"] == "point" and "target" not in it:
            it["act"] = "explain"
        if x["act"] == "hold" and "target" not in it:
            continue   # cầm mà không có vật → bỏ
        acts.append(it)
    return {"side": a.get("side") if a.get("side") in ("left", "right") else "left",
            "start": a.get("start") if a.get("start") in POSE_ACTS else "stand", "actions": acts,
            "enter": bool(a.get("enter"))}


def scene_key(sc, sid, rig=False):
    raw = json.dumps([VERSION, sid, sc.get("title", ""), sc.get("text", ""), sc.get("visual", "")]
                     + ([sc["caption"]] if sc.get("caption") else []) + (["rig"] if rig else []),
                     ensure_ascii=False)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


# ---------------- lọc SVG ----------------

def _local(tag):
    return tag.rsplit("}", 1)[-1].lower() if isinstance(tag, str) else ""


_URL = re.compile(r"url\(\s*['\"]?\s*([^)'\"\s]*)", re.I)
_FONT = re.compile(r"font-family\s*:[^;]*;?", re.I)


def _clean_attrs(el, font):
    for k in list(el.attrib):
        name = k.rsplit("}", 1)[-1].lower()
        v = el.attrib[k]
        if name.startswith("on") or name in ("style",) and re.search(r"@import|expression|javascript", v, re.I):
            del el.attrib[k]
            continue
        if name == "href" and not v.strip().startswith("#"):
            del el.attrib[k]
            continue
        if "url(" in v.lower() and any(not u.startswith("#") for u in _URL.findall(v)):
            del el.attrib[k]
            continue
        if name == "style" and font:
            el.attrib[k] = _FONT.sub("", v)
    if font and _local(el.tag) in ("text", "tspan"):
        el.set("font-family", font)


def sanitize(svg, sid):
    """SVG an toàn, đúng cấu trúc lớp. Trả chuỗi SVG; lỗi → ArtError."""
    st = S.get(sid)
    if not isinstance(svg, str) or not svg.strip():
        raise ArtError("SVG rỗng")
    if len(svg) > MAX_SVG:
        raise ArtError("SVG quá dài")
    if re.search(r"<!DOCTYPE|<!ENTITY|<\?xml-stylesheet", svg, re.I):
        raise ArtError("SVG có DOCTYPE/ENTITY")
    s = svg.strip()
    s = s[s.find("<svg"):] if "<svg" in s else s
    head = s[:s.find(">") + 1]
    if not re.search(r"\sxmlns\s*=", head):   # thiếu namespace mặc định (nháy đơn/kép đều tính là có)
        s = s.replace("<svg", f'<svg xmlns="{SVG_NS}"', 1)
    try:
        root = ET.fromstring(s)
    except ET.ParseError as e:
        raise ArtError(f"SVG lỗi cú pháp: {e}")
    if _local(root.tag) != "svg":
        raise ArtError("Thẻ gốc không phải <svg>")
    n = 0

    def walk(el):
        nonlocal n
        for ch in list(el):
            n += 1
            if _local(ch.tag) not in ALLOWED:
                el.remove(ch)
                continue
            _clean_attrs(ch, st["svg_font"])
            walk(ch)
    walk(root)
    # url(#id) / href="#id" trỏ tới id không còn (thẻ bị lọc, AI viết sai) → bỏ thuộc tính (cairosvg sập vì marker thiếu)
    ids = {el.get("id") for el in root.iter() if el.get("id")}
    for el in root.iter():
        for k in list(el.attrib):
            v = el.attrib[k]
            refs = _URL.findall(v) if "url(" in v.lower() else []
            if k.rsplit("}", 1)[-1].lower() == "href":
                refs.append(v.strip())
            if any(r.startswith("#") and r[1:] not in ids for r in refs):
                del el.attrib[k]
    if n > MAX_NODES:
        raise ArtError("SVG quá nhiều phần tử")
    _clean_attrs(root, None)
    # Chuẩn hoá: mọi con trực tiếp không phải defs/g → gom vào 1 lớp hiện ngay
    loose, kids = [], list(root)
    for ch in kids:
        if _local(ch.tag) not in ("defs", "g"):
            root.remove(ch)
            if _local(ch.tag) not in ("title", "desc"):
                loose.append(ch)
    if loose:
        g = ET.SubElement(root, f"{{{SVG_NS}}}g", {"id": "_loose", "data-at": "0", "data-enter": "fade"})
        for ch in loose:
            g.append(ch)
    layers = [ch for ch in root if _local(ch.tag) == "g"]
    if not layers:
        raise ArtError("SVG không có lớp <g>")
    for extra in layers[MAX_LAYERS:]:
        root.remove(extra)
    vb = root.get("viewBox") or f"0 0 {W} {H}"
    for k in list(root.attrib):
        del root.attrib[k]
    root.set("viewBox", vb)
    root.set("width", str(W))
    root.set("height", str(H))
    return ET.tostring(root, encoding="unicode")


def _f(v, lo, hi, default):
    try:
        return max(lo, min(hi, float(v)))
    except (TypeError, ValueError):
        return default


def _pair(v, lim):
    try:
        a, b = [float(x) for x in str(v).replace(" ", ",").split(",") if x != ""][:2]
        return max(-lim, min(lim, a)), max(-lim, min(lim, b))
    except (TypeError, ValueError):
        return None


def layers(svg):
    """SVG đã lọc → [{id, at, out, enter, idle, pivot, move, svg}] (mỗi lớp là 1 SVG đầy đủ riêng)."""
    root = ET.fromstring(svg)
    defs = [ch for ch in root if _local(ch.tag) == "defs"]
    head = f'<svg xmlns="{SVG_NS}" xmlns:xlink="{XLINK_NS}" viewBox="{root.get("viewBox")}" width="{W}" height="{H}">'
    defs_s = "".join(ET.tostring(d, encoding="unicode") for d in defs)
    out = []
    for i, g in enumerate(ch for ch in root if _local(ch.tag) == "g"):
        meta = {
            "id": g.get("id") or f"l{i}",
            "at": _f(g.get("data-at"), 0, 0.9, 0.0),
            "out": _f(g.get("data-out"), 0.05, 1.2, None),
            "enter": g.get("data-enter") if g.get("data-enter") in ENTERS else "fade",
            "idle": g.get("data-idle") if g.get("data-idle") in IDLES else "none",
            "pivot": _pair(g.get("data-pivot"), 4000),
            "move": _pair(g.get("data-move"), 700),
            # v2.9: lớp "giật mình/nảy" đúng lúc giọng đọc tới từ này (tối đa 3 từ/cụm, ngăn bằng |)
            "react": [w.strip()[:40] for w in re.split(r"[|;]", g.get("data-react") or "") if w.strip()][:3],
        }
        if meta["out"] is not None and meta["out"] <= meta["at"]:
            meta["out"] = None
        meta["svg"] = head + defs_s + ET.tostring(g, encoding="unicode") + "</svg>"
        out.append(meta)
    return out


def rasterize(layer_svg, scale=1.0):
    """1 lớp SVG → ảnh RGBA 1080×1920 (nền trong suốt); scale < 1 để đo nhanh."""
    import cairosvg
    from PIL import Image
    png = cairosvg.svg2png(bytestring=layer_svg.encode("utf-8"), output_width=int(W * scale),
                           output_height=int(H * scale), unsafe=False)
    return Image.open(io.BytesIO(png)).convert("RGBA")


def wrap_transform(layer_svg, transform):
    """Bọc nội dung lớp (sau <defs>) trong <g transform=…>."""
    head_end = layer_svg.index(">", layer_svg.index("<svg")) + 1
    body = layer_svg[head_end:-len("</svg>")]
    defs = ""
    if body.startswith("<defs"):
        i = body.index("</defs>") + len("</defs>") if "</defs>" in body else body.index("/>") + 2
        defs, body = body[:i], body[i:]
    return layer_svg[:head_end] + defs + f'<g transform="{transform}">' + body + "</g></svg>"


# ---------------- hình dự phòng ----------------

def _backdrop(st):
    """Lớp nền đơn giản (gradient + mặt sàn) cho phong cách phủ kín — dùng ở hình dự phòng / hình mẫu."""
    if not st.get("full"):
        return ""
    top, bot = st.get("scene_bg", ("#dddddd", "#888888"))
    return (f'<defs><linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{top}"/>'
            f'<stop offset="1" stop-color="{bot}"/></linearGradient></defs>'
            f'<g id="bg" data-at="0" data-enter="cut"><rect x="0" y="0" width="{W}" height="{H}" fill="url(#sky)"/>'
            f'<rect x="0" y="1300" width="{W}" height="{H - 1300}" fill="{bot}" opacity="0.85"/></g>')


def fallback(sc, sid):
    """Người que đang suy nghĩ + dấu hỏi, màu theo phong cách — khi AI không vẽ được cảnh."""
    st = S.get(sid)
    x0, y0, x1, y1 = st["stage"]
    dark = sum(st["bg"]) < 300
    ink = "#f2f4f7" if dark else "#1c1c1e"
    acc = list(st["palette"].values())[1].split()[0]
    cx, gy = (x0 + x1) // 2, y1 - 140
    hy = gy - 470
    svg = f"""<svg xmlns="{SVG_NS}" viewBox="0 0 {W} {H}">{_backdrop(st)}
<g id="ground" data-at="0" data-enter="draw"><line x1="{cx - 300}" y1="{gy}" x2="{cx + 300}" y2="{gy}" stroke="{ink}" stroke-width="4" stroke-linecap="round"/></g>
<g id="man" data-at="0.05" data-enter="pop" data-idle="sway" data-pivot="{cx},{gy}" fill="none" stroke="{ink}" stroke-width="8" stroke-linecap="round" stroke-linejoin="round">
<circle cx="{cx}" cy="{hy}" r="62" fill="{'none' if dark else '#ffffff'}"/>
<circle cx="{cx - 20}" cy="{hy - 5}" r="6" fill="{ink}" stroke="none"/><circle cx="{cx + 22}" cy="{hy - 5}" r="6" fill="{ink}" stroke="none"/>
<path d="M{cx - 18} {hy + 30} q18 -10 36 0"/>
<path d="M{cx} {hy + 62} L{cx} {gy - 190}"/>
<path d="M{cx} {hy + 120} L{cx + 60} {hy + 70} L{cx + 25} {hy + 20}"/>
<path d="M{cx} {hy + 120} L{cx - 70} {hy + 210}"/>
<path d="M{cx} {gy - 190} L{cx - 55} {gy}"/><path d="M{cx} {gy - 190} L{cx + 55} {gy}"/>
</g>
<g id="q" data-at="0.3" data-enter="pop" data-idle="pulse"><text x="{cx + 120}" y="{hy - 60}" font-size="150" fill="{acc}" font-family="{st['svg_font']}">?</text></g>
</svg>"""
    return {"heading": (sc.get("title") or "")[:40], "keywords": [], "svg": sanitize(svg, sid), "fallback": True}


def demo_svg(sid):
    """Cảnh mẫu (người que đẩy thùng nặng) để làm ảnh xem trước phong cách — vẽ bằng code, không gọi AI."""
    st = S.get(sid)
    dark = sum(st["bg"]) < 300
    ink = "#f2f4f7" if dark else "#1c1c1e"
    acc = list(st["palette"].values())[1].split()[0]
    box = {"b1": "#fbefc0", "explainer": "#c8a274", "retro_tv": "#8a929e", "classic_dark": "#08080a"}.get(sid, "#ffffff")
    solid = sid == "retro_tv"                     # B3: bóng người trắng đặc, đầu trống, tay chân dày
    lw = 26 if solid else 8
    head_fill = ink if solid else ("none" if sid.startswith("classic") else "#ffffff")
    face = "" if solid else (
        f'<circle cx="388" cy="852" r="7" fill="{ink}"/><circle cx="418" cy="850" r="7" fill="{ink}"/>'
        f'<path d="M378 832 l18 8 M428 830 l-16 9" stroke="{ink}" stroke-width="5" stroke-linecap="round"/>'
        f'<rect x="384" y="878" width="34" height="14" rx="4" fill="{"#ffffff" if not dark else "none"}" stroke="{ink}" stroke-width="4"/>')
    sweat = "" if solid else f'<path d="M460 810 q10 18 0 26 q-10 -8 0 -26z" fill="#bcd7ee" stroke="{ink}" stroke-width="3"/>'
    svg = f"""<svg xmlns="{SVG_NS}" viewBox="0 0 {W} {H}">{_backdrop(st)}
<g id="ground" data-at="0" data-enter="draw"><line x1="120" y1="1300" x2="960" y2="1300" stroke="{ink}" stroke-width="{3 if not solid else 4}" stroke-linecap="round" opacity="{0.6 if solid else 1}"/></g>
<g id="box" data-at="0.05" data-enter="pop"><rect x="560" y="990" width="300" height="310" rx="{24 if solid else 6}" fill="{box}" stroke="{ink}" stroke-width="{0 if solid else 7}"/>
<path d="M710 990 v310" stroke="{acc}" stroke-width="{0 if solid else 14}"/><text x="645" y="960" font-size="64" fill="{acc}" font-family="{st['svg_font']}">NẶNG!</text></g>
<g id="man" data-at="0.15" data-enter="slide-left" data-idle="shake" fill="none" stroke="{ink}" stroke-width="{lw}" stroke-linecap="round" stroke-linejoin="round">
<path d="M420 920 L330 1130"/><path d="M405 960 L480 1000 L555 1040"/><path d="M398 985 L470 1080 L555 1130"/>
<path d="M330 1130 L270 1215 L210 1295"/><path d="M330 1130 L380 1210 L330 1295"/>
<circle cx="405" cy="860" r="{58 if not solid else 62}" fill="{head_fill}" stroke-width="{lw if not solid else 0}"/>
</g>
<g id="face" data-at="0.15" data-enter="slide-left" data-idle="shake">{face}{sweat}
<path d="M150 980 h70 M130 1040 h90 M160 1100 h60" stroke="{ink}" stroke-width="5" stroke-linecap="round" opacity="0.6"/></g>
</svg>"""
    return sanitize(svg, sid)


# ---------------- gọi Claude ----------------

def _ask(items, sid, model, rig=False):
    from render import ideas_chat as IC
    motion = S.is_motion(sid)
    rig = rig and not motion
    if motion:
        from render.stickman import motion as MO
    out, _ = IC._run_claude(system_prompt(sid, rig), _prompt(items),
                            MO.SCHEMA if motion else (SCHEMA_RIG if rig else SCHEMA),
                            timeout=TIMEOUT_S, model=model)
    texts = {n: voicetags.strip(sc.get("text", "")) for n, sc in items}
    res, errs = {}, []
    for row in out.get("scenes") or []:
        try:
            n = int(row.get("scene"))
            if motion:
                data = MO.validate(row.get("motion"), S.get(sid).get("motion_kind"))
                MO.MotionScene(S.get(sid), data, 5.0)   # dựng thử: dữ liệu vẽ được mới nhận
            else:
                svg = sanitize(row.get("svg"), sid)
                if not any(True for _ in layers(svg)):
                    raise ArtError("không có lớp")
        except (TypeError, ValueError, KeyError, IndexError, AttributeError, ZeroDivisionError) as e:
            errs.append(f"cảnh {row.get('scene')}: {e}")
            continue
        kw = [str(k).strip()[:40] for k in (row.get("keywords") or []) if str(k).strip()][:3]
        item = {"heading": " ".join(str(row.get("heading") or "").split())[:60], "keywords": kw}
        from render.stickman import ambient as AMB, mood as MD
        if AMB.norm(row.get("ambient")):
            item["ambient"] = AMB.norm(row.get("ambient"))
        if MD.norm(row.get("mood")):
            item["mood"] = MD.norm(row.get("mood"))
        item.update({"motion": data} if motion else {"svg": svg})
        if rig:
            act = norm_actor(row.get("actor"), texts.get(n, ""), {m["id"] for m in layers(svg)})
            if act:
                item["actor"] = act
        res[n] = item
    return res, errs


def motion_fallback(sc):
    """Cảnh đồ hoạ động AI không làm được → chữ động lấy nguyên các cụm của lời đọc (không bịa)."""
    from render.stickman import motion as MO
    txt = " ".join(voicetags.strip(sc.get("text", "")).split())
    parts = [p.strip() for p in re.split(r"(?<=[,.;:!?…])\s+", txt) if p.strip()][:4] or [sc.get("title") or "…"]
    lines = []
    for i, p in enumerate(parts):
        w = p.split()
        lines.append({"text": " ".join(w[:6]) + ("…" if len(w) > 6 else ""), "at": 0.02 + 0.7 * i / max(1, len(parts)),
                      "emph": i == len(parts) - 1 and len(parts) > 1})
    return {"heading": (sc.get("title") or "")[:40], "keywords": [], "fallback": True,
            "motion": MO.validate({"kind": "kinetic", "lines": lines})}


def make(scenes, pdir, sid, model=None, on_msg=None, review=False, on_scene=None, pool=None, scene_map=None,
         actor=False, user_photos=None):
    """Hình cho mọi cảnh. Trả (arts theo thứ tự cảnh, số cảnh AI vẽ được, thông báo lỗi hoặc '').
    Mỗi art có thêm 'sid' = phong cách thật của cảnh (kiểu "mix" / trường `style` của cảnh).
    review=True: Claude xem ảnh tĩnh từng cảnh vừa vẽ, cảnh lỗi được vẽ lại 1 lượt (xem review()).
    on_scene(n, art, ai): báo từng cảnh vừa có hình (để giao diện xem ngay trong lúc dựng).
    user_photos: {n: art} (userphoto.arts) — cảnh có ảnh người dùng tải lên dùng đúng ảnh đó (engine ảnh thật),
    không gọi AI cho cảnh ấy."""
    sid = sid if sid in S.STYLES else S.DEFAULT_STYLE
    sids = S.scene_styles(scenes, sid, seed=os.path.basename(os.path.normpath(pdir)), pool=pool, scene_map=scene_map)
    user_photos = user_photos or {}
    for n in user_photos:
        if not S.is_photo(sids[n - 1]):
            sids[n - 1] = "p_doc"
    d = os.path.join(pdir, "stickman")
    os.makedirs(d, exist_ok=True)
    cache_path = os.path.join(d, "art.json")
    try:
        with open(cache_path, encoding="utf-8") as f:
            cache = json.load(f)
    except (OSError, ValueError):
        cache = {}
    rigs = [rig_on(s, actor) and (i + 1) not in user_photos for i, s in enumerate(sids)]
    keys = [scene_key(sc, s, r) for sc, s, r in zip(scenes, sids, rigs)]
    for n, a in user_photos.items():   # khoá riêng, không ghi vào art.json (xem save)
        keys[n - 1] = f"user:{n}"
        cache[keys[n - 1]] = a
    errs, fatal = [], False
    from render import jobctl  # giữ job_id để nút "Dừng" kill được các lệnh claude

    def save():
        try:
            with open(cache_path, "w", encoding="utf-8") as f:
                json.dump({k: v for k, v in cache.items() if not k.startswith("user:")}, f, ensure_ascii=False)
        except OSError:
            pass

    def out_art(k, s_):
        a = dict(cache[k], sid=s_)
        if a.get("photo"):
            a["photo_base"] = os.path.abspath(pdir)   # ảnh thật: đường dẫn file tính từ thư mục video
        return a

    def emit(only=None):
        if not on_scene:
            return
        for i, (k, s_) in enumerate(zip(keys, sids)):
            if k in cache and (only is None or i + 1 in only):
                try:
                    on_scene(i + 1, out_art(k, s_), True)
                except Exception:
                    pass

    emit()   # cảnh đã có sẵn trong bộ nhớ đệm
    for attempt in range(2):   # lượt 2: vẽ lại riêng các cảnh SVG hỏng / thiếu
        todo = [(i + 1, sc) for i, (sc, k) in enumerate(zip(scenes, keys)) if k not in cache]
        if not todo:
            break
        jobctl.check()
        if on_msg:
            names = sorted({S.get(sids[n - 1])["name"] for n, _ in todo})
            n_ph = sum(1 for n, _ in todo if S.is_photo(sids[n - 1]))
            on_msg(f"Claude đang vẽ {len(todo)}/{len(scenes)} cảnh kiểu “{', '.join(names)[:120]}”"
                   + (f" — {n_ph} cảnh ảnh thật: tra cứu trên mạng, tìm ảnh giấy phép tự do, xem và chọn ảnh"
                      if n_ph else "")
                   + (" — khoảng 1–3 phút…" if attempt == 0 else " (vẽ lại cảnh lỗi)…"))
        errs = []
        batches = []
        for s_ in dict.fromkeys(sids[n - 1] for n, _ in todo):   # gom theo phong cách, giữ thứ tự
            grp = [x for x in todo if sids[x[0] - 1] == s_]
            size = 4 if S.is_motion(s_) else PHO.BATCH if S.is_photo(s_) else BATCH
            batches += [(s_, grp[i:i + size]) for i in range(0, len(grp), size)]

        def ask_any(b, s_):
            if S.is_photo(s_):   # ảnh thật: tra web → tìm ảnh giấy phép tự do → Claude xem và chọn
                return PHO.make_batch(b, s_, model, pdir)
            return _ask(b, s_, model, rig_on(s_, actor))
        with ThreadPoolExecutor(max_workers=min(6, len(batches))) as ex:
            futs = {ex.submit(jobctl.wrap(ask_any), b, s_): (s_, b) for s_, b in batches}
            for fu in as_completed(futs):   # nhóm nào xong trước báo trước
                s_, b = futs[fu]
                try:
                    got, e2 = fu.result()
                except jobctl.Cancelled:
                    raise
                except Exception as e:  # ChatError (hết lượt, chưa đăng nhập, timeout…)
                    errs.append(str(e))
                    fatal = fatal or getattr(e, "status", 0) in (503, 504)
                    continue
                errs += e2
                for n, _ in b:
                    if n in got:
                        cache[keys[n - 1]] = got[n]
                emit({n for n, _ in b if n in got})
        save()
        if fatal:
            break   # lỗi tài khoản / quá giờ: không gọi lại lần 2
    if review and not fatal:
        try:
            info = review_scenes(scenes, sids, keys, cache, pdir, model, on_msg, rigs=rigs)
            save()
            emit()   # cảnh vẽ lại sau khi xem
            if info and on_msg:
                on_msg(info)
        except jobctl.Cancelled:
            raise
        except Exception as e:   # bước xem lại lỗi không làm hỏng lượt dựng
            errs.append(f"xem lại hình: {e}")
    arts, done = [], 0
    prev_side = None
    for sc, k, s_ in zip(scenes, keys, sids):
        if k in cache:
            arts.append(out_art(k, s_))
            done += 1
            act = arts[-1].get("actor")
            if act:   # mạch truyện: chỉ đi vào ở cảnh đầu hoặc khi nhân vật đổi phía so với cảnh trước
                if act.get("enter") and prev_side is not None and act.get("side") == prev_side:
                    arts[-1]["actor"] = dict(act, enter=False)
                prev_side = act.get("side")
            else:
                prev_side = None
        else:
            if S.is_photo(s_):   # không có ảnh thật đạt → chữ động từ chính lời đọc (không bịa ảnh)
                arts.append(dict(motion_fallback(sc), sid="m_kinetic"))
            else:
                arts.append(dict(motion_fallback(sc) if S.is_motion(s_) else fallback(sc, s_), sid=s_))
            if on_scene:
                on_scene(len(arts), arts[-1], False)
    err = "; ".join(dict.fromkeys(errs))[:400]
    if done < len(scenes) and not err:
        err = "AI không trả hình cho một số cảnh"
    return arts, done, err


# ---------------- Claude xem lại hình (contact sheet) ----------------

REVIEW_CHUNK = 8
REVIEW_SCHEMA = {"type": "object", "properties": {"scenes": {"type": "array", "items": {
    "type": "object", "properties": {"scene": {"type": "integer"}, "ok": {"type": "boolean"},
                                     "problem": {"type": "string"}},
    "required": ["scene", "ok"]}}}, "required": ["scenes"]}

REVIEW_V = 2   # v2.9: xem bằng dải khung theo thời gian — cảnh đã xem bằng 1 ảnh (v1) được xem lại 1 lần
REVIEW_SYSTEM = """Bạn là đạo diễn hình ảnh kiểm tra khung hình video dọc 9:16 tiếng Việt TRƯỚC khi dựng.
Mỗi ảnh là DẢI KHUNG của một cảnh: bên trái to = khung gần cuối (đã đủ hình, tiêu đề phía trên, phụ đề dài
nhất phía dưới); cột phải = 3 khung nhỏ ở đầu, giữa, 2/3 cảnh (ô đen nhỏ ghi số giây do máy thêm — không phải lỗi) với đúng phụ đề lúc đó — để
thấy hình hiện ra theo thời gian. Với từng cảnh, đánh dấu ok=false CHỈ khi có lỗi rõ ràng người xem sẽ thấy:
- chữ bị cắt mép, tràn khung, chồng lên nhau, hoặc chữ trong hình đè lên tiêu đề/phụ đề;
- hình không khớp lời đọc (vật được nhắc không có / không nhận ra), hoặc sai sự thật hiển nhiên;
- hình vỡ: tay chân thừa/thiếu, vật lơ lửng vô lý, mảng màu che mất nhân vật, cảnh gần như trống;
- số liệu trên đồ hoạ sai hoặc mâu thuẫn với lời đọc;
- có nhân vật người que lớn do máy vẽ (tay chân thẳng, đầu tròn): nhân vật đè lên chữ/vật quan trọng, hoặc tay
  chỉ vào chỗ trống — problem nói rõ vật nào cần dời sang phía bên kia;
- theo thời gian: khung đầu (12 %) gần như trống quá lâu, hoặc ở BẤT KỲ khung nào hình đè lên phụ đề/tiêu đề;
- cảnh này có bố cục gần như GIỐNG HỆT một cảnh khác trong cùng lượt kiểm tra (cùng tư thế, cùng vị trí,
  cùng vật) — chỉ đánh dấu cảnh sau, problem nói rõ "đổi bố cục/góc nhìn, khác cảnh N".
Lỗi nhỏ về thẩm mỹ thì vẫn ok=true. Khi ok=false, problem = mô tả CỤ THỂ lỗi và cách sửa (≤ 40 từ),
ví dụ "Chữ 'NĂNG LƯỢNG' tràn mép phải — viết ngắn lại hoặc giảm cỡ 60; thêm bóng đèn để khớp lời đọc".
Trả về đủ mọi cảnh được hỏi."""


def review_scenes(scenes, sids, keys, cache, pdir, model, on_msg=None, rigs=None):
    """Ảnh tĩnh từng cảnh chưa xem → Claude nhìn và chỉ lỗi → vẽ lại 1 lượt các cảnh lỗi. Trả câu báo cáo."""
    from render import ideas_chat as IC, jobctl
    from render.stickman import anim as N
    rdir = os.path.join(pdir, "stickman", "review")
    os.makedirs(rdir, exist_ok=True)
    todo = [i for i, k in enumerate(keys) if k in cache and not cache[k].get("photo")   # ảnh thật đã được chọn bằng mắt
            and (not cache[k].get("reviewed") or cache[k].get("review_v", 1) < REVIEW_V)]
    if not todo:
        return ""
    if on_msg:
        on_msg(f"Claude đang xem lại hình {len(todo)} cảnh (chữ tràn, hình sai lời đọc…)…")
    images = []
    for i in todo:
        jobctl.check()
        pth = os.path.join(rdir, f"s{i + 1:02d}.jpg")
        N.strip(scenes[i], dict(cache[keys[i]], sid=sids[i]), sids[i], pth)
        images.append((f"Cảnh {i + 1}", pth))
    def ask(chunk):   # mỗi lần gọi tối đa REVIEW_CHUNK ảnh (video dài 40 cảnh không dồn 40 ảnh vào 1 lần)
        lines = ["Kiểm tra các cảnh sau (ảnh đính kèm theo đúng thứ tự):"]
        for i in chunk:
            sc = scenes[i]
            lines.append(f"\nCảnh {i + 1} — phong cách “{S.get(sids[i])['name']}”\nLời đọc: {voicetags.strip(sc.get('text', ''))}"
                         + (f"\nHình mong muốn: {sc['visual']}" if sc.get("visual") else ""))
        out, _ = IC._run_claude(REVIEW_SYSTEM, "\n".join(lines), REVIEW_SCHEMA, timeout=TIMEOUT_S,
                                images=[images[todo.index(i)] for i in chunk], model=model)
        return out

    bad, seen = {}, set()
    chunks = [todo[j:j + REVIEW_CHUNK] for j in range(0, len(todo), REVIEW_CHUNK)]
    with ThreadPoolExecutor(max_workers=min(4, len(chunks))) as ex:
        futs = [(c, ex.submit(jobctl.wrap(ask), c)) for c in chunks]
        for c, fu in futs:
            try:
                out = fu.result()
            except jobctl.Cancelled:
                raise
            except Exception:   # nhóm này không xem được → để lần dựng sau xem lại
                continue
            seen.update(c)
            for row in out.get("scenes") or []:
                try:
                    n = int(row.get("scene"))
                except (TypeError, ValueError):
                    continue
                if n - 1 in c and row.get("ok") is False and str(row.get("problem") or "").strip():
                    bad[n] = " ".join(str(row["problem"]).split())[:300]
    if not seen:
        raise RuntimeError("Claude không xem được ảnh các cảnh")
    todo = [i for i in todo if i in seen]
    for i in todo:
        cache[keys[i]]["review_v"] = REVIEW_V
        if i + 1 not in bad:
            cache[keys[i]]["reviewed"] = "ok"
    if not bad:
        return f"Claude đã xem lại {len(todo)} cảnh — không thấy lỗi cần vẽ lại."
    if on_msg:
        on_msg(f"Claude thấy lỗi ở cảnh {', '.join(map(str, bad))} — đang vẽ lại…")
    fixed = 0
    groups = {}
    for n, prob in bad.items():
        groups.setdefault(sids[n - 1], []).append((n, dict(scenes[n - 1], _fix=prob)))
    with ThreadPoolExecutor(max_workers=min(6, len(groups) * 2)) as ex:
        futs = []
        for s_, items in groups.items():
            size = 4 if S.is_motion(s_) else BATCH
            for j in range(0, len(items), size):
                futs.append((items[j:j + size], ex.submit(jobctl.wrap(_ask), items[j:j + size], s_, model,
                                                          bool(rigs and rigs[items[j][0] - 1]))))
        for items, fu in futs:
            try:
                got, _ = fu.result()
            except jobctl.Cancelled:
                raise
            except Exception:
                got = {}
            for n, _ in items:
                k = keys[n - 1]
                if n in got:
                    cache[k] = dict(got[n], reviewed="fixed", review_note=bad[n], review_v=REVIEW_V)
                    fixed += 1
                else:   # vẽ lại không được → giữ hình cũ, không xem lại nữa
                    cache[k]["reviewed"] = "kept"
                    cache[k]["review_note"] = bad[n]
    return (f"Claude đã xem lại {len(todo)} cảnh, vẽ lại {fixed}/{len(bad)} cảnh lỗi "
            f"({'; '.join(f'cảnh {n}: {p[:60]}' for n, p in list(bad.items())[:3])}).")
