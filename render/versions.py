"""Các bản video cũ (v2.3, Hoang 13/11/2026: "Tạo lại video" không được thay mất video cũ).

Trước khi một lượt dựng ghi video mới, bản đang có được chụp vào
data/projects/<id>/versions/<vid>/ : video.mp4 + video_voice.mp4 (hard link — không tốn thêm
dung lượng, vì mọi bước dựng ghi .part rồi os.replace nên file cũ không bị ghi đè tại chỗ;
ổ không hỗ trợ link thì chép), qc.json, frames/, ảnh bìa (chép), meta.json.
Nếu lượt dựng dừng/lỗi trước khi thay video → bản chụp bị bỏ (video hiện tại vẫn là nó).
"Dùng lại bản này" = đổi chỗ: bản hiện tại thành một bản cũ, bản được chọn thành video chính.
"""
import json
import os
import shutil
import time

VDIR = "versions"
BIG = ("video.mp4", "video_voice.mp4")
SMALL = ("qc.json", "cover_9x16.jpg", "cover_16x9.jpg", "cover.json")


def _root(pdir):
    return os.path.join(pdir, VDIR)


def _link_or_copy(src, dst):
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def _sig(path):
    st = os.stat(path)
    return [st.st_dev, st.st_ino, st.st_size, st.st_mtime]


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def snapshot(pdir, extra=None):
    """Chụp video hiện tại vào versions/. Trả về id bản chụp, hoặc None nếu chưa có video."""
    video = os.path.join(pdir, "video.mp4")
    if not os.path.isfile(video):
        return None
    sig = _sig(video)
    # Bản mới nhất đã là đúng file này (vd lượt dựng trước bị tắt server giữa chừng) → không chụp lại
    for v in list_versions(pdir, include_current=True):
        if v.get("sig", [None, None])[:3] == sig[:3]:
            return None
    os.makedirs(_root(pdir), exist_ok=True)
    vid = time.strftime("%Y%m%d-%H%M%S", time.localtime(sig[3]))
    n = 1
    while os.path.exists(os.path.join(_root(pdir), vid if n == 1 else f"{vid}-{n}")):
        n += 1
    vid = vid if n == 1 else f"{vid}-{n}"
    tmp = os.path.join(_root(pdir), "." + vid + ".part")
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(os.path.join(tmp, "frames"))
    for name in BIG:
        p = os.path.join(pdir, name)
        if os.path.isfile(p):
            _link_or_copy(p, os.path.join(tmp, name))
    for name in SMALL:
        p = os.path.join(pdir, name)
        if os.path.isfile(p):
            shutil.copy2(p, os.path.join(tmp, name))
    fdir = os.path.join(pdir, "frames")
    if os.path.isdir(fdir):
        for f in os.listdir(fdir):
            if f.startswith("frame") and f.endswith(".jpg"):
                shutil.copy2(os.path.join(fdir, f), os.path.join(tmp, "frames", f))
    qc = _read_json(os.path.join(pdir, "qc.json")) or {}
    if qc.get("job_id"):  # lần dựng thật sự tạo ra video này (ghi từ v2.3)
        extra = dict(extra or {}, job_id=qc["job_id"])
    meta = dict(extra or {}, id=vid, made_at=sig[3], archived_at=time.time(),
                size=sig[2], sig=sig)
    with open(os.path.join(tmp, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
    os.rename(tmp, os.path.join(_root(pdir), vid))
    return vid


def discard_if_unchanged(pdir, vid):
    """Sau lượt dựng: nếu video.mp4 vẫn là bản đã chụp (dựng lỗi/dừng trước khi thay) → xoá bản chụp."""
    if not vid:
        return False
    d = os.path.join(_root(pdir), vid)
    meta = _read_json(os.path.join(d, "meta.json")) or {}
    video = os.path.join(pdir, "video.mp4")
    try:
        same = _sig(video)[:3] == (meta.get("sig") or [])[:3] and \
            abs(_sig(video)[3] - meta["sig"][3]) < 1e-3
    except (OSError, KeyError, IndexError, TypeError):
        same = False
    if same:
        shutil.rmtree(d, ignore_errors=True)
    return same


def _entry(pdir, vid, rel):
    d = os.path.join(_root(pdir), vid)
    meta = _read_json(os.path.join(d, "meta.json"))
    if not meta or not os.path.isfile(os.path.join(d, "video.mp4")):
        return None
    qc = _read_json(os.path.join(d, "qc.json")) or {}
    base = f"{rel}/{VDIR}/{vid}"
    frames = sorted((f for f in os.listdir(os.path.join(d, "frames")) if f.endswith(".jpg")),
                    key=lambda f: int("".join(c for c in f if c.isdigit()) or 0)) \
        if os.path.isdir(os.path.join(d, "frames")) else []
    info = qc.get("info") or {}
    return {
        "id": vid, "made_at": meta.get("made_at"), "archived_at": meta.get("archived_at"),
        "size": meta.get("size"), "sig": meta.get("sig"),
        "title": meta.get("title"), "job_id": meta.get("job_id"),
        "build_summary": meta.get("build_summary"),
        "duration_s": info.get("duration_s"), "qc_ok": qc.get("ok"),
        "renderer": qc.get("renderer") or "local", "template_name": qc.get("template_name"),
        "stick_style": qc.get("stick_style"), "voice_status": qc.get("voice_status"),
        "music": (qc.get("music") or {}).get("title"), "word_count": qc.get("word_count"),
        "scene_count": len(qc.get("scene_durations") or []) or len(frames),
        "video": f"{base}/video.mp4",
        "poster": f"{base}/frames/{frames[0]}" if frames else (
            f"{base}/cover_9x16.jpg" if os.path.isfile(os.path.join(d, "cover_9x16.jpg")) else None),
        "frames": [f"{base}/frames/{f}" for f in frames],
    }


def list_versions(pdir, rel=None, include_current=False):
    """Các bản cũ, mới nhất trước. Ẩn bản trùng với video hiện tại (đang dựng dở)."""
    root = _root(pdir)
    if not os.path.isdir(root):
        return []
    rel = rel or ""
    try:
        cur = _sig(os.path.join(pdir, "video.mp4"))
    except OSError:
        cur = None
    out = []
    for vid in os.listdir(root):
        if vid.startswith(".") or not os.path.isdir(os.path.join(root, vid)):
            continue
        e = _entry(pdir, vid, rel)
        if not e:
            continue
        if not include_current and cur and (e.get("sig") or [])[:3] == cur[:3]:
            continue
        out.append(e)
    out.sort(key=lambda e: (e.get("made_at") or 0, e["id"]), reverse=True)
    return out


def _check_id(vid):
    if not vid or "/" in vid or "\\" in vid or vid.startswith("."):
        raise ValueError("Mã bản video không hợp lệ")


def restore(pdir, vid, extra=None):
    """Đổi chỗ: chụp video hiện tại thành bản cũ, đưa bản `vid` lên làm video chính.
    Trả về qc.json của bản được dùng lại (có thể None với video rất cũ)."""
    _check_id(vid)
    d = os.path.join(_root(pdir), vid)
    if not os.path.isfile(os.path.join(d, "video.mp4")):
        raise FileNotFoundError("Không tìm thấy bản video này")
    snapshot(pdir, extra)
    for name in BIG:
        src, dst = os.path.join(d, name), os.path.join(pdir, name)
        if os.path.isfile(src):
            _link_or_copy(src, dst + ".part")
            os.replace(dst + ".part", dst)
        elif os.path.exists(dst):
            os.remove(dst)  # bản cũ không có bản chỉ-giọng → đừng ghép nhạc từ giọng của video khác
    for name in SMALL:
        src, dst = os.path.join(d, name), os.path.join(pdir, name)
        if os.path.isfile(src):
            shutil.copy2(src, dst + ".part")
            os.replace(dst + ".part", dst)
        elif os.path.exists(dst):
            os.remove(dst)  # ảnh bìa/QC của video kia không khớp bản này
    fdir = os.path.join(pdir, "frames")
    os.makedirs(fdir, exist_ok=True)
    for f in os.listdir(fdir):
        if f.startswith("frame") and f.endswith(".jpg"):
            os.remove(os.path.join(fdir, f))
    if os.path.isdir(os.path.join(d, "frames")):
        for f in os.listdir(os.path.join(d, "frames")):
            shutil.copy2(os.path.join(d, "frames", f), os.path.join(fdir, f))
    qc = _read_json(os.path.join(pdir, "qc.json"))
    shutil.rmtree(d, ignore_errors=True)  # giờ nó là video chính, không còn là bản cũ
    return qc


def delete(pdir, vid):
    _check_id(vid)
    d = os.path.join(_root(pdir), vid)
    if not os.path.isdir(d):
        raise FileNotFoundError("Không tìm thấy bản video này")
    shutil.rmtree(d)
