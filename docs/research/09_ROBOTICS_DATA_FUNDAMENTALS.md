# 09 · Từ ảnh đơn tới quỹ đạo

Trong phân loại ảnh, đổi thứ tự mẫu thường vẫn giữ nguyên ý nghĩa nhãn. Khi robot hạ kẹp rồi nâng vật, hai ảnh gần giống nhau có thể cần lệnh ngược chiều. Thứ tự thời gian, lịch sử và ý định trở thành dữ kiện quyết định.

## Từ vựng qua một lần gắp

* **Môi trường (environment)** gồm robot, bàn, vật và các tương tác. Trạng thái (state) sₜ đủ để mô tả diễn biến theo mô hình đã chọn. Quan sát (observation) oₜ là thông tin cảm biến cho phép tiếp cận. Một vector mang tên observation.state có thể chỉ chứa sáu vị trí và thiếu vận tốc, ma sát hay trạng thái tiếp xúc.
* **Nhiệm vụ (task)** quy định mục tiêu, chẳng hạn vật nằm trong hộp. Chỉ dẫn (instruction) là cách mô tả bằng ngôn ngữ. Hai câu có thể cùng mục tiêu. Chính sách (policy) ánh xạ lịch sử quan sát và chỉ dẫn sang phân phối hành động.
* **Hành động (action)** là quyết định ở giao diện đã chọn. Mục tiêu sáu khớp có thể bị giới hạn rồi mới đổi sang tick thành lệnh động cơ (motor command). Nhãn mô phỏng hành vi là lựa chọn của người dạy, có thể có nhiều lựa chọn hợp lệ. Phần thưởng (reward) đánh giá kết quả hoặc bước đi, không chỉ ra duy nhất nên chọn hành động nào.
* **Khung (frame)** là một hàng lấy mẫu có mốc thời gian (timestamp). Chuyển tiếp (transition) thường gồm (oₜ,aₜ,rₜ,oₜ₊₁,done). Không ghép bước cuối của lần thử này với bước đầu lần sau.
* **Lượt (episode)** có ranh giới reset hoặc kết thúc. Quỹ đạo (trajectory) là chuỗi diễn biến, có thể chỉ là đoạn trích. Một lần làm mẫu (demonstration) là quỹ đạo do người hoặc hệ chuyên gia tạo ra. Một episode do policy tự chạy thất bại vẫn là episode. Dataset chứa nhiều lượt cùng metadata.

## Dữ liệu đến từ đâu?

[CODE-VERIFIED] Hai dòng đầu và cách ghép ảnh dựa trên [mã v0.4.4](06_LEROBOT_SOURCE_CODE_ANALYSIS.md). Các dòng khác mô tả thiết kế khả dĩ [PROPOSED], chưa xác nhận phụ kiện thực tế. Kích thước và kiểu dưới đây là biểu diễn lưu đề xuất trừ trường hợp chương 10.

|Nguồn|Biểu diễn, hệ quy chiếu|Thời điểm và lưu trữ|Sai số, cách dùng|
|---|---|---|---|
|Leader và người dạy|float32[6], tọa độ khớp đã hiệu chuẩn|lúc đọc bus từng vòng, Parquet|run tay, sai zero, cung cấp nhãn sau processor|
|Follower và encoder|tick nguyên → float32[6] theo mode khớp|đọc trước lệnh, Parquet|rơ cơ khí, lượng tử hóa, cung cấp quan sát|
|RGB ngoài hoặc cổ tay|uint8[H,W,3], pixel từng camera|nhịp camera riêng, MP4 theo stream nếu bật video|trễ, mờ, che khuất, cần nội ngoại chuẩn và kiểm tra RGB/BGR|
|Depth tùy chọn|float32[H,W] mét nếu đã xác minh scale, hệ camera|thời điểm chụp, lưu riêng không nén mất dữ liệu|điểm khuyết, phản xạ, cần mask và đăng ký với RGB|
|Lực tùy chọn|float32[3] N, hệ cảm biến|đồng hồ riêng, bảng theo thời gian|trôi zero, cần tare và biến đổi hệ trước khi phát hiện tiếp xúc|
|Mô phỏng|pose, tiếp xúc, reward tùy task|tick mô phỏng, bảng theo bước|chênh lệch động lực học, không coi là đo trên máy thật|
|Ngôn ngữ|string và task_index|theo lượt hoặc đoạn, bảng task|mơ hồ, kiểm tra bằng rubric thành công|

## Cửa sổ học

[PROPOSED] Ví dụ giả lập ở 30 Hz, dùng 2 quan sát gần nhất, dự báo chuỗi (action chunk) 12 bước, thực hiện 3 rồi tính lại. Observation horizon = 2, prediction horizon = 12, execution horizon = 3. Khi đó mục tiêu có dạng [B,12,6], phạm vi dự báo danh định 0,4 s và chu kỳ tính lại 0,1 s nếu không trễ. Đây không phải cấu hình mặc định ACT.

~~~python
def window(rows, t):
    if t < 1 or t+12 > len(rows):
        return None
    seg = rows[t-1:t+12]
    if any(r['episode_index'] != seg[0]['episode_index'] or
           r['frame_index'] != seg[0]['frame_index'] + i
           for i,r in enumerate(seg)):
        return None
    return [r['observation.state'] for r in seg[:2]], [r['action'] for r in seg[1:]]
~~~

Hàm minh họa bỏ cửa sổ thiếu. Cách này có thể làm mất giai đoạn thả cuối lượt. Phương án khác là padding kèm mask khi tính loss. Đo riêng sai số quanh thời điểm kẹp và thả để phát hiện mô hình chỉ giỏi đoạn đứng yên.
