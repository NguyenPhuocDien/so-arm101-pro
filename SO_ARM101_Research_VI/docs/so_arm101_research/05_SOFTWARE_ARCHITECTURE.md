# Từ ảnh đến cơ cấu chấp hành

[PROPOSED] Tách ba đồng hồ. Servo có vòng phản hồi riêng, máy tính phát mục tiêu theo lịch, camera trả ảnh theo lịch khác. Với từng lần cập nhật lưu thời điểm thu, nhận và sử dụng. Chỉ tính tuổi dữ liệu sau quy đổi về cùng đồng hồ đơn điệu. Bản đồ dưới đây ghép chức năng theo v0.4.4, xem file và hàm tại chương 06–07.

|Tầng|Đầu vào → đầu ra, phụ thuộc|Điểm quan sát • nhịp|Lỗi → kiểm tra|
|---|---|---|---|
|1 Cơ khí|điện, mô-men → góc|encoder • nội bộ chưa biết|rơ → đo lặp hai chiều|
|2 Firmware|gói byte → thanh ghi|feetech.py • giao dịch|timeout → log ID|
|3 Driver|tick → dict số|motors_bus.py • lượt đọc|sai dấu → đối chiếu calibration|
|4 Điều khiển|dict đích → lệnh giới hạn|so_follower.py • lượt gửi|nhảy → so đích trước/sau|
|5 Thị giác|ảnh uint8 → đặc trưng|camera_opencv.py • theo camera|ảnh cũ → so thời gian|
|6 Thu|ảnh và vector → frame|lerobot_record.py • FPS đặt|rớt → histogram khoảng cách|
|7 Lưu|frame → tập tin|lerobot_dataset.py • theo lô|sai index → đọc biên episode|
|8 Học|tensor → trọng số|lerobot_train.py • optimizer step|rò rỉ → tra ID|
|9 Suy luận|batch → chuỗi float|modeling_act.py • khi cần|sai scale → test round-trip|
|10 Thi hành|một vector → đích|robot processor • mỗi bước|lệch tên → kiểm schema|
|11 Giám sát|tuổi ảnh, trạng thái → chặn|watchdog đề xuất • độc lập|treo → giả lỗi offline|

Python điều phối, NumPy xử lý vector, OpenCV hiệu chỉnh ảnh, PyTorch học gradient. Hugging Face Hub phân phối phiên bản dữ liệu và trọng số, LeRobot gắn driver với dataset và policy. Có thể học offline bằng tệp cục bộ. [ROS 2](https://docs.ros.org/en/rolling/Concepts/Basic.html) hữu ích khi tách node, topic truyền luồng, service hỏi đáp, action theo dõi tác vụ dài. [MoveIt 2](https://moveit.picknik.ai/humble/doc/examples/motion_planning_pipeline/motion_planning_pipeline_tutorial.html) nhận mô hình, cảnh và ràng buộc để lập đường, cần bridge tương ứng. Chương 19 có các bridge cộng đồng. Không cần ROS để đọc dataset. Chọn một simulator theo chương 20 và chỉ chọn runtime tối ưu sau khi có chuẩn PyTorch ở chương 21.
