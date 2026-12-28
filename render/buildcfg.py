"""Cấu hình dựng (v1.0): máy dựng, giọng đọc, tốc độ đọc, model AI — chọn riêng cho từng video.

Thứ tự hiệu lực của MỖI mục: riêng video (projects.build_json) → mặc định series
(series.build_json) → Cài đặt chung (bảng settings) / biến môi trường → mặc định trong code.
Chỉ lưu các mục được chọn khác; mục không có = "theo cấp trên".
(Phong cách/template và định dạng số cảnh + thời lượng đã có cột riêng: template_id, format_json.)
"""
import json
import os

MODELS = [("sonnet", "Sonnet — cân bằng (mặc định)"),
          ("opus", "Opus — kỹ nhất, chậm hơn, tốn lượt hơn"),
          ("haiku", "Haiku — nhanh, rẻ lượt")]

OPTIONS = {
    "renderer": {
        "label": "Dựng video bằng",
        "choices": [("local", "Tại máy — Claude CLI viết kịch bản, máy tự vẽ tay + đọc giọng"),
                    ("stickman", "Hoạt hình — Claude vẽ người que / tranh màu (SVG) hoặc điền dữ liệu đồ hoạ động, máy tự dựng + đọc giọng"),
                    ("museai", "MuseAI — Claude điều khiển Chrome để MuseAI vẽ, đọc và xuất video")]},
    "stick_style": {
        "label": "Phong cách hoạt hình",
        "choices": [],   # điền từ render/stickman/styles.py bên dưới
        "note": "Chỉ dùng khi dựng bằng “Người que” (không dùng template vẽ tay ở trên). Theo các phong cách của "
                "github.com/kaomei/stickman-video-director — Claude vẽ từng cảnh, máy cử động từng lớp hình theo lời đọc."},
    "stick_mix": {
        "label": "Kết hợp phong cách",
        "choices": [],   # danh sách mã "a,b,c" — chọn bằng lưới phong cách (chế độ "Kết hợp nhiều")
        "note": "Các phong cách được trộn khi chọn “Kết hợp nhiều”; máy chia theo nội dung từng cảnh."},
    "scene_styles": {
        "label": "Phong cách riêng từng cảnh",
        "choices": [],   # "2=m_chart;4=comic" — chọn ở từng cảnh trong dàn ý (bước 1)
        "note": "Cảnh được chỉ định ở dàn ý luôn dùng đúng phong cách đó."},
    "art_review": {
        "label": "Claude xem lại hình",
        "choices": [("on", "Có — Claude xem ảnh từng cảnh vừa vẽ, vẽ lại cảnh lỗi (chữ tràn, hình sai lời đọc) · thêm 1–3 phút"),
                    ("off", "Không — dựng luôn")],
        "note": "Chỉ dùng khi dựng bằng “Hoạt hình” (người que / đồ hoạ động). Ảnh xem lại lưu ở stickman/review/."},
    "sfx": {
        "label": "Hiệu ứng âm thanh",
        "choices": [("light", "Nhẹ — tiếng pop, vút, ting, lách cách khớp đúng lúc hình xuất hiện"),
                    ("medium", "Rõ hơn"),
                    ("none", "Không có")],
        "note": "Âm thanh tạo bằng code (không dùng file mẫu), nằm dưới giọng đọc. Chỉ dùng khi dựng bằng “Hoạt hình”."},
    "captions": {
        "label": "Phụ đề",
        "choices": [("karaoke", "Từng chữ — chữ đang đọc sáng lên, khớp giọng thật (máy tự nghe giọng, ~0,3 s mỗi giây giọng)"),
                    ("phrase", "Theo cụm — hiện cả cụm chữ như trước"),
                    ("none", "Không phụ đề")],
        "note": "Chỉ dùng khi dựng bằng “Hoạt hình”. Mốc thời gian lấy từ giọng thật bằng faster-whisper chạy tại máy; chữ luôn đúng kịch bản."},
    "camera": {
        "label": "Camera",
        "choices": [("on", "Có — đẩy vào, lùi ra, lia nhẹ mỗi cảnh"), ("off", "Không — khung đứng yên")],
        "note": "Chỉ dùng khi dựng bằng “Hoạt hình” (cảnh đồ hoạ động tự có chuyển động riêng)."},
    "anim_physics": {
        "label": "Chuyển động",
        "choices": [("on", "Tự nhiên — hình bật ra hơi nảy rồi dừng, thở/lắc nhẹ lệch nhịp, vật nảy lên đúng lúc được nhắc tên"),
                    ("off", "Như cũ — nhún/lắc đều theo nhịp")],
        "note": "Chỉ dùng khi dựng bằng “Hoạt hình” (cảnh người que / tranh)."},
    "actor": {
        "label": "Nhân vật diễn theo lời đọc",
        "choices": [("auto", "Có — máy diễn nhân vật chính (đi, chỉ tay vào vật, cầm đồ, ngạc nhiên…) đúng lúc lời đọc nhắc tới"),
                    ("off", "Không — Claude vẽ nhân vật trong hình như trước")],
        "note": "Chỉ với Hoạt hình kiểu Nét tối giản, Cổ điển nền trắng, Mực đen giấy kem, Nét mực. Đổi lựa chọn này thì các cảnh được vẽ lại."},
    "actor_variant": {
        "label": "Nhân vật",
        "choices": [("0", "Nhân vật riêng của series (mọi tập cùng một người)")] +
                   [(str(i), f"Nhân vật khác {i}") for i in range(1, 6)],
        "note": "Chỉ khi bật “Nhân vật diễn theo lời đọc”. Tóc, mũ, kính, cà vạt/nơ/khăn và màu chọn cố định theo series; đổi số để đổi người."},
    "ambient": {
        "label": "Nền sống",
        "choices": [("auto", "Có — bụi phấn, mây trôi, bong bóng, lá rơi, sao… nhẹ phía sau hình, hợp nội dung từng cảnh"),
                    ("off", "Không")],
        "note": "Chỉ dùng khi dựng bằng “Hoạt hình” (cảnh tranh, không áp cho đồ hoạ động). Vẽ bằng code, không tốn lượt AI."},
    "mood_light": {
        "label": "Ánh sáng theo cảm xúc",
        "choices": [("on", "Có — cảnh tò mò sáng nhẹ, căng thẳng tối và lạnh, khoảnh khắc giải đáp bừng sáng, cảnh kết ấm"),
                    ("off", "Không")],
        "note": "Chỉ dùng khi dựng bằng “Hoạt hình”. Chỉ đổi nền và hình, tiêu đề và phụ đề giữ nguyên màu."},
    "transition": {
        "label": "Chuyển cảnh",
        "choices": [("auto", "Tự chọn theo phong cách (mực loang, quét chéo, đẩy, phóng to, vỡ hạt)"),
                    ("wipe", "Quét chéo"), ("slide", "Đẩy lên"), ("ink", "Mực loang"), ("zoom", "Phóng to mờ dần"),
                    ("pixel", "Vỡ hạt"), ("cut", "Cắt thẳng")],
        "note": "Chỉ dùng khi dựng bằng “Hoạt hình”. Chuyển cảnh dài 0,4 s, không làm lệch giọng đọc."},
    "beat_sync": {
        "label": "Cắt cảnh theo nhịp nhạc",
        "choices": [("on", "Có — kéo phần nghỉ cuối cảnh (tối đa 1 phách) để chuyển cảnh rơi đúng phách nhạc nền"),
                    ("off", "Không")],
        "note": "Chỉ khi có nhạc nền. Đổi bài bằng “Ghép nhạc” sau khi dựng thì không còn khớp phách."},
    "outro": {
        "label": "Thẻ kết",
        "choices": [("on", "Có — 2,6 s cuối: “Tập sau: …” + tên series + mời theo dõi"), ("off", "Không")],
        "note": "Chỉ dùng khi dựng bằng “Hoạt hình”. Không có tập sau thì thẻ kết là lời cảm ơn."},
    "voice": {
        "label": "Giọng đọc",
        "choices": [("vi-VN-NamMinhNeural", "Nam Minh — giọng nam (Edge-TTS)"),
                    ("vi-VN-HoaiMyNeural", "Hoài My — giọng nữ (Edge-TTS)"),
                    ("silent", "Không giọng — chỉ nhạc nền im lặng (để lồng tiếng sau)")],
        "note": "Chỉ dùng khi dựng tại máy; MuseAI tự đọc giọng. Giọng CIT Voice Studio cần mở app CIT (cổng 8001)."},
    "voice_rate": {
        "label": "Tốc độ đọc",
        "choices": [("-20%", "Chậm (-20%)"), ("-10%", "Hơi chậm (-10%)"), ("+0%", "Bình thường"),
                    ("+10%", "Hơi nhanh (+10%)"), ("+20%", "Nhanh (+20%)")],
        "note": "Chỉ dùng khi dựng tại máy."},
    "music": {
        "label": "Nhạc nền",
        "choices": [("none", "Không nhạc nền"),
                    ("auto", "Tự chọn — mỗi video một bài trong thư viện")],
        "note": "Chỉ dùng khi dựng tại máy. Nhạc miễn phí bản quyền trong data/music/ (Kevin MacLeod, CC BY 4.0 — "
                "app tự thêm dòng ghi nguồn vào caption khi đăng). Nghe trước và tải bài của bạn lên ở “Thư viện nhạc nền” bên dưới hoặc trong Cài đặt."},
    "music_volume": {
        "label": "Âm lượng nhạc nền",
        "choices": [("low", "Nhỏ"), ("medium", "Vừa"), ("high", "To hơn")],
        "note": "Nhạc tự nhỏ đi khi có giọng đọc."},
    "ai_provider": {
        "label": "AI Provider",
        "choices": [("claude", "Claude Code CLI — dùng tài khoản Claude đã chọn"),
                    ("agy", "Antigravity CLI (agy) — dùng tài khoản Google Antigravity trên máy")],
        "note": "Áp dụng cho viết kịch bản, vẽ hình, xem lại hình và tìm ảnh. Điều khiển Chrome (MuseAI / Đăng bài) giữ Claude CLI."},
    "agy_model": {
        "label": "Model Antigravity CLI",
        "choices": [("", "Mặc định của Antigravity CLI")],
        "note": "Chỉ dùng khi AI Provider là Antigravity CLI (agy). Để trống = dùng model mặc định đang đặt trong agy."},
    "script_model": {
        "label": "Model Claude CLI",
        "choices": MODELS,
        "note": "Model Claude (qua Claude CLI) khi AI Provider là Claude Code CLI."},
    "museai_model": {
        "label": "AI điều khiển MuseAI",
        "choices": MODELS,
        "note": "Chỉ dùng khi dựng bằng MuseAI."},
}
try:
    from .stickman import styles as _ST
    OPTIONS["stick_style"]["choices"] = _ST.choices()
