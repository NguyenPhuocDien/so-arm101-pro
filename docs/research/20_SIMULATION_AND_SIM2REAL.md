# Mô phỏng • đối chiếu hệ quy chiếu trước khi học

[TheRobotStudio](https://github.com/TheRobotStudio/SO-ARM100/blob/main/Simulation/SO101/README.md) đặt SO101 trong thư mục Simulation/SO101 của kho có tên SO-ARM100. [VERIFIED] scene.xml dùng so101_new_calib.xml theo quy ước zero giữa miền, so101_old_calib.xml lấy tay duỗi ngang. URDF leader có phần cò khác, thông số quán tính ước lượng. Dùng đúng model follower. Mô hình CAD không tự xác nhận điện áp, backlash hoặc động lực học bản Pro.

|Lựa chọn|Tài sản → đầu ra|Khi dùng|
|---|---|---|
|[MuJoCo](https://mujoco.readthedocs.io/)|MJCF, mesh → trạng thái và tiếp xúc|FK, test nhanh CPU|
|[Gazebo](https://gazebosim.org/docs/latest/)|SDF và plugin → sensor, ROS bridge|kiểm integration, cần kiểm chuyển đổi URDF|
|[Isaac Sim](https://docs.isaacsim.omniverse.nvidia.com/latest/)|USD → render và dynamics|camera tổng hợp|
|[Isaac Lab](https://github.com/isaac-sim/IsaacLabTutorial)|cảnh và task → batch rollout|RL, distill, xem dự án lọ ở chương 19|

## Thực hành chỉ trong sim [PROPOSED]

1. Tải scene kèm mesh theo cùng revision, ghi hash. Dùng đoạn dưới khi đã có MuJoCo.
2. Xem tư thế mặc định và trục trên viewer. Đối chiếu frame gốc với sơ đồ lắp.
3. Thay từng q riêng trong bản sao dữ liệu sim, kiểm chiều kẹp và va chạm. Không ánh xạ qpos theo ID servo một cách ngầm định.
4. Kiểm FK ở các mốc bằng vị trí site TCP hoặc điểm gắn đã định nghĩa.
5. Tạo đích từ FK, thử giải IK từ nhiều khởi tạo. Chấm residual vị trí và hướng khả thi, không yêu cầu nghiệm góc duy nhất.
6. Thêm bàn, khối và hộp. Kiểm contact và khả năng xuyên hình. Đặt tiêu chí khối nằm trong hộp sau khi nhả.
7. Ghi demo bằng planner trong sim, lưu seed và cờ thất bại.
8. Học BC rồi ACT từ cùng split.
9. Giữ riêng dải ánh sáng, trễ, ma sát và sai lệch camera. Báo khoảng tin cậy theo cảnh.
10. Trước chuyển giao, so video và log thụ động với sim, kiểm zero và đơn vị. Dừng ở rà soát chương 27.

```python
import mujoco as mj
m = mj.MjModel.from_xml_path("Simulation/SO101/scene.xml")
d = mj.MjData(m)
mj.mj_forward(m, d)
for i in range(m.njnt):
    print(m.joint(i).name, m.jnt_axis[i], m.jnt_range[i])
```
