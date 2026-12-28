"""Template kiểu "whiteboard-video" (engine "stream") — nét bút liền mạch ink → color.

Dựa trên https://github.com/Cuongyd196/whiteboard-video (MIT, chép trong render/wbstream/).
Khác renderer mặc định (generic.render_scene: lật dần từng nhóm theo trục x):
  1. Vẽ sẵn ẢNH HOÀN CHỈNH của cảnh (tiêu đề + nét AI phác + chú thích) bằng đúng code của
     generic.py, theo màu của template.
  2. Mỗi nhóm của generic.scene_groups() thành 1 vùng (annotation "element"), theo thứ tự vẽ:
     tiêu đề → các cụm hình → chú thích. Thời gian chia theo lượng nét trong vùng, vẽ nối tiếp.
  3. RegionStreamRenderer của repo gốc vẽ từng vùng: đầu bút trượt theo lưới nét, hiện nét đen
     trước (ink, 2/3 thời gian) rồi quét màu thật (contour-wipe, 1/3), vùng chưa tới lượt ẩn hẳn.
Khung hình đưa thẳng vào ffmpeg (30 fps, 1080×1920, kèm giọng đọc) qua jobctl — bấm "Dừng"
là dừng ngay.
"""
import subprocess
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from render import generic as G
from render import jobctl
from render.wbstream import region_renderer as RR
from render.wbstream import stream_render as sr

W, H = G.W, G.H
OUT_FPS = 30
HAND_PNG = Path(__file__).resolve().parent / "wbstream" / "drawing-hand.png"
HAND_HEIGHT = 520          # px trên khung 1080×1920 (repo gốc chỉnh 493 cho 1080p ngang)
HOLD_MS = 700              # giữ hình hoàn chỉnh cuối cảnh
GAP_MS = 150               # nghỉ giữa hai vùng (nhấc bút)


class _Renderer(RR.RegionStreamRenderer):
    """Bản gốc + 2 sửa nhỏ: chỉ xử lý ô bao quanh đoạn nét (bản gốc tạo mặt nạ cả khung
    cho từng đoạn 2 px — quá chậm ở 1080×1920), và vùng không có nét/không còn chỗ vẽ thì
    vẫn ghi đủ khung (bản gốc gọi _lay_ink sai số tham số / bỏ khung → lệch thời gian)."""

    def _reveal_ink_segment(self, a, b, allowed):
        r = self.cfg.ink_reveal_radius + 2
        x0, x1 = max(0, min(a[0], b[0]) - r), min(self.out_w, max(a[0], b[0]) + r + 1)
        y0, y1 = max(0, min(a[1], b[1]) - r), min(self.out_h, max(a[1], b[1]) + r + 1)
        if x1 <= x0 or y1 <= y0:
            return
        seg = np.zeros((y1 - y0, x1 - x0), dtype=np.uint8)
        thick = max(1, self.cfg.ink_reveal_radius * 2 + 1)
        cv2.line(seg, (a[0] - x0, a[1] - y0), (b[0] - x0, b[1] - y0), 255,
                 thickness=thick, lineType=cv2.LINE_AA)
        rev = (seg > 0) & self.ink_pixels[y0:y1, x0:x1] & allowed[y0:y1, x0:x1]
        self.drawn[y0:y1, x0:x1][rev] = self.ink_paint[y0:y1, x0:x1][rev]

    def _lay_ink(self, writer, frames, samples, pen_lifts, *rest):
        return super()._lay_ink(writer, frames, samples, pen_lifts, rest[-1])

    def _wash_contour(self, writer, frames, allowed):
        if frames > 0 and not allowed.any():
            snap = self.drawn.astype(np.uint8)
            for _ in range(frames):
                writer.write(snap)
            return
        return super()._wash_contour(writer, frames, allowed)

    def render_frames(self, writer, total_ms):
        """= render_to() của bản gốc, nhưng ghi vào writer có sẵn (không qua file mp4v)."""
        cfg = self.cfg
        elements = sorted(self.ann["elements"], key=lambda e: e["reveal"]["startMs"])
        weight_sum = cfg.ink_weight + cfg.color_weight
        ms_per_frame = 1000.0 / cfg.fps
        cur_ms = 0.0

        def fill_static(until_ms):
            nonlocal cur_ms
            n = int(round((until_ms - cur_ms) / ms_per_frame))
            if n <= 0:
                return
            snap = self.drawn.astype(np.uint8)
            for _ in range(n):
                writer.write(snap)
            cur_ms += n * ms_per_frame

        for idx, element in enumerate(elements):
            reveal = element["reveal"]
            fill_static(reveal["startMs"])
            allowed = self._allowed_mask(element, elements[idx + 1:])
            dur_ms = reveal["durationMs"]
            ink_frames = max(1, round(dur_ms * cfg.ink_weight / weight_sum * cfg.fps / 1000))
            color_frames = max(1, round(dur_ms * cfg.color_weight / weight_sum * cfg.fps / 1000))
            path = self._region_grid_path(allowed)
            if path:
                samples, pen_lifts, sample_cell = self._grid_plan(path)
                self._lay_ink_grid(writer, ink_frames, samples, pen_lifts, sample_cell, path, allowed)
            else:
                self._lay_ink(writer, ink_frames, [], set(), allowed)
            cur_ms += ink_frames * ms_per_frame
            self._wash_contour(writer, color_frames, allowed)
            cur_ms += color_frames * ms_per_frame
        self.drawn[...] = self.color_img.astype(np.float32)
        fill_static(max(total_ms, cur_ms + 500))


