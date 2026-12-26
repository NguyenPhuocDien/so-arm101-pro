"use strict";

const JOINTS = [
  { id: 1, idx: "J1", key: "shoulder_pan",  label: "Xoay đế" },
  { id: 2, idx: "J2", key: "shoulder_lift", label: "Nâng vai" },
  { id: 3, idx: "J3", key: "elbow_flex",    label: "Gập khuỷu" },
  { id: 4, idx: "J4", key: "wrist_flex",    label: "Gập cổ tay" },
  { id: 5, idx: "J5", key: "wrist_roll",    label: "Xoay cổ tay" },
  { id: 6, idx: "J6", key: "gripper",       label: "Ngàm kẹp" },
];

const ROLE_INFO = {
  follower: { name: "Follower", vRange: [10.8, 13.2], vSpec: "12V ± 10%" },
  leader:   { name: "Leader",   vRange: [4.4, 5.8],   vSpec: "5V (4.4–5.8V)" },
};

const BACKEND_LABELS = {
  mock: "Mô phỏng",
  observe: "Theo dõi tay thật",
  lerobot: "LeRobot SDK",
  feetech_raw: "Serial trực tiếp",
};

const TEMP_WARN = 55;
const BASE_X = 172;
const BASE_Y = 308;
const LINK_LEN = [92, 84, 52];
const LINK_ZERO_DEG = [0, 90, 0]; // Theo URDF: ở góc 0, cẳng tay vuông góc với bắp tay
const LOST_MSG = "Mất kết nối tới server nội bộ: ";
const ESTOP_MSG = "DỪNG KHẨN CẤP ";

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const store = {
  get: (k, d) => { try { const v = localStorage.getItem("so101s." + k); return v === null ? d : JSON.parse(v); } catch { return d; } },
  set: (k, v) => { try { localStorage.setItem("so101s." + k, JSON.stringify(v)); } catch {} },
};

let S = null;
let rackBuilt = false;
let activeRole = store.get("activeRole", "follower");
let ports = null;
let hwRoster = null;
let calibState = null;
let calibPollTimer = null;
const targets = { follower: {}, leader: {} };
const pings = { follower: null, leader: null };
const movingUntil = {};
let clearedSig = "";
let lastCfgPorts = "";
let draggingJoint = null;
const arm3dView = createArm3dView($("#arm3dCanvas"), {
  role: $("#arm3dRole"), reset: $("#arm3dReset"), joints: $("#arm3dJoints"),
  zero: $("#arm3dZero"), observed: $("#arm3dObserved"), syncPreview: $("#arm3dSyncPreview"),
}, JOINTS);
const stageViews = {
  threeD: $("#threeDView"),
  kinematics: $("#kinematicsView"),
  camera: $("#cameraView"),
};

/* ---------------- API ---------------- */
const pendingPosts = new Set();
async function api(url, body) {
  const opts = body === undefined ? {} : { method: "POST", body: JSON.stringify(body) };
  const sent = fetch(url, opts);
  if (body !== undefined && url !== "/api/estop") {
    pendingPosts.add(sent);
    const done = () => pendingPosts.delete(sent);
    sent.then(done, done);
  }
  const r = await sent;
  let data = {};
  try { data = await r.json(); } catch {}
  if (!r.ok) throw new Error(data.error || `Lỗi máy chủ (${r.status})`);
  return data;
}

function showFault(msg) {
  $("#bannerText").textContent = msg;
  $("#banner").hidden = false;
}

const bannerStarts = text => !$("#banner").hidden && $("#bannerText").textContent.startsWith(text);

async function run(fn) {
  try {
    await fn();
    if (!bannerStarts(ESTOP_MSG)) $("#banner").hidden = true;
  } catch (e) {
    dropTargets(); // Lệnh bị từ chối: thanh trượt phải quay về góc đo thật
    if (!bannerStarts(ESTOP_MSG)) showFault(e.message);
    refresh();
  }
}

function dropTargets() {
  targets.follower = {};
  targets.leader = {};
}

/* ---------------- Gắp đồ trong phòng lab ảo (chỉ chế độ Mô phỏng) ---------------- */
let labBusy = false;
async function labPick() {
  const lab = arm3dView.lab();
  if (!lab) throw new Error("Mô hình 3D chưa nạp xong.");
  if (S.backend !== "mock") throw new Error("Tự gắp chỉ chạy ở chế độ Mô phỏng.");
  if (labBusy) return;
  const item = lab.world.items.find(i => i.id === $("#labItem").value);
  const at = item.mesh.position, bin = lab.world.bin, limits = S.config.joint_limits_deg;
  const plan = [[at.x, at.y, at.z + 0.07], [at.x, at.y, at.z], [bin.x, bin.y, 0.11], [bin.x, bin.y, 0.05]]
    .map(point => lab.solve(point, limits));
  if (plan.some(pose => !pose)) throw new Error(`${item.label} nằm ngoài tầm với của tay.`);
  const [above, grab, overBin, inBin] = plan;
  const bounds = S.config.gripper_bounds?.follower;
  const [lo, hi] = bounds && Number.isFinite(bounds.closed_deg) ? [bounds.closed_deg, bounds.open_deg] : limits.gripper;
  const jaw = percent => Math.round((lo + (hi - lo) * percent / 100) * 10) / 10;
  const roll = S.arms.follower.wrist_roll.position_deg;
  const pose = (angles, grip) => ({ shoulder_pan: angles[0], shoulder_lift: angles[1], elbow_flex: angles[2], wrist_flex: angles[3], wrist_roll: roll, gripper: jaw(grip) });
  const seq = estopSeq;
  const glide = async (goal, ms) => {
    const from = Object.fromEntries(Object.keys(goal).map(j => [j, S.arms.follower[j].position_deg]));
    for (let i = 1, steps = Math.ceil(ms / 60); i <= steps; i++) {
      assertNotStopped(seq);
      if (S.backend !== "mock") throw new Error("Đã rời chế độ Mô phỏng — dừng tự gắp.");
      const t = i / steps, ease = t * t * (3 - 2 * t);
      render(await api("/api/move", { side: "follower", targets: Object.fromEntries(Object.entries(goal).map(([j, v]) => [j, Math.round((from[j] + (v - from[j]) * ease) * 100) / 100])) }));
      await new Promise(done => setTimeout(done, 45));
    }
    await new Promise(done => setTimeout(done, 350));
  };
  labBusy = true;
  try {
    await glide(pose(above, 55), 900);
    await glide(pose(grab, 55), 700);
    await glide(pose(grab, 8), 500);
    await glide(pose(above, 8), 600);
    await glide(pose(overBin, 8), 900);
    await glide(pose(inBin, 8), 500);
    await glide(pose(inBin, 60), 400);
    await glide(pose(overBin, 60), 500);
  } finally {
    labBusy = false;
  }
}

/* ---------------- Dừng khẩn cấp ---------------- */
let estopSeq = 0;
let staleGesture = false; // Thao tác kéo/gõ dở dang lúc E-STOP không được gửi thành lệnh mới

function assertNotStopped(seq) {
  if (seq !== estopSeq) throw new Error("Đã dừng khẩn cấp — hủy các lệnh còn lại.");
}

async function estop() {
  estopSeq++;
  staleGesture = true;
  draggingJoint = null;
  Object.keys(moveNext).forEach(k => { delete moveNext[k]; });
  dropTargets();
  if (document.activeElement?.matches("input[data-joint]")) document.activeElement.blur();
  const earlier = [...pendingPosts];
  const slow = setTimeout(() => showFault(`${ESTOP_MSG}CHƯA ĐƯỢC XÁC NHẬN — hãy ngắt nguồn 12V ngay nếu tay còn chuyển động!`), 1500);
  try {
    let next = await api("/api/estop", {});
    clearTimeout(slow);
    // Lệnh gửi trước E-STOP có thể tới server muộn hơn và bật lại lực: chờ xong rồi dừng lần nữa
    if (earlier.some(p => pendingPosts.has(p))) {
      await Promise.allSettled(earlier);
      next = await api("/api/estop", {});
    }
    calibState = null;
    renderCalibWizard();
    $("#banner").hidden = true;
    render(next);
    return true;
  } catch (e) {
    clearTimeout(slow);
    showFault(`${ESTOP_MSG}THẤT BẠI (${e.message}) — hãy ngắt nguồn 12V ngay!`);
    return false;
  }
}

const fmt = v => (Math.round(Number(v) * 10) / 10).toFixed(1);
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
const deg2rad = d => (d * Math.PI) / 180;
const escapeHtml = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

/* Cập nhật tại chỗ thay cho innerHTML: nút đang bấm, đang focus hoặc danh sách đang mở không bị thay mới mỗi nhịp đo */
function patchHtml(el, html) {
  const tpl = document.createElement("template");
  tpl.innerHTML = html;
  patchChildren(el, tpl.content);
}

function patchChildren(cur, next) {
  const old = [...cur.childNodes];
  const fresh = [...next.childNodes];
  fresh.forEach((n, i) => {
    const o = old[i];
    if (!o) cur.append(n);
    else if (o.nodeName !== n.nodeName) o.replaceWith(n);
    else if (n.nodeType !== Node.ELEMENT_NODE) { if (o.data !== n.data) o.data = n.data; }
    else {
      [...o.attributes].forEach(a => { if (!n.hasAttribute(a.name)) o.removeAttribute(a.name); });
      [...n.attributes].forEach(a => { if (o.getAttribute(a.name) !== a.value) o.setAttribute(a.name, a.value); });
      patchChildren(o, n);
    }
  });
  old.slice(fresh.length).forEach(o => o.remove());
}

