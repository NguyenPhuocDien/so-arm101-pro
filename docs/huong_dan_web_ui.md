# Web UI SO-ARM101 Pro

## Khởi động và đường dẫn

```powershell
.\scripts\6_launch_ui.ps1
```

Trình duyệt tự mở `http://127.0.0.1:8787/` (đổi cổng: thêm `-Port 8800`). Nếu trang chưa hiện, chờ server chạy rồi tải lại.

| Khu vực | Đường dẫn | Đường dẫn cũ tự chuyển tới |
|---|---|---|
| Menu chính | `/` | |
| Điều khiển thiết bị | `/device` | `/index.html` |
| Mô phỏng VLA | `/vla` | |
| Trò chơi (danh sách) | `/games` | |
| Câu cá Biển sâu | `/games/fishing/` | `/fishing` |
| Xưởng phân loại 3D (Sort Duo) | `/games/sort-duo/` | `/sort-duo` |

Bảng điều khiển trước đây nằm ở `/`, nay ở `/device`.

## Khi nào phần cứng được kết nối

Mở trang không mở cổng COM. Cổng chỉ được mở khi người vận hành bấm:

- **`/device`:** nút kết nối, hoặc chọn một chế độ "Thực tế". Riêng việc chọn chế độ đã dò các cổng USB để đọc điện áp. Server mới chạy luôn ở **Mô phỏng**. Ở chế độ này nút **⚡ Reset tay ảo & Đồng Bộ** chỉ đổi trạng thái ảo. Muốn reset tay thật: chọn một chế độ "Thực tế" trước, rồi bấm **⚡ Reset Gốc & Đồng Bộ**; khi đó Follower sẽ di chuyển.
- **Câu cá:** nút **Kết nối tay thật**. Nút này dò mọi tay đang cắm, rồi nối cổng đã lưu hoặc tay Leader 5V tìm thấy.
- **Sort Duo:** nút **Kết nối tay thật**. Lần đầu nút này mở bảng chọn COM; khi đã có cổng lưu thì nối thẳng cổng đó.

Rời trang `/device` thì Teleop tự tắt (kể cả khi đang Reset Gốc: tay về gốc rồi giữ cứng), nhưng kết nối COM vẫn giữ. Muốn nhả cổng: chọn lại **Mô phỏng** hoặc tắt server. **Đỡ tay Follower trước khi làm vậy**: ở chế độ LeRobot, ngắt kết nối là tay nhả lực và có thể rơi.

`Esc` là dừng khẩn tay thật ở mọi trang, trừ `/vla`: ở đó `Esc` chỉ dừng tay ảo, còn tay thật có nút **Dừng khẩn tay thật** trên thanh điều hướng.

## Mô phỏng VLA (`/vla`)

Không cần robot hay camera, chỉ cần trình duyệt có WebGL. Để bộ điều khiển **Demo**, nhập “Đưa đầu kẹp đến khối màu đỏ”, bấm **Chạy**. **Dừng** hoặc **Reset** bất cứ lúc nào; phản hồi đến muộn bị bỏ.

Mỗi bước: chụp ảnh mô phỏng → bộ điều khiển trả một hành động → kiểm tra → tay ảo chạy → chụp ảnh mới.

```json
{"type": "move_tcp", "dx_mm": 25, "dy_mm": 25, "dz_mm": 0}
{"type": "done"}
```

| Mục | Giá trị |
|---|---|
| `dx_mm`, `dy_mm`, `dz_mm` | Độ dời đầu kẹp (mm): x ra trước, y sang trái, z lên; mặt bàn z = 0 |
| Giới hạn mỗi bước | ±30 mm cho từng trục |
| Vùng làm việc | x 80..360, y −250..250, z 15..300 mm |
| Số bước | Mặc định 30, chỉnh được 1 đến 60 |
| Đạt | Đầu kẹp cách tâm khối ≤ 20 mm, đo trong simulator |

Hành động sai định dạng, quá giới hạn hoặc ngoài tầm với bị từ chối và lượt chạy dừng với trạng thái **Lỗi**. Chưa có gắp thả.

**Demo không phải AI.** Đây là bộ điều khiển chạy theo luật có sẵn, lấy tọa độ khối thẳng từ simulator chứ không đọc ảnh. Demo chỉ nhận câu đưa đầu kẹp đến (hoặc chạm) khối đỏ hay khối xanh, tiếng Việt hoặc tiếng Anh ("move to the red cube"). Câu khác bị báo ngoài phạm vi.

**Hành động VLA không bao giờ tới tay thật:** chúng chỉ chạy trên tay ảo trong trình duyệt, dù `/device` đang ở chế độ nào.

### Dùng model thật

1. Đăng nhập bằng `ant auth login`, hoặc đặt biến môi trường `ANTHROPIC_API_KEY`. Không ghi khóa vào file trong repo.
2. Muốn đổi model thì đặt `SO101_VLA_MODEL` (mặc định `claude-opus-5-6`).
3. Khởi động lại Web UI từ cùng cửa sổ lệnh, rồi chọn **Model Claude** ở `/vla`.

Mỗi bước gửi ảnh mô phỏng, chỉ dẫn, vị trí đầu kẹp và các hành động trước tới Anthropic, và **có tính phí**. Tọa độ khối không được gửi. Với chỉ dẫn ngoài mẫu khối đỏ/xanh, simulator không tự chấm được, nên khi model báo xong trạng thái là **Model báo xong**, không phải **Hoàn thành**.

> Tới nay phần này mới được thử với API giả chạy trên máy, **chưa thử với model thật**. Chưa biết model thật làm tốt đến đâu.

## Cho người bảo trì

Đường dẫn tính từ `src/so101/`.

| File | Việc |
|---|---|
| `web/server.py` | Đường dẫn (`PAGES`, `GAMES`, `MOVED`), `/api/vla/config`, `/api/vla/act` |
| `web/vla_model.py` | Gọi Claude; không đụng COM |
| `web/static/vla-core.js` | Giới hạn, kiểm tra hành động, Demo, vòng lặp |
| `web/static/vla-sim.js` | Tay ảo, ảnh quan sát, vị trí khối |
| `web/static/vla.js`, `web/pages/vla.html` | Giao diện `/vla` |

Đổi giới hạn mỗi bước thì sửa cả `LIMITS` trong `vla-core.js` lẫn `SYSTEM_PROMPT` trong `vla_model.py`.

Chạy test (cần Node.js, Microsoft Edge và `playwright-core`), từ thư mục gốc của repo:

```powershell
npm install --prefix $env:TEMP\pw playwright-core
$env:PLAYWRIGHT_DIR = "$env:TEMP\pw"
node tests/web/e2e.mjs          # cả 4 nhóm song song
node tests/web/e2e.mjs vla      # một nhóm: device | games | vla | model
```

Máy không có GPU thì đặt thêm `$env:SOFTWARE_GL = "1"` (chậm hơn nhiều). Test dùng `tests/web/safe_server.py`: mock backend, cấu hình tạm, cổng COM bị chặn, nên không đụng tay thật.
