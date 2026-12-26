// Lõi của Mô phỏng VLA: định dạng hành động, kiểm tra, bộ điều khiển Demo và vòng lặp.
// Không đụng DOM, không gọi API điều khiển tay: chỉ làm việc với simulator được truyền vào.

export const LIMITS = Object.freeze({
  maxStepMm: 30, // mỗi thành phần dx, dy, dz trong một bước
  workspaceMm: Object.freeze({ x: [80, 360], y: [-250, 250], z: [15, 300] }),
  toleranceMm: 20, // đầu kẹp cách tâm khối không quá mức này là đạt
  maxSteps: 30,
});

export const TARGETS = Object.freeze({ red: "khối đỏ", blue: "khối xanh" });
const KEYS = ["dx_mm", "dy_mm", "dz_mm"];
const AXES = ["x", "y", "z"];

export class ActionError extends Error {}

/**
 * Hành động: {type:"move_tcp", dx_mm, dy_mm, dz_mm} (mm, hệ đế robot: x ra trước, y sang trái, z lên)
 * hoặc {type:"done"}. Trả về {type:"done"} hoặc {type:"move_tcp", delta, target}; sai thì ném ActionError.
 */
export function validateAction(action, tcpMm) {
  if (!action || typeof action !== "object" || Array.isArray(action)) throw new ActionError("Hành động phải là một object.");
  if (action.type !== "move_tcp" && action.type !== "done") throw new ActionError(`Hành động không được hỗ trợ: ${String(action.type)}.`);
  const extra = Object.keys(action).filter(k => k !== "type" && !KEYS.includes(k));
  if (extra.length) throw new ActionError(`Hành động có trường lạ: ${extra.join(", ")}.`);
  if (action.type === "done") {
    if (KEYS.some(k => k in action && action[k] !== 0)) throw new ActionError("Hành động done không được kèm chuyển động.");
    return { type: "done" };
  }
  const delta = KEYS.map(k => {
    const v = action[k];
    if (typeof v !== "number" || !Number.isFinite(v)) throw new ActionError(`${k} phải là một số.`);
    if (Math.abs(v) > LIMITS.maxStepMm) throw new ActionError(`${k} = ${v} vượt giới hạn ±${LIMITS.maxStepMm} mm mỗi bước.`);
    return v;
  });
  const target = delta.map((v, i) => tcpMm[i] + v);
  target.forEach((v, i) => {
    const [lo, hi] = LIMITS.workspaceMm[AXES[i]];
    // Cho phép đi từ ngoài biên trở vào, không cho đi xa thêm
    if ((v < lo && delta[i] < 0) || (v > hi && delta[i] > 0)) {
      throw new ActionError(`Đích ${AXES[i]} = ${Math.round(v)} mm nằm ngoài vùng làm việc ${lo}..${hi} mm.`);
    }
  });
  return { type: "move_tcp", delta, target };
}

export const DEMO_PROMPTS = ["Đưa đầu kẹp đến khối màu đỏ", "Đưa đầu kẹp đến khối màu xanh"];

/** Nhận đúng một mẫu câu: [đưa/di chuyển…] [đầu kẹp] đến/chạm [khối] đỏ|xanh. Câu khác trả về null. */
export function parseInstruction(text) {
  const s = String(text).normalize("NFC").toLowerCase().replace(/[.!]+\s*$/, "").replace(/\s+/g, " ").trim();
  const vi = /^(?:(?:hãy|xin) )?(?:(?:đưa|di chuyển) (?:(?:đầu |mỏ )?kẹp |tay(?: robot)? )?(?:đến|tới|chạm(?: vào)?)|chạm(?: vào)?) (?:khối (?:hộp )?|cục )?(?:màu )?(đỏ|xanh)(?: (?:dương|lam))?$/;
  const en = /^(?:please )?(?:move|bring|go|reach)(?: (?:the )?(?:gripper|end effector|tip))?(?: to)? (?:the )?(red|blue) (?:cube|block)$|^(?:please )?touch (?:the )?(red|blue) (?:cube|block)$/;
  const m = s.match(vi) ?? s.match(en);
  if (!m) return null;
  const color = m[1] ?? m[2];
  return { target: color === "đỏ" || color === "red" ? "red" : "blue" };
}

/**
 * Bộ điều khiển Demo: xác định, KHÔNG đọc ảnh — lấy tọa độ khối thẳng từ simulator (privileged).
 * Đi ngang ở trên cao rồi hạ xuống.
 */
