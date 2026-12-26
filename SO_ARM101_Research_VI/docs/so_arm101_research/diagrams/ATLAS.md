# 23 sơ đồ đọc cùng các chương

Mũi tên chỉ luồng dữ liệu hoặc phụ thuộc. Ở hình 06 mũi tên đi từ bên gọi tới thành phần được gọi. B là số mẫu, K là chiều dài đoạn.

## 01 · Bản đồ kiến thức

Sơ đồ khái niệm. Xem giải thích và nguồn ở [chương 01](../01_ROBOTICS_FUNDAMENTALS.md).

```mermaid
flowchart TD
  n0["Cơ khí và điện"] --> n1["Góc khớp"]
  n1 --> n2["Động học"]
  n3["Ảnh"] --> n4["Hình học"]
  n4 --> n5["Kế hoạch gắp"]
  n2 --> n5
  n5 --> n6["Điều khiển"]
  n7["Minh họa"] --> n8["Policy"]
  n8 --> n6
```

## 02 · Cấu trúc phần cứng

Sơ đồ khái niệm. Xem giải thích và nguồn ở [chương 02](../02_HARDWARE_ANALYSIS.md).

```mermaid
flowchart TD
  n0["Nguồn theo SKU"] --> n1["Servo"]
  n2["Host USB"] --> n3["Bo nối tiếp"]
  n3 --> n1
  n1 --> n4["Khớp"]
  n5["Camera tùy chọn"] --> n2
```

## 03 · Hai tay

Mô tả rút gọn theo tài liệu hoặc mã. Xem giải thích và nguồn ở [chương 08](../08_TELEOPERATION_AND_CALIBRATION.md).

```mermaid
flowchart TD
  n0["Người"] --> n1["Leader"]
  n1 --> n2["Host ánh xạ"]
  n2 --> n3["Follower"]
  n3 --> n4["Đọc phản hồi"]
  n4 --> n2
```

## 04 · Giao tiếp

Mô tả rút gọn theo tài liệu hoặc mã. Xem giải thích và nguồn ở [chương 03](../03_MOTOR_AND_ELECTRONICS.md).

```mermaid
flowchart TD
  n0["Đích đã kiểm"] --> n1["Driver"]
  n1 --> n2["Gói nối tiếp"]
  n2 --> n3["Thanh ghi"]
  n3 --> n4["Vòng servo"]
  n4 --> n5["Encoder"]
  n5 --> n1
```

## 05 · Ngăn xếp phần mềm

Sơ đồ khái niệm. Xem giải thích và nguồn ở [chương 05](../05_SOFTWARE_ARCHITECTURE.md).

```mermaid
flowchart TD
  n0["Driver"] --> n1["LeRobot"]
  n2["OpenCV"] --> n1
  n1 --> n3["Dataset"]
  n3 --> n4["PyTorch"]
  n4 --> n5["Policy"]
  n5 --> n6["Giám sát"]
```

## 06 · Phụ thuộc module

Mô tả rút gọn theo tài liệu hoặc mã. Xem giải thích và nguồn ở [chương 06](../06_LEROBOT_SOURCE_CODE_ANALYSIS.md).

```mermaid
flowchart TD
  n0["lerobot_record"] --> n1["Robot"]
  n0 --> n2["Teleoperator"]
  n1 --> n3["Motor bus"]
  n2 --> n3
  n0 --> n4["LeRobotDataset"]
```

## 07 · Hiệu chuẩn

Sơ đồ khái niệm. Xem giải thích và nguồn ở [chương 08](../08_TELEOPERATION_AND_CALIBRATION.md).

```mermaid
flowchart TD
  n0["Kiểm tra đúng revision"] --> n1["Đối chiếu ID"]
  n1 --> n2["Mốc zero"]
  n2 --> n3["Biên độ"]
  n3 --> n4["Hồ sơ theo tay"]
  n4 --> n5["Kiểm tra dấu và đơn vị"]
```

## 08 · Teleoperation

