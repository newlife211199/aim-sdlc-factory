"""Nét vẽ tay cho lớp SVG (v2.9): chuẩn hoá độ dày nét + làm cong/run nhẹ các đường thẳng.

Học từ github.com/JDhruv14/line-art-animation (references/style.md, MIT © JDhruv14): cả cảnh chung một
cây bút (nét chi tiết 0,4–0,6 lần nét chính), không có nét thẳng như thước. Bản gốc dùng bộ lọc SVG
feTurbulence — cairosvg bỏ qua bộ lọc, nên ở đây sửa thẳng hình học: đoạn thẳng dài được chia nhỏ và
uốn nhẹ theo seed cố định (dựng lại vẫn y như cũ). Chạy lúc dựng, không đổi hình đã lưu.
Phong cách bật bằng khoá "pen": (min, max) px và "rough": biên độ px (styles.py).
"""
import hashlib
import math
import re
import xml.etree.ElementTree as ET

SVG_NS = "http://www.w3.org/2000/svg"
_TOK = re.compile(r"[MmLlHhVvZz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_ONLY_LINES = re.compile(r"^[\sMmLlHhVvZz0-9eE.,+-]*$")
_SW = re.compile(r"stroke-width\s*:\s*([-+]?[\d.]+)", re.I)
_STROKE = re.compile(r"(?:^|;)\s*stroke\s*:\s*([^;]+)", re.I)
SEG_MIN = 34        # đoạn ngắn hơn (px) giữ nguyên
STEP = 30           # khoảng chia nhỏ (px)


def _local(tag):
    return tag.rsplit("}", 1)[-1].lower() if isinstance(tag, str) else ""


def _num(v, default=None):
    try:
        return float(str(v).strip().rstrip("px"))
    except (TypeError, ValueError):
        return default


def _rng(seed):
    h = hashlib.sha1(seed.encode("utf-8")).digest()
    i = [0]

    def nxt():
        i[0] = (i[0] + 1) % len(h)
        return h[i[0]] / 255.0
    return nxt


# ---------------- độ dày nét ----------------

def _stroke_of(el, inherited):
    s = el.get("stroke")
    m = _STROKE.search(el.get("style") or "")
    if m:
        s = m.group(1).strip()
    return inherited if s is None else s


def _width_of(el, inherited):
    m = _SW.search(el.get("style") or "")
    if m:
        return _num(m.group(1), inherited)
    w = el.get("stroke-width")
    return inherited if w is None else _num(w, inherited)


def _set_width(el, w):
    st = el.get("style") or ""
    if _SW.search(st):
        el.set("style", _SW.sub(f"stroke-width:{w:.2f}", st))
    else:
        el.set("stroke-width", f"{w:.2f}")


def pen_fix(root, lo, hi):
    """Kéo mọi nét (trừ chữ) về khoảng [lo, hi] — lo/hi tính trong toạ độ SVG của lớp."""
    n = 0

    def walk(el, stroke, width):
        nonlocal n
        for ch in el:
            tag = _local(ch.tag)
            if tag in ("defs", "clippath", "lineargradient", "radialgradient", "marker", "text", "tspan",
                       "title", "desc"):
                continue
            s = _stroke_of(ch, stroke)
            w = _width_of(ch, width)
            if tag in ("path", "line", "polyline", "polygon", "rect", "circle", "ellipse") \
                    and s and s.lower() not in ("none", "transparent"):
                w0 = 1.0 if w is None else w
                if w0 > 0 and (w0 < lo or w0 > hi):
                    w = max(lo, min(hi, w0))
                    _set_width(ch, w)
                    n += 1
            walk(ch, s, w)
    walk(root, None, None)
    return n


# ---------------- uốn đường thẳng ----------------

def _parse_lines(d):
    """d chỉ gồm M/L/H/V/Z → danh sách nét [(points, closed)]; lệnh khác → None."""
    if not _ONLY_LINES.match(d or ""):
        return None
    toks = _TOK.findall(d)
    subs, pts, cmd, x, y, i = [], [], None, 0.0, 0.0, 0
    sx = sy = 0.0
    while i < len(toks):
        t = toks[i]
        if t.isalpha():
            cmd = t
            i += 1
            if cmd in "Zz":
                if pts:
                    subs.append((pts, True))
                pts, x, y = [], sx, sy
            continue
        if cmd is None:
            return None
        try:
            if cmd in "MmLl":
                a, b = float(toks[i]), float(toks[i + 1])
                i += 2
                if cmd in "ml":
                    a, b = x + a, y + b
                if cmd in "Mm":
                    if pts:
                        subs.append((pts, False))
                    pts, sx, sy = [], a, b
                    cmd = "l" if cmd == "m" else "L"
                x, y = a, b
                pts.append((x, y))
            elif cmd in "Hh":
                v = float(toks[i]); i += 1
                x = x + v if cmd == "h" else v
                pts.append((x, y))
            elif cmd in "Vv":
                v = float(toks[i]); i += 1
                y = y + v if cmd == "v" else v
                pts.append((x, y))
            else:
                return None
        except (IndexError, ValueError):
            return None
    if pts:
        subs.append((pts, False))
    return subs


def _bend(pts, closed, amp, rnd):
    """Mỗi đoạn dài: chia nhỏ, cong võng nhẹ (sin(πu)) + run nhỏ; đỉnh giữ nguyên nên góc không hở."""
    seq = list(pts) + ([pts[0]] if closed and len(pts) > 2 else [])
    out = [seq[0]]
    for (x0, y0), (x1, y1) in zip(seq, seq[1:]):
        L = math.hypot(x1 - x0, y1 - y0)
        if L < SEG_MIN:
            out.append((x1, y1))
            continue
        nx, ny = -(y1 - y0) / L, (x1 - x0) / L
        a = amp * max(0.35, min(2.4, L / 130))   # đường càng dài càng võng (như tay kéo bút)
        bow = (rnd() * 2 - 1) * a
        ph1, ph2 = rnd() * 6.28, rnd() * 6.28
        n = max(2, int(L / STEP))
        for k in range(1, n):
            u = k / n
            off = bow * math.sin(math.pi * u) + 0.35 * a * math.sin(math.pi * u) * (
                0.6 * math.sin(u * L / 23 + ph1) + 0.4 * math.sin(u * L / 11 + ph2))
            out.append((x0 + (x1 - x0) * u + nx * off, y0 + (y1 - y0) * u + ny * off))
        out.append((x1, y1))
    if closed and len(out) > 1:
        out = out[:-1]
    return out


def _d(subs):
    parts = []
    for pts, closed in subs:
        parts.append("M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in pts) + (" Z" if closed else ""))
    return " ".join(parts)


_GEOM = {"line": ("x1", "y1", "x2", "y2"), "rect": ("x", "y", "width", "height", "rx", "ry"),
         "polyline": ("points",), "polygon": ("points",), "path": ("d",)}


def _points_attr(v):
    nums = [float(x) for x in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", v or "")]
    return list(zip(nums[0::2], nums[1::2]))


def roughen(root, amp, seed, frame_w=1080):
    """Uốn line/polyline/polygon/rect(bo góc ≤ 8)/path chỉ có đoạn thẳng trong cây SVG (tại chỗ)."""
    n = 0

    def walk(el, key):
        nonlocal n
        for idx, ch in enumerate(list(el)):
            tag = _local(ch.tag)
            if tag in ("defs", "clippath", "lineargradient", "radialgradient", "marker", "text", "tspan"):
                continue
            if tag == "g":
                walk(ch, f"{key}/{idx}")
                continue
            subs = None
            try:
                if tag == "line":
                    subs = [([(float(ch.get("x1", 0)), float(ch.get("y1", 0))),
                              (float(ch.get("x2", 0)), float(ch.get("y2", 0)))], False)]
                elif tag in ("polyline", "polygon"):
                    p = _points_attr(ch.get("points"))
                    subs = [(p, tag == "polygon")] if len(p) >= 2 else None
                elif tag == "rect" and (_num(ch.get("rx"), 0) or 0) <= 8 and (_num(ch.get("ry"), 0) or 0) <= 8:
                    x, y = _num(ch.get("x"), 0), _num(ch.get("y"), 0)
                    w, h = _num(ch.get("width")), _num(ch.get("height"))
                    if w and h and w < 0.9 * frame_w and "%" not in (ch.get("width") or "") + (ch.get("height") or ""):
                        subs = [([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], True)]
                elif tag == "path":
                    subs = _parse_lines(ch.get("d"))
            except (TypeError, ValueError):
                subs = None
            if not subs:
                continue
            rnd = _rng(f"{seed}|{key}/{idx}")
            new = [(_bend(p, c, amp, rnd), c) for p, c in subs]
            for a in _GEOM[tag]:
                ch.attrib.pop(a, None)
            if tag == "line":
                ch.set("fill", "none")
            ch.tag = f"{{{SVG_NS}}}path" if ch.tag.startswith("{") else "path"
            ch.set("d", _d(new))
            n += 1
    walk(root, "r")
    return n


def apply(layer_svg, st, layer_id, k=1.0, seed=""):
    """SVG 1 lớp → SVG đã chuẩn nét/uốn theo phong cách. k = hệ số phóng của fit_transform (nét to theo k)."""
    pen, amp = st.get("pen"), st.get("rough")
    if not pen and not amp:
        return layer_svg
    if layer_id in ("bg",):
        return layer_svg
    try:
        root = ET.fromstring(layer_svg)
    except ET.ParseError:
        return layer_svg
    changed = 0
    if pen:
        changed += pen_fix(root, pen[0] / max(k, 0.05), pen[1] / max(k, 0.05))
    if amp:
        changed += roughen(root, amp / max(k, 0.05), f"{seed}|{layer_id}")
    if not changed:
        return layer_svg
    ET.register_namespace("", SVG_NS)
    return ET.tostring(root, encoding="unicode")
