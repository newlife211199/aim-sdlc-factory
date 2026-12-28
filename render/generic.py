#!/usr/bin/env python3
"""Generic Whiteboard Hand renderer (v3 format) for new topics.

Uses the local drawing/hand helpers from render/drawkit.py
(paper, hand sprite, wobble shapes, title_group, layer) — it does NOT copy the
hard-coded per-video groups_* functions. Scenes come from a Scene DSL (JSON):
each scene has a title, narration text, a list of shapes and a bottom caption.
Hand moves along each group's path, ink is x-wipe revealed as the tip passes,
exactly like build_v2.render_scene. Internal render is 12 fps, output 30 fps
(same as the v2 pipeline); the hand sprite and paper are identical to Day 1/2.
"""
import math
import os
import subprocess
import sys

# Tải helper vẽ từ render/drawkit.py (tự chứa, không phụ thuộc file ngoài repo).
# trên Mac này → mặc định dùng render/drawkit.py. Chỉ dùng build_v2 thật khi chỉ định
# VIDEO_TOOL_BUILD_V2_DIR. Không os.chdir: đổi thư mục làm việc của cả server.
_BV2 = os.environ.get("VIDEO_TOOL_BUILD_V2_DIR", "").strip()
if _BV2 and os.path.exists(os.path.join(_BV2, "build_v2.py")):
    sys.path.insert(0, _BV2)
    import build_v2 as B
else:
    from render import drawkit as B
arrow, center_text, font, layer = B.arrow, B.center_text, B.font, B.layer
wobble_ellipse, wobble_line, wobble_rect = B.wobble_ellipse, B.wobble_line, B.wobble_rect
from PIL import Image, ImageChops, ImageDraw

from render import templates as TPL

W, H = B.W, B.H
FPS = B.FPS  # 12 internal, output upsampled to 30 by ffmpeg (v2 behaviour)


def tpl_or_default(tpl):
    """Template dict, mặc định là t1 (chuẩn v3) khi không truyền."""
    if isinstance(tpl, dict):
        return tpl
    return TPL.get_template(tpl) or TPL.get_template(TPL.DEFAULT_TEMPLATE_ID)


def _w(tpl, width):
    """Độ dày nét theo hệ số stroke của template."""
    return max(1, int(round(width * tpl["stroke"])))


def paper_base(tpl=None):
    """Nền theo template: màu giấy + vân chấm + viền khung (nếu có).
    NO footer (unlike v2)."""
    import random
    tpl = tpl_or_default(tpl)
    img = Image.new("RGBA", (W, H), tuple(tpl["paper"]) + (255,))
    d = ImageDraw.Draw(img, "RGBA")
    (sr, sg, sb), alpha = tpl["speckle"]
    if alpha:
        rnd = random.Random(7)
        for _ in range(900):
            x, y = rnd.uniform(0, W), rnd.uniform(0, H)
            d.ellipse([x, y, x + 2, y + 2], fill=(sr, sg, sb, alpha))
    if tpl.get("border"):
        wobble_rect(d, (28, 28, W - 28, H - 28),
                    outline=tuple(tpl["border"]), width=_w(tpl, 5), seed=11)
    return img


def title_group(d, title, num, tpl=None):
    """v3 title: big centred title + accent underline. NO 'CẢNH n/6' badge."""
    tpl = tpl_or_default(tpl)
    y = center_text(d, 150, title, font(92), fill=tuple(tpl["ink"]))
    wobble_line(d, [(90, y + 8), (W - 90, y + 8)],
                tuple(tpl["accent"]), width=_w(tpl, 7), seed=num)


SKETCH_BOTTOM = 1460   # đáy vùng vẽ (trên chú thích dưới, khớp render/sketch.py)


def title_bottom(title):
    """Đáy của tiêu đề + gạch chân (px). Tiêu đề dài xuống 2–3 dòng thì đáy thấp hơn."""
    d = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    return center_text(d, 150, title or "", font(92)) + 8 + 22


