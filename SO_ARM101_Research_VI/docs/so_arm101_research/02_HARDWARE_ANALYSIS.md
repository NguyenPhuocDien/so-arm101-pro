# 02 · Nhận dạng trước khi cấp nguồn

[VERIFIED] Ảnh cho thấy tờ giới thiệu **LeRobot AI Arm Kit SO-ARM101 Pro** của Seeed Studio và Hugging Face. [UNKNOWN] Ảnh không cho thấy nhãn SKU, servo, bộ nguồn hay linh kiện thực tế. Dòng tương thích reComputer Mini J4012 Orin NX 16GB chỉ xác nhận tuyên bố trên tờ in. Không có Jetson trong các danh mục đóng gói bên dưới.

## So sánh theo hai chiều

SO-100 và SO-101 là các đời thiết kế. Standard và Pro chỉ cấu hình thương mại. Motor Kit, Bundle và Assembled chỉ phạm vi hàng bán. Không thể suy cả ba từ chữ Pro.

| Thiết kế | Cơ cấu và nguồn tham chiếu | Phần mềm, nâng cấp |
|---|---|---|
| SO-100 | Thiết kế trước, cách đi dây và lắp leader khác. Chưa chốt BOM từng bản | Seeed ghi nhận dùng chung mã với SO-101. Giữ hồ sơ hiệu chuẩn riêng |
| SO-101 | Leader có ba tỉ số, lắp không cần tháo bánh răng, cải thiện đường dây | LeRobot, tệp in, URDF và MJCF. Chọn đúng quy ước gốc |
| Standard | Wiki ghi hai nguồn 5 V, cấu hình follower STS3215 7,4 V 1:345 | Không đổi sang nguồn Pro khi còn servo khác điện áp |
| Pro | Leader dùng nguồn 5 V và follower 12 V theo Wiki. Năm khớp tay + một khớp kẹp mỗi bên | Thêm camera qua máy chủ. Kiểm tra lại ngoại chuẩn khi thay giá đỡ |

[UNKNOWN] Chưa có số liệu đo chung về độ lặp, tải động, tầm với và vùng làm việc theo hướng kẹp cho đúng sản phẩm người dùng. Không gán thông số SO-100 cho Pro. Giá Standard và SO-100 cùng thời điểm chưa xác minh. Danh mục 2026 dùng tên Basic cho 114993666. Cần đối chiếu đơn hàng để khẳng định tương ứng Standard ở từng thị trường.

## Danh mục vật tư (BOM) theo tùy chọn

| Hàng bán | Thành phần theo tài liệu hãng | Điểm kiểm tra |
|---|---|---|
| Pro Motor Kit 114993667 | 12 servo Feetech, 2 bo Servo Driver Board for LeRobot, 8 trụ và 8 vít, 2 cáp USB-C, 2 dây DC pigtail, 4 kẹp cố định, một bộ dây nguồn đa đầu mỗi loại 5 V và 12 V | Không có khung in hoặc camera. Kiểm tra nhãn adapter riêng. Giá hiển thị 249,90 USD |
| Bộ khung 114993668 | Catalog tách riêng phần khung | Xác minh phiên bản tệp in và lỗ lắp trước thay thế |
| Pro Unassembled Bundle, lựa chọn mặc định | Bộ motor ở trên, 12 chi tiết leader, 11 follower, 12 chi tiết kẹp cố định, 1 camera USB 32 × 32 mm | Tùy chọn khi đặt hàng có thể thay đổi. 32 × 32 là kích thước module |
| Pro Assembled 100046482 | Hai tay đã ráp, FAQ ghi có camera, trang nêu BusLinker V3.0, hai loại nguồn và hai dây USB-C | 299 USD niêm yết, trang hiển thị 269,10 USD sau giảm. Không suy revision bo cho bộ rời |

Bo chuyển USB sang bus servo, dây DC mang nguồn, dây USB cần truyền dữ liệu, trụ/vít giữ bo, kẹp giữ đế. Thay bo phải so giao thức, sơ đồ chân, điện áp và khả năng cấp dòng. Thay servo phải khớp mã, điện áp, truyền động, hình học và bảng thanh ghi. Chưa xác nhận hãng OEM từng dây, camera và vật tư cơ khí. Camera chiều sâu, cảm biến lực và máy tính là thiết bị bổ sung chưa có bằng chứng đi kèm.

### Bản đồ khớp

~~~mermaid
flowchart TD
 A[Đế cố định] --> B[1 Xoay vai]
 B --> C[2 Nâng vai]
 C --> D[3 Gập khuỷu]
 D --> E[4 Gập cổ tay]
 E --> F[5 Xoay cổ tay]
 F --> G[6 Má kẹp động]
 F --> H[Mốc dụng cụ cố định trên cổ tay]
