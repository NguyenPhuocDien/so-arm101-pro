# SO-ARM101 Pro · Từ ảnh đến một lần gắp

**Câu hỏi xuyên suốt** là làm thế nào để robot đưa đúng khối vào hộp khi góc nhìn, vị trí vật và độ trễ thay đổi. Đây là tài liệu tiếng Việt cho người đã biết PyTorch và thị giác máy tính, mới làm robot. Mốc nghiên cứu 26/12/2026.

## Đọc trước khi mở bộ kit

Tờ giới thiệu cho biết tên SO-ARM101 Pro. Xác nhận SKU theo chương 02 trước khi kết luận có khung, camera hay nguồn nào. J4012 là máy tính tương thích. Một tay dùng năm biến khớp để đặt và hướng kẹp, biến thứ sáu điều chỉnh độ mở. Do đó có thể thử chuyển vật nhẹ trong vùng khả thi, chưa thể hứa đạt pose bất kỳ hoặc đáp ứng tải công nghiệp. Xem chương 27 trước mọi thao tác thực.

## Từ một ảnh tới một quyết định

* **Điều khiển.** Người di chuyển leader. Host đọc góc, ánh xạ và gửi mục tiêu tới follower. Servo tự bám mục tiêu. Camera và encoder cho biết điều gì xảy ra sau đó. Policy có thể thay người tạo mục tiêu khi suy luận.
* **Dữ liệu.** Một dòng gồm quan sát, đích và chỉ mục thời gian, ảnh có thể lưu riêng. Mở chương 10 và nhìn đồ thị. Khớp cổ tay và kẹp có thể chưa đi tới đích ngay khi lệnh được ghi.
* **Học.** Chia theo lượt trước khi lấy cửa sổ. Học BC từ q và lịch sử để có đối chứng, tiếp theo ACT từ RGB và q. Diffusion hữu ích khi có nhiều đường hợp lệ. VLA cần nhiệm vụ thực sự đòi hỏi câu lệnh.
* **Đánh giá.** Giải chuẩn hóa, kiểm thời điểm và ràng buộc, thử offline và mô phỏng trước. Đánh giá cả chuỗi tới lúc nhả. Thí nghiệm chương 22 cho thấy chỉ một khung lịch sử đã thay đổi kết quả hồi quy. Dùng baseline này trước khi quy mọi cải thiện cho depth.

## Lộ trình dành cho người đã làm RepViT-BTS

Bắt đầu 02 → 27 → 04 → 10 → 22. Sau đó đọc 13 → 17 → 18 → 26. Ưu tiên kiểm tra liệu học thứ tự gần xa cục bộ quanh vùng gắp có giúp student RGB hay không. Cách này cho phép thử ý tưởng trước khi tin vào độ sâu tuyệt đối của vật nhỏ sát bàn. So với RGB thuần, cùng backbone và ngân sách. Đọc 23–24 để tổ chức thực hành.

[23 sơ đồ Mermaid](diagrams/ATLAS.md) · [Notebook khởi đầu](notebooks/first_sample.ipynb) · [Tiến độ](RESEARCH_PROGRESS.md) · [Bàn giao](RESEARCH_HANDOFF.md)

## Mục lục

- [01 · Từ dự đoán trên ảnh đến hành động có hậu quả](01_ROBOTICS_FUNDAMENTALS.md)
- [02 · Nhận dạng trước khi cấp nguồn](02_HARDWARE_ANALYSIS.md)
- [03 · Một lệnh góc đi đâu?](03_MOTOR_AND_ELECTRONICS.md)
- [04 · Từ pixel đến khối nằm trong hộp](04_KINEMATICS_AND_DYNAMICS.md)
- [05 · Từ ảnh đến cơ cấu chấp hành](05_SOFTWARE_ARCHITECTURE.md)
- [06 · Đi từ Python tới thiết bị và ngược lại](06_LEROBOT_SOURCE_CODE_ANALYSIS.md)
- [07 · Mười hai luồng thực thi](07_EXECUTION_FLOW.md)
- [08 · Hai tay khác nhau có thể mô tả cùng một thao tác thế nào?](08_TELEOPERATION_AND_CALIBRATION.md)
- [09 · Từ ảnh đơn tới quỹ đạo](09_ROBOTICS_DATA_FUNDAMENTALS.md)
- [10 · Giải phẫu một bộ dữ liệu công khai](10_LEROBOT_DATASET_ANALYSIS.md)
- [11 · Giao thức thu và đánh giá dữ liệu](11_DATA_COLLECTION_PROTOCOL.md)
- [12 · Bản đồ phương pháp • ai cung cấp tín hiệu học?](12_ROBOT_LEARNING_TAXONOMY.md)
- [13 · ACT • vì sao dự báo cả đoạn?](13_ACT_DEEP_DIVE.md)
- [14 · Diffusion Policy • sinh quỹ đạo thay vì sinh ảnh](14_DIFFUSION_POLICY_DEEP_DIVE.md)
- [15 · VLA • làm sao biết robot nghe lệnh?](15_VLA_DEEP_DIVE.md)
- [16 · Học tăng cường • dạy bằng kết quả](16_REINFORCEMENT_LEARNING.md)
- [17 · Từ pixel đến vị trí gắp](17_COMPUTER_VISION_FOR_ROBOTICS.md)
- [18 · Dùng RepViT-BTS để học thao tác](18_DEPTH_ESTIMATION_INTEGRATION.md)
- [19 · Nên dùng bộ kit vào việc gì?](19_APPLICATION_CATALOG.md)
- [20 · Mô phỏng • đối chiếu hệ quy chiếu trước khi học](20_SIMULATION_AND_SIM2REAL.md)
- [21 · Triển khai ở biên • thiết kế phép đo](21_JETSON_EDGE_DEPLOYMENT.md)
- [22 · Ma trận lựa chọn và cách so sánh công bằng](22_MODEL_BENCHMARK.md)
- [23 · Phòng thực hành ngoại tuyến](23_PRACTICAL_PROJECTS.md)
- [24 · Lộ trình 30, 60 và 90 ngày](24_LEARNING_ROADMAP.md)
- [25 · Từ độ sâu đơn ảnh đến thao tác trên robot giá thấp](25_LITERATURE_REVIEW.md)
- [26 · Chọn câu hỏi có thể bác bỏ](26_RESEARCH_OPPORTUNITIES.md)
- [27 · Khi nào phải từ chối một lệnh?](27_SAFETY_AND_TROUBLESHOOTING.md)
- [28 · Từ điển Anh–Việt theo hành trình của một lần gắp](28_GLOSSARY.md)
- [29 · Cách kiểm tra nguồn](29_REFERENCES.md)
- [30 · Kiểm toán chéo lần hai, 26/12/2026](30_INDEPENDENT_AUDIT.md)
- [31 · Điều gì cần xác minh tiếp?](31_OPEN_QUESTIONS.md)
- [32 · Huấn luyện SO-ARM101 Pro: nên làm gì trước, thu bao nhiêu, chạy trên máy nào](32_HUAN_LUYEN_SO101_2026.md)
