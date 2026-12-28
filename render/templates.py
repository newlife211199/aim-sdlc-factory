#!/usr/bin/env python3
"""Video style templates (v0.4).

Mỗi template là 1 bộ tham số render thật: nền, màu mực, màu nhấn, màu
highlight, có/không tay vẽ, viền khung, độ dày nét. Renderer
(render/generic.py) đọc đúng các tham số này — đổi template là đổi frame
render ra, không phải chỉ đổi tên.

Thêm template mới: thêm 1 dict vào TEMPLATES (xem cuối file). Không cần
đổi code render, trừ khi cần kiểu vẽ mới hoàn toàn.
"""
DEFAULT_TEMPLATE_ID = "t1"

# Mỗi màu là tuple RGB. speckle: (màu chấm vân giấy, alpha 0-255).
# hand: True = tay cầm bút vẽ theo nét; False = chỉ nét hiện dần, không tay.
# border: màu viền khung mảnh quanh trang, None = không viền (chuẩn v3).
# stroke: hệ số nhân độ dày nét (1.0 = chuẩn, 1.4 = nét truyện tranh dày).
TEMPLATES = [
    {
        "id": "t1", "name": "Vẽ tay giấy kem", "default": True,
        "desc": "Chuẩn series — mực đen trên giấy kem, tay vẽ theo nét.",
        "paper": (253, 246, 227), "speckle": ((0, 0, 0), 6),
        "ink": (34, 34, 34), "accent": (230, 126, 34),
        "blue": (31, 111, 178), "green": (46, 125, 50),
        "highlight": (247, 220, 111),
        "sun_fill": (247, 220, 111), "earth_fill": (140, 190, 220),
        "moon_fill": (235, 235, 225), "moon_dark": (180, 180, 175),
        "hand": True, "border": None, "stroke": 1.0,
    },
    {
        "id": "t2", "name": "Giấy trắng tối giản", "default": False,
        "desc": "Nền trắng sạch, mực đen, nhấn xanh lá đậm — không tay.",
        "paper": (255, 255, 255), "speckle": ((0, 0, 0), 0),
        "ink": (26, 26, 26), "accent": (14, 92, 63),
        "blue": (37, 99, 235), "green": (22, 101, 52),
        "highlight": (220, 252, 231),
        "sun_fill": (254, 240, 138), "earth_fill": (147, 197, 253),
        "moon_fill": (240, 240, 240), "moon_dark": (190, 190, 190),
        "hand": False, "border": None, "stroke": 0.9,
    },
    {
        "id": "t3", "name": "Bảng đen phấn", "default": False,
        "desc": "Nền bảng đen, nét phấn trắng, nhấn vàng phấn.",
        "paper": (32, 34, 38), "speckle": ((255, 255, 255), 5),
        "ink": (245, 245, 240), "accent": (247, 220, 111),
        "blue": (147, 197, 253), "green": (134, 239, 172),
        "highlight": (70, 70, 78),
        "sun_fill": (247, 220, 111), "earth_fill": (59, 90, 130),
        "moon_fill": (225, 225, 215), "moon_dark": (70, 70, 78),
        "hand": True, "border": (120, 120, 125), "stroke": 1.0,
    },
    {
        "id": "t4", "name": "Giấy xanh studio", "default": False,
        "desc": "Nền xanh nhạt, mực xanh đậm, nhấn cam đất.",
        "paper": (232, 240, 248), "speckle": ((30, 60, 100), 5),
        "ink": (23, 52, 80), "accent": (194, 120, 60),
        "blue": (37, 99, 235), "green": (46, 125, 50),
        "highlight": (255, 214, 140),
        "sun_fill": (255, 214, 140), "earth_fill": (147, 197, 253),
        "moon_fill": (240, 240, 235), "moon_dark": (170, 180, 190),
        "hand": True, "border": None, "stroke": 1.0,
    },
    {
        "id": "t5", "name": "Màu nước", "default": False,
        "desc": "Mực nhiều màu dịu — xanh dương, đỏ đất, vàng, hồng đất.",
        "paper": (252, 248, 240), "speckle": ((120, 90, 60), 5),
        "ink": (60, 55, 50), "accent": (196, 90, 90),
        "blue": (90, 140, 190), "green": (120, 160, 110),
        "highlight": (250, 220, 200),
        "sun_fill": (250, 210, 140), "earth_fill": (150, 190, 210),
        "moon_fill": (240, 235, 225), "moon_dark": (190, 180, 170),
        "hand": True, "border": None, "stroke": 0.9,
    },
    {
        "id": "t6", "name": "Truyện tranh", "default": False,
        "desc": "Nét đen dày, nhấn đỏ, tiêu đề to — không tay.",
        "paper": (255, 255, 255), "speckle": ((0, 0, 0), 0),
        "ink": (10, 10, 10), "accent": (200, 30, 30),
        "blue": (20, 80, 200), "green": (20, 120, 60),
        "highlight": (255, 235, 59),
        "sun_fill": (255, 235, 59), "earth_fill": (147, 197, 253),
        "moon_fill": (245, 245, 245), "moon_dark": (180, 180, 180),
        "hand": False, "border": (10, 10, 10), "stroke": 1.4,
    },
    {
        "id": "t7", "name": "Đêm dịu", "default": False,
        "desc": "Nền xanh đêm đậm, nét sáng, nhấn vàng ấm — cho video buổi tối.",
        "paper": (24, 32, 54), "speckle": ((255, 255, 255), 6),
        "ink": (235, 238, 245), "accent": (245, 190, 90),
        "blue": (140, 180, 240), "green": (120, 200, 160),
        "highlight": (55, 65, 95),
        "sun_fill": (245, 190, 90), "earth_fill": (70, 110, 160),
        "moon_fill": (230, 232, 240), "moon_dark": (60, 70, 100),
        "hand": True, "border": None, "stroke": 1.0,
    },
    {
        "id": "t8", "name": "Giấy nâu kraft", "default": False,
        "desc": "Nền nâu nhạt, mực nâu đậm, nhấn xanh rêu.",
        "paper": (214, 192, 160), "speckle": ((90, 60, 30), 7),
        "ink": (74, 52, 32), "accent": (90, 110, 70),
        "blue": (80, 110, 140), "green": (90, 110, 70),
        "highlight": (240, 220, 180),
        "sun_fill": (240, 210, 130), "earth_fill": (140, 170, 180),
        "moon_fill": (235, 225, 205), "moon_dark": (170, 150, 125),
        "hand": True, "border": None, "stroke": 1.0,
    },
    {
        # Theo github.com/Cuongyd196/whiteboard-video (MIT): giấy kem #F5EBD7, nét xám đậm,
        # nhấn đỏ/cam/xanh dương. engine "stream" = render/stream_wb.py: đầu bút trượt liền
        # theo nét, hiện nét đen trước rồi quét màu, vẽ lần lượt từng vùng (không lật theo trục x).
        "id": "t9", "name": "Bảng trắng nét liền", "default": False,
        "desc": "Kiểu whiteboard-video — bút đi liền theo nét, vẽ nét đen trước rồi tô màu từng vùng.",
        "paper": (245, 235, 215), "speckle": ((0, 0, 0), 0),
        "ink": (51, 51, 51), "accent": (214, 96, 40),
        "blue": (52, 107, 175), "green": (96, 140, 100),
        "highlight": (250, 214, 170),
        "sun_fill": (247, 200, 120), "earth_fill": (165, 200, 230),
        "moon_fill": (238, 232, 220), "moon_dark": (175, 168, 155),
        "hand": True, "border": None, "stroke": 1.0, "engine": "stream",
    },
    {
        # Hoang 12/11/2026: video kể chuyện / tâm lý (giọng trầm, cảm xúc). Giấy kem ấm, mực nâu
        # than, nhấn đất nung dịu; dùng engine "stream" để nét đi liền như tay kể chuyện.
        "id": "t10", "name": "Kể chuyện ấm", "default": False,
        "desc": "Cho video kể chuyện, tâm lý — giấy kem ấm, mực nâu than, màu đất nung dịu, bút đi liền nét.",
        "paper": (250, 243, 230), "speckle": ((120, 90, 60), 5),
        "ink": (58, 48, 42), "accent": (196, 106, 72),
        "blue": (92, 128, 160), "green": (118, 146, 112),
        "highlight": (246, 214, 180),
        "sun_fill": (246, 196, 120), "earth_fill": (170, 196, 214),
        "moon_fill": (240, 232, 218), "moon_dark": (184, 170, 152),
        "hand": True, "border": None, "stroke": 1.05, "engine": "stream",
    },
    {
        # v2.4 (Hoang 13/11/2026, học từ awesome-opus5-5-videos: "bút đen vẽ từng nét, đỏ chỉ để nhấn"):
        # giấy trắng, mực đen, mọi màu phụ là xám — chỉ còn ĐỎ cho điểm chính.
        "id": "t11", "name": "Bảng trắng nhấn đỏ", "default": False,
        "desc": "Giấy trắng, bút đen vẽ liền nét, mọi thứ đen-xám, chỉ điểm chính màu đỏ — rõ ý, tối giản.",
        "paper": (252, 252, 250), "speckle": ((0, 0, 0), 0),
        "ink": (22, 22, 22), "accent": (220, 38, 38),
        "blue": (120, 120, 120), "green": (150, 150, 150),
        "highlight": (255, 222, 222),
        "sun_fill": (226, 226, 222), "earth_fill": (210, 210, 206),
        "moon_fill": (240, 240, 236), "moon_dark": (170, 170, 166),
        "hand": True, "border": None, "stroke": 1.0, "engine": "stream",
    },
]


