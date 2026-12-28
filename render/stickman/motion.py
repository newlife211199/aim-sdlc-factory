"""Đồ hoạ động (engine "motion" của bộ dựng Người que, v2.4) — Claude chỉ điền DỮ LIỆU, code tự vẽ.

Học cách làm từ các video "explainer viết bằng code" (github.com/yihui-dev/awesome-opus5-5-videos): mỗi khung là
hàm thuần của thời gian t (không timer, không ngẫu nhiên tự do) → dựng lại ra y hệt, dừng giữa chừng được.

6 kiểu cảnh (trường `kind` trong dữ liệu):
  kinetic  — chữ động: các cụm chữ đập vào theo lời đọc, câu chốt to màu nhấn
  timeline — dòng thời gian dọc: nút sáng dần, năm chữ to đếm lên, một câu sự kiện
  scale    — so sánh tỉ lệ: vật theo kích thước thật cạnh nhau, camera lùi xa, câu chốt có con số
  chart    — biểu đồ thanh ngang mọc dần, số đếm chạy, thanh quan trọng màu nhấn
  units    — đếm bằng viên bi: mỗi bi là 1 đơn vị, rơi theo trọng lực và xếp chồng theo nhóm
  morph    — hình học biến hình: các khung khoá (keyframe) hình học, máy nội suy (cùng id = biến hình)

Vẽ bằng cairo (cairocffi — đã có sẵn cùng cairosvg), khử răng cưa, font hệ thống có đủ dấu tiếng Việt.
MotionScene có cùng giao diện với lớp người que (draw(frame, t, t_end)) nên anim.py ghép chung tiêu đề,
phụ đề, nhạc, hiệu ứng âm thanh. Số liệu: chỉ dùng số có trong lời đọc hoặc kiến thức phổ thông chắc chắn
(luật trong prompt) — không bịa số.
"""
import math
import re

import json
import os
from functools import lru_cache

import cairocffi as cairo
import numpy as np
from PIL import Image

W, H = 1080, 1920
FONT = "Avenir Next"
KINDS = ("kinetic", "timeline", "scale", "chart", "units", "morph",
         "map", "flow", "versus", "zoom", "counter", "quote", "particles")
MAX_BALLS = 480

SCHEMA = {"type": "object", "properties": {"scenes": {"type": "array", "items": {
    "type": "object", "properties": {
        "scene": {"type": "integer"},
        "heading": {"type": "string"},
        "keywords": {"type": "array", "items": {"type": "string"}},
        "motion": {"type": "object"}},
    "required": ["scene", "heading", "motion"]}}}, "required": ["scenes"]}


class MotionError(ValueError):
    pass


# ---------------- prompt ----------------

KIND_DOC = {
    "kinetic": """kinetic — CHỮ ĐỘNG (dùng khi cảnh là ý chính, câu hỏi gợi tò mò, kết luận):
  {"kind":"kinetic","lines":[{"text":"Bạn có biết","at":0.0},{"text":"não chỉ nặng 2%","at":0.3},
   {"text":"nhưng ăn 20% năng lượng","at":0.6,"emph":true}]}
  2–6 dòng, mỗi dòng ≤ 6 từ lấy từ lời đọc, "at" (0–0.85) = lúc dòng xuất hiện theo phần lời đã đọc,
  tối đa 1–2 dòng emph (câu chốt).""",
    "timeline": """timeline — DÒNG THỜI GIAN (lời đọc kể các mốc năm):
  {"kind":"timeline","events":[{"year":"1895","label":"Röntgen tìm ra tia X","at":0.1},
   {"year":"1913","label":"Máy chụp X-quang đầu tiên","at":0.5}]}
  2–6 mốc theo thứ tự thời gian, label ≤ 7 từ, year là chuỗi ngắn (năm, "TK 15", "300 TCN").""",
    "scale": """scale — SO SÁNH TỈ LỆ (vật có kích thước/khoảng cách rất khác nhau):
  {"kind":"scale","shape":"circle","unit":"km","items":[{"name":"Mặt Trăng","value":3474,"color":"xám"},
   {"name":"Trái Đất","value":12742,"color":"xanh lơ"},{"name":"Mặt Trời","value":1392700,"color":"vàng"}],
   "punchline":"Mặt Trời rộng gấp 109 lần Trái Đất","punch_at":0.75}
  2–6 vật, value là số thật (đường kính, chiều cao…), shape "circle" (vật tròn) hoặc "bar" (chiều cao,
  độ dài), punchline ≤ 10 từ có con số.""",
    "chart": """chart — BIỂU ĐỒ (so sánh số liệu giữa các nhóm):
  {"kind":"chart","unit":"%","items":[{"label":"Nước","value":60},{"label":"Protein","value":17},
   {"label":"Chất béo","value":15}],"highlight":0}
  2–7 thanh, label ≤ 4 từ, value số thật, highlight = chỉ số thanh cần nhấn (tuỳ chọn).""",
    "units": """units — ĐẾM BẰNG VIÊN BI (cảm nhận độ lớn / tỉ lệ của số đếm):
  {"kind":"units","per":"1 bi = 1 triệu người","groups":[{"label":"Việt Nam","count":100,"color":"vàng"},
   {"label":"Nhật Bản","count":124,"color":"hồng"}]}
  1–4 nhóm, count là số nguyên (tổng ≤ 480 bi — tự chọn "per" để đủ nhỏ), per nói rõ 1 bi bằng bao nhiêu.""",
    "morph": """morph — HÌNH HỌC BIẾN HÌNH (toán, hình học, vật lý: hình biến đổi thật để chứng minh/giải thích):
  {"kind":"morph","keys":[
    {"at":0.0,"shapes":[{"id":"c","type":"circle","cx":540,"cy":900,"r":260,"fill":"xanh lơ","opacity":0.85},
                        {"id":"t","type":"text","x":540,"y":1320,"text":"S = ?","size":90,"fill":"trắng"}]},
    {"at":0.45,"shapes":[{"id":"c","type":"rect","x":200,"y":780,"w":680,"h":260,"fill":"xanh lơ"},
                         {"id":"t","type":"text","x":540,"y":1320,"text":"S = πr²","size":110,"fill":"vàng"}]}]}
  1–5 khung khoá; "at" = lúc BẮT ĐẦU chuyển sang khung đó (máy nội suy ~0,8 s). Hình CÙNG id ở 2 khung liền
  nhau sẽ BIẾN HÌNH (vị trí, cỡ, màu, kể cả circle → rect → poly); id mới thì hiện ra, id mất thì mờ đi.
  type: circle{cx,cy,r} · rect{x,y,w,h} · poly{points:[[x,y],…] 3–40 điểm} · sector{cx,cy,r,a0,a1 độ, 0 = phải,
  chiều kim đồng hồ} · line{x1,y1,x2,y2} · arrow{x1,y1,x2,y2} · text{x,y,text,size,align:center|left}.
  Chung: fill, stroke, sw (độ dày nét), opacity, rot (độ). Toạ độ tuyệt đối trong x 80–1000, y 420–1440.
  Ví dụ hay: hình tròn cắt 8 sector rồi các sector (cùng id) xếp so le thành gần hình chữ nhật.""",
    "map": """map — BẢN ĐỒ LỘ TRÌNH (hành trình, vị trí, khoảng cách giữa các nơi có thật):
  {"kind":"map","points":[{"name":"Hà Nội","lat":21.03,"lon":105.85,"at":0.1},
   {"name":"TP.HCM","lat":10.78,"lon":106.70,"at":0.6}],"route":true}
  2–6 điểm có toạ độ THẬT (độ thập phân), máy tự tính km theo đường chim bay; route=false nếu chỉ đánh dấu.""",
    "flow": """flow — SƠ ĐỒ QUY TRÌNH (các bước nối nhau, cơ chế, chu trình):
  {"kind":"flow","steps":[{"label":"Nước bốc hơi","at":0.05},{"label":"Hơi nước ngưng thành mây","at":0.35},
   {"label":"Mưa rơi xuống","at":0.65}],"loop":true}
  2–6 bước, label ≤ 7 từ, loop=true nếu là vòng tuần hoàn.""",
    "versus": """versus — SO SÁNH 2 BÊN (trước/sau, đúng/sai, A với B):
  {"kind":"versus","left":{"title":"Hiểu lầm","items":["Não chỉ dùng 10%"],"color":"hồng"},
   "right":{"title":"Sự thật","items":["Gần như mọi vùng đều hoạt động"],"color":"xanh lá"},"verdict":"Não làm việc cả khi ngủ"}
  mỗi bên 1–4 ý ≤ 7 từ, verdict ≤ 10 từ (tuỳ chọn).""",
    "zoom": """zoom — ZOOM XUYÊN TỈ LỆ (từ lớn tới rất nhỏ hoặc ngược lại: cơ thể → tế bào → nguyên tử, Trái Đất → thiên hà):
  {"kind":"zoom","direction":"in","levels":[{"name":"Bàn tay","size":"10 cm","color":"cam"},
   {"name":"Tế bào da","size":"0,03 mm","color":"hồng"},{"name":"Nguyên tử","size":"0,1 nm","color":"xanh lơ"}]}
  2–6 tầng xếp từ LỚN tới NHỎ; direction "in" (đi vào) hoặc "out" (đi ra); size là chuỗi kích thước thật.""",
    "counter": """counter — SỐ LỚN ĐẾM CHẠY (một con số gây ấn tượng):
  {"kind":"counter","value":8.3,"from":0,"unit":"phút","label":"để ánh sáng Mặt Trời tới Trái Đất","decimals":1}""",
    "quote": """quote — THẺ TRÍCH DẪN (câu nói nổi tiếng có thật, đúng người nói):
  {"kind":"quote","text":"Trí tưởng tượng quan trọng hơn kiến thức","author":"Albert Einstein"}""",
    "particles": """particles — MÔ PHỎNG HẠT (chuyển động ngẫu nhiên THẬT do máy tính toán):
  {"kind":"particles","mode":"random_walk","label":"Photon va chạm hàng tỉ lần trong lõi Mặt Trời"}
  mode: random_walk (1 hạt đi ngẫu nhiên trong vùng tròn rồi thoát ra), diffusion (2 loại hạt trộn lẫn sau khi
  bỏ vách ngăn), brownian (hạt lớn bị hạt nhỏ va đập). label ≤ 10 từ.""",
}


