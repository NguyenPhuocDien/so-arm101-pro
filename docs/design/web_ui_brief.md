# Design brief: SO-ARM101 Pro Control Center (redesign)

## Goal
Rebuild `ui/index.html` (and `ui/static/*` if you split files) so a first-time user can set up and drive two Leader/Follower pairs without reading docs. The current page looks like generic AI output (dark navy, rounded cards, pill badges, everything the same weight). Replace it.

## Hard constraints
- Zero external dependencies: no CDN, no npm, no build step. Plain HTML/CSS/JS served by `ui/server.py` (Python stdlib http.server). Must work offline.
- Do NOT change the HTTP API contract in `ui/server.py`. You may ADD static-file serving for `ui/static/` and new endpoints if needed, but keep existing ones:
  GET /api/status, GET /api/ports, GET /api/camera?name=, POST /api/backend {backend}, /api/connect {side}, /api/move {side,targets}, /api/pose {side,pose}, /api/estop, /api/ping {side}, /api/config {left_port,right_port}.
- Backends: `mock`, `lerobot`, `feetech_raw`. Default stays `mock`.
- Joints: shoulder_pan, shoulder_lift, elbow_flex, wrist_flex, wrist_roll, gripper. Limits come from `status.config.joint_limits_deg`.
- Poses: home, ready_above_workspace, rest.
- Language: Vietnamese UI text, short and plain. Technical terms (COM, Follower, Leader, Torque) stay in English.
- Desktop first (1280px+), must not break at 900px. Keyboard accessible, visible focus, WCAG AA contrast.

## Visual direction (avoid the "AI generated" look)
- Light theme. Warm off-white paper background, near-black text, ONE accent colour (Seeed green, about #6fa80f) used only for primary actions and "connected" state. Red is reserved exclusively for E-STOP and faults.
- No gradients, no glow, no glassmorphism, no emoji, no purple/blue neon, no stacked rounded cards with identical padding. Use flat panels separated by thin rules and whitespace; vary scale and weight to build hierarchy.
- Typography: system font stack only (Segoe UI Variable / Segoe UI), tabular numerals for angles and telemetry, a monospace face for COM ports and the log.
- Feels like a lab instrument / machine controller panel, not a SaaS dashboard.

## Layout and interaction
1. Top bar: product name, backend switch (segmented control, 3 options, with a one-line explanation of the selected one), connection summary, and a permanently visible E-STOP button (large, red, always on screen, also bound to the Space key and Esc).
2. Setup guide as a numbered vertical or horizontal stepper that reflects real state and can be collapsed once done:
   1) Cắm cáp USB + nguồn (show the power rule plainly: Follower 12V, Leader 5V, never swap)
   2) Quét cổng COM (list real USB ports, hide Bluetooth, let the user click a port to assign it to Trái or Phải)
   3) Lưu cấu hình
   4) Connect từng tay
   5) Ping 6 servo (show 6 dots, green/red per servo ID)
   6) Điều khiển
   Steps unlock in order and say what is blocking the next one.
3. Two arm panels (Trái, Phải) side by side. Each has:
   - A live side-view SVG drawing of the arm whose links rotate with the current joint angles (build it from simple lines/circles; no libraries). This is the main "intuitive" element.
   - Per-joint control: slider plus numeric input plus -/+ nudge buttons (1 deg, Shift = 5 deg), showing min/max range and a marker for the current reading.
   - Gripper as a dedicated Mở / Đóng control with an open-percent readout and the load/current number so the user can tell if an object is gripped.
   - Pose buttons (Home, Ready, Rest) and Connect / Ping.
   - Telemetry strip: voltage, temperature, load, current per joint, with a warning style when temperature > 55 C or voltage is outside the expected range for the role.
   - Send moves on release (not on every input event) and show a "đang di chuyển" state.
4. "Đồng bộ 2 tay" toggle that mirrors a pose to both arms.
5. Camera panel: refresh button and auto-refresh toggle for /api/camera, graceful empty state in mock mode.
6. Log panel at the bottom: collapsible, level-coloured, newest first, with a clear button.
7. States: every empty, loading, disconnected, error state must have a helpful message and a next action. Errors show inline, never `alert()`.
8. Remember the last backend choice and collapsed/expanded panels in localStorage.

## Process
- Read `ui/server.py` and the current `ui/index.html` first.
- Keep the code organised: `ui/index.html`, `ui/static/app.css`, `ui/static/app.js`. Add static serving to `ui/server.py` (path-traversal safe, correct content types).
- Do not touch anything outside `ui/`.
- Verify: run `python -c "import ast,sys;ast.parse(open('ui/server.py',encoding='utf-8').read())"` with `.venv\Scripts\python.exe`, then start the server on a spare port (e.g. 8799) in mock mode, fetch `/`, `/static/app.css`, `/static/app.js`, `/api/status` and confirm HTTP 200, then stop it.
- Finish with a short summary of files changed and any decisions the user should know about.
