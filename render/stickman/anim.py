"""Dựng video Người que: cử động từng lớp SVG theo lời đọc + tiêu đề + phụ đề (+ người dẫn, hiệu ứng TV).

Thời gian: mỗi cảnh dài = giọng đọc + 0,35 s. Lớp hiện ở data-at × thời lượng giọng; phụ đề chia theo
cụm nghĩa (dấu câu, ≤ max_words từ) và rải theo số ký tự trên thời lượng giọng — đây là ƯỚC LƯỢNG theo
độ dài chữ, không phải căn chỉnh từng từ với âm thanh.
Khung RGB đẩy thẳng vào ffmpeg qua jobctl (nút "Dừng" dừng ngay), ghi video.mp4.part rồi đổi tên.
"""
import math
import os
import re
import subprocess
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from render import jobctl, voicetags
from render.stickman import art as A
from render.stickman import inkline as IL
from render.stickman import physics as PH
from render.stickman import styles as S

W, H, FPS = 1080, 1920, 30
TAIL = 0.35          # giây nghỉ sau lời đọc mỗi cảnh
ENTER_S = {"pop": 0.35, "fade": 0.35, "slide-left": 0.45, "slide-right": 0.45, "rise": 0.45,
           "drop": 0.5, "cut": 0.0}
OUT_S = 0.12


# ---------------- tiện ích ----------------

@lru_cache(maxsize=64)
def font(spec, size):
    path, idx = spec
    try:
        return ImageFont.truetype(path, size, index=idx)
    except OSError:
        p, i = S.ARIAL_BOLD
        return ImageFont.truetype(p, size, index=i)


def clamp(x, lo=0.0, hi=1.0):
    return lo if x < lo else hi if x > hi else x


def ease_out(x):
    x = clamp(x)
    return 1 - (1 - x) ** 3


def ease_in_out(x):
    x = clamp(x)
    return 3 * x * x - 2 * x * x * x


def ease_back(x):
    x = clamp(x)
    c = 1.9
    return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2


def audio_dur(path):
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                   "-of", "csv=p=0", path]).decode().strip()
    return float(out)


def comp(dst, src, x, y):
    """alpha_composite cho phép toạ độ âm / tràn khung."""
    x, y = int(round(x)), int(round(y))
    sw, sh = src.size
    l, t = max(0, -x), max(0, -y)
    r, b = min(sw, W - x), min(sh, H - y)
    if r <= l or b <= t:
        return
    if (l, t, r, b) != (0, 0, sw, sh):
        src = src.crop((l, t, r, b))
    dst.alpha_composite(src, (x + l, y + t))


_ALPHA_LUT = {}


def with_alpha(img, a):
    if a >= 0.999:
        return img
    q = round(a * 32) / 32
    lut = _ALPHA_LUT.get(q)
    if lut is None:
        lut = _ALPHA_LUT[q] = [int(v * q) for v in range(256)]
    out = img.copy()
    out.putalpha(img.getchannel("A").point(lut))
    return out


def wrap(text, fnt, maxw, d):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if d.textlength(t, font=fnt) <= maxw or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


_D = ImageDraw.Draw(Image.new("RGB", (8, 8)))


# ---------------- nền ----------------

