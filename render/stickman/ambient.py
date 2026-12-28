"""Lớp nền sống (v3.0): hạt bụi, mây, bong bóng, lá, mưa, sao… vẽ bằng code, không gọi AI.

Học từ github.com/JDhruv14/line-art-animation (references/motion.md "Idle life", MIT © JDhruv14): cảnh
không bao giờ đứng im hẳn — chim, khói, sao, sóng nước trôi; ngẫu nhiên khoảng cách, không ngẫu nhiên hình.
Ở đây: mỗi hạt là một sprite nhỏ vẽ sẵn (khử răng cưa bằng vẽ ×4 rồi thu nhỏ), vị trí là HÀM THUẦN của t
(seed theo cảnh) → khung bất kỳ dựng lại y hệt. Chỉ trong khu vực vẽ của phong cách, mờ dần ở mép, độ đậm
thấp; phong cách nền trống: vẽ dưới các lớp hình; phong cách phủ kín cảnh: vẽ trên (như không khí).
Ngân sách: < 5 ms/khung (≤ 40 hạt × alpha_composite sprite nhỏ).
"""
import hashlib
import math
import random
import re
from functools import lru_cache

from PIL import Image, ImageChops, ImageDraw, ImageFilter

KINDS = ("dust", "float", "clouds", "bubbles", "sparkle", "leaves", "rain", "stars", "snow")
LABELS = {"dust": "bụi phấn", "float": "hạt bay lên", "clouds": "mây trôi", "bubbles": "bong bóng",
          "sparkle": "lấp lánh", "leaves": "lá rơi", "rain": "mưa", "stars": "sao", "snow": "tuyết"}
# đoán theo lời đọc khi AI chưa chọn (hình vẽ trước v3.0)
_GUESS = [("rain", r"\bmưa\b|giông|bão"), ("snow", r"tuyết|băng giá|giá lạnh"),
          ("stars", r"\bsao\b|ban đêm|đêm tối|vũ trụ|thiên hà|bầu trời đêm"),
          ("bubbles", r"bong bóng|dưới nước|đại dương|\bbiển\b|\bcá\b|sôi|khí ga|bọt"),
          ("leaves", r"\blá\b|mùa thu|rừng|cây cối|khu vườn"), ("clouds", r"\bmây\b|bầu trời|\bgió\b|thời tiết"),
          ("sparkle", r"phép màu|kỳ diệu|lấp lánh|phát hiện|bí mật|tuyệt vời"),
          ("float", r"hơi nước|bốc hơi|nhiệt|nóng|khói|phân tử|nguyên tử|hạt")]


def guess(text, default="dust"):
    t = (text or "").lower()
    for k, rx in _GUESS:
        if re.search(rx, t):
            return k
    return default


def norm(v):
    v = str(v or "").strip().lower()
    return v if v in KINDS or v == "none" else None


def _ink(st):
    """Màu hạt: theo độ sáng nền (nền tối → hạt sáng)."""
    bg = st.get("bg") or (250, 250, 250)
    dark = sum(bg[:3]) < 300
    return (235, 238, 245) if dark else tuple(st["heading"].get("color") or (40, 40, 40))[:3]


# ---------------- sprite ----------------

def _down(img, size):
    return img.resize(size, Image.LANCZOS)


