# 28 · Từ điển Anh–Việt theo hành trình của một lần gắp

Đọc cột ví dụ từ trên xuống để lần theo thao tác. Ví dụ mô tả hệ tham chiếu hoặc thí nghiệm giả lập.

## Cơ khí và điều khiển · chương 01–04, 08

| English | Tiếng Việt | Định nghĩa và trực giác | Ví dụ SO-101 | Liên hệ |
|---|---|---|---|---|
| Base | Đế | Mốc gắn tay với môi trường | Kẹp xuống bàn | Frame |
| Link | Khâu | Phần cứng nối các khớp như xương | Cẳng tay | Joint |
| Joint | Khớp | Ràng buộc chuyển động tương đối như bản lề | Khuỷu gập | DOF |
| Degree of freedom | Bậc tự do | Một biến độc lập mô tả cấu hình | Kẹp có một biến mở | Pose |
| End-effector | Dụng cụ cuối | Bộ phận tương tác với vật | Cụm kẹp | Gripper |
| Gripper | Kẹp | Cơ cấu giữ hoặc nhả | Khớp 6 đổi độ mở | Contact |
| Actuator | Bộ chấp hành | Đổi năng lượng thành chuyển động | Servo vai | Torque |
| Torque | Mô-men lực | Tác dụng làm quay quanh trục | Vươn xa tăng tải trọng lực ở vai | Payload |
| Payload | Tải hữu ích | Tải ngoài có thể thao tác theo điều kiện | Khối cần nhấc | Reach |
| Gear ratio | Tỉ số truyền | Quan hệ số vòng giữa các trục | Leader khớp 2 dùng 1:345 | Servo |
| Servo | Cơ cấu servo | Chấp hành có vòng phản hồi | STS3215 bám góc | Encoder |
| Encoder | Bộ mã hóa | Chuyển vị trí thành số đếm | Góc trục vào bus | Resolution |
| Resolution | Độ phân giải | Bước phân biệt danh định | 12 bit, 4096 mã | Accuracy |
| Bus | Đường truyền chung | Nhiều nút dùng chung kênh | Sáu ID cùng tay | Register |
| Register | Thanh ghi | Ô giá trị có địa chỉ trong thiết bị | Present_Position | Feedback |
| Feedback | Phản hồi | Đưa kết quả đo trở lại bộ điều khiển | Sai số góc sau lệnh | Closed loop |
| Calibration | Hiệu chuẩn | Xác định quan hệ số đo và mốc chuẩn | Căn hai tay cùng tư thế | Offset |
| Teleoperation | Điều khiển từ xa | Người tạo lệnh qua giao diện | Leader dẫn follower | Demonstration |
| Frame of reference | Hệ quy chiếu | Gốc và các trục để diễn tả vị trí | Đế hoặc camera | Transform |
| Pose | Tư thế | Vị trí kèm hướng | Điểm gắp và góc chúc | SE(3) |
| Forward kinematics | Động học thuận | Từ khớp suy ra tư thế | Tính mốc kẹp | IK |
| Inverse kinematics | Động học nghịch | Tìm cấu hình đạt mục tiêu | Đưa kẹp tới khối | Jacobian |
| Jacobian | Ma trận Jacobi | Ánh xạ vận tốc khớp sang vận tốc nhiệm vụ | Dự báo đổi vị trí khi gập vai | Singularity |
| Singularity | Điểm kỳ dị | Cấu hình mất hạng khả dụng | Tay phẳng duỗi thẳng | Jacobian |
| Workspace | Không gian làm việc | Tập đích có thể đạt | Vùng gắp theo hướng đã chọn | Reach |
| Waypoint | Điểm mốc | Đích trung gian trên đường | Trên miệng hộp | Trajectory |

## Cảm nhận, học và đánh giá · chương 09–22

| English | Tiếng Việt | Định nghĩa và trực giác | Ví dụ SO-101 | Liên hệ |
|---|---|---|---|---|
| Intrinsics | Nội chuẩn | Tham số chiếu trong camera | Tiêu cự pixel | Projection |
| Extrinsics | Ngoại chuẩn | Biến đổi giữa hai hệ | Camera sang đế | Pose |
| Relative depth | Độ sâu tương đối | Thứ tự hoặc cấu trúc gần xa thiếu chuẩn mét | Tách khối khỏi nền | Scale |
| Metric depth | Độ sâu theo đơn vị vật lý | Độ sâu có thang khoảng cách xác định | Z theo mét để tính điểm gắp | Intrinsics |
| State | Trạng thái | Thông tin mô tả hệ ở một thời điểm | Góc, vận tốc, pose vật trong mô phỏng | Observation |
| Observation | Quan sát | Phần thông tin tác nhân nhận được | Ảnh và góc đo | State |
| Action | Hành động | Quyết định ở giao diện tác nhân | Đích góc trước giới hạn | Command |
| Command | Lệnh | Yêu cầu cụ thể gửi xuống thiết bị | Đích sau kiểm tra | Register |
| Frame | Khung dữ liệu | Mẫu tại một mốc thời gian | Một hàng dữ liệu gắn ảnh | Timestamp |
| Transition | Bước chuyển | Liên kết trước và sau hành động | Kẹp mở chuyển sang đóng | Reward |
| Trajectory | Quỹ đạo | Chuỗi có thứ tự thời gian | Đường nhấc và thả | Episode |
| Episode | Lượt thực hiện | Đoạn từ khởi tạo đến kết thúc | Một lần thử gắp, kể cả thất bại | Reset |
| Demonstration | Thao tác mẫu | Hành vi được ghi để học | Người điều khiển leader | Imitation |
| Reward | Phần thưởng | Tín hiệu vô hướng đánh giá bước | Điểm khi khối ở trong hộp | Return |
| Policy | Chính sách | Quy tắc chọn hành động theo thông tin có sẵn | Dự đoán đích sáu kênh | Inference |
| Behavioral cloning | Sao chép hành vi | Học có giám sát từ hành động mẫu | Dự đoán đích người dạy | Distribution shift |
| Action chunk | Đoạn hành động | Nhiều bước dự báo cùng lần | K đích liên tiếp cho tay | ACT |
| Diffusion policy | Chính sách khuếch tán | Tạo hành động qua khử nhiễu có điều kiện | Sinh đường tiếp cận | Denoising |
| Vision-language-action | Thị giác–ngôn ngữ–hành động | Dùng ảnh và chỉ dẫn để tạo hành động | Chọn khối theo màu được yêu cầu | Policy |
| Distillation | Chưng cất tri thức | Mô hình nhỏ học tín hiệu từ mô hình lớn | Học biểu diễn chiều sâu phụ trợ | Teacher |
| Latency | Độ trễ | Thời gian giữa hai sự kiện đã định nghĩa | Từ chụp ảnh tới phát lệnh | Frequency |
| Watchdog | Bộ giám sát thời hạn | Phát hiện mất cập nhật đúng hạn | Báo policy treo | Timeout |
| Success rate | Tỷ lệ thành công | Số lượt đạt tiêu chí chia tổng lượt hợp lệ | Khối ở lại hộp sau rút tay | Episode |
