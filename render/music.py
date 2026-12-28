"""Nhạc nền (v1.7): thư viện nhạc trong data/music/ + trộn nhạc dưới giọng đọc bằng ffmpeg.

Thư viện: mọi file .mp3/.m4a/.wav/.ogg trong data/music/; data/music/music.json ghi tên bài, tâm trạng,
tác giả, giấy phép (bài nhạc Kevin MacLeod — incompetech.com — giấy phép CC BY 4.0: dùng miễn phí, kể cả
kiếm tiền, NHƯNG phải ghi nguồn → credit() trả dòng ghi nguồn để thêm vào caption khi đăng).
Hoang thêm bài riêng: chép file vào data/music/ (không có trong music.json = không có dòng ghi nguồn).

Cấu hình dựng: "music" = "none" | "auto" (chọn bài theo mã video, mỗi video một bài, ổn định) | tên file;
"music_volume" = low | medium | high. Nhạc tự nhỏ đi khi có giọng (sidechain ducking), lặp nếu ngắn
hơn video, mở/tắt dần 1 s / 2,5 s. Chỉ dùng khi dựng tại máy (MuseAI tự lo âm thanh).
"""
import hashlib
import json
import os
import subprocess

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.environ.get("VIDEO_TOOL_DATA_DIR") or os.path.join(BASE, "data")
DIR = os.path.join(DATA, "music")
EXTS = (".mp3", ".m4a", ".wav", ".ogg", ".aac")
VOLUMES = {"low": 0.12, "medium": 0.20, "high": 0.30}
# Thanh kéo âm lượng (v2.2): music_volume còn nhận "0".."100" (%) — 100 % = hệ số 0.5
# (Nhỏ ≈ 24 %, Vừa = 40 %, To hơn = 60 %).
MAX_GAIN = 0.5
VOICE_ONLY = "video_voice.mp4"  # bản video chỉ có giọng, để ghép lại nhạc sau khi dựng


def is_percent(v):
    return isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 100 or \
        isinstance(v, str) and v.isdigit() and 0 <= int(v) <= 100


def gain(volume):
    if is_percent(volume):
        return int(volume) / 100 * MAX_GAIN
    return VOLUMES.get(volume, VOLUMES["medium"])


def percent(volume):
    """Mức âm lượng dạng % cho thanh kéo."""
    return int(volume) if is_percent(volume) else round(gain(volume) / MAX_GAIN * 100)


def _manifest():
    try:
        with open(os.path.join(DIR, "music.json"), encoding="utf-8") as f:
            return json.load(f).get("tracks", {})
    except (OSError, ValueError):
        return {}


def library():
    """[{id (tên file), title, mood, artist, license, source}] — sắp theo tên."""
    try:
        files = sorted(f for f in os.listdir(DIR) if f.lower().endswith(EXTS) and not f.startswith("."))
    except OSError:
        return []
    man = _manifest()
    out = []
    for f in files:
        m = man.get(f, {})
        out.append({"id": f, "title": m.get("title") or os.path.splitext(f)[0], "mood": m.get("mood", ""),
                    "artist": m.get("artist", ""), "license": m.get("license", ""), "source": m.get("source", ""),
                    "credit": m.get("credit", ""), "uploaded": bool(m.get("uploaded")) or f not in man,
                    "auto": m.get("auto", True) is not False})
    return out