/* ---------------- Build Joint Rack Once ---------------- */
function buildRack() {
  const lim = S.config.joint_limits_deg;
  $("#jointList").innerHTML = JOINTS.map(j => {
    const [lo, hi] = lim[j.key];
    return `
      <div class="j-card" data-jcard="${j.key}">
        <div class="j-head">
          <div class="j-title">
            <span class="id-pill">ID ${j.id}</span>
            <span class="j-idx">${j.idx}</span>
            <label class="j-name" for="rng-${j.key}">${j.label}</label>
            <button type="button" class="invert-btn" data-act="toggleInvert" data-joint="${j.key}" aria-pressed="false" title="Đảo chiều quay của ID ${j.id} (${j.label})">
              ⇄ Đảo
            </button>
            ${j.key === "gripper" ? `<button type="button" class="invert-btn" data-act="calibGripper" title="Tự dò biên Đóng khít & Mở hết của Ngàm Kẹp Follower bằng lực mềm 21% để khớp 0–100% với Leader">⚙ Khớp biên Kẹp</button>` : ""}
          </div>
          <div class="j-badges" data-badges="${j.key}"></div>
        </div>
        <div class="j-controls">
          <button type="button" class="step-btn" data-act="nudge" data-joint="${j.key}" data-dir="-1" aria-label="Giảm ${j.label}">−</button>
          <div class="track-wrap">
            <input type="range" id="rng-${j.key}" name="rng_${j.key}" data-joint="${j.key}" min="${lo}" max="${hi}" step="0.5" value="0">
            <span class="actual-tick" data-tick="${j.key}" title="Góc đo thực tế"></span>
          </div>
          <button type="button" class="step-btn" data-act="nudge" data-joint="${j.key}" data-dir="1" aria-label="Tăng ${j.label}">+</button>
          <input type="number" class="deg-input" name="num_${j.key}" data-joint="${j.key}" min="${lo}" max="${hi}" step="0.5" aria-label="${j.label} theo độ">
        </div>
      </div>`;
  }).join("");

  $("#camName").innerHTML = Object.keys(S.config.cameras).map(c => `<option value="${escapeHtml(c)}">${escapeHtml(c)}</option>`).join("");
  rackBuilt = true;
}

/* ---------------- Dual-Arm Kinematic Stage ---------------- */
function setLine(el, x1, y1, x2, y2) {
  el.setAttribute("x1", x1.toFixed(1));
  el.setAttribute("y1", y1.toFixed(1));
  el.setAttribute("x2", x2.toFixed(1));
  el.setAttribute("y2", y2.toFixed(1));
}

function solvePlanarChain(armData) {
  const g = k => (armData && armData[k] && armData[k].position_deg !== undefined) ? armData[k].position_deg : 0;
  let x = BASE_X, y = BASE_Y, ang = -90;
  const pts = [[x, y]];
  const angles = [g("shoulder_lift"), g("elbow_flex"), g("wrist_flex")];
  const worldAngles = []; // Hướng của mỗi khâu khi khớp của nó ở 0°
  angles.forEach((d, i) => {
    ang += LINK_ZERO_DEG[i];
    worldAngles.push(ang);
    ang += d;
    x += LINK_LEN[i] * Math.cos(deg2rad(ang));
    y += LINK_LEN[i] * Math.sin(deg2rad(ang));
    pts.push([x, y]);
  });
  return { pts, endAng: ang, worldAngles, grip: g("gripper"), pan: g("shoulder_pan"), roll: g("wrist_roll") };
}

function renderStage() {
  const fChain = solvePlanarChain(S.arms.follower);
  const lChain = solvePlanarChain(S.arms.leader);

  // Ghost Leader
  const gl = $("#ghostLeader");
  [1, 2, 3].forEach(i => {
    setLine($(`[data-gl="${i}"]`, gl), lChain.pts[i - 1][0], lChain.pts[i - 1][1], lChain.pts[i][0], lChain.pts[i][1]);
    const c = $(`[data-gj="${i}"]`, gl);
    c.setAttribute("cx", lChain.pts[i - 1][0].toFixed(1));
    c.setAttribute("cy", lChain.pts[i - 1][1].toFixed(1));
  });
  const lHalf = 5 + (clamp(lChain.grip, 0, 100) / 100) * 30;
  const [lx, ly] = lChain.pts[3];
  [["a", 1], ["b", -1]].forEach(([k, s]) => {
    const r = deg2rad(lChain.endAng + s * lHalf);
    setLine($(`[data-gjaw="${k}"]`, gl), lx, ly, lx + 28 * Math.cos(r), ly + 28 * Math.sin(r));
  });

  // Solid Follower
  const sf = $("#solidFollower");
  [1, 2, 3].forEach(i => {
    setLine($(`[data-fl="${i}"]`, sf), fChain.pts[i - 1][0], fChain.pts[i - 1][1], fChain.pts[i][0], fChain.pts[i][1]);
  });
  const handleKeys = ["shoulder_lift", "elbow_flex", "wrist_flex"];
  handleKeys.forEach((key, idx) => {
    const g = $(`[data-drag-joint="${key}"]`, sf);
    g.setAttribute("transform", `translate(${fChain.pts[idx][0].toFixed(1)}, ${fChain.pts[idx][1].toFixed(1)})`);
  });
  const fHalf = 5 + (clamp(fChain.grip, 0, 100) / 100) * 30;
  const [fx, fy] = fChain.pts[3];
  [["a", 1], ["b", -1]].forEach(([k, s]) => {
    const r = deg2rad(fChain.endAng + s * fHalf);
    setLine($(`[data-fjaw="${k}"]`, sf), fx, fy, fx + 30 * Math.cos(r), fy + 30 * Math.sin(r));
  });

  // Rotary gauges
  const setNeedle = (id, deg, len) => {
    const r = deg2rad(deg - 90);
    setLine($(id), 0, 0, len * Math.cos(r), len * Math.sin(r));
  };
  setNeedle("#panFollowerNeedle", fChain.pan, 35);
  setNeedle("#panLeaderNeedle", lChain.pan, 33);
  setNeedle("#rollFollowerNeedle", fChain.roll, 35);
  setNeedle("#rollLeaderNeedle", lChain.roll, 33);
  $("#panGaugeVal").textContent = `${fmt(fChain.pan)}°`;
  $("#rollGaugeVal").textContent = `${fmt(fChain.roll)}°`;
}

/* ---------------- Interactive Dragging on SVG Joints ---------------- */
function svgPoint(evt) {
  const svg = $("#armStage");
  const pt = svg.createSVGPoint();
  pt.x = evt.clientX;
  pt.y = evt.clientY;
  return pt.matrixTransform(svg.getScreenCTM().inverse());
}

// Màn hình cảm ứng: kéo khớp không được biến thành cuộn trang (cuộn làm hỏng thao tác kéo giữa chừng)
$("#armStage").addEventListener("touchstart", e => {
  if (e.target.closest("[data-drag-joint]")) e.preventDefault();
}, { passive: false });

$("#armStage").addEventListener("pointerdown", e => {
  const h = e.target.closest("[data-drag-joint]");
  if (!h || !S || !S.connected.follower || S.backend === "observe") return;
  e.preventDefault();
  h.setPointerCapture(e.pointerId);
  draggingJoint = { key: h.dataset.dragJoint, pointerId: e.pointerId, lastVal: null };
});

$("#armStage").addEventListener("pointermove", e => {
  if (!draggingJoint || !S) return;
  const p = svgPoint(e);
  const fChain = solvePlanarChain(S.arms.follower);
  const idxMap = { shoulder_lift: 0, elbow_flex: 1, wrist_flex: 2 };
  const idx = idxMap[draggingJoint.key];
  const [jx, jy] = fChain.pts[idx];
  const worldDeg = (Math.atan2(p.y - jy, p.x - jx) * 180) / Math.PI;
  const parentWorld = fChain.worldAngles[idx];
  let rel = worldDeg - parentWorld;
  while (rel > 180) rel -= 360;
  while (rel < -180) rel += 360;
  const [lo, hi] = S.config.joint_limits_deg[draggingJoint.key];
  const clamped = Math.round(clamp(rel, lo, hi) * 2) / 2;
  draggingJoint.lastVal = clamped;
  // Live visual preview without flooding serial until release
  if (S.arms.follower[draggingJoint.key]) {
    S.arms.follower[draggingJoint.key].position_deg = clamped;
  }
  targets.follower[draggingJoint.key] = clamped;
  renderStage();
  if (activeRole === "follower") renderRack();
});

function finishDrag() {
  if (!draggingJoint) return;
  const { key, lastVal } = draggingJoint;
  draggingJoint = null;
  if (lastVal !== null) moveJoint("follower", key, lastVal);
}
$("#armStage").addEventListener("pointerup", finishDrag);
$("#armStage").addEventListener("pointercancel", () => {
  if (!draggingJoint) return;
  delete targets.follower[draggingJoint.key];
  draggingJoint = null;
  refresh();
});

