# VLA • làm sao biết robot nghe lệnh?

“Pick up the red cube and place it into the blue box.” Nếu mọi ảnh huấn luyện đều có đúng một khối đỏ và một hộp xanh, bỏ câu lệnh vẫn giải được bài. Cần cùng cảnh, thay lệnh, đổi cả đích và vật, cân bằng vị trí.

Vision model trích đặc trưng. VLM liên kết ảnh và văn bản. VLA sinh hành động. Generalist mô tả phạm vi nhiệm vụ, foundation model mô tả vai trò tiền huấn luyện. Một VLA fine-tune chỉ một tác vụ vẫn có thể rất chuyên biệt.

## SmolVLA [CODE-VERIFIED]

[Hugging Face](https://huggingface.co/blog/smolvla) mô tả 450M và thử nghiệm SO100/101. [Cấu hình](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/policies/smolvla/configuration_smolvla.py) và [mã](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/policies/smolvla/modeling_smolvla.py#L750-L850) có các bước sau.

1. Tokenizer biến câu thành ID và mask [B,L], giới hạn mặc định 48. Encoder ảnh tạo token từng góc, state được đệm tới 32 chiều và chiếu. Prefix cung cấp ngữ cảnh cho chuyên gia hành động qua attention. Cấu hình trỏ SmolVLM2-500M-Video-Instruct, không suy số tham số cuối từ tên backbone.
2. Với A là đoạn đích đã đệm [B,50,32], học trường vận tốc tại xₜ=(1−t)A+tε, đích ε−A bằng lỗi bình phương. Đây là flow matching. Khi sinh, tích phân từ nhiễu về hành động, mặc định 10 bước. Cắt về số chiều thật, giải chuẩn hóa, kiểm schema, thực thi đoạn được phép rồi quan sát lại.
3. [Trọng số cơ sở](https://huggingface.co/lerobot/smolvla_base) và [ví dụ cộng đồng](https://huggingface.co/rxceed/smolvla-so-101-pick-and-place) là điểm bắt đầu để kiểm tra khóa camera, thứ tự khớp và task. Fine-tune bằng episode có câu lệnh. So expert-only với mở thêm lớp thị giác. Báo đúng vật, đúng hộp, hoàn tất và tỷ lệ đổi lựa chọn khi đảo câu.

## Hợp đồng hành động

RT-1/RT-2 và [OpenVLA](https://openvla.github.io/) minh họa mã rời rạc, cần giải lượng tử theo bộ thống kê đúng robot. Với delta khớp phải biết mốc q và thời gian. Delta TCP phải biết hệ base hay tool, quy ước quay, giải IK có kiểm tra khả thi. Kẹp có thể là bit hoặc độ mở liên tục. Không cắt một vector pose 7 chiều thành sáu góc khớp.

[Octo](https://octo-models.github.io/) cho phép thích nghi đầu vào/đầu ra. [π0](https://www.physicalintelligence.company/blog/pi0) dùng flow matching, [π0.5](https://www.physicalintelligence.company/blog/pi05) hướng tới tổng quát hóa. GR00T có ví dụ mô phỏng ở chương 19. Những bằng chứng này chưa xác nhận checkpoint cắm trực tiếp vào bản Pro của bạn. Với mỗi mô hình, cần adapter nếu schema khác, fine-tune nếu phân phối khác, và kiểm thử offline trước mọi vận hành.
