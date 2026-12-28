"""Dò nhịp (BPM + phách đầu) của bài nhạc nền để CẮT CẢNH ĐÚNG PHÁCH (v2.6, build key `beat_sync`).

Học từ cách làm "song → lưới phách → mọi điểm cắt rơi đúng phách" (awesome-opus5-5-videos). Ở đây giọng đọc
quyết định nội dung, nên chỉ kéo dài phần nghỉ cuối mỗi cảnh (0,15 s → tối đa 1 phách) để điểm chuyển cảnh
rơi đúng phách nhạc. Nhạc được ghép lặp từ giây 0 (music.mix dùng -stream_loop), nên lưới phách lặp theo
độ dài bài.

    info(track_id) → {"bpm", "offset", "duration"} | None   (nhớ ở data/music/.beats.json)
    grid(info, total) → [giây của từng phách trong 0..total]
"""
import json
import os
import subprocess

import numpy as np

from render import music as MU

SR = 22050
HOP = 512
CACHE = os.path.join(MU.DIR, ".beats.json")


def _pcm(path, sec=150):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-t", str(sec), "-i", path, "-ac", "1", "-ar", str(SR),
                          "-f", "s16le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def _duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                         capture_output=True, text=True).stdout.strip()
    return float(out)


def detect(path):
    """Ước lượng BPM (70–160) bằng tự tương quan của đường "độ mạnh khởi âm", rồi chọn pha khớp nhất."""
    a = _pcm(path)
    n = (len(a) - 2048) // HOP
    if n < 200:
        return None
    win = np.hanning(2048).astype(np.float32)
    frames = np.lib.stride_tricks.as_strided(a, shape=(n, 2048), strides=(a.strides[0] * HOP, a.strides[0]))
    mag = np.log1p(np.abs(np.fft.rfft(frames * win, axis=1)) * 10)
    flux = np.maximum(0, np.diff(mag, axis=0)).sum(axis=1)
    flux = flux - np.convolve(flux, np.ones(16) / 16, mode="same")   # bỏ nền chậm
    flux = np.maximum(flux, 0)
    fps = SR / HOP
    lo, hi = int(fps * 60 / 160), int(fps * 60 / 70)
    ac = np.correlate(flux, flux, mode="full")[len(flux) - 1:]
    lags = np.arange(lo, hi + 1)
    # ưu tiên nhẹ nhịp quanh 110 BPM (tránh nhầm nửa/gấp đôi)
    bpm_l = 60 * fps / lags
    score = ac[lags] * np.exp(-0.5 * (np.log2(bpm_l / 110) / 0.9) ** 2)
    lag = lags[int(np.argmax(score))]
    # tinh chỉnh lag bằng nội suy parabol
    if lo < lag < hi:
        y0, y1, y2 = ac[lag - 1], ac[lag], ac[lag + 1]
        den = y0 - 2 * y1 + y2
        lag = lag + (0.5 * (y0 - y2) / den if den else 0)
    period = lag / fps
    phases = np.linspace(0, period, 48, endpoint=False)
    best, off = -1, 0.0
    for ph in phases:
        idx = ((ph + np.arange(0, len(flux) / fps - ph, period)) * fps).astype(int)
        idx = idx[idx < len(flux)]
        s = flux[idx].sum()
        if s > best:
            best, off = s, ph
    return {"bpm": round(float(60 / period), 2), "offset": round(float(off), 3), "duration": round(_duration(path), 3)}


def info(track_id):
    path = MU.file_path(track_id) if track_id else None
    if not path:
        return None
    st = os.stat(path)
    key = f"{track_id}|{st.st_size}"
    try:
        with open(CACHE, encoding="utf-8") as f:
            cache = json.load(f)
    except (OSError, ValueError):
        cache = {}
    if key in cache:
        return cache[key]
    try:
        res = detect(path)
    except Exception:
        res = None
    cache[key] = res
    try:
        with open(CACHE + ".tmp", "w", encoding="utf-8") as f:
            json.dump(cache, f)
        os.replace(CACHE + ".tmp", CACHE)
    except OSError:
        pass
    return res


def grid(inf, total):
    if not inf or not inf.get("bpm"):
        return []
    period = 60.0 / inf["bpm"]
    dur = inf["duration"] or total
    one = list(np.arange(inf["offset"], dur - 1e-3, period))
    out, base = [], 0.0
    while base < total + period and dur > 0:
        out += [base + b for b in one if base + b <= total + period]
        base += dur
    return out


def snap_tails(speech, tail, beats, max_extra=None):
    """Thời lượng cảnh = lời + nghỉ, kéo nghỉ thêm tối đa 1 phách để điểm cắt rơi đúng phách.
    Trả (thời lượng từng cảnh, số điểm cắt đã khớp phách)."""
    if not beats:
        return [round(s + tail, 3) for s in speech], 0
    period = (beats[1] - beats[0]) if len(beats) > 1 else 0.5
    max_extra = period * 1.02 if max_extra is None else max_extra
    durs, t, hit = [], 0.0, 0
    for s in speech:
        end = t + s + tail
        nxt = next((b for b in beats if b >= end - 0.02), None)
        if nxt is not None and nxt - end <= max_extra:
            end, hit = nxt, hit + 1
        d = round(end - t, 3)
        # khớp với lưới khung hình 30 fps để không trôi
        d = round(round(d * 30) / 30, 3)
        durs.append(d)
        t += d
    return durs, hit
