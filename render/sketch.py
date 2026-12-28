#!/usr/bin/env python3
"""Hình vẽ theo nội dung cho bộ dựng trên máy (local renderer).

Trước đây build_dsl() gán cho mọi chủ đề cùng bộ hình mẫu (Mặt Trời / Trái Đất /
sóng / mũi tên) nên hình không khớp lời đọc. Module này nhờ Claude (CLI trên máy,
gói của Hoang — không API trả tiền) đổi mô tả "visual" (hoặc tiêu đề + lời đọc nếu
chưa có visual) của từng cảnh thành danh sách nét vẽ đơn giản (ellipse, rect, line,
polygon, arrow, text, label…) trên khung 1080×1920. generic.py vẽ các nét này theo
thứ tự, tay đi theo từng cụm hình.

Kết quả được nhớ trong data/projects/<id>/sketch.json theo khoá băm (tiêu đề +
visual + lời đọc + phiên bản), nên dựng lại mà không đổi cảnh thì không gọi AI.
AI lỗi → cảnh đó giữ hình mẫu cũ và job ghi rõ, không làm hỏng cả lượt dựng.
"""
import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor, as_completed

VERSION = 1
# Vùng vẽ: giữa tiêu đề (đáy ~320) và chú thích dưới (1520)
X0, Y0, X1, Y1 = 60, 340, 1020, 1460
BATCH = 4          # số cảnh mỗi lần gọi AI (gọi song song)
TIMEOUT_S = 420

COLORS = ["ink", "accent", "blue", "green", "red", "gray", "yellow", "light_blue",
          "light_green", "skin", "brown", "paper"]
KINDS = ["ellipse", "rect", "line", "polygon", "arrow", "arc", "text", "label"]

SYSTEM = f"""Bạn là họa sĩ minh hoạ video giải thích kiểu whiteboard vẽ tay (bút dạ trên giấy kem).
Nhiệm vụ: với mỗi cảnh, đổi mô tả hình vẽ thành danh sách NÉT VẼ cụ thể trên khung dọc 1080×1920 px.
Chỉ được vẽ trong vùng x {X0}–{X1}, y {Y0}–{Y1} (phía trên là tiêu đề, phía dưới là chú thích — đừng lặp lại tiêu đề).

Các loại nét (trường "kind"):
- ellipse: x0,y0,x1,y1 (khung bao), color (viền), fill (tuỳ chọn)
- rect: x0,y0,x1,y1, color, fill (tuỳ chọn), radius (bo góc, tuỳ chọn)
- line: points [[x,y],…] (≥2 điểm, đường gấp khúc), color, width (3–12)
- polygon: points [[x,y],…] (≥3 điểm, khép kín), color, fill (tuỳ chọn)
- arrow: x0,y0 → x1,y1, color
- arc: x0,y0,x1,y1 (khung bao elip), start, end (độ, 0 = bên phải, chiều kim đồng hồ), color, width
- text: x,y (góc trên-trái, hoặc tâm ngang nếu align="center"), text, size (32–110), color, align
- label: cx,y, text, size — chữ trên nền vàng tô nổi (nhãn nhấn mạnh)
Màu (color/fill) chỉ dùng tên: {", ".join(COLORS)}. ink = mực đen chính; paper = màu giấy (để che/tô trắng).

Nguyên tắc:
- Vẽ ĐÚNG và ĐỦ các vật/nhân vật/chữ trong mô tả, đúng bố cục (trái/phải/trên/dưới). Không thêm hình lạc đề.
- Mỗi vật ghép từ nhiều nét để nhận ra ngay (vd router = rect thân + 2 line ăng-ten + vài ellipse đèn nhỏ;
  người = ellipse đầu + line thân/tay/chân; nhà = rect + polygon mái + rect cửa). Vật chính to, chiếm phần lớn vùng vẽ.
- Dùng HẾT chiều cao vùng vẽ (y {Y0}–{Y1}): bố cục cân giữa theo chiều dọc, không dồn hình lên nửa trên để trống nửa dưới.
- Cảnh kể chuyện có nhân vật: thể hiện cảm xúc bằng mặt (arc miệng cong lên = vui, cong xuống = buồn,
  đầu cúi = buồn) và tư thế (tay đặt lên vai, vẫy tay, hai người quay lưng đi hai hướng).
- Chữ đặt trong hình (vd chữ trên đám mây, trên hộp) phải nhỏ hơn hình chứa nó.
- 10–40 nét mỗi cảnh. Thứ tự nét = thứ tự tay vẽ: vật chính trước, chi tiết và nhãn chữ sau.
- Chữ tiếng Việt có dấu, ngắn (≤ 4 từ mỗi nhãn). Ước lượng bề rộng chữ ≈ số ký tự × size × 0,55 — không được tràn khỏi vùng vẽ.
- Nét tối giản, rõ ràng, ít màu (ink + 1–2 màu nhấn), fill nhạt cho mảng lớn. Không vẽ chồng chữ lên hình.
Trả về đúng số cảnh được hỏi, trường "scene" là số thứ tự cảnh như trong đề bài."""