def _save_manifest(tracks):
    path = os.path.join(DIR, "music.json")
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError):
        doc = {}
    doc["tracks"] = tracks
    with open(path + ".part", "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
    os.replace(path + ".part", path)


MAX_UPLOAD = 40 * 1024 * 1024


def add_upload(filename, data, title="", mood="", credit_text="", in_auto=True):
    """Lưu bài admin tải lên vào data/music/ (không ghi đè bài cũ). Kiểm tra bằng ffprobe phải có âm thanh.
    Trả về id (tên file). Lỗi → ValueError (thông báo tiếng Việt)."""
    base = os.path.basename(str(filename or "")).strip()
    stem, ext = os.path.splitext(base)
    ext = ext.lower()
    if ext not in EXTS:
        raise ValueError("Chỉ nhận file nhạc " + ", ".join(e[1:] for e in EXTS))
    if not data:
        raise ValueError("File rỗng")
    if len(data) > MAX_UPLOAD:
        raise ValueError(f"File quá lớn (tối đa {MAX_UPLOAD // 1024 // 1024} MB)")
    stem = "".join(c for c in stem if c.isalnum() or c in " -_.()").strip(" .") or "nhac"
    stem = stem[:80]
    os.makedirs(DIR, exist_ok=True)
    name, k = stem + ext, 2
    while os.path.exists(os.path.join(DIR, name)):
        name, k = f"{stem} ({k}){ext}", k + 1
    tmp = os.path.join(DIR, "." + name + ".part")
    with open(tmp, "wb") as f:
        f.write(data)
    pr = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries",
                         "stream=codec_type:format=duration", "-of", "json", tmp],
                        capture_output=True, text=True)
    try:
        meta = json.loads(pr.stdout or "{}")
        ok = pr.returncode == 0 and meta.get("streams") and float(meta["format"]["duration"]) >= 3
    except (ValueError, KeyError, TypeError):
        ok = False
    if not ok:
        os.remove(tmp)
        raise ValueError("File không đọc được như nhạc (hỏng, hoặc ngắn hơn 3 giây)")
    os.replace(tmp, os.path.join(DIR, name))
    man = _manifest()
    man[name] = {"title": (title or stem).strip()[:80], "mood": (mood or "").strip()[:60],
                 "artist": "", "license": "Tự tải lên", "source": "",
                 "credit": (credit_text or "").strip()[:300], "uploaded": True, "auto": bool(in_auto)}
    _save_manifest(man)
    return name


def remove(track_id):
    """Xoá bài do admin tải lên (bài có sẵn không xoá được). False nếu không có / không được xoá."""
    t = info(track_id)
    if not t or not t["uploaded"] or not exists(track_id):
        return False
    os.remove(os.path.join(DIR, track_id))
    man = _manifest()
    man.pop(track_id, None)
    _save_manifest(man)
    return True


def file_path(track_id):
    return os.path.join(DIR, track_id) if exists(track_id) else None


def exists(track_id):
    return bool(track_id) and os.path.basename(track_id) == track_id and \
        os.path.isfile(os.path.join(DIR, track_id))


def pick(choice, key):
    """Bài sẽ dùng: None nếu không nhạc. 'auto' → chọn theo hash mã video (ổn định khi tạo lại)."""
    if not choice or choice == "none":
        return None
    if choice == "auto":
        lib = [t for t in library() if t["auto"]] or library()
        if not lib:
            return None
        return lib[int(hashlib.md5(str(key).encode()).hexdigest(), 16) % len(lib)]["id"]
    return choice if exists(choice) else None


def info(track_id):
    return next((t for t in library() if t["id"] == track_id), None)


def label_of(track_id):
    t = info(track_id)
    return t["title"] if t else track_id


def credit(track_id):
    """Dòng ghi nguồn bắt buộc theo giấy phép (rỗng nếu bài không cần / không rõ)."""
    t = info(track_id) or {}
    if t.get("credit"):
        return t["credit"]  # bài tự tải lên: dòng ghi nguồn do admin nhập
    if "CC BY" not in (t.get("license") or ""):
        return ""
    return (f"Nhạc: \"{t['title']}\" — {t['artist']} ({(t.get('source') or '').replace('https://', '')}), "
            f"giấy phép Creative Commons: By Attribution 4.0 (creativecommons.org/licenses/by/4.0)")


