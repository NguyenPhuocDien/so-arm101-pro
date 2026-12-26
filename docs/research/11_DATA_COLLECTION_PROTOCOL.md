# 11 · Giao thức thu và đánh giá dữ liệu

[PROPOSED] Gắp một khối và đặt vào hộp. Định nghĩa thành công trước khi thu là khối nằm hoàn toàn trong hộp sau khi kẹp đã rời đi, không có can thiệp. Chốt bằng video độc lập, hai người chấm mẫu mơ hồ. Ghi nhận gắp được rồi rơi, lệch hộp, chạm ngoài ý muốn, mất hình và dừng theo an toàn bằng mã riêng.

## Thiết kế một lượt

1. Định danh phiên, robot, calibration, thứ tự khớp, đơn vị, cấu hình giới hạn, camera, vị trí đặt hộp, người dạy, vật, ánh sáng và nền. Chỉ lên lịch tư thế đã được đánh giá an toàn. Mỗi cấu hình phải có ảnh ban đầu.
2. Gắn nhãn giai đoạn theo quan sát video. Tiếp cận → mở kẹp → hạ → đóng → nâng → chuyển → thả → trở về. Đóng kẹp không đủ để gán thành công. Kiểm tra vật cùng nâng và rời kẹp đúng chỗ. Đây là kịch bản, không phải nhãn đã quan sát ở chương 10.
3. Ghi riêng thời điểm cảm biến, lúc đọc bus, khi tạo mục tiêu và gửi, đồng hồ đơn điệu chung hoặc phép đổi đồng hồ, số thứ tự ảnh, lệnh gốc và lệnh sau giới hạn. Tách các trường bổ sung thành bảng phụ có khóa episode_index, frame_index, không sửa ngầm schema.
4. Kiểm tra thiếu hoặc trùng frame, thời gian lùi, bão hòa, NaN, lệch camera, mất task, video không giải mã, độ dài và biên episode. Cách ly dữ liệu lỗi kèm nguyên nhân. Giữ recovery có hành động sửa đúng. Episode thất bại dùng đánh giá hoặc học có nhãn phù hợp, không mặc nhiên dùng hành vi lỗi làm mục tiêu BC.

[CODE-VERIFIED] [record_loop](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/scripts/lerobot_record.py#L348) đọc trạng thái và ảnh rồi mới lấy lệnh. [add_frame](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/datasets/lerobot_dataset.py#L1189) dùng frame_index/fps nếu thiếu timestamp. Một máy chậm vẫn có thể tạo trục thời gian đều. Camera có thể trả ảnh cũ, khiến mô hình gắn lệnh đóng kẹp với hình còn ở xa. So sánh lịch camera với thời điểm đọc và gửi thực, báo phân vị độ tuổi ảnh, tỷ lệ lặp ảnh và phân bố chu kỳ. Không dùng FPS danh định để kết luận đồng bộ.

## Quy mô và chi phí giả lập

Giả định mỗi lượt 20 s, 30 Hz, hai camera mỗi camera 4 Mbit/s trung bình, 30 s reset và ghi nhãn. Hai vector sáu float32 cùng timestamp float32 và bốn int64 chiếm 84 byte/dòng trước nén. Dung lượng MB thập phân = N × (20 × 8 / 8 + 600 × 84 / 10⁶). Thời gian tối thiểu = N × 50 s. Chưa gồm setup, metadata, bản sao, PNG tạm và thu lại. Nếu tỷ lệ lượt dùng được p, chia thời gian dự kiến cho p.

|Lượt|Phân bổ dự kiến|MB|Thời gian|
|---:|---|---:|---:|
|10|5 vị trí × 2 lần, kiểm tra schema và replay ngoại tuyến|200,5|8 phút 20 giây|
|50|5 vị trí × 2 mức sáng × 5 lần|1.002,5|41 phút 40 giây|
|100|thêm 2 nền cho thiết kế 50|2.005,0|1 giờ 23 phút 20 giây|
|500|5 vật × thiết kế 100, xen kẽ người dạy|10.025,2|6 giờ 56 phút 40 giây|
|1.000|2 phiên camera được hiệu chuẩn riêng × thiết kế 500|20.050,4|13 giờ 53 phút 20 giây|

Các mốc phục vụ lập ngân sách. Xáo thứ tự điều kiện để tránh đồng biến ánh sáng với người dạy. Ghi số lượt hỏng và số lượt dùng được. Ở 10 lượt chỉ kiểm tra đường ống. Khi mở rộng, khóa danh sách train/validation/test theo nhóm trước khi sinh cửa sổ.

## Tránh rò rỉ

Chia ngẫu nhiên từng frame làm hàng xóm gần trùng lọt sang test. Chia theo episode đo lượt mới trong điều kiện quen thuộc. Giữ lại một vật riêng đánh giá khái quát hình dạng, giữ lại camera hoặc nền riêng đánh giá môi trường. Thiết kế hai camera ở bảng là hai góc thu đồng thời trong mỗi phiên. Phiên camera khác thay đổi bố trí. Không tuyên bố hiệu quả trên môi trường mới từ test cùng bố trí.

Chỉ tính mean/std trên train, lưu cùng mã băm manifest. Áp dụng augmentation nhất quán theo chuỗi, tránh lật ngang nếu chưa đổi cả hệ tọa độ và lệnh. Theo dõi success theo nhóm kèm khoảng tin cậy, thời gian, số can thiệp và tỷ lệ rơi. So sánh các policy trên cùng tập tư thế khởi đầu và báo số lượt thực, không lấy từng frame làm thử nghiệm độc lập.