except Exception:   # thiếu module → vẫn chạy được các máy dựng khác
    OPTIONS["stick_style"]["choices"] = [("b1", "Nét tối giản (B1)")]
RENDERERS = ("local", "stickman", "museai")
KEYS = tuple(OPTIONS)


def defaults(settings=None):
    """Mặc định cấp kênh: Cài đặt chung + biến môi trường."""
    s = settings or {}
    # Mặc định: giọng CIT Voice Studio nếu app CIT đang mở (chạy tại máy, không cần mạng); không thì Edge-TTS.
    voice = os.environ.get("VIDEO_TOOL_DEFAULT_VOICE")
    if not voice:
        try:
            from . import voice as V
            cit = V.cit_voices()
            names = [v["id"] for v in cit]
            voice = "cit:" + ("Hải Đăng" if "Hải Đăng" in names else names[0]) if cit else None
        except Exception:
            voice = None
    voice = voice or os.environ.get("VIDEO_TOOL_EDGE_VOICE", "vi-VN-NamMinhNeural")
    return {
        "renderer": s.get("renderer") if s.get("renderer") in RENDERERS else "local",
        "stick_style": "b1",
        "art_review": "on",
        "sfx": "light",
        "captions": "karaoke",
        "camera": "on",
        "anim_physics": "on",
        "actor": "auto",          # v3.2: Hoang bật mặc định (16/11/2026)
        "actor_variant": "0",
        "ambient": "auto",
        "mood_light": "on",
        "transition": "auto",
        "beat_sync": "on",
        "outro": "on",
        "voice": voice,
        "voice_rate": "+0%",
        "music": s.get("music") or "auto",
        "music_volume": "medium",
        "ai_provider": s.get("ai_provider") if s.get("ai_provider") in ("claude", "agy")
            else os.environ.get("VIDEO_TOOL_AI_PROVIDER", "claude"),
        "agy_model": str(s.get("agy_model") or os.environ.get("VIDEO_TOOL_AGY_MODEL", "")).strip(),
        "script_model": os.environ.get("VIDEO_TOOL_CHAT_MODEL", "sonnet"),
        "museai_model": os.environ.get("VIDEO_TOOL_MUSEAI_MODEL", "sonnet"),
    }


