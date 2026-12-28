"""Ảnh xem trước phong cách Người que vẽ bằng Claude (cảnh mẫu anim.DEMO_SCENE), lưu một lần.

    .venv/bin/python -m render.stickman.previews            # tạo cho phong cách chưa có
    .venv/bin/python -m render.stickman.previews --force cave cozy

Kết quả: <data>/previews/stick-<sid>-ai.jpg (API /api/stickman/styles/{sid}/preview ưu tiên ảnh này,
không có thì dùng cảnh mẫu vẽ bằng code). Hình Claude vẽ nhớ ở <data>/previews/stick_demo/<sid>/.
"""
import os
import sys
from concurrent.futures import ThreadPoolExecutor

from render.stickman import anim as N
from render.stickman import art as A
from render.stickman import styles as S

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA = os.environ.get("VIDEO_TOOL_DATA_DIR") or os.path.join(ROOT, "data")
PREV = os.path.join(DATA, "previews")


def ai_path(sid):
    return os.path.join(PREV, f"stick-{sid}-ai.jpg")


def make_one(sid, model="sonnet", force=False):
    out = ai_path(sid)
    if os.path.exists(out) and not force:
        return sid, "đã có"
    d = os.path.join(PREV, "stick_demo", sid)
    if force:
        try:
            os.remove(os.path.join(d, "stickman", "art.json"))
        except OSError:
            pass
    arts, n, err = A.make([N.DEMO_SCENE], d, sid, model=model)
    if not n:
        return sid, f"lỗi: {err}"
    N.preview_frame(sid, out + ".tmp.jpg", arts[0])
    os.replace(out + ".tmp.jpg", out)
    return sid, "xong"


def main(argv):
    force = "--force" in argv
    sids = [a for a in argv if a in S.STYLES] or list(S.STYLES)
    os.makedirs(PREV, exist_ok=True)
    with ThreadPoolExecutor(max_workers=6) as ex:
        for sid, msg in ex.map(lambda s: make_one(s, force=force), sids):
            print(f"{sid}: {msg}", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