def system_prompt(st):
    kind = st.get("motion_kind", "auto")
    kinds = KINDS if kind == "auto" else (kind,)
    x0, y0, x1, y1 = st["stage"]
    pal = ", ".join(st["palette"])
    pick = ("Với MỖI cảnh chọn 1 kiểu hợp nhất với lời đọc (đổi kiểu giữa các cảnh, không quá 2 cảnh liền cùng kiểu; "
            "cảnh không có số liệu → kinetic hoặc morph)." if kind == "auto" else
            f"Mọi cảnh dùng kiểu {kind}" + (" (nếu lời đọc không có số liệu phù hợp thì vẫn chọn dữ liệu gần nhất có thật "
                                             "trong lời đọc — không bịa)." if kind in ("scale", "chart", "units") else "."))
    docs = "\n\n".join(KIND_DOC[k] for k in kinds)
    return f"""Bạn là nhà thiết kế đồ hoạ động (motion graphics) cho video khoa học dọc 9:16 tiếng Việt.
Máy sẽ TỰ VẼ từ dữ liệu bạn trả về (nền tối, chữ trắng, màu nhấn) — bạn KHÔNG viết SVG, chỉ trả dữ liệu JSON.
{pick}

CÁC KIỂU VÀ ĐỊNH DẠNG DỮ LIỆU:
{docs}

LUẬT:
- Số liệu PHẢI đúng: chỉ dùng số có trong lời đọc hoặc kiến thức phổ thông chắc chắn (đường kính hành tinh,
  năm phát minh nổi tiếng…). Không chắc → chọn kiểu khác, KHÔNG bịa số.
- Chữ tiếng Việt có dấu, ngắn. Màu chọn trong: {pal} (hoặc mã #rrggbb).
- "at" là phần lời đọc đã nói (0 = đầu cảnh, 1 = cuối); sắp xếp đúng lúc vật được nhắc.
- Khu vực máy vẽ: x {x0}–{x1}, y {y0}–{y1}; tiêu đề cảnh và phụ đề do máy tự thêm, đừng lặp lại trong dữ liệu.

Mỗi cảnh trả về: heading (2–5 từ, ý chính), keywords (1–3 từ có trong lời đọc để nhấn ở phụ đề),
motion (dữ liệu theo đúng một kiểu ở trên). Trả về đúng số cảnh được hỏi, "scene" = số thứ tự cảnh trong đề."""


# ---------------- kiểm tra dữ liệu ----------------

def _num(v, lo=-1e15, hi=1e15, default=None):
    try:
        x = float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return default
    if math.isnan(x) or math.isinf(x):
        return default
    return max(lo, min(hi, x))


def _str(v, n=80):
    return " ".join(str(v or "").split())[:n]


def _at(v, default):
    x = _num(v, 0, 0.92)
    return default if x is None else x


def _spread(n, a=0.05, b=0.6):
    return [a + (b - a) * i / max(1, n - 1) for i in range(n)] if n > 1 else [a]


def validate(m, forced=None):
    """Dữ liệu Claude trả → dạng chuẩn hoá; sai → MotionError."""
    if not isinstance(m, dict):
        raise MotionError("motion không phải object")
    kind = forced if forced and forced != "auto" else m.get("kind")
    if kind not in KINDS:
        raise MotionError(f"kind lạ: {kind}")
    out = {"kind": kind}
    if kind == "kinetic":
        rows = [r if isinstance(r, dict) else {"text": r} for r in (m.get("lines") or [])][:6]
        rows = [r for r in rows if _str(r.get("text"))]
        if not rows:
            raise MotionError("kinetic không có dòng chữ")
        dft = _spread(len(rows), 0.02, 0.7)
        out["lines"] = sorted(({"text": _str(r.get("text"), 60), "at": _at(r.get("at"), d), "emph": bool(r.get("emph"))}
                               for r, d in zip(rows, dft)), key=lambda r: r["at"])
    elif kind == "timeline":
        ev = [e for e in (m.get("events") or []) if isinstance(e, dict) and _str(e.get("label") or e.get("year"))][:7]
        if len(ev) < 1:
            raise MotionError("timeline không có mốc")
        dft = _spread(len(ev), 0.05, 0.7)
        out["events"] = sorted(({"year": _str(e.get("year"), 14), "label": _str(e.get("label"), 70),
                                 "at": _at(e.get("at"), d)} for e, d in zip(ev, dft)), key=lambda e: e["at"])
    elif kind == "scale":
        items = []
        for it in (m.get("items") or [])[:6]:
            v = _num((it or {}).get("value"), 0, 1e15)
            if isinstance(it, dict) and v and v > 0 and _str(it.get("name")):
                items.append({"name": _str(it["name"], 30), "value": v, "color": it.get("color")})
        if len(items) < 2:
            raise MotionError("scale cần ít nhất 2 vật có số")
        items.sort(key=lambda x: x["value"])
        out.update(items=items, unit=_str(m.get("unit"), 12), shape="bar" if m.get("shape") == "bar" else "circle",
                   punchline=_str(m.get("punchline"), 90), punch_at=_at(m.get("punch_at"), 0.74))
    elif kind == "chart":
        items = []
        for it in (m.get("items") or [])[:7]:
            v = _num((it or {}).get("value"), 0, 1e15)
            if isinstance(it, dict) and v is not None and _str(it.get("label")):
                items.append({"label": _str(it["label"], 30), "value": v, "color": it.get("color")})
        if len(items) < 2:
            raise MotionError("chart cần ít nhất 2 thanh")
        hl = m.get("highlight")
        out.update(items=items, unit=_str(m.get("unit"), 12),
                   highlight=int(hl) if isinstance(hl, (int, float)) and 0 <= int(hl) < len(items) else None)
    elif kind == "units":
        groups = []
        for g in (m.get("groups") or [])[:4]:
            c = _num((g or {}).get("count"), 0, 1e9)
            if isinstance(g, dict) and c and c >= 1:
                groups.append({"label": _str(g.get("label"), 24), "count": int(round(c)), "color": g.get("color")})
        if not groups:
            raise MotionError("units không có nhóm")
        tot = sum(g["count"] for g in groups)
        note = ""
        if tot > MAX_BALLS:   # quá nhiều bi → gộp, ghi rõ trên màn hình
            k = math.ceil(tot / MAX_BALLS)
            for g in groups:
                g["count"] = max(1, round(g["count"] / k))
            note = f"(mỗi bi gộp {k} đơn vị trên)"
        out.update(groups=groups, per=_str(m.get("per"), 50), note=note)
    elif kind == "map":
        pts = []
        for pt in (m.get("points") or [])[:6]:
            if not isinstance(pt, dict):
                continue
            la, lo = _num(pt.get("lat"), -85, 85), _num(pt.get("lon"), -180, 180)
            if la is not None and lo is not None and _str(pt.get("name")):
                pts.append({"name": _str(pt["name"], 28), "lat": la, "lon": lo})
        if len(pts) < 1:
            raise MotionError("map cần ít nhất 1 điểm có toạ độ")
        dft = _spread(len(pts), 0.05, 0.7)
        src = [pt for pt in (m.get("points") or []) if isinstance(pt, dict)]
        for i, pt in enumerate(pts):
            pt["at"] = _at(src[i].get("at") if i < len(src) else None, dft[i])
        out.update(points=pts, route=m.get("route") is not False and len(pts) > 1)
    elif kind == "flow":
        st_ = [x for x in (m.get("steps") or [])[:6] if isinstance(x, dict) and _str(x.get("label"))]
        if len(st_) < 2:
            raise MotionError("flow cần ít nhất 2 bước")
        dft = _spread(len(st_), 0.04, 0.68)
        out.update(steps=[{"label": _str(x["label"], 60), "at": _at(x.get("at"), d)} for x, d in zip(st_, dft)],
                   loop=bool(m.get("loop")))
        out["steps"].sort(key=lambda x: x["at"])
    elif kind == "versus":
        sides = []
        for k in ("left", "right"):
            v = m.get(k) if isinstance(m.get(k), dict) else {}
            items = [_str(x, 50) for x in (v.get("items") or [])[:4] if _str(x)]
            if not _str(v.get("title")) and not items:
                raise MotionError("versus thiếu một bên")
            sides.append({"title": _str(v.get("title"), 24), "items": items, "color": v.get("color")})
        out.update(left=sides[0], right=sides[1], verdict=_str(m.get("verdict"), 80))
    elif kind == "zoom":
        lv = []
        for x in (m.get("levels") or [])[:6]:
            if isinstance(x, dict) and _str(x.get("name")):
                lv.append({"name": _str(x["name"], 28), "size": _str(x.get("size"), 20), "color": x.get("color")})
        if len(lv) < 2:
            raise MotionError("zoom cần ít nhất 2 tầng")
        out.update(levels=lv, direction="out" if m.get("direction") == "out" else "in")
    elif kind == "counter":
        v = _num(m.get("value"))
        if v is None:
            raise MotionError("counter thiếu value")
        dec = m.get("decimals")
        dec = int(dec) if isinstance(dec, (int, float)) and 0 <= dec <= 3 else (0 if float(v).is_integer() else 1)
        out.update(value=v, start=_num(m.get("from"), default=0.0), unit=_str(m.get("unit"), 16),
                   prefix=_str(m.get("prefix"), 8), label=_str(m.get("label"), 90), decimals=dec)
    elif kind == "quote":
        txt = _str(m.get("text"), 200)
        if not txt:
            raise MotionError("quote thiếu text")
        out.update(text=txt, author=_str(m.get("author"), 50))
    elif kind == "particles":
        mode = m.get("mode") if m.get("mode") in ("random_walk", "diffusion", "brownian") else "random_walk"
        out.update(mode=mode, label=_str(m.get("label"), 90))
    elif kind == "morph":
        keys = []
        for k in (m.get("keys") or [])[:5]:
            if not isinstance(k, dict):
                continue
            shapes = [s for s in (_shape(s) for s in (k.get("shapes") or [])[:40]) if s]
            if shapes:
                keys.append({"at": _at(k.get("at"), 0.0), "shapes": shapes})
        if not keys:
            raise MotionError("morph không có hình")
        keys.sort(key=lambda k: k["at"])
        out["keys"] = keys
    return out


def _shape(s):
    if not isinstance(s, dict):
        return None
    t = s.get("type")
    c = lambda k, d=0: _num(s.get(k), -400, 2400, d)
    base = {"id": _str(s.get("id"), 20) or None, "type": t, "fill": s.get("fill"), "stroke": s.get("stroke"),
            "sw": _num(s.get("sw"), 0, 40, 0 if s.get("fill") else 6), "opacity": _num(s.get("opacity"), 0, 1, 1),
            "rot": _num(s.get("rot"), -720, 720, 0)}
    if t == "circle":
        base.update(cx=c("cx", 540), cy=c("cy", 900), r=_num(s.get("r"), 1, 1200, 60))
    elif t == "rect":
        base.update(x=c("x"), y=c("y"), w=_num(s.get("w"), 1, 2400, 100), h=_num(s.get("h"), 1, 2400, 100))
    elif t == "sector":
        base.update(cx=c("cx", 540), cy=c("cy", 900), r=_num(s.get("r"), 1, 1200, 60),
                    a0=_num(s.get("a0"), -1440, 1440, 0), a1=_num(s.get("a1"), -1440, 1440, 90))
    elif t == "poly":
        pts = []
        for p in (s.get("points") or [])[:200]:
            if isinstance(p, (list, tuple)) and len(p) >= 2:
                x, y = _num(p[0], -400, 2400), _num(p[1], -400, 2400)
                if x is not None and y is not None:
                    pts.append((x, y))
        if len(pts) < 2:
            return None
        base["points"] = pts
    elif t in ("line", "arrow"):
        base.update(x1=c("x1"), y1=c("y1"), x2=c("x2", 100), y2=c("y2", 100))
        if not base["stroke"]:
            base["stroke"] = base["fill"] or "trắng"
        base["sw"] = base["sw"] or 6
    elif t == "text":
        txt = _str(s.get("text"), 60)
        if not txt:
            return None
        base.update(x=c("x", 540), y=c("y", 900), text=txt, size=_num(s.get("size"), 20, 220, 72),
                    align="left" if s.get("align") == "left" else "center")
    else:
        return None
    return base


