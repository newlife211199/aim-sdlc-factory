"""Căn thời gian TỪNG CHỮ của lời đọc với giọng thật (v2.6, phụ đề karaoke, chữ động khớp lời).

Cách làm: faster-whisper (chạy tại máy, model "small" int8 ở data/models/whisper, tải 1 lần ~470 MB)
nhận dạng giọng kèm mốc thời gian từng chữ. Chữ nhận dạng có thể sai ("sời" thay "trời", "400" thay
"bốn trăm") nên KHÔNG dùng chữ của máy: chỉ lấy MỐC THỜI GIAN, rồi khớp về đúng chữ của kịch bản
(so chuỗi đã bỏ dấu, difflib). Đoạn chữ không khớp được → chia theo độ dài chữ giữa 2 mốc khớp gần nhất.
Không có faster-whisper / lỗi → ước lượng theo năng lượng âm thanh (chia chữ đều trên các đoạn có tiếng).

    words(mp3, text) → [{"w": chữ đúng kịch bản, "s": giây bắt đầu, "e": giây kết thúc}], cách làm
Kết quả nhớ ở <mp3>.words.json (khoá = băm chữ + kích thước/mtime file âm thanh).
"""
import difflib
import hashlib
import json
import os
import re
import subprocess
import threading
import unicodedata

import numpy as np

from render import voicetags

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.environ.get("VIDEO_TOOL_DATA_DIR") or os.path.join(ROOT, "data")
MODEL_DIR = os.path.join(DATA, "models", "whisper")
MODEL_NAME = os.environ.get("VIDEO_TOOL_WHISPER_MODEL", "small")
SR = 16000
VERSION = 1

_model, _lock = None, threading.Lock()


def script_words(text):
    return voicetags.strip(text or "").split()


def _norm(w):
    w = unicodedata.normalize("NFD", w.lower().replace("đ", "d"))
    return re.sub(r"[^a-z0-9]", "", "".join(c for c in w if unicodedata.category(c) != "Mn"))


def _pcm(path):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def available():
    try:
        import faster_whisper  # noqa
        return True
    except Exception:
        return False