/* ---------------- Render Rack, Topbar, Drawer, Logs ---------------- */
function renderRack() {
  $$('[data-act="selectRole"]').forEach(b => b.setAttribute("aria-selected", String(b.dataset.role === activeRole)));

  const role = activeRole;
  const info = ROLE_INFO[role];
  const connected = !!S.connected[role];
  const observing = S.backend === "observe";
  const readOnly = observing || (role === "leader" && S.backend !== "mock");
  const arm = S.arms[role] || {};
  const lim = S.config.joint_limits_deg;

  $("#roleMeta").textContent = observing
    ? (connected ? `Đang đọc góc qua ${S.observed_ports[role]}` : "Đang dò tay cắm USB")
    : !connected
    ? "Chưa kết nối — bấm Cổng COM & Kết nối"
    : role === "leader"
      ? (S.backend === "mock" ? "Mô phỏng tay cầm 5V (kéo để thử Teleop)" : "Đang đọc góc tay cầm 5V (đã nhả lực)")
      : (S.teleop_active ? "Đang bám theo tay Leader 5V" : "Đang giữ lực 12V — kéo thanh trượt để xoay");

  const invMap = (S.config.joint_invert && S.config.joint_invert[role]) || {};
  const anyInverted = JOINTS.some(j => !!invMap[j.key]);
  const resetInvBtn = $("#resetInvertBtn");
  if (resetInvBtn) resetInvBtn.hidden = !anyInverted;

  const warnings = [];
  JOINTS.forEach(j => {
    const card = $(`[data-jcard="${j.key}"]`);
    const st = arm[j.key] || {};
    const [lo, hi] = lim[j.key];
    const actual = st.position_deg;
    const isInv = !!invMap[j.key];
    const invBtn = $('[data-act="toggleInvert"]', card);
    if (invBtn) {
      invBtn.setAttribute("aria-pressed", String(isInv));
      invBtn.textContent = isInv ? "⇄ Đang đảo" : "⇄ Đảo";
    }

    // Chỉ giữ góc đích do người dùng đặt; còn lại bám theo góc đo để lệnh kế tiếp không xuất phát từ số cũ
    if (readOnly) delete targets[role][j.key];
    const tgt = targets[role][j.key] ?? actual ?? 0;

    const rng = $('input[type="range"]', card);
    const num = $(".deg-input", card);
    if (document.activeElement !== rng && document.activeElement !== num) {
      rng.value = tgt;
      num.value = fmt(tgt);
    }

    const dis = !connected || readOnly;
    rng.disabled = dis;
    num.disabled = dis;
    $$(".step-btn", card).forEach(b => { b.disabled = dis; });

    const tick = $(`[data-tick="${j.key}"]`, card);
    if (actual !== undefined) {
      tick.hidden = false;
      const ratio = (actual - lo) / (hi - lo);
      tick.style.left = `calc(${ratio * 100}% + ${(0.5 - ratio) * 14}px)`;
    } else {
      tick.hidden = true;
    }

    card.classList.toggle("moving", (movingUntil[role + j.key] || 0) > Date.now());

    const badges = $(`[data-badges="${j.key}"]`, card);
    if (st.voltage_v !== undefined) {
      const badV = st.voltage_v < info.vRange[0] || st.voltage_v > info.vRange[1];
      const hot = st.temperature_c > TEMP_WARN;
      if (badV) warnings.push(`${j.idx} ${j.label}: điện áp ${st.voltage_v}V lệch chuẩn ${info.vSpec}`);
      if (hot) warnings.push(`${j.idx} ${j.label}: nhiệt độ ${st.temperature_c}°C quá cao`);
      const signChip = st.sp041_synced
        ? `<span class="j-chip" title="Chiều đã Sync SP041">chiều ${st.sp041_sign > 0 ? "+1" : "−1"}</span>`
        : "";
      const tickChip = st.pos_ticks !== undefined ? `<span class="j-chip">tick ${st.pos_ticks}</span>` : "";
      badges.innerHTML = [
        `<span class="j-chip">đo ${fmt(actual ?? 0)}°</span>`,
        tickChip,
        signChip,
        `<span class="j-chip ${badV ? "warn" : ""}">${st.voltage_v}V</span>`,
        `<span class="j-chip ${hot ? "warn" : ""}">${st.temperature_c}°C</span>`,
      ].filter(Boolean).join("");
    } else {
      badges.innerHTML = actual !== undefined
        ? `<span class="j-chip">đo ${fmt(actual)}°</span><span class="j-chip">${lo}°…${hi}°</span>`
        : `<span class="j-chip">${lo}°…${hi}°</span>`;
    }
  });

  const alertEl = $("#roleAlert");
  if (warnings.length) {
    alertEl.textContent = warnings.join(" | ");
    alertEl.hidden = false;
  } else {
    alertEl.hidden = true;
  }
}

function renderChrome() {
  $$("#backendSeg button").forEach(b => b.setAttribute("aria-checked", String(b.dataset.value === S.backend)));

  const isMock = S.backend === "mock";
  const bothConn = S.connected.follower && S.connected.leader;
  const observing = S.backend === "observe";
  const connCount = (S.connected.follower ? 1 : 0) + (S.connected.leader ? 1 : 0);
  $("#connTag").textContent = `${connCount}/2`;

  // Strict 2-Environment Rule: Simulation hides all hardware test, wizard & COM buttons!
  $("#openSp041Btn").hidden = isMock;
  $("#openAutotestBtn").hidden = isMock;
  $("#openCalibBtn").hidden = isMock;
  $("#openSetupBtn").hidden = isMock;
  $("#roninHeroBar").hidden = isMock;
  $("#quickFlowBar").hidden = isMock;
  $("#reclutchBtn").hidden = !S.teleop_active || isMock;

  const busyReset = Boolean(S.setup_pose_active || S.one_click_progress);
  const topOc = $("#topOneClickBtn");
  const heroOc = $("#heroOneClickBtn");
  if (topOc) {
    topOc.disabled = busyReset;
    topOc.textContent = S.one_click_progress ? "⏳ Đang tự cân & về gốc…"
      : isMock ? "⚡ Reset tay ảo & Đồng Bộ" : "⚡ Reset Gốc & Đồng Bộ";
    topOc.title = isMock
      ? "Chỉ đưa tay ảo về gốc và bật bám ảo. Muốn reset tay thật, chọn một chế độ Thực tế trước."
      : "Tự nhận cổng, đưa Follower 12V về Vị trí Gốc, Auto-Tune PID và đồng bộ mượt với tay Leader 5V";
  }
  if (heroOc) {
    heroOc.disabled = busyReset;
    heroOc.textContent = S.one_click_progress
      ? `⏳ ${S.one_click_progress}`
      : "⚡ Bấm 1 Nút: Reset Gốc & Đồng Bộ Ngay";
  }
  const roninTxt = $("#roninStatusText");
  if (roninTxt) {
    if (S.one_click_progress) {
      roninTxt.textContent = S.one_click_progress;
    } else if (S.ronin_last_report && S.ronin_last_report.length) {
      const j2 = S.ronin_last_report[1], j3 = S.ronin_last_report[2];
      const modeName = S.teleop_sync_mode === "clutch" ? "Clutch Tương Đối" : "1:1 Tự Hòa Nhập";
      roninTxt.textContent = `Đã Auto-Tune Gimbal (Tải giữ Vai ${j2?.hold_load_pct ?? 0}% · Khuỷu ${j3?.hold_load_pct ?? 0}%) · Chế độ: ${modeName}`;
    } else {
      roninTxt.textContent = "Không cần cân khớp thủ công mỗi lần mở máy — mốc từ tính 12‑bit tự khôi phục theo mã chip USB.";
    }
  }
  if (isMock) {
    if (!$("#setupDrawer").hidden) setDrawer(false);
    if (!$("#autotestModal").hidden) setAutotestModal(false);
    if (!$("#calibModal").hidden) setCalibModal(false);
    if (!$("#sp041Modal").hidden) setSp041Modal(false);
  }
  if (!$("#sp041Modal").hidden) renderSp041Modal();
  const sweepBox = $("#autotestSweep");
  const unlockBox = $("#autotestUnlock");
  if (sweepBox && unlockBox) {
    const canMoveTest = S.backend === "feetech_raw" && $("#autotestRole").value === "follower";
    sweepBox.disabled = !canMoveTest;
    unlockBox.disabled = !["feetech_raw", "observe"].includes(S.backend);
    if (!canMoveTest) sweepBox.checked = false;
  }
  if (!isMock) renderQuickGuide();

  const tBtn = $("#teleopBtn");
  tBtn.disabled = observing || !bothConn || S.setup_pose_active;
  tBtn.setAttribute("aria-pressed", String(!!S.teleop_active));
  const syncTag = S.teleop_sync_mode === "clutch" ? " (Clutch)" : "";
  $("#teleopLabel").textContent = S.teleop_active ? `Teleop: Đang bám${syncTag}` : "Teleop: Tắt";
  const setupAvailable = S.connected.follower && ["mock", "lerobot", "feetech_raw"].includes(S.backend) && !S.teleop_active && !S.setup_pose_active;
  $("#saveSetupBtn").disabled = !setupAvailable;
  const returnSetup = $("#returnSetupBtn");
  returnSetup.disabled = !setupAvailable || !S.setup_pose_saved;
  returnSetup.textContent = S.setup_pose_active ? "Đang khóa về Điểm Start…" : "Khóa về Điểm Start";
  $$('[data-act="pose"], [data-act="grip"], [data-act="ikPreset"]').forEach(button => { button.disabled = observing; });

  $("#stBackend").textContent = isMock ? "Môi trường: Mô phỏng" : `Thực tế: ${BACKEND_LABELS[S.backend]}`;
  $("#stBackend").className = "st-cell ok";

  const fEl = $("#stFollower");
  fEl.textContent = isMock ? "Follower: Bản ảo 3D" : `Follower 12V: ${S.connected.follower ? "Đã kết nối" : "Chưa kết nối"}`;
  fEl.className = `st-cell ${S.connected.follower ? "ok" : ""}`;

  const lEl = $("#stLeader");
  lEl.textContent = isMock ? "Leader: Bản ảo 3D" : `Leader 5V: ${S.connected.leader ? "Đã kết nối" : "Chưa kết nối"}`;
  lEl.className = `st-cell ${S.connected.leader ? "ok" : ""}`;

  // Drawer servo pills & inputs
  ["follower", "leader"].forEach(role => {
    const box = $(`[data-ping="${role}"]`);
    const p = pings[role];
    box.innerHTML = [1, 2, 3, 4, 5, 6].map(i => {
      const cls = p ? (p[i] ? "ok" : "bad") : "";
      return `<span class="s-pill ${cls}" title="Servo ID ${i}">${i}</span>`;
    }).join("");
    const cBtn = $(`#setupDrawer [data-act="connect"][data-side="${role}"]`);
    cBtn.textContent = S.connected[role] ? "Đã nối" : "Kết nối";
    cBtn.disabled = !!S.connected[role];
    $(`#setupDrawer [data-act="ping"][data-side="${role}"]`).disabled = observing || !S.connected[role];
  });

  const fp = S.config.pair.follower.port, lp = S.config.pair.leader.port;
  const sig = `${fp}|${lp}`;
  if (sig !== lastCfgPorts && !["followerPort", "leaderPort"].includes(document.activeElement?.id)) {
    lastCfgPorts = sig;
    $("#followerPort").value = fp.startsWith("COM_REPLACE") ? "" : fp;
    $("#leaderPort").value = lp.startsWith("COM_REPLACE") ? "" : lp;
  }

  // Logs
  const allLogs = S.logs || [];
  const logs = allLogs.slice(allLogs.findLastIndex(l => JSON.stringify(l) === clearedSig) + 1);
  if (logs.length) {
    const last = logs[logs.length - 1];
    $("#latestLog").textContent = `${last.time}  ${last.message}`;
    $("#logList").innerHTML = logs.slice().reverse()
      .map(l => `<li class="${l.level}"><span class="ts">${l.time}</span>${escapeHtml(l.message)}</li>`).join("");
  } else {
    $("#latestLog").textContent = "Nhật ký trống.";
    $("#logList").innerHTML = "";
  }
}

