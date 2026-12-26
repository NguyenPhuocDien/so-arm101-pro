# Trạm thu data SO-ARM101 Pro

## Ai làm gì

| Người | Mở file | Khi nào |
|---|---|---|
| Kỹ thuật viên | `SETUP_THIET_BI.bat` | Một lần, hoặc khi đổi tay, camera, vị trí camera |
| Người thu data | `THU_DATA.bat` | Mỗi buổi thu |
| Người tập dùng | `THU_DATA.bat --sim` | Không cần thiết bị |

**Setup** tự nhận tay theo serial và điện áp, hướng dẫn calib, hỏi camera nào là `front` / `wrist`, rồi khóa hồ sơ trong `data/station/`.
**Người thu** chỉ: Kết nối → chọn việc, nhập tên → bật điều khiển → `Space` thu / dừng → `1` thành công, `2` thất bại, `Backspace` bỏ. `Esc` là dừng khẩn (tay nhả lực và có thể rơi).

Trạm từ chối chạy nếu sai điện áp, thiếu tay, thiếu camera hoặc calib hỏng; cảnh báo nếu camera bị xê dịch.

## Data được lưu

`data/raw/<việc>/<ngày_giờ>/` (data gốc, không sửa):

| Mục | Nội dung |
|---|---|
| `observation.images.front`, `.wrist` | Video RGB 640×480, 30 hình/giây |
| `observation.state` | 6 góc thật của Follower (độ; kẹp 0 đến 100) |
| `action` | 6 góc đích đã gửi: đáp án để model học |
| `task` | Câu tiếng Anh mô tả việc |
| `info.*` | Giờ chụp thật, độ trễ từng camera, dòng điện motor, mã lượt. Model không dùng |
| `keyframes/` | Ảnh PNG 1 ảnh/giây/camera, để gán nhãn vật hoặc train thị giác |
| `labels.jsonl` | Thành công / thất bại, vị trí vật, người thu, nguồn điều khiển, cảnh báo |
| `session.json` | Calib, camera, phiên bản LeRobot của buổi thu |

Leader và agent MCP cùng ghi qua một trạm nên cùng một định dạng. Thêm việc mới: sửa `config/tasks.json`.

## Từ data tới model

```powershell
.\.venv-ai\Scripts\python.exe -m so101.collection.build_dataset pick_cube      # lọc và gộp vào data\ready
.\.venv-ai\Scripts\python.exe -m so101.collection.check_dataset TEN_DATASET
.\.venv-ai\Scripts\python.exe -m so101.collection.train_act TEN_DATASET
```

Bắt đầu với 1 việc, 50 lượt thành công = 5 vị trí × 10 lượt. Không gộp được data của hai lần calib khác nhau.

## Agent MCP

Khai báo `so101.mcp_servers.collector` (cách khai báo ở đầu `src/so101/mcp_servers/collector.py`). Agent chỉ điều khiển được khi người vận hành chọn "Để agent AI điều khiển".

## Data tốt

Vật luôn thấy rõ trong ảnh; camera, đèn, nền cố định; không có tay người trong khung hình; động tác trọn vẹn, không do dự; đổi vị trí vật có chủ đích.

Nguồn: [LeRobot](https://huggingface.co/docs/lerobot/il_robots), [Seeed](https://wiki.seeedstudio.com/robotics/soarm_physical_ai_course_chapter_12/), [Hugging Face](https://huggingface.co/blog/lerobot-datasets), [DROID](https://droid-dataset.github.io/droid/the-droid-dataset), [BridgeData V2](https://rail-berkeley.github.io/bridgedata/).
