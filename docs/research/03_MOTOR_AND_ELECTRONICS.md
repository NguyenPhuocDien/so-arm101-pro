# 03 · Một lệnh góc đi đâu?

Nếu gửi cùng một đích hai lần mà trục đang chịu tải, góc đo ở hai thời điểm có thể khác. Đích là yêu cầu. Phản hồi mới mô tả diễn biến cơ khí.

## Bên trong và bên ngoài servo

Động cơ điện một chiều biến công suất điện thành chuyển động quay. Servo thông minh tích hợp truyền động, cảm biến, điều khiển và giao tiếp. Xét bộ giảm tốc lý tưởng 1:N, tốc độ đầu ra bằng tốc độ đầu vào chia N, mô-men nhân N. Thực tế còn tổn hao. Tỉ số cao có thể khó xoay ngược bằng tay. Đây là lý do leader khác follower. Không nhân tỉ số truyền thêm lần nữa vào góc đã đo tại đầu ra.

Điều chế độ rộng xung (PWM) có thể dùng để điều chỉnh công suất. Với STS3215, máy tính truyền gói nối tiếp. UART mô tả truyền bất đồng bộ, TTL mô tả mức tín hiệu logic. Một đường DATA chia sẻ theo hai chiều luân phiên (half-duplex), kèm VCC và GND. Dây đi nối tiếp qua các servo (daisy chain), các nút cùng nghe trên bus. ID phân biệt nút trong cùng bus. Cả hai tay có thể cùng có ID 1 vì có hai bus riêng. Tốc độ ký hiệu (baud) của bo và servo phải khớp. Chưa đọc cấu hình thực.

## Truy vết theo chức năng

1. Python nhận đích theo tên khớp. Lớp robot ghép trường vị trí với motor, kiểm tra giới hạn nếu được cấu hình.
2. Lớp bus đổi đơn vị theo calibration. Bảng điều khiển (control table) liên hệ tên thanh ghi (register) như `Goal_Position` với địa chỉ và độ dài. Không sao chép địa chỉ giữa các đời servo.
3. Driver đóng gói địa chỉ đích, thao tác và dữ liệu theo giao thức. Checksum giúp phát hiện một số lỗi truyền, không kiểm tra tính hợp lý của góc. Bo USB–serial truyền qua bus. Hoàn thành ghi không chứng minh chuyển động đã xong.
4. Servo so đích với góc phản hồi. Mô hình PID kinh điển có dạng u = Kp·e + Ki·∫e dt + Kd·de/dt. Thành phần tỉ lệ phản ứng tức thời, tích phân bù sai lệch kéo dài, đạo hàm phản ứng tốc độ biến đổi. Đây là trực giác điều khiển, chưa tái dựng thuật toán firmware.
5. Lượt đọc `Present_Position` trả giá trị trục. Đổi về cùng đơn vị và căn thời gian trước khi tính sai số. Xem [truy vết phần mềm](06_LEROBOT_SOURCE_CODE_ANALYSIS.md).

| Đại lượng | Bằng chứng và cách diễn giải |
|---|---|
| Vị trí | Encoder từ tính 12 bit. Phần mềm có thể nhận số đã dịch gốc |
| Điện áp, nhiệt độ, tải | Seeed mô tả phản hồi firmware. Load chưa có đường chuẩn sang N hay N·m |
| Tốc độ, dòng | Có trong tài liệu Feetech A/0 7,4 V. Chưa kiểm chứng trên C018/C047 thực hay trong dataset |
| Điều khiển vị trí | Có trong chuỗi teleoperation. Bám đích phụ thuộc tải và nguồn |
| Cho phép hoặc ngắt lực giữ | Cổng logic cho phép tác động. Tắt có thể khiến tay rơi. Không đồng nghĩa ngắt nguồn |
| Điều khiển tốc độ, dòng, mô-men liên tục | [UNKNOWN] Chưa xác nhận API, firmware và đơn vị trên đúng revision. Đọc được dòng không chứng minh có vòng điều khiển dòng do người dùng đặt |

## Phòng thí nghiệm số đếm

**Phân biệt hai quy ước.** 12 bit cho 4096 mã. Với lượng tử hóa đều một vòng, bước lý tưởng là 360/4096 ≈ 0,08789°. Một cách ánh xạ hai đầu dải sang toàn vòng sử dụng 4095 làm mẫu. Không thay thế lẫn nhau.

