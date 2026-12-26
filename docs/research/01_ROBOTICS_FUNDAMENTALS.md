# 01 · Từ dự đoán trên ảnh đến hành động có hậu quả

Một bộ phân loại nhìn ảnh và trả nhãn “khối đỏ”. Cánh tay còn phải biết khối ở đâu so với đế, kẹp đang mở bao nhiêu, đường tới khối có vướng thành hộp không và sau khi nhấc, khối còn nằm giữa hai má kẹp không. Mỗi quyết định thay đổi ảnh tiếp theo. Vì vậy độ chính xác trên từng ảnh chỉ đánh giá được một mắt xích.

## Bản đồ khái niệm

Robot là hệ vật lý cảm nhận và hành động theo chương trình. Cơ cấu thao tác (manipulator) thay đổi vị trí hoặc hướng dụng cụ qua các khớp. Cánh tay (robotic arm) SO-101 thường gắn cố định. Robot di động (mobile robot) còn dịch chuyển đế. Xe chở tay máy cần thêm định vị và biến đổi giữa đế và bản đồ. Thao tác khéo léo (dexterous manipulation) đòi hỏi kiểm soát nhiều tiếp xúc, chẳng hạn xoay vật trong tay. Một bậc kẹp giới hạn khả năng này.

Robot công nghiệp phục vụ quy trình sản xuất. Ứng dụng cộng tác đòi hỏi đánh giá rủi ro khi cùng người chia sẻ không gian. Chưa có bằng chứng ở đây rằng kit giáo dục đạt chuẩn đó. Tự chủ là thuộc tính của nhiệm vụ cụ thể. Một chu trình gắp tự động vẫn có thể cần người đặt lại vật sau thất bại.

AI hiện thân (embodied AI) nhấn mạnh quan hệ giữa cơ thể, cảm nhận và hành động. Physical AI thường nhấn mạnh thế giới vật lý và các ràng buộc của nó. Học robot (robot learning) dùng dữ liệu để cải thiện một bộ phận như nhận thức, mô hình động lực hoặc chính sách. Một tay máy chạy quỹ đạo định trước vẫn là robot.

## Từ linh kiện đến dấu hiệu lỗi

| Thành phần SO-101 | Đầu vào → đầu ra và liên kết | Khi có lỗi |
|---|---|---|
| Đế và kẹp bàn (base, clamp) | Mặt bàn chịu phản lực → mốc cố định cho khớp 1 | Đế trượt làm sai ngoại chuẩn dù ảnh rõ |
| Khâu (link) | Truyền tải và biến đổi hình học giữa hai khớp | Nứt hoặc võng gây sai số phụ thuộc tải |
| Khớp quay (joint) | Cho phép chuyển động tương đối theo một trục | Kẹt làm sai lệch giữa đích và góc đo |
| Bộ chấp hành (actuator), ở đây là servo | Điện và đích góc → mô-men lên khâu | Mất lực giữ hoặc rung |
| Bộ truyền (transmission) | Bánh răng đổi tốc độ và mô-men | Độ rơ khi đảo hướng |
| Bộ mã hóa (encoder) | Góc trục → số đếm cho phản hồi | Bước nhảy phi lý hoặc lệch gốc |
| Bộ điều khiển servo | Sai lệch vị trí → tín hiệu công suất | Dao động hoặc đáp ứng chậm |
| Bo giao tiếp | USB máy chủ ↔ bus nối tiếp | Cả nhóm ID mất phản hồi |
| Đường truyền chung (bus) | Gói có địa chỉ ↔ servo | Trùng ID hoặc đứt dây ảnh hưởng nhiều khớp |
| Nguồn (power supply) | Cấp điện cho bus và servo | Sụt áp, khởi động lại khi chịu tải |
| Dụng cụ cuối (end-effector), ở đây là kẹp (gripper) | Khớp 6 đổi độ mở → tiếp xúc với vật | Vật trượt dù góc đạt đích |

## Đọc một chuyển động

Vị trí p tính bằng m, hướng R mô tả các trục của dụng cụ. Góc q dùng radian trong mô hình. Tốc độ góc xấp xỉ Δq/Δt, gia tốc là biến thiên tốc độ trên thời gian. Lực F tính bằng N, mô-men τ = r × F tính bằng N·m. Ví dụ giả lập, vật 0,1 kg cách trục ngang 0,2 m gây mô-men tĩnh 0,1962 N·m khi tay đòn vuông góc trọng lực. Chưa tính khối lượng tay, gia tốc và ma sát. Tải hữu ích (payload) cần xét toàn bộ các yếu tố này.

Tầm với (reach) thường là khoảng cách cực đại theo quy ước đo. Không gian làm việc (workspace) là tập điểm hoặc tư thế khả thi. Điểm với tới được bằng đầu kẹp nằm ngang có thể không tới được khi kẹp phải chúc xuống. Năm khớp định vị dụng cụ cho tối đa năm hướng thay đổi tư thế độc lập. Khớp thứ sáu đổi độ mở. Xem [bảng trục](02_HARDWARE_ANALYSIS.md).

Độ phân giải là bước có thể phân biệt. Độ đúng (accuracy) xét khoảng cách tới chuẩn. Độ chụm (precision) xét độ phân tán. Độ lặp lại (repeatability) là độ chụm khi lặp cùng điều kiện. Nếu mọi lần đều lệch phải 8 mm với độ phân tán nhỏ, ưu tiên kiểm tra hệ tọa độ trước khi huấn luyện lại.

## Vòng phản hồi dưới góc nhìn Python

~~~python
# Mô phỏng vô hướng, mỗi bước tiến 1/4 khoảng cách còn lại
q, goal = 0., 1.
for k in range(4):
    error = goal - q
    q += 0.25 * error
    print(k, q)
~~~

Sau 4 bước, sai số còn 0,75⁴ ≈ 0,3164. Trong thực tế, độ trễ từ lấy ảnh tới tác động (latency) làm bộ điều khiển dựa vào trạng thái cũ. Tần số cập nhật là số lần cập nhật mỗi giây. Chạy song song có thể tăng thông lượng nhưng vẫn trả ảnh cũ. Hãy đo cả tuổi ảnh lẫn chu kỳ lệnh.

**Bài nghiên cứu nhỏ.** Trong mô phỏng, thay sai số hiện tại bằng sai số trễ vài bước. So sánh độ vượt đích và thời gian ổn định ở cùng hệ số. Đây là cách tách lỗi điều khiển khỏi lỗi nhận diện.

**Đối chiếu 26/12/2026** · [Seeed, cơ cấu và bus](https://wiki.seeedstudio.com/robotics/soarm_physical_ai_course_chapter_4/) và [Seeed, 5 khớp và kẹp](https://wiki.seeedstudio.com/robotics/soarm_sim2real_vla_chapter_4/) có độ tin cậy cao về cấu hình tham chiếu. [Modern Robotics, không gian cấu hình](https://modernrobotics.northwestern.edu/nu-gm-book-resource/10-1-overview-of-motion-planning/) là nguồn học thuật. Tính toán và chẩn đoán ở đây là ví dụ suy luận.
