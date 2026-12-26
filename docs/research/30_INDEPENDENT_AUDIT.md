# 30 · Kiểm toán chéo lần hai, 26/12/2026

**Kết luận.** Có đủ căn cứ để học và thử phân tích dữ liệu ngoại tuyến. Chưa đủ để xác nhận một cấu hình điện an toàn, nạp checkpoint lên phần cứng hay công bố kết quả thao tác. Ảnh chỉ cho thấy tờ giới thiệu. Không tìm thấy dự án người dùng trong workspace để kiểm tra phiên bản cài đặt.

## Phạm vi và phương pháp

Người rà soát chương này cũng tham gia chương 06–07 và 09–11. Đây là kiểm tra chéo nội bộ, chưa có phòng thí nghiệm ngoài xác nhận. Đã đối chiếu các chương 01–21 và 25–28 theo những điểm rủi ro dưới đây. Kiểm tra lại mã Python và cấu hình, đếm lại dữ liệu từ cột Parquet bằng một phép tính độc lập, so tiêu đề với trang arXiv và tính lại tổng điểm. Không thẩm định từng câu hay tái chạy toàn bộ công trình.

|Mức độ|Rủi ro khi đọc bản nháp|Bằng chứng, xử lý hoặc giới hạn còn mở|
|---|---|---|
|Tới hạn|Lấy thông tin Pro làm danh mục thực nhận, dùng chung nguồn hai tay|[02](02_HARDWARE_ANALYSIS.md) tách dòng thiết kế, gói bán và danh mục. Mâu thuẫn dòng cấp nguồn vẫn mở [CONFLICTING]. Chưa có căn cứ nói kèm Jetson, camera sâu, cảm biến lực hay dừng khẩn.|
|Tới hạn|Xem connect, hiệu chuẩn hoặc replay như thao tác chỉ đọc|[07](07_EXECUTION_FLOW.md) chỉ rõ configure và ghi thông số. Bổ sung ở [08](08_TELEOPERATION_AND_CALIBRATION.md) rằng dùng lại hồ sơ cũng có thể ghi vào motor. Không chạy luồng này.|
|Cao|Sáu động cơ là sáu trục pose độc lập|[04](04_KINEMATICS_AND_DYNAMICS.md) cố định hệ đầu công tác trên cổ tay, Jacobian pose 6×5 có hạng tối đa 5 [INFERRED]. Khớp kẹp thay đổi độ mở. Biên URDF khác biên vận hành.|
|Cao|Suy SO100 và SO101 có cùng phần cứng vì cùng class|Đã thêm TypeAlias và cấu hình tại [06](06_LEROBOT_SOURCE_CODE_ANALYSIS.md). Cấu hình mặc định v0.4.4 là độ cho thân và 0–100 cho kẹp. max_relative_target mặc định None. Không hồi suy đơn vị bộ dữ liệu.|
|Cao|Dùng mã từ nhánh thay đổi làm bằng chứng release|[03](03_MOTOR_AND_ELECTRONICS.md) đã thêm đường dẫn hàm chuẩn hóa và bảng STS/SMS đúng tag. Bảng driver không xác minh firmware đúng từng lô. Tài liệu v0.5.0 chỉ giải thích chuyển đổi định dạng tại chương 10.|
|Cao|Nhầm nhãn với lệnh đã giới hạn hoặc trạng thái kế tiếp|[06](06_LEROBOT_SOURCE_CODE_ANALYSIS.md) đối chiếu mã thực thi thay vì chú thích. _sent_action không đi vào frame. Đã đọc lại bằng PyArrow trong [10](10_LEROBOT_DATASET_ANALYSIS.md), không trùng toàn bộ vector ở cả 476 cặp đầu thuộc lượt 0. Nguồn thao tác của người thu vẫn [UNKNOWN].|
|Cao|Dùng trục thời gian đều để kết luận đồng bộ cảm biến|[11](11_DATA_COLLECTION_PROTOCOL.md) tách timestamp danh định, tuổi ảnh và giờ gửi thật. Chưa đo jitter. Một khung video đầu không xác minh đồng bộ cả bộ dữ liệu.|
|Cao|Lấy độ sâu tương đối làm mét|[17](17_COMPUTER_VISION_FOR_ROBOTICS.md) tách khoảng cách theo tia và Z. [18](18_DEPTH_ESTIMATION_INTEGRATION.md) yêu cầu chuẩn đo ngoài. Phương án E ở chương 18 tương ứng đề tài A ở chương 26.|
|Vừa|Nhầm lời dạy với reward hoặc nhầm framework với model|[09](09_ROBOTICS_DATA_FUNDAMENTALS.md) và [12](12_ROBOT_LEARNING_TAXONOMY.md) phân biệt quan sát, trạng thái ẩn và mẫu hành vi. BC học nhãn, RL tối ưu lợi ích. LeRobot có nhiều policy. Với schema đã đọc không có success hay next.reward.|
|Vừa|Gộp mọi horizon và tần số|Kiểm tra cấu hình v0.4.4 liên kết tại chương 13–15. ACT mặc định chunk 100, execution 100, khi bật temporal ensemble thì n_action_steps phải bằng 1. Diffusion mặc định 2 quan sát, 8 lệnh thực thi. SmolVLA có 50 bước chunk và 10 bước tích phân.|
|Vừa|Suy tốc độ trên Jetson từ desktop hoặc bài báo|[21](21_JETSON_EDGE_DEPLOYMENT.md) chỉ lập phép đo. Tính lại tải hình lý tưởng 55.296.000 byte/s cho hai camera RGB8 640×480 ở 30 Hz. Không chứng minh USB thực tế đáp ứng.|
|Vừa|Coi mô phỏng, bridge cộng đồng hay ứng dụng là tính năng đã thử|[19](19_APPLICATION_CATALOG.md), [20](20_SIMULATION_AND_SIM2REAL.md) và [27](27_SAFETY_AND_TROUBLESHOOTING.md) cần kiểm định mô hình, cơ cấu và hệ dừng riêng. Chưa có kết quả sim-to-real.|
|Thấp|Tên bài rút gọn và điểm dễ gây hiểu lầm|[25](25_LITERATURE_REVIEW.md) kiểm tra 34 trang arXiv, 32 tiêu đề khớp khi bỏ khoảng trắng và dấu câu, đã khôi phục phụ đề P12, P18. [26](26_RESEARCH_OPPORTUNITIES.md) cả 10 tổng điểm khớp 8 tiêu chí. Điểm là nhận định, không phải xác suất đăng bài.|