function renderPortList() {
  const ul = $("#portList");
  const items = hwRoster?.arms || ports?.usb_ports || [];
  if (!items.length) {
    const btCount = ports?.hidden_bluetooth?.length ?? 0;
    ul.innerHTML = `<li class="port-item"><span>Chưa phát hiện cáp USB-Serial nào (đã lọc bỏ ${btCount} cổng Bluetooth ảo).</span></li>`;
    return;
  }
  ul.innerHTML = items.map(p => {
    const roleTag = p.detected_role === "follower"
      ? `<span class="g-badge ok">Follower 12V (${p.voltage_v}V)</span>`
      : p.detected_role === "leader"
        ? `<span class="g-badge warn">Leader 5V (${p.voltage_v}V)</span>`
        : p.voltage_v ? `<span class="g-badge">${p.voltage_v}V</span>` : "";
    return `
    <li class="port-item">
      <div style="display:flex;align-items:center;gap:8px;">
        <strong class="mono">${escapeHtml(p.device)}</strong>
        ${roleTag}
      </div>
      <div class="btn-pair">
        <button type="button" class="btn-secondary small" data-act="assign" data-side="follower" data-port="${escapeHtml(p.device)}">Gán Follower 12V</button>
        <button type="button" class="btn-secondary small" data-act="assign" data-side="leader" data-port="${escapeHtml(p.device)}">Gán Leader 5V</button>
      </div>
      <span class="port-meta">${escapeHtml(p.description || "")} (${escapeHtml(p.vid_pid || "")} · SN ${escapeHtml(p.serial_number || "N/A")})</span>
    </li>`;
  }).join("");
}

function renderQuickGuide() {
  const bothConn = S.connected.follower && S.connected.leader;
  const anyConn = S.connected.follower || S.connected.leader;
  const fPort = S.observed_ports?.follower || S.active_ports?.follower || S.config?.pair?.follower?.port || "";
  const lPort = S.observed_ports?.leader || S.active_ports?.leader || S.config?.pair?.leader?.port || "";

  // Populate multi-Leader dropdown if >=2 5V Leaders are plugged in (e.g. COM11 and COM12)
  const lSel = $("#quickLeaderSelect");
  const leaders = hwRoster?.leaders || [];
  if (leaders.length > 1) {
    const curVal = lSel.value || lPort || leaders[0].device;
    patchHtml(lSel, leaders.map((x, idx) =>
      `<option value="${escapeHtml(x.device)}">Leader #${idx + 1}: ${escapeHtml(x.device)} (${x.voltage_v}V)</option>`
    ).join(""));
    if (leaders.some(x => x.device === curVal)) lSel.value = curVal;
    lSel.hidden = false;
  } else {
    lSel.hidden = true;
  }

  // Step 1: Connect
  const s1 = $("#gStep1"), b1 = $("#gBadge1"), d1 = $("#gDesc1"), cBtn = $("#quickConnectBtn");
  const controlReady = ["feetech_raw", "lerobot"].includes(S.backend) && bothConn;
  s1.classList.toggle("done", controlReady);
  s1.classList.toggle("active-step", !controlReady);
  if (controlReady) {
    b1.textContent = "Đã nối đủ 2 tay";
    b1.className = "g-badge ok";
    d1.textContent = `Follower 12V (${fPort}) · Leader 5V (${lPort})`;
    cBtn.textContent = leaders.length > 1 ? "Đổi sang Leader đã chọn" : "Kết nối lại";
  } else if (S.backend === "observe" && anyConn) {
    b1.textContent = "Chỉ đang đọc";
    b1.className = "g-badge warn";
    d1.textContent = `Đang xem ${[S.connected.follower ? `Follower ${fPort}` : "", S.connected.leader ? `Leader ${lPort}` : ""].filter(Boolean).join(" + ")}. Bấm bên dưới để bật điều khiển.`;
    cBtn.textContent = "Chuyển sang Điều khiển ngay";
  } else {
    b1.textContent = anyConn ? "Nối 1/2 tay" : "Chưa nối";
    b1.className = anyConn ? "g-badge warn" : "g-badge";
    d1.textContent = "Tự động nhận Follower 12V và Leader 5V theo điện áp";
    cBtn.textContent = "Tự nhận & Kết nối";
  }

  // Step 2: 6-Joint Check & EEPROM Unlock
  const atF = S.autotest_summary?.follower;
  const s2 = $("#gStep2"), b2 = $("#gBadge2"), d2 = $("#gDesc2");
  const step2Ok = atF && atF.overall === "pass";
  s2.classList.toggle("done", !!step2Ok);
  s2.classList.toggle("active-step", controlReady && !step2Ok);
  if (atF) {
    b2.textContent = `${atF.ok_count}/6 ĐẠT`;
    b2.className = `g-badge ${atF.overall === "pass" ? "ok" : "warn"}`;
    d2.textContent = `${atF.port} (${atF.avg_voltage_v}V) — đo lúc ${atF.timestamp.split(" ")[1] || atF.timestamp}`;
  } else {
    b2.textContent = "Khuyên chạy";
    b2.className = "g-badge";
    d2.textContent = "Tự gỡ giới hạn EEPROM kẹp hẹp và kiểm tra 6 khớp";
  }

  // Step 3: SP041 Sync & Start Pose
  const s3 = $("#gStep3"), b3 = $("#gBadge3"), d3 = $("#gDesc3");
  const fSync = !!S.sp041_state?.follower?.synced;
  const lSync = !!S.sp041_state?.leader?.synced;
  const bothSynced = fSync && lSync;
  s3.classList.toggle("done", bothSynced);
  s3.classList.toggle("active-step", controlReady && !bothSynced);
  if (bothSynced) {
    b3.textContent = "Đã Sync 2 tay";
    b3.className = "g-badge ok";
    d3.textContent = "12 khớp đã đồng bộ chuẩn SP041 — sẵn sàng bật Teleop";
  } else if (fSync || lSync) {
    b3.textContent = "Sync 1/2 tay";
    b3.className = "g-badge warn";
    d3.textContent = `Đã Sync ${fSync ? "Follower 12V" : "Leader 5V"} — hãy Sync nốt tay còn lại`;
  } else {
    b3.textContent = "Khuyên chạy";
    b3.className = "g-badge";
    d3.textContent = "Lấy mốc cuối hành trình và tự động nhận chiều ID 1–6";
  }
  $("#quickStartPoseBtn").disabled = !(S.connected.follower && ["feetech_raw", "lerobot"].includes(S.backend) && !S.teleop_active);

  // Step 4: Teleop
  const s4 = $("#gStep4"), b4 = $("#gBadge4"), qtBtn = $("#quickTeleopBtn");
  s4.classList.toggle("done", !!S.teleop_active);
  s4.classList.toggle("active-step", controlReady && !!step2Ok && !S.teleop_active);
  if (S.teleop_active) {
    b4.textContent = "Đang bám 60 Hz";
    b4.className = "g-badge ok";
    qtBtn.textContent = "Tắt Teleop";
  } else {
    b4.textContent = controlReady ? "Sẵn sàng" : "Chờ kết nối 2 tay";
    b4.className = `g-badge ${controlReady ? "ok" : ""}`;
    qtBtn.textContent = controlReady ? "Bật Teleop ngay" : "Tự nối & Bật Teleop";
  }
}

async function refreshHardwareRoster() {
  try {
    hwRoster = await api("/api/hardware");
    renderPortList();
    syncCalibPortOptions();
    if (S && S.backend !== "mock") renderQuickGuide();
  } catch {}
}

function syncCalibPortOptions() {
  const sel = $("#calibPortSelect");
  if (!sel) return;
  const role = $("#calibRole").value;
  const list = role === "follower" ? (hwRoster?.followers || []) : (hwRoster?.leaders || []);
  const allArms = hwRoster?.arms || [];
  const source = list.length ? list : allArms;
  if (!source.length) {
    sel.innerHTML = `<option value="">Tự động dò khi bấm Bắt đầu</option>`;
    return;
  }
  sel.innerHTML = source.map(x => {
    const vTxt = x.voltage_v ? ` · ${x.voltage_v}V` : "";
    const tag = x.is_configured_follower || x.is_configured_leader ? " (đang gán)" : "";
    return `<option value="${escapeHtml(x.device)}">${escapeHtml(x.device)}${vTxt}${tag}</option>`;
  }).join("");
}

function setSp041Modal(open) {
  $("#sp041Modal").hidden = !open;
  $("#openSp041Btn").setAttribute("aria-expanded", String(open));
  if (open) {
    // Switch to 3D tab and show the SP041 reference pose on the left so user can mirror it directly!
    const tab3d = $('[data-act="stageTab"][data-tab="threeD"]');
    if (tab3d && stageViews.threeD.hidden) tab3d.click();
    arm3dView.setSyncPreview(true);
    renderSp041Modal();
  } else if (arm3dView.isSyncPreview()) {
    arm3dView.setSyncPreview(false);
  }
}