# ---------------- Template tự tạo trong app (v0.6) ----------------
# Lưu ở data/templates_custom.json (không cần DB để renderer đọc được).
# Template có sẵn (TEMPLATES ở trên) là mẫu chỉ đọc — muốn sửa thì nhân bản.
import json as _json
import os as _os
import time as _time
import uuid as _uuid

_ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
CUSTOM_PATH = _os.path.join(_ROOT, "data", "templates_custom.json")
COLOR_KEYS = ["paper", "ink", "accent", "highlight", "sun_fill", "earth_fill"]
_TUPLE_KEYS = ["paper", "ink", "accent", "blue", "green", "highlight", "sun_fill",
               "earth_fill", "moon_fill", "moon_dark", "border"]


def _from_json(d):
    t = dict(d)
    for k in _TUPLE_KEYS:
        if isinstance(t.get(k), list):
            t[k] = tuple(t[k])
    sp = t.get("speckle") or [[0, 0, 0], 0]
    t["speckle"] = (tuple(sp[0]), int(sp[1]))
    return t


def _to_json(t):
    d = {k: (list(v) if isinstance(v, tuple) else v) for k, v in t.items()}
    d["speckle"] = [list(t["speckle"][0]), t["speckle"][1]]
    return d


def load_custom():
    try:
        with open(CUSTOM_PATH) as f:
            return [_from_json(x) for x in _json.load(f)]
    except (OSError, ValueError):
        return []


