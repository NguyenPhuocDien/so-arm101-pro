# Diffusion Policy • sinh quỹ đạo thay vì sinh ảnh

[Chi và cộng sự, 2023](https://arxiv.org/abs/2303.04137) dùng khử nhiễu có điều kiện để biểu diễn nhiều chiến lược. Tưởng tượng hai cách vòng qua một vật cản. Có thể lấy mẫu một đường nhất quán thay vì trung bình hai đường. Việc lấy mẫu vẫn có thể cho đường va chạm.

[CODE-VERIFIED] [Cấu hình](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/policies/diffusion/configuration_diffusion.py) và [mã](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/policies/diffusion/modeling_diffusion.py#L276-L375). Trong ví dụ SO101, hai quan sát q [B,2,6] và RGB [B,2,Cam,3,H,W] qua ResNet18, spatial softmax trích keypoint, ghép đặc trưng với q theo thời gian. U-Net 1D làm việc dọc trục thời gian hành động, dùng FiLM điều biến kênh bằng điều kiện thị giác và bước nhiễu. Không có đầu ngôn ngữ mặc định.

**Học.** Lấy x₀ là đoạn [B,16,6], ε chuẩn, chọn mức t. xₜ=√ᾱₜ x₀+√(1−ᾱₜ) ε. Hồi quy ε bằng MSE. Lịch mặc định DDPM 100 mức train, mask padding mặc định tắt. Kiểm tra histogram biên episode khi đổi horizon.

**Sinh.** Khởi tạo Gaussian, dự đoán nhiễu rồi để scheduler cập nhật cho đến khi ra đoạn sạch. Các bước trung gian chưa có nghĩa lệnh vật lý. Đoạn cuối có thể mô tả tiến tới, khép và nâng. Dòng 305 bắt đầu tại 2−1=1, lấy chỉ số 1…8 rồi lập lại khi có quan sát mới. 16 là chiều thời gian quỹ đạo, 100 là số mức nhiễu. DDIM có thể thử lịch ngắn hơn, phải đo lại độ ổn định. Với cùng cảnh, thay seed, đo tỷ lệ chọn từng đường và va chạm. Thử nhiều camera trước khi thêm encoder độ sâu. [Mã gốc](https://github.com/real-stanford/diffusion_policy).