function renderSp041Modal() {
  if (!S) return;
  const pBtn = $("#sp041PreviewBtn");
  if (pBtn) {
    pBtn.textContent = arm3dView.isSyncPreview() ? "Tắt mẫu 3D (xem tay thật)" : "Bật mẫu 3D tư thế Sync";
  }
  const cards = [
    { role: "follower", title: "Follower (12V — Tay chấp hành)", canRelease: true },
    { role: "leader", title: "Leader (5V — Tay cầm điều khiển)", canRelease: false },
  ].map(({ role, title, canRelease }) => {
    const stRole = S.sp041_state?.[role] || {};
    const port = S.observed_ports?.[role] || S.active_ports?.[role] || S.config?.pair?.[role]?.port || "Chưa gán";
    const armData = S.arms?.[role] || {};
    const badge = stRole.pending_zero
      ? `<span class="at-badge warn">Đã lấy mốc bước 1 → Rời mốc 2–90° rồi bấm Nhận chiều</span>`
      : stRole.synced
        ? `<span class="at-badge pass">Đã Sync đủ 6 khớp</span>`
        : `<span class="at-badge">Chưa Sync</span>`;
    const liveParts = JOINTS.map(j => {
      const jd = armData[j.key];
      if (!jd) return `ID${j.id}: —`;
      return stRole.synced
        ? `ID${j.id}: ${fmt(jd.position_deg)}° (${jd.sp041_sign > 0 ? "+1" : "−1"})`
        : `ID${j.id}: ${jd.pos_ticks ?? fmt(jd.position_deg)}`;
    });
    const profInfo = stRole.profile
      ? `<div class="at-metrics">Mốc tick: [${stRole.profile.zero.join(", ")}] · Chiều: [${stRole.profile.sign.map(s => (s > 0 ? "+1" : "−1")).join(", ")}]</div>`
      : stRole.pending_zero
        ? `<div class="at-metrics">Mốc vừa chụp: [${stRole.pending_zero.join(", ")}]</div>`
        : "";
    return `<div class="sp041-arm-card">
      <div class="at-top" style="flex-wrap:wrap;">
        <strong>${escapeHtml(title)} · <span class="mono">${escapeHtml(port)}</span></strong>
        ${badge}
      </div>
      <div class="sp041-readout">${escapeHtml(liveParts.join("  |  "))}</div>
      ${profInfo}
      <div class="btn-pair" style="flex-wrap:wrap;">
        ${canRelease ? `<button type="button" class="btn-secondary small" data-act="sp041Release" data-side="${role}">Nhả lực</button>` : ""}
        <button type="button" class="btn-primary small" data-act="sp041Sync" data-side="${role}">1. Sync mốc</button>
        <button type="button" class="btn-primary small" data-act="sp041Dir" data-side="${role}">2. Nhận chiều</button>
        ${(stRole.synced || stRole.pending_zero) ? `<button type="button" class="btn-secondary small" data-act="sp041Clear" data-side="${role}">Xóa mốc</button>` : ""}
      </div>
    </div>`;
  }).join("");
  patchHtml($("#sp041Cards"), cards);
}

function setCalibModal(open) {
  $("#calibModal").hidden = !open;
  $("#openCalibBtn").setAttribute("aria-expanded", String(open));
  if (open) {
    $("#calibDoneBox").hidden = true;
    refreshHardwareRoster();
  } else {
    stopCalibPolling();
  }
}

function stopCalibPolling() {
  if (calibPollTimer) {
    clearInterval(calibPollTimer);
    calibPollTimer = null;
  }
}

function startCalibPolling() {
  stopCalibPolling();
  let waiting = false;
  const timer = setInterval(async () => {
    if ($("#calibModal").hidden || !calibState?.active) {
      stopCalibPolling();
      return;
    }
    if (waiting) return;
    waiting = true;
    try {
      const r = await api("/api/calibrate", { action: "poll" });
      if (r.calib && calibPollTimer === timer) {
        calibState = r.calib;
        renderCalibWizard();
      }
    } catch {
      // Lỗi đọc nhất thời thì thử lại; phiên đã bị server đóng (E-STOP, đổi chế độ) thì thoát
      await refresh();
      if (calibPollTimer === timer && S && !S.calib_active) {
        calibState = null;
        renderCalibWizard();
      }
    } finally {
      waiting = false;
    }
  }, 140);
  calibPollTimer = timer;
}

function renderCalibWizard() {
  const stepBox = $("#calibStepBox");
  const pickerBox = $("#calibPickerBox");
  if (!calibState || !calibState.active) {
    stepBox.hidden = true;
    pickerBox.hidden = false;
    stopCalibPolling();
    return;
  }
  pickerBox.hidden = true;
  stepBox.hidden = false;
  const roleLabel = calibState.role === "follower" ? "Follower 12V" : "Leader 5V";
  const isMid = calibState.step === "midpoint";

  $("#calibMidpointBtn").hidden = !isMid;
  $("#calibResetSweepBtn").hidden = isMid;
  $("#calibSaveBtn").hidden = isMid;
  $("#calibSaveBtn").disabled = !calibState.can_save_all;

  $("#calibInstruction").innerHTML = isMid
    ? `<strong>Đang mở ${escapeHtml(roleLabel)} tại ${escapeHtml(calibState.port)} (${calibState.voltage_v}V) — Đã nhả cứng động cơ.</strong><br>`
      + `Hãy dùng tay đỡ và đặt cánh tay vào <b>tư thế giữa hành trình</b> (vai nâng vừa, khuỷu tay vuông góc ~90°, cổ tay thẳng, ngàm kẹp mở một nửa), rồi bấm <b>“Bước 2: Chốt tư thế giữa này”</b>.`
    : `<strong>Đã chốt điểm giữa! Giờ hãy dùng tay xoay chậm từng khớp đi hết cỡ từ biên này sang biên kia.</strong><br>`
      + `Quan sát các thanh bên dưới chuyển sang màu xanh <b>Đủ biên độ</b> (riêng J5 Xoay cổ tay tự động mở đủ 360°), sau đó bấm <b>“Bước 3: Lưu hiệu chuẩn vào tay &amp; LeRobot”</b>.`;

  patchHtml($("#calibJointList"), calibState.joints.map(j => {
    const loPct = clamp((j.min_tick / 4095) * 100, 0, 100);
    const hiPct = clamp((j.max_tick / 4095) * 100, 0, 100);
    const curPct = clamp((j.current_tick / 4095) * 100, 0, 100);
    const widthPct = Math.max(1.2, hiPct - loPct);
    const badge = isMid
      ? `<span class="at-badge warn">Hiện tại: ${j.current_tick} tick</span>`
      : j.is_full_turn
        ? `<span class="at-badge pass">Tự mở 360° (0..4095)</span>`
        : j.ready
          ? `<span class="at-badge pass">Đủ biên độ (${j.span_deg}°)</span>`
          : j.can_save
            ? `<span class="at-badge warn">Tạm đủ (${j.span_deg}° — nên xoay thêm tới ≥${j.target_deg}°)</span>`
            : `<span class="at-badge fail">Hãy xoay khớp này (${j.span_deg}° / cần ≥${j.target_deg}°)</span>`;
    return `<div class="cal-row ${(!isMid && j.ready) ? "ready" : ""}">
      <div class="cal-top">
        <div style="display:flex;align-items:center;gap:7px;">
          <span class="id-pill">ID ${j.id}</span>
          <strong>${escapeHtml(j.label)}</strong>
          <button type="button" class="invert-btn" data-act="calibInvert" data-joint="${escapeHtml(j.joint)}" aria-pressed="${Boolean(j.inverted)}">
            ${j.inverted ? "⇄ Đang đảo" : "⇄ Đảo chiều"}
          </button>
        </div>
        ${badge}
      </div>
      <div class="cal-bar">
        <div class="cal-span" style="left:${loPct.toFixed(1)}%;width:${widthPct.toFixed(1)}%;"></div>
        <div class="cal-cursor" style="left:${curPct.toFixed(1)}%;"></div>
      </div>
      <div class="cal-meta">
        <span>Min: ${j.min_tick}</span>
        <span>Hiện tại: ${j.current_tick}</span>
        <span>Max: ${j.max_tick}</span>
      </div>
    </div>`;
  }).join(""));
}

// Cổng -> hồ sơ Studio đã ghi lần cuối. Lưu lại qua các lần mở trang để không đè lên mốc vừa Sync trong game
const pushedSp041 = new Map(Object.entries(store.get("pushedSp041", {})));
function pushSp041ToSortDuoStorage(status) {
  if (!status?.sp041_state) return;
  ["leader", "follower"].forEach(role => {
    const prof = status.sp041_state[role]?.profile;
    const port = prof?.port || status.active_ports?.[role] || status.observed_ports?.[role];
    if (prof && port && Array.isArray(prof.zero) && Array.isArray(prof.sign) && Array.isArray(prof.reference)) {
      const payload = JSON.stringify({ zero: prof.zero, reference: prof.reference, sign: prof.sign });
      const last = pushedSp041.get(port);
      const studioChanged = last !== undefined && last !== payload;
      if (last !== payload) {
        pushedSp041.set(port, payload);
        store.set("pushedSp041", Object.fromEntries(pushedSp041));
      }
      try {
        [`six:0:${port}`, `six:1:${port}`].forEach(k => {
          if (studioChanged || localStorage.getItem(k) === null) localStorage.setItem(k, payload);
        });
      } catch {}
    }
  });
}

