"""Ảnh của người dùng cho từng cảnh (v3.4, Hoang 17/11/2026: "nên có thêm nơi để tôi upload ảnh").

Kho ảnh giấy phép tự do (photo.py) không có ảnh của nhiều người/sự kiện thời sự, nên Hoang tự chọn ảnh và tải lên
cho cảnh nào đó. Cảnh có ảnh tải lên được dựng bằng engine ảnh thật (phong cách ảnh thật của cảnh nếu có, không thì
`p_doc`) với đúng các ảnh đó — không tra cứu, không AI chọn ảnh. Người tải lên tự chịu trách nhiệm về quyền dùng ảnh;
dòng "Nguồn" họ nhập được in ở góc khung hình và thêm vào caption khi đăng (qua qc.json.photo_credits).

Lưu: data/projects/<id>/photo/user/sNN-<hex>.jpg + photo/user.json {"<n>": [{id, file, w, h, credit, label}]}.
Đánh số theo số cảnh (1..): sửa kịch bản mà đổi thứ tự cảnh thì ảnh vẫn ở số cảnh cũ.
"""
import io
import json
import os
import secrets

from PIL import Image, ImageOps

MAX_MB = 15
MAX_PER_SCENE = 3
MAX_SIDE = 1600
MIN_SIDE = 300


def _meta_path(pdir):
    return os.path.join(pdir, "photo", "user.json")


def load(pdir):
    try:
        with open(_meta_path(pdir), encoding="utf-8") as f:
            d = json.load(f)
        return {str(k): v for k, v in d.items() if isinstance(v, list) and v}
    except (OSError, ValueError, AttributeError):
        return {}


def _save(pdir, meta):
    p = _meta_path(pdir)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".part", "w", encoding="utf-8") as f:
        json.dump({k: v for k, v in meta.items() if v}, f, ensure_ascii=False)
    os.replace(p + ".part", p)


def add(pdir, scene, data, credit="", label=""):
    """Thêm 1 ảnh cho cảnh `scene` (từ 1). Trả item mới; ValueError (tiếng Việt) khi ảnh không dùng được."""
    scene = int(scene)
    if scene < 1:
        raise ValueError("Số cảnh không hợp lệ")
    if not data:
        raise ValueError("Chưa có file ảnh")
    if len(data) > MAX_MB * 1048576:
        raise ValueError(f"Ảnh quá lớn (tối đa {MAX_MB} MB)")
    meta = load(pdir)
    lst = meta.get(str(scene), [])
    if len(lst) >= MAX_PER_SCENE:
        raise ValueError(f"Mỗi cảnh tối đa {MAX_PER_SCENE} ảnh — xoá bớt ảnh cũ trước")
    try:
        im = Image.open(io.BytesIO(data))
        im = ImageOps.exif_transpose(im)
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            bg = Image.new("RGB", im.size, (255, 255, 255))
            bg.paste(im, mask=im.getchannel("A"))
            im = bg
        im = im.convert("RGB")
    except Exception:
        raise ValueError("Không đọc được file ảnh (dùng JPG, PNG hoặc WEBP)")
    if min(im.size) < MIN_SIDE:
        raise ValueError(f"Ảnh quá nhỏ ({im.width}×{im.height}) — cạnh ngắn cần ít nhất {MIN_SIDE} px")
    im.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
    fid = secrets.token_hex(4)
    rel = os.path.join("photo", "user", f"s{scene:02d}-{fid}.jpg")
    path = os.path.join(pdir, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    im.save(path + ".part", "JPEG", quality=90)
    os.replace(path + ".part", path)
    item = {"id": fid, "file": rel, "w": im.width, "h": im.height,
            "credit": " ".join(str(credit or "").split())[:80], "label": " ".join(str(label or "").split())[:48]}
    lst.append(item)
    meta[str(scene)] = lst
    _save(pdir, meta)
    return item


def delete(pdir, scene, fid):
    meta = load(pdir)
    lst = meta.get(str(scene), [])
    keep = [x for x in lst if x.get("id") != fid]
    if len(keep) == len(lst):
        raise KeyError(fid)
    for x in lst:
        if x.get("id") == fid:
            try:
                os.remove(os.path.join(pdir, x["file"]))
            except OSError:
                pass
    meta[str(scene)] = keep
    _save(pdir, meta)


def arts(pdir, scenes):
    """{n: art} cho các cảnh (1..len(scenes)) có ảnh tải lên — cùng dạng art của photo.make_batch."""
    out = {}
    for k, lst in load(pdir).items():
        try:
            n = int(k)
        except ValueError:
            continue
        if not 1 <= n <= len(scenes):
            continue
        shots = []
        for x in lst:
            if not os.path.exists(os.path.join(pdir, x.get("file", ""))):
                continue
            cr = x.get("credit") or ""
            shots.append({"file": x["file"], "w": x.get("w", 1), "h": x.get("h", 1), "focus": [0.5, 0.4],
                          "label": x.get("label") or "", "at": 0.0, "subject": "ảnh người dùng tải lên",
                          "credit": {"author": cr, "license": "", "source": "", "user": True}})
        if not shots:
            continue
        for i, s in enumerate(shots):   # ảnh rải đều theo lời đọc
            s["at"] = round(0.75 * i / len(shots), 3)
        sc = scenes[n - 1] or {}
        out[n] = {"heading": (sc.get("caption") or sc.get("title") or "")[:60], "keywords": [],
                  "user_photos": True, "photo": {"shots": shots}}
    return out