def _valid(key, val):
    if key == "voice" and isinstance(val, str) and val.startswith("cit:") and len(val) > 4:
        return True  # giọng CIT Voice Studio — danh sách động, kiểm tra lúc đọc
    if key == "music" and isinstance(val, str) and val not in ("none", "auto"):
        from . import music as MU
        return MU.exists(val)  # tên file trong data/music/
    if key == "stick_mix" and isinstance(val, str):
        from .stickman import styles as _S
        return 1 <= len(_S.parse_pool(val)) <= 12 and len(_S.parse_pool(val)) == len([x for x in val.split(",") if x.strip()])
    if key == "scene_styles" and isinstance(val, str):
        from .stickman import styles as _S
        return len(_S.parse_scene_map(val)) == len([x for x in val.split(";") if x.strip()])
    if key == "music_volume" and isinstance(val, str) and val.isdigit():
        return 0 <= int(val) <= 100  # % từ thanh kéo “Ghép nhạc nền” (v2.2)
    if key == "agy_model" and isinstance(val, str):
        from . import ai_provider as AP
        return val == "" or AP.valid_model(val)
    return any(v == val for v, _ in OPTIONS[key]["choices"])


def norm(d):
    """Giữ các mục hợp lệ; chuỗi rỗng / null / 'inherit' = theo cấp trên (bỏ đi). Lạ → ValueError."""
    if isinstance(d, str):
        try:
            d = json.loads(d)
        except ValueError:
            d = None
    out = {}
    for k, v in (d or {}).items() if isinstance(d, dict) else ():
        if k not in OPTIONS or v in (None, "", "inherit"):
            continue
        if not _valid(k, v):
            raise ValueError(f"{OPTIONS[k]['label']}: không có lựa chọn “{v}”")
        out[k] = v
    return out