let teleopAsked = false; // Trang này đã yêu cầu bật Teleop
let lastImportedSortDuoSig = "";
async function importSortDuoProfilesToStudio() {
  const byPort = new Map();
  for (let i = 0; i < localStorage.length; i++) {
    const k = localStorage.key(i) || "";
    const m = /^six:[01]:(COM\d+)$/i.exec(k);
    if (!m) continue;
    const port = m[1].toUpperCase();
    if (byPort.has(port)) continue;
    try {
      const prof = JSON.parse(localStorage.getItem(k) || "null");
      const same = JSON.stringify({ zero: prof?.zero, reference: prof?.reference, sign: prof?.sign }) === pushedSp041.get(port);
      if (!same && Array.isArray(prof?.zero) && Array.isArray(prof.sign)) {
        byPort.set(port, prof);
      }
    } catch {}
  }
  const sig = JSON.stringify([...byPort.entries()]);
  if (!byPort.size || sig === lastImportedSortDuoSig) return 0;
  lastImportedSortDuoSig = sig;
  let imported = 0;
  const failed = [];
  for (const [port, prof] of byPort.entries()) {
    try {
      S = await api("/api/sp041_import", { port, profile: prof });
      imported++;
    } catch (e) { failed.push(`${port}: ${e.message}`); }
  }
  if (S && imported) render(S);
  if (failed.length) {
    lastImportedSortDuoSig = "";
    throw new Error("Chưa đồng bộ được mốc từ Sort Duo — " + failed.join(" | "));
  }
  return imported;
}

function render(status) {
  S = status;
  if (S.connected?.follower && !$("#banner").hidden && ($("#bannerText").textContent || "").includes("Follower nguồn 12V")) {
    $("#banner").hidden = true;
  }
  if (bannerStarts(LOST_MSG)) $("#banner").hidden = true;
  $("#estopLatchBar").hidden = !S.estop_latched;
  if (S.teleop_active || S.setup_pose_active) targets.follower = {};
  pushSp041ToSortDuoStorage(S);
  if (S.backend === "observe" && !S.connected[activeRole]) {
    activeRole = Object.keys(S.observed_ports)[0] ?? activeRole;
  }
  if (!rackBuilt) buildRack();
  renderChrome();
  renderBoundaryState();
  if (!stageViews.threeD.hidden) arm3dView.update(S, activeRole);
  if (!draggingJoint) renderStage();
  renderRack();
}

async function refresh() {
  try { render(await api("/api/status")); }
  catch (e) {
    if (!bannerStarts(ESTOP_MSG)) showFault(LOST_MSG + e.message);
    $("#stBackend").textContent = "Mất kết nối server — số liệu đã cũ";
    ["#stBackend", "#stFollower", "#stLeader"].forEach(id => { $(id).className = "st-cell"; });
  }
}

/* ---------------- Actions ---------------- */
function markMoving(role, joint) { movingUntil[role + joint] = Date.now() + 1200; }

const moveNext = {}; // Khớp -> giá trị mới nhất chờ gửi (mỗi khớp chỉ một lệnh bay, tránh server nhận sai thứ tự)
const moveBusy = {};
async function moveJoint(role, joint, value) {
  if (S.backend === "observe") return;
  const [lo, hi] = S.config.joint_limits_deg[joint];
  const v = clamp(Number(value), lo, hi);
  if (Number.isNaN(v)) return;
  targets[role][joint] = v;
  markMoving(role, joint);
  if (role === "leader" && S.teleop_active) {
    targets.follower[joint] = v;
    markMoving("follower", joint);
  }
  renderRack();
  const key = role + joint;
  moveNext[key] = v;
  if (moveBusy[key]) return;
  moveBusy[key] = true;
  await run(async () => {
    try {
      while (moveNext[key] !== undefined) {
        const next = moveNext[key];
        delete moveNext[key];
        const status = await api("/api/move", { side: role, targets: { [joint]: next } });
        if (moveNext[key] === undefined) render(status);
      }
    } finally {
      delete moveNext[key];
      delete moveBusy[key];
    }
  });
}

function setDrawer(open) {
  $("#setupDrawer").hidden = !open;
  $("#openSetupBtn").setAttribute("aria-expanded", String(open));
}

function setAutotestModal(open) {
  $("#autotestModal").hidden = !open;
  $("#openAutotestBtn").setAttribute("aria-expanded", String(open));
}

let boundaryArmed = null;
let boundarySig = "";

function renderBoundary(res, isPlan) {
  const arrow = d => (d > 0 ? "↑ tăng tick" : d < 0 ? "↓ giảm tick" : "không chạy");
  const rows = res.joints.map(j => {
    const jMeta = JOINTS.find(x => x.key === j.joint);
    const idTag = jMeta ? `<span class="id-pill">ID ${jMeta.id}</span> ` : "";
    const dirBtns = `<span class="bdir-group" role="group" aria-label="Chọn chiều dò biên ${escapeHtml(j.label)}">
      <button type="button" class="bdir-btn ${j.direction < 0 ? "active" : ""}" data-act="boundaryDir" data-joint="${escapeHtml(j.joint)}" data-dir="-1">↓ Giảm</button>
      <button type="button" class="bdir-btn ${j.direction === 0 ? "active" : ""}" data-act="boundaryDir" data-joint="${escapeHtml(j.joint)}" data-dir="0">Tắt</button>
      <button type="button" class="bdir-btn ${j.direction > 0 ? "active" : ""}" data-act="boundaryDir" data-joint="${escapeHtml(j.joint)}" data-dir="1">↑ Tăng</button>
    </span>`;
    if (isPlan) {
      const edge = j.edge_distance_deg !== null ? `cách giới hạn EEPROM ${j.edge_distance_deg}°` : "bỏ qua khớp này";
      const saved = j.saved_stop_tick !== null && j.saved_stop_tick !== undefined ? ` | mốc cũ ${j.saved_stop_tick}` : "";
      return `<div class="at-row">
        <div class="at-top"><div>${idTag}<strong>${escapeHtml(j.label)}</strong></div>
          <div style="display:flex;align-items:center;gap:6px;">${dirBtns}<span class="at-badge ${j.will_sweep ? "warn" : "pass"}">${j.will_sweep ? "SẼ CHẠY" : "BỎ QUA"}</span></div></div>
        <div class="at-metrics">${escapeHtml(`Chiều: ${arrow(j.direction)} | tick ${j.pos_ticks} | EEPROM ${j.eeprom_min}..${j.eeprom_max}${saved}`)}</div>
        <div class="at-note">${escapeHtml(edge)}</div>
      </div>`;
    }
    const grade = j.grade === "skip" ? "pass" : j.grade;
    const bits = [`Chiều: ${arrow(j.direction)}`];
    if (j.stop_tick !== undefined) {
      bits.push(`biên ${j.stop_tick} tick (${j.stop_type === "mechanical" ? "cữ cơ khí" : "giới hạn EEPROM"})`, `đã đi ${j.travel_deg}°`);
    }
    if (j.drift_ticks !== undefined) bits.push(`lệch mốc cũ ${j.drift_ticks > 0 ? "+" : ""}${j.drift_ticks}`);
    return `<div class="at-row">
      <div class="at-top"><div>${idTag}<strong>${escapeHtml(j.label)}</strong></div>
        <div style="display:flex;align-items:center;gap:6px;">${dirBtns}<span class="at-badge ${grade}">${escapeHtml(j.grade_text)}</span></div></div>
      <div class="at-metrics">${escapeHtml(bits.join(" | "))}</div>
      <div class="at-note">${escapeHtml(j.summary)}</div>
    </div>`;
  }).join("");
  const head = isPlan
    ? `Kế hoạch trên ${res.port} (${res.avg_voltage_v}V) — chưa có chuyển động nào. ${res.has_reference ? "Đã có mốc biên lưu sẵn." : "Chưa có mốc biên, lần chạy đầu sẽ tự lưu."}`
    : res.aborted ? "Đã dừng giữa chừng (E-STOP). Lực giữ đã nhả." : `Kết quả tổng thể: ${res.overall.toUpperCase()} (${res.timestamp})`;
  $("#boundaryResults").innerHTML = `<p class="drawer-sub">${escapeHtml(head)}</p>${rows}`;
}

function renderBoundaryState() {
  const text = S.boundary_progress || "";
  const progress = $("#boundaryProgress");
  progress.hidden = !text;
  progress.textContent = text;
  const runBtn = $("#boundaryRunBtn");
  const ready = S.backend === "feetech_raw" && S.connected.follower && !S.teleop_active && !S.setup_pose_active;
  runBtn.disabled = !ready;
  runBtn.title = ready ? "" : "Cần chế độ Serial trực tiếp, đã kết nối Follower và không đang chạy Teleop.";
  if (!ready && boundaryArmed) {
    clearTimeout(boundaryArmed);
    boundaryArmed = null;
    runBtn.textContent = "Chạy về biên";
  }
  $('[data-act="boundaryPlan"]').disabled = !(S.backend === "feetech_raw" || S.backend === "observe") || !S.connected.follower;
  if (S.boundary_last) {
    const sig = JSON.stringify(S.boundary_last);
    if (sig !== boundarySig) {
      boundarySig = sig;
      renderBoundary(S.boundary_last, false);
    }
  }
}