def mix(video_path, track_id, volume="medium", src=None):
    """Trộn nhạc vào video (giữ nguyên hình, chỉ mã hoá lại tiếng). Ghi .part rồi thay file.
    src = video nguồn (mặc định chính video_path), vd. bản chỉ có giọng khi ghép lại nhạc."""
    from render import jobctl
    vol = gain(volume)
    src = src or video_path
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                "-of", "csv=p=0", src], capture_output=True, text=True,
                               check=True).stdout.strip() or 0)
    fade_out = max(0.0, dur - 2.5)
    flt = (f"[0:a]asplit=2[voice][sc];"
           # loudnorm: mọi bài về cùng độ to (-16 LUFS) rồi mới hạ theo mức đã chọn.
           # v1.8 (Hoang 10/11/2026: nhạc "è è" không rõ): bỏ tiếng ù < 80 Hz, khoét dải giọng nói
           # (~1–3 kHz) để nhạc không lấn lời; ducking nhẹ + nhả chậm để nhạc không phập phồng giữa các câu.
           f"[1:a]loudnorm=I=-16:TP=-1.5:LRA=11,aformat=sample_rates=44100:channel_layouts=stereo,"
           f"highpass=f=80,equalizer=f=2000:t=o:w=1.5:g=-6,volume={vol},"
           f"afade=t=in:st=0:d=1,afade=t=out:st={fade_out:.2f}:d=2.5[bg];"
           f"[bg][sc]sidechaincompress=threshold=0.03:ratio=2.5:attack=80:release=1500[duck];"
           f"[voice][duck]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[a]")
    tmp = video_path + ".music.part"
    jobctl.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-stream_loop", "-1",
                "-i", os.path.join(DIR, track_id), "-filter_complex", flt,
                "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
                "-ar", "44100", "-ac", "2", "-t", f"{dur:.3f}", "-movflags", "+faststart",
                "-f", "mp4", tmp], check=True)
    os.replace(tmp, video_path)


def save_voice_only(video_path):
    """Sau khi dựng, trước khi trộn nhạc: giữ một bản chỉ có giọng cạnh video.mp4."""
    import shutil
    dst = os.path.join(os.path.dirname(video_path), VOICE_ONLY)
    shutil.copyfile(video_path, dst + ".part")
    os.replace(dst + ".part", dst)
    return dst


def voice_only(pdir, qc):
    """Đường dẫn bản chỉ có giọng; tạo nếu thiếu (video dựng trước v2.2):
    - video chưa có nhạc → chép chính nó;
    - video đã trộn nhạc → ghép lại tiếng từ narr/sNN.mp3 theo thời lượng từng cảnh (như lúc dựng).
    Không làm được → ValueError (tiếng Việt)."""
    from render import jobctl
    dst = os.path.join(pdir, VOICE_ONLY)
    if os.path.isfile(dst):
        return dst
    video = os.path.join(pdir, "video.mp4")
    if not os.path.isfile(video):
        raise ValueError("Video chưa được tạo")
    if not (qc or {}).get("music"):
        return save_voice_only(video)
    durs = (qc or {}).get("scene_durations") or []
    narr = [os.path.join(pdir, "narr", f"s{i + 1:02d}.mp3") for i in range(len(durs))]
    if not durs or not all(os.path.isfile(p) for p in narr):
        raise ValueError("Video này đã trộn nhạc từ trước và thiếu file giọng đọc (narr/) để tách lại — "
                         "hãy bấm “Tạo lại video” một lần, sau đó đổi nhạc thoải mái")
    args = ["ffmpeg", "-v", "error", "-y", "-i", video]
    for p in narr:
        args += ["-i", p]
    flt = "".join(f"[{i + 1}:a]aresample=44100,aformat=channel_layouts=stereo,"
                  f"apad=whole_dur={d:.3f},atrim=0:{d:.3f}[a{i}];" for i, d in enumerate(durs))
    flt += "".join(f"[a{i}]" for i in range(len(durs))) + f"concat=n={len(durs)}:v=0:a=1[a]"
    jobctl.run(args + ["-filter_complex", flt, "-map", "0:v", "-map", "[a]", "-c:v", "copy",
                       "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart",
                       "-f", "mp4", dst + ".part"], check=True)
    os.replace(dst + ".part", dst)
    return dst


def remix(pdir, track_id, volume):
    """Ghép lại nhạc nền cho video đã dựng: luôn đi từ bản chỉ có giọng (không chồng nhạc lên nhạc).
    track_id None → bỏ nhạc. Trả dict music cho qc.json (hoặc None)."""
    import shutil
    video = os.path.join(pdir, "video.mp4")
    with open(os.path.join(pdir, "qc.json"), encoding="utf-8") as f:
        qc = json.load(f)
    base = voice_only(pdir, qc)
    if not track_id:
        shutil.copyfile(base, video + ".music.part")
        os.replace(video + ".music.part", video)
        return None
    mix(video, track_id, volume, src=base)
    return {"track": track_id, "title": label_of(track_id), "credit": credit(track_id),
            "volume": percent(volume)}
