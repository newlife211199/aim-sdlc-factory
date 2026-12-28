"""Hiệu ứng âm thanh khớp hình (v2.4, build key `sfx`) — tổng hợp bằng code (numpy), không dùng file mẫu
nên không có vấn đề bản quyền.

Học từ các video explainer "mọi âm thanh đều là code, khớp đúng hành động" (awesome-opus5-5-videos):
mỗi sự kiện hình (lớp bật ra, trượt vào, rơi xuống, chữ đập, bi chạm đáy, mốc thời gian sáng…) có một tiếng
ngắn ở đúng thời điểm. Âm lượng thấp, nằm dưới giọng đọc; nhạc nền (music.py) trộn sau và vẫn né giọng.

  events: [(giây, loại)] với loại ∈ pop, whoosh, thud, ding, tick, clink, slam, scratch, swish
  mix_into(wav_in, events, level) — cộng thẳng vào track giọng (WAV PCM 16-bit) rồi ghi đè.
"""
import math
import wave

import numpy as np

SR = 44100
LEVELS = {"light": 0.20, "medium": 0.32}
KIND_GAIN = {"swish": 0.55, "whoosh": 0.75}   # tiếng chuyển cảnh/chuyển ảnh nhỏ hơn (Hoang 17/11/2026)
MIN_GAP = {"pop": 0.07, "whoosh": 0.25, "thud": 0.12, "ding": 0.3, "tick": 0.06, "clink": 0.045,
           "slam": 0.15, "scratch": 0.35, "swish": 0.4}


def _t(sec):
    return np.arange(int(SR * sec)) / SR


def _noise(n, seed):
    return np.random.default_rng(seed).standard_normal(n)


def _lp(x, a):
    """Lọc thông thấp 1 cực (a 0–1, nhỏ = tối hơn)."""
    y = np.empty_like(x)
    acc = 0.0
    for i, v in enumerate(x):
        acc += a * (v - acc)
        y[i] = acc
    return y


def _bp(x, lo_a, hi_a):
    return _lp(x, hi_a) - _lp(x, lo_a)


def _synth(kind, seed=0):
    if kind == "pop":
        t = _t(0.09)
        f = 520 + 900 * t / t[-1]
        return np.sin(2 * math.pi * np.cumsum(f) / SR) * np.exp(-t * 45) * 0.9
    if kind == "whoosh":
        t = _t(0.38)
        env = np.sin(np.pi * t / t[-1]) ** 2
        return _bp(_noise(len(t), seed + 1), 0.02, 0.25) * env * 2.2
    if kind == "swish":
        t = _t(0.5)
        env = np.sin(np.pi * t / t[-1]) ** 3
        return _bp(_noise(len(t), seed + 2), 0.01, 0.12) * env * 2.6
    if kind == "thud":
        t = _t(0.22)
        f = 110 - 50 * t / t[-1]
        body = np.sin(2 * math.pi * np.cumsum(f) / SR) * np.exp(-t * 22)
        click = _lp(_noise(len(t), seed + 3), 0.3) * np.exp(-t * 120) * 0.6
        return body + click
    if kind == "ding":
        t = _t(0.7)
        return (np.sin(2 * math.pi * 1318 * t) + 0.45 * np.sin(2 * math.pi * 2636 * t)
                + 0.2 * np.sin(2 * math.pi * 3954 * t)) * np.exp(-t * 6.5) * 0.45
    if kind == "tick":
        t = _t(0.03)
        return _bp(_noise(len(t), seed + 4), 0.2, 0.9) * np.exp(-t * 260) * 0.9
    if kind == "clink":
        t = _t(0.14)
        f = 2600 + (seed % 7) * 230
        return (np.sin(2 * math.pi * f * t) + 0.5 * np.sin(2 * math.pi * f * 1.51 * t)) * np.exp(-t * 38) * 0.35
    if kind == "slam":
        t = _t(0.3)
        low = np.sin(2 * math.pi * 62 * t) * np.exp(-t * 14)
        hit = _lp(_noise(len(t), seed + 5), 0.5) * np.exp(-t * 40) * 0.8
        return (low + hit) * 0.9
    if kind == "scratch":   # bút lướt nhẹ
        t = _t(0.45)
        env = np.sin(np.pi * t / t[-1]) * (0.6 + 0.4 * np.sin(2 * math.pi * 11 * t) ** 2)
        return _bp(_noise(len(t), seed + 6), 0.15, 0.6) * env * 0.5
    return np.zeros(1)


_CACHE = {}


def sound(kind, seed=0):
    key = (kind, seed % 8 if kind == "clink" else 0)
    if key not in _CACHE:
        s = _synth(kind, key[1])
        peak = float(np.max(np.abs(s))) or 1.0
        _CACHE[key] = (s / peak).astype(np.float32)
    return _CACHE[key]


def thin(events):
    """Bỏ tiếng cùng loại quá sát nhau (nghe rè), giữ thứ tự thời gian."""
    out, last = [], {}
    for t, k in sorted(events):
        if k in MIN_GAP and t - last.get(k, -9) >= MIN_GAP[k]:
            out.append((t, k))
            last[k] = t
    return out


def mix_into(wav_path, events, level="light"):
    """Cộng hiệu ứng vào file WAV (PCM 16-bit) tại chỗ. Trả số tiếng đã thêm."""
    gain = LEVELS.get(level, 0)
    if not gain or not events:
        return 0
    with wave.open(wav_path, "rb") as w:
        ch, sw, sr, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(n)
    if sw != 2:
        return 0
    a = np.frombuffer(raw, dtype=np.int16).astype(np.float32).reshape(-1, ch) / 32768.0
    ev = thin(events)
    for i, (t, k) in enumerate(ev):
        s = sound(k, i)
        if sr != SR:
            s = np.interp(np.arange(0, len(s), SR / sr), np.arange(len(s)), s)
        p = int(t * sr)
        if p >= len(a) or p < 0:
            continue
        e = min(len(a), p + len(s))
        a[p:e] += (s[:e - p] * gain * KIND_GAIN.get(k, 1.0))[:, None]
    peak = float(np.max(np.abs(a))) if len(a) else 0
    if peak > 0.98:   # chống vỡ tiếng: nén nhẹ phần đỉnh thay vì cắt cụt
        a = np.tanh(a * 1.2) / math.tanh(1.2)
    out = (np.clip(a, -1, 1) * 32767).astype(np.int16)
    with wave.open(wav_path, "wb") as w:
        w.setnchannels(ch)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(out.tobytes())
    return len(ev)