function renderAutotest(res) {
  const sum = $("#autotestSummary");
  const roleLabel = res.detected_role === "follower_12v" ? "Follower 12V" : "Leader 5V";
  sum.hidden = false;
  sum.innerHTML = `<strong>Cổng ${escapeHtml(res.port)} (${roleLabel} · ${res.avg_voltage_v}V)</strong> — `
    + (res.active_sweep_ran ? "Đã đo tĩnh + nhích cơ khí lực mềm 26%." : "Đã đo tĩnh thanh ghi & cảm biến.");
  $("#autotestResults").innerHTML = res.joints.map(j => {
    const metrics = j.pos_ticks !== undefined
      ? [
          `Góc ${j.position_deg}°`,
          `Nhiễu ${j.jitter_ticks} tick`,
          `${j.voltage_v}V · ${j.temperature_c}°C`,
          `EEPROM ${j.eeprom_min}..${j.eeprom_max} (${j.eeprom_span_deg}°)`,
          j.hold_load_pct !== null ? `Tải giữ ${j.hold_load_pct}% (${j.balance_label})` : null,
          j.return_err_deg !== null ? `Độ rơ ${j.return_err_deg}°` : null,
        ].filter(Boolean).join("  |  ")
      : "";
    return `<div class="at-row">
      <div class="at-top">
        <strong>${escapeHtml(j.label)}</strong>
        <span class="at-badge ${escapeHtml(j.grade)}">${escapeHtml(j.grade_text)}</span>
      </div>
      ${metrics ? `<div class="at-metrics">${escapeHtml(metrics)}</div>` : ""}
      <div class="at-note">${escapeHtml(j.summary)}</div>
    </div>`;
  }).join("");
}

// Server tự đưa tay sang tư thế khác hoặc đổi mốc góc: bỏ góc đích cũ trên thanh trượt
const MOVES_ARM = new Set([
  "autoConnect", "connect", "quickTeleop", "toggleTeleop", "oneClickReady", "calibGripper", "setupPose",
  "sp041Release", "sp041Sync", "sp041Dir", "sp041Clear", "calibStart", "calibSave", "boundaryRun", "runAutotest",
]);

document.addEventListener("click", e => {
  if (e.target === $("#setupDrawer")) { setDrawer(false); return; }
  if (e.target === $("#autotestModal")) { setAutotestModal(false); return; }
  if (e.target === $("#calibModal") && !calibState?.active) { setCalibModal(false); return; }
  const b = e.target.closest("[data-act]");
  if (!b || b.disabled) return;
  const { act, side } = b.dataset;
  const seq = estopSeq;
  if (MOVES_ARM.has(act)) dropTargets();

  switch (act) {
    case "backend": return run(async () => {
      pings.follower = pings.leader = null;
      targets.follower = {}; targets.leader = {};
      calibState = null;
      stopCalibPolling();
      const next = await api("/api/backend", { backend: b.dataset.value });
      render(next);
      if (next.backend !== "mock") refreshHardwareRoster();
    });
    case "autoConnect": return run(async () => {
      const lSel = $("#quickLeaderSelect");
      const chosenLeader = (!lSel.hidden && lSel.value) ? lSel.value : undefined;
      const targetBackend = ["feetech_raw", "lerobot"].includes(S.backend) ? S.backend : "feetech_raw";
      store.set("backend", targetBackend);
      const next = await api("/api/auto_connect", {
        backend: targetBackend,
        leader_port: chosenLeader,
      });
      render(next);
      refreshHardwareRoster();
    });
    case "quickHealthCheck": return run(async () => {
      setAutotestModal(true);
      $("#autotestRole").value = "follower";
      $("#autotestUnlock").checked = true;
      const canMove = S.backend === "feetech_raw";
      $("#autotestSweep").disabled = !canMove;
      $("#autotestSweep").checked = false; // Fast static + EEPROM unlock first so arm doesn't move unexpectedly!
      const btn = $("#runAutotestBtn");
      btn.disabled = true;
      btn.textContent = "Đang mở khóa EEPROM & kiểm tra 6 khớp…";
      try {
        const res = await api("/api/autotest", {
          side: "follower",
          active_sweep: false,
          unlock_eeprom: true,
        });
        renderAutotest(res);
        await refresh();
      } finally {
        btn.disabled = false;
        btn.textContent = "Bắt đầu tự kiểm tra";
      }
    });
    case "quickTeleop": return run(async () => {
      if (S.teleop_active) {
        render(await api("/api/teleop", { enabled: false }));
        return;
      }
      const syncMode = $("#syncModeSelect")?.value || "auto_1to1";
      // Đang mô phỏng thì chỉ bật bám ảo; nối tay thật là việc của nút kết nối
      const simulation = S.backend === "mock";
      const bothReady = simulation || (["feetech_raw", "lerobot"].includes(S.backend) && S.connected.follower && S.connected.leader);
      if (!bothReady) {
        const lSel = $("#quickLeaderSelect");
        const chosenLeader = (!lSel.hidden && lSel.value) ? lSel.value : undefined;
        store.set("backend", "feetech_raw");
        render(await api("/api/auto_connect", { backend: "feetech_raw", leader_port: chosenLeader }));
        assertNotStopped(seq);
      }
      render(await api("/api/teleop", { enabled: true, sync_mode: syncMode, simulation }));
    });
    case "toggleSp041": {
      setSp041Modal($("#sp041Modal").hidden);
      return;
    }
    case "sp041Preview": {
      arm3dView.setSyncPreview(!arm3dView.isSyncPreview());
      renderSp041Modal();
      return;
    }
    case "sp041Release": return run(async () => {
      const sides = side === "both" ? ["follower", "leader"] : [side];
      render(await api("/api/sp041_sync", { action: "release_torque", sides }));
    });
    case "sp041Sync": return run(async () => {
      const sides = side === "both" ? ["follower", "leader"] : [side];
      render(await api("/api/sp041_sync", { action: "sync", sides }));
    });
    case "sp041Dir": return run(async () => {
      const sides = side === "both" ? ["follower", "leader"] : [side];
      const next = await api("/api/sp041_sync", { action: "directions", sides });
      // Once directions are confirmed, turn off static preview so user immediately sees their real arms moving in 3D!
      arm3dView.setSyncPreview(false);
      render(next);
    });
    case "sp041Clear": return run(async () => {
      const sides = side === "both" ? ["follower", "leader"] : [side];
      render(await api("/api/sp041_sync", { action: "clear", sides }));
    });
    case "toggleCalib": {
      setCalibModal($("#calibModal").hidden);
      return;
    }
    case "closeCalib": {
      if (calibState?.active) {
        run(async () => {
          await api("/api/calibrate", { action: "cancel" });
          calibState = null;
          renderCalibWizard();
          setCalibModal(false);
          await refresh();
        });
      } else {
        setCalibModal(false);
      }
      return;
    }
    case "refreshHardware": return refreshHardwareRoster();
    case "calibStart": return run(async () => {
      $("#calibDoneBox").hidden = true;
      const res = await api("/api/calibrate", {
        action: "start",
        side: $("#calibRole").value,
        port: $("#calibPortSelect").value || undefined,
      });
      calibState = res.calib;
      if (res.status) render(res.status);
      renderCalibWizard();
      startCalibPolling();
    });
    case "calibMidpoint": return run(async () => {
      const res = await api("/api/calibrate", { action: "set_midpoint" });
      calibState = res.calib;
      renderCalibWizard();
    });
    case "calibResetSweep": return run(async () => {
      const res = await api("/api/calibrate", { action: "reset_sweep" });
      calibState = res.calib;
      renderCalibWizard();
    });
    case "calibSave": return run(async () => {
      stopCalibPolling();
      const res = await api("/api/calibrate", { action: "save" });
      calibState = null;
      renderCalibWizard();
      if (res.status) render(res.status);
      const done = $("#calibDoneBox");
      done.hidden = false;
      done.innerHTML = `<strong>Đã lưu hiệu chuẩn thành công!</strong> File LeRobot: <span class="mono">${escapeHtml(res.saved_file || "")}</span>. Bạn có thể chọn tiếp tay còn lại để hiệu chuẩn hoặc đóng bảng này để bật Teleop.`;
      refreshHardwareRoster();
    });
    case "calibCancel": return run(async () => {
      stopCalibPolling();
      const res = await api("/api/calibrate", { action: "cancel" });
      calibState = null;
      renderCalibWizard();
      if (res.status) render(res.status);
    });
    case "oneClickReady": return run(async () => {
      const lSel = $("#quickLeaderSelect");
      const chosenLeader = (lSel && !lSel.hidden && lSel.value) ? lSel.value : undefined;
      const syncMode = $("#syncModeSelect")?.value || "auto_1to1";
      teleopAsked = true;
      render(await api("/api/one_click_ready", {
        leader_port: chosenLeader,
        sync_mode: syncMode,
        enable_teleop: true,
        simulation: S.backend === "mock",
      }));
      if (S.backend !== "mock") refreshHardwareRoster(); // dò phần cứng là mở COM
    });
    case "reclutch": return run(async () => {
      render(await api("/api/reclutch", {}));
    });
    case "calibGripper": return run(async () => {
      const oldTxt = b.textContent;
      b.disabled = true;
      b.textContent = "Đang dò biên…";
      try {
        render(await api("/api/calibrate_gripper", {}));
      } finally {
        b.disabled = false;
        b.textContent = oldTxt;
      }
    });
    case "toggleTeleop": return run(async () => {
      const syncMode = $("#syncModeSelect")?.value || "auto_1to1";
      teleopAsked = !S.teleop_active;
      render(await api("/api/teleop", { enabled: teleopAsked, sync_mode: syncMode, simulation: S.backend === "mock" }));
    });
    case "toggleSetup": {
      setDrawer($("#setupDrawer").hidden);
      return;
    }
    case "toggleAutotest": {
      setAutotestModal($("#autotestModal").hidden);
      return;
    }
    case "toggleInvert": return run(async () => {
      targets[activeRole] = {};
      render(await api("/api/invert", { side: activeRole, joint: b.dataset.joint }));
    });
    case "resetInvert": return run(async () => {
      targets[activeRole] = {};
      render(await api("/api/invert", { side: activeRole, reset_all: true }));
    });
    case "calibInvert": return run(async () => {
      if (!calibState) return;
      render(await api("/api/invert", { side: calibState.role, joint: b.dataset.joint }));
      const r = await api("/api/calibrate", { action: "poll" });
      if (r.calib) {
        calibState = r.calib;
        renderCalibWizard();
      }
    });
    case "boundaryDir": return run(async () => {
      render(await api("/api/boundary_dir", { joint: b.dataset.joint, direction: Number(b.dataset.dir) }));
      if ((S.backend === "feetech_raw" || S.backend === "observe") && S.connected.follower) {
        renderBoundary(await api("/api/boundary_sync", { action: "plan" }), true);
      }
    });
    case "boundaryPlan": return run(async () => {
      renderBoundary(await api("/api/boundary_sync", { action: "plan" }), true);
    });
    case "boundaryRun": {
      if (boundaryArmed === null) {
        b.textContent = "Bấm lần nữa: tay sẽ tự chuyển động chạm cữ";
        boundaryArmed = setTimeout(() => { boundaryArmed = null; b.textContent = "Chạy về biên"; }, 6000);
        return;
      }
      clearTimeout(boundaryArmed);
      boundaryArmed = null;
      b.textContent = "Chạy về biên";
      return run(async () => {
        boundarySig = "";
        render(await api("/api/boundary_sync", { action: "run", rebase: $("#boundaryRebase").checked }));
      });
    }
    case "runAutotest": return run(async () => {
      const btn = $("#runAutotestBtn");
      btn.disabled = true;
      btn.textContent = "Đang tự kiểm tra 6 khớp…";
      try {
        const res = await api("/api/autotest", {
          side: $("#autotestRole").value,
          active_sweep: $("#autotestSweep").checked,
          unlock_eeprom: $("#autotestUnlock").checked,
        });
        renderAutotest(res);
        await refresh();
      } finally {
        btn.disabled = false;
        btn.textContent = "Bắt đầu tự kiểm tra";
      }
    });
    case "toggleLog": {
      const d = $("#logDrawer");
      d.hidden = !d.hidden;
      $("#logToggleBtn").setAttribute("aria-expanded", String(!d.hidden));
      return;
    }
    case "stageTab": {
      const tab = b.dataset.tab;
      $$('[data-act="stageTab"]').forEach(t => t.setAttribute("aria-selected", String(t === b)));
      Object.entries(stageViews).forEach(([name, view]) => { view.hidden = name !== tab; });
      if (tab === "camera") snap();
      if (tab === "threeD") arm3dView.update(S, activeRole);
      return;
    }
    case "importSortDuoSync": return run(async () => {
      const imported = await importSortDuoProfilesToStudio();
      await refresh();
      b.textContent = imported ? `Đã nhập ${imported} mốc` : "Không có mốc mới";
      setTimeout(() => { b.textContent = "Nhập mốc Sync đã lấy trong game Sort Duo"; }, 3000);
    });
    case "ikPreset": return run(async () => {
      const res = await api("/api/ik_move", {
        side: "follower",
        forward_m: Number(b.dataset.fwd),
        lateral_m: Number(b.dataset.lat),
        holding: false,
      });
      if (res.ik_targets_deg) {
        Object.entries(res.ik_targets_deg).forEach(([k, v]) => {
          targets.follower[k] = v;
          markMoving("follower", k);
        });
      }
      render(res);
    });
    case "selectRole": {
      activeRole = b.dataset.role;
      store.set("activeRole", activeRole);
      renderRack();
      if (!stageViews.threeD.hidden) arm3dView.update(S, activeRole);
      return;
    }
    case "estop": return estop();
    case "labPick": return run(labPick);
    case "labReset": arm3dView.lab()?.world.reset(); arm3dView.redraw(); return;
    case "estopReset": return run(async () => {
      const seq = estopSeq;
      dropTargets();
      const next = await api("/api/estop_reset", {});
      if (seq === estopSeq) render(next); // E-STOP bấm lại trong lúc chờ thì giữ nguyên trạng thái khóa
    });
    case "dismiss": $("#banner").hidden = true; return;
    case "connect": return run(async () => render(await api("/api/connect", { side })));
    case "ping": return run(async () => {
      const r = await api("/api/ping", { side });
      pings[side] = Object.fromEntries(Object.entries(r.ping).map(([k, v]) => [+k, !!v]));
      await refresh();
    });
    case "setupPose": return run(async () => {
      render(await api("/api/setup_pose", { action: b.dataset.setup }));
    });
    case "pose": return run(async () => {
      const p = S.config.safe_poses[b.dataset.pose];
      Object.keys(p).forEach(k => { targets.follower[k] = p[k]; markMoving("follower", k); });
      render(await api("/api/pose", { side: "follower", pose: b.dataset.pose }));
    });
    case "grip": return moveJoint("follower", "gripper", Number(b.dataset.open));
    case "nudge": {
      const step = (e.shiftKey ? 5 : 1) * Number(b.dataset.dir);
      const cur = targets[activeRole][b.dataset.joint] ?? S.arms[activeRole]?.[b.dataset.joint]?.position_deg ?? 0;
      return moveJoint(activeRole, b.dataset.joint, cur + step);
    }
    case "scan": return run(async () => {
      ports = await api("/api/ports");
      await refreshHardwareRoster();
    });
    case "assign": {
      $(side === "follower" ? "#followerPort" : "#leaderPort").value = b.dataset.port;
      return;
    }
    case "savePorts": return run(async () => {
      render(await api("/api/config", {
        follower_port: $("#followerPort").value.trim(),
        leader_port: $("#leaderPort").value.trim(),
      }));
      lastCfgPorts = "";
    });
    case "snap": return snap();
    case "clearLog": {
      clearedSig = JSON.stringify((S.logs || []).at(-1) ?? null);
      renderChrome();
      return;
    }
  }
});

