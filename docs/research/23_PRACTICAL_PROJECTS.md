# Phòng thực hành ngoại tuyến

Mỗi hàng là một dự án tăng dần. [labs.py](examples/labs.py) chứa hạt nhân Python và dữ liệu thử, danh sách kết quả [ở đây](benchmarks/offline.txt). Chạy từ thư mục tài liệu bằng **python examples/labs.py** với NumPy. Mỗi dự án có thể mở rộng thành thư mục Pxx gồm input chứa manifest hoặc log, src cho hàm, tests cho ca lỗi và report cho kết quả. Không cần nối tay. Ảnh và log thay thế phần cứng cho đến khi hoàn tất chương 27.

|Dự án và kiến thức|Đầu vào → các bước → đầu ra Python|Tiêu chí và lỗi cần thử|Mở rộng và thiết bị|
|---|---|---|---|
|01 Hardware Inspector|ảnh → ghi nhãn → inspect_manifest(names)|liệt kê thiếu, không tự đoán nguồn|đối chiếu BOM thật|
|02 Joint State Visualizer|dãy q → spark(values) → đồ thị|giữ thứ tự, thử hằng số và NaN trước vẽ|thêm 6 kênh với Matplotlib|
|03 Teleoperation Monitor|ghép đúng timestamp → gap(a,q)|kiểm sai lệch từng khớp, tráo hai cột để bắt lỗi|so log hai tay|
|04 Trajectory Recorder|dict → encode(s) → đọc JSON|round-trip đúng, từ chối NaN|thêm index và ghi Parquet|
|05 Camera Calibration|điểm đã biết → project(P,K) → so pixel|tâm đúng, loại Z âm, đo reprojection RMS|OpenCV và bảng chuẩn, xem 17|
|06 Object Localization|mask → locate(mask,z,K) → xyz|tâm đối xứng ra đúng trục, thử mask rỗng|detector và camera hiệu chỉnh|
|07 Simulated Pick and Place|chuỗi sự kiện → simulate(events)|chỉ nhả sau khi giữ và chuyển, đây là FSM|thay bằng tiếp xúc MuJoCo|
|08 Dataset Explorer|sample.json → counts(r)|tổng shard bằng 2719, không gán cho toàn tập|chạy check_sample.py với Parquet|
|09 BC|ma trận đặc trưng → fit_bc(x,y) → W|kiểm hồi quy trên dữ liệu giả, tách episode thật|thêm encoder ảnh, so MAE|
|10 ACT|chuỗi → chunk(y,k) → cửa sổ|không vượt episode, kiểm K và padding|[forward PyTorch](examples/act_shapes.py), sau đó train|
|11 Depth Manipulation|RGB + Z → privileged(rgb,depth)|kiểm shape, che pixel mất depth|thử teacher-only, so theo 18|
|12 VLA|hai câu → hai dự đoán → changed(...)|phải đúng cả cặp, loại policy cố định|thay nhãn giả bằng SmolVLA, chương 15|

## Từ P10 tới một lần train thử

Mẫu **chưa chạy**, chỉ cho môi trường LeRobot v0.4.4 đã chuẩn bị, có sẵn dataset train v3 cục bộ và trọng số backbone trong cache. Dành riêng validation/test ngoài thư mục train. Kiểm tra lerobot-train --help với đúng tag. Ví dụ dùng CPU và số bước nhỏ chỉ để bắt lỗi schema. Không kết nối thiết bị.

```bash
HF_HUB_OFFLINE=1 lerobot-train --dataset.repo_id=local/cube_train \
  --dataset.root=/path/to/cube_train --policy.type=act \
  --policy.device=cpu --policy.push_to_hub=false --wandb.enable=false \
  --steps=10 --batch_size=2 --num_workers=0 --output_dir=outputs/cube_smoke
```

Nếu loader báo video, thử giải một khung AV1 trước. Nếu thiếu cache, dừng kiểm tra tài nguyên. Khi batch hợp lệ, thử overfit một episode rồi mới tăng ngân sách. Để lưu checkpoint cho thử nghiệm dài, đặt save_freq phù hợp. Lưu config, stats, processor và seed, dùng validation chọn checkpoint rồi khóa trước test. Không dùng lệnh record để thử inference ngoại tuyến.
