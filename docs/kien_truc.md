# Kiến trúc

## Năm repo

```mermaid
graph TD
  P[so-arm101-pro<br>chủ dự án] --> D[so101-device]
  P --> G[so101-games]
  P --> V[so101-vla]
  P --> T[so101-data]
  G -. "góc tay v1: /ports, /COM, /api/estop" .-> D
  V -. "chỉ nút Dừng khẩn tay thật" .-> D
  T -. "đọc tên tay trong config/arms.json" .-> D
```

Mũi tên liền là "ghim commit và cài". Mũi tên đứt là giao tiếp qua giao diện, không import mã của nhau. `tests/test_components.py` kiểm tra điều này.

| Giao diện | Chủ | Tài liệu, mẫu thử không cần thiết bị |
|---|---|---|
| Khu vực web v1 (`NAME`, `PAGE`, `get`, `post`) | repo này | Đầu `src/so101_studio/webkit.py` |
| Góc tay v1 | `so101-device` cấp, `so101-games` dùng | `components/games/docs/arm_input.md`, `arm_input_samples.json` |
| Môi trường VLA, bộ điều khiển từ xa | `so101-vla` | `components/vla/docs/env.md`, `policy.md`, `policy_samples.json` |
| Buổi thu, dataset, trạng thái trạm | `so101-data` | `components/data/docs/interfaces.md`, chạy `--sim` |
| Ai giữ cổng COM | `so101-device` | `components/device/docs/com_ports.md` |

`webkit.py` và `nav.css` được chép nguyên văn sang ba repo có web để mỗi repo chạy độc lập. Chưa cần một repo hợp đồng riêng vì chỉ có hai file nhỏ; test báo ngay nếu bản chép bị lệch.

## Cập nhật một phần, ví dụ trò chơi

Người làm game chỉ cần repo `so101-games`. Khi họ đã đẩy bản mới, chủ dự án làm:

```powershell
git -C components/games fetch
git -C components/games checkout COMMIT_MOI
npm test
git add components/games
git commit -m "Cập nhật games"
git push
```

Đừng dùng `git commit -am`: Web UI ghi cổng COM và hiệu chuẩn vào `config/arms.json`, và lệnh đó sẽ gộp cả file này vào commit.

Trên máy khác, lấy bản mới bằng hai lệnh. `git pull` một mình không đổi mã trong `components/`:

```powershell
git pull
git submodule update --init
```

Phần đã cài ở chế độ editable nên chỉ cần khởi động lại Web UI. Chạy lại `setup_web_env.ps1` khi phần đó đổi thư viện.

## Quay lại

- **Bản trước của một phần:** `git revert` commit cập nhật ở repo này, rồi `git submodule update components/games`, `npm test`, `git push`.
- **Bản trước khi tách:** tag `monorepo-cuoi`.

  ```powershell
  git worktree add ..\SO-ARM101_cu monorepo-cuoi
  ```

  Thư mục đó cần môi trường riêng theo README của tag, và phải chép `config/arms.json`, `data/station` hiện tại sang vì tag chỉ có cấu hình cũ. Đừng cài nó vào `.venv` đang dùng.

## Những chỗ chưa theo mẫu

- `ControllerState` trong `so101-device` vẫn là một lớp lớn (hơn 80 hàm). Tách tiếp sẽ động tới khóa và thứ tự lệnh dừng khẩn, nên chỉ làm khi có tay thật để thử lại.
- `mcp_arm.py` có lớp điều khiển LeRobot riêng, không đi qua `control`.
- Thu dữ liệu và train nằm chung một repo vì cùng một người đọc và cùng định dạng dataset; thư viện đã tách bằng extra `capture` và `train`. Nên tách repo khi có người chỉ train.
- `mcp_server/so101_pro_mcp.py` chỉ để cấu hình MCP cũ còn chạy.
