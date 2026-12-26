# Học tăng cường • dạy bằng kết quả

Trong mô phỏng, agent nhận o, chọn a, môi trường trả r và o′. Trạng thái đầy đủ có thể chứa vị trí vật bị che. Chỉ đưa dữ liệu sẵn có khi triển khai vào actor. Mục tiêu tối đa EΣγᵗrₜ. Một thao tác có thể nhận thưởng muộn, khác nhãn hành động của chuyên gia.

|Thuật toán|Cách cập nhật|Ứng dụng và lỗi cần tìm|
|---|---|---|
|Q-learning, DQN|học r+γ max Q′, bảng hoặc mạng|rời rạc hóa thao tác cấp cao, số tổ hợp tăng mũ theo khớp|
|[PPO](https://arxiv.org/abs/1707.06347)|giới hạn thay đổi tỷ số policy trong surrogate|actor Gaussian liên tục, cần rollout mới|
|[SAC](https://arxiv.org/abs/1801.01290)|actor tối đa Q và entropy, dùng replay|liên tục, thăm dò ngẫu nhiên chỉ trong sim ở đây|
|[TD3](https://arxiv.org/abs/1802.09477)|hai critic, cập nhật actor trễ|liên tục, kiểm tra quá ước lượng ngoài dữ liệu|

[PROPOSED] Dựng bài reach rồi mới lift và place. Thưởng tiến bộ dₜ−dₜ₊₁, cộng sự kiện đặt và nhả ổn định, trừ va chạm. Không cộng thưởng vô hạn khi giữ vật. Kết thúc sau thành công hoặc sự cố, đánh dấu timeout riêng. Thử policy đứng yên, hất vật và giữ mãi để phát hiện lỗ hổng thưởng. Dùng bộ đánh giá độc lập theo vị trí cuối và va chạm.

Offline RL học từ log cố định, có nguy cơ chọn đích ngoài miền hỗ trợ. Online RL thu chuyển tiếp mới. Có thể khởi tạo BC rồi tối ưu trong sim hoặc thêm can thiệp người với cờ nguồn. Không xem mọi lần can thiệp là thành công. Đối chiếu với BC cùng ngân sách mẫu, nhiều seed và tập tình huống chưa thấy.
