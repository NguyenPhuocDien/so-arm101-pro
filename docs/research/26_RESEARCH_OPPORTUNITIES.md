# 26. Chọn câu hỏi có thể bác bỏ

[PROPOSED] Các điểm là nhận định trước thực nghiệm. Xem [các bài P01–P34](25_LITERATURE_REVIEW.md). Chưa có phép đo trên kit. Giả định tiếp cận được một camera RGB cố định, demo khớp đồng bộ và máy huấn luyện. Nếu thiếu, chỉ thực hiện phân tích dữ liệu công khai hoặc mô phỏng.

## Cách chấm

Theo thứ tự cột, M là tính mới /20, Y là ý nghĩa /15, K là khả thi /15, H là phù hợp phần cứng /10, D là tiếp cận dữ liệu /10, C là tiết kiệm tính toán /10, L là lặp lại /10 và B là triển vọng công bố /10. M thấp khi có tiền lệ gần, Y cao khi kiểm tra quan hệ nhân quả với lỗi thao tác. K, H, D giảm lần lượt nếu phụ thuộc tích hợp phức tạp, thiết bị bổ sung, nhãn riêng. C cao nếu dùng cache, L cao nếu chia tập và gây nhiễu bằng mã, B cao khi đối chứng có thể phân biệt hai cơ chế. Chênh một vài điểm không có ý nghĩa thống kê.

|Đề tài|M|Y|K|H|D|C|L|B|Tổng|Căn cứ theo nhóm tiêu chí|
|---|---|---|---|---|---|---|---|---|---|---|
|A. Chưng cất thứ tự sâu tại vùng gắp|14|14|13|10|9|8|9|8|85|P17,18,29 đã có chiều sâu hoặc chưng cất. Kiểm tra vùng gắp có ích riêng không. RGB và hộp vật đủ, lưu nhãn trước, tái lập bằng mask đối chứng.|
|B. Độ trễ và độ sâu cũ theo pha|15|14|13|9|8|8|9|8|84|P04,25 đã tách suy luận hoặc lưu cache. Dịch timestamp phân lập lỗi trễ. Cần log giờ và pha, tái phát rẻ, thiết bị biên cần cho tuyên bố triển khai.|
|C. Gạt bỏ đặc trưng sâu khi bất ổn|13|13|12|10|8|7|9|8|80|P12,29 có cơ chế gần. Thử riêng vật phản chiếu với RGB, phải gắn nhãn vật liệu, nhiều lần suy luận nhưng gây nhiễu tái lập được.|
|D. So ACT và diffusion cùng số demo|4|10|14|10|10|7|10|5|70|P01,02,30 đã có benchmark. Dễ làm lại với dữ liệu sẵn, chi phí nhiều seed và ít mới.|
|E. Dự đoán thất bại trước khi nhấc|11|14|11|9|7|8|9|7|76|P30 có nhãn kết cục, thiếu thời điểm. Cắt video sớm rẻ và rõ, phải kiểm tra đồng bộ để chống rò nhãn.|
|F. Đo sai lệch ngoại chuẩn đa góc|10|12|10|6|7|7|8|7|67|P33 đã dùng nhiều góc, lỗi lắp camera có giá trị thực tế. Cần nhiều view và hiệu chuẩn, ma trận nhiễu dễ công bố.|
|G. Tối ưu tokenizer cho kẹp|11|12|11|10|8|7|8|7|74|P22 đã nén tần số, cửa sổ tiếp xúc là biến mới. Dùng chuỗi khớp, cần nhãn đóng thực và kiểm tra nhiều codec.|
|H. Chưng cất diffusion một bước|5|11|10|10|9|5|8|5|63|P31 trực tiếp trùng. Dùng demo sẵn, hai mạng tốn GPU, khả năng tái lập cao hơn tính mới.|
|I. Học chuyển giữa hai tay khác hiệu chuẩn|12|13|8|5|5|7|6|7|63|P16,30 gợi ý độ lệch giữa thiết bị. Phải mượn thêm máy, tạo cặp dữ liệu và tái lập cách lắp, chi phí huấn luyện vừa.|
|J. Lệnh tiếng Việt chỉ quan hệ không gian|12|12|9|9|5|5|7|7|66|P14,29 đã có suy luận không gian. Cần ngữ liệu đối lập, kiểm tra bản dịch, tinh chỉnh VLA tốn GPU, dùng được camera ngoài.|

