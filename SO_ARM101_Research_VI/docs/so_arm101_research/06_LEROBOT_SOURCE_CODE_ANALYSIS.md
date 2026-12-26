# 06 · Đi từ Python tới thiết bị và ngược lại

[CODE-VERIFIED] Đọc tĩnh mã [LeRobot v0.4.4](https://github.com/huggingface/lerobot/tree/v0.4.4/src/lerobot) ngày 26/12/2026. Độ tin cậy cao trong phạm vi tag, chưa chạy package. Không có mã dự án VSCode hay cấu hình máy người dùng trong workspace. Tag là mốc tái lập, không khẳng định đây là bản mới nhất hay bản đã tạo dataset chương 10.

## Điểm vào để đọc mã

Các liên kết trỏ vào đúng tệp và dòng đầu cần đọc. Cột bên phải ghi nơi sử dụng hoặc luồng chứa hàm, có thể qua lớp trung gian. Dấu gạch ngang chỉ hàm cấp module.

|Module / file|Class|Function|Input → output|Caller và trách nhiệm|
|---|---|---|---|---|
|[Follower](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/robots/so_follower/so_follower.py#L179)|SOFollower|get_observation|bus, camera → dict .pos và ảnh|record_loop, teleop_loop đọc robot|
|[Leader](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/teleoperators/so_leader/so_leader.py#L141)|SOLeader|get_action|Present_Position → dict .pos|teleop_loop đọc mục tiêu người dạy|
|[Servo](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/motors/feetech/feetech.py#L98)|FeetechMotorsBus|configure_motors, write_calibration|tham số, bảng hiệu chuẩn → thanh ghi|SOFollower.configure, calibrate cấu hình phần cứng|
|[Bus](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/motors/motors_bus.py#L1112)|SerialMotorsBus|sync_read, sync_write|tên trường, ID ↔ giá trị|hai tay dùng chung giao diện, mỗi tay có bus riêng|
|[Camera](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/cameras/opencv/camera_opencv.py#L533)|OpenCVCamera|read_latest|buffer + tuổi tối đa → ndarray|SOFollower.get_observation lấy ảnh gần nhất|
|[Hiệu chuẩn](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/scripts/lerobot_calibrate.py#L80)|—|calibrate|CalibrateConfig → hiệu chuẩn thiết bị|main chọn robot hoặc teleop|
|[Điều khiển](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/scripts/lerobot_teleoperate.py#L126)|—|teleop_loop|teleop và robot → lệnh lặp|teleoperate điều khiển trực tiếp|
|[Thu thập](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/scripts/lerobot_record.py#L280)|—|record_loop|robot, teleop hoặc policy → buffer frame|record điều phối một đoạn|
|[Ghép trường](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/datasets/utils.py#L668)|—|build_dataset_frame|schema, dict, prefix → trường dữ liệu|record_loop xếp vector đúng thứ tự tên|
|[Lưu và đọc](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/datasets/lerobot_dataset.py#L1082)|LeRobotDataset|__getitem__, add_frame, save_episode|index → mẫu, frame → bộ đệm → đĩa|DataLoader và record|
|[Xử lý](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/processor/pipeline.py#L284)|DataProcessorPipeline|__call__|dữ liệu → kết quả chuỗi bước|preprocessor, postprocessor biến đổi biểu diễn|
|[Khởi tạo](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/policies/factory.py#L406)|—|make_policy|config và metadata → policy|train, record, eval_main tạo/nạp trọng số|
|[Huấn luyện](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/scripts/lerobot_train.py#L59)|—|update_policy|batch, mô hình, optimizer → cập nhật tham số và metrics|train tối ưu loss|
|[Suy luận](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/utils/control_utils.py#L67)|—|predict_action|quan sát, task, policy → tensor lệnh|record_loop nhánh tự động|
|[ACT](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/policies/act/modeling_act.py#L100)|ACTPolicy|select_action|batch → một lệnh mỗi phần tử batch|predict_action trả lệnh từ hàng đợi hoặc ensemble|
|[Replay](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/scripts/lerobot_replay.py#L98)|—|replay|ReplayConfig → lệnh robot|main đọc lại episode|
|[Mô phỏng](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/envs/factory.py#L102)|—|make_env|cấu hình môi trường → môi trường|eval_main tạo môi trường theo cấu hình|
|[Đánh giá](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/scripts/lerobot_eval.py#L95)|—|rollout|môi trường, policy → chuỗi kết quả|eval_policy chạy thử trong môi trường|

## Ba chỗ dễ đọc sai

1. **Đầu vào và đầu ra của bus.** [SerialMotorsBus](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/motors/motors_bus.py#L838) biến giá trị đọc thành tọa độ điều khiển. Đặt x là tick, l và h là biên hiệu chuẩn. Với r = (clip(x,l,h) − l)/(h − l), nhánh RANGE_M100_100 trả 200r − 100, RANGE_0_100 trả 100r. Khi drive_mode đảo thực sự được áp dụng, hai đầu ra lần lượt đổi dấu và lấy 100 trừ kết quả. Nhánh DEGREES dùng (x − (l+h)/2) × 360/(resolution−1), dùng x gốc. Đây là mã của tag, không phải công thức phổ quát cho mọi encoder. Cần kiểm tra chế độ từng motor. Chuẩn hóa thống kê cho mạng học sâu là bước khác.
2. **Gửi khác với đạt đích.** [send_action](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/robots/so_follower/so_follower.py#L197) có thể đọc lại vị trí để giới hạn độ lệch mục tiêu. Bus chuyển ngược đơn vị, đóng gói và gọi _sync_write → sync_writer.txPacket. Với đọc đồng bộ, _sync_read gọi sync_reader.txRxPacket. Giá trị trả về của send_action là mục tiêu ở tầng phần mềm. Chỉ quan sát sau đó mới cho biết diễn biến thật.
3. **Ghi nhãn khác với gửi.** [Dòng 394–412](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/scripts/lerobot_record.py#L394) cho thấy action_values đi vào frame. robot_action_to_send qua processor riêng, kết quả _sent_action không được dùng để tạo frame. Khi sửa processor hoặc bật giới hạn, nên lưu cả ba cùng thời điểm gửi. Nếu chỉ có nhãn gốc thì không tính được sai số bám đúng nghĩa.

## Ghim phiên bản

Bảng bên dưới là dấu vân tay các tệp đã tải từ raw.githubusercontent.com. Để lặp lại, đối chiếu tên với URL trong chương 06–07, kiểm tra SHA-256 trước khi dùng. factory.py thuộc policies và envfactory.py là bản tạm của envs/factory.py. utils.py thuộc datasets. Dữ liệu bên ngoài không được đưa vào mã nguồn.

~~~
01df87f692806b24f8a8002f9fac3ae3a78561d0311e65466b18907392956c2d  camera_opencv.py
6855fe8956e6553e426bbd043c05c56d205cd0d05c835fd83b19a8c1ad1c1660  control_utils.py
f67a673ec4ddfb428213f65aca83ab05b7962e21bf37071976697fe571d5e0ce  envfactory.py
79caf2df45cce4d1b1551a156063f2098b5fa29ffc9e3ed62de60fc64d5f1c95  factory.py
1dd81201ebd03ad39a6d46a034d99f21583dcefa81e9f099d3dc0a184dce56a8  feetech.py
c2f9081853b75b64e2ee6ae8322f6f9cf86e8f4008518987e27e6ee553cafda5  lerobot_calibrate.py
e0930de3c1dac7aedec3458cdabc6f5838e61c020927de2f7fe41308bd639809  lerobot_dataset.py
cb0e1c2d891b93b41cb7b97921188fe2fd20ea6fa05675b87835b06c648ecce7  lerobot_eval.py
a64de40270cdb6e48847af7898016a84f970914b3d1eb220854ff13b4349c907  lerobot_find_port.py
47a5dca9e4d3143a22aba373978dc26637fb36a2309ea3b511355a7161b624de  lerobot_record.py
f95bbe88dce6f9625f730dc3357e8b7b9e725e42373edb5e5802b64f600d806c  lerobot_replay.py
f9be02464d5d57175e6d0e33165b6e17121e87ca0d1344843cd5da030d71e7a4  lerobot_setup_motors.py
fa47c505ed3c1a6e68616804412193a98d4ecb161db51cec3b459d6e311998e3  lerobot_teleoperate.py
827a2b7e74341f1d89d5c508d62ce52592bb9cab0c74fe8a3de38e9f03886410  lerobot_train.py
69301fff11cbb8f4ba7bfe473a55ba488c3d2f89c25ecdfe512347a93b4ad04f  modeling_act.py
a6c1f5a560840fce7e23bed02fad016ab0e41fccdd96dd116332258a20a94e7a  motors_bus.py
2fc286b0b541ccefd95c373ad67324a6859a951af306171402d08cb3f9061936  pipeline.py
4f8fc0703aa49589e65efcc9c30ef325535d0818552a0c1d4df98c2352fe4abc  so_follower.py
b00404bf82efc721a478b989652b99d2cc43246c9151be8c14437c64a020fd8a  so_leader.py
3b1a2552701faee5fd3d4149667129b94db52d608e9c07d8fff5e102c59dc569  utils.py
d01b641512f7c38fb2c8d312b9eb48df08df80476f32eb88ae1bac0e1c7b4f78  pyproject.toml
~~~

## Xác minh riêng tên SO101

[CODE-VERIFIED] Phần cuối hai tệp [so_follower.py](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/robots/so_follower/so_follower.py#L233) và [so_leader.py](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/teleoperators/so_leader/so_leader.py#L150) định nghĩa SO101Follower và SO101Leader bằng TypeAlias của SOFollower và SOLeader. Dùng chung lớp với SO100 không chứng minh dùng chung phần cứng. Theo [config_so_follower.py](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/robots/so_follower/config_so_follower.py#L25-L54), mặc định use_degrees=True cho năm khớp thân, còn kẹp luôn ở thang 0–100 theo constructor. max_relative_target mặc định None nên không mặc định có giới hạn bước trong send_action. disable_torque_on_disconnect mặc định True, cần tính rủi ro rơi. Các mặc định này không xác nhận đơn vị của bộ dữ liệu bên ngoài.

## Đối chiếu riêng bản phát hành hiện hành

[CODE-VERIFIED] Ngày 26/12/2026, [trang Releases](https://github.com/huggingface/lerobot/releases) đánh dấu v0.7.1 là Latest và [pyproject](https://github.com/huggingface/lerobot/blob/v0.7.1/pyproject.toml#L28) khớp. Mốc 0.4.4 phục vụ đọc lại luồng cũ. Không sao chép nguyên lệnh giữa hai bản.

Trong [record_loop 0.7.1](https://github.com/huggingface/lerobot/blob/v0.7.1/src/lerobot/scripts/lerobot_record.py#L291-L338), nếu có teleoperator, dòng 302 chọn lệnh sau teleop processor. Dòng 330–331 chỉ thay nó bằng lệnh driver trả về khi record_sent_action bật. [Robot](https://github.com/huggingface/lerobot/blob/v0.7.1/src/lerobot/robots/robot.py#L57) mặc định False. [SOFollower](https://github.com/huggingface/lerobot/blob/v0.7.1/src/lerobot/robots/so_follower/so_follower.py#L192-L217) không khai báo lại cờ trong tệp, có thể giới hạn mục tiêu rồi trả về lệnh đã ghi. Trong [0.4.4](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/scripts/lerobot_record.py#L391-L412) biến _sent_action không thay action_values. Cả hai đường đều không gán trực tiếp phản hồi trạng thái kế tiếp làm nhãn. Với dataset bên ngoài cần tìm script thu thực, phiên bản, processor, cờ và log giới hạn.
