# 10 · Giải phẫu một bộ dữ liệu công khai

[VERIFIED] Ngày 26/12/2026, đối chiếu [thẻ của ProxyCausal/pick_and_place_SO101](https://huggingface.co/datasets/ProxyCausal/pick_and_place_SO101), [API](https://huggingface.co/api/datasets/ProxyCausal/pick_and_place_SO101), [info](https://huggingface.co/datasets/ProxyCausal/pick_and_place_SO101/blob/05c20671f95e388735ef9a2921ffbdbd3de17176/meta/info.json), [stats](https://huggingface.co/datasets/ProxyCausal/pick_and_place_SO101/blob/05c20671f95e388735ef9a2921ffbdbd3de17176/meta/stats.json), [tasks](https://huggingface.co/datasets/ProxyCausal/pick_and_place_SO101/blob/05c20671f95e388735ef9a2921ffbdbd3de17176/meta/tasks.parquet) và [shard đầu](https://huggingface.co/datasets/ProxyCausal/pick_and_place_SO101/blob/05c20671f95e388735ef9a2921ffbdbd3de17176/data/chunk-000/file-000.parquet). Các đường tải dùng main, API trả SHA 05c20671f95e388735ef9a2921ffbdbd3de17176. Tin cậy cao cho số liệu lưu, chưa kiểm chứng thiết bị tác giả.

* Chủ bộ dữ liệu ProxyCausal, giấy phép theo card Apache-2.0. API usedStorage = 22.311.756 byte, không phải kích thước RAM khi giải mã. Robot tự khai so101_follower, chưa rõ SKU. Phiên bản định dạng v3.0 không xác định tag thư viện thu.
* 12 episode, 5.424 frame, 30 FPS, 180,8 giây danh định, train 0:12. Một chỉ dẫn **Grab the eraser**. Tên repo có pick_and_place nhưng chỉ dẫn không quy định điểm thả.
* Một stream observation.images.front [480,640,3], video AV1 yuv420p 30 FPS, không audio, không depth, không wrist. Đã kiểm tra metadata và giải mã khung đầu bằng FFmpeg. Không có pixel trong hàng Parquet này.

## Schema

Theo [DEFAULT_FEATURES](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/datasets/utils.py#L73) và [LeRobotDataset](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/datasets/lerobot_dataset.py#L1189), mặc định có timestamp float32 theo giây, frame_index trong lượt, episode_index, index toàn cục và task_index tra bảng, bốn chỉ số int64. Schema ghi [1] cho các trường đơn. observation.state và action là float32[6] trong bộ này. Ảnh, state và action phụ thuộc features khai báo. next.reward, next.done, success không có ở đây. Không coi thiếu là 0.

[V2.1 và v3.0](https://huggingface.co/docs/lerobot/v0.5.0/lerobot-dataset-v3) được so sánh theo tài liệu chuyển đổi, không dùng API 0.5 cho truy vết 0.4.4. V2.1 tách tệp theo episode. V3 gom nhiều episode trong các tệp phân mảnh (shard), nhóm tệp theo chunk. meta/episodes chứa chỉ mục Parquet để tìm đoạn dữ liệu và offset video. Loader dịch timestamp trong lượt sang thời điểm trong MP4. meta/tasks.parquet ánh xạ chỉ dẫn. info.json mô tả cấu trúc, stats.json mô tả phân phối. Kích thước mục tiêu cho tệp trong info không phải dung lượng tải thực tế.

## Mẫu thật và kiểm tra bằng Python

[EXPERIMENT-VERIFIED] Dùng PyArrow đọc 2.719 dòng đầu tệp file-000.parquet, SHA-256 e2e2ac9f52702772359362df97a07f67cf838b9c8954697ca6da81394c1833e2. [Mẫu đầy đủ](datasets_metadata/sample.json) có năm trường đơn cùng bằng 0 tại hàng đầu. Hai cột cuối lấy từ stats toàn tập, làm tròn.

|Chỉ số và ý nghĩa|state đầu|action đầu|state μ ± σ|action μ ± σ|
|---|---:|---:|---:|---:|
|0 xoay vai|−1,785|−1,403|0,72 ± 21,70|0,48 ± 21,91|
|1 nâng vai|−90,655|−90,540|−19,29 ± 53,40|−20,02 ± 52,57|
|2 gập khuỷu|100|100|21,80 ± 60,75|19,66 ± 61,22|
|3 gập cổ tay|48,980|18,893|54,44 ± 30,56|54,52 ± 30,83|
|4 xoay cổ tay|−2,808|−3,136|−1,79 ± 13,17|−1,83 ± 13,21|
|5 độ mở kẹp|0|44,435|22,21 ± 18,73|20,81 ± 20,27|

Các tên theo features.names. Không gán đơn vị độ hoặc mm từ giá trị 100. Tại hàng đầu, độ lệch kẹp 44,435 lớn dù khuỷu trùng khớp. Trong episode 0 không cặp nào trong 476 cặp có vector action bằng chính xác state kế tiếp. Kiểm tra này bác bỏ đẳng thức số học trên mẫu, không suy ra độ trễ servo. [Đường ghi](06_LEROBOT_SOURCE_CODE_ANALYSIS.md) cho biết nhãn có thể đến từ leader hoặc policy, còn nguồn cụ thể của bộ này [UNKNOWN] do thiếu script và config lúc thu.

![Vị trí và nhãn hành động của episode 0](figures/episode0.png)

Sáu ô đầu so sánh quan sát và nhãn. Hai ô cuối cho thấy độ lệch kẹp và phân bố nhãn kẹp của shard. Số hàng theo episode 0–5 trong tệp lần lượt là 477, 417, 503, 414, 435, 473. Episode 0 có 15,9 s danh định, mean absolute gap kẹp 3,492 đơn vị lưu. Không có đồng hồ phơi sáng hay log mục tiêu cuối để tính độ lệch đồng bộ và sai số bám thật.

Tái lập với [script ngoại tuyến](datasets_metadata/check_sample.py) trong môi trường có NumPy, PyArrow, Matplotlib. Từ thư mục tài liệu, gọi `python datasets_metadata/check_sample.py /path/to/file-000.parquet` với đúng shard đã kiểm hash. Script ghi lại hình và sample.json. Không cần video.

### Kiểm tra độc lập luồng ảnh

[EXPERIMENT-VERIFIED] [MP4 đầu tiên](https://huggingface.co/datasets/ProxyCausal/pick_and_place_SO101/blob/main/videos/observation.images.front/chunk-000/file-000.mp4) có SHA-256 d8c5c227794da50b49b2f3251471c570328251a7daa6b97c4e86f880cd6d6a2c. FFprobe báo start_time=0, 2.719 khung AV1. Khi giải mã khung đầu thành RGB24, 921.600 byte, bốn pixel đầu hàng trên cùng là [[119,101,98],[120,102,99],[123,105,102],[128,110,107]]. Đây là mẫu pixel sau giải mã, không xác nhận thời điểm phơi sáng so với thời điểm đọc servo. Không phân phối lại video.

```bash
ffmpeg -loglevel error -i file-000.mp4 -frames:v 1 -f rawvideo -pix_fmt rgb24 - | od -An -tu1 -N12
```