_SHAPE = {"type": "object", "properties": {"kind": {"type": "string", "enum": KINDS}}, "required": ["kind"]}
SCHEMA = {"type": "object", "properties": {"scenes": {"type": "array", "items": {
    "type": "object", "properties": {"scene": {"type": "integer"},
                                     "shapes": {"type": "array", "items": _SHAPE}},
    "required": ["scene", "shapes"]}}}, "required": ["scenes"]}


def scene_key(sc):
    raw = json.dumps([VERSION, sc.get("title", ""), sc.get("visual", ""), sc.get("text", "")],
                     ensure_ascii=False)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _num(v, lo, hi):
    try:
        return max(lo, min(hi, float(v)))
    except (TypeError, ValueError):
        return None


def _color(v, default=None):
    return v if v in COLORS else default


def _pt(p):
    if not isinstance(p, (list, tuple)) or len(p) < 2:
        return None
    x, y = _num(p[0], X0, X1), _num(p[1], Y0, Y1)
    return None if x is None or y is None else [x, y]


def _box(s):
    v = [_num(s.get("x0"), X0, X1), _num(s.get("y0"), Y0, Y1),
         _num(s.get("x1"), X0, X1), _num(s.get("y1"), Y0, Y1)]
    if None in v:
        return None
    x0, y0, x1, y1 = v
    x0, x1 = min(x0, x1), max(x0, x1)
    y0, y1 = min(y0, y1), max(y0, y1)
    return None if x1 - x0 < 4 and y1 - y0 < 4 else [x0, y0, x1, y1]


def clean_shape(s):
    """Kiểm tra + kẹp toạ độ vào vùng vẽ. Trả shape chuẩn (kind có tiền tố 'sk_') hoặc None."""
    if not isinstance(s, dict) or s.get("kind") not in KINDS:
        return None
    k = s["kind"]
    out = {"kind": "sk_" + k}
    if k in ("ellipse", "rect", "arc"):
        b = _box(s)
        if not b:
            return None
        out.update(zip(("x0", "y0", "x1", "y1"), b))
        out["color"] = _color(s.get("color"), "ink")
        if k != "arc" and _color(s.get("fill")):
            out["fill"] = s["fill"]
        if k == "rect" and _num(s.get("radius"), 0, 200):
            out["radius"] = _num(s.get("radius"), 0, 200)
        if k == "arc":
            st, en = _num(s.get("start"), -720, 720), _num(s.get("end"), -720, 720)
            if st is None or en is None:
                return None
            out.update(start=st, end=en, width=_num(s.get("width"), 2, 16) or 6)
    elif k in ("line", "polygon"):
        pts = [p for p in (_pt(p) for p in (s.get("points") or [])[:60]) if p]
        if len(pts) < (2 if k == "line" else 3):
            return None
        out["points"] = pts
        out["color"] = _color(s.get("color"), "ink")
        if k == "line":
            out["width"] = _num(s.get("width"), 2, 16) or 6
        elif _color(s.get("fill")):
            out["fill"] = s["fill"]
    elif k == "arrow":
        p0, p1 = _pt([s.get("x0"), s.get("y0")]), _pt([s.get("x1"), s.get("y1")])
        if not p0 or not p1 or (abs(p0[0] - p1[0]) + abs(p0[1] - p1[1])) < 20:
            return None
        out.update(x0=p0[0], y0=p0[1], x1=p1[0], y1=p1[1], color=_color(s.get("color"), "accent"))
    elif k in ("text", "label"):
        text = " ".join(str(s.get("text") or "").split())[:60]
        if not text:
            return None
        out["text"] = text
        out["size"] = int(_num(s.get("size"), 28, 120) or 52)
        if k == "label":
            out["cx"] = _num(s.get("cx", s.get("x")), X0, X1) or 540
            out["y"] = _num(s.get("y"), Y0, Y1 - 40) or 700
        else:
            out["x"] = _num(s.get("x"), X0, X1) or X0
            out["y"] = _num(s.get("y"), Y0, Y1 - 30) or 700
            out["align"] = "center" if s.get("align") == "center" else "left"
            out["color"] = _color(s.get("color"), "ink")
    return out