def _save_custom(items):
    _os.makedirs(_os.path.dirname(CUSTOM_PATH), exist_ok=True)
    tmp = CUSTOM_PATH + ".tmp"
    with open(tmp, "w") as f:
        _json.dump([_to_json(t) for t in items], f, ensure_ascii=False, indent=2)
    _os.replace(tmp, CUSTOM_PATH)


def all_templates():
    return TEMPLATES + load_custom()


def is_builtin(tid):
    return any(t["id"] == tid for t in TEMPLATES)


def get_template(tid):
    """Trả về dict template theo id (có sẵn hoặc tự tạo), None nếu không có."""
    for t in all_templates():
        if t["id"] == tid:
            return t
    return None


def hex_of(rgb):
    return "#%02x%02x%02x" % tuple(int(c) for c in rgb[:3])


def _rgb(v):
    if isinstance(v, (list, tuple)) and len(v) == 3:
        return tuple(max(0, min(255, int(c))) for c in v)
    s = str(v or "").strip().lstrip("#")
    if len(s) == 6 and all(c in "0123456789abcdefABCDEF" for c in s):
        return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))
    raise ValueError(f"Màu không hợp lệ: {v}")


def _apply(t, data):
    """Áp các trường người dùng sửa được lên template t (đã sao chép)."""
    if "name" in data:
        name = str(data["name"] or "").strip()[:40]
        if not name:
            raise ValueError("Template cần có tên")
        t["name"] = name
    if "desc" in data:
        t["desc"] = str(data["desc"] or "").strip()[:140]
    for k in COLOR_KEYS:
        if k in data:
            t[k] = _rgb(data[k])
    if "hand" in data:
        t["hand"] = bool(data["hand"])
    if "stroke" in data:
        t["stroke"] = round(max(0.6, min(1.8, float(data["stroke"]))), 2)
    if "texture" in data:
        t["speckle"] = (t["ink"], int(max(0, min(12, int(data["texture"])))))
    if "border" in data and bool(data["border"]) != bool(t.get("border")):
        t["border"] = t["ink"] if data["border"] else None
    # Mặt Trăng ăn theo giấy/mực để tối/sáng hợp nền
    p, i = t["paper"], t["ink"]
    t["moon_fill"] = tuple(int(p[j] * .35 + 235 * .65) for j in range(3))
    t["moon_dark"] = tuple(int(p[j] * .6 + i[j] * .4) for j in range(3))
    t["updated_at"] = int(_time.time())
    return t


def create_template(data, base_id=None):
    base = get_template(base_id) or get_template(DEFAULT_TEMPLATE_ID)
    t = dict(base)
    t.update({"id": "c" + _uuid.uuid4().hex[:7], "default": False, "builtin": False,
              "name": (base["name"] + " (bản sao)")[:40], "created_at": int(_time.time())})
    _apply(t, data or {})
    items = load_custom()
    items.append(t)
    _save_custom(items)
    return t


def update_template(tid, data):
    items = load_custom()
    for i, t in enumerate(items):
        if t["id"] == tid:
            items[i] = _apply(dict(t), data or {})
            _save_custom(items)
            return items[i]
    raise KeyError(tid)


def delete_template(tid):
    items = load_custom()
    keep = [t for t in items if t["id"] != tid]
    if len(keep) == len(items):
        raise KeyError(tid)
    _save_custom(keep)


def list_templates():
    """Danh sách template dạng JSON-safe (tuple -> list)."""
    return [_to_json(t) for t in all_templates()]


def public_template(t):
    """Bản cho API: đủ trường để hiển thị, xem trước và sửa."""
    builtin = is_builtin(t["id"])
    d = {
        "id": t["id"], "name": t["name"], "desc": t.get("desc", ""),
        "default": t.get("default", False), "builtin": builtin,
        "hand": bool(t["hand"]), "border": bool(t.get("border")),
        "stroke": t["stroke"], "texture": int(t["speckle"][1]),
        "speckle_color": hex_of(t["speckle"][0]),
        "preview": f"/api/templates/{t['id']}/preview?v={t.get('updated_at', 0)}",
        "engine": t.get("engine", "wipe"),
    }
    for k in COLOR_KEYS:
        d[k] = hex_of(t[k])
    return d
