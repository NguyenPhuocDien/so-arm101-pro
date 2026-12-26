# 07 · Mười hai luồng thực thi

[CODE-VERIFIED] [Danh sách CLI v0.4.4](https://github.com/huggingface/lerobot/blob/v0.4.4/pyproject.toml), đọc 26/12/2026, độ tin cậy cao. Tên lệnh để tìm entry point. Đây không phải chuỗi lệnh để chạy. Không chạy CLI, không kết nối phần cứng. Mỗi CLI được ánh xạ đến main của script tương ứng. [Bảng hàm](06_LEROBOT_SOURCE_CODE_ANALYSIS.md) có liên kết tệp.

|Việc và CLI|Đường gọi và cấu hình|Đầu ra, tác động phụ|Khi có lỗi|
|---|---|---|---|
|1. Kết nối, nội bộ lerobot-teleoperate|teleoperate → teleop.connect rồi robot.connect → bus.connect, có thể calibrate, kết nối camera và configure|mở cổng và có thể ghi tham số servo ngay khi connect|đối chiếu cổng, ID, hiệu chuẩn từ hồ sơ trước khi dùng|
|2. [lerobot-find-port](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/scripts/lerobot_find_port.py#L42)|find_port → find_available_ports hai lần|in chênh lệch tập cổng, cần thao tác USB|0 hoặc nhiều cổng khác biệt gây OSError, không đoán cổng|
|3. [lerobot-setup-motors](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/scripts/lerobot_setup_motors.py#L77)|SetupConfig → setup_motors → device.setup_motors → bus.setup_motor|ghi ID, kỳ vọng từng servo riêng|sai loại hoặc nhiều servo trên bus thì dừng|
|4. lerobot-calibrate|CalibrateConfig → connect(calibrate=False) → calibrate → disconnect|nhánh tạo mới ghi calibration vào motor và lưu tệp cục bộ, nhánh dùng lại cũng có thể ghi motor|đối chiếu robot.id, biên, chiều và đúng tay|
|5. lerobot-teleoperate|TeleoperateConfig → teleoperate → teleop_loop|USB hai tay, camera nếu cấu hình, chuyển động trực tiếp|kiểm tra mapping và độ trễ từ log|
|6. lerobot-record|RecordConfig → record → record_loop → add_frame → save_episode → finalize|Parquet, metadata, video theo cấu hình. dataset.push_to_hub mặc định True trong tag, phải tắt khi làm việc cục bộ|kiểm tra tên camera, FPS, dung lượng và việc đóng writer|
|7. lerobot-replay|ReplayConfig → replay → lọc episode_index → chọn action → ghép tên → gửi|chạy trên robot theo dataset.fps, không tái tạo chính xác thời gian thực|kiểm tra tư thế đầu, schema và đơn vị ngoại tuyến, không chạy để thử dữ liệu|
|8. lerobot-train|train → make_dataset → make_policy → update_policy → save_checkpoint|batch → trọng số và trạng thái huấn luyện ở bước lưu, có thể truy cập Hub|kiểm tra feature, batch, GPU, cấu hình upload và logging|
|9. Nạp checkpoint trong lerobot-eval|eval_main → make_policy → policy_cls.from_pretrained khi cấu hình pretrained thông thường|đọc máy hoặc Hub, khởi tạo policy và processors|khớp cấu hình, camera và stats với checkpoint|
|10. Suy luận trong lerobot-record|policy trong RecordConfig → predict_action → prepare_observation_for_inference → preprocessor → select_action → postprocessor|ảnh CHW float32 [0,1] có batch và state → lệnh có thể được gửi ngay|kiểm tra thứ tự kênh, clipping và tuổi ảnh trên log|
|11. Thực thi nội bộ|robot_action_processor → send_action → sync_write|mục tiêu Goal_Position trên bus, rủi ro chuyển động|mất phản hồi cần chặn lệnh mới và theo quy trình dừng đã kiểm chứng|
|12. lerobot-eval|eval_main → make_env, make_policy → eval_policy_all → run_one → eval_one → eval_policy → rollout|môi trường đánh giá, eval_info.json trong output_dir|kiểm tra task, seed, định nghĩa success, dạng action và tương thích môi trường|

## Thu thập bằng người dạy

~~~mermaid
sequenceDiagram
 participant R as record_loop
 participant F as Follower
 participant L as Leader
 participant D as Dataset
 R->>F: get_observation()
 F-->>R: vị trí và ảnh mới nhất
 R->>L: get_action()
 L-->>R: vị trí người dạy
 R->>R: xử lý teleop và lệnh robot
 R->>F: send_action
 F-->>R: mục tiêu sau giới hạn
 R->>D: add_frame với action_values
~~~

Mũi tên liền chỉ lời gọi, mũi tên đứt chỉ giá trị trả về. Lược bỏ bước điều tiết thời gian. Quan sát và lệnh được ghép cùng hàng dù đọc tuần tự.

## Suy luận ACT với hàng đợi

~~~mermaid
sequenceDiagram
 participant R as record_loop
 participant P as predict_action
 participant A as ACTPolicy
 participant F as Follower
 R->>P: quan sát và task
 P->>A: select_action
 alt hàng đợi rỗng
 A->>A: predict_action_chunk rồi xếp các bước
 end
 A-->>P: lệnh đầu hàng
 P-->>R: tensor sau hậu xử lý
 R->>F: đổi thành dict rồi gửi qua processor
~~~

Mũi tên như trên. Nhánh temporal ensemble chạy dự đoán mới và kết hợp thay cho hàng đợi. Một tick có thể lấy ảnh mà không chạy lại mạng. Đo riêng thời gian lấy ảnh, thời gian mạng, thời gian chờ hàng và thời gian gửi.
