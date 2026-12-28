"""Bộ dựng "Người que" (renderer=stickman) — riêng biệt với bộ vẽ whiteboard (render/generic.py).

Theo các phong cách Autopilot/Classic của github.com/kaomei/stickman-video-director (MIT) — chỉ lấy
phong cách, không dùng hình/asset của repo. Repo gốc tạo hình bằng AI tạo ảnh; ở đây Claude CLI
(gói của Hoang, không API trả tiền) vẽ mỗi cảnh thành SVG nhiều lớp, máy tự cử động từng lớp.

  styles.py — các phong cách (nền, màu, chữ, khu vực vẽ, chỉ dẫn vẽ cho AI)
  art.py    — gọi Claude vẽ SVG theo cảnh, lọc an toàn, nhớ đệm, đổi lớp SVG → ảnh RGBA
  anim.py   — cử động lớp theo thời gian lời đọc, tiêu đề, phụ đề, người dẫn (B5), hiệu ứng TV (B3),
              đẩy khung thẳng vào ffmpeg (30 fps, 1080×1920, H.264 + AAC)
"""