Mô tả rút gọn theo tài liệu hoặc mã. Xem giải thích và nguồn ở [chương 08](../08_TELEOPERATION_AND_CALIBRATION.md).

```mermaid
sequenceDiagram
  participant L as Leader
  participant H as Host
  participant F as Follower
  H->>L: Đọc khớp
  L-->>H: Góc và độ mở
  H->>H: Ánh xạ và kiểm tra
  H->>F: Mục tiêu
  H->>F: Đọc khi cần quan sát
  F-->>H: Trạng thái đo
```

## 09 · Thu dữ liệu

Sơ đồ khái niệm. Xem giải thích và nguồn ở [chương 11](../11_DATA_COLLECTION_PROTOCOL.md).

```mermaid
flowchart TD
  n0["Ảnh"] --> n1["Observation"]
  n2["Góc đo"] --> n1
  n1 --> n3["Frame"]
  n4["Lệnh minh họa"] --> n3
  n3 --> n5["Episode"]
```

## 10 · Dataset v3

Mô tả rút gọn theo tài liệu hoặc mã. Xem giải thích và nguồn ở [chương 10](../10_LEROBOT_DATASET_ANALYSIS.md).

```mermaid
flowchart TD
  n0["Metadata"] --> n1["Chỉ mục episode"]
  n1 --> n2["Đoạn Parquet"]
  n1 --> n3["Khoảng video"]
  n2 --> n4["Sample"]
  n3 --> n4
```

## 11 · Quan sát và hành động

Sơ đồ khái niệm. Xem giải thích và nguồn ở [chương 09](../09_ROBOTICS_DATA_FUNDAMENTALS.md).

```mermaid
flowchart TD
  n0["Ảnh t"] --> n1["Policy"]
  n2["State t 6 số"] --> n1
  n1 --> n3["Action t 6 số"]
  n3 --> n4["Động lực học"]
  n5["Ngoại lực"] --> n4
  n4 --> n6["State kế tiếp"]
```

## 12 · Huấn luyện

Sơ đồ khái niệm. Xem giải thích và nguồn ở [chương 12](../12_ROBOT_LEARNING_TAXONOMY.md).

```mermaid
flowchart TD
  n0["Chia episode"] --> n1["Thống kê train"]
  n1 --> n2["Batch"]
  n2 --> n3["Policy"]
  n3 --> n4["Loss"]
  n5["Nhãn"] --> n4
  n4 --> n6["Gradient"]
  n6 --> n3
```

## 13 · Suy luận

Sơ đồ khái niệm. Xem giải thích và nguồn ở [chương 13](../13_ACT_DEEP_DIVE.md).

```mermaid
flowchart TD
  n0["Ảnh và q"] --> n1["Processor"]
  n1 --> n2["Policy"]
  n2 --> n3["Chunk B x K x 6"]
  n3 --> n4["Giải chuẩn hóa"]
  n4 --> n5["Kiểm tra"]
  n5 --> n6["Chấp nhận hoặc chặn"]
```

## 14 · Vòng kín

Sơ đồ khái niệm. Xem giải thích và nguồn ở [chương 05](../05_SOFTWARE_ARCHITECTURE.md).

```mermaid
flowchart TD
  n0["Mục tiêu"] --> n1["Điều khiển"]
  n1 --> n2["Cơ cấu"]
  n2 --> n3["Camera"]
  n3 --> n4["Ước lượng"]
  n4 --> n1
```

## 15 · ACT

Mô tả rút gọn theo tài liệu hoặc mã. Xem giải thích và nguồn ở [chương 13](../13_ACT_DEEP_DIVE.md).

```mermaid
flowchart TD
  n0["RGB B x 3 x H x W"] --> n1["ResNet18"]
  n1 --> n2["Encoder D512"]
  n3["q B x 6"] --> n2
  n4["z B x 32"] --> n2
  n2 --> n5["Decoder"]
  n6["K truy vấn"] --> n5
  n5 --> n7["B x K x 6"]
```

## 16 · Diffusion

