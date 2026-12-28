"""Ảnh bìa quảng cáo cho video (Hoang, 10/11/2026).

Hai cỡ: dọc 9:16 (1080×1920 — Reels/Shorts/TikTok) và ngang 16:9 (1280×720 — thumbnail YouTube,
ảnh chia sẻ link). Hình minh hoạ lấy từ khung cuối của một cảnh trong video (lúc đã vẽ xong),
cắt gọn vùng hình vẽ; chữ do admin sửa trong app. Lưu ở data/projects/<id>/cover_9x16.jpg,
cover_16x9.jpg và cover.json {opts, uploaded}. Admin cũng có thể tải ảnh tự làm lên thay.
"""
import io
import json
import os
import subprocess
import tempfile

from PIL import Image, ImageChops, ImageDraw

from render.drawkit import font

SIZES = {"v": (1080, 1920, "cover_9x16.jpg"), "h": (1280, 720, "cover_16x9.jpg")}
KEYS = ("tag", "line1", "line2", "banner1", "banner2", "question")
MAX_UPLOAD_MB = 15

INK = (40, 42, 40)
ORANGE = (214, 92, 38)
RED = (196, 48, 42)
YELLOW = (250, 214, 60)
WHITE = (255, 255, 255)
PAPER = (242, 235, 214)


def _load(pdir):
    try:
        with open(os.path.join(pdir, "cover.json"), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(pdir, d):
    tmp = os.path.join(pdir, "cover.json.part")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
    os.replace(tmp, os.path.join(pdir, "cover.json"))


def _split_title(title):
    """Tiêu đề → 2 dòng gần bằng nhau (dòng 2 tô màu nhấn)."""
    w = (title or "").strip().rstrip("?").upper().split()
    if len(w) < 4:
        return " ".join(w), ""
    best = min(range(1, len(w)), key=lambda i: abs(len(" ".join(w[:i])) - len(" ".join(w[i:]))))
    return " ".join(w[:best]), " ".join(w[best:]) + ("?" if (title or "").strip().endswith("?") else "")


def default_opts(title, tag, scenes):
    l1, l2 = _split_title(title)
    return {"tag": tag, "line1": l1, "line2": l2, "banner1": "", "banner2": "",
            "question": "", "scene": 1 if scenes else 0}


def norm_opts(o, n_scenes):
    o = o if isinstance(o, dict) else {}
    out = {k: str(o.get(k) or "").strip()[:80] for k in KEYS}
    try:
        s = int(o.get("scene") or 1)
    except (TypeError, ValueError):
        s = 1
    out["scene"] = max(1, min(s, n_scenes)) if n_scenes else 0
    return out


def state(pdir, base, defaults, n_scenes):
    d = _load(pdir)
    files = {}
    for k, (w, h, name) in SIZES.items():
        p = os.path.join(pdir, name)
        if os.path.exists(p):
            files[k] = {"url": "/files/" + os.path.relpath(p, base).replace(os.sep, "/")
                        + f"?v={int(os.path.getmtime(p))}",
                        "name": name, "size": f"{w}×{h}",
                        "uploaded": bool((d.get("uploaded") or {}).get(k))}
    opts = norm_opts(d.get("opts") or defaults, n_scenes)
    return {"opts": opts, "saved": bool(d.get("opts")), "files": files, "scenes": n_scenes}


# ---------- hình minh hoạ ----------

def scene_art(video, durations, scene):
    """Khung cuối cảnh `scene` (đã vẽ xong) → cắt sát vùng hình vẽ giữa tiêu đề và caption."""
    t = max(0.0, sum(durations[:scene]) - 0.15) if durations else 1.0
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "f.png")
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", f"{t:.2f}", "-i", video,
                        "-frames:v", "1", out], check=True, timeout=60)
        fr = Image.open(out).convert("RGB")
    fr.load()
    W, H = fr.size
    box = (int(W * 0.03), int(H * 0.2), int(W * 0.97), int(H * 0.77))  # dưới gạch tiêu đề, trên caption
    area = fr.crop(box)
    bg = Image.new("RGB", area.size, area.getpixel((2, 2)))
    diff = ImageChops.difference(area, bg).convert("L").point(lambda v: 255 if v > 40 else 0)
    bb = diff.getbbox()
    if bb:
        pad = 24
        bb = (max(0, bb[0] - pad), max(0, bb[1] - pad),
              min(area.width, bb[2] + pad), min(area.height, bb[3] + pad))
        area = area.crop(bb)
    return area, fr.getpixel((5, 5))