def _prompt(items):
    lines = ["Vẽ các cảnh sau (mỗi cảnh: tiêu đề, lời đọc, mô tả hình vẽ cần vẽ):"]
    for n, sc in items:
        visual = (sc.get("visual") or "").strip() or \
            "(chưa có mô tả — tự nghĩ hình minh hoạ đúng ý lời đọc, cụ thể, dễ hiểu)"
        lines.append(f"\nCảnh {n}: {sc.get('title', '')}\nLời đọc: {sc.get('text', '')}\nHình vẽ: {visual}")
    return "\n".join(lines)


def _ask(items, model):
    from render import ideas_chat as IC
    out, _ = IC._run_claude(SYSTEM, _prompt(items), SCHEMA, timeout=TIMEOUT_S, model=model)
    res = {}
    for row in out.get("scenes") or []:
        try:
            n = int(row.get("scene"))
        except (TypeError, ValueError):
            continue
        shapes = [c for c in (clean_shape(s) for s in (row.get("shapes") or [])[:60]) if c]
        if len(shapes) >= 2:
            res[n] = shapes
    return res


def apply(dsl, pdir, model=None, on_msg=None, on_scene=None):
    """Thay hình mẫu bằng nét vẽ theo nội dung cho từng cảnh của dsl (sửa tại chỗ).
    Trả (số cảnh vẽ theo nội dung, thông báo lỗi hoặc '').
    on_scene(n, scene, ai): báo từng cảnh vừa có hình (giao diện xem ngay trong lúc dựng)."""

    def emit(n, shapes, ai):
        if on_scene:
            try:
                on_scene(n, dict(dsl[n - 1], shapes=shapes), ai)
            except Exception:
                pass
    cache_path = os.path.join(pdir, "sketch.json")
    try:
        with open(cache_path, encoding="utf-8") as f:
            cache = json.load(f)
    except (OSError, ValueError):
        cache = {}
    keys = [scene_key(sc) for sc in dsl]
    todo = [(i + 1, sc) for i, (sc, k) in enumerate(zip(dsl, keys)) if k not in cache]
    for i, k in enumerate(keys):
        if k in cache:
            emit(i + 1, cache[k], True)
    err = ""
    if todo:
        if on_msg:
            on_msg(f"AI đang phác hoạ hình cho {len(todo)}/{len(dsl)} cảnh theo mô tả — khoảng 1–3 phút…")
        batches = [todo[i:i + BATCH] for i in range(0, len(todo), BATCH)]
        with ThreadPoolExecutor(max_workers=len(batches)) as ex:
            from render import jobctl  # giữ job_id để nút "Dừng" kill được các lệnh claude này
            futs = {ex.submit(jobctl.wrap(_ask), b, model): b for b in batches}
            for fu in as_completed(futs):   # nhóm nào xong trước báo trước
                b = futs[fu]
                try:
                    got = fu.result()
                except Exception as e:  # ChatError hoặc lỗi bất ngờ: giữ hình mẫu cho các cảnh này
                    err = str(e)
                    continue
                for n, _ in b:
                    if n in got:
                        cache[keys[n - 1]] = got[n]
                        emit(n, got[n], True)
        try:
            with open(cache_path, "w", encoding="utf-8") as f:
                json.dump(cache, f, ensure_ascii=False)
        except OSError:
            pass
    done = 0
    for n, (sc, k) in enumerate(zip(dsl, keys), 1):
        if k in cache:
            sc["shapes"] = cache[k]
            sc.pop("shapes_generic", None)
            done += 1
        else:
            emit(n, sc.get("shapes") or [], False)   # AI không vẽ được → hình mẫu
    if done < len(dsl) and not err:
        err = "AI không trả hình cho một số cảnh"
    return done, err
