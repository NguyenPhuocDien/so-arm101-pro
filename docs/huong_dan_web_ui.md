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
| Xem lại dữ liệu | `/data` | |
| Mô phỏng VLA | `/vla` | |
| Trò chơi (danh sách) | `/games` | |
| Câu cá Biển sâu | `/games/fishing/` | `/fishing` |
| Xưởng phân loại 3D (Sort Duo) | `/games/sort-duo/` | `/sort-duo` |
| Cắm trụ, Vòng dây, Rót đúng vạch, Xếp tháp, Khúc côn cầu | `/games/peg/`, `/games/wire/`, `/games/pour/`, `/games/stack/`, `/games/hockey/` | |
| Bắt vệ tinh, Bóng bàn, Cờ bốn quân, Xếp kiện hàng | `/games/orbit/`, `/games/pingpong/`, `/games/caro/`, `/games/parcel/` | |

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
| Cảnh | **Chạy lại cùng cảnh** giữ nguyên vị trí khối; **Cảnh khác** đổi vị trí theo số seed |

Hành động sai định dạng, quá giới hạn hoặc ngoài tầm với bị từ chối và lượt chạy dừng với trạng thái **Lỗi**. Chưa có gắp thả.

**Demo không phải AI.** Đây là bộ điều khiển chạy theo luật có sẵn, lấy tọa độ khối thẳng từ simulator chứ không đọc ảnh. Demo chỉ nhận câu đưa đầu kẹp đến (hoặc chạm) khối đỏ hay khối xanh, tiếng Việt hoặc tiếng Anh ("move to the red cube"). Câu khác bị báo ngoài phạm vi.

**Hành động VLA không bao giờ tới tay thật:** chúng chỉ chạy trên tay ảo trong trình duyệt, dù `/device` đang ở chế độ nào.

### Dùng model thật

1. Đăng nhập bằng `ant auth login`, hoặc đặt biến môi trường `ANTHROPIC_API_KEY`. Không ghi khóa vào file trong repo.
2. Muốn đổi model thì đặt `SO101_VLA_MODEL` (mặc định `claude-opus-5-6`).
3. Khởi động lại Web UI từ cùng cửa sổ lệnh, rồi chọn **Model Claude** ở `/vla`.

Mỗi bước gửi ảnh mô phỏng, chỉ dẫn, vị trí đầu kẹp và các hành động trước tới Anthropic, và **có tính phí**. Tọa độ khối không được gửi. Với chỉ dẫn ngoài mẫu khối đỏ/xanh, simulator không tự chấm được, nên khi model báo xong trạng thái là **Model báo xong**, không phải **Hoàn thành**.

> Tới nay phần này mới được thử với API giả chạy trên máy, **chưa thử với model thật**. Chưa biết model thật làm tốt đến đâu.

Muốn dùng máy suy luận riêng thay cho Claude: xem [components/vla/docs/policy.md](../components/vla/docs/policy.md).

## Cho người bảo trì

| Muốn sửa | Mở |
|---|---|
| Trang chủ, thứ tự ghép khu vực | `src/so101_studio/` |
| Trang thiết bị, `/api/*` điều khiển tay | `components/device/src/so101_device/web/` |
| Trò chơi | `components/games/` |
| Trang xem lại dữ liệu | `components/data/src/so101_data/web/` |
| Mô phỏng VLA, giới hạn hành động | `components/vla/`, bắt đầu từ `docs/env.md` |
| Thanh điều hướng, lớp HTTP chung | Bản gốc ở `src/so101_studio/`, rồi chép sang các phần |

Sửa phần nào thì commit và đẩy ở repo của phần đó trước, sau đó cập nhật phiên bản ghim ở đây: xem [kien_truc.md](kien_truc.md).