def _fit(d, txt, size, maxw, minsize):
    while size > minsize and d.textlength(txt, font=font(size)) > maxw:
        size -= 2
    return size


def _wrap(d, txt, size, maxw):
    lines, cur = [], ""
    for w in txt.split():
        t = (cur + " " + w).strip()
        if cur and d.textlength(t, font=font(size)) > maxw:
            lines.append(cur)
            cur = w
        else:
            cur = t
    return lines + ([cur] if cur else [])


def _lines(d, txt, size, maxw, minsize):
    """Một dòng chữ: thu nhỏ cho vừa; vẫn dài quá thì xuống dòng."""
    if not txt:
        return [], size
    s = _fit(d, txt, size, maxw, minsize)
    return (_wrap(d, txt, s, maxw) if d.textlength(txt, font=font(s)) > maxw else [txt]), s


def _paste_fit(im, art, box):
    x0, y0, x1, y1 = box
    if x1 - x0 < 50 or y1 - y0 < 50:
        return
    r = min((x1 - x0) / art.width, (y1 - y0) / art.height)
    a = art.resize((max(1, int(art.width * r)), max(1, int(art.height * r))), Image.LANCZOS)
    im.paste(a, (x0 + (x1 - x0 - a.width) // 2, y0 + (y1 - y0 - a.height) // 2))


def _tag(d, x, y, txt, size, align_center, W=None):
    tw = d.textlength(txt, font=font(size))
    pad, hh = size * 0.75, size * 1.75
    x0 = W / 2 - tw / 2 - pad if align_center else x
    d.rounded_rectangle((x0, y, x0 + tw + 2 * pad, y + hh), hh / 2, fill=INK)
    d.text((x0 + pad, y + (hh - size) / 2 - size * 0.08), txt, font=font(size), fill=PAPER)
    return y + hh


def draw_vertical(o, art, paper):
    W, H = SIZES["v"][:2]
    im = Image.new("RGB", (W, H), paper)
    d = ImageDraw.Draw(im)
    y = 70
    if o["tag"]:
        y = _tag(d, 0, y, o["tag"].upper(), 40, True, W) + 30
    for key, col in (("line1", INK), ("line2", ORANGE)):
        ls, s = _lines(d, o[key], 130, W - 80, 84)
        for ln in ls:
            d.text(((W - d.textlength(ln, font=font(s))) / 2, y), ln, font=font(s), fill=col)
            y += s * 1.12
    top = int(y) + 30
    # phần dưới: dải cảnh báo + câu hỏi, xếp từ đáy lên
    bottom = H - 60
    if o["question"]:
        ls, s = _lines(d, o["question"], 64, W - 100, 44)
        bottom -= int(len(ls) * s * 1.2)
        qy = bottom
        for ln in ls:
            d.text(((W - d.textlength(ln, font=font(s))) / 2, qy), ln, font=font(s), fill=INK)
            qy += s * 1.2
        bottom -= 40
    if o["banner1"] or o["banner2"]:
        rows = []
        for key, col in (("banner1", WHITE), ("banner2", YELLOW)):
            ls, s = _lines(d, o[key], 80, W - 100, 54)
            rows += [(ln, s, col) for ln in ls]
        bh = int(sum(s * 1.17 for _, s, _ in rows) + 56)
        by = bottom - bh
        d.rectangle((0, by, W, by + bh), fill=RED)
        ty = by + 28
        for ln, s, col in rows:
            d.text(((W - d.textlength(ln, font=font(s))) / 2, ty), ln, font=font(s), fill=col)
            ty += s * 1.17
        bottom = by
    if art is not None:
        _paste_fit(im, art, (50, top, W - 50, bottom - 30))
    return im


def draw_horizontal(o, art, paper):
    W, H = SIZES["h"][:2]
    im = Image.new("RGB", (W, H), paper)
    d = ImageDraw.Draw(im)
    x, tw = 50, 640
    has_art = art is not None
    if not has_art:
        tw = W - 100
    # ước lượng chiều cao khối chữ để căn giữa theo chiều dọc
    blocks = []
    if o["tag"]:
        blocks.append(("tag", o["tag"].upper(), 30, INK))
    for key, size, col in (("line1", 82, INK), ("line2", 96, ORANGE)):
        ls, s = _lines(d, o[key], size, tw, 52)
        blocks += [("t", ln, s, col) for ln in ls]
    ban = []
    for key, col in (("banner1", WHITE), ("banner2", YELLOW)):
        ls, s = _lines(d, o[key], 64, tw - 20, 42)
        ban += [(ln, s, col) for ln in ls]
    q, qs = _lines(d, o["question"], 48, tw, 34)
    total = sum((s * 1.8 + 30) if k == "tag" else s * 1.18 for k, _, s, _ in blocks)
    total += (sum(s * 1.17 for _, s, _ in ban) + 70) if ban else 0
    total += len(q) * qs * 1.25 + (20 if q else 0)
    y = max(30, (H - total) / 2)
    for k, txt, s, col in blocks:
        if k == "tag":
            y = _tag(d, x, y, txt, s, False) + 30
        else:
            d.text((x, y), txt, font=font(s), fill=col)
            y += s * 1.18
    if ban:
        y += 25
        bh = sum(s * 1.17 for _, s, _ in ban) + 30
        d.rectangle((0, y, x + tw - 20, y + bh), fill=RED)
        ty = y + 15
        for ln, s, col in ban:
            d.text((x, ty), ln, font=font(s), fill=col)
            ty += s * 1.17
        y += bh + 25
    for ln in q:
        d.text((x, y + 10), ln, font=font(qs), fill=INK)
        y += qs * 1.25
    if has_art:
        _paste_fit(im, art, (x + tw + 10, 30, W - 30, H - 30))
    return im


def make(pdir, video, durations, opts):
    """Vẽ lại cả 2 ảnh theo opts, lưu cover.json (ảnh tải lên trước đó bị thay)."""
    art, paper = (None, PAPER)
    if opts.get("scene") and video and os.path.exists(video):
        art, paper = scene_art(video, durations, opts["scene"])
    for k, draw in (("v", draw_vertical), ("h", draw_horizontal)):
        im = draw(opts, art, paper)
        p = os.path.join(pdir, SIZES[k][2])
        im.save(p + ".part.jpg", quality=92)
        os.replace(p + ".part.jpg", p)
    _save(pdir, {"opts": opts, "uploaded": {}})


def upload(pdir, kind, data):
    """Ảnh admin tự làm (PNG/JPG/WebP) → cắt giữa cho đúng tỉ lệ, đổi về đúng cỡ, ghi đè ảnh cỡ đó."""
    if kind not in SIZES:
        raise ValueError("Cỡ ảnh không hợp lệ (v = dọc 9:16, h = ngang 16:9)")
    if not data:
        raise ValueError("File trống")
    if len(data) > MAX_UPLOAD_MB * 1048576:
        raise ValueError(f"Ảnh quá lớn (tối đa {MAX_UPLOAD_MB} MB)")
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
    except Exception:
        raise ValueError("Không đọc được file ảnh (dùng PNG, JPG hoặc WebP)")
    W, H, name = SIZES[kind]
    im = im.convert("RGB")
    r = max(W / im.width, H / im.height)
    im = im.resize((max(W, round(im.width * r)), max(H, round(im.height * r))), Image.LANCZOS)
    x, y = (im.width - W) // 2, (im.height - H) // 2
    im = im.crop((x, y, x + W, y + H))
    p = os.path.join(pdir, name)
    im.save(p + ".part.jpg", quality=92)
    os.replace(p + ".part.jpg", p)
    d = _load(pdir)
    d.setdefault("uploaded", {})[kind] = True
    _save(pdir, d)