document.addEventListener("input", e => {
  const t = e.target;
  if (t.matches('input[type="range"][data-joint]')) {
    $(`.deg-input[data-joint="${t.dataset.joint}"]`).value = fmt(t.value);
  }
});

document.addEventListener("change", e => {
  const t = e.target;
  if (t.matches('input[type="range"][data-joint], .deg-input[data-joint]')) {
    // Ô số bị xóa trống không phải là lệnh về 0°
    if (staleGesture || t.value === "") { if (S) renderRack(); return; }
    moveJoint(activeRole, t.dataset.joint, t.value);
  }
});

// Bấm nút E-STOP làm ô số đang gõ dở mất focus: không để thay đổi đó thành lệnh chạy
document.addEventListener("pointerdown", e => { staleGesture = Boolean(e.target.closest?.('[data-act="estop"]')); }, true);

document.addEventListener("keydown", e => {
  // Space chỉ nhường cho ô gõ chữ, ô tích và danh sách chọn; nút bấm vẫn kích hoạt được bằng Enter
  const keepsSpace = e.target.closest?.('input[type="text"], input[type="checkbox"], textarea, select');
  const spaceStops = e.key === " " && !keepsSpace && !e.target.closest?.(".site-nav");
  if (e.key !== "Escape" && !spaceStops) {
    staleGesture = false;
    return;
  }
  e.preventDefault();
  if (e.repeat) return;
  if (!$("#setupDrawer").hidden) setDrawer(false);
  estop();
});

/* ---------------- Camera ---------------- */
let cameraRequest = 0;
let cameraPending = null;
async function snap() {
  const box = $("#camBox");
  const name = $("#camName").value;
  if (cameraPending === name) return;
  const request = ++cameraRequest;
  cameraPending = name;
  try {
    const r = await api("/api/camera?name=" + encodeURIComponent(name));
    if (request !== cameraRequest) return;
    box.innerHTML = `<img width="${Number(r.width)}" height="${Number(r.height)}" alt="Khung hình từ camera ${escapeHtml(r.camera)}" src="data:image/jpeg;base64,${r.image}">`;
  } catch (e) {
    if (request === cameraRequest) box.innerHTML = `<p class="empty-msg">Không đọc được camera: ${escapeHtml(e.message)}</p>`;
  } finally {
    if (request === cameraRequest) cameraPending = null;
  }
}

$("#camName").addEventListener("change", snap);
let camTimer = null;
$("#camAuto").addEventListener("change", e => {
  clearInterval(camTimer);
  if (e.target.checked) {
    snap();
    camTimer = setInterval(() => { if (!$("#cameraView").hidden) snap(); }, 2000);
  }
});

$("#autotestRole").addEventListener("change", () => {
  if (S) {
    const canMove = S.backend === "feetech_raw" && $("#autotestRole").value === "follower";
    $("#autotestSweep").disabled = !canMove;
    $("#autotestSweep").checked = canMove;
  }
});
$("#calibRole").addEventListener("change", syncCalibPortOptions);

/* ---------------- Rời trang thiết bị ---------------- */
// Màn hình này bật Teleop thì cũng tắt khi rời đi, để tay không chạy tiếp ở nơi không còn nút dừng
// (kể cả khi lệnh bật còn đang chờ, hoặc Reset Gốc & Đồng Bộ còn đang chạy và sắp bật Teleop)
window.addEventListener("pagehide", () => {
  if (teleopAsked || S?.teleop_active || S?.one_click_progress) navigator.sendBeacon("/api/teleop", JSON.stringify({ enabled: false }));
});
window.addEventListener("beforeunload", e => {
  if (S?.setup_pose_active || S?.boundary_progress || S?.one_click_progress || S?.calib_active) e.preventDefault();
});

/* ---------------- Boot ---------------- */
(async function boot() {
  $("#powerOk").checked = store.get("powerOk", false);
  $("#powerOk").addEventListener("change", e => store.set("powerOk", e.target.checked));
  await refresh();
  // Không tự khôi phục backend thật của lần trước: chỉ kết nối phần cứng khi người vận hành bấm chọn
  try { ports = await api("/api/ports"); renderPortList(); } catch {}
  async function poll() {
    await refresh();
    const fast = Boolean(S?.one_click_progress || S?.setup_pose_active || S?.boundary_progress);
    setTimeout(poll, fast ? 160 : stageViews.threeD.hidden ? 1200 : S?.backend === "observe" ? 125 : 450);
  }
  setTimeout(poll, 450);
})();
