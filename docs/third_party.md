# Mã nguồn bên thứ ba

Các thư mục này không nằm trong git. Tải lại đúng bản đã dùng:

```powershell
git clone https://github.com/huggingface/lerobot.git lerobot
git -C lerobot checkout 9f44766
git -C lerobot apply ..\patches\lerobot.patch
```

Bản vá làm bước ghi hành trình khi calib chỉ nhận Enter sau khi mọi khớp đã được xoay.

| Thư mục | Nguồn | Commit | Dùng để |
|---|---|---|---|
| `lerobot/` | huggingface/lerobot | 9f44766 + `patches/lerobot.patch` | Bắt buộc: driver, thu dữ liệu, train |
| `vendor/robot_MCP` | IliaLarchenko/robot_MCP | 5087718 | Tham khảo |
| `vendor/so101-mcp` | Tibe31/so101-mcp | 4507d3a | Tham khảo |
| `vendor/ui_skills/anthropic-skills` | anthropics/skills | 719bc4d | Skill cho AI agent |
| `vendor/ui_skills/ui-ux-pro-max-skill` | nextlevelbuilder/ui-ux-pro-max-skill | b3e87f8 | Skill cho AI agent |
| `vendor/ui_skills/vercel-skills` | vercel-labs/agent-skills | 18e8440 | Skill cho AI agent |

Có trong git, kèm giấy phép: Three.js (`src/so101/web/static/vendor/three`), mô hình SO-101 (`static/so101`, `static/sort_duo`).