def fit_below_title(shapes, title):
    """Hình phác sẵn cho vùng y 340–1460; tiêu đề nhiều dòng thì dời hình xuống và thu nhỏ đều
    (giữ tâm ngang) để không đè lên tiêu đề. Trả list shape mới (không sửa bản gốc)."""
    top = title_bottom(title)
    boxes = [b for b in (_shape_bbox(s) for s in shapes) if b]
    if not boxes:
        return shapes
    y0 = min(b[1] for b in boxes)
    y1 = max(b[3] for b in boxes)
    if y0 >= top:
        return shapes
    k = min(1.0, (SKETCH_BOTTOM - top) / max(1.0, y1 - y0))
    cx = W / 2

    def X(x):
        return cx + (x - cx) * k

    def Y(y):
        return top + (y - y0) * k

    out = []
    for s in shapes:
        s = dict(s)
        if "points" in s:
            s["points"] = [[X(p[0]), Y(p[1])] + list(p[2:]) for p in s["points"]]
        if all(n in s for n in ("x0", "y0", "x1", "y1")):
            s.update(x0=X(s["x0"]), y0=Y(s["y0"]), x1=X(s["x1"]), y1=Y(s["y1"]))
        for n in ("x", "cx"):
            if isinstance(s.get(n), (int, float)):
                s[n] = X(s[n])
        if isinstance(s.get("cy"), (int, float)):
            s["cy"] = Y(s["cy"])
        if isinstance(s.get("y"), (int, float)) and "y0" not in s:
            s["y"] = Y(s["y"])
        for n in ("size", "r"):
            if isinstance(s.get(n), (int, float)):
                s[n] = max(24, int(round(s[n] * k)))
        if isinstance(s.get("radius"), (int, float)):
            s["radius"] = s["radius"] * k
        out.append(s)
    return out


def _highlight(d, text, fnt, cx, y, tpl):
    """Highlight box theo template (thay B.highlight dùng YELLOW cứng)."""
    w_ = d.textlength(text, font=fnt)
    h_ = fnt.size
    d.rounded_rectangle([cx - w_ / 2 - 14, y - 6, cx + w_ / 2 + 14, y + h_ + 10],
                        radius=18, fill=tuple(tpl["highlight"]))
    d.text((cx - w_ / 2, y), text, font=fnt, fill=tuple(tpl["ink"]))


def audio_dur(path):
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", path]).decode().strip()
    return float(out)


def _sk_color(tpl, name, default="ink"):
    """Tên màu của nét vẽ AI (render/sketch.py COLORS) → RGB theo template."""
    fixed = {"red": (200, 60, 50), "gray": (140, 140, 140), "skin": (240, 200, 165),
             "brown": (140, 95, 60), "light_green": (190, 225, 180)}
    name = name or default
    if name in fixed:
        return fixed[name]
    key = {"yellow": "highlight", "light_blue": "earth_fill"}.get(name, name)
    return tuple(tpl.get(key) or tpl["ink"])