@lru_cache(maxsize=256)
def _sprite(kind, r, col, alpha, rot=0):
    """Sprite RGBA của 1 hạt; r = bán kính px (≈), alpha 0–255."""
    S4 = 4
    if kind == "clouds":   # mây nét mực: khối tròn ghép, tô màu giấy sáng, chỉ giữ đường viền ngoài
        w, h = r * 6, r * 3
        mask = Image.new("L", (w * S4, h * S4), 0)
        d = ImageDraw.Draw(mask)
        for cx, cy, rr in ((0.25, 0.62, 0.2), (0.43, 0.45, 0.28), (0.63, 0.48, 0.24), (0.78, 0.63, 0.17)):
            R = rr * h * S4   # mọi khối nằm gọn trong sprite → viền khép kín
            d.ellipse([cx * w * S4 - R, cy * h * S4 - R, cx * w * S4 + R, cy * h * S4 + R], fill=255)
        d.rectangle([0.25 * w * S4, 0.6 * h * S4, 0.78 * w * S4, 0.8 * h * S4], fill=255)
        edge = ImageChops.subtract(mask, mask.filter(ImageFilter.MinFilter(max(3, (S4 * 3) | 1))))
        im = Image.new("RGBA", mask.size, (255, 255, 255, 0))
        im.putalpha(mask.point(lambda v: v * 0.55))
        ink = Image.new("RGBA", mask.size, col + (0,))
        ink.putalpha(edge.point(lambda v: v * alpha // 255))
        im.alpha_composite(ink)
        return _down(im, (w, h))
    if kind == "rain":
        L = r * 9
        im = Image.new("RGBA", (r * 4 * S4, L * S4), (0, 0, 0, 0))
        ImageDraw.Draw(im).line([(r * 3 * S4, 0), (r * S4, L * S4)], fill=col + (alpha,), width=max(2, int(r * 0.7 * S4)))
        return _down(im, (r * 4, L))
    n = max(4, r * 2 + 4)
    im = Image.new("RGBA", (n * S4, n * S4), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = n * S4 / 2
    R = r * S4
    if kind == "bubbles":
        d.ellipse([c - R, c - R, c + R, c + R], outline=col + (alpha,), width=max(3, int(S4 * 1.6)))
        d.arc([c - R * 0.6, c - R * 0.6, c + R * 0.2, c + R * 0.2], 200, 260, fill=col + (alpha,), width=max(2, S4))
    elif kind in ("sparkle", "stars"):
        k = 0.22 if kind == "sparkle" else 0.3
        pts = []
        for i in range(8):
            a = math.pi / 4 * i - math.pi / 2
            rr = R if i % 2 == 0 else R * k
            pts.append((c + rr * math.cos(a), c + rr * math.sin(a)))
        d.polygon(pts, fill=col + (alpha,))
    elif kind == "leaves":
        a = math.radians(rot)
        pts = []
        for i in range(24):
            u = i / 23 * 2 * math.pi
            x, y = R * math.cos(u), R * 0.42 * math.sin(u) * (1.2 - 0.4 * math.cos(u))
            pts.append((c + x * math.cos(a) - y * math.sin(a), c + x * math.sin(a) + y * math.cos(a)))
        d.polygon(pts, fill=col + (alpha,))
        d.line([(c - R * math.cos(a), c - R * math.sin(a)), (c + R * math.cos(a), c + R * math.sin(a))],
               fill=(255, 255, 255, int(alpha * 0.5)), width=S4)
    else:   # dust, float, snow: chấm tròn mềm
        d.ellipse([c - R, c - R, c + R, c + R], fill=col + (alpha,))
        if kind != "dust":
            im = im.filter(ImageFilter.GaussianBlur(S4 * 0.8))
    return _down(im, (n, n))


# ---------------- hạt ----------------

class Ambient:
    """Một lớp nền sống cho 1 cảnh. draw(frame, t) dán các hạt lên frame RGBA."""

    COUNT = {"dust": 26, "float": 22, "clouds": 3, "bubbles": 16, "sparkle": 14, "leaves": 10,
             "rain": 40, "stars": 24, "snow": 34}
    ALPHA = {"dust": 100, "float": 110, "clouds": 70, "bubbles": 140, "sparkle": 200, "leaves": 140,
             "rain": 95, "stars": 190, "snow": 170}

    def __init__(self, kind, st, seed=""):
        self.kind = kind
        x0, y0, x1, y1 = st["stage"]
        self.box = (x0, y0, x1, y1)
        rng = random.Random(int(hashlib.md5(f"{kind}|{seed}".encode("utf-8")).hexdigest()[:8], 16))
        dark = sum((st.get("bg") or (250, 250, 250))[:3]) < 300
        col = _ink(st)
        if kind == "leaves":
            pal = [tuple(int(v.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
                   for v in (st.get("palette") or {}).values() if isinstance(v, str) and v.startswith("#") and len(v) == 7]
            pal = [p for p in pal if 120 < sum(p) < 600 and p[0] > p[2] + 40]   # chỉ tông ấm (đỏ, cam, vàng, nâu)
            pal = pal or [(196, 120, 60), (170, 90, 50), (205, 160, 70)]
        elif kind in ("sparkle", "stars"):
            col = (226, 160, 30) if not dark else (255, 236, 170)
        elif kind == "bubbles":
            col = (90, 150, 200) if not dark else (170, 210, 240)
        elif kind == "snow":
            col = (255, 255, 255) if dark else (170, 190, 210)
        a = self.ALPHA[kind]
        self.p = []
        for i in range(self.COUNT[kind]):
            r = {"dust": rng.choice((3, 4, 4, 6)), "float": rng.choice((4, 5, 7)), "clouds": rng.choice((34, 42, 50)),
                 "bubbles": rng.choice((9, 12, 16, 20)), "sparkle": rng.choice((10, 13, 17)), "leaves": rng.choice((13, 16, 20)),
                 "rain": rng.choice((2, 3)), "stars": rng.choice((7, 9, 12)), "snow": rng.choice((5, 6, 8))}[kind]
            c = rng.choice(pal) if kind == "leaves" else col
            self.p.append({"u": rng.random(), "v": rng.random(), "sp": rng.uniform(0.6, 1.4), "ph": rng.uniform(0, 6.283),
                           "r": r, "c": c, "a": a, "rot": rng.choice(range(0, 180, 30))})

    def _pos(self, q, t):
        x0, y0, x1, y1 = self.box
        W, H = x1 - x0, y1 - y0
        k, sp, ph = self.kind, q["sp"], q["ph"]
        fade = 1.0
        if k in ("dust", "stars", "sparkle"):      # đứng gần chỗ, trôi nhẹ
            x = x0 + q["u"] * W + 18 * math.sin(t * 0.35 * sp + ph)
            y = y0 + q["v"] * H + 14 * math.sin(t * 0.27 * sp + ph * 1.7) - (6 * t * sp if k == "dust" else 0)
            if k == "stars":
                fade = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(t * 2.2 * sp + ph))
            elif k == "sparkle":
                fade = max(0.0, math.sin(t * 1.6 * sp + ph)) ** 1.5
        elif k in ("float", "bubbles"):            # bay lên, lắc ngang
            v = (q["v"] - t * (0.045 if k == "float" else 0.06) * sp) % 1.0
            x = x0 + q["u"] * W + 22 * math.sin(t * 1.1 * sp + ph)
            y = y0 + v * H
            fade = min(1.0, v / 0.15, (1 - v) / 0.15)
        elif k == "clouds":                        # trôi ngang nửa trên khu vực
            uu = (q["u"] + t * 0.012 * sp) % 1.3 - 0.15
            x, y = x0 + uu * W, y0 + 40 + q["v"] * H * 0.35
        else:                                      # rơi: lá, mưa, tuyết
            spd = {"leaves": 0.07, "rain": 0.9, "snow": 0.06}[k]
            v = (q["v"] + t * spd * sp) % 1.0
            sway = {"leaves": 46, "rain": 0, "snow": 18}[k]
            x = x0 + q["u"] * W + sway * math.sin(t * 1.3 * sp + ph) + (v * 60 if k == "rain" else 0)
            y = y0 + v * H
            fade = min(1.0, v / 0.1, (1 - v) / 0.1)
        # mờ ở mép khu vực vẽ
        m = 60
        fade *= max(0.0, min(1.0, (x - x0) / m, (x1 - x) / m, (y - y0) / m, (y1 - y) / m))
        return x, y, fade

    def draw(self, frame, t):
        for q in self.p:
            x, y, fade = self._pos(q, t)
            if fade <= 0.02:
                continue
            a = int(q["a"] * round(fade * 6) / 6)   # lượng tử hoá alpha → sprite dùng lại từ cache
            if a < 4:
                continue
            rot = int((q["rot"] + 25 * math.sin(t * 1.3 * q["sp"] + q["ph"])) // 15 * 15) if self.kind == "leaves" else 0
            sp = _sprite(self.kind, q["r"], q["c"], a, rot)
            _comp(frame, sp, x - sp.width / 2, y - sp.height / 2)


def _comp(dst, src, x, y):
    """alpha_composite cho phép toạ độ âm / tràn khung (như anim.comp)."""
    x, y = int(round(x)), int(round(y))
    sw, sh = src.size
    l, t = max(0, -x), max(0, -y)
    r, b = min(sw, dst.width - x), min(sh, dst.height - y)
    if r <= l or b <= t:
        return
    if (l, t, r, b) != (0, 0, sw, sh):
        src = src.crop((l, t, r, b))
    dst.alpha_composite(src, (x + l, y + t))