def load(raw):
    """Đọc cột JSON đã lưu — bỏ qua mục lỗi thay vì làm hỏng cả trang."""
    try:
        return norm(raw)
    except ValueError:
        # Bỏ riêng mục lỗi (vd. bài nhạc nền đã bị xoá → theo cấp trên), giữ các mục khác
        try:
            d = json.loads(raw) if isinstance(raw, str) else raw
        except ValueError:
            return {}
        out = {}
        for k, v in (d.items() if isinstance(d, dict) else ()):
            try:
                out.update(norm({k: v}))
            except ValueError:
                pass
        return out


def resolve(settings, series_raw=None, project_raw=None):
    """Trả (cấu hình hiệu lực, nguồn của từng mục: 'video' | 'series' | 'mac_dinh')."""
    eff, src = defaults(settings), {k: "mac_dinh" for k in KEYS}
    for level, raw in (("series", series_raw), ("video", project_raw)):
        for k, v in load(raw).items():
            eff[k], src[k] = v, level
    return eff, src


def label(key, val):
    if key == "voice" and isinstance(val, str) and val.startswith("cit:"):
        return f"{val[4:]} (CIT Voice Studio)"
    if key == "music" and val not in ("none", "auto"):
        from . import music as MU
        t = MU.info(val)
        return t["title"] if t else val
    if key == "music_volume" and isinstance(val, str) and val.isdigit():
        return f"{val} %"
    return next((l for v, l in OPTIONS[key]["choices"] if v == val), val)


def summary(eff):
    """1 dòng tiếng Việt cho nhật ký dựng."""
    if eff["renderer"] == "museai":
        return f"MuseAI · AI kịch bản {eff['script_model']} · AI điều khiển {eff['museai_model']}"
    voice = "không giọng" if eff["voice"] == "silent" else label("voice", eff["voice"]).split(" —")[0]
    if eff["renderer"] == "stickman":
        head = "Hoạt hình · " + label("stick_style", eff.get("stick_style") or "b1").split(" —")[0]
        extra = ([] if eff.get("art_review", "on") == "on" else ["không xem lại hình"]) + \
            ([] if eff.get("sfx", "light") == "none" else ["hiệu ứng âm thanh"])
        head += "".join(" · " + x for x in extra)
    else:
        head = "Tại máy"
    rate = "" if eff["voice_rate"] == "+0%" else f" {eff['voice_rate']}"
    mus = eff.get("music") or "none"
    mus = "" if mus == "none" else " · nhạc nền " + ("tự chọn" if mus == "auto" else label("music", mus))
    prov = eff.get("ai_provider") or "claude"
    ai_lbl = f"Antigravity{(' · ' + eff['agy_model']) if eff.get('agy_model') else ''}" if prov == "agy" \
        else f"Claude · {eff['script_model']}"
    return f"{head} · giọng {voice}{rate}{mus} · AI {ai_lbl}"


def options_payload(settings=None):
    out = {"keys": list(KEYS), "defaults": defaults(settings),
           "options": {k: {"label": o["label"], "note": o.get("note", ""),
                           "choices": [{"value": v, "label": l} for v, l in o["choices"]]}
                       for k, o in OPTIONS.items()}}
    try:
        from . import voice as V
        cit = [{"value": "cit:" + v["id"], "label": f"{v['name']} — {v['description'] or 'CIT Voice Studio'}"}
               for v in V.cit_voices()]
    except Exception:
        cit = []
    ch = out["options"]["voice"]["choices"]
    out["options"]["voice"]["choices"] = cit + ch
    out["cit_online"] = bool(cit)
    try:
        from . import music as MU
        out["options"]["music"]["choices"] += [
            {"value": t["id"], "label": t["title"] + (f" — {t['mood']}" if t["mood"] else "")
             + (f" ({t['license']})" if t["license"] else "")} for t in MU.library()]
    except Exception:
        pass
    try:
        from . import ai_provider as AP
        agy_m = AP.agy_models(force=False)
        out["options"]["agy_model"]["choices"] = [{"value": "", "label": "Mặc định của Antigravity CLI"}] + agy_m
        out["agy_online"] = bool(AP.agy_bin())
    except Exception:
        out["agy_online"] = False
    return out