~~~

Mũi tên biểu diễn quan hệ cha–con cơ khí rút gọn. Đầu vào là góc khớp, đầu ra là tư thế dụng cụ và độ mở. Mốc cố định giải thích vì sao điều khiển má kẹp không bổ sung một trục tư thế cho cổ tay.

| ID mặc định, tên | Tác động | Leader STS3215 7,4 V | Follower Pro 12 V | Giới hạn URDF follower mới, rad |
|---|---|---|---|---|
| 1 shoulder_pan | Quét phương ngang cả tay | C044 1:191 | 1:345 | −1,91986 … 1,91986 |
| 2 shoulder_lift | Nâng hạ toàn bộ phần xa | C001 1:345 | 1:345 | −1,74533 … 1,74533 |
| 3 elbow_flex | Thay đổi tầm vươn | C044 1:191 | 1:345 | −1,69 … 1,69 |
| 4 wrist_flex | Đổi độ chúc kẹp | C046 1:147 | 1:345 | −1,65806 … 1,65806 |
| 5 wrist_roll | Xoay hướng hai má | C046 1:147 | 1:345 | −2,74385 … 2,84121 |
| 6 gripper | Quay má động | C046 1:147 | 1:345 | −0,174533 … 1,74533 |

[CODE-VERIFIED] Tệp URDF bên dưới dùng trục +Z **cục bộ** cho cả sáu khớp quay. Chiều dương theo quy tắc bàn tay phải, chiều âm ngược lại. Phải nhân phép quay gốc từng khớp để đưa trục về đế. Các giới hạn là tham số mô phỏng, không phải biên cơ khí hay ngưỡng điều khiển an toàn. Tín hiệu phần mềm có thể là đơn vị chuẩn hóa hoặc độ tùy cấu hình. Chưa biết chiều đếm encoder, biên thực hay mã C018/C047 trên từng servo 12 V người dùng.

## Các điểm mâu thuẫn cần giữ lại

| Bằng chứng | Kết luận |
|---|---|
| Bảng mô tả Seeed ghi 12 servo 12 V phía follower, danh mục đóng gói ghi 6, sơ đồ HF ghi 6 | Ưu tiên BOM và sơ đồ khớp đồng nhất. Tổng hai tay 12 servo |
| Trang bán nêu 30 kg·cm mỗi khớp, TheRobotStudio mô tả 30 kgf·cm là mô-men kẹt của bản 12 V | Khoảng 2,94 N·m khi kẹt theo tài liệu thiết kế. Không dùng làm mô-men liên tục hoặc áp cho leader |
| Trang bán ghi 12 V 2 A, thiết kế DIY TheRobotStudio đề nghị 12 V 5 A trở lên | [CONFLICTING] Không chọn nguồn thay thế theo một dòng. Xác nhận với Seeed theo SKU, bo, dây và nhãn bộ cấp nguồn thực tế |
| Bảng giá trên cùng trang khác giá mua | Chỉ dùng làm tham khảo, chưa gồm vận chuyển, thuế |
| Cụm “Imitative Reinforcement Learning” trên tờ in | Học bắt chước dùng mẫu hành động, RL dùng mục tiêu lợi ích tích lũy. Chưa có bằng chứng kit kèm một policy đã học hoặc tự tạo reward |

## Hồ sơ bằng chứng · 26/12/2026

- [Seeed Motor Kit](https://www.seeedstudio.com/SO-101-Low-Cost-AI-Arm-Kit-Pro-p-6427.html), [Bundle](https://www.seeedstudio.com/SO-ARM101-Pro-Unassembled-Bundle.html), [Assembled](https://www.seeedstudio.com/SO-101-Assembled-Kit-Pro-p-6691.html), [Catalog 2026](https://files.seeedstudio.com/wiki/wiki-platform/2026_Seeed_Studio_Catalog.pdf#page=64). Tin cậy cao cho mã hàng, vừa cho giá và tùy chọn.
- [Seeed Wiki, bảng L1–F6 và nguồn](https://wiki.seeedstudio.com/lerobot_so100m_new/), [HF SO-101](https://huggingface.co/docs/lerobot/so101), [TheRobotStudio main, BOM và lịch sử](https://github.com/TheRobotStudio/SO-ARM100/blob/main/README.md). Cao về thiết kế tham chiếu.
- [URDF đọc trực tiếp, main](https://github.com/TheRobotStudio/SO-ARM100/blob/main/Simulation/SO101/so101_new_calib.urdf) và [quy ước hiệu chuẩn](https://github.com/TheRobotStudio/SO-ARM100/blob/main/Simulation/SO101/README.md). Cao cho mô hình đã đọc. Nhánh có thể thay đổi.
