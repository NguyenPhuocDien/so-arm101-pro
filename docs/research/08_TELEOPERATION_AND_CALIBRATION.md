# 08 · Hai tay khác nhau có thể mô tả cùng một thao tác thế nào?

Leader giống thiết bị nhập liệu có hình dạng của chính tay máy. Khi người di chuyển leader, các góc đọc từ encoder thay đổi. LeRobot trên máy chủ đọc chúng, ánh xạ theo tên và đơn vị rồi gửi đích cho follower. Mỗi bo nối với máy chủ qua USB riêng. Đây là điều khiển từ xa (teleoperation) một chiều về lệnh thao tác, đôi khi được gọi là master–slave. Follower có phản hồi vị trí về máy chủ. Điều khiển hai chiều có phản lực (bilateral teleoperation) còn cần đưa tác động từ tiếp xúc ở follower trở lại tay người. Chưa có bằng chứng về cơ chế này trong luồng chuẩn. Cảm giác nặng của leader có thể do truyền động và trọng lực.

**Điện và cơ.** Dù người tạo chuyển động, mạch đọc leader vẫn cần nguồn. Seeed quy định nguồn leader 5 V trong kit Pro. USB không thay cấp nguồn motor. Không suy “không tạo lực” thành “không cần điện”. Xem [xung đột nguồn](02_HARDWARE_ANALYSIS.md). Một follower đủ cho policy đã học có đủ đầu vào hoặc cho mô phỏng kết nối với bộ phát lệnh khác. Hai tay cần cho cách dạy bằng ánh xạ góc tương ứng.

## Tại sao cần hiệu chuẩn?

Ví dụ giả lập trên một khớp, cùng một tư thế cho leader 1800 trong dải 800–2800 và follower 2100 trong dải 1200–3000. Chép trực tiếp 1800 sang follower đặt nó ở 1/3 hành trình thay vì 1/2. Đặt t = (x−min)/(max−min), sau đó y = minF + t(maxF−minF) cho 2100. Đây là ánh xạ tuyến tính minh họa. Khớp có hướng ngược, dải cuộn, firmware đã đặt offset hoặc chế độ độ cần xử lý riêng. Chuẩn hóa theo thống kê policy còn là một phép biến đổi khác.

~~~mermaid
sequenceDiagram
 participant L as Leader
 participant H as Máy chủ
 participant F as Follower
 participant D as Nhật ký
 H->>L: Đọc góc
 L-->>H: Sáu giá trị
 H->>H: Ánh xạ và kiểm tra
 H->>F: Đích vị trí
 H->>F: Đọc trạng thái sau đó
 F-->>H: Góc đo
 H->>D: Lưu đích, góc, thời điểm
~~~

Sơ đồ khái niệm để chẩn đoán độ trễ. Mũi tên liền là yêu cầu hoặc thao tác, nét đứt là phản hồi. Trình ghi dataset có thể lấy observation trước action trong vòng hiện tại. Không dùng sơ đồ này để gán chỉ số thời gian cho dữ liệu thật.

## Kiểm toán không tiếp xúc thiết bị

1. Lập bảng vai trò, cổng, serial bo, ID logic, model, revision, bản phần mềm. ID robot chọn hồ sơ, ID servo chọn nút trên bus.
2. Phân biệt cấu hình ID và baud với hiệu chuẩn. Quy trình tham khảo của HF xác định tư thế giữa và ghi dải chuyển động từng tay. Thao tác thật có thể ghi cấu hình hoặc thay trạng thái lực giữ. Không thực hiện ở đây.
3. Trên bản sao hồ sơ, kiểm tra tên, số lượng, min < max, chiều và gốc. So convention URDF cũ/mới. Không dùng chung hồ sơ chỉ vì cùng model.
4. Với log đã có, căn thời gian hai chuỗi rồi xét quan hệ từng cặp khớp. Tương quan âm gợi ý sai chiều. Độ dốc khác một gợi ý sai thang. Đoạn phẳng ở biên gợi ý clipping. Bước nhảy gần một vòng gợi ý cuộn số đếm.
5. Kết thúc bằng báo cáo khớp nào lệch, bao nhiêu, đơn vị, độ trễ và phiên bản hồ sơ. Sai lệch có hệ thống giữa các tay có thể làm policy học bù cho một bộ cụ thể. Đánh giá chuyển giao cần tách theo thiết bị.

**Đối chiếu 26/12/2026, độ tin cậy cao về quy trình.** [HF SO-101 và video hiệu chuẩn](https://huggingface.co/docs/lerobot/so101), [Seeed hệ thống](https://wiki.seeedstudio.com/robotics/soarm_physical_ai_course_chapter_9/), [Seeed nguồn và cảnh báo](https://wiki.seeedstudio.com/lerobot_so100m_new/). Chưa có hồ sơ thật để xác minh.

**Đối chiếu mã [CODE-VERIFIED].** Trên [SOFollower.calibrate v0.4.4](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/robots/so_follower/so_follower.py#L112-L154), nhánh đo dải loại wrist_roll khỏi danh sách cần đo và gán 0…4095. Giá trị này không thay thế giới hạn cơ khí, không cấp phép quay tròn khi có dây dẫn. Nhánh dùng lại hồ sơ có thể gọi write_calibration. Trong [teleop_loop](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/scripts/lerobot_teleoperate.py#L164-L176), quan sát của follower được lấy **trước** khi lấy đích mới từ leader, như [luồng ghi ở chương 07](07_EXECUTION_FLOW.md).
