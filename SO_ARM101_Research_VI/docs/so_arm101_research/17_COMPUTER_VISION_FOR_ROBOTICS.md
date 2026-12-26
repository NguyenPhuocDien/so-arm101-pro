# 17. Từ pixel đến vị trí gắp

Một hộp bao có thể rất chính xác dù tâm hộp rơi vào khoảng trống giữa quai cốc. Để gắp, cần chọn vùng tiếp xúc, biết vị trí trong hệ đế và biết robot có thể tiếp cận bằng hướng nào. Policy trực tiếp có thể học ngầm quan hệ này, nhưng khi camera xê dịch thì cần kiểm tra lại.

## 15 cách đặt bài toán

[PROPOSED] Ví dụ thiết kế cho một camera ngoài nếu có, mỗi dòng ghi dữ liệu nên thu và một họ phương pháp để thử. Đây là các mô-đun tùy chọn phía máy tính. Phần cứng bổ sung ghi riêng. Xem [P10, P17, P23, P33](25_LITERATURE_REVIEW.md).

|Bài toán|Đầu vào → đầu ra|Dữ liệu và phương pháp|Đánh giá|Tích hợp và ví dụ|
|---|---|---|---|---|
|Phân loại|Ảnh vùng → lớp|Crop gán nhãn, RepViT|Macro F1|Chọn hộp theo loại vật|
|Phát hiện|RGB → hộp và điểm|Ảnh gán hộp, DETR|AP, lỗi tâm px|Khoanh khối đỏ|
|Phân đoạn ngữ nghĩa|RGB → lớp mỗi pixel|Mask lớp, U-Net|mIoU|Loại mặt bàn|
|Phân đoạn thực thể|RGB → mask từng vật|Mask riêng, Mask R-CNN|Mask AP|Tách hai khối sát nhau|
|Bám vật|Video → ID qua thời gian|Track gán ID, Kalman và ghép cặp|IDF1|Giữ đúng mục tiêu sau che khuất|
|Điểm mốc|RGB → góc và đầu kẹp|Nhãn tọa độ, heatmap CNN|PCK với ngưỡng công bố|Đo lệch giữa hai ngón và tâm vật|
|Luồng quang|Hai ảnh → dịch chuyển px|Cặp mô phỏng có flow, RAFT|EPE|Phát hiện vật trượt trong ảnh camera cố định|
|Sâu đơn ảnh|RGB → bản đồ sâu|RGB-D, RepViT-BTS|AbsRel metric hoặc đúng thứ tự|Ưu tiên vật phía trước|
|Stereo|Cặp đồng bộ → disparity d|Cặp chỉnh thẳng hàng, SGBM|Lỗi disparity|Thêm camera, lấy Z=fB/d với baseline B đã đo và d hợp lệ|
|RGB-D|Màu và sâu → điểm có màu|Cặp căn chỉnh, phép chiếu|Sai số đăng ký px|Thêm cảm biến, lấy mặt trên vật|
|Đám mây điểm|N×3 → cụm hoặc mặt|Điểm có nhãn, RANSAC|Sai số điểm–mặt|Tách vật nhô khỏi bàn|
|Pose 6D|Điểm ảnh và mẫu 3D → R,t|Vật chuẩn gắn mốc, PnP|Lỗi t và góc có xét đối xứng|Đặt hướng kẹp theo cạnh, lọc bằng IK|
|Phát hiện thế gắp|RGB-D → tâm, góc, độ mở|Nhãn gắp thành bại, CNN dày đặc|Tỷ lệ nhấc|Xếp hạng ứng viên vừa kẹp|
|Khả năng tương tác|Ảnh và tác vụ → vùng thao tác|Mask vùng cầm, encoder–decoder|IoU và thành công|Chọn quai thay vì miệng cốc|
|Điều khiển bằng ảnh|Sai số điểm → hiệu chỉnh|Chuỗi mô phỏng, Jacobian ảnh|Sai số cuối và thời gian hội tụ|Đưa hình chiếu tâm kẹp về đích|

## Nội chuẩn và ngoại chuẩn

