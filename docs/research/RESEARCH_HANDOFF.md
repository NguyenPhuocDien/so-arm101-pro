# Bàn giao · 26/12/2026

Mục tiêu là làm chủ SO101 từ dữ liệu đến kiểm chứng giả thuyết về độ sâu. Đọc 00, 30 và 31 trước. Tài liệu chứa kết quả nghiên cứu web, đọc mã tĩnh, một mẫu, biểu đồ và thử hồi quy. Chưa có workspace VSCode, SKU hoặc log thực của chủ thiết bị. Không cài môi trường, không truy cập phần cứng, không tải lên dịch vụ huấn luyện.

Mốc truy vết chính LeRobot 0.4.4. Với 0.7.1 chỉ kiểm tra có chọn lọc, cần đối chiếu thêm driver, CLI, training và inference nếu dùng bản này. Xem nguồn tại 29 và hash ở 10. Để tái lập, dùng bản Parquet đầu có đúng hash, chạy benchmarks/bc_offline.py và so với benchmarks/bc_result.txt. Không cần tải video để làm bài này.

Bước tiếp theo có giá trị nhất là xác định đơn vị thật, khóa split theo phiên, bổ sung ảnh và nhãn pha, kiểm tra lịch sử trên shard giữ lại. Chỉ sau khi có môi trường PyTorch được phép mới chạy act_shapes.py và chuẩn bị smoke test. Điều kiện so sánh depth ở 18, 26. Kiểm tra toàn văn các tiền lệ, đặc biệt P17, P18, P29 trước khi viết đóng góp. Tách kết quả mô phỏng và thực. Không tự kích hoạt thiết bị hoặc thay đổi môi trường.
