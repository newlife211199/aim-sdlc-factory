"""Ảnh thật (engine "photo" của bộ dựng Hoạt hình, v3.3 — Hoang 17/11/2026: "AI lên mạng tra cứu lấy thông
tin liên quan như ảnh đưa vào video, để video không bị một màu giống AI").

Mỗi cảnh đi 3 bước (art.make gọi `make_batch` cho từng nhóm cảnh, các nhóm chạy song song):
  1. TRA CỨU — `claude -p` có WebSearch/WebFetch (chỉ đọc web) đọc lời đọc, tra tên chính xác của người / nơi /
     loài / thiết bị được nhắc, rồi trả mỗi cảnh 1–3 "shot": cần thấy gì (tiếng Việt), từ khoá tìm ảnh (tiếng Anh),
     nhãn ngắn in lên ảnh (chỉ khi chắc chắn), lúc ảnh hiện.
  2. TÌM ẢNH — máy (không phải AI) tìm trong kho ảnh có GIẤY PHÉP TỰ DO: Wikimedia Commons (CC0 / PD / CC BY /
     CC BY-SA), Openverse (lọc sẵn cc0, pdm, by, by-sa — không lấy NC/ND) và kho NASA (shot vũ trụ). Không lấy ảnh
     Google/báo chí (có bản quyền). Ảnh tải về data/projects/<id>/photo/cand/ (≤ 1600 px, JPEG).
  3. CHỌN ẢNH — Claude NHÌN lưới ứng viên của từng shot (vision), chọn ảnh đúng chủ thể hoặc 0 = không ảnh nào đạt,
     kèm tâm chủ thể (để cắt khung dọc, zoom chậm vào đó).
Cảnh không có ảnh nào đạt → art.make cho cảnh đó dùng chữ động (m_kinetic) và job ghi rõ.
Ghi nguồn: mỗi ảnh mang {author, license, source, url}; dòng nguồn nhỏ hiện dưới khung hình, và qc.json.photo_credits
được backend thêm vào cuối caption khi đăng (CC BY / BY-SA bắt buộc ghi tác giả + giấy phép).

Dựng: PhotoScene có cùng giao diện với lớp người que (draw(frame, t, t_end)) — hàm thuần theo t. 3 bố cục
(`photo_layout` của phong cách): doc (ảnh phủ kín / ảnh ngang trên nền mờ, Ken Burns, chuyển mờ), scrap (ảnh in
polaroid rơi xuống giấy, chồng lên nhau), card (thẻ ảnh bo góc trên nền tối, trượt ngang).
"""
import hashlib
import html
import json
import math
import os
import re
import threading
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFilter, ImageOps

from render import voicetags
from render.stickman import physics as PHY
from render.stickman import styles as S

W, H = 1080, 1920
UA = "VideoToolFactory/1.0 (local single-user video tool; urllib)"
TIMEOUT_S = 900          # tra cứu web chậm hơn vẽ
BATCH = 3                # cảnh mỗi lần tra cứu
MAX_CAND = 9             # ứng viên mỗi shot (lưới 3×3)
MAX_BYTES = 15_000_000
MAX_SIDE = 1600
MIN_SIDE = 480
NET_SEM = threading.Semaphore(6)   # lịch sự với kho ảnh: tối đa 6 yêu cầu cùng lúc


class PhotoError(ValueError):
    pass


# ---------------- 1. tra cứu (Claude + WebSearch) ----------------

SCHEMA = {"type": "object", "properties": {"scenes": {"type": "array", "items": {
    "type": "object", "properties": {
        "scene": {"type": "integer"},
        "heading": {"type": "string"},
        "keywords": {"type": "array", "items": {"type": "string"}},
        "mood": {"type": "string", "enum": ["curious", "tense", "sad", "warm", "joyful", "reveal", "calm", "neutral"]},
        "shots": {"type": "array", "items": {"type": "object", "properties": {
            "subject": {"type": "string"},
            "queries": {"type": "array", "items": {"type": "string"}},
            "space": {"type": "boolean"},
            "label": {"type": "string"},
            "at": {"type": "number"}},
            "required": ["subject", "queries", "at"]}}},
    "required": ["scene", "heading", "shots"]}}}, "required": ["scenes"]}

