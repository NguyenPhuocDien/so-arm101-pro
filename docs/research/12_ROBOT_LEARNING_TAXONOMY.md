# Bản đồ phương pháp • ai cung cấp tín hiệu học?

Đặt cùng mục tiêu thả khối vào hộp. Máy trạng thái hữu hạn (FSM) đặt quy tắc chuyển giữa tiếp cận, giữ và nhả. IK giải tư thế, planner né vật, PID bám sai lệch hiện tại, tích lũy và tốc độ biến thiên. Visual servoing dùng lỗi trên ảnh. MPC tối ưu nhiều bước dưới mô hình rồi chỉ thực hiện đoạn đầu. Có thể dùng policy chọn đích và bộ điều khiển cổ điển bám đích.

**Bắt chước.** Behavioral cloning (BC) là hồi quy có giám sát trên phân phối chuyên gia. Giảm trung bình ‖π(o)−a‖² sẽ học trung bình có điều kiện. Hai đường hợp lệ vòng trái/phải có thể cho trung bình xuyên qua vật. DAgger bổ sung nhãn chuyên gia ở trạng thái do policy đi tới. Trong nghiên cứu này chỉ mô phỏng việc hỏi lại. ACT nhóm bước, Diffusion lấy mẫu nhiều khả năng, VQ-BeT mã hóa đoạn thành mã rời rạc kèm hiệu chỉnh.

**Mô hình chuỗi.** Self-attention nối token cùng chuỗi, cross-attention dùng truy vấn từ chuỗi này để đọc khóa và giá trị chuỗi khác. Token vị trí biểu diễn thứ tự. Decision Transformer dự đoán hành động từ lịch sử và mức tổng thưởng mong muốn. ACT dùng truy vấn bước tương lai. Transformer chỉ quy định phép xử lý, mục tiêu huấn luyện mới xác định bài toán.

**Dự đoán thế giới.** Học z′=f(z,a) giúp chấm các kế hoạch tưởng tượng. Dự báo video hợp lý vẫn có thể sai tiếp xúc. So sánh lỗi dự đoán nhiều bước với sai số vị trí vật sau va chạm. Chỉ thêm tầng này khi có tập chuyển tiếp đa dạng. Xem [Decision Transformer](https://arxiv.org/abs/2106.01345), [DAgger](https://arxiv.org/abs/1011.0686) và chương 25.
