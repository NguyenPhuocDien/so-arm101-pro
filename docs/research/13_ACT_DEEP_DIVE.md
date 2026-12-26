# ACT • vì sao dự báo cả đoạn?

[Zhao và cộng sự, 2023](https://arxiv.org/abs/2304.13705) nghiên cứu thao tác hai tay ALOHA. Một sai lệch nhỏ làm ảnh kế tiếp khác ảnh khi học. Lặp điều này làm lỗi tích lũy. Dự báo một đoạn giữ quan hệ thời gian giữa tiến sát, kẹp và nâng. Đổi lại nếu khối trượt trong lúc phát đoạn, policy có thể phản ứng chậm.

## Theo dấu tensor [CODE-VERIFIED]

[ACTConfig](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/policies/act/configuration_act.py) và [ACT.forward](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/policies/act/modeling_act.py#L400-L511). Ví dụ một tay, không thêm env state. B là số cửa sổ, K=100, D=512, 8 đầu, mỗi đầu 64 chiều. Mặc định 1 quan sát, encoder chính 4 lớp, decoder 1, FFN 3200. Xác minh lại config checkpoint trước khi dùng.

1. Lấy ảnh mỗi góc [B,3,H,W], q [B,6], đích tương lai [B,K,6]. Chuẩn hóa mean/std theo processor, dùng thống kê train tương ứng. Không chuẩn hóa hai lần.
2. Khi học CVAE, encoder phụ 4 lớp nhận CLS, q và K hành động đã chiếu. Mask [B,K] đánh dấu phần đệm ở cuối tập, nối hai cột false cho CLS và q. Từ CLS dự báo μ và log σ² mỗi cái [B,32]. Lấy z=μ+exp(0.5 log σ²)⊙ε. z có thể chứa biến thiên phong cách minh họa, không bảo đảm mỗi chiều có diễn giải.
3. ResNet18 chia sẻ giữa camera. Chiếu feature map về D, trải mỗi ảnh thành h×w token và thêm mã vị trí sin 2D trong attention. Ghép token z, q và ảnh thành [2+Σhw,B,512]. Encoder cho phép khớp và ảnh trao đổi thông tin.
4. Decoder nhận nội dung zero và K embedding vị trí học được, đọc bộ nhớ encoder bằng cross-attention. Chiếu ra 6 số tại mỗi bước, đổi trục thành [B,100,6]. Đó là mục tiêu trong biểu diễn dữ liệu huấn luyện.
5. Dòng 144–158 dùng mean của |a−â| nhân mask hợp lệ trên **toàn tensor**, cộng 10 lần KL. KL mỗi mẫu bằng ½Σ(μ²+σ²−1−log σ²). Padding nhiều làm giảm phần L1 tương đối. Ghi cả MAE trên phần hợp lệ và tỷ lệ pad.

## Khi không biết tương lai

Suy luận đặt z=0. Theo ACTPolicy.select_action dòng 100–123, nhánh queue lấy H bước đầu, mặc định H=100, trả từng bước đến khi hết. Ví dụ giả định 30 Hz thì đoạn này kéo dài 3,33 s nếu giữ đúng lịch. Nhánh temporal ensemble dự báo mỗi bước, gộp dự đoán cùng đích thời gian từ nhiều lần gọi. Phân biệt gộp qua dự đoán với làm mượt các đích khác thời điểm. Reset queue giữa episode. Sau inverse normalization, ánh xạ đúng tên, kiểm giới hạn và tuổi trước khi xét gửi.

Bài gốc mô tả temporal ensembling, cài đặt có cả lựa chọn queue. Không chuyển kết quả hai tay thành tỷ lệ thành công của SO101. Không có nhánh ngôn ngữ hay depth riêng trong đường đi trên. So sánh K,H và ensemble bằng cùng split, độ trễ, số lần rơi và thành công trọn tác vụ. Nếu loss đẹp nhưng gắp hụt, xem lại đồng bộ ảnh, dấu, normalization, góc camera, phân phối điểm bắt đầu và các mẫu khôi phục trước khi tăng kích thước mạng. [Ví dụ PyTorch](examples/act_shapes.py) chỉ mô phỏng tensor.
