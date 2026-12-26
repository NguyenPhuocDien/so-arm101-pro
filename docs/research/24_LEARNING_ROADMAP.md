# Lộ trình 30, 60 và 90 ngày

[PROPOSED] Ước tính 1–2 giờ mỗi ngày. Mỗi hàng yêu cầu hoàn thành đầu ra hàng trước. Đích ngày 90 là một nghiên cứu thử có thể tái lập. Thời gian học thành thạo và thu dữ liệu thật phụ thuộc thiết bị.

|Ngày • level|Đọc và thực hành|Đầu ra cần kiểm|Lỗi phổ biến|
|---|---|---|---|
|1–4 • 0|01–03, 27, P01|phân biệt số kênh, SKU, nguồn|suy BOM từ ảnh|
|5–10 • 1|05–08, P02–03|truy vết một số từ tick đến q|nhầm độ với chuẩn hóa|
|11–20 • 2|04, P04 và P07|FK → IK → FK có residual và giới hạn|đòi pose bất khả thi|
|21–30 • 3|17, P05–06|báo sai số pixel và mm trên điểm giữ lại|dùng cùng điểm để fit và test|
|31–42 • 4|09–11, P08|tái lập bảng và split episode|rò rỉ frame lân cận|
|43–60 • 5|12–14, P09–10|BC và ACT cùng split, phân tích padding|chỉ nhìn train loss|
|61–70 • 6|15,18, P11–12|cặp lệnh đảo và ablation RGB|cảnh tiết lộ câu trả lời|
|71–80 • 7|16,20, mở rộng P07|rollout nhiều seed, kiểm khai thác reward|tối ưu proxy|
|81–90 • 8|21–22,25–26|protocol, repo lặp lại, báo cả kết quả âm|gọi demo là chứng minh|

**Tài nguyên theo chặng.** Ngày 1–30 xem [Seeed](https://wiki.seeedstudio.com/lerobot_so100m_new/) và [mô hình gốc](https://github.com/TheRobotStudio/SO-ARM100). [Video lắp bộ Waveshare](https://www.youtube.com/watch?v=rVP1XQ0PeM4) chỉ để nhận dạng cơ cấu khác hãng, không dùng để đấu nguồn. Ngày 31–60 dùng [LeRobot](https://github.com/huggingface/lerobot/tree/v0.4.4), [demo ALOHA](https://tonyzhaozh.github.io/aloha/) và [video Hugging Face về dữ liệu gấp áo](https://www.youtube.com/watch?v=dPe9v4gqbdg) trên tay khác. Ngày 61–90 xem [SmolVLA](https://huggingface.co/blog/smolvla), [Isaac Lab](https://github.com/isaac-sim/IsaacLabTutorial) và các video được dẫn ở chương 19. Dùng chúng để học phương pháp, không chuyển tỷ lệ thành công giữa các robot.
