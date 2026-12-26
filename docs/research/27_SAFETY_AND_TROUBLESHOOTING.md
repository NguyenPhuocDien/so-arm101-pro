# 27 · Khi nào phải từ chối một lệnh?

[PROPOSED] Đây là thiết kế kiểm thử offline. Chưa xác nhận bộ có dừng khẩn, phanh, giới hạn lực hay mạch an toàn độc lập. Không dùng Python làm lớp bảo vệ duy nhất. Mất lực giữ có thể làm rơi cánh tay hoặc vật. Một gói dừng gửi trên chính bus đang lỗi có thể không đến nơi.

## Trước mọi thử nghiệm có năng lượng

- Đối chiếu nhãn SKU, mã servo từng tay, cực tính, điện áp, dòng, bo và dây với [hồ sơ phần cứng](02_HARDWARE_ANALYSIS.md). Nếu bất nhất, giữ ngắt nguồn và hỏi nhà cung cấp. Seeed yêu cầu tắt nguồn cả hai tay trước thay dây.
- Đánh giá điểm kẹp, vùng quét, khả năng văng hoặc rơi, độ chắc của đế. Cách ly người khỏi vùng nguy hiểm. Dừng khẩn dễ tiếp cận từ ngoài vùng quét, độc lập với ứng dụng, ưu tiên hơn lệnh chạy. Cần người có chuyên môn xác nhận cách dừng phù hợp nguy cơ rơi. Reset không được tự khởi động lại.
- Khởi tạo ở trạng thái cấm phát lệnh. Kiểm tra hồ sơ, đơn vị, khớp, mốc đế, camera, thời gian và tính mới của phản hồi trước khi cho phép chuyển trạng thái. Kết nối LeRobot có thể ghi cấu hình. Không coi connect là kiểm tra chỉ đọc.

## Bộ kiểm tra lệnh đề xuất

| Lỗi chèn vào bản ghi giả | Phát hiện | Hành vi mong muốn |
|---|---|---|
| NaN, sai số chiều, hoán vị tên, nhầm độ/rad | Schema, hữu hạn, tên và đơn vị khớp checkpoint | Loại trọn chunk, lưu lý do |
| Bước nhảy | So Δq/Δt và biến thiên vận tốc với biên đã xác nhận | Từ chối vượt biên. Chỉ clip sai lệch nhỏ theo quy tắc đã thẩm định và kiểm lại đường |
| Đích hợp lệ nhưng đường cắt bàn | FK và hình học quét liên tục, tự va chạm, giới hạn workspace | Chặn đường, yêu cầu lập kế hoạch lại |
| Khung hình đứng, mất camera, phản hồi cũ | Timestamp, bộ đếm ảnh, heartbeat và timeout độc lập | Hủy hàng đợi, cấm lặp hành động cũ, kích hoạt quy trình dừng đã thẩm định |
| Policy treo hoặc bus mất kết nối | Watchdog ngoài luồng suy luận | Chuyển lỗi có chốt. Không giả định tay tự dừng |
| Điện áp hoặc nhiệt độ bất thường | So báo cáo với tài liệu đúng mã servo | Dừng theo thiết kế bảo vệ, kiểm tra nguồn và tải |
| Phục hồi sau mất điện | Kiểm tra trạng thái lúc khởi động | Hàng đợi rỗng, yêu cầu đánh giá và xác nhận lại |

Không lấy giới hạn URDF làm ngưỡng an toàn. Cần xác nhận biên cơ khí, vận tốc, tải, sai số đo, thời gian dừng và khoảng hở trước khi chọn ngưỡng. Thiếu bất kỳ biên bắt buộc nào thì giữ khóa. Khi kết thúc có kiểm soát, xác nhận vật và cánh tay được đỡ an toàn, chặn lệnh mới, giải phóng tài nguyên theo quy trình nhà sản xuất. Dừng khẩn không chờ lưu log.

## Phân loại lỗi trước khi can thiệp

Mất tất cả ID trên một bus gợi ý kiểm tra tên cổng, bo, nguồn và cáp. Mất nhóm cuối chuỗi gợi ý kiểm tra điểm nối chung. Một khớp sai chiều gợi ý kiểm tra mapping và calibration. Sai vị trí đồng đều trong ảnh gợi ý sai ngoại chuẩn. Chỉ mất mẫu khi bật nhiều camera gợi ý tranh chấp USB. Đây là giả thuyết cần kiểm tra bằng log. Không tự tăng số lần thử để che timeout, thay ID hay ghi lại firmware.

**Bằng chứng 26/12/2026.** [Seeed, chuẩn bị tay](https://wiki.seeedstudio.com/robotics/soarm_sim2real_vla_chapter_7/), [Seeed Wiki, nguồn](https://wiki.seeedstudio.com/lerobot_so100m_new/) có độ tin cậy cao theo cấu hình tham chiếu. [OSHA, nguyên tắc an toàn robot](https://www.osha.gov/enforcement/directives/std-01-12-002) là tài liệu lịch sử về nguyên tắc cách ly và dừng khẩn, không dùng để chứng nhận tuân thủ ở Việt Nam.
