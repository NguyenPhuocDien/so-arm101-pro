// Giao diện Mô phỏng VLA. Chỉ gọi /api/vla/*. Ngoại lệ duy nhất: nút "Dừng khẩn tay thật" gọi /api/estop.
import { createRunner, demoPolicy, remotePolicy, DEMO_PROMPTS } from "./vla-core.js";
import { createVlaSim } from "./vla-sim.js";

const $ = s => document.querySelector(s);
const STATUS = { idle: "Sẵn sàng", running: "Đang chạy", success: "Hoàn thành", stopped: "Đã dừng", error: "Lỗi", unverified: "Model báo xong" };
let modelInfo = { available: false, model: "", reason: "đang kiểm tra…" };
let runner = null;

function note() {
  $("#modeNote").textContent = $("#policy").value === "demo"
    ? `DEMO — không phải model AI. Bộ điều khiển chạy theo luật có sẵn, lấy tọa độ khối từ simulator, không đọc ảnh. Chỉ hiểu: đưa đầu kẹp đến khối đỏ / khối xanh.${modelInfo.available ? "" : ` Model thật chưa dùng được: ${modelInfo.reason}`}`
    : `Model ${modelInfo.model}: mỗi bước gửi ảnh mô phỏng và chỉ dẫn tới Anthropic (có tính phí theo tài khoản của bạn).`;
}

function show(state) {
  const running = state.status === "running";
  $("#badge").textContent = running ? `${STATUS.running} · bước ${state.step}` : STATUS[state.status];
  $("#badge").dataset.status = state.status;
  $("#message").textContent = state.message;
  $("#lastAction").textContent = state.last === null ? "—" : JSON.stringify(state.last);
  $("#run").disabled = running;
  $("#stop").disabled = !running;
  $("#reset").disabled = false;
  $("#policy").disabled = running;
  $("#seen").hidden = !state.image;
  if (state.image) $("#seen").src = state.image;
  else $("#seen").removeAttribute("src");
}

for (const text of DEMO_PROMPTS) {
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = text.replace("Đưa đầu kẹp đến ", "");
  button.title = text;
  button.addEventListener("click", () => { $("#prompt").value = text; });
  $("#samples").append(button);
}
$("#policy").addEventListener("change", note);
note();

fetch("/api/vla/config").then(r => r.json()).then(info => {
  modelInfo = info;
  const option = $('#policy option[value="model"]');
  option.disabled = !info.available;
  option.textContent = info.available ? `Model Claude (${info.model})` : "Model Claude (chưa cấu hình)";
  note();
}).catch(() => {
  modelInfo.reason = "không hỏi được server.";
  note();
});

// Tay thật có thể còn đang giữ lực từ trang thiết bị. Esc ở đây chỉ dừng mô phỏng nên cần một nút riêng.
$("#realEstop").addEventListener("click", async () => {
  const button = $("#realEstop");
  button.textContent = "Đang gửi…";
  try {
    const reply = await fetch("/api/estop", { method: "POST", body: "{}" });
    if (!reply.ok) throw new Error(String(reply.status));
    button.textContent = "Đã gửi dừng khẩn tay thật";
  } catch {
    button.textContent = "THẤT BẠI — ngắt nguồn 12V ngay!";
  }
});

try {
  const sim = await createVlaSim($("#scene"));
  runner = createRunner(sim, show);
  const start = () => {
    $("#activePrompt").textContent = $("#prompt").value.trim() || "—";
    runner.run($("#prompt").value.trim(), $("#policy").value === "model" ? remotePolicy() : demoPolicy, Number($("#maxSteps").value));
  };
  $("#run").addEventListener("click", start);
  $("#stop").addEventListener("click", () => runner.stop());
  $("#reset").addEventListener("click", () => {
    $("#activePrompt").textContent = "—";
    runner.reset();
  });
  window.addEventListener("keydown", e => {
    if (e.key === "Escape") runner.stop();
  });
  window.addEventListener("pagehide", () => runner.stop());
  show(runner.state);
  $("#simInfo").textContent = "Khối 30 mm, lưới 50 mm. Chấm vàng là đầu kẹp. Đạt khi chấm vàng cách tâm khối không quá 20 mm.";
  window.vla = { sim, runner };
} catch (error) {
  $("#simInfo").textContent = `Không dựng được mô phỏng (cần WebGL): ${error.message}`;
}
