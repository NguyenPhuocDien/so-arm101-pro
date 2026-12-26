# Ma trận lựa chọn và cách so sánh công bằng

Mục tiêu là gắp đúng vật, nhả trong hộp và không cần can thiệp. Chỉ so trong cùng tập cảnh. A là kết quả tác giả, B là bằng chứng cộng đồng, C là đo tại đây, D là suy luận, E là thiếu số liệu. Chi phí sau là đánh giá D theo số lượt xử lý và kiểu dữ liệu. **Mọi ô thời gian suy luận, VRAM thực, điện năng, số demo tối thiểu và thành công trên đúng Pro đều E.** Số tham số phụ thuộc config trừ nơi có ghi.

|Phương pháp|Vào → ra • học|Chi phí, mẫu, edge (D)|Tổng quát, ngôn ngữ, depth|Bằng chứng và trở ngại|
|---|---|---|---|---|
|IK|đích → q, giải số|không train, CPU|đổi đích trong miền, nhận xyz từ depth|D, cần FK và biên đúng|
|Visual servo|lỗi ảnh → vận tốc|không cần demo nếu đặc trưng thủ công|cần nhìn thấy, có thể dùng Z|D, cần hiệu chỉnh, adapter vận tốc|
|MLP BC|q và đặc trưng → q đích|nhẹ, dễ tái lập|đơn nhiệm, thêm depth thủ công|D, dễ lấy trung bình sai|
|ACT|ResNet + Transformer CVAE → đoạn|một lần mỗi chunk, demo|nhiều camera, cần sửa để dùng depth|B chương 19, dễ thử trước|
|Diffusion|ResNet + U-Net → đoạn|nhiều lượt, demo đa mode|điều kiện ảnh, thêm depth riêng|D, scheduler ảnh hưởng trễ|
|[VQ-BeT](https://arxiv.org/abs/2403.03181)|mã VQ + Transformer → đoạn|cần học codebook, decode nhanh theo thiết kế|đa mode, tùy encoder|D, kiểm lỗi lượng tử|
|SmolVLA 450M|VLM + flow → đoạn|fine-tune expert, test bộ nhớ|đa nhiệm ngôn ngữ, RGB|A/B chương 15, phải khớp camera|
|[OpenVLA 7B](https://arxiv.org/abs/2406.09246)|VLM → token|cần thử nén, khó hơn|nhiều robot, câu lệnh|E trên kit, đổi action head hoặc adapter|
|π0 và π0.5|VLM và chuyên gia liên tục|fine-tune, nhiều bước|ngôn ngữ, đa nhiệm|E trên kit, kiểm format và giấy phép|
|GR00T N1.5|VLA → đoạn|thích nghi theo embodiment|ngôn ngữ và ảnh|B mô phỏng LeIsaac, chưa xác nhận Pro|

[Factory v0.4.4](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/policies/factory.py) có các nhánh act, diffusion, vqbet, pi0, pi0_fast, pi05, sac, reward_classifier, smolvla, sarm, groot, xvla, wall_x và tdmpc. Có nhánh khởi tạo không bảo đảm có trọng số phù hợp. Xem nguồn gốc và các kết quả A trong chương 25.

## Thí nghiệm có thể bác bỏ

1. Cố định camera, vị trí khởi đầu, giới hạn thời gian và số lượt. Đăng ký trước thế nào là rơi, chạm, timeout hoặc cần cứu. Ghép cặp cảnh theo seed, đảo thứ tự policy. Tách đánh giá mô phỏng khỏi thực.
2. So hiệu quả mẫu bằng đường học theo số episode, giữ nguyên tập test. Báo GPU-giờ, batch, precision, tổng bước, lần chọn checkpoint, cache và dữ liệu pretrain. Đếm tham số bằng sum(p.numel() for p in model.parameters()) và đếm riêng trainable.
3. Ghi MAE mỗi khớp, thời điểm kẹp, tỷ lệ nâng, thả, thành công toàn nhiệm vụ. Khoảng Wilson 95% cho tỷ lệ độc lập, bootstrap ghép cặp theo cảnh cho chênh lệch, không coi từng frame là lần thử.
4. [Script thống kê](benchmarks/latency.py) đọc [CSV](benchmarks/schema.csv) theo run, dùng thời gian ms, timeout 0/1. Để trống cột model khi chỉ lấy queue. Báo mean, P50/95/99 kèm n, tỷ lệ thiếu và timeout. FPS tính từ timestamp duy nhất. Cột success chỉ ghi một lần mỗi episode. [Kết quả C](benchmarks/offline.txt) là kiểm tra hàm, không phải benchmark robot.

## Thực nghiệm C • lịch sử một khung có giúp ích?

[EXPERIMENT-VERIFIED] [Mã chạy](benchmarks/bc_offline.py) và [kết quả từng lượt](benchmarks/bc_result.txt). Chạy python benchmarks/bc_offline.py /path/to/file-000.parquet với tệp ở chương 10. Dùng 2.719 hàng từ episode 0–5 của shard đầu. Sáu vòng, mỗi vòng giữ riêng một episode, học trên năm lượt còn lại bằng bình phương tối thiểu có intercept. Đánh giá MAE mỗi kênh theo từng lượt rồi trung bình đều sáu lượt. Không lấy mẫu từ tương lai. Đặt Δq=0 tại đầu từng episode, còn lại dùng qₜ−qₜ₋₁. Không có ảnh, câu lệnh hay reward.

|Dự báo action tại t|Xoay vai|Nâng vai|Khuỷu|Gập cổ tay|Xoay cổ tay|Kẹp|
|---|---:|---:|---:|---:|---:|---:|
|Giữ q hiện tại|0,986|2,720|3,211|1,711|0,503|2,754|
|Hồi quy q|0,972|2,129|3,811|2,230|0,586|3,181|
|Hồi quy q và Δq|0,393|1,000|2,128|1,281|0,280|2,403|

Đơn vị như dữ liệu lưu. Hồi quy có lịch sử tốt hơn cả hai đối chứng trên sáu trung bình. Xét từng lượt, có bốn ô lại tệ hơn giữ nguyên: kẹp lượt 1 (2,095 so với 1,505), gập khuỷu lượt 2 (2,636 so với 2,601), gập cổ tay lượt 2 (2,111 so với 1,975) và kẹp lượt 3 (3,046 so với 1,782). Xu hướng chuyển động có thể giải thích lệnh trong các đoạn trơn, chưa chắc dự báo được thời điểm đổi pha. Chưa biết liệu trễ thu có giải thích một phần hiệu ứng. Các fold dùng chung dữ liệu train. Không suy ý nghĩa thống kê hoặc tỷ lệ gắp thành công. Bước kế tiếp là khóa giao thức và dùng episode chưa xem, phân tích riêng pha đóng kẹp cùng ảnh.