SYSTEM = """Bạn là biên tập viên hình ảnh của một kênh video khoa học dọc 9:16 tiếng Việt. Video này dùng ẢNH THẬT
(ảnh chụp, ảnh tư liệu, ảnh khoa học) thay cho hình AI vẽ, để video có chất liệu thật, không đơn điệu.
Với mỗi cảnh, quyết định cần những ảnh nào và viết từ khoá để MÁY tìm trong kho ảnh có giấy phép tự do
(Wikimedia Commons, Openverse/Flickr CC, NASA). Bạn KHÔNG cần tự tìm đường link ảnh.

Quy trình:
1. Đọc lời đọc từng cảnh.
2. Khi cảnh nói về một thứ CỤ THỂ (người, địa danh, sự kiện, loài, thiết bị, thí nghiệm, công trình, hiện tượng)
   mà bạn chưa chắc tên chính xác hay hình dạng, dùng WebSearch để tra tên tiếng Anh/Latin chuẩn, năm, nơi.
   Tra có chừng mực: cả lượt khoảng 1–2 lần tìm mỗi cảnh; cảnh hiển nhiên (con mèo, mặt trời…) thì không tra.
3. Trả về các shot cho mỗi cảnh.

Luật shot:
- Khoảng 1 ảnh cho mỗi 5 giây lời đọc (lời đọc ≈ 2,5 từ/giây), ít nhất 1, nhiều nhất 3.
- subject: tiếng Việt, mô tả CỤ THỂ ảnh phải thấy gì để người chọn ảnh đối chiếu, VD "chân dung Marie Curie",
  "vành đai Sao Thổ chụp từ tàu Cassini", "hồng cầu dưới kính hiển vi điện tử".
- queries: 2–4 cụm từ khoá TIẾNG ANH (kho ảnh chủ yếu tiếng Anh), mỗi cụm 1–5 từ, danh từ CỤ THỂ nhìn thấy
  được, xếp từ cụ thể nhất tới chung nhất: ["Marie Curie laboratory", "Marie Curie portrait", "radium"].
  Loài: thêm tên Latin. Không dùng từ trừu tượng (concept, idea, importance), không viết "photo of", "image".
- Ý trừu tượng (cảm xúc, khái niệm, lời khuyên) → chọn vật/cảnh CỤ THỂ tượng trưng chụp được
  (VD "trí nhớ" → "human brain MRI", "old photo album"; "thời gian" → "hourglass").
- space: true khi ảnh thuộc thiên văn, vũ trụ, Trái Đất nhìn từ không gian, tên lửa, hàng không.
- label: tuỳ chọn, ≤ 6 từ tiếng Việt in lên ảnh (tên người / địa danh / năm). CHỈ ghi khi chắc chắn đúng
  (có trong lời đọc hoặc bạn đã tra) — không chắc thì để chuỗi rỗng. Không bịa năm, số, tên.
- at: 0–0.85 = lúc ảnh hiện theo phần lời đã đọc. Ảnh đầu at = 0; ảnh sau hiện đúng lúc lời đọc nhắc tới nó;
  hai ảnh cách nhau ít nhất 0.25.
- Các cảnh liền nhau nên khác nhau về chủ thể / góc nhìn (đừng 3 cảnh liền đều là chân dung một người).

heading: tiêu đề cảnh ≤ 8 từ tiếng Việt (cảnh có "Chữ trên màn hình" thì dùng đúng chữ đó).
keywords: 1–3 từ/cụm CÓ THẬT trong lời đọc (máy tô màu trong phụ đề). mood: cảm xúc của cảnh.
Trả về đủ mọi cảnh được hỏi."""


def _prompt(items):
    lines = ["Các cảnh cần chọn ảnh thật:"]
    for n, sc in items:
        txt = voicetags.strip(sc.get("text", ""))
        lines.append(f"\nCảnh {n} — {sc.get('title', '')}\nLời đọc ({len(txt.split())} từ): {txt}"
                     + (f"\nChữ trên màn hình: {sc['caption']}" if sc.get("caption") else "")
                     + (f"\nHình mong muốn: {sc['visual']}" if sc.get("visual") else ""))
    return "\n".join(lines)


def norm_shots(rows, text):
    words = max(1, len(voicetags.strip(text or "").split()))
    cap = max(1, min(3, round(words / 2.5 / 5 + 0.4)))
    out = []
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        qs = []
        for q in r.get("queries") or []:
            q = " ".join(re.sub(r"[^\w\s\-'.]", " ", str(q)).split())[:60]
            if q and q.lower() not in [x.lower() for x in qs]:
                qs.append(q)
        if not qs:
            continue
        try:
            at = max(0.0, min(0.85, float(r.get("at") or 0)))
        except (TypeError, ValueError):
            at = 0.0
        out.append({"subject": " ".join(str(r.get("subject") or qs[0]).split())[:160], "queries": qs[:4],
                    "space": bool(r.get("space")), "label": " ".join(str(r.get("label") or "").split())[:48],
                    "at": at})
    out.sort(key=lambda s: s["at"])
    keep = []
    for s in out:
        if keep and s["at"] - keep[-1]["at"] < 0.2:
            continue
        keep.append(s)
    if keep:
        keep[0]["at"] = 0.0
    return keep[:cap]


# ---------------- 2. tìm ảnh (máy, kho ảnh giấy phép tự do) ----------------

def _get(url, as_json=True, limit=MAX_BYTES):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with NET_SEM:
        with urllib.request.urlopen(req, timeout=25) as r:
            data = r.read(limit + 1)
    if len(data) > limit:
        raise PhotoError("ảnh quá lớn")
    return json.loads(data.decode("utf-8")) if as_json else data