# ---------------- tiện ích vẽ ----------------

def clamp(x, lo=0.0, hi=1.0):
    return lo if x < lo else hi if x > hi else x


def ease_out(x):
    x = clamp(x)
    return 1 - (1 - x) ** 3


def ease_io(x):
    x = clamp(x)
    return 3 * x * x - 2 * x * x * x


def ease_back(x):
    x = clamp(x)
    c = 1.7
    return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2


def rgb(c, palette, default=(1, 1, 1)):
    if isinstance(c, (tuple, list)) and len(c) == 3:
        return tuple(v / 255 for v in c)
    s = str(c or "").strip()
    if s in palette:
        s = palette[s]
    m = re.match(r"^#?([0-9a-fA-F]{6})", s.split()[0] if s else "")
    if not m:
        return default
    h = m.group(1)
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def mix(a, b, k):
    return tuple(x + (y - x) * k for x, y in zip(a, b))


def fmt_num(v):
    """Số kiểu Việt: 1.392.700 · 3,5 · 0,02."""
    if v is None:
        return ""
    if abs(v) >= 100 or float(v).is_integer():
        return f"{round(v):,}".replace(",", ".")
    s = f"{v:.2f}".rstrip("0").rstrip(".") if abs(v) < 10 else f"{v:.1f}".rstrip("0").rstrip(".")
    return s.replace(".", ",")


class Canvas:
    """Một mặt vẽ cairo dùng lại mọi khung; to_pil() → ảnh RGBA trong suốt."""

    def __init__(self):
        self.surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
        self.ctx = cairo.Context(self.surf)

    def clear(self):
        c = self.ctx
        c.save()
        c.set_operator(cairo.OPERATOR_CLEAR)
        c.paint()
        c.restore()
        c.identity_matrix()
        c.new_path()

    def to_pil(self):
        self.surf.flush()
        return Image.frombuffer("RGBA", (W, H), bytes(self.surf.get_data()), "raw", "BGRa", 0, 1)