def _draw_sketch(d, s, tpl):
    """Nét vẽ theo nội dung do AI phác (kind 'sk_*', toạ độ đã kẹp trong render/sketch.py)."""
    kind = s["kind"][3:]
    col = _sk_color(tpl, s.get("color"))
    fill = _sk_color(tpl, s["fill"]) if s.get("fill") else None
    seed = int(sum(v for v in (s.get("x0"), s.get("y0"), s.get("x"), s.get("y"))
                   if isinstance(v, (int, float))))
    if kind == "ellipse":
        wobble_ellipse(d, (s["x0"], s["y0"], s["x1"], s["y1"]), fill=fill, outline=col,
                       width=_w(tpl, 5), seed=seed)
    elif kind == "rect":
        if s.get("radius"):
            d.rounded_rectangle([s["x0"], s["y0"], s["x1"], s["y1"]], radius=s["radius"],
                                fill=fill, outline=col, width=_w(tpl, 5))
        else:
            if fill:
                d.rectangle([s["x0"], s["y0"], s["x1"], s["y1"]], fill=fill)
            wobble_rect(d, (s["x0"], s["y0"], s["x1"], s["y1"]), outline=col,
                        width=_w(tpl, 5), seed=seed)
    elif kind == "line":
        wobble_line(d, [tuple(p) for p in s["points"]], col, width=_w(tpl, s.get("width", 6)),
                    seed=seed + len(s["points"]))
    elif kind == "polygon":
        pts = [tuple(p) for p in s["points"]]
        if fill:
            d.polygon(pts, fill=fill)
        wobble_line(d, pts + [pts[0]], col, width=_w(tpl, 5), seed=seed + 3)
    elif kind == "arrow":
        arrow(d, (s["x0"], s["y0"]), (s["x1"], s["y1"]), fill=col, width=_w(tpl, 7))
    elif kind == "arc":
        d.arc([s["x0"], s["y0"], s["x1"], s["y1"]], s["start"], s["end"], fill=col,
              width=_w(tpl, s.get("width", 6)))
    elif kind == "text":
        fnt = font(s["size"])
        if s.get("align") == "center":
            w_ = d.textlength(s["text"], font=fnt)
            x = min(max(s["x"] - w_ / 2, 50), W - 50 - w_)
        else:
            x = min(s["x"], max(50, W - 50 - d.textlength(s["text"], font=fnt)))
        d.text((x, s["y"]), s["text"], font=fnt, fill=col)
    elif kind == "label":
        fnt = font(s["size"])
        w_ = d.textlength(s["text"], font=fnt)
        cx = min(max(s["cx"], 64 + w_ / 2), W - 64 - w_ / 2)
        _highlight(d, s["text"], fnt, cx, s["y"], tpl)


def _shape_bbox(s):
    """Khung bao gần đúng của 1 shape (để tay đi đúng chỗ đang vẽ). None = không rõ."""
    if "points" in s:
        xs = [p[0] for p in s["points"]]
        ys = [p[1] for p in s["points"]]
        return min(xs), min(ys), max(xs), max(ys)
    if all(k in s for k in ("x0", "y0", "x1", "y1")):
        return (min(s["x0"], s["x1"]), min(s["y0"], s["y1"]),
                max(s["x0"], s["x1"]), max(s["y0"], s["y1"]))
    if "text" in s and "y" in s:
        size = s.get("size", 56)
        w_ = len(s["text"]) * size * 0.55
        cx = s.get("cx", s.get("x", 90) + (0 if s.get("align") == "center" else w_ / 2))
        return cx - w_ / 2, s["y"], cx + w_ / 2, s["y"] + size * 1.2
    return None