def _strip_html(s):
    s = re.sub(r"<[^>]+>", " ", str(s or ""))
    s = " ".join(html.unescape(s).split())
    w = s.split()
    if len(w) % 2 == 0 and w[:len(w) // 2] == w[len(w) // 2:]:   # Commons hay lặp: "Unknown author Unknown author"
        s = " ".join(w[:len(w) // 2])
    return "" if s.lower() in ("unknown author", "unknown", "anonymous") else s[:80]


def license_ok(name):
    """Chỉ nhận giấy phép dùng được cho video đăng công khai: CC0, phạm vi công cộng, CC BY, CC BY-SA."""
    n = (name or "").upper().replace("-", " ")
    if not n or "NC" in n.split() or "ND" in n.split() or "NONCOMMERCIAL" in n.replace(" ", "") \
            or "NODERIV" in n.replace(" ", "") or "FAIR USE" in n or "COPYRIGHTED" in n:
        return False
    return (n.startswith("CC BY") or n.startswith("CC0") or n.startswith("PUBLIC DOMAIN") or n.startswith("PD")
            or "NO RESTRICTIONS" in n or n.startswith("ATTRIBUTION"))


def commons(q, n=8):
    url = ("https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode({
        "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6,
        "gsrsearch": q + " filetype:bitmap", "gsrlimit": n * 2, "prop": "imageinfo",
        "iiprop": "url|size|mime|extmetadata", "iiurlwidth": 1400,
        "iiextmetadatafilter": "LicenseShortName|Artist|ObjectName"}))
    pages = (_get(url).get("query") or {}).get("pages") or {}
    out = []
    for p in sorted(pages.values(), key=lambda p: p.get("index", 99)):
        ii = (p.get("imageinfo") or [{}])[0]
        md = ii.get("extmetadata") or {}
        lic = (md.get("LicenseShortName") or {}).get("value", "")
        w, h = ii.get("width") or 0, ii.get("height") or 0
        if ii.get("mime") not in ("image/jpeg", "image/png", "image/webp") or min(w, h) < 600 or not license_ok(lic):
            continue
        if max(w, h) / max(1, min(w, h)) > 2.6:   # toàn cảnh siêu dài: cắt dọc không còn gì
            continue
        title = (md.get("ObjectName") or {}).get("value") or p.get("title", "").replace("File:", "").rsplit(".", 1)[0]
        out.append({"url": ii.get("thumburl") or ii.get("url"), "w": w, "h": h,
                    "credit": {"title": _strip_html(title), "author": _strip_html((md.get("Artist") or {}).get("value")),
                               "license": _strip_html(lic), "source": "Wikimedia Commons",
                               "page": ii.get("descriptionurl") or ""}})
        if len(out) >= n:
            break
    return out


_OV_LIC = {"by": "CC BY", "by-sa": "CC BY-SA", "cc0": "CC0", "pdm": "Public domain"}


def openverse(q, n=6):
    url = "https://api.openverse.org/v1/images/?" + urllib.parse.urlencode(
        {"q": q, "page_size": n * 2, "license": "by,by-sa,cc0,pdm", "mature": "false"})
    out = []
    for r in _get(url).get("results") or []:
        lic = _OV_LIC.get(r.get("license"))
        if not lic or not r.get("url"):
            continue
        w, h = r.get("width") or 0, r.get("height") or 0
        if w and h and (min(w, h) < 600 or max(w, h) / min(w, h) > 2.6):
            continue
        ver = r.get("license_version") or ""
        out.append({"url": r["url"], "w": w, "h": h,
                    "credit": {"title": _strip_html(r.get("title")), "author": _strip_html(r.get("creator")),
                               "license": f"{lic} {ver}".strip() if lic.startswith("CC BY") else lic,
                               "source": (r.get("source") or r.get("provider") or "Openverse").title(),
                               "page": r.get("foreign_landing_url") or ""}})
        if len(out) >= n:
            break
    return out


def nasa(q, n=5):
    url = "https://images-api.nasa.gov/search?" + urllib.parse.urlencode({"q": q, "media_type": "image", "page_size": n})
    out = []
    for it in ((_get(url).get("collection") or {}).get("items") or [])[:n]:
        d = (it.get("data") or [{}])[0]
        href = ((it.get("links") or [{}])[0]).get("href") or ""
        if not re.search(r"~(thumb|small|medium|large)\.jpg$", href):
            continue
        out.append({"url": re.sub(r"~\w+\.jpg$", "~large.jpg", href), "alt": href, "w": 0, "h": 0,
                    "credit": {"title": _strip_html(d.get("title")),
                               "author": _strip_html(d.get("secondary_creator") or d.get("photographer") or
                                                     ("NASA/" + d["center"] if d.get("center") else "NASA")),
                               "license": "Public domain (NASA)", "source": "NASA",
                               "page": f"https://images.nasa.gov/details/{d.get('nasa_id', '')}"}})
    return out


def _download(c, cand_dir):
    """Tải 1 ứng viên → JPEG ≤ 1600 px trong cand_dir. Trả đường dẫn hoặc None."""
    key = hashlib.sha1(c["url"].encode()).hexdigest()[:16]
    path = os.path.join(cand_dir, key + ".jpg")
    if os.path.exists(path):
        return path
    for u in [c["url"]] + ([c["alt"]] if c.get("alt") else []):
        try:
            import io
            raw = _get(u, as_json=False)
            im = Image.open(io.BytesIO(raw))
            im = ImageOps.exif_transpose(im)
            if im.mode in ("RGBA", "LA", "P"):
                im = im.convert("RGBA")
                bg = Image.new("RGB", im.size, (255, 255, 255))
                bg.paste(im, mask=im.getchannel("A"))
                im = bg
            im = im.convert("RGB")
            if min(im.size) < MIN_SIDE:
                continue
            im.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
            im.save(path + ".part", "JPEG", quality=88)
            os.replace(path + ".part", path)
            return path
        except Exception:
            continue
    return None


def find(shot, cand_dir):
    """Ứng viên cho 1 shot: [(path, info)] tối đa MAX_CAND, xen kẽ nguồn, bỏ trùng."""
    jobs = []
    for q in shot["queries"][:3]:
        jobs.append((commons, q))
        jobs.append((openverse, q))
        if shot.get("space"):
            jobs.append((nasa, q))
    results = {}
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = {ex.submit(fn, q): i for i, (fn, q) in enumerate(jobs)}
        for fu, i in futs.items():
            try:
                results[i] = fu.result()
            except Exception:
                results[i] = []
    # xen kẽ: từ khoá đầu (cụ thể nhất) trước, mỗi nguồn lấy lần lượt
    pool, seen = [], set()
    depth = 0
    while len(pool) < MAX_CAND * 2 and depth < 10:
        added = False
        for i in range(len(jobs)):
            lst = results.get(i) or []
            if depth < len(lst):
                c = lst[depth]
                k = c["url"].split("?")[0]
                if k not in seen:
                    seen.add(k)
                    pool.append(c)
                added = True
        if not added:
            break
        depth += 1
    out = []
    with ThreadPoolExecutor(max_workers=6) as ex:
        paths = list(ex.map(lambda c: _download(c, cand_dir), pool[:MAX_CAND + 4]))
    for c, p in zip(pool, paths):
        if p and p not in [x[0] for x in out]:
            out.append((p, c))
        if len(out) >= MAX_CAND:
            break
    return out


# ---------------- 3. chọn ảnh (Claude nhìn lưới ứng viên) ----------------

PICK_SCHEMA = {"type": "object", "properties": {"picks": {"type": "array", "items": {
    "type": "object", "properties": {
        "id": {"type": "string"}, "pick": {"type": "integer"},
        "focus_x": {"type": "number"}, "focus_y": {"type": "number"}, "why": {"type": "string"}},
    "required": ["id", "pick"]}}}, "required": ["picks"]}

PICK_SYSTEM = """Bạn chọn ảnh thật cho video khoa học dọc 9:16 tiếng Việt. Mỗi ảnh lưới đính kèm là các ứng viên
cho MỘT shot, đánh số 1–9 (số trắng trong ô đen ở góc trái trên mỗi ô). Với từng lưới, chọn MỘT số khớp nhất với
"Cần thấy", hoặc 0 nếu không ảnh nào đạt.
Đạt khi: đúng chủ thể (đúng người / vật / nơi / hiện tượng được nói — ảnh đẹp nhưng của thứ khác thì loại),
rõ nét, chủ thể đủ to, xem trên điện thoại vẫn hiểu.
Loại: watermark hay logo lớn, chữ chiếm nhiều diện tích, ảnh ghép nhiều ảnh nhỏ, ảnh chụp màn hình, trang tài liệu
scan (trừ khi cần đúng tài liệu đó), máu me / ghê sợ, ảnh mờ, quá tối, ảnh người thường không nổi tiếng mà mặt là
chủ thể chính.
Ưu tiên ảnh chụp thật; khi lời đọc nói về sơ đồ / cơ chế thì hình minh hoạ khoa học sạch cũng được.
Hai lưới khác nhau không chọn cùng một ảnh nếu còn lựa chọn khác.
focus_x, focus_y (0–1): tâm chủ thể TRONG ẢNH đã chọn (0,0 = góc trái trên của chính ảnh đó, không phải của ô) —
máy dùng để cắt khung dọc và zoom chậm vào đó. why: ≤ 15 từ."""


def contact_sheet(paths, out):
    cell, gap = 352, 12
    sheet = Image.new("RGB", (3 * cell + 4 * gap, 3 * cell + 4 * gap), (30, 30, 34))
    d = ImageDraw.Draw(sheet)
    from render.stickman.anim import font
    fnt = font(S.AVENIR_BOLD, 40)
    for i, p in enumerate(paths[:9]):
        x, y = gap + (i % 3) * (cell + gap), gap + (i // 3) * (cell + gap)
        try:
            im = Image.open(p).convert("RGB")
            im.thumbnail((cell, cell), Image.LANCZOS)
            sheet.paste(im, (x + (cell - im.width) // 2, y + (cell - im.height) // 2))
        except OSError:
            pass
        d.rectangle([x, y, x + 54, y + 54], fill=(0, 0, 0))
        d.text((x + 14, y + 2), str(i + 1), font=fnt, fill=(255, 255, 255))
    sheet.save(out, quality=82)
    return out


def _pick(shots, scenes_txt, sheet_dir, model):
    """shots: [(id, shot, cands)] → {id: (index 1.., fx, fy)}"""
    from render import ideas_chat as IC
    lines = ["Chọn ảnh cho các shot sau (lưới đính kèm theo đúng thứ tự):"]
    images = []
    for sid_, shot, cands in shots:
        n = int(sid_.split(".")[0])
        lines.append(f"\nShot {sid_} — Cần thấy: {shot['subject']}\nLời đọc cảnh {n}: {scenes_txt.get(n, '')[:400]}"
                     f"\nSố ứng viên: {len(cands)}")
        pth = os.path.join(sheet_dir, f"sheet-{sid_}.jpg")
        contact_sheet([c[0] for c in cands], pth)
        images.append((f"Lưới shot {sid_}", pth))
    out, _ = IC._run_claude(PICK_SYSTEM, "\n".join(lines), PICK_SCHEMA, timeout=600, images=images, model=model)
    res = {}
    for r in out.get("picks") or []:
        try:
            k, pk = str(r.get("id")).strip(), int(r.get("pick"))
        except (TypeError, ValueError):
            continue
        fx = r.get("focus_x")
        fy = r.get("focus_y")
        fx = 0.5 if not isinstance(fx, (int, float)) else max(0.0, min(1.0, float(fx)))
        fy = 0.45 if not isinstance(fy, (int, float)) else max(0.0, min(1.0, float(fy)))
        res[k] = (pk, fx, fy)
    return res


def make_batch(items, sid, model, pdir, on_msg=None):
    """Tra cứu + tìm + chọn ảnh cho vài cảnh. Trả ({n: art}, [lỗi]) giống art._ask."""
    from render import ideas_chat as IC, jobctl
    from render.stickman import mood as MD
    out, _ = IC._run_claude(SYSTEM, _prompt(items), SCHEMA, timeout=TIMEOUT_S, research=True, model=model)
    texts = {n: voicetags.strip(sc.get("text", "")) for n, sc in items}
    rows, errs = {}, []
    for row in out.get("scenes") or []:
        try:
            n = int(row.get("scene"))
        except (TypeError, ValueError):
            continue
        if n not in texts:
            continue
        shots = norm_shots(row.get("shots"), texts[n])
        if not shots:
            errs.append(f"cảnh {n}: AI không đưa được từ khoá ảnh")
            continue
        rows[n] = (row, shots)
    jobctl.check()
    cand_dir = os.path.join(pdir, "photo", "cand")
    sheet_dir = os.path.join(pdir, "photo", "sheets")
    os.makedirs(cand_dir, exist_ok=True)
    os.makedirs(sheet_dir, exist_ok=True)
    flat = [(f"{n}.{i + 1}", s) for n, (_, shots) in sorted(rows.items()) for i, s in enumerate(shots)]
    with ThreadPoolExecutor(max_workers=3) as ex:
        found = list(ex.map(jobctl.wrap(lambda x: find(x[1], cand_dir)), flat))
    asks = [(k, s, c) for (k, s), c in zip(flat, found) if c]
    for (k, s), c in zip(flat, found):
        if not c:
            errs.append(f"shot {k}: không tìm thấy ảnh giấy phép tự do cho “{s['queries'][0]}”")
    jobctl.check()
    picks = _pick(asks, texts, sheet_dir, model) if asks else {}
    res, used = {}, set()
    for n, (row, shots) in sorted(rows.items()):
        got = []
        for i, s in enumerate(shots):
            k = f"{n}.{i + 1}"
            cands = next((c for kk, _, c in asks if kk == k), None)
            pk = picks.get(k)
            if not cands or not pk or not (1 <= pk[0] <= len(cands)):
                continue
            path, info = cands[pk[0] - 1]
            if path in used:
                continue
            used.add(path)
            try:
                with Image.open(path) as im:
                    w, h = im.size
            except OSError:
                continue
            got.append({"file": os.path.relpath(path, pdir), "w": w, "h": h, "focus": [pk[1], pk[2]],
                        "label": s["label"], "at": s["at"], "subject": s["subject"], "credit": info["credit"]})
        if not got:
            errs.append(f"cảnh {n}: Claude không thấy ảnh nào khớp")
            continue
        got[0]["at"] = 0.0
        kw = [str(k).strip()[:40] for k in (row.get("keywords") or []) if str(k).strip()][:3]
        item = {"heading": " ".join(str(row.get("heading") or "").split())[:60], "keywords": kw,
                "photo": {"shots": got}}
        if MD.norm(row.get("mood")):
            item["mood"] = MD.norm(row.get("mood"))
        res[n] = item
    return res, errs


def credit_line(c, short=False):
    c = c or {}
    who = c.get("author") or c.get("title") or ""
    lic = c.get("license") or ""
    if short:
        return " · ".join(x for x in ("Ảnh: " + who if who else "", lic, c.get("source")) if x)[:110]
    if c.get("user"):   # ảnh người dùng tải lên (userphoto.py): chỉ có dòng nguồn họ nhập, có thể trống
        return who
    return f"{who or 'Không rõ tác giả'} — {lic}, {c.get('source', '')}" + (f" ({c['page']})" if c.get("page") else "")


def credits_of(arts):
    """Danh sách dòng ghi nguồn (không trùng) của mọi ảnh thật trong video."""
    out = []
    for a in arts or []:
        for s in ((a or {}).get("photo") or {}).get("shots") or []:
            ln = credit_line(s.get("credit"))
            if ln and ln not in out:
                out.append(ln)
    return out


# ---------------- dựng ----------------

@lru_cache(maxsize=48)
def _load(path):
    try:
        return Image.open(path).convert("RGB")
    except OSError:
        return None


def _cover_box(iw, ih, aspect, zoom, fx, fy):
    """Khung cắt (x0, y0, x1, y1) tỉ lệ `aspect` (rộng/cao) trong ảnh iw×ih, phóng `zoom`, tâm hướng về (fx, fy)."""
    if iw / ih > aspect:
        bh = ih / zoom
        bw = bh * aspect
    else:
        bw = iw / zoom
        bh = bw / aspect
    cx = min(max(fx * iw, bw / 2), iw - bw / 2)
    cy = min(max(fy * ih, bh / 2), ih - bh / 2)
    return (cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2)


def _ken(img, out_w, out_h, p, fx, fy, inward=True, amount=0.10):
    """Ken Burns: p 0→1, zoom 1→1+amount (hoặc ngược lại), tâm trôi từ giữa ảnh dần về chủ thể."""
    p = PHY.min_jerk(p)
    z = 1 + amount * (p if inward else 1 - p)
    k = 0.35 + 0.65 * (p if inward else 1 - p)
    cx, cy = 0.5 + (fx - 0.5) * k, 0.5 + (fy - 0.5) * k
    box = _cover_box(img.width, img.height, out_w / out_h, z, cx, cy)
    return img.resize((out_w, out_h), Image.BILINEAR, box=box)


def _round_mask(w, h, r):
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, w - 1, h - 1], radius=r, fill=255)
    return m


class PhotoScene:
    """Cảnh ảnh thật: draw(frame RGBA, t, t_end) — giống lớp người que; events() cho tiếng hiệu ứng."""

    ok = True
    XFADE = 0.45

    def __init__(self, st, data, t_speech, base, wt=None):
        from render.stickman.anim import font
        self.st, self.T = st, max(0.5, t_speech)
        self.layout = st.get("photo_layout", "doc")
        self.font = font
        self.x0, self.y0, self.x1, self.y1 = st["stage"]
        self.acc = tuple(st.get("accent", (255, 196, 61)))
        shots = []
        for s in (data or {}).get("shots") or []:
            img = _load(os.path.join(base or "", s.get("file", "")))
            if img is not None:
                shots.append(dict(s, img=img))
        if not shots:
            raise PhotoError("cảnh không còn ảnh nào (file ảnh bị xoá?)")
        # ảnh sau cách ảnh trước ≥ 1,8 s; không đủ chỗ thì bớt ảnh
        starts, keep = [], []
        for s in shots:
            t0 = 0.0 if not keep else max(s["at"] * self.T, starts[-1] + 1.8)
            if keep and t0 > self.T - 0.8:
                break
            keep.append(s)
            starts.append(t0)
        self.shots, self.starts = keep, starts
        getattr(self, "_prep_" + self.layout)()

    def events(self):
        k = {"doc": "swish", "scrap": "pop", "card": "whoosh"}[self.layout]
        ev = [(t0, k) for t0 in self.starts[1:]]
        if self.layout == "scrap":
            ev.insert(0, (0.05, "pop"))
        ev += [(t0 + 0.55, "tick") for t0, s in zip(self.starts, self.shots) if s.get("label")]
        return ev

    def _idx(self, t):
        i = 0
        for j, t0 in enumerate(self.starts):
            if t >= t0:
                i = j
        return i

    def _shot_p(self, i, t_end):
        t0 = self.starts[i]
        t1 = self.starts[i + 1] + self.XFADE if i + 1 < len(self.starts) else t_end
        return t0, max(0.5, t1 - t0)

    # ---- chữ phụ: nhãn + nguồn ----
    def _label_img(self, text, dark=False):
        fnt = self.font(S.AVENIR_BOLD, 44)
        tw = int(_D.textlength(text, font=fnt))
        img = Image.new("RGBA", (tw + 64, 84), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        if dark:
            d.rounded_rectangle([0, 0, tw + 63, 83], radius=14, fill=self.acc + (255,))
            d.text((32, 12), text, font=fnt, fill=(20, 20, 24, 255))
        else:
            d.rectangle([0, 0, tw + 63, 83], fill=(10, 10, 14, 175))
            d.rectangle([0, 0, 9, 83], fill=self.acc + (255,))
            d.text((34, 12), text, font=fnt, fill=(255, 255, 255, 255))
        return img

    def _credit_img(self, c, color=(255, 255, 255, 165)):
        txt = credit_line(c, short=True)
        fnt = self.font(S.AVENIR_MED, 23)
        tw = int(_D.textlength(txt, font=fnt))
        img = Image.new("RGBA", (min(W - 40, tw + 4), 34), (0, 0, 0, 0))
        ImageDraw.Draw(img).text((2, 2), txt, font=fnt, fill=color)
        return img

    def _draw_label_credit(self, frame, i, t, y_label, credit_color=(255, 255, 255, 165), dark=False, centre=False):
        from render.stickman.anim import comp, with_alpha, ease_out
        s = self.shots[i]
        dt = t - self.starts[i]
        if s.get("label"):
            li = s.setdefault("_li", self._label_img(s["label"], dark))
            a = ease_out((dt - 0.35) / 0.35)
            if a > 0:
                x = (W - li.width) / 2 if centre else 60 - 40 * (1 - a)
                comp(frame, with_alpha(li, a), x, y_label)
        ci = s.setdefault("_ci", self._credit_img(s.get("credit"), credit_color))
        comp(frame, with_alpha(ci, min(1.0, dt / 0.4)), W - 24 - ci.width, H - 52)

    # ---- doc: ảnh phủ kín ----
    def _prep_doc(self):
        for s in self.shots:
            img = s["img"]
            if img.width / img.height <= 0.8:
                s["mode"] = "cover"
            else:   # ảnh ngang: nền mờ tối + ảnh rõ rộng hết khung
                s["mode"] = "fit"
                bg = img.resize(img.size, Image.BILINEAR, box=_cover_box(img.width, img.height, W / H, 1.0, 0.5, 0.5))
                bg = bg.resize((W // 4, H // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(10))
                bg = bg.resize((W, H), Image.BILINEAR)
                s["bgimg"] = Image.blend(bg, Image.new("RGB", (W, H), (8, 8, 10)), 0.5)
                fh = int(round(W * img.height / img.width * 1.3))   # cắt bớt hai bên cho ảnh cao hơn
                s["fh"] = min(fh, 1000)
        g = Image.new("RGBA", (1, H), (0, 0, 0, 0))
        for y in range(H):
            a = 0
            if y < 560:
                a = int(185 * (1 - y / 560) ** 1.4)
            elif y > 1380:
                a = int(205 * ((y - 1380) / 540) ** 1.2)
            g.putpixel((0, y), (0, 0, 0, a))
        self.grad = g.resize((W, H))

    def _doc_frame(self, i, t, t_end):
        s = self.shots[i]
        t0, span = self._shot_p(i, t_end)
        p = max(0.0, min(1.0, (t - t0) / span))
        fx, fy = s.get("focus") or (0.5, 0.45)
        inward = i % 2 == 0
        if s["mode"] == "cover":
            return _ken(s["img"], W, H, p, fx, fy, inward, 0.12)
        out = s["bgimg"].copy()
        fh = s["fh"]
        fg = _ken(s["img"], W, fh, p, fx, fy, inward, 0.08)
        cy = (self.y0 + self.y1) // 2 - 20
        out.paste(fg, (0, cy - fh // 2))
        return out

    def _draw_doc(self, frame, t, t_end):
        i = self._idx(t)
        rgb = self._doc_frame(i, t, t_end)
        if i > 0 and t - self.starts[i] < self.XFADE:
            q = (t - self.starts[i]) / self.XFADE
            rgb = Image.blend(self._doc_frame(i - 1, t, t_end), rgb, q * q * (3 - 2 * q))
        frame.paste(rgb.convert("RGBA"))
        frame.alpha_composite(self.grad)
        self._draw_label_credit(frame, i, t, self.y1 - 150)

    # ---- scrap: ảnh in polaroid trên giấy ----
    def _prep_scrap(self):
        n = len(self.shots)
        maxw, maxh = {1: (860, 960), 2: (740, 760), 3: (680, 680)}[n]
        rots = (-3.5, 3.0, -2.2)
        cxs = {1: [540], 2: [420, 660], 3: [400, 680, 470]}[n]
        cys = {1: [940], 2: [800, 1150], 3: [760, 990, 1210]}[n]
        lab_f = self.font(S.NOTE_BOLD, 40)
        for i, s in enumerate(self.shots):
            img = s["img"].copy()
            img.thumbnail((maxw, maxh), Image.LANCZOS)
            side, top = 22, 22
            bot = 96 if s.get("label") else 40
            pw, ph = img.width + 2 * side, img.height + top + bot
            card = Image.new("RGBA", (pw, ph), (252, 250, 244, 255))
            card.paste(img, (side, top))
            d = ImageDraw.Draw(card)
            if s.get("label"):
                tw = d.textlength(s["label"], font=lab_f)
                d.text(((pw - tw) / 2, img.height + top + 18), s["label"], font=lab_f, fill=(60, 48, 40, 255))
            tape = Image.new("RGBA", (170, 46), (238, 222, 160, 190))
            card.alpha_composite(tape, ((pw - 170) // 2, 0))
            pad = 40
            sh = Image.new("RGBA", (pw + 2 * pad, ph + 2 * pad), (0, 0, 0, 0))
            ImageDraw.Draw(sh).rectangle([pad + 6, pad + 12, pad + pw + 6, pad + ph + 12], fill=(0, 0, 0, 95))
            sh = sh.filter(ImageFilter.GaussianBlur(14))
            sh.alpha_composite(card, (pad, pad))
            rot = sh.rotate(rots[i % 3], resample=Image.BICUBIC, expand=True)
            cy = min(max(cys[i], self.y0 + rot.height // 2 - 40), self.y1 - rot.height // 2 + 40)
            s["card"], s["cx"], s["cy"] = rot, cxs[i], cy

    def _draw_scrap(self, frame, t, t_end):
        from render.stickman.anim import comp, with_alpha
        for i, s in enumerate(self.shots):
            dt = t - self.starts[i]
            if dt < 0:
                break
            card = s["card"]
            if dt < 0.9:
                k = 1.22 - 0.22 * PHY.spring(dt, 0.45, 2.0)
                a = min(1.0, dt / 0.15)
                im = card.resize((max(1, int(card.width * k)), max(1, int(card.height * k))), Image.BILINEAR)
                comp(frame, with_alpha(im, a), s["cx"] - im.width / 2, s["cy"] - im.height / 2)
            else:
                comp(frame, card, s["cx"] - card.width / 2, s["cy"] - card.height / 2)
        i = self._idx(t)
        from render.stickman.anim import with_alpha as wa
        ci = self.shots[i].setdefault("_ci", self._credit_img(self.shots[i].get("credit"), (90, 76, 64, 200)))
        comp(frame, wa(ci, min(1.0, (t - self.starts[i]) / 0.4)), W - 24 - ci.width, H - 52)

    # ---- card: thẻ ảnh bo góc trên nền tối ----
    def _prep_card(self):
        cw = self.x1 - self.x0 - 40
        for s in self.shots:
            img = s["img"]
            ch = int(min(max(cw * img.height / img.width * 1.25, 640), 980))
            s["cw"], s["ch"] = cw, ch
            s["mask"] = _round_mask(cw, ch, 30)
            sh = Image.new("RGBA", (cw + 80, ch + 80), (0, 0, 0, 0))
            ImageDraw.Draw(sh).rounded_rectangle([40, 52, cw + 40, ch + 52], radius=30, fill=(0, 0, 0, 150))
            s["shadow"] = sh.filter(ImageFilter.GaussianBlur(18))

    def _card_img(self, i, t, t_end):
        s = self.shots[i]
        t0, span = self._shot_p(i, t_end)
        fx, fy = s.get("focus") or (0.5, 0.45)
        rgb = _ken(s["img"], s["cw"], s["ch"], max(0.0, min(1.0, (t - t0) / span)), fx, fy, i % 2 == 0, 0.08)
        out = rgb.convert("RGBA")
        out.putalpha(s["mask"])
        ImageDraw.Draw(out).rounded_rectangle([0, 0, s["cw"] - 1, s["ch"] - 1], radius=30,
                                              outline=self.acc + (255,), width=4)
        return out

    def _draw_card(self, frame, t, t_end):
        from render.stickman.anim import comp, ease_in_out
        i = self._idx(t)
        cy = (self.y0 + self.y1) // 2 - 70
        def put(j, dx):
            s = self.shots[j]
            x = (W - s["cw"]) / 2 + dx
            y = cy - s["ch"] / 2
            comp(frame, s["shadow"], x - 40, y - 40)
            comp(frame, self._card_img(j, t, t_end), x, y)
            return y + s["ch"]
        dt = t - self.starts[i]
        if i > 0 and dt < 0.5:
            q = ease_in_out(dt / 0.5)
            put(i - 1, -W * q)
            bottom = put(i, W * (1 - q))
        else:
            q = 1.0
            bottom = put(i, 0)
        if q >= 1.0 or i == 0:
            self._draw_label_credit(frame, i, t, min(bottom + 34, self.y1 - 40), (200, 205, 220, 170),
                                    dark=True, centre=True)

    def draw(self, frame, t, t_end):
        getattr(self, "_draw_" + self.layout)(frame, t, t_end)


_D = ImageDraw.Draw(Image.new("RGB", (8, 8)))


# ---------------- ảnh mẫu cho thẻ phong cách ----------------

def demo_art(data_dir):
    """Cảnh mẫu có ảnh thật (ảnh NASA phạm vi công cộng, tải 1 lần) — dùng cho ảnh xem trước phong cách.
    Không có mạng → ảnh chuyển màu thay thế (vẫn thấy bố cục)."""
    d = os.path.join(data_dir, "previews", "photo_demo")
    os.makedirs(d, exist_ok=True)
    meta_p = os.path.join(d, "demo.json")
    try:
        with open(meta_p, encoding="utf-8") as f:
            shots = json.load(f)
        if all(os.path.exists(os.path.join(d, s["file"])) for s in shots):
            return {"heading": "Trái Đất nhìn từ không gian", "keywords": ["Trái Đất"], "photo": {"shots": shots},
                    "photo_base": d}
    except (OSError, ValueError, KeyError):
        pass
    shots = []
    try:
        for q, lab in (("Earth Apollo 17", "Apollo 17 · 1972"),):
            c = next(iter(nasa(q, 3)), None)
            if c:
                p = _download(c, d)
                if p:
                    with Image.open(p) as im:
                        w, h = im.size
                    shots.append({"file": os.path.basename(p), "w": w, "h": h, "focus": [0.5, 0.5], "label": lab,
                                  "at": 0.0, "credit": c["credit"]})
    except Exception:
        shots = []
    if not shots:
        p = os.path.join(d, "placeholder.jpg")
        im = Image.new("RGB", (1200, 900))
        px = im.load()
        for y in range(900):
            for x in range(0, 1200, 4):
                v = (int(40 + 120 * y / 900), int(80 + 60 * x / 1200), int(150 + 80 * (1 - y / 900)))
                for k in range(4):
                    px[x + k, y] = v
        im.save(p, quality=85)
        shots = [{"file": "placeholder.jpg", "w": 1200, "h": 900, "focus": [0.5, 0.5], "label": "Ảnh thật",
                  "at": 0.0, "credit": {"author": "", "license": "", "source": ""}}]
    else:
        with open(meta_p, "w", encoding="utf-8") as f:
            json.dump(shots, f, ensure_ascii=False)
    return {"heading": "Trái Đất nhìn từ không gian", "keywords": ["Trái Đất"], "photo": {"shots": shots},
            "photo_base": d}