def _get_model():
    global _model
    with _lock:
        if _model is None:
            from faster_whisper import WhisperModel
            _model = WhisperModel(MODEL_NAME, device="cpu", compute_type="int8", download_root=MODEL_DIR,
                                  cpu_threads=max(2, (os.cpu_count() or 4) // 2))
        return _model


def _asr(audio):
    m = _get_model()
    with _lock:   # 1 lần nhận dạng mỗi lúc (model dùng chung, tiết kiệm RAM/CPU khi dựng)
        segs, _ = m.transcribe(audio, language="vi", word_timestamps=True, beam_size=1,
                               condition_on_previous_text=False)
        return [(w.word.strip(), float(w.start), float(w.end)) for s in segs for w in (s.words or []) if w.word.strip()]


def _energy_spans(audio):
    """Các đoạn có tiếng (s, e) theo năng lượng 20 ms."""
    hop = SR // 50
    n = len(audio) // hop
    if n == 0:
        return []
    rms = np.sqrt(np.mean(audio[:n * hop].reshape(n, hop) ** 2, axis=1))
    thr = max(0.012, np.percentile(rms, 90) * 0.12)
    on = rms > thr
    spans, start = [], None
    for i, v in enumerate(on):
        if v and start is None:
            start = i
        if not v and start is not None:
            if i - start >= 3:
                spans.append([start / 50, i / 50])
            start = None
    if start is not None:
        spans.append([start / 50, n / 50])
    merged = []   # lỗ < 120 ms là trong 1 câu
    for s in spans:
        if merged and s[0] - merged[-1][1] < 0.12:
            merged[-1][1] = s[1]
        else:
            merged.append(s)
    return merged


def _spread(words, t0, t1):
    """Chia [t0, t1] cho các chữ theo độ dài (chữ dài đọc lâu hơn)."""
    if not words:
        return []
    wts = [len(w) + 2 for w in words]
    tot = sum(wts)
    out, t = [], t0
    for w, k in zip(words, wts):
        d = (t1 - t0) * k / tot
        out.append({"w": w, "s": round(t, 3), "e": round(t + d, 3)})
        t += d
    return out


def _by_energy(words, audio):
    spans = _energy_spans(audio) or [[0.0, len(audio) / SR]]
    tot = sum(e - s for s, e in spans)
    out, i = [], 0
    # chia chữ cho từng đoạn có tiếng theo tỉ lệ thời lượng
    for j, (s, e) in enumerate(spans):
        k = len(words) - i if j == len(spans) - 1 else round(len(words) * (e - s) / tot)
        out += _spread(words[i:i + k], s, e)
        i += k
    return out


def _by_asr(words, rec):
    """Khớp chữ kịch bản với chữ nhận dạng (đã bỏ dấu); số/viết tắt lệch → nội suy giữa các mốc."""
    a = [_norm(w) for w in words]
    b = [_norm(w) for w, _, _ in rec]
    times = [None] * len(words)
    for blk in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        for k in range(blk.size):
            if a[blk.a + k]:
                times[blk.a + k] = (rec[blk.b + k][1], rec[blk.b + k][2])
    end_all = rec[-1][2] if rec else 0.0
    out, i = [], 0
    while i < len(words):
        if times[i]:
            out.append({"w": words[i], "s": round(times[i][0], 3), "e": round(times[i][1], 3)})
            i += 1
            continue
        j = i
        while j < len(words) and not times[j]:
            j += 1
        t0 = out[-1]["e"] if out else (rec[0][1] if rec else 0.0)
        t1 = times[j][0] if j < len(words) else max(t0 + 0.25 * (j - i), end_all)
        out += _spread(words[i:j], t0, max(t0 + 0.08 * (j - i), t1))
        i = j
    return out


def words(mp3, text):
    """Mốc từng chữ của `text` trong file giọng `mp3`. Trả ([{w,s,e}], 'whisper'|'energy'|'none')."""
    ws = script_words(text)
    if not ws or not os.path.exists(mp3):
        return [], "none"
    st = os.stat(mp3)
    key = hashlib.sha1(json.dumps([VERSION, MODEL_NAME, text, st.st_size, int(st.st_mtime)],
                                  ensure_ascii=False).encode()).hexdigest()[:16]
    cache = mp3 + ".words.json"
    try:
        with open(cache, encoding="utf-8") as f:
            c = json.load(f)
        if c.get("key") == key:
            return c["words"], c["method"]
    except (OSError, ValueError, KeyError):
        pass
    try:
        audio = _pcm(mp3)
    except Exception:
        return [], "none"
    method = "energy"
    res = None
    if available():
        try:
            rec = _asr(audio)
            matched = sum(1 for x in difflib.SequenceMatcher(None, [_norm(w) for w in ws],
                                                             [_norm(w) for w, _, _ in rec]).get_matching_blocks())
            if rec and matched:
                res, method = _by_asr(ws, rec), "whisper"
        except Exception:
            res = None
    if res is None:
        res = _by_energy(ws, audio)
    # mốc tăng dần, không chồng
    last = 0.0
    for x in res:
        x["s"] = max(x["s"], last)
        x["e"] = max(x["e"], x["s"] + 0.05)
        last = x["s"]
    try:
        with open(cache, "w", encoding="utf-8") as f:
            json.dump({"key": key, "method": method, "words": res}, f, ensure_ascii=False)
    except OSError:
        pass
    return res, method


def find(words_t, phrase, after=0.0):
    """Giây bắt đầu của cụm chữ `phrase` trong lời đọc đã căn (khớp bỏ dấu); không thấy → None."""
    p = [_norm(w) for w in phrase.split() if _norm(w)]
    if not p or not words_t:
        return None
    a = [_norm(x["w"]) for x in words_t]
    best, bt = 0.0, None
    for i in range(len(a)):
        if words_t[i]["s"] < after - 0.01:
            continue
        hit = sum(1 for k in range(min(len(p), len(a) - i)) if a[i + k] == p[k])
        score = hit / len(p)
        if score > best + 1e-9:
            best, bt = score, words_t[i]["s"]
    return bt if best >= 0.5 else None
