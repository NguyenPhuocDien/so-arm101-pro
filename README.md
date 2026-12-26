# SO-ARM101 Pro (Windows 11) — Bộ phần mềm hoàn chỉnh

Thiết kế mặc định chuẩn theo bộ **Seeed Studio | Hugging Face — SO-ARM101 Pro** của bạn:
**1 cặp = 1 Follower (12V DC, tay chấp hành) + 1 Leader (5V DC, tay cầm điều khiển)**.
*(Vẫn hỗ trợ sẵn cấu hình mở rộng 2 cặp Bimanual nếu sau này bạn lắp thêm cặp thứ 2.)*

---

## Cấu trúc

| Thư mục | Nội dung |
|---|---|
| `src/so101/` | Toàn bộ code Python và Web UI. Cách chia lớp: [docs/kien_truc.md](docs/kien_truc.md) |
| `scripts/` | Lệnh PowerShell để chạy và cài đặt |
| `config/` | `arms.json` (cổng COM, giới hạn khớp, hiệu chuẩn), `tasks.json` (việc thu dữ liệu) |
| `data/` | Dữ liệu sinh ra khi chạy; chỉ `diagnostics/` nằm trong git |
| `tests/` | `unit/`, `web/`, `collection/` |
| `docs/` | Hướng dẫn, kiến trúc, thiết kế, nghiên cứu, [bàn giao](docs/ban_giao.md) |
| `patches/`, `lerobot/`, `vendor/` | Mã bên thứ ba và bản vá, xem [docs/third_party.md](docs/third_party.md) |

## Cài đặt trên máy mới

1. Tải và vá `lerobot/` theo [docs/third_party.md](docs/third_party.md).
2. Web UI (lệnh này chưa được thử trên máy trắng):
   ```powershell
   uv venv .venv --python 3.12
   uv pip install --python .venv\Scripts\python.exe -e ".\lerobot[feetech]" opencv-python -e ".[vla,mcp]"
   ```
3. Trạm thu dữ liệu và train: chạy `SETUP_THIET_BI.bat`.

## Các thành phần

- **Web UI (`src/so101/web`):**
  - Mở tại `http://127.0.0.1:8787/` bằng `.\scripts\6_launch_ui.ps1`. Trang gốc là menu chính với ba khu vực: **Điều khiển thiết bị** (`/device`), **Mô phỏng VLA** (`/vla`), **Trò chơi** (`/games`). Cách dùng: [docs/huong_dan_web_ui.md](docs/huong_dan_web_ui.md).
  - Trang `/device` hiển thị trực quan **Follower (12V · Torque ON)** bên trái và **Leader (5V · Torque OFF)** bên phải kèm hình cánh tay SVG xoay theo góc thật.
  - Có nút **Bật Teleop (Leader 5V → Follower 12V)** trực tiếp trên web, kiểm tra an toàn điện áp riêng cho từng vai trò (`12V ± 10%` cho Follower, `4.4–5.8V` cho Leader — cảnh báo ngay nếu cắm nhầm 12V vào Leader!), và nút đỏ **E-STOP (`Esc` / `Space`)**.
  - Hỗ trợ 3 backend độc lập: **`Mô phỏng`** / **`LeRobot`** / **`Serial trực tiếp` (`hardware/feetech.py`, không phụ thuộc LeRobot)**.
- **Engine Teleop 100 Hz độ trễ thấp (`so101/tools/fast_teleop.py` + `scripts/5_fast_teleop.ps1`):**
  - Bỏ `sync_read` thừa trong vòng lặp, có **Soft-start ramp tối thiểu `1.5s`** (tự kéo dài theo khoảng cách 2 tay), **giới hạn bước `2°/tick`** (`--max_step_deg`), **lọc mượt EMA (`--alpha 0.7`)**, **Windows high-res timer (`1ms`)**, và hiển thị thông số gọn `5 Hz`.
- **MCP Server cho AI Agent (`python -m so101.mcp_servers.arm`):**
  - Thêm `--mock` để thử không cần tay. Cấu hình cũ trỏ tới `mcp_server/so101_pro_mcp.py` vẫn chạy.
- **Thu full 6 thông số STS3215 (`so101.tools.record_telemetry`):**
  - Xuất `.parquet` (`pos_deg`, `vel`, `load`, `current`, `voltage_v`, `temp_c`). `vel`, `load`, `current` là giá trị thanh ghi thô (`current`: 1 đơn vị = 6.5 mA).
  - 1 cặp: `.\.venv\Scripts\python.exe -m so101.tools.record_telemetry --mode single --follower_port COM13`

---

## Thứ tự thao tác khi cắm thiết bị (1 Leader + 1 Follower)

> **CẢNH BÁO NGUỒN ĐIỆN (BẢN PRO):**
> - **Follower (tay trắng / chấp hành):** nguồn **12V DC**
> - **Leader (tay đen / cầm điều khiển):** nguồn **5V DC** *(TUYỆT ĐỐI KHÔNG CẮM 12V VÀO LEADER!)*

1. **Quét cổng USB-Serial** (tự ẩn 8 cổng Bluetooth ảo):
   ```powershell
   .\.venv\Scripts\python.exe -m so101.tools.scan_ports
   ```
   *(Hoặc bấm nút **"Quét cổng USB"** ngay trên Web UI `http://127.0.0.1:8787/device`.)*
2. **Điền 2 cổng `COM`:**
   - Trên Web UI: bấm **Gán Follower (12V)** và **Gán Leader (5V)** → **Lưu cấu hình**.
   - Các script `.ps1` tự đọc cổng đã lưu này từ `config\arms.json`; giá trị trong `scripts\ports_config.ps1` chỉ là dự phòng.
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

## Chạy test

Không test nào đụng tới tay thật: cổng COM bị chặn, tay và camera là giả.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests/unit
npm install --prefix $env:TEMP\pw playwright-core
$env:PLAYWRIGHT_DIR = "$env:TEMP\pw"
node tests/web/e2e.mjs        # server thật, backend mô phỏng
node tests/web/ui.test.mjs    # từng màn hình với server giả
.\.venv-ai\Scripts\python.exe tests/collection/test_sim_session.py $env:TEMP\col 8811
.\.venv-ai\Scripts\python.exe tests/collection/test_build_dataset.py $env:TEMP\col
.\.venv-ai\Scripts\python.exe tests/collection/test_fake_devices.py $env:TEMP\dev
uvx --with playwright python tests/collection/test_collector_page.py $env:TEMP\page
```
