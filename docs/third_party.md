# Mã nguồn bên thứ ba

Các thư mục này không nằm trong git. `setup_web_env.ps1` và `setup_ai_env.ps1` tự tải và vá `lerobot/` khi chưa có. Làm tay thì:

```powershell
git clone https://github.com/huggingface/lerobot.git lerobot
git -C lerobot checkout 9f44766
git -C lerobot apply ..\components\data\patches\lerobot.patch
```

Bản vá làm bước ghi hành trình khi calib chỉ nhận Enter sau khi mọi khớp đã được xoay.

| Thư mục | Nguồn | Commit | Dùng để |
|---|---|---|---|
| `lerobot/` | huggingface/lerobot | 9f44766 + `components/data/patches/lerobot.patch` | Bắt buộc: driver, thu dữ liệu, train |
| `vendor/robot_MCP` | IliaLarchenko/robot_MCP | 5087718 | Tham khảo |
| `vendor/so101-mcp` | Tibe31/so101-mcp | 4507d3a | Tham khảo |
| `vendor/ui_skills/anthropic-skills` | anthropics/skills | 719bc4d | Skill cho AI agent |
| `vendor/ui_skills/ui-ux-pro-max-skill` | nextlevelbuilder/ui-ux-pro-max-skill | b3e87f8 | Skill cho AI agent |
| `vendor/ui_skills/vercel-skills` | vercel-labs/agent-skills | 18e8440 | Skill cho AI agent |

Three.js và mô hình SO-101 nằm trong từng phần, kèm giấy phép: xem `components/<phần>/docs/third_party.md`.
