# 04 · Từ pixel đến khối nằm trong hộp

## 1. Hệ quy chiếu là một phần của dữ liệu

Ký hiệu ᴬTᴮ biến tọa độ từ B về A. Chọn W làm mốc bàn, B làm đế, C là camera, O là khối, Jᵢ là từng khớp và E là dụng cụ. Ảnh dùng pixel (u,v), không gian Descartes dùng (x,y,z) theo mét. Không gian khớp dùng q. Không gian nhiệm vụ chỉ chứa những đại lượng cần kiểm soát, chẳng hạn vị trí tâm kẹp và góc xoay trong mặt bàn.

Ma trận thuần nhất T thuộc SE(3) có khối trên [R t], hàng cuối [0 0 0 1]. R trực chuẩn, det R = 1, t là vectơ tịnh tiến. Điểm có tọa độ cuối 1, hướng có tọa độ cuối 0. Nghịch đảo có Rᵀ và −Rᵀt. Euler cần ghi thứ tự trục và có thể gặp khóa khớp tọa độ. Quaternion đơn vị dùng bốn số, q và −q mô tả cùng phép quay. Cần thống nhất vị trí thành phần vô hướng khi trao đổi thư viện.

## 2. Định vị khối

Sau khử méo, một pixel chỉ cho tia r = K⁻¹[u,v,1]ᵀ. Với độ sâu dọc trục quang Z, pC = Zr. Với khoảng cách tới tâm camera s, pC = sr/‖r‖. Khi chỉ có mặt phẳng nᵀpC + d = 0 đã hiệu chuẩn, Z = −d/(nᵀr). Loại giao điểm sau camera và tia gần song song. Mặt trên khối cao hơn bàn, dùng mặt bàn cho pixel đỉnh sẽ gây sai số.

~~~python
# Ví dụ giả lập, mét. Máy ảnh nhìn xuống, các trục y,z đảo dấu
u,v,fx,fy,cx,cy,Z = 380,270,600,600,320,240,0.50
x,y = (u-cx)*Z/fx, (v-cy)*Z/fy
p_base = (0.2+x, 0.1-y, 0.55-Z)
# (0.25, 0.075, 0.05)
~~~

Ở đây ᴮTᶜ có R = diag(1,−1,−1) và t = (0,2 / 0,1 / 0,55) m. Với camera cổ tay, dùng ᴮTᴱ(q tại lúc chụp) ᴱTᶜ. Chênh một pixel tạo khoảng 0,83 mm theo x trong ví dụ nếu Z cố định. Sai số ngoại chuẩn và trễ chuyển động còn cộng thêm.

## 3. Từ điểm đến cấu hình khớp

Từ mask, ước lượng hai mặt đối diện để kẹp. Chọn nhiều ᴼTᴱ ứng viên theo đối xứng khối, nhân ᴮTᴼ ᴼTᴱ. Phải tính độ dày má, khoảng mở và khoảng hở phía trên. Một điểm tâm không xác định được tư thế gắp.

Động học thuận (FK) nhân lần lượt T_gốc,i Rz(qᵢ) từ đế tới cổ tay rồi nhân biến đổi cố định tới E. Tham số Denavit–Hartenberg chuẩn mô tả một bước bằng Rz(θ) Tz(d) Tx(a) Rx(α). URDF đã cho gốc và trục nên không cần tự đoán bảng DH. Đọc [giới hạn và trục](02_HARDWARE_ANALYSIS.md).

Động học nghịch (IK) tìm q khiến f(q) gần đích. Jacobian J = ∂f/∂q ánh xạ vận tốc khớp sang vận tốc nhiệm vụ. Cột vị trí của khớp quay là zᵢ × (pE−pᵢ), tất cả cùng frame. Với pose đầy đủ J có 6 hàng, 5 cột, hạng tối đa 5. Nếu chỉ yêu cầu xyz và hạng bằng 3, còn hai hướng dư cục bộ để tránh biên. Kỳ dị xảy ra khi hạng giảm so với mức tối đa thường đạt, chẳng hạn tay phẳng duỗi thẳng khó tiến tiếp theo phương duỗi.

~~~text
Cho từng tư thế ứng viên và từng hạt giống q trong mô phỏng
  tính sai số e = đích trừ dự báo trên các thành phần đã chọn
  với hướng dùng log của phép quay tương đối trong cùng hệ trục
  cân trọng số để sai số mét và radian so sánh được
  giải (JᵀJ + λ²I) Δq = Jᵀe sau khi đã cân cả J và e
  thử bước ngắn giảm sai số, loại va chạm và vi phạm biên
  dừng nếu đạt dung sai đã định hoặc hết ngân sách
  kiểm tra lại bằng FK độc lập, trả thất bại nếu không đạt
~~~

Nhiều hạt giống giúp phân biệt nghiệm cục bộ với đích thật sự ngoài tầm. Không có bảo đảm hội tụ toàn cục.

## 4. Lập kế hoạch, lực và kiểm chứng

Tạo điểm mốc trước gắp, tiếp cận, đóng kẹp, nhấc, đi qua thành hộp, hạ, nhả, rút. Đường đi chỉ mô tả hình học. Quỹ đạo còn gắn thời gian. Nội suy q(s) = (1−s)q₀ + sq₁ có thể khiến đầu kẹp đi cung cong. Đoạn tiếp cận thẳng cần lấy mẫu đường Descartes và giải IK liên tục. Dùng s = 3r²−2r³ với r = t/T để vận tốc hai đầu bằng 0. Kiểm cả gia tốc và va chạm giữa các mốc, kể cả khối đang mang.

Phát hiện va chạm trả kết quả hình học. Tránh va chạm thay đổi đường. RRT mở rộng cây tới mẫu ngẫu nhiên qua cạnh hợp lệ. RRT* xét nối lại lân cận để giảm chi phí. Tối ưu quỹ đạo có thể làm mượt đường ban đầu với phạt gần vật cản, vẫn phải kiểm tra lại.

Phương trình khớp M(q)q̈ + C(q,q̇)q̇ + g(q) + τ_ma sát = τ_động cơ + JᵀF_ngoài tách quán tính, hiệu ứng vận tốc, trọng lực và ma sát. Bù trọng lực cần mô hình khối lượng, tâm khối và giao diện điều khiển phù hợp. Không suy ra khả năng đặt mô-men trực tiếp từ mô hình này.

Trong mô phỏng, ánh xạ các mẫu quỹ đạo sang đích vị trí rồi so phản hồi theo thời gian. Tách ba biến cố thành công gồm vật đi theo kẹp khi nhấc, còn trong kẹp khi qua thành hộp và ở lại trong hộp sau khi rút tay. Kiểm tra qua nhiều khung hình hoặc trạng thái simulator. Độ mở kẹp đơn lẻ không chứng minh giữ vật. So sánh tỷ lệ thất bại từng giai đoạn khi thêm nhiễu Z và nhiễu ngoại chuẩn riêng biệt.

**Nguồn 26/12/2026.** [Modern Robotics, IK số](https://modernrobotics.northwestern.edu/nu-gm-book-resource/6-2-numerical-inverse-kinematics-part-1-of-2/), [lập kế hoạch](https://modernrobotics.northwestern.edu/nu-gm-book-resource/10-1-overview-of-motion-planning/) và [mô hình TheRobotStudio](https://github.com/TheRobotStudio/SO-ARM100/blob/main/Simulation/SO101/so101_new_calib.urdf). Cao về nguyên lý và cấu trúc. Thuật toán và phép tính là đề xuất minh họa, chưa kiểm nghiệm trên robot.