def background(st):
    img = Image.new("RGBA", (W, H), tuple(st["bg"]) + (255,))
    if st.get("grid"):
        rgba, step, ymax = st["grid"]
        g = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        gd = ImageDraw.Draw(g)
        for x in range(step // 2, W, step):
            gd.line([(x, 0), (x, ymax)], fill=tuple(rgba), width=2)
        for y in range(step // 2, ymax, step):
            gd.line([(0, y), (W, y)], fill=tuple(rgba), width=2)
        img.alpha_composite(g)
    return img


def topbar(img, st, meta, idx, n):
    """Thanh trên kiểu bản tin TV (B3): nhãn series · tập, chấm tiến độ, số cảnh."""
    d = ImageDraw.Draw(img)
    f = font(S.AVENIR_BOLD, 26)
    gray = (150, 156, 166, 255)
    d.text((60, 74), (meta.get("label") or "").upper()[:40], font=f, fill=gray)
    cnt = f"{idx + 1:02d} / {n:02d}"
    d.text((W - 60 - d.textlength(cnt, font=f), 74), cnt, font=f, fill=gray)
    dots = min(n, 12)
    x0 = W / 2 - (dots - 1) * 13
    for i in range(dots):
        c = (235, 238, 242, 255) if i == idx else (80, 86, 96, 255)
        d.rectangle([x0 + i * 26 - 6, 84, x0 + i * 26 + 6, 92], fill=c)


# ---------------- tiêu đề cảnh ----------------

def heading_img(st, text):
    """Ảnh tiêu đề (RGBA, cỡ khung) + (x0, x1, y_dưới) để vẽ gạch chân."""
    hs = st["heading"]
    text = (text or "").strip()
    if hs.get("upper"):
        text = text.upper()
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if not text:
        return img, None
    d = ImageDraw.Draw(img)
    size = hs["size"]
    maxw = W - 2 * hs.get("x", 70)
    for _ in range(8):
        fnt = font(hs["font"], size)
        lines = wrap(text, fnt, maxw, d)
        if len(lines) <= 2 or size <= 48:
            break
        size -= 8
    y0 = y = hs["y"]
    lh = int(size * 1.12)
    lines = lines[:3]
    pos, x_min, x_max = [], W, 0
    for ln in lines:
        w = d.textlength(ln, font=fnt)
        x = hs.get("x", 70) if hs["align"] == "left" else (W - w) / 2
        pos.append((x, y, ln))
        x_min, x_max = min(x_min, x), max(x_max, x + w)
        y += lh
    if hs.get("box"):   # nhãn nền sau tiêu đề (phong cách cảnh phủ kín)
        _label(d, (x_min, y0, x_max, y0 + lh * len(lines)), hs["box"], hs.get("outline"))
    bottom = y0
    for x, yy, ln in pos:
        _text(d, (x, yy), ln, fnt, hs["color"], hs.get("stroke"))
        bottom = max(bottom, d.textbbox((x, yy), ln, font=fnt)[3])   # đáy chữ thật (font có dấu thấp)
    return img, (x_min, x_max, max(y + 4, bottom + 12))


def _text(d, xy, text, fnt, color, stroke=None):
    """Chữ, có viền (stroke) nếu phong cách đặt chữ trên cảnh màu."""
    if stroke:
        d.text(xy, text, font=fnt, fill=tuple(color) + (255,), stroke_width=stroke[1],
               stroke_fill=tuple(stroke[0]) + (255,))
    else:
        d.text(xy, text, font=fnt, fill=tuple(color) + (255,))


def _label(d, box, spec, outline=None):
    """Nhãn nền bo góc sau chữ: spec = (rgba, đệm, bo góc)."""
    rgba, pad, rad = spec
    x0, y0, x1, y1 = box
    d.rounded_rectangle([x0 - pad, y0 - pad * 0.6, x1 + pad, y1 + pad * 0.9], radius=rad, fill=tuple(rgba),
                        outline=tuple(outline) + (255,) if outline else None, width=3 if outline else 0)


def underline_img(st, span, seed):
    hs = st["heading"]
    if not span or not hs.get("underline"):
        return None
    x0, x1, y = span
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    pts = []
    for i in range(13):
        t = i / 12
        pts.append((x0 - 6 + (x1 - x0 + 12) * t, y + 3 * math.sin(t * 5 + seed)))
    d.line(pts, fill=tuple(hs["underline"]) + (255,), width=12 if hs["size"] < 100 else 9, joint="curve")
    return img


def wipe(img, frac, x0=0, x1=W):
    """Hiện dần từ trái sang phải (frac 0–1) trong khoảng x0–x1."""
    if frac >= 1:
        return img
    cut = int(x0 + (x1 - x0) * clamp(frac))
    if cut <= 0:
        return None
    return img.crop((0, 0, cut, img.size[1]))


# ---------------- phụ đề ----------------

def phrases(text, max_words):
    text = " ".join(voicetags.strip(text or "").split())
    parts = [p.strip() for p in re.split(r"(?<=[,.;:!?…])\s+|\s+[—–]\s+", text) if p.strip()]
    out = []
    for p in parts:
        words = p.split()
        k = max(1, math.ceil(len(words) / max_words))
        size = math.ceil(len(words) / k)
        out += [" ".join(words[i:i + size]) for i in range(0, len(words), size)]
    return out


def caption_plan(text, speech, st, wt=None):
    """[(bắt đầu, kết thúc, cụm chữ, [(s, e) từng chữ] | None)]. wt = mốc từng chữ từ render/align.py
    (giọng thật) → cụm và chữ khớp đúng lúc đọc; không có thì ước lượng theo số ký tự như trước."""
    cs = st["caption"]
    ph = phrases(text, cs["max_words"])
    if not ph:
        return []
    if wt:
        toks = [x for x in wt if x["w"] not in ("—", "–", "-")]
        n = sum(len(p.split()) for p in ph)
        if len(toks) == n:
            plan, i = [], 0
            for p in ph:
                k = len(p.split())
                ws = [(x["s"], x["e"]) for x in toks[i:i + k]]
                plan.append([ws[0][0], 0.0, p, ws])
                i += k
            plan[0][0] = 0.0
            for j in range(len(plan)):
                plan[j][1] = plan[j + 1][0] if j + 1 < len(plan) else max(speech, plan[j][3][-1][1]) + TAIL
            return [tuple(x) for x in plan]
    weights = [len(p) + 4 for p in ph]
    tot = sum(weights)
    t, plan = 0.0, []
    for p, w in zip(ph, weights):
        d = speech * w / tot
        plan.append((t, t + d, p, None))
        t += d
    return plan


def active_word(entry, t):
    """Chỉ số chữ đang đọc trong cụm (karaoke); -1 = chưa tới chữ nào."""
    a, b, p, ws = entry
    n = len(p.split())
    if ws:
        k = -1
        for i, (s0, _) in enumerate(ws):
            if t >= s0 - 0.04:
                k = i
        return k
    return min(n - 1, int(n * clamp((t - a) / max(0.01, b - a))))


def _norm(w):
    return re.sub(r"[^\wÀ-ỹ]", "", w.lower())


def _lum(c):
    f = [(v / 255) / 12.92 if v / 255 <= 0.03928 else ((v / 255 + 0.055) / 1.055) ** 2.4 for v in c[:3]]
    return 0.2126 * f[0] + 0.7152 * f[1] + 0.0722 * f[2]


def _contrast(a, b):
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


@lru_cache(maxsize=64)
def _kw_on_bg(hl, bg, min_ratio=3.0):
    """Màu chữ từ khoá trên nền giấy: giữ màu nhấn nếu đủ tương phản, không thì tối dần (vàng → vàng đất)."""
    c = tuple(hl)
    for _ in range(12):
        if _contrast(c, bg) >= min_ratio:
            break
        c = tuple(int(v * 0.85) for v in c)
    return c


def _hl_color(st):
    cs, hs = st["caption"], st["heading"]
    return tuple(cs.get("hl") or hs.get("underline") or (255, 204, 51))


def caption_img(st, phrase, nwords=None, keywords=(), active=None):
    """Ảnh phụ đề. nwords = số từ đã hiện (kiểu B5 hiện dần từng từ). active = chữ đang đọc (karaoke):
    chữ đó nằm trong ô màu nhấn, chữ chưa đọc mờ hơn. Từ khoá luôn mang màu nhấn."""
    cs = st["caption"]
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    text = phrase.upper() if cs.get("upper") else phrase
    fnt = font(cs["font"], cs["size"])
    kw = set()
    for k in keywords:
        kw.update(_norm(x) for x in k.split())
    if cs.get("mode") == "words":
        # Khối chữ trái-dưới, tối đa 3 dòng, từ khoá trong ô đỏ chữ trắng
        words = text.split()
        x0, y, maxw = cs.get("x", 60), cs["y"], cs.get("w", 560)
        lh = int(cs["size"] * 1.3)
        x, shown = x0, words if nwords is None else words[:nwords]
        for wd in shown:
            wl = d.textlength(wd, font=fnt)
            if x > x0 and x + wl > x0 + maxw:
                x, y = x0, y + lh
            if _norm(wd) in kw:
                d.rectangle([x - 8, y + 2, x + wl + 8, y + cs["size"] * 1.18], fill=tuple(cs["hl"]) + (255,))
                d.text((x, y), wd, font=fnt, fill=(255, 255, 255, 255))
            else:
                d.text((x, y), wd, font=fnt, fill=tuple(cs["color"]) + (255,))
            x += wl + d.textlength(" ", font=fnt)
        return img
    lines = wrap(text, fnt, W - 140, d)[:cs.get("lines", 1) + 1]
    lh = int(cs["size"] * 1.25)
    y = cs["y"] - (len(lines) - 1) * int(cs["size"] * 0.6)
    if cs.get("box"):
        wmax = max(d.textlength(ln, font=fnt) for ln in lines)
        _label(d, ((W - wmax) / 2, y, (W + wmax) / 2, y + lh * len(lines) - int(cs["size"] * 0.15)), cs["box"])
    if active is None:
        for ln in lines:
            w = d.textlength(ln, font=fnt)
            _text(d, ((W - w) / 2, y), ln, fnt, cs["color"], cs.get("stroke"))
            y += lh
        return img
    hl = _hl_color(st)
    on_hl = (20, 20, 22) if sum(hl) > 420 else (255, 255, 255)
    kw_col = hl
    if not cs.get("stroke"):   # chữ không viền: từ khoá phải đọc rõ trên nền giấy
        ul = st["heading"].get("underline")
        kw_col = (tuple(ul) if ul and _contrast(ul, st["bg"]) >= 3.0 and _contrast(hl, st["bg"]) < 3.0
                  else _kw_on_bg(hl, tuple(st["bg"])))
    sp = d.textlength(" ", font=fnt)
    wi = 0
    for ln in lines:
        x = (W - d.textlength(ln, font=fnt)) / 2
        for wd in ln.split():
            wl = d.textlength(wd, font=fnt)
            if wi == active:
                d.rounded_rectangle([x - 10, y - cs["size"] * 0.02, x + wl + 10, y + cs["size"] * 1.2],
                                    radius=10, fill=hl + (255,))
                d.text((x, y), wd, font=fnt, fill=on_hl + (255,))
            else:
                col = kw_col if _norm(wd) in kw else tuple(cs["color"])
                if wi > active and not cs.get("box"):   # chưa đọc: mờ (không áp cho chữ trên nhãn nền)
                    col_a = col + (150,)
                    if cs.get("stroke"):
                        d.text((x, y), wd, font=fnt, fill=col_a, stroke_width=cs["stroke"][1],
                               stroke_fill=tuple(cs["stroke"][0]) + (150,))
                    else:
                        d.text((x, y), wd, font=fnt, fill=col_a)
                else:
                    _text(d, (x, y), wd, fnt, col, cs.get("stroke"))
            x += wl + sp
            wi += 1
        y += lh
    return img


# ---------------- lớp hình ----------------

class Layer:
    def __init__(self, meta, full, t_speech, phys=True, react_t=()):
        self.m = meta
        self.phys = phys
        self.react_t = [x for x in react_t if x is not None]
        self.ph = PH.phase(meta.get("id", ""))
        bb = full.getchannel("A").getbbox()
        self.ok = bb is not None
        if not self.ok:
            return
        bw, bh = bb[2] - bb[0], bb[3] - bb[1]
        self.pad = pad = int(max(40, 0.12 * max(bw, bh)))
        self.box = bb
        self.x, self.y = bb[0] - pad, bb[1] - pad
        self.img = full.crop((bb[0] - pad, bb[1] - pad, bb[2] + pad, bb[3] + pad))
        piv = meta.get("pivot")
        if not piv or not (bb[0] - 400 <= piv[0] <= bb[2] + 400 and bb[1] - 400 <= piv[1] <= bb[3] + 400):
            piv = ((bb[0] + bb[2]) / 2, bb[3])
        self.piv = (piv[0] - self.x, piv[1] - self.y)          # trong toạ độ ảnh cắt
        self.t_in = meta["at"] * t_speech
        self.t_out = meta["out"] * t_speech if meta.get("out") else None
        e = meta["enter"]
        self.enter_s = (0.5 + 0.5 * clamp(bw / 900)) if e == "draw" else ENTER_S.get(e, 0.35)

    def draw(self, frame, t, t_end):
        if not self.ok or t < self.t_in:
            return
        for a, b in getattr(self, "held", ()):   # nhân vật đang cầm (ActorLayer vẽ vật trên tay)
            if a <= t < b + HOLD_FLY:
                return
        if self.t_out is not None and t >= self.t_out + OUT_S:
            return
        m, e = self.m, self.m["enter"]
        k = 1.0 if self.enter_s <= 0 else (t - self.t_in) / self.enter_s
        tt = t - self.t_in
        alpha, dx, dy, sc, rot, wp = 1.0, 0.0, 0.0, 1.0, 0.0, None
        if self.phys:
            dx, dy, sc, rot, alpha, wp = self._enter_phys(e, k, tt)
        elif k < 1:
            if e == "pop":
                sc = 0.55 + 0.45 * ease_back(k)
                alpha = clamp(k * 2.5)
            elif e == "fade":
                alpha = ease_out(k)
            elif e == "slide-left":
                dx, alpha = -180 * (1 - ease_out(k)), clamp(k * 2)
            elif e == "slide-right":
                dx, alpha = 180 * (1 - ease_out(k)), clamp(k * 2)
            elif e == "rise":
                dy, alpha = 140 * (1 - ease_out(k)), clamp(k * 2)
            elif e == "drop":
                dy = -260 * (1 - ease_back(k))
                alpha = clamp(k * 3)
            elif e == "draw":
                wp = ease_in_out(k)
        idle = m["idle"]
        if self.phys:
            a, b, c = self._idle_phys(idle, tt)
            dy, rot, sc = dy + a, rot + b, sc * c
            if idle == "shake":
                amp = 4.0 if tt < 1.2 else 1.6
                dx += amp * math.sin(tt * 47)
                dy += amp * 0.5 * math.sin(tt * 61 + 1)
        elif idle == "bob":
            dy += 5 * math.sin(2 * math.pi * tt / 1.4)
        elif idle == "sway":
            rot += 2.4 * math.sin(2 * math.pi * tt / 2.4)
        elif idle == "nod":
            rot += 4.0 * math.sin(2 * math.pi * tt / 0.9) * math.exp(-tt / 2.2)
        elif idle == "shake":
            amp = 4.0 if tt < 1.2 else 1.6
            dx += amp * math.sin(tt * 47)
            dy += amp * 0.5 * math.sin(tt * 61 + 1)
        elif idle in ("pulse", "breathe"):
            sc *= 1 + 0.03 * math.sin(2 * math.pi * tt / 1.2)
        # phản ứng với lời đọc (data-react): nảy lên + phình nhẹ rồi tắt dần
        for tr in self.react_t:
            u = t - tr
            if 0 < u < 1.6:
                dy -= 26 * PH.impulse(u, 1.7, 4.2)
                sc *= 1 + 0.07 * PH.impulse(u, 2.6, 5.5)
        if m.get("move"):
            end = (self.t_out if self.t_out is not None else t_end - 0.3)
            span = max(0.3, end - self.t_in - self.enter_s)
            q = (tt - self.enter_s) / span
            if self.phys:   # minimum-jerk, tới nơi hơi trôi quá rồi lắc về
                p = PH.min_jerk(q) - 0.05 * PH.impulse((q - 1) * span, 1.6, 4.0)
            else:
                p = ease_in_out(q)
            dx += m["move"][0] * p
            dy += m["move"][1] * p
        if self.t_out is not None and t >= self.t_out:
            alpha *= 1 - (t - self.t_out) / OUT_S
        img = self.img
        if abs(sc - 1) > 0.002 or abs(rot) > 0.02:
            img = self._affine(sc, rot)
        if wp is not None:
            bw = self.box[2] - self.box[0]
            img = wipe(img, wp, self.pad, self.pad + bw)
            if img is None:
                return
        img = with_alpha(img, alpha)
        comp(frame, img, self.x + dx, self.y + dy)

    def _enter_phys(self, e, k, tt):
        """Bay vào bằng lò xo: vượt đích một chút rồi dừng (không còn easing cố định)."""
        dx = dy = rot = 0.0
        sc, alpha, wp = 1.0, 1.0, None
        if e == "pop":
            sc = 0.55 + 0.45 * PH.spring(tt, 0.5, 2.6)
            alpha = clamp(k * 2.5)
        elif e == "fade":
            alpha = ease_out(k)
        elif e in ("slide-left", "slide-right"):
            dx = (-180 if e == "slide-left" else 180) * (1 - PH.spring(tt, 0.6, 1.9))
            alpha = clamp(k * 2)
        elif e == "rise":
            dy = 140 * (1 - PH.spring(tt, 0.6, 1.9))
            alpha = clamp(k * 2)
        elif e == "drop":
            dy = -260 * (1 - PH.spring(tt, 0.45, 2.1))
            alpha = clamp(k * 3)
            if 0 < tt < 1.2:   # chạm đất: bẹp nhẹ rồi bật lại
                sc = 1 + 0.03 * PH.impulse(tt - 0.18, 3.0, 6.0)
        elif e == "draw" and k < 1:
            wp = ease_in_out(k)
        return dx, dy, sc, rot, alpha, wp

    def _idle_phys(self, idle, tt):
        """Chuyển động chờ: sin nhiều tầng biên độ nhỏ, mỗi lớp lệch pha (→ dy, rot, scale)."""
        u = tt + self.ph
        if idle == "bob":
            return 2.2 * PH.wobble(u * 1.6), 0.0, 1.0
        if idle == "sway":
            return 0.0, 1.8 * PH.wobble(u * 0.9), 1.0
        if idle == "nod":   # gật vài cái rồi thỉnh thoảng gật nhẹ lại
            r = 4.5 * PH.impulse(tt, 1.15, 0.9) + 1.2 * PH.impulse((tt - 2.4) % 4.8, 1.15, 1.6)
            return 0.0, r, 1.0
        if idle == "pulse":
            return 0.0, 0.0, 1 + 0.03 * (0.5 + 0.5 * math.sin(2 * math.pi * tt / 1.2))
        if idle == "breathe":
            return 0.0, 0.0, 1 + 0.006 * math.sin(2 * math.pi * tt / 3.4 + self.ph)
        return 0.0, 0.0, 1.0

    def _affine(self, sc, rot):
        cx, cy = self.piv
        th = math.radians(rot)
        c, s = math.cos(th) / sc, math.sin(th) / sc
        a, b, d, e = c, s, -s, c
        data = (a, b, cx - a * cx - b * cy, d, e, cy - d * cx - e * cy)
        return self.img.transform(self.img.size, Image.AFFINE, data, resample=Image.BICUBIC)


def react_times(metas, t_speech, text="", wt=None):
    """{id lớp: [giây]} — lúc giọng đọc tới từ trong data-react (mốc thật nếu có, không thì ước theo vị trí chữ)."""
    out = {}
    plain = voicetags.strip(text or "")
    low = _norm(plain)
    for m in metas:
        ts = []
        for w in m.get("react") or ():
            tr = None
            if wt:
                from render import align as AL
                tr = AL.find(wt, w, after=m["at"] * t_speech - 0.3)
                if tr is None:
                    tr = AL.find(wt, w)
            elif low:
                i = low.find(_norm(w))
                if i >= 0:
                    tr = t_speech * i / max(1, len(low))
            if tr is not None:
                ts.append(max(tr, m["at"] * t_speech + 0.25))
        out[m["id"]] = ts
    return out


HOLD_FLY = 0.4   # giây vật bay từ chỗ cũ vào tay / từ tay về chỗ cũ


class ActorLayer:
    """Nhân vật xương (rig.py) của 1 cảnh: tư thế đổi đúng lúc giọng đọc tới `word`, chỉ/đi tới lớp `target`."""

    def __init__(self, spec, st, layers, t_speech, text="", wt=None, persona=None):
        from render.stickman import rig as RG
        b = S.actor_box(st)
        self.ok = True
        self.ground, self.h = b["ground"], b["h"]
        side = spec.get("side", "left")
        x0 = b["left"] if side == "left" else b["right"]
        boxes = {ly.m["id"]: ly.box for ly in layers if getattr(ly, "box", None)}
        plain = voicetags.strip(text or "")
        low = _norm(plain)
        acts = [{"t": 0.0, "act": spec.get("start") or "stand"}]
        self.x_start = x0
        if spec.get("enter"):   # đi từ mép khung vào chỗ đứng
            self.x_start = -140 if side == "left" else W + 140
            acts = [{"t": 0.0, "act": "walk", "to_x": x0, "x": x0},
                    {"t": abs(x0 - self.x_start) / 240 + 0.3, "act": spec.get("start") or "stand"}]
        lay = {ly.m["id"]: ly for ly in layers if getattr(ly, "box", None)}
        self.holds = []   # [(layer, t_cầm, t_đặt)]
        last, n = 0.25, len(spec.get("actions") or [])
        for i, a in enumerate(spec.get("actions") or []):
            tr = None
            w = a.get("word") or ""
            if wt and w:
                from render import align as AL
                tr = AL.find(wt, w, after=last - 0.2) or AL.find(wt, w)
            elif low and w:
                k = low.find(_norm(w))
                tr = t_speech * k / max(1, len(low)) if k >= 0 else None
            if tr is None:   # không thấy chữ → rải đều theo thứ tự
                tr = t_speech * (i + 1) / (n + 1)
            tr = max(last, min(tr, t_speech - 0.3))
            if a["act"] == "hold" and spec.get("enter") and tr < acts[-1]["t"]:
                tr = acts[-1]["t"] + 0.1   # đang đi vào thì chưa cầm
            it = {"t": tr, "act": a["act"]}
            if a["act"] == "hold" and a.get("target") in lay:
                self.holds.append([lay[a["target"]], tr, 1e9])
            if a["act"] in ("put", "hold") and self.holds and self.holds[-1][2] == 1e9 and self.holds[-1][1] < tr:
                self.holds[-1][2] = tr
            bb = boxes.get(a.get("target"))
            if a["act"] == "point" and bb:
                it["target"] = ((bb[0] + bb[2]) / 2, bb[1] + (bb[3] - bb[1]) * 0.4)
            if a["act"] == "walk":
                x0_, x1_ = st["stage"][0], st["stage"][2]
                if bb:   # đứng cạnh vật, phía gần nhân vật
                    cx = (bb[0] + bb[2]) / 2
                    pos = [x for x in acts if "x" in x]
                    here = pos[-1]["x"] if pos else x0
                    gap = (bb[2] - bb[0]) / 2 + 110
                    to = cx - gap if here < cx else cx + gap
                else:
                    to = {"left": b["left"], "center": (x0_ + x1_) / 2, "right": b["right"]}[a.get("to", "center")]
                it["to_x"] = max(x0_ + 90, min(x1_ - 90, to))
                it["x"] = it["to_x"]
            acts.append(it)
            last = tr + 0.5
        ink = tuple(st["heading"].get("color") or (28, 28, 30))[:3]
        acc = tuple(st["heading"].get("underline") or (214, 64, 52))[:3]
        for ly, a_, b_ in self.holds:
            ly.held = getattr(ly, "held", []) + [(a_, b_)]
        self.held_img = {}
        self.actor = RG.Actor(acts, x0=self.x_start, ground=self.ground, h=self.h, look=st.get("rig") or "stick",
                              ink=ink, accent=acc, dir0=1 if side == "left" else -1, persona=persona)
        self.y0 = max(0, self.ground - self.h - 260)
        self.size = (W, min(H, self.ground + 60) - self.y0)
        self.m = {"id": "_actor"}

    def _obj(self, ly):
        """Ảnh vật được cầm (cắt sát, thu nhỏ để vừa tay: ≤ 42 % chiều cao nhân vật) + tỉ lệ."""
        if id(ly) not in self.held_img:
            bw, bh = ly.box[2] - ly.box[0], ly.box[3] - ly.box[1]
            im = ly.img.crop((ly.pad, ly.pad, ly.pad + bw, ly.pad + bh))
            k = min(1.0, 0.42 * self.h / max(bw, bh, 1))
            self.held_img[id(ly)] = (im.resize((max(1, int(bw * k)), max(1, int(bh * k))), Image.LANCZOS)
                                     if k < 0.999 else im, k)
        return self.held_img[id(ly)]

    def draw(self, frame, t, t_end):
        from render.stickman import rig as RG
        img = RG.render_frame([self.actor], t, self.size, (0, self.y0))
        frame.alpha_composite(img, (0, self.y0))
        for ly, a, b in self.holds:   # vật trên tay: bay vào (vòng cung) → theo tay → bay về chỗ cũ
            if not (a <= t < b + HOLD_FLY):
                continue
            small, k = self._obj(ly)
            ox, oy = (ly.box[0] + ly.box[2]) / 2, (ly.box[1] + ly.box[3]) / 2
            hx, hy = self.actor.hand(t)
            hy -= small.height * 0.32   # vật nằm trên lòng bàn tay
            if t < a + HOLD_FLY:
                u = PH.min_jerk((t - a) / HOLD_FLY)
            elif t >= b:
                u = 1 - PH.min_jerk((t - b) / HOLD_FLY)
            else:
                u = 1.0
            x = ox + (hx - ox) * u
            y = oy + (hy - oy) * u - 90 * math.sin(math.pi * u) * (u < 1)
            sc = 1 + (k - 1) * u   # to dần/nhỏ dần giữa cỡ gốc và cỡ cầm tay
            im = small if abs(sc - k) < 0.01 else ly.img.crop((ly.pad, ly.pad, ly.pad + ly.box[2] - ly.box[0],
                                                               ly.pad + ly.box[3] - ly.box[1])).resize(
                (max(1, int((ly.box[2] - ly.box[0]) * sc)), max(1, int((ly.box[3] - ly.box[1]) * sc))), Image.BILINEAR)
            comp(frame, im, x - im.width / 2, y - im.height / 2)


def build_layers(svg, st, t_speech, text="", wt=None, phys=True, seed="", actor=None, persona=None):
    metas = A.layers(svg)
    reacts = react_times(metas, t_speech, text, wt) if phys else {}
    def mk(m, f):
        return Layer(m, f, t_speech, phys=phys, react_t=reacts.get(m["id"], ()))
    if st.get("full"):   # cảnh phủ kín: nhân vật đứng trên nền đã vẽ sẵn → không co giãn riêng
        fulls = [layer_fx(A.rasterize(IL.apply(m["svg"], st, m["id"], 1.0, seed)), st) for m in metas]
        return [ly for ly in (mk(m, f) for m, f in zip(metas, fulls)) if ly.ok]
    # cảnh có nhân vật xương: Claude vẽ theo đúng toạ độ đã hẹn (chừa chỗ, mặt đất) → không co giãn
    tr = None if actor else fit_transform(metas, st["stage"])
    k = 1.0
    if tr:   # co giãn trong SVG (nét vẫn sắc), điểm xoay / quãng trượt đổi theo
        k, tx, ty = tr
        for m in metas:
            m["svg"] = A.wrap_transform(m["svg"], f"translate({tx:.1f} {ty:.1f}) scale({k:.4f})")
            if m.get("pivot"):
                m["pivot"] = (tx + k * m["pivot"][0], ty + k * m["pivot"][1])
            if m.get("move"):
                m["move"] = (m["move"][0] * k, m["move"][1] * k)
    fulls = [A.rasterize(IL.apply(m["svg"], st, m["id"], k, seed)) for m in metas]
    fulls = [layer_fx(f, st) for f in fit_stage(fulls, st["stage"])]   # chốt chặn cuối (vd viewBox lạ)
    out = [ly for ly in (mk(m, f) for m, f in zip(metas, fulls)) if ly.ok]
    if actor:
        try:
            if persona is None or persona.get("look") != st.get("rig"):
                from render.stickman import rig as RG   # nhân dạng hợp kiểu vẽ của cảnh (mix: stick/ink)
                persona = RG.persona((persona or {}).get("seed", seed), st.get("rig") or "stick", st.get("palette"))
            out.append(ActorLayer(actor, st, out, t_speech, text, wt, persona=persona))
        except Exception:   # nhân vật lỗi không làm hỏng cảnh
            pass
    return out


def fit_transform(metas, stage, grow=1.35):
    """(k, tx, ty) để cụm hình lấp khu vực vẽ: thu nhỏ nếu tràn, phóng to tới `grow` lần nếu quá nhỏ.
    Đo bằng ảnh nhỏ 1/4. None = giữ nguyên (đã vừa, hoặc viewBox không phải 0 0 1080 1920)."""
    if any(f'viewBox="0 0 {W} {H}"' not in m["svg"][:400] for m in metas):
        return None
    boxes = []
    for m in metas:
        b = A.rasterize(m["svg"], scale=0.25).getchannel("A").getbbox()
        if b:
            boxes.append([v * 4 for v in b])
    if not boxes:
        return None
    x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
    x1, y1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
    sx0, sy0, sx1, sy1 = stage
    sw, sh = (sx1 - sx0) * 0.94, (sy1 - sy0) * 0.94
    k = min(grow, sw / max(1, x1 - x0), sh / max(1, y1 - y0))
    inside = x0 >= sx0 - 24 and y0 >= sy0 - 24 and x1 <= sx1 + 24 and y1 <= sy1 + 24
    if inside and k < 1.08:
        return None
    # giữ vị trí ngang tương đối của cụm hình trong khu vực (trái/phải), canh giữa theo chiều dọc
    cx = (x0 + x1) / 2
    rel = clamp((cx - sx0) / max(1, sx1 - sx0))
    nw, nh = (x1 - x0) * k, (y1 - y0) * k
    nx = sx0 + (sx1 - sx0 - nw) * rel
    nx = max(sx0 + 0.03 * (sx1 - sx0), min(nx, sx1 - nw - 0.03 * (sx1 - sx0)))
    ny = sy0 + (sy1 - sy0 - nh) / 2
    return k, nx - k * x0, ny - k * y0


def fit_stage(fulls, stage):
    """Hình tràn khỏi khu vực vẽ (đè tiêu đề/phụ đề) → thu nhỏ đều và đặt lại vào giữa khu vực."""
    boxes = [b for b in (f.getchannel("A").getbbox() for f in fulls) if b]
    if not boxes:
        return fulls
    x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
    x1, y1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
    sx0, sy0, sx1, sy1 = stage
    tol = 24
    if x0 >= sx0 - tol and y0 >= sy0 - tol and x1 <= sx1 + tol and y1 <= sy1 + tol:
        return fulls
    k = min(1.0, (sx1 - sx0) / max(1, x1 - x0), (sy1 - sy0) / max(1, y1 - y0))
    nx = sx0 + ((sx1 - sx0) - (x1 - x0) * k) / 2
    ny = sy0 + ((sy1 - sy0) - (y1 - y0) * k) / 2
    out = []
    for f in fulls:
        g = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        part = f.crop((x0, y0, x1, y1))
        if k < 1:
            part = part.resize((max(1, int((x1 - x0) * k)), max(1, int((y1 - y0) * k))), Image.LANCZOS)
        g.alpha_composite(part, (int(nx), int(ny)))
        out.append(g)
    return out


# ---------------- v2.4: hiệu ứng phong cách, cảnh đồ hoạ động, tiếng hiệu ứng ----------------

def layer_fx(img, st):
    """Hiệu ứng riêng phần hình (không đụng chữ tiêu đề/phụ đề): pixel = vỡ hạt ô 10 px."""
    if st.get("layer_fx") == "pixel":
        k = 8
        small = img.resize((W // k, H // k), Image.BOX)
        a = small.getchannel("A").point(lambda v: 255 if v > 110 else 0)   # mép ô sắc, không viền mờ
        small.putalpha(a)
        return small.resize((W, H), Image.NEAREST)
    return img


@lru_cache(maxsize=4)
def finish_overlay(kind):
    """Lớp phủ cả khung: paper = vân giấy + tối nhẹ mép; glow = đèn hắt sau màn (giữa sáng, mép tối ấm)."""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    r = np.sqrt(((xx - W / 2) / (W * 0.62)) ** 2 + ((yy - H / 2) / (H * 0.62)) ** 2)
    if kind == "paper":
        rng = np.random.default_rng(7)
        fine = rng.standard_normal((H // 2, W // 2)).astype(np.float32)
        fine = np.asarray(Image.fromarray(((fine * 18) + 128).clip(0, 255).astype(np.uint8)).resize((W, H), Image.BILINEAR),
                          dtype=np.float32) - 128
        fib = rng.standard_normal((H // 24, W // 6)).astype(np.float32)   # thớ giấy dọc
        fib = np.asarray(Image.fromarray(((fib * 30) + 128).clip(0, 255).astype(np.uint8)).resize((W, H), Image.BICUBIC),
                         dtype=np.float32) - 128
        a = np.clip(np.abs(fine) * 0.9 + np.abs(fib) * 0.35, 0, 70) * 0.55
        tone = np.where(fine + fib * 0.4 > 0, 255, 60).astype(np.uint8)   # hạt sáng/tối xen kẽ
        grain = Image.fromarray(np.dstack([tone, (tone * 0.95).astype(np.uint8), (tone * 0.85).astype(np.uint8),
                                           a.astype(np.uint8)]), "RGBA")
        va = (np.clip((r - 0.75) / 0.7, 0, 1) ** 2 * 60).astype(np.uint8)   # tối mép mềm, không viền
        z = np.zeros_like(va)
        grain.alpha_composite(Image.fromarray(np.dstack([z + 70, z + 50, z + 30, va]), "RGBA"))
        return grain
    if kind == "glow":
        a = (np.clip((r - 0.35) / 0.75, 0, 1) ** 1.3 * 190).astype(np.uint8)
        z = np.zeros_like(a)
        return Image.fromarray(np.dstack([z + 40, z + 14, z + 4, a]), "RGBA")
    return None


def apply_finish(frame, st):
    ov = finish_overlay(st.get("finish")) if st.get("finish") in ("paper", "glow") else None
    if ov is not None:
        frame.alpha_composite(ov)


def build_scene(art, st, t_speech, sid=None, sc=None, wt=None, phys=True, persona=None):
    """Các phần tử hình của 1 cảnh: lớp SVG người que, hoặc 1 cảnh đồ hoạ động (art['motion']).
    wt = mốc từng chữ của lời đọc (render/align.py) — chữ động khớp đúng lúc chữ được đọc."""
    if art.get("motion"):
        from render.stickman import motion as MO
        return [MO.MotionScene(st, art["motion"], t_speech, wt=wt)]
    if art.get("photo"):   # ảnh thật (v3.3)
        from render.stickman import photo as PHO
        return [PHO.PhotoScene(st, art["photo"], t_speech, art.get("photo_base"), wt=wt)]
    return build_layers(art["svg"], st, t_speech, text=(sc or {}).get("text", ""), wt=wt, phys=phys,
                        seed=(sc or {}).get("title", ""), actor=art.get("actor") if st.get("rig") else None,
                        persona=persona)


ENTER_SFX = {"pop": "pop", "slide-left": "whoosh", "slide-right": "whoosh", "rise": "whoosh",
             "drop": "thud", "draw": "scratch"}


def scene_events(art, st, t_speech, wt=None, sc=None, phys=True):
    """Tiếng hiệu ứng của 1 cảnh [(giây trong cảnh, loại)] — tính từ dữ liệu, không cần vẽ."""
    ev = []
    if st["heading"].get("enter") == "pop":
        ev.append((0.02, "pop"))
    elif st["heading"].get("enter") == "draw":
        ev.append((0.02, "scratch"))
    if art.get("motion"):
        from render.stickman import motion as MO
        try:
            ev += MO.MotionScene(st, art["motion"], t_speech, wt=wt).events()
        except Exception:
            pass
        return ev
    if art.get("photo"):
        from render.stickman import photo as PHO
        try:
            ev += PHO.PhotoScene(st, art["photo"], t_speech, art.get("photo_base"), wt=wt).events()
        except Exception:
            pass
        return ev
    try:
        metas = A.layers(art["svg"])
    except Exception:
        return ev
    for m in metas:
        k = ENTER_SFX.get(m["enter"])
        if k and m["id"] not in ("bg", "ground", "_loose"):
            ev.append((m["at"] * t_speech, k))
        if m.get("move"):
            ev.append((m["at"] * t_speech + 0.5, "swish"))
    if phys:
        for ts in react_times(metas, t_speech, (sc or {}).get("text", ""), wt).values():
            ev += [(x, "pop") for x in ts]
    return ev


def est_speech(sc):
    words = len(voicetags.strip(sc.get("text", "")).split())
    return max(2.5, words / 2.5)


def _still_rgb(sc, art, st, layers, sp, t, caption=None):
    """1 khung tĩnh ở giây t (đủ lớp đã hiện tới lúc đó, tiêu đề, phụ đề) → ảnh RGB 1080×1920."""
    frame = background(st)
    for ly in layers:
        ly.draw(frame, t, sp + TAIL)
    head, span = heading_img(st, sc.get("caption") or art.get("heading") or sc.get("title", ""))
    comp(frame, head, 0, 0)
    ul = underline_img(st, span, 1)
    if ul is not None:
        comp(frame, ul, 0, 0)
    if caption:
        comp(frame, caption_img(st, caption, None, art.get("keywords") or ()), 0, 0)
    if st.get("presenter"):
        img, x, y = presenter_sprites()[(1, 0, 2)]
        comp(frame, img, x, y)
    apply_finish(frame, st)
    return frame.convert("RGB")


def still(sc, art, sid, out_path, frac=0.97, width=540):
    """Ảnh tĩnh 1 cảnh gần cuối (đủ lớp, tiêu đề, phụ đề dài nhất) — xem trước từng cảnh trong lúc dựng."""
    st = S.get(sid)
    sp = est_speech(sc)
    ph = phrases(sc.get("text", ""), st["caption"]["max_words"])
    rgb = _still_rgb(sc, art, st, build_scene(art, st, sp, sc=sc), sp, sp * frac,
                     max(ph, key=len) if ph else None)
    if width != W:
        rgb = rgb.resize((width, int(H * width / W)), Image.LANCZOS)
    rgb.save(out_path, quality=85)
    return out_path


STRIP_EARLY = (0.12, 0.4, 0.7)


def strip(sc, art, sid, out_path):
    """Dải khung để Claude xem lại CHUYỂN ĐỘNG (v2.9): trái = khung gần cuối 540×960 (phụ đề dài nhất),
    phải = 3 khung nhỏ 180×320 ở 12 % / 40 % / 70 % lời đọc với đúng phụ đề lúc đó."""
    st = S.get(sid)
    sp = est_speech(sc)
    layers = build_scene(art, st, sp, sc=sc)
    ph = phrases(sc.get("text", ""), st["caption"]["max_words"])
    plan = caption_plan(sc.get("text", ""), sp, st)
    big = _still_rgb(sc, art, st, layers, sp, sp * 0.97, max(ph, key=len) if ph else None)
    out = Image.new("RGB", (540 + 12 + 180, 960), (255, 255, 255))
    out.paste(big.resize((540, 960), Image.LANCZOS), (0, 0))
    d = ImageDraw.Draw(out)
    fnt = font(S.AVENIR_BOLD, 22)
    for j, fr in enumerate(STRIP_EARLY):
        t = sp * fr
        cap = next((e[2] for e in plan if e[0] <= t < e[1]), None)
        small = _still_rgb(sc, art, st, layers, sp, t, cap).resize((180, 320), Image.LANCZOS)
        out.paste(small, (552, j * 320))
        y0 = j * 320 + 320 - 30   # nhãn giây ở góc dưới phải (không che tiêu đề/phụ đề giữa khung)
        d.rectangle((552 + 180 - 70, y0, 552 + 180, y0 + 30), fill=(20, 20, 20))
        d.text((552 + 180 - 64, y0 + 2), f"{t:.1f}s", font=fnt, fill=(255, 255, 255))
    d.rectangle((0, 0, 108, 30), fill=(20, 20, 20))
    d.text((6, 2), f"{sp * 0.97:.1f}s", font=fnt, fill=(255, 255, 255))
    out.save(out_path, quality=85)
    return out_path


# ---------------- người dẫn (B5) ----------------

def presenter_svg(mouth, blink, arm):
    """Người dẫn gốc của tool (không phải nhân vật có bản quyền): đầu tròn vàng mù tạt, tóc dựng, khăn đỏ.
    mouth 0 ngậm / 1 hé / 2 mở; blink; arm 0 buông / 1 giơ tay phải / 2 hai tay giảng."""
    cx, cy, r = 845, 1450, 155
    ink = "#161616"
    eyes = (f'<path d="M{cx - 62} {cy - 18} h44 M{cx + 18} {cy - 18} h44" stroke="{ink}" stroke-width="9" stroke-linecap="round"/>'
            if blink else
            f'<ellipse cx="{cx - 40}" cy="{cy - 18}" rx="30" ry="38" fill="#fff" stroke="{ink}" stroke-width="7"/>'
            f'<ellipse cx="{cx + 40}" cy="{cy - 18}" rx="30" ry="38" fill="#fff" stroke="{ink}" stroke-width="7"/>'
            f'<circle cx="{cx - 34}" cy="{cy - 10}" r="13" fill="{ink}"/><circle cx="{cx + 34}" cy="{cy - 10}" r="13" fill="{ink}"/>'
            f'<circle cx="{cx - 30}" cy="{cy - 15}" r="4" fill="#fff"/><circle cx="{cx + 38}" cy="{cy - 15}" r="4" fill="#fff"/>')
    my = cy + 70
    mouths = [f'<path d="M{cx - 38} {my} q38 24 76 0" fill="none" stroke="{ink}" stroke-width="8" stroke-linecap="round"/>',
              f'<ellipse cx="{cx}" cy="{my + 4}" rx="30" ry="16" fill="{ink}"/><ellipse cx="{cx}" cy="{my + 12}" rx="16" ry="6" fill="#e05050"/>',
              f'<path d="M{cx - 44} {my - 10} q44 -6 88 0 q-10 58 -44 58 q-34 0 -44 -58z" fill="{ink}"/>'
              f'<ellipse cx="{cx}" cy="{my + 34}" rx="22" ry="11" fill="#e05050"/>']
    sh = (cx, cy + r + 70)   # vai
    arms = [
        [(sh, (cx - 120, cy + r + 230), (cx - 150, H + 40)), (sh, (cx + 120, cy + r + 230), (cx + 150, H + 40))],
        [(sh, (cx - 120, cy + r + 230), (cx - 150, H + 40)), (sh, (cx + 170, cy + r + 40), (cx + 170, cy + 60))],
        [(sh, (cx - 190, cy + r + 130), (cx - 230, cy + r + 10)), (sh, (cx + 170, cy + r + 140), (cx + 210, cy + r + 20))],
    ][arm]
    arm_s, hands = "", ""
    for a, b, c in arms:
        arm_s += f'<path d="M{a[0]} {a[1]} L{b[0]} {b[1]} L{c[0]} {c[1]}" fill="none" stroke="{ink}" stroke-width="12" stroke-linecap="round" stroke-linejoin="round"/>'
        if c[1] < H:
            hands += f'<ellipse cx="{c[0]}" cy="{c[1]}" rx="30" ry="36" fill="#e03434" stroke="{ink}" stroke-width="6"/>'
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">
<path d="M{cx} {cy + r} L{cx} {H + 20}" stroke="{ink}" stroke-width="12" stroke-linecap="round"/>
{arm_s}{hands}
<path d="M{cx - 70} {cy + r - 12} L{cx + 70} {cy + r - 12} L{cx} {cy + r + 70} Z" fill="#e03434" stroke="{ink}" stroke-width="6" stroke-linejoin="round"/>
<circle cx="{cx}" cy="{cy}" r="{r}" fill="#f3b63f" stroke="{ink}" stroke-width="9"/>
<path d="M{cx - 40} {cy - r + 6} l-12 -46 M{cx} {cy - r} l0 -52 M{cx + 40} {cy - r + 6} l14 -44" stroke="{ink}" stroke-width="10" stroke-linecap="round"/>
<path d="M{cx - 78} {cy - 74} q30 -18 60 -4 M{cx + 18} {cy - 78} q30 -14 60 4" fill="none" stroke="{ink}" stroke-width="10" stroke-linecap="round"/>
{eyes}
<ellipse cx="{cx - 92}" cy="{cy + 40}" rx="20" ry="11" fill="#e8846a" opacity="0.7"/><ellipse cx="{cx + 92}" cy="{cy + 40}" rx="20" ry="11" fill="#e8846a" opacity="0.7"/>
{mouths[mouth]}
</svg>"""


@lru_cache(maxsize=1)
def presenter_sprites():
    sp = {}
    for mouth in range(3):
        for blink in (0, 1):
            for arm in range(3):
                full = A.rasterize(presenter_svg(mouth, blink, arm))
                bb = full.getchannel("A").getbbox()
                sp[(mouth, blink, arm)] = (full.crop(bb), bb[0], bb[1])
    return sp


def mouth_levels(wav_path, n_frames):
    """Độ mở miệng mỗi khung theo âm lượng giọng (0/1/2) — ước lượng theo biên độ, không phải khẩu hình."""
    try:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", wav_path, "-ac", "1", "-ar", "16000",
                              "-f", "s16le", "-"], capture_output=True, check=True).stdout
    except Exception:
        return [0] * n_frames
    a = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
    hop = 16000 // FPS
    rms = np.array([np.sqrt(np.mean(a[i * hop:(i + 1) * hop] ** 2)) if i * hop < len(a) else 0.0
                    for i in range(n_frames)])
    ref = np.percentile(rms[rms > 0], 90) if np.any(rms > 0) else 1.0
    lv = rms / max(ref, 1.0)
    return [2 if v > 0.6 else 1 if v > 0.22 else 0 for v in lv]


# ---------------- hiệu ứng TV (B3) ----------------

@lru_cache(maxsize=1)
def crt_overlay():
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for y in range(0, H, 4):
        d.line([(0, y), (W, y)], fill=(0, 0, 0, 34), width=1)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    r = np.sqrt(((xx - W / 2) / (W * 0.62)) ** 2 + ((yy - H / 2) / (H * 0.62)) ** 2)
    vig = (np.clip((r - 0.55) / 0.6, 0, 1) ** 1.6 * 150).astype(np.uint8)
    v = Image.fromarray(np.dstack([np.zeros_like(vig)] * 3 + [vig]), "RGBA")
    ov.alpha_composite(v)
    return ov


def crt(frame_rgb, f_in_scene, seed):
    """Nhoè sáng nhẹ + quét dòng + tối góc; 4 khung đầu cảnh (trừ cảnh 1) nhiễu tín hiệu ngang."""
    small = frame_rgb.resize((W // 4, H // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(5)).resize((W, H), Image.BILINEAR)
    a = np.asarray(frame_rgb, dtype=np.int16)
    b = np.asarray(small, dtype=np.int16)
    out = np.clip(a + (b * 0.2).astype(np.int16), 0, 255).astype(np.uint8)
    if 0 <= f_in_scene < 4:
        rng = np.random.default_rng(seed * 31 + f_in_scene)
        for _ in range(5):
            y0 = int(rng.integers(120, 1450))
            h = int(rng.integers(12, 70))
            out[y0:y0 + h] = np.roll(out[y0:y0 + h], int(rng.integers(-40, 40)), axis=1)
        out[:1500, :, 0] = np.roll(out[:1500, :, 0], 4, axis=1)
    img = Image.fromarray(out, "RGB").convert("RGBA")
    img.alpha_composite(crt_overlay())
    return img.convert("RGB")


# ---------------- ảnh xem trước phong cách ----------------

PREVIEW_VERSION = 6   # v2.9: nét vẽ tay (pen/rough) đổi ảnh mẫu


DEMO_SCENE = {"title": "Cố mãi vẫn không nhúc nhích",
              "text": "Bạn đẩy chiếc thùng mỗi ngày, mồ hôi nhễ nhại, nhưng nó vẫn đứng yên.",
              "visual": "Một người cố sức đẩy chiếc thùng gỗ rất to, thùng không nhúc nhích; mồ hôi, vạch rung."}


def preview_frame(sid, out_path, art=None, heading=None):
    """1 khung mẫu đã hiện đủ của phong cách → JPG. art = hình Claude vẽ cho DEMO_SCENE (nếu có),
    không thì cảnh mẫu vẽ bằng code (người que đẩy thùng / dữ liệu mẫu của đồ hoạ động)."""
    st = S.get(sid)
    if sid == "mix":
        return _preview_mix(out_path)
    frame = background(st)
    if S.is_photo(sid) and not (art and art.get("photo")):
        from render.stickman import photo as PHO
        data = os.environ.get("VIDEO_TOOL_DATA_DIR") or os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "data")
        art = PHO.demo_art(data)
    if S.is_motion(sid) and not (art and art.get("motion")):
        from render.stickman import motion as MO
        art = {"heading": {"auto": "Não ăn bao nhiêu?"}.get(st["motion_kind"]) or st["name"],
               "motion": MO.demo(st["motion_kind"]), "keywords": []}
    dyn = bool(art and (art.get("motion") or art.get("photo")))
    elems = build_scene(art, st, 4.0) if dyn else build_layers(art["svg"] if art else A.demo_svg(sid), st, 4.0)
    for ly in elems:
        ly.draw(frame, 3.9 if dyn else 50.0, 4.35 if dyn else 60.0)
    if st.get("topbar"):
        topbar(frame, st, {"label": "Series · Tập 1"}, 0, 6)
    head, span = heading_img(st, heading or (art or {}).get("heading") or DEMO_SCENE["title"])
    comp(frame, head, 0, 0)
    ul = underline_img(st, span, 1)
    if ul is not None:
        comp(frame, ul, 0, 0)
    comp(frame, caption_img(st, "Bức ảnh chụp Trái Đất từ tàu Apollo 17" if S.is_photo(sid) else
                            "Bạn đẩy mỗi ngày mà thùng vẫn đứng yên" if not S.is_motion(sid)
                            else "Con số này làm nhiều người bất ngờ", None,
                            (art or {}).get("keywords") or ["mỗi ngày"]), 0, 0)
    if st.get("presenter"):
        img, x, y = presenter_sprites()[(1, 0, 2)]
        comp(frame, img, x, y)
    apply_finish(frame, st)
    rgb = frame.convert("RGB")
    if st.get("finish") == "crt":
        rgb = crt(rgb, -1, 0)
    rgb.save(out_path, quality=86)
    return out_path


def _preview_mix(out_path):
    """Ảnh mẫu "Đổi phong cách mỗi cảnh": 4 phong cách ghép thành 4 dải dọc."""
    import tempfile
    parts = []
    with tempfile.TemporaryDirectory() as td:
        for i, sid in enumerate(["b1", "flat_info", "storybook", "m_chart"]):
            pth = os.path.join(td, f"{i}.jpg")
            preview_frame(sid, pth)
            parts.append(Image.open(pth).convert("RGB"))
    out = Image.new("RGB", (W, H))
    for i, im in enumerate(parts):
        x0 = i * W // 4
        out.paste(im.crop((x0, 0, x0 + W // 4, H)), (x0, 0))
    d = ImageDraw.Draw(out)
    for i in range(1, 4):
        d.line([(i * W // 4, 0), (i * W // 4, H)], fill=(255, 255, 255), width=6)
    out.save(out_path, quality=86)
    return out_path


# ---------------- dựng ----------------

def _audio_track(audio_paths, durs, out_wav):
    cmd = ["ffmpeg", "-v", "error", "-y"]
    for p in audio_paths:
        cmd += ["-i", p]
    fl = "".join(f"[{i}:a]aresample=44100,aformat=channel_layouts=stereo,apad=whole_dur={d:.3f},atrim=0:{d:.3f}[a{i}];"
                 for i, d in enumerate(durs))
    fl += "".join(f"[a{i}]" for i in range(len(durs))) + f"concat=n={len(durs)}:v=0:a=1[out]"
    jobctl.run(cmd + ["-filter_complex", fl, "-map", "[out]", "-c:a", "pcm_s16le", out_wav], check=True)


# ---------------- v2.6: camera, chuyển cảnh, thẻ kết ----------------

CAM_MOVES = ("push", "drift_l", "pull", "drift_r")
TRANS_S = 0.4
OUTRO_S = 2.6


def camera(frame, st, si, t, dur):
    """Camera chậm trên phần hình (trước khi đặt chữ): đẩy vào / lùi ra / lia trái / lia phải, luân phiên."""
    mv = CAM_MOVES[si % len(CAM_MOVES)]
    p = ease_in_out(t / max(0.5, dur))
    if mv == "push":
        k, dx = 1.0 + 0.055 * p, 0.0
    elif mv == "pull":
        k, dx = 1.055 - 0.055 * p, 0.0
    else:
        k, dx = 1.04, (28 - 56 * p) * (1 if mv == "drift_l" else -1)
    cx, cy = W / 2, (st["stage"][1] + st["stage"][3]) / 2
    # ảnh đích (x, y) lấy từ nguồn ((x - cx - dx)/k + cx, (y - cy)/k + cy)
    a, e = 1 / k, 1 / k
    c, f = cx - (cx + dx) / k, cy - cy / k
    return frame.transform((W, H), Image.AFFINE, (a, 0, c, 0, e, f), resample=Image.BILINEAR,
                           fillcolor=tuple(st["bg"]) + (255,))


@lru_cache(maxsize=2)
def _grid_xy():
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    return xx, yy


def trans_kind(choice, st, si):
    if choice and choice != "auto":
        return choice
    if st.get("engine") == "motion" or st.get("photo_layout") == "doc":
        return "zoom"
    if st.get("layer_fx") == "pixel":
        return "pixel"
    if st.get("finish") == "crt":
        return "cut"
    if st.get("finish") in ("paper", "glow"):
        return "ink"
    return ("wipe", "slide")[si % 2]


def transition(prev, cur, p, kind, seed=0):
    """Trộn khung cuối cảnh trước (prev) với khung cảnh mới (cur), p 0→1. Ảnh RGB."""
    if kind == "cut" or p >= 1:
        return cur
    q = ease_in_out(p)
    if kind == "slide":   # cảnh mới đẩy cảnh cũ lên trên
        off = int(H * (1 - q))
        a, b = np.asarray(prev), np.asarray(cur)
        out = np.empty_like(a)
        out[:off] = a[H - off:] if off else a[:0]
        out[off:] = b[:H - off]
        return Image.fromarray(out, "RGB")
    if kind == "zoom":
        k = 1 + 0.25 * q
        z = prev.resize((int(W * k), int(H * k)), Image.BILINEAR)
        l, tp = (z.width - W) // 2, (z.height - H) // 2
        return Image.blend(z.crop((l, tp, l + W, tp + H)), cur, q)
    if kind == "pixel":
        blk = max(1, int(48 * math.sin(math.pi * p)))
        src = prev if p < 0.5 else cur
        if blk > 1:
            src = src.resize((W // blk, H // blk), Image.BILINEAR).resize((W, H), Image.NEAREST)
        return src
    xx, yy = _grid_xy()
    if kind == "ink":   # vết mực loang từ giữa, mép lượn sóng
        r = np.sqrt((xx - W / 2) ** 2 + (yy - H / 2) ** 2)
        ang = np.arctan2(yy - H / 2, xx - W / 2)
        edge = 1 + 0.07 * np.sin(ang * 7 + seed) + 0.04 * np.sin(ang * 13 + seed * 2)
        m = r < q * 1150 * edge
    else:   # wipe chéo
        m = (xx + yy * 0.45) < q * (W + H * 0.45) * 1.02
    out = np.where(m[..., None], np.asarray(cur), np.asarray(prev))
    return Image.fromarray(out.astype(np.uint8), "RGB")


def outro_frame(st, info, t):
    """Thẻ kết: "Tập sau" + tên tập sau (hoặc lời cảm ơn) + tên series, các dòng bật ra lần lượt."""
    frame = background(st)
    d = ImageDraw.Draw(frame)
    hs, cs = st["heading"], st["caption"]
    acc = _hl_color(st)
    ink = tuple(hs["color"])
    nxt = (info or {}).get("next_title") or ""
    rows = []
    if nxt:
        rows.append(((info.get("unit") or "Tập") + " sau", cs["font"], 50, acc, 0.0))
        rows.append((nxt, hs["font"], 92, ink, 0.25))
    else:
        rows.append(("Cảm ơn bạn đã xem", hs["font"], 88, ink, 0.0))
    if (info or {}).get("series"):
        rows.append((info["series"], cs["font"], 44, tuple(cs["color"]), 0.55))
    rows.append(("Theo dõi để không bỏ lỡ tập mới", cs["font"], 40, tuple(cs["color"]), 0.8))
    blocks = []
    for text, fspec, size, col, at in rows:
        fnt = font(fspec, size)
        lines = wrap(text, fnt, W - 160, d)[:3]
        blocks.append((lines, fnt, size, col, at))
    tot = sum(len(b[0]) * b[2] * 1.25 for b in blocks) + 50 * (len(blocks) - 1)
    y = (H - tot) / 2 - 60
    for lines, fnt, size, col, at in blocks:
        k = ease_back((t - at) / 0.35)
        a = clamp((t - at) / 0.2)
        if a > 0:
            layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            ld = ImageDraw.Draw(layer)
            yy = y
            for ln in lines:
                w = ld.textlength(ln, font=fnt)
                _text(ld, ((W - w) / 2, yy), ln, fnt, col, hs.get("stroke") if fnt.size >= 80 else cs.get("stroke"))
                yy += size * 1.25
            if k < 0.999:
                sc = 0.7 + 0.3 * k
                cx, cy = W / 2, y + len(lines) * size * 0.6
                layer = layer.transform((W, H), Image.AFFINE, (1 / sc, 0, cx - cx / sc, 0, 1 / sc, cy - cy / sc),
                                        resample=Image.BILINEAR)
            comp(frame, with_alpha(layer, a), 0, 0)
        y += len(lines) * size * 1.25 + 50
    # vạch nhấn dưới tên tập
    if nxt and t > 0.45:
        x0, x1 = 220, W - 220
        yb = (H - tot) / 2 - 60 + blocks[0][2] * 1.25 + 50 + len(blocks[1][0]) * blocks[1][2] * 1.25 + 4
        d2 = ImageDraw.Draw(frame)
        d2.line([(x0, yb), (x0 + (x1 - x0) * ease_out((t - 0.45) / 0.5), yb)], fill=acc + (255,), width=8)
    apply_finish(frame, st)
    return frame.convert("RGB")


def render_project(pdir, scenes, arts, audio_paths, out_path, sid, meta=None, on_progress=None, sfx="light",
                   captions="karaoke", cam="on", trans="auto", beats=None, outro=None, physics="on",
                   ambient="off", mood_light="off", actor_seed=None):
    """Dựng cả video. Mỗi cảnh dùng phong cách art['sid'] (kiểu "Đổi phong cách mỗi cảnh") hoặc sid.
    sfx: none | light | medium — tiếng hiệu ứng khớp hình (render/sfx.py).
    captions: karaoke (chữ đang đọc sáng lên, mốc từ giọng thật) | phrase | none.
    cam: on/off — camera chậm trên hình. trans: auto | cut | wipe | slide | ink | zoom | pixel.
    beats: lưới phách nhạc nền (render/beats.py) → điểm chuyển cảnh rơi đúng phách.
    outro: {"next_title", "series", "unit"} → thẻ kết 2,6 s (None = không có).
    physics: on = lò xo/sin nhiều tầng + phản ứng data-react (v2.9) | off = cử động cũ.
    ambient: auto = lớp nền sống (bụi, mây, bong bóng…, v3.0) | off.  mood_light: on = ánh sáng theo cảm xúc | off.
    Trả danh sách thời lượng từng cảnh (s) — thẻ kết tính vào cảnh cuối."""
    meta = {} if meta is None else meta
    phys = physics != "off"
    from render.stickman import ambient as AMB, mood as MD
    moods = MD.plan(scenes, arts) if mood_light == "on" else ["neutral"] * len(scenes)
    meta["moods"] = moods if mood_light == "on" else None
    meta["ambient"] = []
    sids = [(a or {}).get("sid") or sid for a in arts]
    sts = [S.get(x) for x in sids]
    from render.stickman import rig as RG
    seed0 = actor_seed or os.path.basename(os.path.normpath(pdir))   # C4: cùng một nhân vật cho cả series
    personas = {}
    for st_i in sts:
        if st_i.get("rig") and st_i["rig"] not in personas:
            personas[st_i["rig"]] = RG.persona(seed0, st_i["rig"], st_i.get("palette"))
    meta["persona"] = {k: dict(v, text=RG.persona_text(v)) for k, v in personas.items()} or None
    from render.stickman import photo as PHO
    meta["photo_credits"] = PHO.credits_of(arts) or None
    work = os.path.join(pdir, "stickman")
    os.makedirs(work, exist_ok=True)
    speech = [audio_dur(p) for p in audio_paths]
    # mốc từng chữ (giọng thật) — phụ đề karaoke + chữ động khớp lời
    wts, meta["align"] = [None] * len(scenes), "none"
    if captions != "none" or any(a.get("motion") for a in arts):
        try:
            from render import align as AL
            for i, (sc, p) in enumerate(zip(scenes, audio_paths)):
                jobctl.check()
                w, how = AL.words(p, sc.get("text", ""))
                wts[i] = w or None
                meta["align"] = how if how != "none" else meta["align"]
        except jobctl.Cancelled:
            raise
        except Exception as e:
            meta["align_error"] = str(e)[:200]
    from render import beats as BT
    durs, meta["beat_hits"] = BT.snap_tails(speech, TAIL, beats or [])
    out_s = OUTRO_S if outro is not None else 0.0
    audio_durs = durs[:-1] + [round(durs[-1] + out_s, 3)]
    wav = os.path.join(work, "voice.wav")
    _audio_track(audio_paths, audio_durs, wav)
    meta["sfx_count"] = 0
    if sfx and sfx != "none":
        from render import sfx as SFX
        ev, off = [], 0.0
        for si, (art, st_i) in enumerate(zip(arts, sts)):
            if si:
                ev.append((off, "swish"))   # chuyển cảnh
            ev += [(off + t, k) for t, k in scene_events(art, st_i, speech[si], wts[si], scenes[si], phys)
                   if t < durs[si]]
            off += int(round(durs[si] * FPS)) / FPS
        if out_s:
            ev += [(off, "swish"), (off + 0.3, "ding")]
        try:
            meta["sfx_count"] = SFX.mix_into(wav, ev, sfx)
        except Exception as e:   # lỗi hiệu ứng không làm hỏng video
            meta["sfx_error"] = str(e)[:200]
    total_frames = sum(int(round(d * FPS)) for d in audio_durs)
    has_pres = any(x.get("presenter") for x in sts)
    mouths = mouth_levels(wav, total_frames) if has_pres else None
    sprites = presenter_sprites() if has_pres else None

    part = out_path + ".part"
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "-", "-i", wav, "-map", "0:v", "-map", "1:a",
           "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "2", "-shortest",
           "-movflags", "+faststart", "-f", "mp4", part]
    proc = jobctl.popen(cmd, stdin=subprocess.PIPE)
    gf = 0
    prev_rgb = None
    trans_n = int(TRANS_S * FPS)
    try:
        for si, (sc, art) in enumerate(zip(scenes, arts)):
            jobctl.check()
            st = sts[si]
            if on_progress:
                on_progress(si, len(scenes))
            try:
                layers = build_scene(art, st, speech[si], sc=sc, wt=wts[si], phys=phys,
                                     persona=personas.get(st.get("rig")))
            except Exception:
                if S.is_photo(sids[si]):   # file ảnh mất → chữ động từ lời đọc
                    st = S.get("m_kinetic")
                    layers = build_scene(A.motion_fallback(sc), st, speech[si], sc=sc, wt=wts[si])
                    sts[si] = st
                else:
                    st = S.get(S.DEFAULT_STYLE) if S.is_motion(sids[si]) else st
                    layers = build_layers(A.fallback(sc, sids[si] if not S.is_motion(sids[si]) else S.DEFAULT_STYLE)["svg"],
                                          st, speech[si], phys=phys)
            bg = background(st)
            amb = None
            if ambient == "auto" and st.get("engine") not in ("motion", "photo") and not (art or {}).get("motion"):
                kind = (AMB.norm((art or {}).get("ambient")) or AMB.norm(st.get("ambient"))
                        or AMB.guess(sc.get("text", "") + " " + sc.get("title", "")))
                if kind != "none":
                    amb = AMB.Ambient(kind, st, seed=sc.get("title", "") + str(si))
            meta["ambient"].append(amb.kind if amb else "none")
            amb_over = bool(st.get("full"))   # cảnh phủ kín: hạt bay TRÊN tranh (như không khí)
            mood_i = moods[si]
            bar = None
            if st.get("topbar"):
                bar = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                topbar(bar, st, meta, si, len(scenes))
            head, span = heading_img(st, sc.get("caption") or art.get("heading") or sc.get("title", ""))
            uline = underline_img(st, span, si)
            hs = st["heading"]
            plan = caption_plan(sc.get("text", ""), speech[si], st, wts[si])
            cap_cache = {}
            nf = int(round(durs[si] * FPS))
            blink_every = 3.3 + (si % 3) * 0.4
            use_cam = cam == "on" and st.get("engine") != "motion" and not st.get("own_cam")
            tk = trans_kind(trans, st, si)
            for f in range(nf):
                if f % 15 == 0 and jobctl.is_cancelled():
                    raise jobctl.Cancelled()
                t = f / FPS
                frame = bg.copy()
                if amb is not None and not amb_over:
                    amb.draw(frame, t)
                # lớp hình (trước chữ: nền cảnh phủ kín không được đè lên tiêu đề)
                for ly in layers:
                    ly.draw(frame, t, durs[si])
                if amb is not None and amb_over:
                    amb.draw(frame, t)
                if use_cam:
                    frame = camera(frame, st, si, t, durs[si])
                if mood_i != "neutral":   # ánh sáng theo cảm xúc: chỉ nền + hình, chữ vẽ sau vẫn rõ
                    frame = MD.apply(frame, mood_i)
                if bar is not None:
                    comp(frame, bar, 0, 0)
                # tiêu đề
                he = hs.get("enter", "fade")
                if he == "draw" and span:
                    hi = wipe(head, t / 0.6, span[0] - 10, span[1] + 10)
                    if hi is not None:
                        comp(frame, hi, 0, 0)
                elif he == "pop":
                    comp(frame, with_alpha(head, clamp(t / 0.2)), 0, -30 * (1 - ease_out(t / 0.3)))
                else:
                    comp(frame, with_alpha(head, ease_out(t / 0.35)), 0, 0)
                if uline is not None and t > 0.45:
                    ui = wipe(uline, (t - 0.45) / 0.4, span[0] - 10, span[1] + 10)
                    if ui is not None:
                        comp(frame, ui, 0, 0)
                # phụ đề
                cur = next((i for i, e in enumerate(plan) if e[0] <= t < e[1]), None)
                if cur is None and plan and t >= plan[-1][0]:
                    cur = len(plan) - 1
                if cur is not None and captions != "none":
                    ptxt = plan[cur][2]
                    aw = active_word(plan[cur], t)
                    if st["caption"].get("mode") == "words":
                        k = min(len(ptxt.split()), max(1, aw + 1))
                        key = (cur, k)
                    elif captions == "karaoke":
                        k, key = None, (cur, aw)
                    else:
                        k, key = None, (cur, None)
                    if key not in cap_cache:
                        cap_cache = {key: caption_img(st, ptxt, k, art.get("keywords") or (),
                                                      active=key[1] if captions == "karaoke" and k is None else None)}
                    comp(frame, cap_cache[key], 0, 0)
                # người dẫn
                if sprites and st.get("presenter"):
                    mv = mouths[gf] if gf < len(mouths) else 0
                    blink = 1 if (t % blink_every) < 0.12 else 0
                    arm = (int((t + si) / 2.6) % 3) if mv else 0
                    img, x, y = sprites[(mv, blink, arm)]
                    comp(frame, img, x, y + (2 * math.sin(t * 9) if mv else 0))
                apply_finish(frame, st)
                rgb = frame.convert("RGB")
                if st.get("finish") == "crt":
                    rgb = crt(rgb, f if si > 0 else -1, si)
                if prev_rgb is not None and f < trans_n and tk != "cut":
                    rgb = transition(prev_rgb, rgb, (f + 1) / (trans_n + 1), tk, si)
                if f == nf - 1:
                    prev_rgb = rgb
                proc.stdin.write(rgb.tobytes())
                gf += 1
        if out_s:   # thẻ kết theo phong cách cảnh cuối
            st = sts[-1] if not S.is_motion(sids[-1]) else S.get(sids[-1])
            for f in range(int(round(out_s * FPS))):
                rgb = outro_frame(st, outro, f / FPS)
                if prev_rgb is not None and f < trans_n:
                    rgb = transition(prev_rgb, rgb, (f + 1) / (trans_n + 1), "zoom" if st.get("engine") == "motion" else "wipe", 99)
                proc.stdin.write(rgb.tobytes())
        proc.stdin.close()
        rc = proc.wait()
    except BaseException:
        try:
            proc.kill()
        except OSError:
            pass
        jobctl.done(proc)
        raise
    jobctl.done(proc)
    if rc != 0:
        raise RuntimeError(f"ffmpeg dựng video Người que lỗi (mã {rc})")
    os.replace(part, out_path)
    return audio_durs
