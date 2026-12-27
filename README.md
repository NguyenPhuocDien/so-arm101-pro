# SO-ARM101 Pro (Windows 11) — Bộ phần mềm hoàn chỉnh

Thiết kế mặc định chuẩn theo bộ **Seeed Studio | Hugging Face — SO-ARM101 Pro** của bạn:
**1 cặp = 1 Follower (12V DC, tay chấp hành) + 1 Leader (5V DC, tay cầm điều khiển)**.
*(Vẫn hỗ trợ sẵn cấu hình mở rộng 2 cặp Bimanual nếu sau này bạn lắp thêm cặp thứ 2.)*

---

## Cấu trúc

Repo này ghép các phần thành một sản phẩm. Mã của từng phần nằm ở repo riêng, được ghim đúng commit trong `components/`.

| Thư mục | Repo | Nội dung |
|---|---|---|
| `components/device` | `so101-device` | Driver, teleop, dừng khẩn, trang `/device`, MCP tay |
| `components/games` | `so101-games` | Mười một game: Câu cá, Sort Duo, Cắm trụ, Vòng dây, Rót đúng vạch, Xếp tháp, Khúc côn cầu, Bắt vệ tinh, Bóng bàn, Cờ bốn quân, Xếp kiện hàng |
| `components/vla` | `so101-vla` | Mô phỏng VLA |
| `components/data` | `so101-data` | Trạm thu, build dataset, train ACT |
| `src/so101_studio` | repo này | Trang chủ và phần ghép |
| `config/`, `data/` | repo này | Cấu hình và dữ liệu của máy này |
| `scripts/`, `*.bat` | repo này | Lệnh chạy và cài đặt |
| `docs/` | repo này | [Kiến trúc và cách cập nhật](docs/kien_truc.md), [Web UI](docs/huong_dan_web_ui.md), [bàn giao](docs/ban_giao.md), [huấn luyện](docs/research/32_HUAN_LUYEN_SO101_2026.md), nghiên cứu |

> Lịch sử git của repo này vẫn chứa toàn bộ mã trước khi tách. Người chỉ làm một phần thì mời vào repo của phần đó, đừng mời vào đây.

## Cài đặt trên máy mới

Cần Windows 11, git, [uv](https://docs.astral.sh/uv/) và quyền đọc cả năm repo.

```powershell
git clone --recurse-submodules https://github.com/NguyenPhuocDien/so-arm101-pro.git
cd so-arm101-pro
powershell -ExecutionPolicy Bypass -File scripts\setup_web_env.ps1   # Web UI, teleop, MCP
.\SETUP_THIET_BI.bat                                                # trạm thu và train, cần tay và camera
```

## Các thành phần

- **Web UI (`src/so101_studio`):**
  - Mở tại `http://127.0.0.1:8787/` bằng `.\scripts\6_launch_ui.ps1`. Trang gốc là menu chính với bốn khu vực: **Điều khiển thiết bị** (`/device`), **Xem lại dữ liệu** (`/data`), **Mô phỏng VLA** (`/vla`), **Trò chơi** (`/games`). Cách dùng: [docs/huong_dan_web_ui.md](docs/huong_dan_web_ui.md).
  - Trang `/device` hiển thị trực quan **Follower (12V · Torque ON)** bên trái và **Leader (5V · Torque OFF)** bên phải kèm hình cánh tay SVG xoay theo góc thật.
  - Có nút **Bật Teleop (Leader 5V → Follower 12V)** trực tiếp trên web, kiểm tra an toàn điện áp riêng cho từng vai trò (`12V ± 10%` cho Follower, `4.4–5.8V` cho Leader — cảnh báo ngay nếu cắm nhầm 12V vào Leader!), và nút đỏ **E-STOP (`Esc` / `Space`)**.
  - Hỗ trợ 3 backend độc lập: **`Mô phỏng`** / **`LeRobot`** / **`Serial trực tiếp` (`hardware/feetech.py`, không phụ thuộc LeRobot)**.
- **Engine Teleop 100 Hz độ trễ thấp (`so101_device.tools.fast_teleop` + `scripts/5_fast_teleop.ps1`):**
  - Bỏ `sync_read` thừa trong vòng lặp, có **Soft-start ramp tối thiểu `1.5s`** (tự kéo dài theo khoảng cách 2 tay), **giới hạn bước `2°/tick`** (`--max_step_deg`), **lọc mượt EMA (`--alpha 0.7`)**, **Windows high-res timer (`1ms`)**, và hiển thị thông số gọn `5 Hz`.
- **MCP Server cho AI Agent (`python -m so101_device.mcp_arm`):**
  - Thêm `--mock` để thử không cần tay. Cấu hình cũ trỏ tới `mcp_server/so101_pro_mcp.py` vẫn chạy.
- **Thu full 6 thông số STS3215 (`so101_device.tools.record_telemetry`):**
  - Xuất `.parquet` (`pos_deg`, `vel`, `load`, `current`, `voltage_v`, `temp_c`). `vel`, `load`, `current` là giá trị thanh ghi thô (`current`: 1 đơn vị = 6.5 mA).
  - 1 cặp: `.\.venv\Scripts\python.exe -m so101_device.tools.record_telemetry --mode single --follower_port COM13`

---

## Thứ tự thao tác khi cắm thiết bị (1 Leader + 1 Follower)

> **CẢNH BÁO NGUỒN ĐIỆN (BẢN PRO):**
> - **Follower (tay trắng / chấp hành):** nguồn **12V DC**
> - **Leader (tay đen / cầm điều khiển):** nguồn **5V DC** *(TUYỆT ĐỐI KHÔNG CẮM 12V VÀO LEADER!)*

1. **Quét cổng USB-Serial** (tự ẩn 8 cổng Bluetooth ảo):
   ```powershell
   .\.venv\Scripts\python.exe -m so101_device.tools.scan_ports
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

Không test nào đụng tới tay thật: cổng COM bị chặn, tay và camera là giả. Cần Node 22 và Edge.

```powershell
npm install
npm test
```

Lệnh này kiểm tra bản ghép. Mỗi phần có bộ test riêng, xem README trong `components/<phần>`.