export const demoPolicy = {
  name: "Demo",
  accepts(instruction) {
    return parseInstruction(instruction)
      ? null
      : `Chỉ dẫn nằm ngoài phạm vi Demo. Demo chỉ đưa đầu kẹp tới khối đỏ hoặc khối xanh, ví dụ: “${DEMO_PROMPTS[0]}”.`;
  },
  async act({ tcp_mm, privileged }) {
    const [x, y, z] = privileged.target_mm;
    const above = Math.hypot(x - tcp_mm[0], y - tcp_mm[1]) > 8;
    const goal = [x, y, above ? Math.max(z + 60, Math.min(tcp_mm[2], z + 90)) : z + 4];
    const [dx_mm, dy_mm, dz_mm] = goal.map((v, i) => Math.round(Math.max(-25, Math.min(25, v - tcp_mm[i])) * 10) / 10);
    return { type: "move_tcp", dx_mm, dy_mm, dz_mm };
  },
};

/** Model thật qua server. Chỉ gửi ảnh, chỉ dẫn, vị trí đầu kẹp và lịch sử — không gửi tọa độ khối. */
export function remotePolicy(fetchFn = (...args) => fetch(...args)) {
  return {
    name: "Claude",
    accepts: () => null,
    async act({ image, instruction, tcp_mm, step, max_steps, history }, signal) {
      const r = await fetchFn("/api/vla/act", {
        method: "POST",
        body: JSON.stringify({ image, instruction, tcp_mm, step, max_steps, history }),
        signal,
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(data.error || `Lỗi máy chủ (${r.status})`);
      return data.action;
    },
  };
}

/**
 * Vòng lặp quan sát → model → kiểm tra → thực thi → quan sát lại.
 * sim: { observe() -> {image, tcp_mm}, targetMm(color), distanceMm(color), moveTo(mm, cancelled), reset() }
 * Mỗi lần run/stop/reset tăng "generation": phản hồi của lượt cũ đến muộn bị bỏ, không làm tay ảo nhúc nhích.
 */
export function createRunner(sim, onChange = () => {}) {
  let generation = 0;
  let abort = null;
  const state = { status: "idle", message: "", step: 0, last: null, history: [], image: null, target: null };
  const set = patch => { Object.assign(state, patch); onChange(state); };
  const cancel = () => { generation++; abort?.abort(); abort = null; };

  async function run(instruction, policy, maxSteps = LIMITS.maxSteps) {
    cancel();
    const mine = generation;
    const stale = () => mine !== generation;
    abort = new AbortController();
    const steps = Math.max(1, Math.min(LIMITS.maxSteps * 2, Math.floor(maxSteps) || LIMITS.maxSteps));
    const target = parseInstruction(instruction)?.target ?? null;
    set({ status: "running", message: "", step: 0, last: null, history: [], image: null, target });
    const reached = () => target !== null && sim.distanceMm(target) <= LIMITS.toleranceMm;
    const success = () => set({ status: "success", message: `Đầu kẹp cách ${TARGETS[target]} ${sim.distanceMm(target).toFixed(0)} mm (đạt khi ≤ ${LIMITS.toleranceMm} mm).` });
    const fail = message => set({ status: "error", message });
    try {
      if (!String(instruction).trim()) return fail("Hãy nhập chỉ dẫn.");
      const refused = policy.accepts(instruction);
      if (refused) return fail(refused);
      if (reached()) return success();
      for (let step = 1; step <= steps; step++) {
        const seen = sim.observe();
        set({ step, image: seen.image });
        const raw = await policy.act({
          image: seen.image, instruction, tcp_mm: seen.tcp_mm, step, max_steps: steps, history: state.history.slice(),
          ...(policy === demoPolicy ? { privileged: { target_mm: sim.targetMm(target) } } : {}),
        }, abort.signal);
        if (stale()) return;
        set({ last: raw });
        const action = validateAction(raw, seen.tcp_mm);
        if (action.type === "done") {
          if (reached()) return success();
          if (target) return fail(`Model báo xong nhưng đầu kẹp còn cách ${TARGETS[target]} ${sim.distanceMm(target).toFixed(0)} mm.`);
          return set({ status: "unverified", message: "Model báo xong. Simulator không có điều kiện kiểm chứng cho chỉ dẫn này." });
        }
        await sim.moveTo(action.target, stale);
        if (stale()) return;
        set({ history: [...state.history, raw] });
        if (reached()) return success();
      }
      fail(`Đã hết ${steps} bước mà chưa đạt.`);
    } catch (e) {
      if (!stale()) fail(e instanceof ActionError ? `Hành động bị từ chối: ${e.message}` : e.message);
    }
  }

  function stop() {
    if (state.status !== "running") return;
    cancel();
    set({ status: "stopped", message: "Đã dừng theo yêu cầu." });
  }

  function reset() {
    cancel();
    sim.reset();
    set({ status: "idle", message: "", step: 0, last: null, history: [], image: null, target: null });
  }

  return { run, stop, reset, state };
}
