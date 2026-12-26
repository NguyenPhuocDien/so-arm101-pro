"""Gọi model Claude cho không gian Mô phỏng VLA: nhận ảnh mô phỏng + chỉ dẫn, trả về MỘT hành động.

Module này không đụng tới cổng COM, ControllerState hay bất kỳ lệnh servo nào. Hành động trả về được
trình duyệt kiểm tra (static/vla-core.js) rồi mới áp dụng lên tay ảo.

Cấu hình (biến môi trường, đọc khi server chạy):
    ANTHROPIC_API_KEY (hoặc ANTHROPIC_AUTH_TOKEN, hoặc đăng nhập bằng `ant auth login`)
    SO101_VLA_MODEL    mặc định claude-opus-5-6
    ANTHROPIC_BASE_URL chỉ cần khi đi qua proxy
"""

from __future__ import annotations

import base64
import binascii
import importlib.util
import json
import os
from pathlib import Path
from typing import Any

DEFAULT_MODEL = "claude-opus-5-6"
MAX_PROMPT_CHARS = 500
IMAGE_PREFIX = "data:image/jpeg;base64,"

SYSTEM_PROMPT = """You control the gripper tip of a simulated SO-101 robot arm. No real hardware is connected.

The image is a render of the simulator with two orthographic views side by side, 480x480 pixels each.
World frame: x = forward away from the robot base, y = to the robot's left, z = up. Units are millimetres.
LEFT half, TOP view (looking straight down): image up = +x, image left = +y.
RIGHT half, SIDE view (looking along +y): image right = +x, image up = +z. The table surface is z = 0.
Grid lines are 50 mm apart. The yellow ball marks the gripper tip. The cubes are 30 mm wide.

Each turn you receive a fresh image taken after your previous action. Reply with exactly one action:
- {"type":"move_tcp","dx_mm":..,"dy_mm":..,"dz_mm":..} moves the gripper tip by that offset.
  Each component must be between -30 and 30.
- {"type":"done","dx_mm":0,"dy_mm":0,"dz_mm":0} when the instruction is complete, or cannot be done
  with tip motion alone (the gripper cannot grasp in this simulator).
Follow the user's instruction. Approach an object from above so the arm does not sweep through it."""

ACTION_SCHEMA = {
    "type": "object",
    "properties": {
        "type": {"type": "string", "enum": ["move_tcp", "done"]},
        "dx_mm": {"type": "number"},
        "dy_mm": {"type": "number"},
        "dz_mm": {"type": "number"},
    },
    "required": ["type", "dx_mm", "dy_mm", "dz_mm"],
    "additionalProperties": False,
}


class VlaError(Exception):
    """Lỗi có câu giải thích để hiện cho người dùng; status là mã HTTP trả về."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


def model_name() -> str:
    return os.environ.get("SO101_VLA_MODEL") or DEFAULT_MODEL


def _has_credentials() -> bool:
    if any(os.environ.get(k) for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE")):
        return True
    folder = os.environ.get("ANTHROPIC_CONFIG_DIR")
    candidates = [Path(folder)] if folder else [Path.home() / ".config" / "anthropic"]
    if not folder and os.environ.get("APPDATA"):
        candidates.append(Path(os.environ["APPDATA"]) / "Anthropic")
    return any((c / "credentials").is_dir() or (c / "configs").is_dir() for c in candidates)


def config() -> dict[str, Any]:
    """Cho giao diện biết có chọn được model thật hay không. Không gọi ra mạng."""
    reason = ""
    if importlib.util.find_spec("anthropic") is None:  # Chưa import ở đây: lần import đầu mất vài giây
        reason = "Chưa cài SDK: uv pip install --python .venv\\Scripts\\python.exe anthropic"
    if not reason and not _has_credentials():
        reason = "Chưa có thông tin đăng nhập (ant auth login hoặc ANTHROPIC_API_KEY), rồi khởi động lại Web UI."
    return {"available": not reason, "model": model_name(), "reason": reason}


def _observation(body: dict[str, Any]) -> tuple[str, str, str]:
    """Kiểm tra dữ liệu từ trình duyệt; trả về (ảnh base64, chỉ dẫn, mô tả bước)."""
    image, instruction, tcp = body.get("image"), body.get("instruction"), body.get("tcp_mm")
    if not isinstance(image, str) or not image.startswith(IMAGE_PREFIX):
        raise VlaError("Thiếu ảnh mô phỏng dạng JPEG.")
    data = image[len(IMAGE_PREFIX) :]
    try:
        base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError) as error:
        raise VlaError("Ảnh base64 không hợp lệ.") from error
    if not isinstance(instruction, str) or not 0 < len(instruction.strip()) <= MAX_PROMPT_CHARS:
        raise VlaError(f"Chỉ dẫn phải dài từ 1 đến {MAX_PROMPT_CHARS} ký tự.")
    if not (isinstance(tcp, list) and len(tcp) == 3 and all(isinstance(v, (int, float)) for v in tcp)):
        raise VlaError("Thiếu vị trí đầu kẹp.")
    history = body.get("history")
    recent = json.dumps(history[-6:] if isinstance(history, list) else [])[:1500]
    text = (
        f"Instruction: {instruction.strip()}\n"
        f"Current gripper tip [x, y, z] mm: {[round(float(v)) for v in tcp]}\n"
        f"Step {int(body.get('step', 1))} of {int(body.get('max_steps', 30))}. Previous actions: {recent}"
    )
    return data, instruction, text


def act(body: dict[str, Any]) -> dict[str, Any]:
    image, _, text = _observation(body)
    status = config()
    if not status["available"]:
        raise VlaError(status["reason"], 503)
    import anthropic

    try:
        response = anthropic.Anthropic(timeout=60.0, max_retries=1).beta.messages.create(
            model=model_name(),
            max_tokens=4000,
            system=SYSTEM_PROMPT,
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": ACTION_SCHEMA}},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": image}},
                        {"type": "text", "text": text},
                    ],
                }
            ],
        )
    except anthropic.AuthenticationError as error:
        raise VlaError("Model từ chối thông tin đăng nhập.", 502) from error
    except anthropic.RateLimitError as error:
        raise VlaError("Model đang giới hạn tần suất, thử lại sau.", 502) from error
    except anthropic.APIStatusError as error:
        raise VlaError(f"Model trả lỗi HTTP {error.status_code}: {error.message}", 502) from error
    except anthropic.APIConnectionError as error:
        raise VlaError("Không kết nối được tới model.", 502) from error
    except anthropic.AnthropicError as error:
        raise VlaError(f"Lỗi SDK: {error}", 502) from error

    if response.stop_reason != "end_turn":
        raise VlaError(f"Model không trả về hành động (stop_reason: {response.stop_reason}).", 502)
    answer = next((block.text for block in response.content if block.type == "text"), "")
    try:
        action = json.loads(answer)
    except ValueError as error:
        raise VlaError("Model trả về nội dung không phải JSON.", 502) from error
    return {"action": action, "model": response.model}