[VERIFIED] Theo [OpenCV 4.x calib3d](https://docs.opencv.org/4.x/d9/d0c/group__calib3d.html) và [hướng dẫn mốc](https://docs.opencv.org/4.x/d5/dae/tutorial_aruco_detection.html), tra 26/12/2026, độ tin cậy cao cho quy ước API. Dùng ký hiệu T_AB đổi tọa độ từ B sang A.

1. Chụp bảng chuẩn kích thước biết trước ở nhiều độ nghiêng và khắp khung. Camera lỗ kim cho u = fx X/Z + cx và v = fy Y/Z + cy sau sửa méo. Tiêu cự fx, fy tính bằng pixel, điểm chính (cx,cy) là giao của trục quang với ảnh. Nội chuẩn K lưu bốn đại lượng này, hệ số méo xuyên tâm và tiếp tuyến lưu riêng. Dùng calibrateCamera, kiểm tra sai số tái chiếu từng ảnh và trên ảnh giữ lại. Cắt ảnh phải dịch điểm chính, resize phải đổi K hoặc đưa điểm về ảnh gốc.
2. Dùng bảng ArUco hoặc AprilTag có ID và góc định danh, đo kích thước in thực. solvePnP với góc biết trong hệ đế trả T_CB, cần đảo để lấy T_BC. Nếu góc chỉ biết trong hệ bảng M, phải đo T_BM rồi tính T_BC = T_BM T_CM⁻¹. Một mốc phẳng nhỏ có thể gây nghiệm mơ hồ. Đối chiếu các mốc ngoài tập khớp.
3. Camera ngoài cố định (eye-to-hand) giữ T_BC khi giá và đế không dịch. Camera cổ tay (eye-in-hand) cần T_GC từ nhiều tư thế với bảng tĩnh, chuyển động quay đa dạng và FK đã xác minh. Với calibrateHandEye đưa T_BG và T_CM từng ảnh để tìm T_GC. Khi quan sát, T_BC(t) = T_BG(t) T_GC. Dùng góc đo ở lúc chụp, tránh lấy góc đích. Nếu sai số FK lớn, thử camera ngoài trước.
4. undistortPoints không truyền P cho tọa độ chuẩn hóa (x,y). Với độ sâu dọc trục Z, p_C = Z[x,y,1]. Nếu cảm biến cho khoảng cách theo tia, phải chuẩn hóa tia về độ dài một trước khi nhân. Đưa về đế bằng R_BC p_C + t_BC. Đồng nhất mét cho mọi t và Z. Với RGB-D khác tâm, tái chiếu điểm sâu vào camera màu và giải quyết che khuất trước khi lấy giá trị.
5. Nếu chỉ có RGB và biết mặt phẳng nᵀp_B+d=0, tia gốc o=t_BC, hướng r=R_BC[x,y,1] cho khoảng tham số −(nᵀo+d)/(nᵀr). Bỏ nghiệm sau camera hoặc gần song song. Mặt bàn chỉ cho điểm trên bàn, cần chiều cao vật để suy mặt trên.

Ví dụ số mô phỏng, chỉ tính tọa độ trong camera. Đầu vào là pixel đã sửa méo, cùng nội chuẩn với ảnh đó.

```python
from math import isfinite
def point_camera(u, v, z, fx, fy, cx, cy):
    if not all(map(isfinite, (u,v,z,fx,fy,cx,cy))) or min(z,fx,fy)<=0:
        raise ValueError("Kiểm tra lại nội chuẩn và độ sâu")
    return ((u-cx)*z/fx, (v-cy)*z/fy, z)
print(point_camera(380, 210, .40, 600, 600, 320, 240))
# x=0.04 m, y=-0.02 m, z=0.40 m
```

[INFERRED] Nếu muốn khép vòng bằng ảnh, trong mô phỏng đặt e = s(q) − s_đích, xấp xỉ Jacobian J = ∂s/∂q bằng sai phân FK và phép chiếu. Nghiệm giảm chấn Δq = −α Jᵀ(JJᵀ + λ²I)⁻¹e chỉ hợp lệ cục bộ. Một điểm ảnh cho hai ràng buộc nên không xác định toàn bộ cấu hình. Đánh giá đồng thời khoảng hở 3D, giới hạn khớp, mất điểm và độ trễ. Không gửi kết quả này trực tiếp đến servo. Xem [tích hợp chiều sâu](18_DEPTH_ESTIMATION_INTEGRATION.md).