def font(ctx, size, bold=True):
    ctx.select_font_face(FONT, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
    ctx.set_font_size(size)


def tw(ctx, s):
    return ctx.text_extents(s)[4]   # x_advance


def wrap(ctx, text, maxw):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if tw(ctx, t) <= maxw or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def fit_lines(ctx, text, maxw, size, max_lines=2, min_size=34, bold=True):
    while True:
        font(ctx, size, bold)
        lines = wrap(ctx, text, maxw)
        if (len(lines) <= max_lines and all(tw(ctx, l) <= maxw for l in lines)) or size <= min_size:
            return size, lines
        size -= 4


def text_at(ctx, s, x, y, size, color, alpha=1.0, align="center", bold=True):
    """y = đường chân chữ."""
    font(ctx, size, bold)
    w = tw(ctx, s)
    xx = x - w / 2 if align == "center" else x - w if align == "right" else x
    ctx.set_source_rgba(*color, alpha)
    ctx.move_to(xx, y)
    ctx.show_text(s)
    ctx.new_path()
    return w


def circle(ctx, x, y, r, color, alpha=1.0):
    ctx.new_path()
    ctx.arc(x, y, max(0.5, r), 0, 2 * math.pi)
    ctx.set_source_rgba(*color, alpha)
    ctx.fill()


def rrect(ctx, x, y, w, h, r):
    r = max(0, min(r, w / 2, h / 2))
    ctx.new_path()
    ctx.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    ctx.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    ctx.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    ctx.arc(x + r, y + r, r, math.pi, 1.5 * math.pi)
    ctx.close_path()


# ---------------- cảnh ----------------

class MotionScene:
    """Cảnh đồ hoạ động: draw(frame PIL RGBA, t, t_end) giống lớp người que; events() cho hiệu ứng âm thanh."""

    ok = True

    BLUR_KINDS = ("kinetic", "morph", "zoom", "versus", "flow")   # không nhoè kiểu có số nhảy liên tục

    def __init__(self, st, data, t_speech, canvas=None, wt=None):
        self.st, self.d, self.T = st, data, max(0.5, t_speech)
        self.wt = wt or None   # mốc từng chữ của lời đọc (render/align.py)
        self.pal = st["palette"]
        self.cv = canvas or Canvas()
        self.acc = rgb("vàng", self.pal)
        self.white = rgb("trắng", self.pal)
        self.dim = rgb("xám", self.pal)
        self.x0, self.y0, self.x1, self.y1 = st["stage"]
        getattr(self, "_prep_" + data["kind"])()

    # ---- khung ----
    def render(self, t):
        self.cv.clear()
        ctx = self.cv.ctx
        ctx.save()   # không vẽ đè lên vùng tiêu đề / phụ đề
        ctx.rectangle(0, self.y0 - 40, W, self.y1 - self.y0 + 80)
        ctx.clip()
        getattr(self, "_draw_" + self.d["kind"])(ctx, t)
        ctx.restore()
        return self.cv.to_pil()

    def draw(self, frame, t, t_end):
        img = self.render(t)
        if self.d["kind"] in self.BLUR_KINDS and t > 0.04:   # nhoè chuyển động: trộn với 1/60 s trước
            img = Image.blend(self.render(t - 1 / 60), img, 0.6)
        frame.alpha_composite(img)

    def events(self):
        return list(self._ev)

    def col(self, c, i=0):
        order = ["xanh lơ", "vàng", "hồng", "xanh lá", "cam", "tím"]
        return rgb(c, self.pal, rgb(order[i % len(order)], self.pal))

    # ---- kinetic ----
    def _prep_kinetic(self):
        ctx = self.cv.ctx
        maxw = self.x1 - self.x0 - 40
        rows = []
        for ln in self.d["lines"]:
            size, lines = fit_lines(ctx, ln["text"], maxw, 132 if ln["emph"] else 96, 2, 48)
            rows.append({**ln, "size": size, "lines": lines, "h": size * 1.18 * len(lines)})
        gap = 36
        tot = sum(r["h"] for r in rows) + gap * (len(rows) - 1)
        avail = self.y1 - self.y0 - 60
        k = min(1.0, avail / max(1, tot))
        for r in rows:
            r["size"] *= k
            r["h"] *= k
        tot = sum(r["h"] for r in rows) + gap * k * (len(rows) - 1)
        y = (self.y0 + self.y1) / 2 - tot / 2
        for i, r in enumerate(rows):
            r["y"], y = y, y + r["h"] + gap * k
            r["t"] = r["at"] * self.T
            if self.wt:   # dòng chữ hiện đúng lúc giọng đọc tới chữ đó
                from render import align as AL
                hit = AL.find(self.wt, r["text"], after=rows[i - 1]["t"] if i else 0.0)
                if hit is not None:
                    r["t"] = max(0.0, hit - 0.08)
            r["rot"] = (-3.5 if i % 2 else 3.0)
        self.rows = rows
        self._ev = [(r["t"], "slam" if r["emph"] else "pop") for r in rows]

    def _draw_kinetic(self, ctx, t):
        cx = (self.x0 + self.x1) / 2
        shake = 0.0
        for r in self.rows:
            dt = t - r["t"]
            if 0 <= dt < 0.18:
                shake = max(shake, (1 - dt / 0.18) * (10 if r["emph"] else 5))
        for i, r in enumerate(self.rows):
            dt = t - r["t"]
            if dt < 0:
                continue
            k = ease_back(dt / 0.26)
            sc = 1.7 - 0.7 * k
            alpha = clamp(dt / 0.12)
            later = [x for x in self.rows[i + 1:] if t >= x["t"]]
            if later and not r["emph"]:
                alpha *= 0.42
            color = self.acc if r["emph"] else self.white
            ctx.save()
            ctx.translate(cx + shake * math.sin(t * 90), r["y"] + r["h"] / 2 + shake * math.cos(t * 77))
            ctx.rotate(math.radians(r["rot"] * (1 - k)))
            ctx.scale(sc, sc)
            lh = r["size"] * 1.18
            y = -r["h"] / 2 + r["size"] * 0.92
            if r["emph"]:   # dải màu nhấn quét sau câu chốt
                font(ctx, r["size"])
                wmax = max(tw(ctx, l) for l in r["lines"])
                p = ease_out((dt - 0.15) / 0.35)
                if p > 0:
                    ctx.set_source_rgba(*self.acc, 0.18)
                    ctx.rectangle(-wmax / 2 - 24, -r["h"] / 2 - 8, (wmax + 48) * p, r["h"] + 16)
                    ctx.fill()
            for ln in r["lines"]:
                text_at(ctx, ln, 0, y, r["size"], color, alpha)
                y += lh
            ctx.restore()

    # ---- timeline ----
    def _prep_timeline(self):
        ev = self.d["events"]
        self.gap = 330
        self.axis_x = self.x0 + 120
        for i, e in enumerate(ev):
            e["t"] = e["at"] * self.T
            e["wy"] = i * self.gap
            m = re.match(r"^-?\d{1,4}$", e["year"].strip())
            e["num"] = int(e["year"]) if m else None
        self._ev = [(e["t"], "ding") for e in ev]

    def _cam(self, t):
        """Camera trượt tới mốc mới trong 0,6 s, bắt đầu 0,45 s trước khi mốc hiện."""
        ev = self.d["events"]
        i = max([j for j, e in enumerate(ev) if t >= e["t"] - 0.45], default=0)
        if i == 0:
            return ev[0]["wy"]
        p = ease_io((t - (ev[i]["t"] - 0.45)) / 0.6)
        return ev[i - 1]["wy"] + (ev[i]["wy"] - ev[i - 1]["wy"]) * p

    def _draw_timeline(self, ctx, t):
        ev = self.d["events"]
        cy = (self.y0 + self.y1) / 2 - 40
        cam = self._cam(t)
        oy = cy - cam
        ax = self.axis_x
        maxw = self.x1 - ax - 110
        # trục: từ mốc đầu xuống tới mốc hiện tại, đoạn mới mọc dần
        shown = [e for e in ev if t >= e["t"] - 0.45]
        if shown:
            last = shown[-1]
            grow = ease_io((t - (last["t"] - 0.45)) / 0.45)
            prev_y = shown[-2]["wy"] if len(shown) > 1 else last["wy"] - 160
            end_y = prev_y + (last["wy"] - prev_y) * grow
            ctx.set_source_rgba(*self.dim, 0.7)
            ctx.set_line_width(6)
            ctx.set_line_cap(cairo.LINE_CAP_ROUND)
            ctx.move_to(ax, oy + ev[0]["wy"] - 160)
            ctx.line_to(ax, oy + end_y)
            ctx.stroke()
        for i, e in enumerate(ev):
            dt = t - e["t"]
            if dt < 0:
                continue
            y = oy + e["wy"]
            if y < self.y0 - 250 or y > self.y1 + 250:
                continue
            cur = i == len([x for x in ev if t >= x["t"]]) - 1
            a = 1.0 if cur else 0.45
            pop = ease_back(dt / 0.3)
            circle(ctx, ax, y, 34 * pop, self.acc if cur else self.dim, 0.25 * a)
            circle(ctx, ax, y, 20 * pop, self.acc if cur else self.dim, a)
            # năm: đếm lên từ mốc trước (nếu đều là số)
            year = e["year"]
            if e["num"] is not None and i > 0 and ev[i - 1].get("num") is not None and dt < 0.6:
                p = ease_out(dt / 0.6)
                year = str(round(ev[i - 1]["num"] + (e["num"] - ev[i - 1]["num"]) * p))
            al = clamp(dt / 0.25) * a
            text_at(ctx, year, ax + 70, y + 14, 108 if cur else 80, self.acc if cur else self.white, al, "left")
            size, lines = fit_lines(ctx, e["label"], maxw, 54 if cur else 44, 3, 32)
            yy = y + 14 + size * 1.35
            for ln in lines:
                text_at(ctx, ln, ax + 72, yy, size, self.white, al, "left", bold=cur)
                yy += size * 1.2

    # ---- scale ----
    def _prep_scale(self):
        items = self.d["items"]
        n = len(items)
        dft = _spread(n, 0.04, 0.62)
        for i, it in enumerate(items):
            it["t"] = dft[i] * self.T
            it["c"] = self.col(it.get("color"), i)
        self.punch_t = self.d["punch_at"] * self.T
        self._ev = [(it["t"], "whoosh") for it in items]
        if self.d.get("punchline"):
            self._ev.append((self.punch_t, "ding"))

    def _zoom_for(self, k):
        """Độ phóng (px trên 1 đơn vị) khi vật 0..k đang hiện."""
        items = self.d["items"]
        vis = items[:k + 1]
        avail_w, avail_h = self.x1 - self.x0 - 80, (self.y1 - self.y0) * 0.62
        if self.d["shape"] == "bar":
            return avail_h / vis[-1]["value"]
        wsum = sum(it["value"] for it in vis) * 1.12
        return min(avail_w / wsum, avail_h / vis[-1]["value"])

    def _draw_scale(self, ctx, t):
        items = self.d["items"]
        # camera lùi TRƯỚC (0,7 s trước khi vật mới bật ra) để vật mới không hiện to tràn khung
        lead = 0.7
        idx = max([i for i, it in enumerate(items) if t >= it["t"] - (lead if i else 0)], default=-1)
        if idx < 0:
            return
        z1 = self._zoom_for(idx)
        z0 = self._zoom_for(max(0, idx - 1))
        p = ease_io((t - (items[idx]["t"] - lead)) / lead) if idx else 1.0
        z = math.exp(math.log(z0) + (math.log(z1) - math.log(z0)) * p)   # lùi camera theo thang log
        base = self.y0 + (self.y1 - self.y0) * 0.70
        unit = self.d["unit"]
        if self.d["shape"] == "bar":
            n = idx + 1
            bw = min(150, (self.x1 - self.x0 - 60) / max(1, len(items)) - 30)
            x = (self.x0 + self.x1) / 2 - (n * (bw + 30) - 30) / 2
            for i, it in enumerate(items[:n]):
                h = max(3.0, it["value"] * z)
                grow = ease_out((t - it["t"]) / 0.5)
                ctx.set_source_rgba(*it["c"], 1)
                rrect(ctx, x, base - h * grow, bw, h * grow, 10)
                ctx.fill()
                lab_y = min(base - h * grow - 24, base - 30)
                text_at(ctx, fmt_num(it["value"]) + (" " + unit if unit else ""), x + bw / 2, lab_y, 38, self.white,
                        clamp((t - it["t"]) / 0.3))
                size, lines = fit_lines(ctx, it["name"], bw + 26, 36, 2, 24)
                yy = base + 50
                for ln in lines:
                    text_at(ctx, ln, x + bw / 2, yy, size, self.white, clamp((t - it["t"]) / 0.3), bold=False)
                    yy += size * 1.15
                x += bw + 30
        else:
            # vật xếp từ trái sang phải trên cùng đường đáy, cách nhau 12% đường kính
            vis = items[:idx + 1]
            total = sum(it["value"] for it in vis) * z + sum(0.12 * it["value"] * z for it in vis[1:])
            x = (self.x0 + self.x1) / 2 - total / 2
            placed = []
            for i, it in enumerate(vis):
                d = it["value"] * z
                if i:
                    x += 0.12 * d
                if t >= it["t"]:   # (chưa tới lúc thì chỉ chừa chỗ)
                    pop = ease_back((t - it["t"]) / 0.45) if i == idx else 1.0
                    placed.append((it, x + d / 2, base - d / 2, max(4.0, d / 2 * pop)))
                x += d
            small_ly = None
            labels = []
            for it, cx, cy, rr in reversed(placed):   # nhãn vật nhỏ: từ phải sang trái, mỗi nhãn cao dần
                if rr < 120:
                    ly = cy - rr - 60
                    if small_ly is not None:
                        ly = min(ly, small_ly - 108)
                    small_ly = ly
                    labels.append((it, cx, cy, rr, ly))
            for it, cx, cy, rr in placed:
                circle(ctx, cx, cy, rr, it["c"], 1)
                if rr > 14:   # điểm sáng
                    circle(ctx, cx - rr * 0.35, cy - rr * 0.35, rr * 0.22, (1, 1, 1), 0.22)
                if rr >= 120:
                    al = clamp((t - it["t"]) / 0.3)
                    lab = fmt_num(it["value"]) + (" " + unit if unit else "")
                    size, lines = fit_lines(ctx, it["name"], rr * 1.6, 48, 2, 26)
                    yy = cy - (len(lines) - 1) * size * 0.6
                    for ln in lines:
                        text_at(ctx, ln, cx, yy, size, (0.07, 0.08, 0.11), al)
                        yy += size * 1.15
                    text_at(ctx, lab, cx, yy + 6, max(26, size * 0.72), (0.07, 0.08, 0.11), al, bold=False)
            for it, cx, cy, rr, ly in labels:
                al = clamp((t - it["t"]) / 0.3)
                lab = fmt_num(it["value"]) + (" " + unit if unit else "")
                ctx.set_source_rgba(*self.white, 0.6 * al)
                ctx.set_line_width(2)
                ctx.move_to(cx, cy - rr - 6)
                ctx.line_to(cx, ly + 12)
                ctx.stroke()
                w1 = text_at(ctx, it["name"], cx, ly - 30, 38, self.white, 0)   # đo
                tx = min(max(cx, self.x0 + w1 / 2), self.x1 - w1 / 2)          # không tràn mép
                text_at(ctx, it["name"], tx, ly - 30, 38, self.white, al)
                text_at(ctx, lab, tx, ly + 4, 30, self.dim, al, bold=False)
        if self.d.get("punchline") and t >= self.punch_t:
            dt = t - self.punch_t
            size, lines = fit_lines(ctx, self.d["punchline"], self.x1 - self.x0 - 40, 70, 2, 40)
            sc = 1.25 - 0.25 * ease_back(dt / 0.35)
            yy = self.y1 - 40 - (len(lines) - 1) * size * 1.15
            ctx.save()
            ctx.translate((self.x0 + self.x1) / 2, yy)
            ctx.scale(sc, sc)
            for j, ln in enumerate(lines):
                text_at(ctx, ln, 0, j * size * 1.15, size, self.acc, clamp(dt / 0.2))
            ctx.restore()

    # ---- chart ----
    def _prep_chart(self):
        items = self.d["items"]
        dft = _spread(len(items), 0.04, 0.55)
        hl = self.d.get("highlight")
        for i, it in enumerate(items):
            it["t"] = dft[i] * self.T
            it["c"] = self.acc if hl == i else (rgb(it["color"], self.pal, None) if it.get("color") else None) or rgb("#5b7bb0", {})
        self.vmax = max(it["value"] for it in items) or 1
        self._ev = [(it["t"], "tick") for it in items]
        if hl is not None:
            self._ev.append((items[hl]["t"] + 0.6, "ding"))

    def _draw_chart(self, ctx, t):
        items = self.d["items"]
        n = len(items)
        row = min(170, (self.y1 - self.y0 - 40) / n)
        y = (self.y0 + self.y1) / 2 - row * n / 2
        x0, maxw = self.x0 + 20, self.x1 - self.x0 - 200
        hl = self.d.get("highlight")
        for i, it in enumerate(items):
            dt = t - it["t"]
            if dt < 0:
                y += row
                continue
            al = clamp(dt / 0.25)
            dimmed = hl is not None and i != hl and t >= items[hl]["t"] + 0.6
            a = al * (0.55 if dimmed else 1.0)
            text_at(ctx, it["label"], x0, y + row * 0.36, min(48, row * 0.3), self.white, a, "left")
            p = ease_out(dt / 0.8)
            bw = max(6.0, maxw * it["value"] / self.vmax * p)
            bh = row * 0.34
            ctx.set_source_rgba(*it["c"], a)
            rrect(ctx, x0, y + row * 0.45, bw, bh, bh / 2)
            ctx.fill()
            unit = self.d["unit"]
            val = fmt_num(it["value"] * p if p < 1 else it["value"]) + (unit if unit in ("%", "°C", "°") else (" " + unit if unit else ""))
            text_at(ctx, val, x0 + bw + 18, y + row * 0.45 + bh * 0.78, min(46, row * 0.3), self.white, a, "left")
            y += row

    # ---- units (bi) ----
    def _prep_units(self):
        groups = self.d["groups"]
        g = len(groups)
        colw = (self.x1 - self.x0 - 40 - 30 * (g - 1)) / g
        self.base = self.y1 - 150
        top = self.y0 + 110
        maxc = max(gr["count"] for gr in groups)
        r = 34.0
        while r > 4:
            per_row = max(1, int((colw - r) // (2 * r)))
            rows = math.ceil(maxc / per_row)
            if r + (rows - 1) * 2 * r * 0.866 + r <= self.base - top:
                break
            r -= 1
        self.r = r
        per_row = max(1, int((colw - r) // (2 * r)))
        dft = _spread(g, 0.03, 0.42)
        self.balls, ev = [], []
        span_all = 0.45 * self.T
        for gi, gr in enumerate(groups):
            gx = self.x0 + 20 + gi * (colw + 30)
            gr["x"], gr["w"], gr["c"] = gx, colw, self.col(gr.get("color"), gi + 1)
            t0 = dft[gi] * self.T
            span = min(span_all, max(0.6, 0.12 * self.T + 0.004 * gr["count"]))
            gr["t0"], gr["t1"] = t0, t0 + span + 0.5
            used = per_row * 2 * r
            off = gx + (colw - used) / 2 + r
            for k in range(gr["count"]):
                row, cix = divmod(k, per_row)
                fx = off + cix * 2 * r + (r if row % 2 else 0)
                if fx > gx + colw - r:
                    fx -= 2 * r
                fy = self.base - r - row * 2 * r * 0.866
                rel = t0 + span * (k / max(1, gr["count"] - 1)) ** 0.85
                fall = math.sqrt(max(0.0, 2 * (fy - (self.y0 - 40)) / 6000.0))
                land = rel + fall
                self.balls.append((rel, fall, fx, fy, gr["c"], gi))
                ev.append(land)
        ev.sort()
        step = max(1, len(ev) // 36)   # tiếng lách cách: tối đa ~36 tiếng
        self._ev = [(x, "clink") for x in ev[::step]]

    def _draw_units(self, ctx, t):
        groups = self.d["groups"]
        r = self.r
        for gr in groups:   # khay chứa
            if t < gr["t0"]:
                continue
            a = clamp((t - gr["t0"]) / 0.3)
            ctx.set_source_rgba(*self.dim, 0.7 * a)
            ctx.set_line_width(4)
            ctx.move_to(gr["x"], self.base - 60)
            ctx.line_to(gr["x"], self.base + 6)
            ctx.line_to(gr["x"] + gr["w"], self.base + 6)
            ctx.line_to(gr["x"] + gr["w"], self.base - 60)
            ctx.stroke()
        landed = [0] * len(groups)
        for rel, fall, fx, fy, c, gi in self.balls:
            dt = t - rel
            if dt < 0:
                continue
            if dt < fall:
                y = (self.y0 - 40) + 0.5 * 6000 * dt * dt
            else:
                b = dt - fall
                y = fy - abs(math.sin(b * 22)) * 0.6 * r * math.exp(-b * 9)
                landed[gi] += 1
            circle(ctx, fx, y, r * 0.94, c)
            if r > 7:
                circle(ctx, fx - r * 0.3, y - r * 0.3, r * 0.28, (1, 1, 1), 0.3)
        for gi, gr in enumerate(groups):
            if t < gr["t0"]:
                continue
            a = clamp((t - gr["t0"]) / 0.3)
            cx = gr["x"] + gr["w"] / 2
            text_at(ctx, fmt_num(landed[gi]), cx, self.base + 78, 58, gr["c"], a)
            size, lines = fit_lines(ctx, gr["label"], gr["w"], 40, 1, 24)
            text_at(ctx, lines[0], cx, self.base + 128, size, self.white, a)
        if self.d.get("per"):
            a = clamp(t / 0.4)
            text_at(ctx, self.d["per"], (self.x0 + self.x1) / 2, self.y0 + 40, 44, self.acc, a)
            if self.d.get("note"):
                text_at(ctx, self.d["note"], (self.x0 + self.x1) / 2, self.y0 + 86, 30, self.dim, a, bold=False)

    # ---- morph ----
    def _prep_morph(self):
        keys = self.d["keys"]
        for i, k in enumerate(keys):
            k["t"] = k["at"] * self.T
            nxt = keys[i + 1]["at"] * self.T if i + 1 < len(keys) else self.T + 1
            k["dur"] = clamp(0.8, 0.25, max(0.25, (nxt - k["t"]) * 0.8))
        self._ev = [(keys[0]["t"], "pop")] + [(k["t"], "whoosh") for k in keys[1:]]

    def _draw_morph(self, ctx, t):
        keys = self.d["keys"]
        if t < keys[0]["t"]:
            return
        i = max(j for j, k in enumerate(keys) if t >= k["t"])
        cur = keys[i]
        p = ease_io((t - cur["t"]) / cur["dur"])
        if i == 0:   # khung đầu: các hình bật ra
            pop = ease_back((t - cur["t"]) / 0.4)
            for s in cur["shapes"]:
                self._shape(ctx, s, alpha=clamp((t - cur["t"]) / 0.2), scale=0.6 + 0.4 * pop)
            return
        prev = keys[i - 1]
        pmap = {s["id"]: s for s in prev["shapes"] if s["id"]}
        cids = {s["id"] for s in cur["shapes"] if s["id"]}
        for s in prev["shapes"]:   # hình mất ở khung mới → mờ dần
            if not s["id"] or s["id"] not in cids:
                if p < 1:
                    self._shape(ctx, s, alpha=1 - p)
        for s in cur["shapes"]:
            a = pmap.get(s["id"]) if s["id"] else None
            if a is None:
                self._shape(ctx, s, alpha=p, scale=0.7 + 0.3 * p)
            elif p >= 1:
                self._shape(ctx, s)
            else:
                self._tween(ctx, a, s, p)

    def _paint(self, ctx, s, alpha):
        fill = rgb(s["fill"], self.pal, None) if s.get("fill") else None
        stroke = rgb(s["stroke"], self.pal, None) if s.get("stroke") else None
        if fill is None and stroke is None:
            fill = self.white
        op = s.get("opacity", 1) * alpha
        if fill is not None:
            ctx.set_source_rgba(*fill, op)
            ctx.fill_preserve() if stroke is not None and s.get("sw") else ctx.fill()
        if stroke is not None and s.get("sw"):
            ctx.set_source_rgba(*stroke, op)
            ctx.set_line_width(s["sw"])
            ctx.set_line_join(cairo.LINE_JOIN_ROUND)
            ctx.set_line_cap(cairo.LINE_CAP_ROUND)
            ctx.stroke()
        ctx.new_path()

    def _center(self, s):
        t = s["type"]
        if t in ("circle", "sector"):
            return s["cx"], s["cy"]
        if t == "rect":
            return s["x"] + s["w"] / 2, s["y"] + s["h"] / 2
        if t in ("line", "arrow"):
            return (s["x1"] + s["x2"]) / 2, (s["y1"] + s["y2"]) / 2
        if t == "text":
            return s["x"], s["y"]
        xs, ys = zip(*s["points"])
        return sum(xs) / len(xs), sum(ys) / len(ys)

    def _shape(self, ctx, s, alpha=1.0, scale=1.0):
        if alpha <= 0.003:
            return
        cx, cy = self._center(s)
        ctx.save()
        ctx.translate(cx, cy)
        if s.get("rot"):
            ctx.rotate(math.radians(s["rot"]))
        if scale != 1:
            ctx.scale(scale, scale)
        ctx.translate(-cx, -cy)
        t = s["type"]
        if t == "text":
            al = s.get("align", "center")
            col = rgb(s.get("fill"), self.pal, self.white)
            text_at(ctx, s["text"], s["x"], s["y"], s["size"], col, s.get("opacity", 1) * alpha, al)
        elif t in ("line", "arrow"):
            col = rgb(s.get("stroke") or s.get("fill"), self.pal, self.white)
            ctx.set_source_rgba(*col, s.get("opacity", 1) * alpha)
            ctx.set_line_width(s["sw"] or 6)
            ctx.set_line_cap(cairo.LINE_CAP_ROUND)
            ctx.move_to(s["x1"], s["y1"])
            ctx.line_to(s["x2"], s["y2"])
            ctx.stroke()
            if t == "arrow":
                ang = math.atan2(s["y2"] - s["y1"], s["x2"] - s["x1"])
                L = 16 + 2.4 * (s["sw"] or 6)
                ctx.move_to(s["x2"], s["y2"])
                ctx.line_to(s["x2"] - L * math.cos(ang - 0.45), s["y2"] - L * math.sin(ang - 0.45))
                ctx.line_to(s["x2"] - L * math.cos(ang + 0.45), s["y2"] - L * math.sin(ang + 0.45))
                ctx.close_path()
                ctx.fill()
        else:
            self._path(ctx, to_poly(s) if t in ("poly", "sector") else None, s)
            self._paint(ctx, s, alpha)
        ctx.restore()

    def _path(self, ctx, pts, s):
        ctx.new_path()
        t = s["type"]
        if pts is None and t == "circle":
            ctx.arc(s["cx"], s["cy"], s["r"], 0, 2 * math.pi)
            return
        if pts is None and t == "rect":
            ctx.rectangle(s["x"], s["y"], s["w"], s["h"])
            return
        pts = pts or to_poly(s)
        ctx.move_to(*pts[0])
        for p in pts[1:]:
            ctx.line_to(*p)
        if s["type"] != "poly" or len(pts) > 2:
            ctx.close_path()

    def _tween(self, ctx, a, b, p):
        lerp = lambda x, y: x + (y - x) * p
        col = lambda k: (mix(rgb(a.get(k), self.pal, self.white), rgb(b.get(k), self.pal, self.white), p)
                         if (a.get(k) or b.get(k)) else None)
        common = {"fill": col("fill"), "stroke": col("stroke"), "sw": lerp(a.get("sw") or 0, b.get("sw") or 0),
                  "opacity": lerp(a.get("opacity", 1), b.get("opacity", 1)), "rot": lerp(a.get("rot", 0), b.get("rot", 0))}
        ta, tb = a["type"], b["type"]
        if ta == tb == "text":
            s = dict(b, x=lerp(a["x"], b["x"]), y=lerp(a["y"], b["y"]), size=lerp(a["size"], b["size"]), **{
                k: v for k, v in common.items() if k in ("fill", "opacity", "rot")})
            if a["text"] != b["text"]:
                self._shape(ctx, dict(s, text=a["text"]), alpha=1 - p)
                self._shape(ctx, s, alpha=p)
            else:
                self._shape(ctx, s)
            return
        if ta in ("text", "line", "arrow") or tb in ("text", "line", "arrow"):
            if ta == tb:   # line↔line, arrow↔arrow
                s = dict(b, **{k: lerp(a[k], b[k]) for k in ("x1", "y1", "x2", "y2")})
                s.update(stroke=common["stroke"] or common["fill"], sw=common["sw"] or 6, opacity=common["opacity"])
                self._shape(ctx, s)
            else:
                self._shape(ctx, a, alpha=1 - p)
                self._shape(ctx, b, alpha=p)
            return
        if ta == tb == "circle":
            s = dict(b, cx=lerp(a["cx"], b["cx"]), cy=lerp(a["cy"], b["cy"]), r=lerp(a["r"], b["r"]))
        elif ta == tb == "rect":
            s = dict(b, **{k: lerp(a[k], b[k]) for k in ("x", "y", "w", "h")})
        else:   # khác loại (hoặc poly/sector): nội suy đa giác cùng số điểm
            pa, pb = align(to_poly(a), to_poly(b))
            s = dict(b, type="poly", points=[(lerp(x0, x1), lerp(y0, y1)) for (x0, y0), (x1, y1) in zip(pa, pb)])
        rgbfix = {k: (tuple(int(v * 255) for v in common[k]) if common[k] else None) for k in ("fill", "stroke")}
        s.update(sw=common["sw"], opacity=common["opacity"], rot=common["rot"], **rgbfix)
        self._shape(ctx, s)


    # ---- map (bản đồ lộ trình, toạ độ thật) ----
    def _prep_map(self):
        pts = self.d["points"]
        lat0 = sum(p["lat"] for p in pts) / len(pts)
        self.kx = math.cos(math.radians(lat0))
        xs = [p["lon"] * self.kx for p in pts]
        ys = [p["lat"] for p in pts]
        span = max(max(xs) - min(xs), (max(ys) - min(ys)), 5.0)
        cxw, cyw = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
        aw, ah = self.x1 - self.x0, self.y1 - self.y0 - 120
        self.zs = min(aw, ah) / (span * 1.6)
        self.mcx, self.mcy = (self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2 - 40
        self.cxw, self.cyw = cxw, cyw
        for p in pts:
            p["t"] = p["at"] * self.T
            p["xy"] = self._proj(p["lat"], p["lon"])
        self.legs = []
        tot = 0.0
        for a, b in zip(pts, pts[1:]):
            km = haversine(a["lat"], a["lon"], b["lat"], b["lon"])
            tot += km
            self.legs.append(km)
        self.total_km = tot
        self.base = self._basemap()
        self._ev = [(p["t"], "pop") for p in pts] + [(p["t"] - 0.8, "whoosh") for p in pts[1:]]

    def _proj(self, lat, lon):
        return (self.mcx + (lon * self.kx - self.cxw) * self.zs, self.mcy - (lat - self.cyw) * self.zs)

    def _basemap(self):
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
        c = cairo.Context(surf)
        c.rectangle(self.x0 - 20, self.y0 - 40, self.x1 - self.x0 + 40, self.y1 - self.y0 + 80)
        c.clip()
        c.set_source_rgba(0.10, 0.16, 0.26, 1)   # biển
        c.paint()
        # lưới kinh vĩ 5°/10°
        step = 10 if self.zs < 25 else 5 if self.zs < 90 else 1
        c.set_source_rgba(1, 1, 1, 0.06)
        c.set_line_width(2)
        for lon in range(-180, 181, step):
            x, _ = self._proj(0, lon)
            c.move_to(x, 0)
            c.line_to(x, H)
        for lat in range(-80, 81, step):
            _, y = self._proj(lat, 0)
            c.move_to(0, y)
            c.line_to(W, y)
        c.stroke()
        lo0 = (self.cxw - (W / 2 + 200) / self.zs) / self.kx
        lo1 = (self.cxw + (W / 2 + 200) / self.zs) / self.kx
        la0, la1 = self.cyw - (H / 2) / self.zs, self.cyw + (H / 2) / self.zs
        for poly in land_polys():
            xs = [p[0] for p in poly]
            ys = [p[1] for p in poly]
            if max(xs) < lo0 or min(xs) > lo1 or max(ys) < la0 or min(ys) > la1:
                continue
            c.new_path()
            x, y = self._proj(poly[0][1], poly[0][0])
            c.move_to(x, y)
            for lo, la in poly[1:]:
                c.line_to(*self._proj(la, lo))
            c.close_path()
            c.set_source_rgba(0.20, 0.27, 0.36, 1)
            c.fill_preserve()
            c.set_source_rgba(0.45, 0.58, 0.72, 0.8)
            c.set_line_width(2)
            c.stroke()
        surf.flush()
        return surf

    def _draw_map(self, ctx, t):
        ctx.set_source_surface(self.base, 0, 0)
        ctx.paint()
        pts = self.d["points"]
        acc = self.acc
        done_km = 0.0
        for i, (a, b) in enumerate(zip(pts, pts[1:])):
            if not self.d["route"]:
                break
            t0, t1 = b["t"] - 0.8, b["t"]
            if t < t0:
                break
            p = ease_io((t - t0) / (t1 - t0))
            (x0, y0), (x1, y1) = a["xy"], b["xy"]
            mx, my = (x0 + x1) / 2, (y0 + y1) / 2
            dx, dy = x1 - x0, y1 - y0
            cxp, cyp = mx - dy * 0.18, my + dx * 0.18   # cung cong nhẹ
            n = 40
            pts_c = [((1 - u) ** 2 * x0 + 2 * (1 - u) * u * cxp + u * u * x1,
                      (1 - u) ** 2 * y0 + 2 * (1 - u) * u * cyp + u * u * y1) for u in [k / n * p for k in range(n + 1)]]
            ctx.set_source_rgba(*acc, 0.95)
            ctx.set_line_width(7)
            ctx.set_dash([18, 12])
            ctx.move_to(*pts_c[0])
            for q in pts_c[1:]:
                ctx.line_to(*q)
            ctx.stroke()
            ctx.set_dash([])
            if p < 1:
                circle(ctx, *pts_c[-1], 12, (1, 1, 1))
            done_km += self.legs[i] * p
        for i, pt in enumerate(pts):
            dt = t - pt["t"]
            if dt < 0:
                continue
            x, y = pt["xy"]
            k = ease_back(dt / 0.35)
            circle(ctx, x, y, 30 * k, acc, 0.25)
            circle(ctx, x, y, 14 * k, acc)
            circle(ctx, x, y, 6 * k, (1, 1, 1))
            al = clamp(dt / 0.25)
            size, lines = fit_lines(ctx, pt["name"], 420, 46, 1, 28)
            tx = min(max(x, self.x0 + tw(ctx, lines[0]) / 2 + 10), self.x1 - tw(ctx, lines[0]) / 2 - 10)
            ty = y - 40 if y > self.y0 + 120 else y + 70
            font(ctx, size)
            wbox = tw(ctx, lines[0]) + 28
            ctx.set_source_rgba(0.06, 0.07, 0.10, 0.75 * al)
            rrect(ctx, tx - wbox / 2, ty - size * 0.95, wbox, size * 1.3, 10)
            ctx.fill()
            text_at(ctx, lines[0], tx, ty, size, self.white, al)
        if self.d["route"] and done_km > 0:
            lab = "≈ " + fmt_num(round(done_km)) + " km"
            text_at(ctx, lab, (self.x0 + self.x1) / 2, self.y1 - 20, 76, acc, 1.0)

    # ---- flow (sơ đồ quy trình) ----
    def _prep_flow(self):
        steps = self.d["steps"]
        n = len(steps)
        self.bw = 720
        gap = 74
        self.bh = min(150, (self.y1 - self.y0 - 60 - gap * (n - 1)) / n)
        tot = n * self.bh + (n - 1) * gap
        y = (self.y0 + self.y1) / 2 - tot / 2
        self.bx = (self.x0 + self.x1) / 2 - self.bw / 2 + (20 if self.d["loop"] else 0)
        for st_ in steps:
            st_["t"] = st_["at"] * self.T
            st_["y"] = y
            y += self.bh + gap
        self.loop_t = max(steps[-1]["t"] + 0.9, 0.82 * self.T)
        self._ev = [(x["t"], "pop") for x in steps] + ([(self.loop_t, "whoosh")] if self.d["loop"] else [])

    def _draw_flow(self, ctx, t):
        steps = self.d["steps"]
        cur = max([i for i, x in enumerate(steps) if t >= x["t"]], default=-1)
        cx = self.bx + self.bw / 2
        for i, s_ in enumerate(steps):
            dt = t - s_["t"]
            if i and t >= s_["t"] - 0.45:   # mũi tên mọc từ ô trước
                p = ease_io((t - (s_["t"] - 0.45)) / 0.45)
                ya = steps[i - 1]["y"] + self.bh + 8
                yb = s_["y"] - 10
                ye = ya + (yb - ya) * p
                ctx.set_source_rgba(*self.dim, 0.9)
                ctx.set_line_width(6)
                ctx.move_to(cx, ya)
                ctx.line_to(cx, ye)
                ctx.stroke()
                if p > 0.95:
                    ctx.move_to(cx, yb + 6)
                    ctx.line_to(cx - 16, yb - 16)
                    ctx.line_to(cx + 16, yb - 16)
                    ctx.close_path()
                    ctx.fill()
                if p < 1:
                    circle(ctx, cx, ye, 11, self.acc)
            if dt < 0:
                continue
            k = ease_back(dt / 0.35)
            on = i == cur
            ctx.save()
            ctx.translate(cx, s_["y"] + self.bh / 2)
            ctx.scale(0.8 + 0.2 * k, 0.8 + 0.2 * k)
            ctx.set_source_rgba(*(self.acc if on else (0.16, 0.19, 0.26)), 1 if on else 0.95)
            rrect(ctx, -self.bw / 2, -self.bh / 2, self.bw, self.bh, 22)
            ctx.fill()
            tc = (0.07, 0.08, 0.11) if on else self.white
            circle(ctx, -self.bw / 2 + 62, 0, 34, (0.07, 0.08, 0.11) if on else self.col(None, i))
            text_at(ctx, str(i + 1), -self.bw / 2 + 62, 15, 42, self.acc if on else (0.07, 0.08, 0.11))
            size, lines = fit_lines(ctx, s_["label"], self.bw - 160, 50, 2, 30)
            yy = -(len(lines) - 1) * size * 0.6 + size * 0.35
            for ln in lines:
                text_at(ctx, ln, -self.bw / 2 + 120, yy, size, tc, clamp(dt / 0.2), "left")
                yy += size * 1.15
            ctx.restore()
        if self.d["loop"] and t >= self.loop_t:   # mũi tên vòng về bước đầu
            p = ease_io((t - self.loop_t) / 0.7)
            xr = self.bx + self.bw + 50
            ya, yb = steps[-1]["y"] + self.bh / 2, steps[0]["y"] + self.bh / 2
            ctx.set_source_rgba(*self.acc, 0.9)
            ctx.set_line_width(6)
            ctx.move_to(self.bx + self.bw + 6, ya)
            pts_ = [(self.bx + self.bw + 6, ya), (xr, ya), (xr, yb), (self.bx + self.bw + 6, yb)]
            seg = [math.dist(pts_[j], pts_[j + 1]) for j in range(3)]
            L = sum(seg) * p
            for j in range(3):
                if L <= 0:
                    break
                f = min(1.0, L / seg[j])
                ctx.line_to(pts_[j][0] + (pts_[j + 1][0] - pts_[j][0]) * f, pts_[j][1] + (pts_[j + 1][1] - pts_[j][1]) * f)
                L -= seg[j]
            ctx.stroke()

    # ---- versus (so sánh 2 bên) ----
    def _prep_versus(self):
        L, R = self.d["left"], self.d["right"]
        L["c"] = rgb(L.get("color"), self.pal, rgb("hồng", self.pal))
        R["c"] = rgb(R.get("color"), self.pal, rgb("xanh lá", self.pal))
        order = []
        for i in range(max(len(L["items"]), len(R["items"]))):
            if i < len(L["items"]):
                order.append(("L", i))
            if i < len(R["items"]):
                order.append(("R", i))
        dft = _spread(len(order), 0.15, 0.68) if order else []
        self.items_t = {o: d * self.T for o, d in zip(order, dft)}
        self.verdict_t = 0.78 * self.T
        self._ev = [(0.05, "slam")] + [(v, "pop") for v in self.items_t.values()] + \
            ([(self.verdict_t, "ding")] if self.d.get("verdict") else [])

    def _draw_versus(self, ctx, t):
        L, R = self.d["left"], self.d["right"]
        gap = 40
        cw = (self.x1 - self.x0 - gap) / 2
        top = self.y0 + 30
        for side, X, sd in (("L", self.x0, L), ("R", self.x0 + cw + gap, R)):
            k = ease_out(t / 0.4)
            dx = (-80 if side == "L" else 80) * (1 - k)
            ctx.set_source_rgba(*sd["c"], clamp(t / 0.3))
            rrect(ctx, X + dx, top, cw, 120, 20)
            ctx.fill()
            size, lines = fit_lines(ctx, sd["title"] or "", cw - 40, 54, 1, 30)
            if lines:
                text_at(ctx, lines[0], X + dx + cw / 2, top + 80, size, (0.07, 0.08, 0.11), clamp(t / 0.3))
            y = top + 160
            for i, it in enumerate(sd["items"]):
                tt = self.items_t.get((side, i), 0)
                dt = t - tt
                isz, ilines = fit_lines(ctx, it, cw - 60, 48, 3, 28)
                hgt = len(ilines) * isz * 1.2 + 40
                if dt >= 0:
                    kk = ease_back(dt / 0.35)
                    ctx.save()
                    ctx.translate(X + cw / 2, y + hgt / 2)
                    ctx.scale(0.7 + 0.3 * kk, 0.7 + 0.3 * kk)
                    ctx.set_source_rgba(*sd["c"], 0.16)
                    rrect(ctx, -cw / 2, -hgt / 2, cw, hgt, 16)
                    ctx.fill()
                    ctx.set_source_rgba(*sd["c"], 0.9)
                    ctx.set_line_width(3)
                    rrect(ctx, -cw / 2, -hgt / 2, cw, hgt, 16)
                    ctx.stroke()
                    yy = -hgt / 2 + 20 + isz * 0.95
                    for ln in ilines:
                        text_at(ctx, ln, 0, yy, isz, self.white, clamp(dt / 0.2))
                        yy += isz * 1.2
                    ctx.restore()
                y += hgt + 24
        # huy hiệu VS
        k = ease_back((t - 0.1) / 0.4)
        if k > 0:
            cx = self.x0 + cw + gap / 2
            circle(ctx, cx, top + 60, 52 * k, (0.07, 0.08, 0.11))
            circle(ctx, cx, top + 60, 46 * k, self.acc)
            text_at(ctx, "VS", cx, top + 76, 44 * k, (0.07, 0.08, 0.11))
        if self.d.get("verdict") and t >= self.verdict_t:
            dt = t - self.verdict_t
            size, lines = fit_lines(ctx, self.d["verdict"], self.x1 - self.x0 - 80, 56, 2, 32)
            hgt = len(lines) * size * 1.2 + 44
            yb = self.y1 - hgt
            ctx.set_source_rgba(*self.acc, clamp(dt / 0.25))
            rrect(ctx, self.x0, yb, (self.x1 - self.x0) * ease_out(dt / 0.35), hgt, 18)
            ctx.fill()
            yy = yb + 22 + size * 0.95
            for ln in lines:
                text_at(ctx, ln, (self.x0 + self.x1) / 2, yy, size, (0.07, 0.08, 0.11), clamp((dt - 0.15) / 0.2))
                yy += size * 1.2

    # ---- zoom (xuyên tỉ lệ) ----
    def _prep_zoom(self):
        lv = self.d["levels"]
        n = len(lv)
        dft = _spread(n, 0.03, 0.72)
        self.F = 7.0
        for i, x in enumerate(lv):
            x["c"] = self.col(x.get("color"), i)
        order = list(range(n)) if self.d["direction"] == "in" else list(range(n))[::-1]
        self.stops = [(dft[j] * self.T, order[j]) for j in range(n)]
        self._ev = [(tt, "whoosh") for tt, _ in self.stops[1:]] + [(self.stops[0][0], "pop")]

    def _zpos(self, t):
        st = self.stops
        pos = st[0][1]
        for j in range(1, len(st)):
            t0 = st[j][0] - 0.9
            if t >= st[j][0]:
                pos = st[j][1]
            elif t >= t0:
                return st[j - 1][1] + (st[j][1] - st[j - 1][1]) * ease_io((t - t0) / 0.9)
        return pos

    def _draw_zoom(self, ctx, t):
        lv = self.d["levels"]
        pos = self._zpos(t)
        cx, cy = (self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2 - 20
        R = 400
        cur = int(round(pos))
        for i, x in enumerate(lv):
            r = R * self.F ** (pos - i)
            if r < 2 or r > 3000:
                continue
            a = 1.0 if r < 700 else max(0.0, 1 - (r - 700) / 900)   # vòng to quá khung thì mờ dần, không tô kín
            if r < 700:
                circle(ctx, cx, cy, r, x["c"], 0.2)
            ctx.new_path()
            ctx.arc(cx, cy, r, 0, 2 * math.pi)
            ctx.set_source_rgba(*x["c"], 0.9 * a)
            ctx.set_line_width(5)
            ctx.stroke()
        x = lv[cur]
        r = R * self.F ** (pos - cur)
        al = clamp(1 - abs(pos - cur) * 2.5)
        if al > 0:   # nhãn tầng hiện tại: phía trên vòng tròn của nó, không đè vòng trong
            ly = max(self.y0 + 80, cy - r - 100)
            text_at(ctx, x["name"], cx, ly, 64, self.white, al)
            if x["size"]:
                text_at(ctx, x["size"], cx, ly + 58, 46, x["c"], al)
        # thước tỉ lệ bên trái: các tầng, tầng hiện tại sáng
        yy = self.y1 - 30 - (len(lv) - 1) * 44
        for i, x in enumerate(lv):
            on = i == cur
            circle(ctx, self.x0 + 18, yy - 10, 9 if on else 6, x["c"], 1 if on else 0.5)
            text_at(ctx, x["name"], self.x0 + 40, yy, 30 if on else 26, self.white, 1 if on else 0.45, "left", bold=on)
            yy += 44

    # ---- counter (số lớn đếm chạy) ----
    def _prep_counter(self):
        self.c_t0, self.c_t1 = 0.15, 0.15 + min(2.2, 0.45 * self.T)
        self._ev = [(self.c_t0, "whoosh"), (self.c_t1, "ding")] + \
            [(self.c_t0 + (self.c_t1 - self.c_t0) * k / 10, "tick") for k in range(1, 10)]

    def _draw_counter(self, ctx, t):
        d = self.d
        p = ease_out((t - self.c_t0) / (self.c_t1 - self.c_t0))
        v = d["start"] + (d["value"] - d["start"]) * p
        txt = d["prefix"] + (f"{v:,.{d['decimals']}f}".replace(",", "X").replace(".", ",").replace("X", "."))
        cx, cy = (self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2 - 80
        ctx.new_path()
        ctx.set_line_width(22)
        ctx.set_source_rgba(1, 1, 1, 0.08)
        ctx.arc(cx, cy, 360, 0, 2 * math.pi)
        ctx.stroke()
        ctx.set_source_rgba(*self.acc, 1)
        ctx.set_line_cap(cairo.LINE_CAP_ROUND)
        ctx.arc(cx, cy, 360, -math.pi / 2, -math.pi / 2 + 2 * math.pi * max(0.001, p))
        ctx.stroke()
        size, lines = fit_lines(ctx, txt, 600, 230, 1, 90)
        sc = 1 + 0.08 * math.sin(math.pi * clamp((t - self.c_t1) / 0.3)) if t > self.c_t1 else 1
        ctx.save()
        ctx.translate(cx, cy + size * 0.35)
        ctx.scale(sc, sc)
        text_at(ctx, lines[0], 0, 0, size, self.white, clamp(t / 0.2))
        ctx.restore()
        if d["unit"]:
            text_at(ctx, d["unit"], cx, cy + size * 0.35 + 90, 64, self.acc, clamp(t / 0.3))
        if d["label"]:
            size2, l2 = fit_lines(ctx, d["label"], self.x1 - self.x0 - 60, 54, 3, 32)
            yy = cy + 470
            for ln in l2:
                text_at(ctx, ln, cx, yy, size2, self.white, clamp((t - self.c_t1 + 0.4) / 0.4))
                yy += size2 * 1.2

    # ---- quote (thẻ trích dẫn) ----
    def _prep_quote(self):
        ctx = self.cv.ctx
        size, lines = fit_lines(ctx, "“" + self.d["text"] + "”", self.x1 - self.x0 - 100, 76, 6, 40)
        self.q_size, self.q_lines = size, lines
        words = " ".join(lines).split()
        times = [0.08 * self.T + 0.6 * self.T * i / max(1, len(words)) for i in range(len(words))]
        if self.wt:   # từng chữ hiện đúng lúc được đọc
            from render import align as AL
            first = AL.find(self.wt, " ".join(self.d["text"].split()[:3]))
            if first is not None:
                k = len(self.wt)
                ix = next((i for i, x in enumerate(self.wt) if x["s"] >= first - 0.01), 0)
                times = [self.wt[min(k - 1, ix + i)]["s"] for i in range(len(words))]
        self.q_times = times
        self.q_author_t = (max(times) if times else 0) + 0.4
        self._ev = [(0.05, "pop"), (self.q_author_t, "ding")]

    def _draw_quote(self, ctx, t):
        cx = (self.x0 + self.x1) / 2
        k = ease_back(t / 0.4)
        text_at(ctx, "“", self.x0 + 60, self.y0 + 230, 300 * max(0.01, k), self.acc, clamp(t / 0.2), "left")
        size = self.q_size
        tot = len(self.q_lines) * size * 1.3
        y = (self.y0 + self.y1) / 2 - tot / 2 + size
        wi = 0
        for ln in self.q_lines:
            font(ctx, size)
            x = cx - tw(ctx, ln) / 2
            for w in ln.split():
                ww = tw(ctx, w + " ")
                a = clamp((t - self.q_times[min(wi, len(self.q_times) - 1)]) / 0.18)
                if a > 0:
                    text_at(ctx, w, x, y + 12 * (1 - a), size, self.white, a, "left")
                x += ww
                wi += 1
            y += size * 1.3
        if self.d["author"] and t >= self.q_author_t:
            a = clamp((t - self.q_author_t) / 0.3)
            text_at(ctx, "— " + self.d["author"], cx, y + 60, 50, self.acc, a)

    # ---- particles (mô phỏng hạt, có thật) ----
    def _prep_particles(self):
        rng = np.random.default_rng(7)   # cố định: dựng lại ra y hệt
        fr = int((self.T + 1.5) * 30) + 2
        self.p_frames = fr
        mode = self.d["mode"]
        cx, cy = (self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2 - 60
        self.p_c = (cx, cy)
        if mode == "random_walk":
            R = 400
            pos = np.zeros((fr, 2))
            p = np.array([0.0, 0.0])
            esc = None
            for f in range(fr):
                for _ in range(3):
                    a = rng.uniform(0, 2 * np.pi)
                    p = p + 26 * np.array([np.cos(a), np.sin(a)])
                    if f < 0.82 * self.T * 30 and np.hypot(*p) > R - 20:   # trước khi thoát: bật lại
                        p = p * (R - 20) / np.hypot(*p)
                if esc is None and f >= 0.82 * self.T * 30:
                    esc = f
                if esc is not None:
                    d = p / (np.hypot(*p) or 1)
                    p = p + d * 60
                pos[f] = p
            self.p_pos, self.p_R, self.p_esc = pos, R, (esc or fr) / 30
            self._ev = [(self.p_esc, "whoosh")]
        else:
            n = 260 if mode == "diffusion" else 220
            w, h = self.x1 - self.x0 - 80, 760
            box = (cx - w / 2, cy - h / 2, w, h)
            self.p_box = box
            pos = np.zeros((fr, n, 2))
            p = np.column_stack([rng.uniform(0, w, n), rng.uniform(0, h, n)])
            kind = np.zeros(n, int)
            if mode == "diffusion":
                kind = (np.arange(n) >= n // 2).astype(int)
                p[:, 0] = np.where(kind == 0, rng.uniform(5, w / 2 - 10, n), rng.uniform(w / 2 + 10, w - 5, n))
            big = np.array([w / 2, h / 2])
            bigs = np.zeros((fr, 2))
            open_f = int(0.18 * self.T * 30)
            for f in range(fr):
                p = p + rng.normal(0, 7 if mode == "diffusion" else 11, p.shape)
                p[:, 0] = np.clip(p[:, 0], 4, w - 4)
                p[:, 1] = np.clip(p[:, 1], 4, h - 4)
                if mode == "diffusion" and f < open_f:   # vách ngăn ở giữa
                    left = kind == 0
                    p[left, 0] = np.minimum(p[left, 0], w / 2 - 8)
                    p[~left, 0] = np.maximum(p[~left, 0], w / 2 + 8)
                if mode == "brownian":
                    big = big + rng.normal(0, 3.2, 2)
                    big = np.clip(big, 80, [w - 80, h - 80])
                    bigs[f] = big
                pos[f] = p
            self.p_pos, self.p_kind, self.p_big, self.p_open = pos, kind, bigs, open_f / 30
            self._ev = [(self.p_open, "tick")] if mode == "diffusion" else []

    def _draw_particles(self, ctx, t):
        f = max(0, min(self.p_frames - 1, int(t * 30)))
        mode = self.d["mode"]
        if mode == "random_walk":
            cx, cy = self.p_c
            R = self.p_R
            circle(ctx, cx, cy, R, (1.0, 0.62, 0.2), 0.18)
            ctx.new_path()
            ctx.arc(cx, cy, R, 0, 2 * math.pi)
            ctx.set_source_rgba(1.0, 0.72, 0.3, 0.6)
            ctx.set_line_width(4)
            ctx.stroke()
            a0 = max(0, f - 90)
            pts = self.p_pos[a0:f + 1]
            if len(pts) > 1:
                ctx.set_line_width(3)
                for j in range(1, len(pts)):
                    ctx.set_source_rgba(*self.acc, 0.15 + 0.85 * j / len(pts))
                    ctx.move_to(cx + pts[j - 1][0], cy + pts[j - 1][1])
                    ctx.line_to(cx + pts[j][0], cy + pts[j][1])
                    ctx.stroke()
            x, y = self.p_pos[f]
            circle(ctx, cx + x, cy + y, 22, self.acc, 0.3)
            circle(ctx, cx + x, cy + y, 11, (1, 1, 1))
            steps = f * 3
            text_at(ctx, f"{fmt_num(steps)} lần va chạm", cx, cy - R - 40, 50, self.white, clamp(t / 0.3))
        else:
            x0, y0, w, h = self.p_box
            ctx.set_source_rgba(1, 1, 1, 0.5)
            ctx.set_line_width(4)
            ctx.rectangle(x0, y0, w, h)
            ctx.stroke()
            if mode == "diffusion" and t < self.p_open + 0.3:
                a = 1 - clamp((t - self.p_open) / 0.3)
                ctx.set_source_rgba(1, 1, 1, 0.8 * a)
                ctx.rectangle(x0 + w / 2 - 4, y0, 8, h)
                ctx.fill()
            cols = [self.col("xanh lơ"), self.col("hồng")]
            P = self.p_pos[f]
            for i in range(len(P)):
                c = cols[self.p_kind[i]] if mode == "diffusion" else self.white
                circle(ctx, x0 + P[i, 0], y0 + P[i, 1], 9 if mode == "diffusion" else 6, c, 0.95 if mode == "diffusion" else 0.75)
            if mode == "brownian":
                bx, by = self.p_big[f]
                circle(ctx, x0 + bx, y0 + by, 46, self.acc)
                circle(ctx, x0 + bx - 14, y0 + by - 14, 12, (1, 1, 1), 0.35)
        if self.d.get("label"):
            size, lines = fit_lines(ctx, self.d["label"], self.x1 - self.x0 - 40, 50, 2, 30)
            yy = self.y1 - (len(lines) - 1) * size * 1.2 - 10
            for ln in lines:
                text_at(ctx, ln, (self.x0 + self.x1) / 2, yy, size, self.acc, clamp((t - 0.3) / 0.4))
                yy += size * 1.2


# ---------------- bản đồ ----------------

@lru_cache(maxsize=1)
def land_polys():
    """Đất liền Natural Earth 1:50m (public domain) — render/assets/land.json, [(lon, lat)…] mỗi mảng."""
    p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "land.json")
    try:
        with open(p, encoding="utf-8") as f:
            return [[tuple(x) for x in poly] for poly in json.load(f)["polys"]]
    except (OSError, ValueError, KeyError):
        return []


def haversine(la1, lo1, la2, lo2):
    r = 6371.0
    p1, p2 = math.radians(la1), math.radians(la2)
    dp, dl = p2 - p1, math.radians(lo2 - lo1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


# ---------------- đa giác cho biến hình ----------------

N_PTS = 72


def _resample(pts, n=N_PTS, closed=True):
    if len(pts) < 2:
        return [pts[0]] * n if pts else [(0, 0)] * n
    seq = list(pts) + ([pts[0]] if closed else [])
    seg = [math.dist(seq[i], seq[i + 1]) for i in range(len(seq) - 1)]
    tot = sum(seg) or 1
    out, acc, j = [], 0.0, 0
    for k in range(n):
        d = tot * k / n
        while j < len(seg) - 1 and acc + seg[j] < d:
            acc += seg[j]
            j += 1
        f = 0 if seg[j] == 0 else (d - acc) / seg[j]
        (x0, y0), (x1, y1) = seq[j], seq[j + 1]
        out.append((x0 + (x1 - x0) * f, y0 + (y1 - y0) * f))
    return out


def to_poly(s):
    t = s["type"]
    if t == "circle":
        return [(s["cx"] + s["r"] * math.cos(2 * math.pi * k / N_PTS - math.pi / 2),
                 s["cy"] + s["r"] * math.sin(2 * math.pi * k / N_PTS - math.pi / 2)) for k in range(N_PTS)]
    if t == "rect":
        x, y, w, h = s["x"], s["y"], s["w"], s["h"]
        return _resample([(x, y), (x + w, y), (x + w, y + h), (x, y + h)])
    if t == "sector":
        a0, a1 = math.radians(s["a0"]), math.radians(s["a1"])
        arc = [(s["cx"] + s["r"] * math.cos(a0 + (a1 - a0) * k / 40), s["cy"] + s["r"] * math.sin(a0 + (a1 - a0) * k / 40))
               for k in range(41)]
        return _resample([(s["cx"], s["cy"])] + arc)
    if t == "poly":
        return _resample(s["points"])
    return [(0, 0)] * N_PTS


def align(pa, pb):
    """Xoay vòng điểm của b cho khớp a nhất (biến hình không xoắn)."""
    if len(pa) != len(pb):
        pb = _resample(pb, len(pa))
    n = len(pa)
    best, bk = None, 0
    for k in range(0, n, 3):
        d = sum((pa[i][0] - pb[(i + k) % n][0]) ** 2 + (pa[i][1] - pb[(i + k) % n][1]) ** 2 for i in range(0, n, 4))
        if best is None or d < best:
            best, bk = d, k
    return pa, pb[bk:] + pb[:bk]


# ---------------- dữ liệu mẫu (ảnh xem trước, dự phòng) ----------------

DEMO = {
    "kinetic": {"kind": "kinetic", "lines": [{"text": "Não bạn chỉ nặng", "at": 0}, {"text": "khoảng 2% cơ thể", "at": 0.25},
                                             {"text": "nhưng tiêu tốn 20% năng lượng", "at": 0.5, "emph": True}]},
    "timeline": {"kind": "timeline", "events": [{"year": "1895", "label": "Röntgen phát hiện tia X", "at": 0.05},
                                                {"year": "1913", "label": "Ống tia X dùng trong bệnh viện", "at": 0.45},
                                                {"year": "1971", "label": "Máy chụp CT đầu tiên", "at": 0.8}]},
    "scale": {"kind": "scale", "shape": "circle", "unit": "km",
              "items": [{"name": "Mặt Trăng", "value": 3474, "color": "xám"}, {"name": "Trái Đất", "value": 12742, "color": "xanh lơ"},
                        {"name": "Sao Mộc", "value": 139820, "color": "cam"}],
              "punchline": "Sao Mộc rộng gấp 11 lần Trái Đất", "punch_at": 0.7},
    "chart": {"kind": "chart", "unit": "%", "items": [{"label": "Nước", "value": 60}, {"label": "Protein", "value": 17},
                                                      {"label": "Chất béo", "value": 15}, {"label": "Khoáng chất", "value": 6}],
              "highlight": 0},
    "units": {"kind": "units", "per": "1 bi = 1 triệu người",
              "groups": [{"label": "Việt Nam", "count": 101, "color": "vàng"}, {"label": "Hàn Quốc", "count": 52, "color": "hồng"}]},
    "morph": {"kind": "morph", "keys": [
        {"at": 0.0, "shapes": [{"id": f"s{i}", "type": "sector", "cx": 540, "cy": 860, "r": 280, "a0": i * 45, "a1": i * 45 + 45,
                                "fill": "xanh lơ" if i % 2 else "vàng", "stroke": "#11131c", "sw": 4} for i in range(8)]
         + [{"id": "f", "type": "text", "x": 540, "y": 1340, "text": "S = ?", "size": 96, "fill": "trắng"}]},
        {"at": 0.45, "shapes": [{"id": f"s{i}", "type": "sector", "cx": 232 + (i // 2) * 176 + (88 if i % 2 else 0),
                                 "cy": 1000 if i % 2 == 0 else 770, "r": 230,
                                 "a0": (247.5 if i % 2 == 0 else 67.5), "a1": (292.5 if i % 2 == 0 else 112.5),
                                 "fill": "xanh lơ" if i % 2 else "vàng", "stroke": "#11131c", "sw": 4} for i in range(8)]
         + [{"id": "f", "type": "text", "x": 540, "y": 1340, "text": "S = πr²", "size": 120, "fill": "vàng"}]}]},
}


DEMO.update({
    "map": {"kind": "map", "route": True, "points": [{"name": "Hà Nội", "lat": 21.03, "lon": 105.85, "at": 0.05},
                                                       {"name": "Đà Nẵng", "lat": 16.05, "lon": 108.2, "at": 0.4},
                                                       {"name": "TP.HCM", "lat": 10.78, "lon": 106.7, "at": 0.7}]},
    "flow": {"kind": "flow", "loop": True, "steps": [{"label": "Nước bốc hơi", "at": 0.05},
                                                     {"label": "Hơi nước ngưng thành mây", "at": 0.3},
                                                     {"label": "Mưa rơi xuống", "at": 0.55}]},
    "versus": {"kind": "versus", "left": {"title": "Hiểu lầm", "items": ["Não chỉ dùng 10%", "Ngủ là não nghỉ"], "color": "hồng"},
               "right": {"title": "Sự thật", "items": ["Mọi vùng não đều hoạt động", "Não dọn rác khi ngủ"], "color": "xanh lá"},
               "verdict": "Não làm việc cả ngày lẫn đêm"},
    "zoom": {"kind": "zoom", "direction": "in", "levels": [{"name": "Bàn tay", "size": "10 cm", "color": "cam"},
                                                           {"name": "Tế bào da", "size": "0,03 mm", "color": "hồng"},
                                                           {"name": "Nhân tế bào", "size": "6 µm", "color": "tím"},
                                                           {"name": "Nguyên tử", "size": "0,1 nm", "color": "xanh lơ"}]},
    "counter": {"kind": "counter", "value": 8.3, "from": 0, "unit": "phút", "decimals": 1,
                "label": "để ánh sáng Mặt Trời tới Trái Đất"},
    "quote": {"kind": "quote", "text": "Trí tưởng tượng quan trọng hơn kiến thức", "author": "Albert Einstein"},
    "particles": {"kind": "particles", "mode": "random_walk", "label": "Photon va chạm liên tục trong lõi Mặt Trời"},
})


def demo(kind):
    return validate(DEMO["kinetic" if kind == "auto" else kind])
