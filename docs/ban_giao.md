# Bàn giao: tách dự án thành năm repo (26/12/2026)

Dành cho chủ dự án và người bảo trì bản tích hợp.

## Trước khi cắm điện

- COM13 (SN 5CE7002881) = Follower 12V; COM11 (SN 5CE7001680) = Leader 5V, theo lần đo 25/12 lúc 17:18. Một ghi chú cũ hơn ghi ngược lại, và `config/arms.json` có mục `arms.left` ghi COM11 là "12V DC Follower". Chưa sửa nhãn nào vì chưa kiểm tra tay thật. **Đọc nhãn và đo điện áp từng tay trước khi cắm nguồn.**
- Mọi thay đổi mới chỉ thử bằng tay giả. Lần đầu chạy thật: đỡ tay, thử DỪNG KHẨN trước, để công tắc 12V trong tầm tay.

## Mời ai vào repo nào

Tất cả đều private. Chưa mời ai.

| Repo | Ai cần đọc | Clone rồi chạy | Test |
|---|---|---|---|
| `so-arm101-pro` | Chỉ chủ dự án: **lịch sử vẫn chứa toàn bộ mã cũ** | `scripts\setup_web_env.ps1`, rồi `scripts\6_launch_ui.ps1` | `npm install`, `npm test` |
| `so101-device` | Người làm driver và điều khiển tay | `uv run python -m so101_device.web` | `npm install`, `npm test` |
| `so101-games` | Người làm game | `uv run python -m so101_games` | `npm install`, `npm test` |
| `so101-vla` | Người làm mô phỏng và model | `uv run python -m so101_vla` | `uv sync --extra claude`, `npm install`, `npm test` |
| `so101-data` | Người thu data và train | `uv run --extra test python -m so101_data.collector --sim` | `uv run --extra test python tests/run.py` |

Quyền Read của GitHub cho phép clone toàn bộ repo đó và lịch sử của nó. Mã JavaScript của trò chơi và trang VLA cũng hiện ra với bất kỳ ai mở được trang web. Thứ cần giữ kín phải nằm ở server do bạn giữ, ví dụ máy suy luận riêng của VLA.

Sơ đồ phụ thuộc, cách cập nhật một game và cách quay lại: [kien_truc.md](kien_truc.md).

## Đổi so với trước

- **Reset trong mô phỏng** không còn chuyển sang tay thật và không mở COM.
- **Cổng COM đang bận** được báo bằng câu rõ ràng ở Web UI, trò chơi, teleop, MCP và trạm thu.
- **Trạm thu** có khung kiểm tra trước khi thu, và báo ngay sau mỗi lượt lượt đó có vào dataset không, vì sao. Lượt mà video bị mất khung hình bị loại. Có thêm lệnh đọc thử một batch ACT.
- **Huấn luyện** là trang mới của trạm thu: gộp dữ liệu, kiểm tra, train ACT, xem sai số, dừng và chạy tiếp mà không cần gõ lệnh. Mới train thử 120 bước trên data mô phỏng. Hướng dẫn: [huong_dan_thu_data.md](../components/data/docs/huong_dan_thu_data.md).
- **Chấm mô hình** là trang mới của trạm thu: cho mô hình ACT chạy tay, tự dừng khi có lỗi, chấm 20 lần thử theo bốn mốc và so hai mô hình. **Chưa chạy trên tay thật.** Hướng dẫn: [huong_dan_thu_nghiem.md](../components/data/docs/huong_dan_thu_nghiem.md).
- **Thu ở 10 vị trí** đặt vật thay vì 5, mỗi vị trí 10 lượt.
- **VLA** có cảnh theo seed, chạy lại đúng cảnh cũ, và nhận máy suy luận riêng.
- Lệnh Python đổi tên: `so101.web.server` thành `so101_studio`, `so101.collection.*` thành `so101_data.*`, phần còn lại thành `so101_device.*`. Đường dẫn web, file `.bat`, `.ps1` và cấu hình MCP trỏ tới `mcp_server/so101_pro_mcp.py` giữ nguyên. Cấu hình MCP dùng `-m so101.mcp_servers.arm` hoặc `.collector` phải đổi thành `-m so101_device.mcp_arm` hoặc `-m so101_data.mcp_collector`.

## Đã kiểm tra

Đã chạy thật trên máy này, với tay và camera giả:

| Phần | Kết quả |
|---|---|
| Bản ghép | Hợp đồng 5/5, trình duyệt 30/30: URL cũ, mở thẳng và tải lại từng trang, không tự mở COM, VLA không gửi lệnh tới tay khi thiết bị ở chế độ thật |
| Device | 12 test Python, 33 test màn hình |
| Games | 3 test Python, 10 test luật, 9 lượt chơi hai game đầu, 19 test chín game dùng khung chung (có bot chơi bằng phím và bằng luồng góc giả), 21 test màn hình |
| VLA | 6 test Python, 12 test Demo, 7 test bộ điều khiển giả |
| Data | 12/12 bài, gồm trang huấn luyện (LeRobot giả, vì GitHub không có GPU), trang xem lại 3D, mô hình ACT nhỏ điều khiển tay mô phỏng với từng điều kiện dừng, trang chấm nối với trạm mô phỏng, có một lượt đi hết đường: thu, build, kiểm tra, đọc một batch ACT |
| Clone sạch | Cả bốn phần và bản ghép, trên cùng máy này |
| Lối vào Windows | `6_launch_ui.ps1`, `THU_DATA.bat --sim`, `setup_web_env.ps1`, `setup_ai_env.ps1`, MCP cũ với `--mock` |

Chỉ đọc mã hoặc chạy `--help`, chưa chạy thật: `5_fast_teleop.ps1`, các script calib và teleop khác, bước nhận tay của `SETUP_THIET_BI.bat`.

## Số đo trước và sau khi tách

Máy: i5-10500H, RTX 3060 Laptop, Windows 11, Edge 159. Tất cả là mô phỏng, **chưa nói gì về servo hay camera thật**. Không có cải thiện tốc độ đáng kể nào để công bố; mục đích là kiểm tra việc tách không làm chậm đi.

| Phép đo | Trước | Sau |
|---|---|---|
| Vào Câu cá, trung vị 5 lần | 123 ms | 92 ms |
| Vào Sort Duo, trung vị 5 lần | 284 ms | 315 ms |
| Sau khi thoát game | 0 vòng lặp, 0 luồng còn lại | như trước |
| VLA Demo: số bước trên cùng ba cảnh | 7, 8, 7 | 7, 8, 7 |
| VLA Demo: thời gian mỗi bước (300 ms là hoạt cảnh) | 331 đến 340 ms | 333 đến 340 ms |
| Vòng teleop, servo giả: p50 / p99 / max | 17,05 / 17,33 / 18,72 ms | 17,04 / 17,24 / 17,29 ms |
| Trạm thu, 2 lần 12 giây: khoảng cách frame p50 | 33,3 và 33,5 ms | 33,4 và 33,5 ms |
| Trạm thu: khoảng cách frame lớn nhất | 106 và 75 ms | 88 và 79 ms |
| Trạm thu: nhịp bị lỡ | 4 và 1 | 4 và 2 |

- VLA Demo sau khi tách đạt 60/60 cảnh (seed 0 đến 59), trung vị 8 bước. Demo đọc thẳng tọa độ khối, nên con số này không nói gì về model.
- Dừng khẩn khi hai game đang đọc tay, một trình duyệt: 50 đến 130 ms ở trang chủ và `/device`, 210 đến 370 ms ngay lúc vừa mở `/vla`. Server xử lý dưới 1 ms. Khi máy quá tải (năm trình duyệt cùng chạy), trình duyệt từng mất tới 2,5 giây. Tay giả nên chưa tính thời gian qua cổng COM. **Nút trên web không thay được công tắc 12V.**
- Mở `/vla`: lần treo trang dài nhất giảm từ khoảng 284 xuống 157 ms (trung vị 5 lần, đo xen kẽ) nhờ dựng cảnh ở nền.
- Độ lệch giờ ảnh và khớp: camera giả chụp đúng lúc được hỏi nên luôn ra 0. Phải đo bằng camera thật.

## Còn chờ

| Cần | Việc |
|---|---|
| Tay thật | Dừng khẩn, teleop, bàn giao cổng COM giữa Web UI và trạm thu; xác minh COM11/COM13; calib lại cả hai tay (file calib LeRobot cũ hỏng) |
| Tay thật và model ACT đã train | Trang chấm: chạy khô, rồi tốc độ 45. Kiểm tra ngưỡng báo kẹt (10°) có dừng nhầm hay chậm không, và tay có giật khi chuyển sang giữ tư thế không |
| Camera thật | Hai camera USB rời, rồi chạy `SETUP_THIET_BI.bat`; đo lệch giờ ảnh và khớp, frame rớt |
| Model thật | VLA mới chạy với API giả và máy suy luận giả. Mỗi bước gọi Claude có tính phí |
| Máy Windows trắng | Cài từ đầu trên máy chưa có uv, Python, driver NVIDIA |

Lịch sử của `so101-device` còn số hiệu chuẩn thật của tay (không có serial) trong `tests/config_base.json`. Muốn xóa thì phải viết lại lịch sử, nên làm trước khi mời người khác.

Kế hoạch thu và train: [32_HUAN_LUYEN_SO101_2026.md](research/32_HUAN_LUYEN_SO101_2026.md). Data công khai dùng được gì: [33_NGUON_DATASET_SO101_2026.md](research/33_NGUON_DATASET_SO101_2026.md). Khi train thật, đừng chạy cùng job GPU khác: lần thử trước, GPU dùng chung nên mỗi bước (batch 8) mất khoảng 40 giây.
