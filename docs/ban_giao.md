# Ghi chú bàn giao 26/12/2026

## Trước khi cắm điện
- COM13 (SN 5CE7002881) = Follower 12V; COM11 (SN 5CE7001680) = Leader 5V, theo lần đo 25/12 lúc 17:18. Một ghi chú cũ hơn ghi ngược lại: đọc nhãn từng tay trước khi cắm nguồn.
- Mọi sửa đổi mới chỉ test bằng motor giả. Lần đầu chạy thật: đỡ tay, thử DỪNG KHẨN trước.

## Đã xong
- Rà và sửa lỗi điều khiển tay, MCP, Web UI, tài liệu nghiên cứu. Bản gốc: commit đầu tiên trong git.
- Web UI có thanh "Đang khóa sau dừng khẩn cấp" với nút Mở khóa.
- Trạm thu data: src/so101/collection, SETUP_THIET_BI.bat, THU_DATA.bat. Hướng dẫn: docs/huong_dan_thu_data.md
- Web UI chia ba khu vực: thiết bị, mô phỏng VLA, trò chơi. Hướng dẫn: docs/huong_dan_web_ui.md
- Code gom về src/so101. Cách chia: docs/kien_truc.md
- Môi trường AI .venv-ai. Train thử ACT 4 bước, batch 2 trên GPU: chạy trọn, lưu được checkpoint. Chỉ chứng minh quy trình chạy, chưa nói gì về chất lượng model.
- Test giao diện 53/53, chạy với server mock 12/12, test trạm thu và trang trạm thu trên trình duyệt đều đạt (tay và camera mô phỏng). Bài test: tests/

## Chưa xong
1. Khởi động lại Web UI (cổng 8787) và các MCP đang mở: bản đang chạy từ trước khi sửa vẫn là code cũ. Chỉ mở một Web UI.
2. Calib lại cả 2 tay (file calib LeRobot cũ hỏng) và mua 2 camera USB rời, rồi chạy SETUP_THIET_BI.bat.
3. config/arms.json: arms.left đang ghi COM11 là "12V DC Follower", sai nhãn. Chưa sửa.
4. Khi train thật: đừng chạy cùng job GPU khác. Lúc thử, GPU dùng chung nên mỗi bước (batch 8) mất khoảng 40 giây.
5. Máy quá tải có thể làm nút DỪNG KHẨN trên màn hình trễ vài giây. Luôn để công tắc nguồn 12V trong tầm tay.
