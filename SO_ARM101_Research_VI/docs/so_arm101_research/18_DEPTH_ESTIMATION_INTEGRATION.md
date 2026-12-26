# 18. Dùng RepViT-BTS để học thao tác

**Nên bắt đầu bằng E.** Dùng ảnh đã ghi, sinh nhãn phụ ngoại tuyến rồi so với ACT chỉ dùng RGB và trạng thái. Có thể kiểm tra tín hiệu hình học trước khi cần cảm biến mới. Để kiểm tra tọa độ bằng mét, làm riêng thí nghiệm A với chuẩn đo độc lập.

## Trước khi nối mô hình

[VERIFIED] Nguồn gốc tra ngày 26/12/2026, độ tin cậy cao về phương pháp được chính tác giả mô tả.

- [RepViT và Depth Anything V2, P34 và P17](25_LITERATURE_REVIEW.md) cung cấp hai điểm xuất phát cho encoder nhẹ và teacher. [Bản metric của Depth Anything V2](https://github.com/DepthAnything/Depth-Anything-V2/blob/main/metric_depth/README.md) phân biệt trọng số tinh chỉnh trong nhà Hypersim và ngoài trời Virtual KITTI. Ghi rõ checkpoint, đơn vị và chiều tăng của đầu ra.
- [BTS](https://arxiv.org/abs/1907.10326) dùng hướng dẫn mặt phẳng cục bộ (Local Planar Guidance, LPG) đa tỉ lệ. Trực giác là dự đoán một mảnh mặt rồi lấy giao với nhiều tia. Nếu mặt thỏa nᵀp = d và tia chuẩn hóa có thành phần z bằng 1 thì Z = d/(nᵀr). Đây là minh họa hình học, chưa xác nhận cách chuẩn hóa trong mã của bạn. Một ô vắt ngang biên khối và nền có thể vi phạm giả định phẳng.
- [NYU Depth V2](https://cs.nyu.edu/~fergus/datasets/nyu_depth_v2.html) là cảnh trong nhà từ Kinect. Cùng ở trong nhà vẫn có thể khác tiêu cự, khoảng cách, vùng phản chiếu, mật độ biên, vật liệu và che khuất do kẹp. [UNKNOWN] Không có checkpoint RepViT-BTS, tập ảnh bàn, hay số đo đối chứng của bạn trong workspace. Chưa thể chứng nhận độ chính xác ở cự ly thao tác.
- [Sparse-to-Dense](https://arxiv.org/abs/1709.07492) là tiền lệ cho kết hợp ảnh với mẫu sâu thưa. Không coi việc ghép hai kênh là đóng góp mới.

[INFERRED] Độ sâu tương đối xếp hạng trước sau. Một số đầu ra gần với nghịch đảo sâu có bất định tỉ lệ và độ dịch. Nhân đồng thời tọa độ XYZ với cùng số dương giữ nguyên pixel, nên ảnh đơn không tự xác định đơn vị. Độ sâu metric dự đoán theo mét vẫn cần đo sai lệch. Nội chuẩn xác định tia, ngoại chuẩn đổi hệ, cả hai không tự sửa sai lệch depth. Bất định là mức thiếu tin cậy cần kiểm định trên lỗi thật. Nhất quán hình học là việc điểm tĩnh tái chiếu khớp qua nhiều góc sau biến đổi pose và loại vùng bị khuất. Sai số có thể nhất quán nhưng sai tỉ lệ.

## Sáu giả thuyết [PROPOSED]

Quy ước B là batch, H,W là kích thước ảnh, K là số bước. RGB [B,3,H,W], sâu [B,1,H,W], trạng thái khớp [B,6] và đầu ra [B,K,6] cho ví dụ một tay gồm kẹp. Kiểm tra thứ tự, chuẩn hóa và mask padding trước khi ghép. Các mức khó tương đối giả định có máy huấn luyện và camera RGB.

|Hướng và tiền lệ|Kiến trúc và dữ liệu|Huấn luyện và đối chứng|Điều cần chứng minh, rủi ro|
|---|---|---|---|
|A. Định vị có thể kiểm tra, P10 và P33, khó cao|Mask → trung vị Z metric trên vùng co vào → điểm 3D → hướng cạnh → lọc IK và va chạm mô phỏng. Cần bảng chuẩn và chiều cao đã đo.|Tinh chỉnh bằng L1 metric và lỗi gradient trên nhãn hợp lệ. So mặt phẳng đã biết, NYU nguyên bản, có và không LPG.|Đo lỗi mm và tỷ lệ nhấc theo khoảng cách. Mép pha nền, tâm mặt trên khác tâm kẹp. Tính mới thấp nếu chỉ ghép chuỗi.|
|B. Học trực tiếp, P01,02,29, vừa|RGB và depth dự đoán qua hai encoder, nối token trạng thái, ACT hoặc diffusion. Cần demo đồng bộ.|Cố định depth rồi mở dần. ACT dùng L1 và KL, diffusion dùng MSE nhiễu. So RGB cùng số tham số, tráo depth giữa các ảnh.|Đo tỷ lệ hoàn tất và p95. Depth từ RGB thêm thiên kiến học, không thêm phép đo độc lập. Dễ trùng P29.|
|C. Khai thác mặt và biên, P10,23, cao|Depth metric và K → lưới XYZ → pháp tuyến từ tích có hướng hai tiếp tuyến, loại biên lỗi → fusion và ACT. Cần đa góc hoặc chuẩn 3D.|Thêm lỗi cosine pháp tuyến nếu có chuẩn. So Z đơn, XYZ, XYZ kèm pháp tuyến, bỏ mask.|Đo lệch hướng gắp và rơi. Phép vi phân khuếch đại nhiễu. Chỉ đáng theo nếu có kết quả phân tích theo mặt cong hoặc phẳng.|
|D. Chưng cất cho máy biên, P17,18,31,34, vừa|Teacher lớn sinh đặc trưng hình học, RepViT-M1.5 và BTS nhỏ giữ nhánh sâu lúc chạy, ghép ACT. Cần ảnh, demo và máy đích để đo.|Tiền huấn luyện nhãn giả thứ tự, chiếu đặc trưng cùng chiều rồi học cosine và loss ACT. So không teacher, không BTS và teacher đầy đủ.|Đo RAM, p95 và thành công. Teacher sai truyền lỗi. Đóng góp phải vượt thay backbone đơn thuần.|
|E. Thông tin chỉ dùng lúc học, P18,29, vừa|Nhãn hình học cho đầu phụ train, khi suy luận chỉ RGB cùng trạng thái. Nếu dùng teacher RGB thì là giám sát phụ, RGB-D thật mới cung cấp phép đo bổ sung.|Loss thứ tự cặp cộng ACT. So toàn ảnh với vùng tiếp xúc, RGB, mask và nhãn đảo. Xem đề tài A chương 26.|Đo lợi ích ở ít demo và nền mới. Nguy cơ chỉ học chú ý vùng vật. Cần tách hiệu ứng nhãn khỏi hiệu ứng mask.|
|F. Neo tỉ lệ, Sparse-to-Dense, cao|Thêm ToF và ngoại chuẩn, chiếu mẫu cùng mask hợp lệ lên RGB, mạng hoàn thiện Z → A hoặc B. Cần chuẩn dày độc lập.|Loss robust ở neo hợp lệ và điểm chuẩn giữ lại. So nội suy, hiệu chỉnh affine trong miền phù hợp và mạng học, bỏ dần neo.|Đo lỗi mm theo khoảng cách tới neo, lỗi gắp và jitter. Đa đường hoặc lệch thời gian gây neo sai. Cần cho thấy giá trị theo mật độ thực.|

## Thử nghiệm chuyển miền

1. Khóa mô hình học trên NYU và lưu quy trình resize, crop, hệ số đổi đơn vị. Đo nhiều mặt phẳng và khối kích thước biết trước khắp ảnh, ở các khoảng cách bao phủ vùng làm việc đã đo. Tách phiên hiệu chỉnh và test theo vật và ngày. Đánh dấu vùng cảm biến chuẩn không đáng tin, báo tỷ lệ phủ. Không thay bằng nhãn teacher trong test.
2. So nguyên bản, chỉ hiệu chỉnh trên train, tiền huấn luyện nhãn giả rồi tinh chỉnh metric và học trực tiếp cùng số nhãn thật. Dùng cùng split. Với RepViT-M1.5, ghi shape từng stage thực tế, chiếu skip bằng tích chập 1×1 trước khi nối BTS, kiểm tra đầu ra khớp pixel. Loại riêng từng nhánh LPG. Không căn chỉnh theo ground truth từng ảnh test khi báo lỗi metric.
3. Báo MAE mm, bias có dấu, p95 tuyệt đối, AbsRel và độ dao động ở cảnh tĩnh theo dải khoảng cách, vật liệu, vùng tâm và biên. Với relative depth, báo độ đúng thứ tự, tách riêng mọi phép fit thang. Phân nhóm điểm bất định theo phân vị rồi đo sai số thật từng nhóm.
4. Theo [công thức chiếu ngược](17_COMPUTER_VISION_FOR_ROBOTICS.md), δX ≈ (u−cx)δZ/fx + Zδu/fx khi K cố định. Trường hợp mô phỏng u−cx=60 px, fx=600 px, Z=400 mm, δZ=10 mm và δu=3 px cùng chiều cho δX xấp xỉ 3 mm, trong khi lỗi dọc trục vẫn 10 mm. Đây không phải dung sai thiết bị. Với Y tương tự, lan truyền hiệp phương sai bằng JΣJᵀ, thêm sai số ngoại chuẩn và TCP khi đánh giá điểm kẹp.
5. Giữ nguyên cảnh và thay riêng Z chuẩn bằng Z dự đoán, sau đó thay riêng mask và ngoại chuẩn. Trong mô phỏng, ghi sai lệch điểm gắp yêu cầu, sai lệch TCP đạt được sau IK, số nghiệm bị loại, khoảng hở nhỏ nhất và số va chạm. Đo nhấc thành công trên mọi lượt, rơi sau nhấc và hoàn thành vào hộp trên mọi lượt. Tách lỗi hình học, lỗi cơ khí và lỗi chính sách. Giảm RMSE toàn ảnh có thể chỉ do dự đoán mặt bàn tốt hơn.

Xem [đề cương thực nghiệm](26_RESEARCH_OPPORTUNITIES.md) và [giới hạn an toàn](27_SAFETY_AND_TROUBLESHOOTING.md). Chưa thực thi chuyển động.