def _draw_shape(d, s, tpl=None):
    """Vẽ 1 shape bằng màu của template (ink/accent/blue/green/highlight)."""
    tpl = tpl_or_default(tpl)
    INK = tuple(tpl["ink"]); ACCENT = tuple(tpl["accent"])
    GREEN = tuple(tpl["green"]); BLUE = tuple(tpl["blue"])
    kind = s.get("kind")
    if str(kind).startswith("sk_"):
        _draw_sketch(d, s, tpl)
    elif kind == "text":
        d.text((s.get("x", 90), s.get("y", 400)), s["text"], font=font(s.get("size", 56)),
               fill=tuple(s.get("color", INK)))
    elif kind == "sun":
        cx, cy, r = s["cx"], s["cy"], s.get("r", 90)
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=tuple(tpl["sun_fill"]),
                  outline=ACCENT, width=_w(tpl, 5))
        for k in range(8):
            a = 2 * math.pi * k / 8
            d.line([(cx + (r + 12) * math.cos(a), cy + (r + 12) * math.sin(a)),
                    (cx + (r + 38) * math.cos(a), cy + (r + 38) * math.sin(a))],
                   fill=ACCENT, width=_w(tpl, 4))
    elif kind == "earth":
        cx, cy, r = s["cx"], s["cy"], s.get("r", 150)
        wobble_ellipse(d, (cx - r, cy - r, cx + r, cy + r),
                       fill=tuple(tpl["earth_fill"]), outline=INK,
                       width=_w(tpl, 6), seed=s.get("seed", 32))
        for (x0, y0, x1, y1) in s.get("continents", []):
            wobble_ellipse(d, (x0, y0, x1, y1), fill=GREEN, outline=GREEN,
                           width=_w(tpl, 4), seed=99)
    elif kind == "moon":
        # lit = fraction of the disc that is lit, 0.0 (new) .. 1.0 (full)
        cx, cy, r, lit = s["cx"], s["cy"], s.get("r", 110), s.get("lit", 1.0)
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=tuple(tpl["moon_fill"]),
                  outline=INK, width=_w(tpl, 5))
        if lit < 1.0:
            # dark side: overlay covering (1-lit) of the disc from the left
            dark_w = int(2 * r * (1.0 - lit))
            d.ellipse([cx - r, cy - r, cx - r + dark_w, cy + r],
                      fill=tuple(tpl["moon_dark"]))
            d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=INK,
                      width=_w(tpl, 5))
        for (dx, dy, cr) in s.get("craters", [(30, -20, 12), (-35, 25, 10)]):
            d.ellipse([cx + dx - cr, cy + dy - cr, cx + dx + cr, cy + dy + cr],
                      outline=tuple(tpl["moon_dark"]), width=_w(tpl, 3))
    elif kind == "circle":
        wobble_ellipse(d, (s["x0"], s["y0"], s["x1"], s["y1"]),
                       fill=tuple(s["fill"]) if s.get("fill") else None,
                       outline=tuple(s.get("outline", INK)), width=_w(tpl, 5),
                       seed=s.get("seed", 5))
    elif kind == "rect":
        wobble_rect(d, (s["x0"], s["y0"], s["x1"], s["y1"]),
                    seed=s.get("seed", 6),
                    fill=tuple(s["fill"]) if s.get("fill") else None)
    elif kind == "line":
        wobble_line(d, [(s["x0"], s["y0"]), (s["x1"], s["y1"])],
                    tuple(s.get("color", INK)), width=_w(tpl, s.get("width", 6)),
                    seed=s.get("seed", 7))
    elif kind == "arrow":
        arrow(d, (s["x0"], s["y0"]), (s["x1"], s["y1"]),
              fill=tuple(s.get("color", ACCENT)), width=_w(tpl, s.get("width", 7)))
    elif kind == "highlight":
        _highlight(d, s["text"], font(s.get("size", 56)), s.get("cx", 540),
                   s.get("y", 700), tpl)
    elif kind == "waves":
        for k, y in enumerate(s.get("ys", (600, 680, 760))):
            wobble_line(d, [(110, y), (970, y)], tuple(s.get("color", BLUE)),
                        width=_w(tpl, 6), seed=20 + k)