Mô tả rút gọn theo tài liệu hoặc mã. Xem giải thích và nguồn ở [chương 14](../14_DIFFUSION_POLICY_DEEP_DIVE.md).

```mermaid
flowchart TD
  n0["Hai quan sát"] --> n1["Điều kiện"]
  n1 --> n2["U-Net 1D"]
  n3["Nhiễu B x 16 x 6"] --> n2
  n2 --> n4["Scheduler"]
  n4 --> n2
  n4 --> n5["Chọn 8 bước"]
```

## 17 · SmolVLA

Mô tả rút gọn theo tài liệu hoặc mã. Xem giải thích và nguồn ở [chương 15](../15_VLA_DEEP_DIVE.md).

```mermaid
flowchart TD
  n0["Ảnh"] --> n1["Prefix"]
  n2["Token câu lệnh"] --> n1
  n3["State"] --> n1
  n1 --> n4["Action expert"]
  n5["Nhiễu"] --> n4
  n4 --> n6["Flow B x 50 x 32"]
  n6 --> n7["Cắt chiều thật"]
```

## 18 · Thị giác

Sơ đồ khái niệm. Xem giải thích và nguồn ở [chương 17](../17_COMPUTER_VISION_FOR_ROBOTICS.md).

```mermaid
flowchart TD
  n0["RGB"] --> n1["Mask vật"]
  n1 --> n2["Điểm gắp"]
  n0 --> n3["Depth"]
  n3 --> n2
  n2 --> n4["Kiểm tra khả thi"]
```

## 19 · Đổi hệ

Sơ đồ khái niệm. Xem giải thích và nguồn ở [chương 17](../17_COMPUTER_VISION_FOR_ROBOTICS.md).

```mermaid
flowchart TD
  n0["Pixel đã sửa méo"] --> n1["Tia K nghịch đảo"]
  n1 --> n2["Điểm camera"]
  n3["Z theo mét"] --> n2
  n2 --> n4["Biến đổi cứng"]
  n4 --> n5["Điểm base"]
```

## 20 · Depth hỗ trợ

Sơ đồ khái niệm. Xem giải thích và nguồn ở [chương 18](../18_DEPTH_ESTIMATION_INTEGRATION.md).

```mermaid
flowchart TD
  n0["RGB"] --> n1["RepViT"]
  n1 --> n2["BTS"]
  n2 --> n3["Depth và độ tin cậy"]
  n3 --> n4["Fusion"]
  n5["State"] --> n4
  n4 --> n6["ACT"]
```

## 21 · Từ sim tới thật

Sơ đồ khái niệm. Xem giải thích và nguồn ở [chương 20](../20_SIMULATION_AND_SIM2REAL.md).

```mermaid
flowchart TD
  n0["MJCF"] --> n1["Kiểm tra zero"]
  n1 --> n2["Rollout sim"]
  n2 --> n3["Đổi ma sát và trễ"]
  n3 --> n4["Đánh giá giữ lại"]
  n4 --> n5["Rà soát an toàn"]
```

## 22 · Jetson

Sơ đồ khái niệm. Xem giải thích và nguồn ở [chương 21](../21_JETSON_EDGE_DEPLOYMENT.md).

```mermaid
flowchart TD
  n0["Camera"] --> n1["Hàng đợi mới nhất"]
  n1 --> n2["GPU"]
  n2 --> n3["Chunk"]
  n3 --> n4["CPU kiểm tuổi"]
  n4 --> n5["Log offline"]
  n6["Giám sát tài nguyên"] --> n5
```

## 23 · Bản đồ nghiên cứu

Sơ đồ khái niệm. Xem giải thích và nguồn ở [chương 26](../26_RESEARCH_OPPORTUNITIES.md).

```mermaid
flowchart TD
  n0["RGB baseline"] --> n1["Depth đặc trưng"]
  n0 --> n2["Distillation"]
  n0 --> n3["Độ tin cậy"]
  n1 --> n4["Ablation"]
  n2 --> n4
  n3 --> n4
  n4 --> n5["Thành công và độ trễ"]
```
