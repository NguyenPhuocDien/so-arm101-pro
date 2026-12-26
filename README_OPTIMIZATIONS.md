# SO-ARM101 Pro (Windows 11) — Bộ phần mềm hoàn chỉnh

Thiết kế mặc định chuẩn theo bộ **Seeed Studio | Hugging Face — SO-ARM101 Pro** của bạn:
**1 cặp = 1 Follower (12V DC, tay chấp hành) + 1 Leader (5V DC, tay cầm điều khiển)**.
*(Vẫn hỗ trợ sẵn cấu hình mở rộng 2 cặp Bimanual nếu sau này bạn lắp thêm cặp thứ 2.)*

---

## Cấu trúc & các thành phần đã cài sẵn (`q:\SO-ARM101_Pro`)

- **Web Control UI (`ui/server.py` + `ui/index.html` + `ui/static/*`):**
  - Mở tại `http://127.0.0.1:8787/` bằng `.\scripts\6_launch_ui.ps1`. Trang gốc là menu chính với ba khu vực: **Điều khiển thiết bị** (`/device`), **Mô phỏng VLA** (`/vla`), **Trò chơi** (`/games`). Cách dùng: [`ui/HUONG_DAN_WEB_UI.md`](ui/HUONG_DAN_WEB_UI.md).
  - Trang `/device` hiển thị trực quan **Follower (12V · Torque ON)** bên trái và **Leader (5V · Torque OFF)** bên phải kèm hình cánh tay SVG xoay theo góc thật.
  - Có nút **Bật Teleop (Leader 5V → Follower 12V)** trực tiếp trên web, kiểm tra an toàn điện áp riêng cho từng vai trò (`12V ± 10%` cho Follower, `4.4–5.8V` cho Leader — cảnh báo ngay nếu cắm nhầm 12V vào Leader!), và nút đỏ **E-STOP (`Esc` / `Space`)**.
  - Hỗ trợ 3 backend độc lập: **`Mô phỏng`** / **`LeRobot`** / **`Serial trực tiếp` (`feetech_raw_driver.py`, không phụ thuộc LeRobot)**.
- **Engine Teleop 100 Hz độ trễ thấp (`scripts/fast_bimanual_teleop.py` + `scripts/5_fast_teleop.ps1`):**
  - Bỏ `sync_read` thừa trong vòng lặp, có **Soft-start ramp tối thiểu `1.5s`** (tự kéo dài theo khoảng cách 2 tay), **giới hạn bước `2°/tick`** (`--max_step_deg`), **lọc mượt EMA (`--alpha 0.7`)**, **Windows high-res timer (`1ms`)**, và hiển thị thông số gọn `5 Hz`.
- **MCP Server cho AI Agent (`mcp_server/so101_pro_mcp.py`):**
  - Đã đăng ký sẵn trong `C:\Users\GIGA\.gemini\config\mcp_config.json` (mặc định `--mock`, `arm="follower"`).
- **Thu full 6 thông số STS3215 (`scripts/record_telemetry.py`):**
  - Xuất `.parquet` (`pos_deg`, `vel`, `load`, `current`, `voltage_v`, `temp_c`). `vel`, `load`, `current` là giá trị thanh ghi thô (`current`: 1 đơn vị = 6.5 mA).
  - 1 cặp: `.\.venv\Scripts\python.exe .\scripts\record_telemetry.py --mode single --follower_port COM13`

---

## Thứ tự thao tác khi cắm thiết bị (1 Leader + 1 Follower)

> **CẢNH BÁO NGUỒN ĐIỆN (BẢN PRO):**
> - **Follower (tay trắng / chấp hành):** nguồn **12V DC**
> - **Leader (tay đen / cầm điều khiển):** nguồn **5V DC** *(TUYỆT ĐỐI KHÔNG CẮM 12V VÀO LEADER!)*

1. **Quét cổng USB-Serial** (tự ẩn 8 cổng Bluetooth ảo):
   ```powershell
   .\.venv\Scripts\python.exe .\scripts\scan_ports.py
   ```
   *(Hoặc bấm nút **"Quét cổng USB"** ngay trên Web UI `http://127.0.0.1:8787/device`.)*
2. **Điền 2 cổng `COM`:**
   - Trên Web UI: bấm **Gán Follower (12V)** và **Gán Leader (5V)** → **Lưu cấu hình**.
   - Các script `.ps1` tự đọc cổng đã lưu này từ `mcp_server\config.json`; giá trị trong `scripts\ports_config.ps1` chỉ là dự phòng.
   - Lần đo gần nhất (25/12/2026): Follower = `COM13` (11.85V), Leader = `COM11` (4.87V), Leader dự phòng = `COM12`. Một lần đo trước đó ghi ngược lại, nên **hãy kiểm tra nhãn và điện áp từng tay trước khi cắm nguồn**.
3. **Calibrate 2 tay** (đưa các khớp về giữa hành trình trước khi nhấn Enter):
   ```powershell
   .\scripts\2_calibrate_single.ps1 -Role follower   # Follower (12V)
   .\scripts\2_calibrate_single.ps1 -Role leader     # Leader   (5V)
   ```
4. **Điều khiển:**
   - **Qua giao diện Web:** `.\scripts\6_launch_ui.ps1` → **Điều khiển thiết bị** (kéo thanh trượt, bấm `Home / Ready / Rest`, hoặc tích **Bật Teleop**).
   - **Qua terminal 100 Hz siêu mượt:**
     ```powershell
     .\scripts\5_fast_teleop.ps1
     ```