## Giao thức dùng chung

Bắt đầu bằng P30, [bộ sưu tập ArmnetBench](https://huggingface.co/collections/armnet/armnetbench-v01). Kiểm tra giấy phép từng tập, camera, quy ước khớp và thời gian trước khi sử dụng. Chọn riêng một tay, tách demo thành công và lượt policy, giữ lại toàn bộ phiên hoặc cell chưa thấy. Nếu thiếu nhãn pha, đánh dấu hai mốc đóng và nhấc bằng hai người độc lập, báo độ đồng thuận. Nếu thiếu timestamp cảm biến, B chỉ được báo trễ theo frame giả lập.

Đề xuất pilot gắp khối vào hộp gồm 3 ngân sách lồng nhau 10, 25, 50 demo huấn luyện và 3 seed. Chia test theo vật, nền và ngày trước khi cắt cửa sổ. Cố định độ phân giải, augmentation, số cập nhật và số tham số đối chứng. Khóa siêu tham số trên validation. Sai số offline từng khớp, thời điểm đóng và độ giật chỉ dùng sàng lọc. Chạy vòng kín trong mô phỏng với cùng trạng thái đầu. Mọi thử nghiệm vật lý cần quy trình riêng và phê duyệt.

Định nghĩa thành công là vật ở trong hộp sau khi kẹp mở và rút, không cần can thiệp. Đếm mọi lần dừng và rơi, báo cả tỷ lệ nhấc, tỷ lệ thả đúng có điều kiện đã nhấc. Báo chênh lệch ghép cặp theo cảnh và khoảng tin cậy bootstrap 95% theo cụm phiên, không lấy frame làm mẫu độc lập. Dùng pilot ước lượng tỷ lệ cặp bất đồng trước khi chọn số lượt kiểm định. Không gộp các task khác nhau để che lỗi. Ngân sách dưới đây là kế hoạch, chưa có benchmark tốc độ.

## A. Học thứ tự chiều sâu quanh điểm gắp cho ACT nhẹ

**Câu hỏi.** Khi bỏ mạng depth ở suy luận, thông tin trước–sau tại vùng tiếp xúc có còn giúp nhấc vật ở nền lạ? Dự đoán cải thiện rõ hơn toàn ảnh do bàn chiếm phần lớn pixel. P17,18,29 khiến tuyên bố “dùng depth để dạy robot” quá rộng.

**Thiết kế.** Cố định Depth Anything V2 trên tập train, xác minh cực tính đầu ra bằng cặp gần xa đã biết. Lấy cặp pixel trong hộp bao vật và vành ngoài, bỏ cặp gần hòa. RepViT nhận RGB, chia nhánh sang ACT cùng trạng thái khớp và đầu dự đoán vô hướng mỗi pixel chỉ lúc train. Với y là dấu chênh điểm teacher, thêm λ trung bình softplus(−y·(sᵢ−sⱼ)) vào L1 hành động có mask và KL của ACT. Bỏ đầu phụ khi đánh giá. Không suy mét từ thứ tự.

**Phản chứng.** So ACT RGB, RepViT ACT, toàn ảnh cùng số cặp, mask ngẫu nhiên, chỉ học mask, đảo nhãn và ghép depth khi chạy. Đo tỷ lệ nhấc, sai thứ tự cặp trên nhãn người độc lập và p95. Nếu chỉ học mask cũng tốt ngang thì chưa có bằng chứng cho depth. Nhãn giả sai ở mép bóng là rủi ro chính. Đóng góp kỳ vọng là xác định khi nào cần giám sát cục bộ. Dự trù một GPU, cache nhãn và hộp bao. Tuần 1–2 tạo split, 3–4 huấn luyện, 5–6 kiểm tra chéo.

## B. Tuổi bản đồ sâu và lỗi đóng kẹp trong điều khiển bất đồng bộ

**Câu hỏi.** Cùng chi phí cập nhật, ưu tiên depth lúc tiếp cận có hơn cập nhật đều? P04 và P25 chưa đủ để suy ra hiệu quả của lịch cụ thể trên SO-101. Giả thuyết lỗi tập trung trước đóng khi hình chiếu kẹp thay đổi nhanh.

**Thiết kế.** Dùng ACT hai nhánh RGB và depth, nối thêm tuổi depth tính từ thời điểm chụp đến quyết định. Học L1 có mask cộng KL trên cửa sổ dịch 0, 1, 2, 4 frame giả lập. Lập lịch theo vận tốc khớp quá khứ và xác suất đóng do đầu phụ học bằng binary cross entropy từ demo. Không dùng mốc tương lai ở test. So RGB, depth mới mỗi bước, đều, ngẫu nhiên và thích ứng cùng số lần gọi teacher. Bỏ đầu pha hoặc tuổi để phân rã hiệu quả.

**Đánh giá.** Báo sai lệch thời điểm đóng, tỷ lệ rơi, p95 tuổi đặc trưng, năng lượng mỗi lượt nếu có đồng hồ đo. Tách thử nghiệm trễ cố định và jitter. Nếu chỉ thắng nhờ gọi teacher nhiều hơn, bác bỏ giả thuyết. Đóng góp là đường cong lỗi theo pha và lịch cập nhật có đối chứng. Dự trù một GPU, đồng hồ đơn điệu và Jetson mượn nếu đo edge. Tuần 1 ghi log mô phỏng, 2–3 biến đổi trễ, 4–5 đo tải.

## C. Khi nào nên bỏ qua depth đơn ảnh?

**Câu hỏi.** Với vật bóng và che khuất, bất đồng giữa các phép biến đổi ảnh có chỉ ra lúc nên giảm trọng số depth? P12 cảnh báo ngưỡng đơn giản có thể ngang mô hình phức tạp. P29 là đối chứng về kết hợp chiều sâu, không chứng minh độ tin cậy từng cảnh.

**Thiết kế.** Dự đoán depth ảnh gốc và ảnh lật, lật ngược kết quả, so thứ hạng cục bộ để tránh sai khác thang đo. Gọi u là trung bình chênh thứ hạng chuẩn hóa. Trộn đặc trưng RGB với g lần đặc trưng sâu đã chiếu cùng chiều, g = sigmoid(b − softplus(w)·u). Dùng L1 hành động cộng KL cho ACT, chọn b và w trên train, chọn mô hình trên validation. Tắt depth vẫn giữ RGB, cơ chế này không thay thế dừng khẩn cấp.

**Phản chứng.** So RGB, ghép cố định, cổng ngẫu nhiên cùng trung bình, ngưỡng đơn, cổng học và đối chứng tăng tham số RGB. Đo tỷ lệ thành công theo vật liệu, tương quan Spearman giữa u và sai số trên cặp gần xa đã gắn nhãn, độ trễ hai lượt suy luận. Hai dự đoán có thể cùng sai. Nếu u không xếp hạng được lỗi, công bố miền thất bại thay vì gọi u là xác suất. Dự trù một GPU, vật mờ và bóng cùng hình dáng, nhãn che khuất. Tuần 1–2 thiết kế cảnh, 3–4 huấn luyện, 5–6 kiểm tra ngoài miền. Đóng góp kỳ vọng là giao thức phân biệt hiệu quả cổng với hiệu quả tăng dung lượng.

**Quyết định.** Khởi động bằng A nếu chỉ có ảnh ghi sẵn. Chuyển sang B khi có timestamp tin cậy, C khi có cặp vật được kiểm soát. Trước đăng ký đề tài, truy tìm các bài trích dẫn P17, P29, P31 và kiểm tra trùng lặp trên toàn văn. Chưa đủ bằng chứng khẳng định ưu tiên phát minh hay triển vọng Q1.