**Đối chiếu hai phiên bản.** [SerialMotorsBus._normalize v0.4.4](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/motors/motors_bus.py#L838-L866) đã được đọc trực tiếp. Đoạn lập chỉ mục nhánh main và tag này đều sử dụng trung điểm khoảng và resolution − 1 trong chế độ độ. Ví dụ offline dưới đây giả sử không đảo chiều, không cuộn qua gốc, số sau offset nằm trong khoảng và độ phân giải 4096. Không cộng homing offset lần thứ hai.

~~~python
from math import radians
def inspect_tick(x, lo, hi):
    if not 0 <= lo <= x <= hi <= 4095 or hi == lo:
        raise ValueError("Kiểm tra dải hoặc điểm cuộn")
    t = (x-lo)/(hi-lo)
    deg = (x-(lo+hi)/2)*360/4095
    return dict(signed=200*t-100, opening=100*t,
                deg=deg, rad=radians(deg))
print(inspect_tick(2500, 1000, 3000))
~~~

Mẫu giả lập cho 50 trên thang đối xứng hoặc 75 trên thang mở kẹp, tương ứng 43,96° nếu chọn chế độ độ. Với đảo chiều phần mềm ở chế độ chuẩn hóa, đổi dấu giá trị đối xứng hoặc lấy 100 trừ phần trăm. Nghịch đảo lý tưởng cho thang đối xứng là lo + (a+100)(hi−lo)/200. Việc ép kiểu số nguyên mất thông tin. Mốc này không tự đồng nhất với gốc mô hình CAD.

**Nghiên cứu.** Vẽ phân bố sai số đích–đo theo hướng chuyển động trên log đã lưu. Sai số tăng sau khi đổi hướng gợi ý độ rơ, sai số tỉ lệ tốc độ cũng có thể tới từ lệch timestamp. Dịch chuỗi thời gian trước khi quy lỗi cơ khí.

**Nguồn 26/12/2026.** [Seeed, bus và trường phản hồi](https://wiki.seeedstudio.com/robotics/soarm_physical_ai_course_chapter_4/), [Feetech STS3215 A/0](https://www.feetechrc.com/Data/feetechrc/upload/file/20200611/6372749961523760249976542.pdf) có độ tin cậy cao trong phạm vi model nêu tên. [LeRobot MotorsBus v0.4.4](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/motors/motors_bus.py#L838) có độ tin cậy cao về chuyển đổi phần mềm. Chưa chốt bảng thanh ghi, checksum và firmware của bộ đang sở hữu.

[CODE-VERIFIED] [Feetech v0.4.4](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/motors/feetech/feetech.py#L44) khai báo POSITION, VELOCITY, PWM và STEP. [SOFollower](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/robots/so_follower/so_follower.py#L160) chọn POSITION và ghi hệ số P/I/D 16/0/32. Đây là giá trị thanh ghi trong code, không phải khuyến nghị chỉnh servo. Khi cấu hình max_relative_target, hàm gửi đọc vị trí hiện tại rồi giới hạn đích trước khi ghi. Một lần gọi connect có thể kéo theo cấu hình phần cứng.

### Đối chiếu bổ sung ở driver v0.4.4

[CODE-VERIFIED] Trong [bảng Feetech](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/motors/feetech/tables.py#L75-L91), mô hình sts3215 được [ánh xạ](https://github.com/huggingface/lerobot/blob/v0.4.4/src/lerobot/motors/feetech/tables.py#L180-L190) sang họ STS/SMS với resolution 4096. Để đọc log ngoại tuyến, cặp số sau là địa chỉ và số byte theo phần mềm.

|Tên|Địa chỉ|Byte|Ý nghĩa|
|---|---:|---:|---|
|Goal_Position|42|2|Đích vị trí|
|Present_Position|56|2|Phản hồi góc|
|Present_Velocity|58|2|Vận tốc do firmware báo|
|Present_Load|60|2|Chỉ báo tải|
|Present_Voltage|62|1|Phản hồi điện áp|
|Present_Temperature|63|1|Phản hồi nhiệt độ|
|Present_Current|69|2|Phản hồi dòng|

Việc driver liệt kê trường chưa chứng minh firmware từng lô trả đúng đơn vị. Đừng diễn giải dữ liệu thô như V, A hay °C trước khi có tài liệu đúng revision. Không ghi các trường phản hồi. Trong luồng quan sát mặc định của SOFollower chỉ có Present_Position được lấy từ bảng này.