## Ranh giới bằng chứng

* [VERIFIED] Tài liệu công khai và metadata quan sát được. [CODE-VERIFIED] Đọc đường mã và cấu hình tại tag cố định, không bảo đảm API bản khác.
* [EXPERIMENT-VERIFIED] Phân tích dữ liệu thật ngoại tuyến. Đếm lại tệp đầu được 2.719 hàng, sáu ID với 477, 417, 503, 414, 435 và 473 dòng. Trung bình chênh lệch tuyệt đối ở kẹp lượt đầu 3,492. Không đo mô-men, độ chính xác, success rate hoặc thời gian Jetson.
* [INFERRED] Kết luận có điều kiện từ cấu trúc và toán. [PROPOSED] Thiết kế cần thử. [UNKNOWN] Thiếu chứng cứ. [CONFLICTING] Không tự chọn một thông số khi tài liệu bất nhất.

**Điều kiện nâng mức tin cậy.** Đối chiếu nhãn hàng và revision thật, xác minh model camera, firmware, calibration và schema checkpoint. Tách lượt thử nghiệm độc lập, lưu log lệnh trước và sau giới hạn, báo số lần can thiệp. Với đề xuất nghiên cứu, cần kiểm tra toàn văn và truy vết trích dẫn gần nhất trước khi khẳng định tính mới.

### Bổ sung sau khi rà soát

Đã tách v0.7.1 ở cuối chương 06. Khẳng định về _sent_action trong bảng chỉ cho 0.4.4. Đã giải mã khung video đầu, xác nhận hình dạng, chưa kiểm toàn bộ PTS. Kiểm lại chương 22–24 bằng cách chạy probes NumPy và baseline tuyến tính theo episode (hồi quy bình phương tối thiểu). Bảng chỉ dùng số liệu ngoại tuyến. Không huấn luyện ACT, chưa chạy mô phỏng vật lý, chưa kiểm tra tương thích CLI trong môi trường đã cài. Các ví dụ PyTorch chỉ kiểm cú pháp vì môi trường không có torch. Chưa xem toàn bộ video và chưa kiểm chứng nội dung mọi liên kết ngoài. Sơ đồ kiểm tra cấu trúc văn bản, chưa render thử trong VSCode.
