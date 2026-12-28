"""Ánh sáng kể chuyện theo cảm xúc từng cảnh (v3.0).

Học từ github.com/JDhruv14/line-art-animation (lib/daynight.ts, MIT © JDhruv14): màu giấy/mực/ánh sáng đổi
theo thời điểm để kể chuyện, chữ luôn đủ tương phản. Ở đây đổi theo CẢM XÚC của cảnh thay cho giờ trong ngày.
Chỉ áp lên nền + hình (trước tiêu đề, phụ đề) → chữ không bao giờ bị tối/nhoè. Mỗi cảnh dựng sẵn 1 bản đồ
nhân (ánh màu × viền tối) + 1 bản đồ "screen" (vùng sáng) + mức giảm bão hoà; mỗi khung chỉ còn 1–3 phép
ghép ảnh của PIL (vài ms). Chuyển cảnh 0,4 s sẵn có hoà trộn hai mức sáng nên không nhảy đột ngột.
"""
from functools import lru_cache

import numpy as np
from PIL import Image, ImageChops

W, H = 1080, 1920
MOODS = ("curious", "tense", "sad", "warm", "joyful", "reveal", "calm", "neutral")
LABELS = {"curious": "tò mò", "tense": "căng thẳng", "sad": "buồn", "warm": "ấm áp", "joyful": "vui",
          "reveal": "hé lộ", "calm": "bình yên", "neutral": "bình thường"}
# tint (nhân từng kênh), viền tối, giảm bão hoà, vùng sáng (màu, độ mạnh, tâm y theo phần khung)
SPEC = {
    "curious": {"tint": (0.985, 0.995, 1.0), "vig": 0.08, "desat": 0.0, "glow": ((210, 225, 255), 0.10, 0.45)},
    "tense":   {"tint": (0.94, 0.96, 0.99), "vig": 0.22, "desat": 0.18, "glow": None},
    "sad":     {"tint": (0.94, 0.96, 1.0), "vig": 0.16, "desat": 0.30, "glow": None},
    "warm":    {"tint": (1.0, 0.985, 0.94), "vig": 0.06, "desat": 0.0, "glow": ((255, 220, 175), 0.09, 0.35)},
    "joyful":  {"tint": (1.0, 0.99, 0.95), "vig": 0.03, "desat": 0.0, "glow": ((255, 240, 200), 0.10, 0.5)},
    "reveal":  {"tint": (1.0, 0.99, 0.96), "vig": 0.10, "desat": 0.0, "glow": ((255, 236, 190), 0.22, 0.48)},
    "calm":    {"tint": (0.99, 0.99, 0.97), "vig": 0.04, "desat": 0.06, "glow": ((230, 240, 235), 0.06, 0.4)},
    "neutral": None,
}


def norm(v):
    v = str(v or "").strip().lower()
    vi = {lab: k for k, lab in LABELS.items()}
    return v if v in MOODS else vi.get(v)


def by_position(i, n):
    """Không có cảm xúc từ AI/kịch bản → theo vị trí: mở tò mò, giữa bình thường, 1/3 cuối hé lộ rồi ấm."""
    if n <= 1:
        return "neutral"
    p = i / (n - 1)
    if i == 0:
        return "curious"
    if i == n - 1:
        return "warm"
    if p >= 0.66 and (i - 1) / (n - 1) < 0.66:
        return "reveal"
    return "neutral"


def plan(scenes, arts):
    """Cảm xúc từng cảnh: kịch bản (scene.mood) → AI vẽ (art.mood) → theo vị trí."""
    out = []
    n = len(scenes)
    for i, (sc, a) in enumerate(zip(scenes, arts)):
        out.append(norm((sc or {}).get("mood")) or norm((a or {}).get("mood")) or by_position(i, n))
    # chỉ 1 khoảnh khắc "hé lộ" mỗi video (AI vẽ 2 cảnh/lượt nên không thấy cả video): giữ cảnh hé lộ đầu tiên
    # ở nửa sau, không có thì cảnh hé lộ cuối cùng; các cảnh hé lộ khác → bình thường
    rv = [i for i, m in enumerate(out) if m == "reveal"]
    if len(rv) > 1:
        keep = next((i for i in rv if i >= n / 2), rv[-1])
        out = ["neutral" if (m == "reveal" and i != keep) else m for i, m in enumerate(out)]
    return out


@lru_cache(maxsize=4)
def _radial(cy_frac=0.45):
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    dx = (xx - W / 2) / (W / 2)
    dy = (yy - H * cy_frac) / (H * 0.55)
    return np.sqrt(dx * dx + dy * dy)


@lru_cache(maxsize=16)
def _maps(mood):
    sp = SPEC.get(mood)
    if not sp:
        return None
    r = _radial(0.45)
    t = np.clip((r - 0.7) / 0.6, 0, 1)   # chỉ tối ở sát góc (nền trắng tối nhiều trông như bẩn)
    vig = 1 - sp["vig"] * (t * t * (3 - 2 * t))
    mul = np.empty((H, W, 4), np.uint8)
    for c in range(3):
        mul[..., c] = np.clip(255 * sp["tint"][c] * vig, 0, 255).astype(np.uint8)
    mul[..., 3] = 255
    scr = None
    if sp["glow"]:
        col, k, cy = sp["glow"]
        g = np.clip(1 - _radial(cy) / 0.9, 0, 1) ** 2 * k
        scr = np.zeros((H, W, 4), np.uint8)
        for c in range(3):
            scr[..., c] = (g * col[c]).astype(np.uint8)
        scr[..., 3] = 0
        scr = Image.fromarray(scr, "RGBA")
    return Image.fromarray(mul, "RGBA"), scr, sp["desat"]


def apply(frame, mood):
    """Áp ánh sáng lên frame RGBA (nền + hình). Trả frame mới (hoặc chính nó nếu bình thường)."""
    m = _maps(mood)
    if m is None:
        return frame
    mul, scr, desat = m
    if desat > 0:
        g = frame.convert("L").convert("RGBA")
        frame = Image.blend(frame, g, desat)
    frame = ImageChops.multiply(frame, mul)
    if scr is not None:
        a = frame.getchannel("A")
        frame = ImageChops.screen(frame, scr)
        frame.putalpha(a)
    return frame