class _FFWriter:
    """Giao diện như cv2.VideoWriter (write/release) nhưng đẩy thẳng khung BGR vào ffmpeg."""

    def __init__(self, cmd, cwd):
        self.p = jobctl.popen(cmd, stdin=subprocess.PIPE, cwd=cwd)
        self.n = 0

    def write(self, frame_bgr):
        if self.n % 15 == 0 and jobctl.is_cancelled():
            self.p.kill()
            jobctl.done(self.p)
            raise jobctl.Cancelled()
        self.p.stdin.write(np.ascontiguousarray(frame_bgr, dtype=np.uint8).tobytes())
        self.n += 1

    def close(self):
        self.p.stdin.close()
        self.p.wait()
        jobctl.done(self.p)
        return self.p.returncode


def scene_still(scene, num, tpl):
    """Ảnh hoàn chỉnh của cảnh (RGB) + danh sách khung vùng theo thứ tự vẽ."""
    groups = G.scene_groups(scene, num, tpl)
    img = G.paper_base(tpl)
    for fn, _, _, _ in groups:
        img.alpha_composite(G.layer(fn))
    top = G.title_bottom(scene.get("title", ""))
    rects = []
    for gi, (_, bbox, _, _) in enumerate(groups):
        x0, y0, x1, y1 = bbox
        if gi == 0:                                   # tiêu đề: đủ 2–3 dòng nếu dài
            x0, y0, x1, y1 = 40, 60, W - 40, top
        elif str(scene.get("caption") or "").strip() and gi == len(groups) - 1:
            x0, y0, x1, y1 = 40, 1490, W - 40, H - 20  # chú thích dưới (có thể 2 dòng)
        else:
            y0 = max(y0, top)                         # hình không lấn sang vùng tiêu đề
        rects.append((int(max(0, x0)), int(max(0, y0)), int(min(W, x1)), int(min(H, y1))))
    return img.convert("RGB"), rects


def _build_elements(renderer, rects, total_ms):
    """Chia thời gian vẽ theo lượng nét trong từng vùng (căn bậc 0.7 cho đỡ chênh)."""
    sx, sy = renderer.sx, renderer.sy
    weights = []
    for (x0, y0, x1, y1) in rects:
        ink = renderer.ink_pixels[int(y0 * sy):int(y1 * sy), int(x0 * sx):int(x1 * sx)].sum()
        weights.append(max(400.0, float(ink)) ** 0.7)
    n = len(rects)
    avail = max(n * 400, total_ms - HOLD_MS - GAP_MS * n)
    tot_w = sum(weights) or 1.0
    elements, t = [], GAP_MS
    for i, ((x0, y0, x1, y1), w) in enumerate(zip(rects, weights)):
        dur = int(max(400, avail * w / tot_w))
        elements.append({
            "id": f"g{i + 1}", "sequence": i + 1,
            "region": {"x": x0, "y": y0, "width": max(1, x1 - x0), "height": max(1, y1 - y0)},
            "reveal": {"startMs": int(t), "durationMs": dur, "protectedRegions": []},
        })
        t += dur + GAP_MS
    return elements


def render_scene(idx, scene, audio_path, out_path, workdir, tpl=None):
    """Cùng chữ ký/kết quả như generic.render_scene: 1 đoạn mp4 có giọng, trả về thời lượng (s)."""
    tpl = G.tpl_or_default(tpl)
    still, rects = scene_still(scene, idx + 1, tpl)
    seg_dur = round(G.audio_dur(audio_path) + 0.5, 2)
    total_ms = int(seg_dur * 1000)

    cfg = sr.Config(fps=OUT_FPS, cap_long_edge=max(W, H), target_hand_height=HAND_HEIGHT,
                    canvas_hex=G.TPL.hex_of(tpl["paper"]), ink_path_mode="grid",
                    color_fill="contour-wipe")
    img_bgr = cv2.cvtColor(np.asarray(still), cv2.COLOR_RGB2BGR)
    ann = {"canvas": {"width": W, "height": H}, "elements": []}
    rd = _Renderer(img_bgr, ann, cfg, HAND_PNG, bare_tip=not tpl.get("hand", True))
    assert (rd.out_w, rd.out_h) == (W, H), f"khung {rd.out_w}x{rd.out_h} ≠ {W}x{H}"
    ann["elements"] = _build_elements(rd, rects, total_ms)
    jobctl.check()

    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24",
           "-s", f"{W}x{H}", "-r", str(OUT_FPS), "-i", "-",
           "-i", audio_path, "-af", f"apad,atrim=0:{seg_dur}",
           "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
           "-r", str(OUT_FPS), "-t", str(seg_dur), out_path]
    wr = _FFWriter(cmd, workdir)
    try:
        rd.render_frames(wr, total_ms)
    except BrokenPipeError:
        pass  # ffmpeg đã đủ -t giây và đóng ống — phần thừa bỏ đi
    rc = wr.close()
    jobctl.check()
    assert rc == 0, f"ffmpeg scene {idx + 1} failed rc={rc}"
    return seg_dur


@lru_cache(maxsize=1)
def _hand_sprite():
    img = Image.open(HAND_PNG).convert("RGBA")
    img = img.crop(img.getchannel("A").getbbox())
    w = int(round(img.width * HAND_HEIGHT / img.height))
    return img.resize((w, HAND_HEIGHT), Image.LANCZOS)


def paste_hand(frame, tip):
    """Tay cầm bút của repo gốc (đầu bút ở góc trên trái) — dùng cho ảnh xem trước template."""
    hand = _hand_sprite()
    x, y = int(tip[0]), int(tip[1])
    frame.alpha_composite(hand, (max(0, min(W - 1, x)), max(0, min(H - 1, y))))
