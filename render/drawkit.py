"""Bộ hàm vẽ tay dùng chung cho render/generic.py — bản thay thế build_v2.py.

Hộp công cụ vẽ tay tối giản dùng chung cho bộ dựng whiteboard tại máy,
nên các hàm generic.py cần được viết lại ở đây với cùng chữ ký:
W, H, FPS, font, center_text, layer, wobble_line, wobble_rect, wobble_ellipse,
arrow, paste_hand. Nếu có build_v2.py thật, đặt VIDEO_TOOL_BUILD_V2_DIR để dùng nó.
"""
import math
import os
import random
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 1920
FPS = 12  # render nội bộ 12 fps, ffmpeg nâng lên 30 fps

INK = (34, 34, 38)

# Font phải có đủ dấu tiếng Việt. Ghi đè bằng VIDEO_TOOL_FONT nếu muốn.
_FONT_CANDIDATES = [
    os.environ.get("VIDEO_TOOL_FONT", ""),
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/Library/Fonts/Arial Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]


@lru_cache(maxsize=64)
def font(size):
    for p in _FONT_CANDIDATES:
        if p and os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except OSError:
                continue
    return ImageFont.load_default(size)


def _wrap(d, text, fnt, max_w):
    lines, cur = [], ""
    for word in str(text).split():
        trial = (cur + " " + word).strip()
        if not cur or d.textlength(trial, font=fnt) <= max_w:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines or [""]


def center_text(d, y, text, fnt, fill=INK, max_w=W - 160, spacing=1.18):
    """Vẽ chữ căn giữa, tự xuống dòng. Trả về y ở đáy dòng cuối."""
    lh = int(fnt.size * spacing)
    for line in _wrap(d, text, fnt, max_w):
        w_ = d.textlength(line, font=fnt)
        d.text(((W - w_) / 2, y), line, font=fnt, fill=fill)
        y += lh
    return y


def layer(fn):
    """Lớp trong suốt W×H, fn(draw) vẽ lên đó."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    fn(ImageDraw.Draw(img, "RGBA"))
    return img


def _jitter(rnd, amp):
    return rnd.uniform(-amp, amp)


def wobble_line(d, pts, fill=INK, width=6, seed=0, amp=3.0, step=28):
    """Đường nét tay: chia nhỏ từng đoạn, lệch nhẹ ngẫu nhiên (cố định theo seed)."""
    rnd = random.Random(seed)
    out = []
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        n = max(2, int(math.hypot(x1 - x0, y1 - y0) / step))
        for k in range(n):
            t = k / n
            out.append((x0 + (x1 - x0) * t + _jitter(rnd, amp),
                        y0 + (y1 - y0) * t + _jitter(rnd, amp)))
    out.append(tuple(pts[-1]))
    d.line(out, fill=fill, width=width, joint="curve")
    r = width / 2
    for (x, y) in (out[0], out[-1]):
        d.ellipse([x - r, y - r, x + r, y + r], fill=fill)


def wobble_ellipse(d, box, fill=None, outline=INK, width=6, seed=0, amp=0.012):
    x0, y0, x1, y1 = box
    cx, cy, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2
    rnd = random.Random(seed)
    n = 72
    ph1, ph2 = rnd.uniform(0, 6.28), rnd.uniform(0, 6.28)
    pts = []
    for k in range(n):
        a = 2 * math.pi * k / n
        f = 1 + amp * (math.sin(3 * a + ph1) + 0.6 * math.sin(5 * a + ph2))
        pts.append((cx + rx * f * math.cos(a), cy + ry * f * math.sin(a)))
    if fill is not None:
        d.polygon(pts, fill=fill)
    if outline is not None:
        d.line(pts + [pts[0], pts[1]], fill=outline, width=width, joint="curve")


def wobble_rect(d, box, outline=INK, width=6, seed=0, fill=None):
    x0, y0, x1, y1 = box
    if fill is not None:
        d.rectangle([x0, y0, x1, y1], fill=fill)
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
    for i, (a, b) in enumerate(zip(corners, corners[1:])):
        wobble_line(d, [a, b], fill=outline, width=width, seed=seed * 10 + i)


def arrow(d, p0, p1, fill=INK, width=7, head=34):
    wobble_line(d, [p0, p1], fill=fill, width=width, seed=int(p0[0] + p1[1]))
    ang = math.atan2(p1[1] - p0[1], p1[0] - p0[0])
    for s in (-1, 1):
        a = ang + math.pi + s * 0.45
        d.line([p1, (p1[0] + head * math.cos(a), p1[1] + head * math.sin(a))],
               fill=fill, width=width)
    r = width / 2
    d.ellipse([p1[0] - r, p1[1] - r, p1[0] + r, p1[1] + r], fill=fill)


@lru_cache(maxsize=1)
def _hand_sprite():
    """Bàn tay cầm bút vẽ bằng code (không cần file ảnh). Đầu bút ở (0, 0) của sprite
    tương ứng với HAND_TIP bên dưới."""
    S = 2  # vẽ to rồi thu nhỏ cho mượt
    w, h = 420 * S, 520 * S
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    skin, line = (244, 205, 176, 255), (120, 84, 64, 255)
    # bút: từ đầu bút (20,20) chéo xuống phải
    d.polygon([(20 * S, 20 * S), (44 * S, 34 * S), (34 * S, 46 * S)], fill=(40, 40, 40, 255))
    d.line([(38 * S, 40 * S), (190 * S, 190 * S)], fill=(35, 67, 155, 255), width=26 * S)
    # bàn tay
    d.ellipse([120 * S, 120 * S, 330 * S, 330 * S], fill=skin, outline=line, width=4 * S)
    d.rounded_rectangle([200 * S, 250 * S, 330 * S, 520 * S], radius=50 * S,
                        fill=skin, outline=line, width=4 * S)
    d.ellipse([95 * S, 140 * S, 175 * S, 220 * S], fill=skin, outline=line, width=4 * S)  # ngón trỏ
    d.ellipse([150 * S, 95 * S, 225 * S, 170 * S], fill=skin, outline=line, width=4 * S)  # ngón cái
    d.rectangle([206 * S, 256 * S, 324 * S, 300 * S], fill=skin)
    return img.resize((w // S, h // S), Image.LANCZOS)


HAND_TIP = (20, 20)


def paste_hand(frame, tip):
    hand = _hand_sprite()
    x, y = int(tip[0] - HAND_TIP[0]), int(tip[1] - HAND_TIP[1])
    frame.alpha_composite(hand, (max(0, min(W - 1, x)), max(0, min(H - 1, y))),
                          (max(0, -x), max(0, -y)))
