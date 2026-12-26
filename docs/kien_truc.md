# Kiến trúc

Dự án dùng **src layout** và chia lớp theo ý tưởng **ports and adapters**: quy tắc điều khiển nằm giữa, còn giao diện web, MCP và phần cứng nằm ngoài.

```
src/so101/
  arm.py, paths.py    tên khớp, đường dẫn: không phụ thuộc gì
  hardware/           giao thức servo STS3215, liệt kê cổng COM, bus bị E-STOP cắt được
  motion/             hiệu chuẩn, kiểm tra khớp, về gốc, tự chỉnh lực (chạy trên một bus)
  control/            ControllerState: backend, giới hạn khớp, teleop, E-STOP; đọc ghi cấu hình
  web/                HTTP server, pages/, static/, gọi model cho Mô phỏng VLA
  mcp_servers/        arm (điều khiển tay), collector (đi qua trạm thu)
  collection/         trạm thu dữ liệu, gộp dataset, train ACT; chạy bằng .venv-ai
  tools/              công cụ dòng lệnh
```

Quy tắc phụ thuộc: chỉ được import theo chiều xuống dưới.

```
web, mcp_servers, tools, collection
              |
           control
              |
            motion
              |
           hardware
```

`control` không biết HTTP. `web/vla_model.py` và `web/static/vla*.js` không import `control`: hành động VLA chỉ chạy trên tay ảo trong trình duyệt. Nút "Dừng khẩn tay thật" là lệnh duy nhất trang VLA gửi tới tay.

## Những chỗ chưa theo mẫu

- `ControllerState` vẫn là một lớp lớn (hơn 80 hàm). Ba backend cùng nằm trong đó thay vì là ba adapter riêng. Tách tiếp sẽ động tới khóa và thứ tự lệnh E-STOP, nên chỉ làm khi có tay thật để thử lại.
- `mcp_servers/arm.py` có lớp điều khiển LeRobot riêng, không đi qua `control`.
- `collection` là một ứng dụng riêng với môi trường riêng; nó chỉ dùng chung `arm`, `paths` và `hardware`.
- `mcp_server/so101_pro_mcp.py` chỉ để cấu hình MCP cũ còn chạy. Xóa được khi mọi cấu hình đã đổi sang `-m so101.mcp_servers.arm`.

## Nguồn tham khảo

- [src layout vs flat layout](https://packaging.python.org/discussions/src-layout-vs-flat-layout/) (Python Packaging User Guide): code nằm trong `src/` thì phải cài gói mới chạy được, tránh lỡ import nhầm bản đang sửa.
- [Hexagonal architecture](https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/hexagonal-architecture.html) (AWS): lõi nói chuyện với bên ngoài qua cổng và adapter.
- [ADR-006 của cosalette](https://ff-fab.github.io/cosalette/adr/ADR-006-hexagonal-architecture/): một dự án điều khiển thiết bị áp dụng quy tắc phụ thuộc một chiều và adapter chạy thử.
