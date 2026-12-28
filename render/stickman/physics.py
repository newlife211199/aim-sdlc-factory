"""Vật lý nhỏ cho chuyển động lớp hình (v2.9) — thay dao động sin cố định.

Ý tưởng lấy từ github.com/JDhruv14/line-art-animation (lib/motion.ts, MIT © JDhruv14):
lò xo tắt dần cho thứ "đeo/treo/bật ra", sin nhiều tầng cho chuyển động chờ không lộ vòng lặp,
minimum-jerk cho quãng trượt. Khác bản gốc: ở đây mọi hàm là HÀM THUẦN theo thời gian (công thức đóng,
không giữ trạng thái giữa các khung) vì ảnh tĩnh xem lại / ảnh xem trước cần lấy khung ở thời điểm bất kỳ.
"""
import hashlib
import math


def spring(t, zeta=0.42, freq=2.3):
    """Đáp ứng bước của lò xo tắt dần: 0 lúc t=0 → vượt quá 1 một chút → dừng ở 1."""
    if t <= 0:
        return 0.0
    w = 2 * math.pi * freq
    if zeta >= 1:
        return 1 - math.exp(-w * t) * (1 + w * t)
    r = math.sqrt(1 - zeta * zeta)
    wd = w * r
    return 1 - math.exp(-zeta * w * t) * (math.cos(wd * t) + zeta / r * math.sin(wd * t))


def impulse(t, freq=2.0, decay=4.5):
    """Đáp ứng một cú đẩy: 0 → nảy lên (≈1) → dao động tắt dần về 0."""
    if t <= 0:
        return 0.0
    return math.exp(-decay * t) * math.sin(2 * math.pi * freq * t) * (1 + decay / (2 * math.pi * freq))


def wobble(t, k=1.0):
    """Sin 3 tầng — trôi hữu cơ, không lộ chu kỳ (biên độ ≈ ±1)."""
    return (math.sin(t * 1.3 * k) * 0.6 + math.sin(t * 2.7 * k + 1.7) * 0.3
            + math.sin(t * 5.1 * k + 4.1) * 0.1)


def min_jerk(s):
    s = max(0.0, min(1.0, s))
    return s * s * s * (10 - 15 * s + 6 * s * s)


def phase(key):
    """Pha cố định theo tên lớp (các lớp không lắc cùng nhịp, dựng lại vẫn y như cũ)."""
    return int(hashlib.md5(str(key).encode("utf-8")).hexdigest()[:6], 16) / 0xFFFFFF * 2 * math.pi