def scene_groups(scene, num, tpl=None):
    """Return [(draw_fn, bbox, path_start, path_end)] like build_v2 groups_*."""
    tpl = tpl_or_default(tpl)
    INK = tuple(tpl["ink"])

    def g_title(d):
        title_group(d, scene["title"], num, tpl)

    # Tiêu đề dài (2–3 dòng) → dời/thu hình xuống dưới gạch chân, không đè chữ
    shapes = fit_below_title(scene.get("shapes", []), scene.get("title", ""))

    def g_caption(d):
        if scene.get("caption"):
            center_text(d, 1520, scene["caption"], font(62), fill=INK)

    # Nét vẽ theo nội dung (AI phác) → chia thành vài cụm theo thứ tự vẽ, tay vẽ lần lượt
    # từng cụm ở đúng chỗ của nó. Hình mẫu cũ (1 shape) giữ 1 nhóm như trước.
    n_chunks = 1 if len(shapes) < 4 else min(5, max(2, len(shapes) // 5))
    size = -(-len(shapes) // n_chunks) if shapes else 1
    chunks = [shapes[i:i + size] for i in range(0, len(shapes), size)] or [[]]
    shape_groups = []
    for ch in chunks:
        boxes = [b for b in (_shape_bbox(s) for s in ch) if b]
        if len(chunks) == 1 or not boxes:
            bbox = (70, 330, 1010, 1450)
            p0, p1 = (120, 600), (960, 1200)
        else:
            x0 = max(0, min(b[0] for b in boxes) - 12); y0 = max(0, min(b[1] for b in boxes) - 12)
            x1 = min(W, max(b[2] for b in boxes) + 12); y1 = min(H, max(b[3] for b in boxes) + 12)
            bbox = (int(x0), int(y0), int(x1), int(y1))
            p0, p1 = (x0 + 20, y0 + (y1 - y0) * 0.35), (x1 - 20, y0 + (y1 - y0) * 0.65)

        def g_shapes(d, ch=ch):
            for s in ch:
                _draw_shape(d, s, tpl)
        shape_groups.append((g_shapes, bbox, p0, p1))

    # Cảnh không có caption → không có nhóm chữ dưới (tránh tay "vẽ" một ô trống)
    cap_group = [(g_caption, (200, 1520, 880, 1700), (280, 1580), (800, 1660))] \
        if str(scene.get("caption") or "").strip() else []
    return [(g_title, (64, 64, 1016, 300), (120, 235), (960, 235))] + shape_groups + cap_group


def render_preview_frame(tpl, scene, out_path):
    """1 frame mẫu đã vẽ xong hết (dùng cho preview template).
    Trả về đường dẫn ảnh JPG."""
    tpl = tpl_or_default(tpl)
    groups = scene_groups(scene, 1, tpl)
    frame = paper_base(tpl)
    for fn, _, _, _ in groups:
        frame.alpha_composite(layer(fn))
    if tpl["hand"]:
        if tpl.get("engine") == "stream":
            from render import stream_wb
            stream_wb.paste_hand(frame, (900, 1600))
        else:
            B.paste_hand(frame, (980, 1780))
    frame.convert("RGB").save(out_path, quality=88)
    return out_path


def render_scene(idx, scene, audio_path, out_path, workdir, tpl=None):
    tpl = tpl_or_default(tpl)
    groups = scene_groups(scene, idx + 1, tpl)
    layers = [layer(fn) for fn, _, _, _ in groups]
    base = paper_base(tpl)
    cum = [base]
    for lay in layers:
        nxt = cum[-1].copy()
        nxt.alpha_composite(lay)
        cum.append(nxt)
    seg_dur = round(audio_dur(audio_path) + 0.5, 2)
    n = len(groups)
    # Nhiều cụm hình (nét AI phác) → rút ngắn đoạn tay di chuyển giữa các cụm
    trans, end_glide = min(0.35, seg_dur * 0.25 / max(1, n - 1)), 0.5
    draw_each = (seg_dur - trans * (n - 1) - end_glide) / n
    segs = []
    for gi in range(n):
        segs.append(("draw", gi, int(round(draw_each * FPS)), groups[gi][2], groups[gi][3]))
        if gi < n - 1:
            segs.append(("move", gi, int(round(trans * FPS)), groups[gi][3], groups[gi + 1][2]))
    segs.append(("move", n - 1, int(round(end_glide * FPS)), groups[-1][3], (980, 1780)))
    total_frames = int(round(seg_dur * FPS))
    have = sum(s[2] for s in segs)
    if have < total_frames:
        segs[-1] = (segs[-1][0], segs[-1][1], segs[-1][2] + (total_frames - have), segs[-1][3], segs[-1][4])
    elif have > total_frames:
        segs[-1] = (segs[-1][0], segs[-1][1], segs[-1][2] - (have - total_frames), segs[-1][3], segs[-1][4])
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-i", audio_path, "-vf", "scale=1080:1920",
           "-af", f"apad,atrim=0:{seg_dur}",
           "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
           "-r", "30", "-t", str(seg_dur), out_path]
    from render import jobctl
    p = jobctl.popen(cmd, stdin=subprocess.PIPE, cwd=workdir)
    frame_no = 0
    for kind, gi, nf, p0, p1 in segs:
        for k in range(nf):
            if frame_no % 12 == 0 and jobctl.is_cancelled():
                p.kill()
                jobctl.done(p)
                raise jobctl.Cancelled()
            t = (k + 0.5) / max(1, nf)
            if kind == "draw":
                e = t * t * (3 - 2 * t)
                tip = (p0[0] + (p1[0] - p0[0]) * e, p0[1] + (p1[1] - p0[1]) * e)
                tip = (tip[0], tip[1] + math.sin(frame_no * 0.9) * 3)
                frame = cum[gi].copy()
                bbox = groups[gi][1]
                mask_x = int(bbox[0] + (bbox[2] - bbox[0]) * e)
                mask = Image.new("L", (W, H), 0)
                md = ImageDraw.Draw(mask)
                md.rectangle([0, 0, mask_x, H], fill=255)
                lay = layers[gi].copy()
                alpha = lay.getchannel("A")
                lay.putalpha(ImageChops.multiply(alpha, mask))
                frame.alpha_composite(lay)
            else:
                prog = (k + 0.5) / max(1, nf)
                tip = (p0[0] + (p1[0] - p0[0]) * prog, p0[1] + (p1[1] - p0[1]) * prog)
                frame = cum[gi + 1].copy() if gi + 1 < len(cum) else cum[-1].copy()
            if tpl["hand"]:
                B.paste_hand(frame, tip)
            p.stdin.write(frame.convert("RGB").tobytes())
            frame_no += 1
    p.stdin.close()
    p.wait()
    jobctl.done(p)
    jobctl.check()
    assert p.returncode == 0, f"ffmpeg scene {idx + 1} failed rc={p.returncode}"
    return seg_dur


def render_project(project_dir, scenes, audio_paths, out_path, tpl=None, on_scene=None):
    """Render 6 scenes then concat. Returns (durations, out_path).
    on_scene(i): cảnh thứ i (0-based) đã có đoạn mp4 segs/sNN.mp4 — giao diện xem được ngay."""
    tpl = tpl_or_default(tpl)
    segs_dir = os.path.join(project_dir, "segs")
    os.makedirs(segs_dir, exist_ok=True)
    durations = []
    seg_files = []
    scene_fn = render_scene
    if tpl.get("engine") == "stream":   # template t9 kiểu whiteboard-video (render/stream_wb.py)
        from render import stream_wb
        scene_fn = stream_wb.render_scene
    for i, scene in enumerate(scenes):
        seg = os.path.join(segs_dir, f"s{i + 1:02d}.mp4")
        durations.append(scene_fn(i, scene, audio_paths[i], seg, project_dir, tpl))
        seg_files.append(seg)
        if on_scene:
            on_scene(i)
    list_path = os.path.join(segs_dir, "list.txt")
    with open(list_path, "w") as f:
        for s in seg_files:
            f.write(f"file '{s}'\n")
    from render import jobctl
    jobctl.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0",
                    "-i", list_path, "-c:v", "libx264", "-preset", "medium", "-crf", "20",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
                    "-ar", "44100", "-ac", "2", "-f", "mp4", out_path + ".part"], check=True)
    # Ghi ra file tạm rồi mới thay: bấm "Dừng" giữa lúc ghép không làm hỏng video cũ
    os.replace(out_path + ".part", out_path)
    return durations, out_path
