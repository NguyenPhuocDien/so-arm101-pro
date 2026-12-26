# Nên dùng bộ kit vào việc gì?

[INFERRED] Mức khả thi xét cho nguyên mẫu có giám sát. Chưa xác định tải liên tục, độ lặp hoặc chứng nhận an toàn công nghiệp.

|Ứng dụng|Vào → ra|Phương pháp • thiết bị • dữ liệu|Khó • giới hạn|
|---|---|---|---|
|Chuyển, xếp khối, nhấn nút|pose → tiếp cận|FSM + IK, vật nhẹ, điểm mẫu|vừa • tiếp xúc|
|Phân loại màu|ảnh → hộp|mask HSV, camera cố định, bảng màu|thấp • ánh sáng|
|Mở ngăn kéo|demo → đoạn khớp|ACT, hai tay khi thu, video|cao • lực và tay nắm|
|RL reaching|q và đích → delta|PPO, sim, rollout|vừa • khoảng cách sim|
|Theo lệnh nhiều vật|ảnh và câu → chuỗi|VLA, camera, cặp lệnh đối chứng|cao • học mẹo|
|Edge|stream → đích đúng hạn|student, GPU, log|vừa • nhiệt|
|Nghiên cứu|RGB-D → policy RGB|distill, depth khi học, episode|cao • nhiễu nhãn|
|Kiểm tra đóng gói mẫu|ảnh → đạt hay loại|detector, jig, ảnh lỗi|vừa • thiếu lỗi hiếm|

## 18 kho dự án đã mở ngày 26/12/2026

Bằng chứng ở mức README của tác giả về SO101 hoặc biến thể có hỗ trợ SO101. Bảng ghi sản phẩm được mô tả và điều kiện để thử lại. Các ô không nêu video, dataset, trọng số hoặc success rate là chưa kiểm chứng. Một số kho dùng chung nhiệm vụ, không phải 18 benchmark độc lập.

|Kho mã|Kết quả được mô tả và tài nguyên|
|---|---|
|[Robotawi/RoboTAI_AMD_Robotics_Hackathon_2025](https://github.com/Robotawi/RoboTAI_AMD_Robotics_Hackathon_2025)|Mở ngăn kéo • dataset abd64bit/drawer-opener-so101-v1|
|[TourEnduro/SO-101-robot-arm](https://github.com/TourEnduro/SO-101-robot-arm)|ACT gắp, xem TourEnduro/so101_pick_place|
|[Balu-monish/lerobot-so101-imitation-learning](https://github.com/Balu-monish/lerobot-so101-imitation-learning)|ACT mô phỏng, chưa kết luận chuyển sang thật|
|[JustinIssac/lerobot-imitation-learning](https://github.com/JustinIssac/lerobot-imitation-learning)|Digital twin MuJoCo gắp đặt|
|[ajingu/Imitation-Learning_Tape-Dispenser](https://github.com/ajingu/Imitation-Learning_Tape-Dispenser)|Gắp dụng cụ băng dính, video eval_so101_30ep_act.mp4|
|[saha0073/so101-lerobot-color-manipulation](https://github.com/saha0073/so101-lerobot-color-manipulation)|Phân màu và xếp khối, bộ so101_pick_place_07_16|
|[khushi02/so101-imitation-learning-ACT](https://github.com/khushi02/so101-imitation-learning-ACT)|Tái lập ACT, đối chiếu cách chia mẫu|
|[isaac-sim/IsaacLabTutorial](https://github.com/isaac-sim/IsaacLabTutorial)|Isaac Lab, dựng lọ vào giá, policy camera cổ tay|
|[MSSergeev/so101-lab](https://github.com/MSSergeev/so101-lab)|Cảnh USD và tác vụ thao tác Isaac Lab|
|[isaac-sim/Sim-to-Real-SO-101-Workshop](https://github.com/isaac-sim/Sim-to-Real-SO-101-Workshop)|Workshop lọ và giá, so sánh domain randomization|
|[rajeshramana24/leisaac-pick-orange-learnings](https://github.com/rajeshramana24/leisaac-pick-orange-learnings)|LeIsaac nhặt cam, SmolVLA và GR00T N1.5, video front/wrist|
|[Kaizoku-04/so101_ros2](https://github.com/Kaizoku-04/so101_ros2)|MoveIt 2 gắp đặt, cần cấu hình ROS|
|[adityakamath/so_arm_ros2](https://github.com/adityakamath/so_arm_ros2)|ROS 2 và bù võng, cần đo lại trên tay riêng|
|[nimiCurtis/so101_ros2](https://github.com/nimiCurtis/so101_ros2)|Cầu ROS 2, kiểm tên joint và dependency|
|[adsade5/so101-ros2-tactile-guard](https://github.com/adsade5/so101-ros2-tactile-guard)|Phản hồi xúc giác, cần phần cứng bổ sung|
|[rxceed/lerobot-so101-smolvla-pick-and-place](https://github.com/rxceed/lerobot-so101-smolvla-pick-and-place)|SmolVLA gắp đặt, [data](https://huggingface.co/datasets/rxceed/so101-smolvla-persepsi-robot) và [model](https://huggingface.co/rxceed/smolvla-so-101-pick-and-place)|
|[zwaneiz/so101-vla-pickplace](https://github.com/zwaneiz/so101-vla-pickplace)|Thử tuân thủ câu lệnh khi có hai đĩa trong sim|
|[Daevin04/SO101-Robotic-Arm-RL](https://github.com/Daevin04/SO101-Robotic-Arm-RL)|RL curriculum học gắp trong mô phỏng. Liên kết trả lỗi 404 khi kiểm tra ngày 26/12/2026|
