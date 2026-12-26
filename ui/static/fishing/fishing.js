"use strict";

/* ============================================================================
 * CÂU CÁ BIỂN SÂU · SO-ARM101 PRO DUAL-ARM THRESHOLD & DEEP-SEA FISHING ENGINE
 * - Streams 6-servo 12-bit ticks at 50 Hz over SSE (`GET /COM<N>`)
 * - Measures physical handle Max Deep Threshold (`0% Surface` -> `100% Max Deep`)
 *   via either 2-Point Manual Lock (Surface / Max Deep) or 6s Guided Auto-Sweep
 * - Maps handle depth threshold to 4 Ocean Depth Zones where deeper zones yield
 *   exponentially rarer, higher-value bioluminescent marine species & treasures.
 * ============================================================================ */

const W = 1280;
const H = 680;
const SKY_H = 112;
const SEA_BOTTOM = H - 26;
const SEA_SPAN = SEA_BOTTOM - SKY_H;
const MATCH_SECONDS = 90;
const TICKS_TO_DEG = 360 / 4096;

const SEA_MAPS = {
  reef:    { label: "Vịnh San Hô",    maxMeters: 400,  reqDeg: 25, dragWeight: 0.75, hazardRate: 0.14 },
  ocean:   { label: "Đại Dương Sâu",  maxMeters: 800,  reqDeg: 45, dragWeight: 1.00, hazardRate: 0.24 },
  mariana: { label: "Vực Mariana",    maxMeters: 1200, reqDeg: 65, dragWeight: 1.25, hazardRate: 0.34 },
};

// 4 Bathymetric Depth Zones (thresholds in % of Sea Depth: 0..25%, 25..55%, 55..80%, 80..100%)
const ZONES = [
  { id: 0, name: "Tầng Nắng Mặt Nước", from: 0.00, to: 0.25, topCol: "#1ca3cf", botCol: "#1479ab", mult: "x1" },
  { id: 1, name: "Tầng Rạn San Hô",    from: 0.25, to: 0.55, topCol: "#1479ab", botCol: "#0e4d7a", mult: "x3" },
  { id: 2, name: "Tầng Biển Thẳm",     from: 0.55, to: 0.80, topCol: "#0e4d7a", botCol: "#08294d", mult: "x8" },
  { id: 3, name: "Đáy Vực Mariana",    from: 0.80, to: 1.00, topCol: "#08294d", botCol: "#041126", mult: "x20+" },
];

// Procedural Vector Marine Loot Table (strictly ordered by depth band & value!)
const SPECIES = [
  // Zone 0: 0% - 25% (Surface)
  { id: "sardine",  name: "Cá Mòi Bạc",        val: 15,   minD: 0.03, maxD: 0.27, r: 16, spd: 52, wgt: 0.15, kind: "fish",    c1: "#93c5fd", c2: "#e0f2fe" },
  { id: "clown",    name: "Cá Hề San Hô",      val: 30,   minD: 0.08, maxD: 0.34, r: 17, spd: 46, wgt: 0.18, kind: "clown",   c1: "#fb923c", c2: "#ffffff" },
  { id: "star",     name: "Sao Biển Vàng",     val: 45,   minD: 0.15, maxD: 0.40, r: 16, spd: 20, wgt: 0.20, kind: "star",    c1: "#fcd34d", c2: "#f59e0b" },
  // Zone 1: 25% - 55% (Twilight Reef)
  { id: "tuna",     name: "Cá Ngừ Đại Dương",  val: 90,   minD: 0.26, maxD: 0.58, r: 23, spd: 78, wgt: 0.35, kind: "fish",    c1: "#38bdf8", c2: "#1e3a8a" },
  { id: "squid",    name: "Mực Ống Đỏ",        val: 135,  minD: 0.32, maxD: 0.65, r: 21, spd: 64, wgt: 0.38, kind: "squid",   c1: "#fb7185", c2: "#fecdd3" },
  { id: "emerald",  name: "Ngọc Lục Bảo",      val: 190,  minD: 0.42, maxD: 0.70, r: 17, spd: 14, wgt: 0.42, kind: "gem",     c1: "#34d399", c2: "#a7f3d0" },
  // Zone 2: 55% - 80% (Midnight Bathypelagic)
  { id: "sword",    name: "Cá Kiếm Xanh",      val: 280,  minD: 0.54, maxD: 0.84, r: 27, spd: 96, wgt: 0.55, kind: "sword",   c1: "#60a5fa", c2: "#dbeafe" },
  { id: "shark",    name: "Cá Mập Biển Sâu",   val: 420,  minD: 0.60, maxD: 0.88, r: 30, spd: 82, wgt: 0.68, kind: "shark",   c1: "#94a3b8", c2: "#e2e8f0" },
  { id: "silver_c", name: "Rương Bạc Cổ",      val: 550,  minD: 0.66, maxD: 0.88, r: 22, spd: 8,  wgt: 0.72, kind: "chest",   c1: "#cbd5e1", c2: "#38bdf8" },
  // Zone 3: 80% - 100% MAX DEEP (Mariana Abyss — massive rewards!)
  { id: "angler",   name: "Cá Lồng Đèn Phát Quang", val: 780,  minD: 0.78, maxD: 0.99, r: 25, spd: 58, wgt: 0.75, kind: "angler", c1: "#a855f7", c2: "#fde047", glow: true },
  { id: "pearl",    name: "Ngọc Trai Đen Hoàng Gia", val: 1050, minD: 0.83, maxD: 1.00, r: 20, spd: 10, wgt: 0.80, kind: "pearl",  c1: "#1e1b4b", c2: "#f472b6", glow: true },
  { id: "gold_c",   name: "Rương Kho Báu Vực Thẳm", val: 1400, minD: 0.88, maxD: 1.00, r: 25, spd: 4,  wgt: 0.92, kind: "chest",  c1: "#f59e0b", c2: "#fef08a", glow: true },
  { id: "diamond",  name: "Kim Cương Mariana", val: 2000, minD: 0.92, maxD: 1.00, r: 21, spd: 6,  wgt: 0.85, kind: "gem",    c1: "#22d3ee", c2: "#ffffff", glow: true },
];

const DEPTH_AXIS_OPTIONS = [
  { key: "reach23", label: "Vươn cần (Tổ hợp ID2 Vai + ID3 Khuỷu)" },
  { key: "j2",      label: "ID 2 — Nâng vai" },
  { key: "j3",      label: "ID 3 — Gập khuỷu" },
  { key: "j4",      label: "ID 4 — Gập cổ tay" },
];

const $ = (s, r = document) => r.querySelector(s);
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
const lerp = (a, b, t) => a + (b - a) * t;
const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

// Modular signed 12-bit encoder delta (-2048..+2047) safe across 4095 <-> 0 wrap!
function tickDelta(raw, ref) {
  return ((Math.round(raw) - Math.round(ref) + 6144) % 4096) - 2048;
}

const store = {
  get(k, d) { try { const v = localStorage.getItem("so101fish." + k); return v === null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem("so101fish." + k, JSON.stringify(v)); } catch {} },
};

const cv = $("#seaCanvas");
const ctx = cv.getContext("2d");

let seaMapKey = store.get("seaMap", "ocean");
let scaleMode = store.get("scaleMode", "normalized");
let gripMode = store.get("gripMode", "auto_reel");
if (!["auto_reel", "hold_reel", "two_tap", "manual_lift"].includes(gripMode)) {
  gripMode = "auto_reel";
}
let laneMode = store.get("laneMode", "dual");
$("#seaMapSelect").value = seaMapKey;
$("#scaleModeSelect").value = scaleMode;
$("#gripModeSelect").value = gripMode;
$("#laneModeSelect").value = laneMode;

let hwPorts = []; // [{device, detected_role, voltage_v}]
let portNames = [];

function defaultCalibration() {
  return {
    surfaceTicks: null,     // 6-servo tick array at 0m water surface
    maxDeepDelta: 480,      // ticks at 100% Max Deep (~42 deg default)
    deepDir: 1,             // +1 or -1
    panCenter: null,
    panHalfSpan: 460,       // ticks left/right (~40 deg each side)
    gripOpenTick: null,
    gripCloseDelta: 220,    // ticks from open to closed (~19 deg comfortable trigger squeeze)
    gripDir: 1,
    gripCalibrated: false,
    invDepth: false,
    invPan: false,
    invGrip: false,
    calibrated: false,
  };
}

const players = [0, 1].map(i => ({
  i,
  name: i === 0 ? "TÀU XANH (TAY 1)" : "TÀU CAM (TAY 2)",
  short: i === 0 ? "XANH" : "CAM",
  color: i === 0 ? "#31adff" : "#ff8637",
  accent: i === 0 ? "#bae6fd" : "#fed7aa",
  port: "",
  savedPort: store.get(`port.${i}`, ""),
  depthAxis: store.get(`depthAxis.${i}`, "reach23"),
  cal: { ...defaultCalibration(), ...(store.get(`cal.${i}`, {}) || {}) },
  stream: null,
  raw: null,
  prevRaw: null,
  lastRx: -1e9,
  // Calibration wizard state
  sweepJob: null,
  // Live normalized channels
  ch: { pan: 0.5, depth: 0.0, grip: 0.0, rawDepthDeg: 0.0, maxReachPct: 100, live: false },
  // Physical hook & boat state in world coordinates
  boatX: i === 0 ? 340 : 940,
  hookX: i === 0 ? 340 : 940,
  hookY: SKY_H + 14,
  targetX: i === 0 ? 340 : 940,
  targetY: SKY_H + 14,
  closed: false,
  prevClosed: false,
  uiReelPulse: false,
  reeling: false,         // Motorized winch pulling hook & catch up to boat!
  reelEmpty: false,       // Reeling up initiated before snagging an item
  reelPhase: 0,
  waitReleaseAtTop: false,// Keeps hook docked at boat after reward until trigger is released
  lastRewardText: "",
  held: null,
  score: 0,
  catches: 0,
  deepCombo: 0,
  maxDepthReachedPct: 0,
  stun: 0,
  sonarPulse: 0,
  toasts: [],
  kbd: { l: 0, r: 0, u: 0, d: 0, grip: 0 },
}));

let gameState = "ready"; // "ready" | "play" | "end"
let timeLeft = MATCH_SECONDS;
let entities = [];
let rewardParticles = [];
let bubbles = Array.from({ length: 34 }, () => ({
  x: Math.random() * W,
  y: SKY_H + Math.random() * SEA_SPAN,
  r: 1.5 + Math.random() * 3.5,
  spd: 14 + Math.random() * 26,
  wobble: Math.random() * 6.28,
}));
let spawnClock = 0;

/* ---------------- Depth Axis & Channel Extraction ---------------- */
function computeAxisDeltaTicks(raw, refTicks, axisKey) {
  const d1 = tickDelta(raw[1], refTicks[1]); // ID 2 shoulder_lift
  const d2 = tickDelta(raw[2], refTicks[2]); // ID 3 elbow_flex
  const d3 = tickDelta(raw[3], refTicks[3]); // ID 4 wrist_flex
  if (axisKey === "j2") return d1;
  if (axisKey === "j3") return d2;
  if (axisKey === "j4") return d3;
  // "reach23": Magnitude-signed combined reach of Shoulder + Elbow!
  // On SO-101, pushing the handle forward/down moves shoulder_lift and opens/folds elbow.
  // Project onto whichever combined direction moves away from the surface rest pose:
  return d1 + 0.65 * d2;
}

function loadPortCal(p, port) {
  if (!port) return;
  p.cal = defaultCalibration(); // Không mang ngưỡng của tay cầm cũ sang cổng mới
  const saved = store.get(`cal.${p.i}.${port}`, null);
  if (saved) {
    p.cal = { ...defaultCalibration(), ...saved };
  } else {
    // Seed from Studio SP041 profile if available so user gets instant response even before custom threshold lock!
    const spRaw = localStorage.getItem(`six:${p.i}:${port}`) || localStorage.getItem(`six:0:${port}`);
    if (spRaw) {
      try {
        const sp = JSON.parse(spRaw);
        if (sp && Array.isArray(sp.zero) && sp.zero.length === 6) {
          // sp.zero là tick ở CUỐI hành trình (đế +110°), nên phải quy về 0° mới là giữa làn;
          // mặt nước lấy theo tư thế thật ở gói tin đầu tiên
          const back = (sp.sign?.[0] ?? 1) * (sp.reference?.[0] ?? 0) / TICKS_TO_DEG;
          p.cal.panCenter = ((Math.round(sp.zero[0] - back) % 4096) + 4096) % 4096;
          p.cal.gripOpenTick = sp.zero[5];
        }
      } catch {}
    }
  }
}

function savePortCal(p) {
  store.set(`cal.${p.i}`, p.cal);
  if (p.port) store.set(`cal.${p.i}.${p.port}`, p.cal);
}

function updatePlayerChannels(p, now) {
  const online = Boolean(p.port && p.raw && (now - p.lastRx) < 650);
  if (!online) {
    p.ch.live = false;
    return;
  }
  // Auto-bootstrap surface reference on first live packet so the arm responds immediately!
  if (!Array.isArray(p.cal.surfaceTicks) || p.cal.surfaceTicks.length !== 6) {
    p.cal.surfaceTicks = p.raw.slice();
    p.cal.panCenter ??= p.raw[0];
    p.cal.gripOpenTick ??= p.raw[5];
  }

  const ref = p.cal.surfaceTicks;
  const panRawDelta = tickDelta(p.raw[0], p.cal.panCenter ?? ref[0]) * (p.cal.invPan ? -1 : 1);
  const panNorm = clamp(0.5 + panRawDelta / Math.max(80, 2 * p.cal.panHalfSpan), 0, 1);

  const depthDelta = computeAxisDeltaTicks(p.raw, ref, p.depthAxis) * p.cal.deepDir * (p.cal.invDepth ? -1 : 1);
  const rawDepthDeg = Math.max(0, depthDelta * TICKS_TO_DEG);
  const maxCalDeg = Math.max(8, p.cal.maxDeepDelta * TICKS_TO_DEG);
  const sea = SEA_MAPS[seaMapKey];

  let depthNorm;
  let maxReachPct = 100;
  if (scaleMode === "physical") {
    // Physical threshold law: sea requires `sea.reqDeg` degrees for 100% seabed!
    // If handle's Max Deep is smaller than sea.reqDeg, your max reachable depth is capped proportionally!
    depthNorm = clamp(rawDepthDeg / sea.reqDeg, 0, 1);
    maxReachPct = clamp(Math.round((maxCalDeg / sea.reqDeg) * 100), 10, 100);
  } else {
    // Normalized Max Deep law: 100% of your calibrated handle Max Biên Deep reaches 100% seabed!
    depthNorm = clamp(depthDelta / Math.max(60, p.cal.maxDeepDelta), 0, 1);
    maxReachPct = 100;
  }

  const gripRef = p.cal.gripOpenTick ?? ref[5];
  const rawGripDelta = tickDelta(p.raw[5], gripRef);
  // Before explicit trigger calibration, accept squeeze in EITHER encoder direction automatically!
  const signedGrip = p.cal.gripCalibrated
    ? rawGripDelta * p.cal.gripDir
    : Math.abs(rawGripDelta);
  let gripNorm = clamp(signedGrip / Math.max(45, p.cal.gripCloseDelta), 0, 1);
  if (p.cal.invGrip) gripNorm = 1 - gripNorm;

  // Wrist roll (ID 5 -> index 4) velocity triggers bonus Sonar pulse!
  if (p.prevRaw) {
    const rollStep = Math.abs(tickDelta(p.raw[4], p.prevRaw[4]));
    if (rollStep > 26 && p.sonarPulse <= 0.1) p.sonarPulse = 1.0;
  }

  p.ch = {
    pan: panNorm,
    depth: depthNorm,
    grip: gripNorm,
    rawDepthDeg,
    depthTicks: Math.round(depthDelta),
    maxCalDeg,
    maxReachPct,
    live: true,
  };
}

/* ---------------- 2-Point Manual & 6s Guided Threshold Calibration ---------------- */
function lockSurfacePose(p) {
  if (!p.raw) return;
  p.cal.surfaceTicks = p.raw.slice();
  p.cal.panCenter = p.raw[0];
  p.cal.gripOpenTick = p.raw[5];
  p.cal._surfaceLockedAt = Date.now();
  savePortCal(p);
  pushToast(p, "Đã chốt Mốc Mặt Nước (0m)", true);
  renderDeck();
}

function lockMaxDeepPose(p) {
  if (!p.raw) return;
  if (!Array.isArray(p.cal.surfaceTicks)) {
    p.cal.surfaceTicks = p.raw.slice();
  }
  const d = computeAxisDeltaTicks(p.raw, p.cal.surfaceTicks, p.depthAxis);
  if (Math.abs(d) < 55) {
    pushToast(p, "Hãy đẩy cần xuống sâu hơn (≥5°) rồi bấm Chốt Max Deep!", false);
    renderDeck();
    return;
  }
  p.cal.deepDir = d >= 0 ? 1 : -1;
  p.cal.maxDeepDelta = Math.round(Math.abs(d));
  p.cal.invDepth = false;
  p.cal.calibrated = true;
  savePortCal(p);
  const deg = (p.cal.maxDeepDelta * TICKS_TO_DEG).toFixed(1);
  pushToast(p, `Đã chốt Max Biên Deep: ${deg}° (${p.cal.maxDeepDelta} tick)`, true);
  renderDeck();
}

function lockGripClosed(p) {
  if (!p.raw) return;
  const openT = p.cal.gripOpenTick ?? (p.cal.surfaceTicks ? p.cal.surfaceTicks[5] : p.raw[5]);
  const d = tickDelta(p.raw[5], openT);
  if (Math.abs(d) < 35) {
    pushToast(p, "Hãy bóp cò kẹp hết cỡ rồi bấm Chốt Cò Kẹp!", false);
    return;
  }
  p.cal.gripDir = d >= 0 ? 1 : -1;
  p.cal.gripCloseDelta = Math.round(Math.abs(d));
  p.cal.gripCalibrated = true;
  p.cal.invGrip = false;
  p.cal.calibrated = true;
  savePortCal(p);
  pushToast(p, `Đã chốt ngưỡng Cò Kẹp & Thu cần (${p.cal.gripCloseDelta} tick)`, true);
  renderDeck();
}

function startGuidedSweep(p) {
  if (!p.raw) return;
  p.sweepJob = {
    t0: performance.now(),
    phase: "surface", // 1.8s surface hold -> 5.2s full deep + pan + trigger sweep
    samples: [],
    surf: null,
    panMin: 0,
    panMax: 0,
    deepMin: 0,
    deepMax: 0,
    gripMin: 0,
    gripMax: 0,
  };
  renderDeck();
}

function feedGuidedSweep(p, raw, now) {
  const job = p.sweepJob;
  if (!job) return;
  const elapsed = (now - job.t0) / 1000;
  if (job.phase === "surface") {
    job.samples.push(raw.slice());
    if (elapsed >= 1.8) {
      // Median per joint for rock-solid zero
      job.surf = [0, 1, 2, 3, 4, 5].map(k => {
        const arr = job.samples.map(s => s[k]).sort((a, b) => a - b);
        return arr[arr.length >> 1];
      });
      job.phase = "sweep";
      job.t0 = now;
      renderDeck();
    }
    return;
  }
  const dPan = tickDelta(raw[0], job.surf[0]);
  const dDeep = computeAxisDeltaTicks(raw, job.surf, p.depthAxis);
  const dGrip = tickDelta(raw[5], job.surf[5]);
  job.panMin = Math.min(job.panMin, dPan);
  job.panMax = Math.max(job.panMax, dPan);
  job.deepMin = Math.min(job.deepMin, dDeep);
  job.deepMax = Math.max(job.deepMax, dDeep);
  job.gripMin = Math.min(job.gripMin, dGrip);
  job.gripMax = Math.max(job.gripMax, dGrip);

  if (elapsed >= 5.2) {
    p.sweepJob = null;
    p.cal.surfaceTicks = job.surf;
    p.cal.panCenter = (job.surf[0] + Math.round((job.panMin + job.panMax) / 2) + 4096) % 4096;
    p.cal.panHalfSpan = Math.max(120, Math.round((job.panMax - job.panMin) / 2));

    if (Math.abs(job.deepMax) >= Math.abs(job.deepMin)) {
      p.cal.deepDir = 1;
      p.cal.maxDeepDelta = Math.max(90, Math.round(Math.abs(job.deepMax)));
    } else {
      p.cal.deepDir = -1;
      p.cal.maxDeepDelta = Math.max(90, Math.round(Math.abs(job.deepMin)));
    }

    p.cal.gripOpenTick = job.surf[5];
    if (Math.abs(job.gripMax) >= Math.abs(job.gripMin)) {
      p.cal.gripDir = 1;
      p.cal.gripCloseDelta = Math.max(55, Math.round(Math.abs(job.gripMax)));
    } else {
      p.cal.gripDir = -1;
      p.cal.gripCloseDelta = Math.max(55, Math.round(Math.abs(job.gripMin)));
    }
    p.cal.gripCalibrated = true;
    p.cal.invDepth = false;
    p.cal.invPan = false;
    p.cal.invGrip = false;
    p.cal.calibrated = true;
    savePortCal(p);
    pushToast(p, `Đo ngưỡng hoàn tất: Max Deep ${(p.cal.maxDeepDelta * TICKS_TO_DEG).toFixed(0)}°!`, true);
    renderDeck();
  }
}

/* ---------------- SSE 50Hz Connection & Auto-Discovery ---------------- */
const gameVisible = () => !document.hidden && !window.frameElement?.closest("[hidden]");

function dropSignal(p) {
  p.raw = null;
  p.prevRaw = null;
  if (p.sweepJob) {
    p.sweepJob = null;
    pushToast(p, "Mất tín hiệu khi đang đo ngưỡng — hãy đo lại!", false);
    renderDeck();
  }
}

function closeStream(p) {
  p.stream?.close();
  p.stream = null;
  dropSignal(p);
}

function openStream(p) {
  if (p.stream || !p.port || !gameVisible()) return;
  const es = new EventSource("/" + p.port);
  p.stream = es;
  es.onmessage = evt => {
    if (evt.data === "offline") {
      dropSignal(p);
      return;
    }
    const nums = evt.data.split(",").map(Number);
    if (nums.length !== 6 || nums.some(v => !Number.isInteger(v) || v < 0 || v > 4095)) return;
    p.prevRaw = p.raw;
    p.raw = nums;
    const now = performance.now();
    p.lastRx = now;
    if (p.sweepJob) feedGuidedSweep(p, nums, now);
  };
  es.onerror = () => dropSignal(p);
}

// Game bị che (đổi tab) thì đóng luồng 50 Hz: trình duyệt chỉ cho 6 kết nối tới server,
// để luồng chạy ngầm sẽ làm lệnh từ Studio (kể cả E-STOP) phải xếp hàng chờ
function syncStreams() {
  players.forEach(p => {
    if (!gameVisible()) closeStream(p);
    else if (portNames.includes(p.port)) openStream(p);
  });
}
document.addEventListener("visibilitychange", syncStreams);
window.addEventListener("studio:visibility", syncStreams);

function connectPort(p, portName) {
  // Prevent both players holding the exact same COM port simultaneously
  const other = players[1 - p.i];
  if (portName && other.port === portName) {
    pushToast(p, `Cổng ${portName} đang dùng cho ${other.short}!`, false);
    renderDeck();
    return;
  }
  closeStream(p);
  p.port = portName;
  p.savedPort = portName;
  p.lastRx = -1e9;
  store.set(`port.${p.i}`, portName);
  loadPortCal(p, portName);
  openStream(p);
  updateMode();
  renderDeck();
}

let connectNote = "";
function updateMode() {
  const real = players.some(p => p.port);
  const text = real
    ? "Chế độ: " + players.map(p => `${p.short}: ${p.port ? `tay thật ${p.port}${p.ch.live ? "" : " (chờ tín hiệu)"}` : "bàn phím"}`).join(" · ")
    : `Chế độ: Bàn phím${connectNote}`;
  if ($("#inputMode").textContent !== text) $("#inputMode").textContent = text;
  $("#connectReal").hidden = real;
}
$("#connectReal").textContent = "Kết nối tay thật";
$("#connectReal").hidden = false;
$("#connectReal").addEventListener("click", async () => {
  const button = $("#connectReal");
  button.blur();
  button.disabled = true;
  connectNote = " · đang tìm tay thật…";
  updateMode();
  await discoverPorts();
  connectNote = " · không thấy tay Leader, hãy chọn cổng COM bên dưới";
  button.disabled = false;
  updateMode();
});

async function discoverPorts() {
  try {
    const r = await fetch("/api/hardware");
    if (r.ok) {
      const data = await r.json();
      hwPorts = data.arms || [];
      portNames = hwPorts.map(a => a.device);
    }
  } catch {}
  if (!portNames.length) {
    await new Promise(resolve => {
      const es = new EventSource("/ports");
      es.onmessage = e => {
        es.close();
        portNames = e.data.split(",").filter(n => /^COM\d+$/i.test(n));
        resolve();
      };
      es.onerror = () => { es.close(); resolve(); };
    });
  }

  // Smart auto-bind 2 Leader 5V arms on first visit if user hasn't picked ports yet!
  const leaders = hwPorts.filter(a => a.detected_role === "leader").map(a => a.device);
  players.forEach((p, idx) => {
    if (p.port && portNames.includes(p.port)) {
      if (!p.stream) connectPort(p, p.port);
    } else if (!p.port && p.savedPort && portNames.includes(p.savedPort) && players[1 - idx].port !== p.savedPort) {
      connectPort(p, p.savedPort);
    } else if (!p.port && leaders[idx] && players[1 - idx].port !== leaders[idx]) {
      connectPort(p, leaders[idx]);
    }
  });
  renderDeck();
}

/* ---------------- Spawning & Marine Ecosystem ---------------- */
function playerLaneBounds(p) {
  if (laneMode === "solo") return [76, W - 76];
  return p.i === 0 ? [76, W / 2 - 26] : [W / 2 + 26, W - 76];
}

function activePlayers() {
  return laneMode === "solo" ? [players[0]] : players;
}

function spawnEntityForLane(laneIdx, forceDeep = false) {
  const p = players[laneIdx];
  const [xMin, xMax] = playerLaneBounds(p);
  // Stratified depth sampling so deep zones ALWAYS teem with high-value treasures!
  const d = forceDeep ? lerp(0.76, 0.985, Math.random()) : Math.pow(Math.random(), 0.88);
  const candidates = SPECIES.filter(sp => d >= sp.minD && d <= sp.maxD);
  const sp = candidates.length
    ? candidates[Math.floor(Math.random() * candidates.length)]
    : SPECIES[0];

  const dir = Math.random() < 0.5 ? -1 : 1;
  entities.push({
    lane: laneIdx,
    sp,
    x: lerp(xMin + 24, xMax - 24, Math.random()),
    y: SKY_H + 22 + d * (SEA_SPAN - 36),
    depthNorm: d,
    vx: dir * sp.spd * lerp(0.75, 1.22, Math.random()),
    dir,
    phase: Math.random() * 6.28,
    caughtBy: null,
    hazard: false,
  });
}

function spawnJellyHazard(laneIdx) {
  const [xMin, xMax] = playerLaneBounds(players[laneIdx]);
  const d = lerp(0.46, 0.88, Math.random());
  const dir = Math.random() < 0.5 ? -1 : 1;
  entities.push({
    lane: laneIdx,
    sp: { id: "jelly", name: "Sứa Điện Biển Sâu", val: 0, r: 20, spd: 44, wgt: 0, kind: "jelly", c1: "#f43f5e", c2: "#fda4af", glow: true },
    x: lerp(xMin + 30, xMax - 30, Math.random()),
    y: SKY_H + 24 + d * (SEA_SPAN - 40),
    depthNorm: d,
    vx: dir * 44,
    dir,
    phase: Math.random() * 6.28,
    caughtBy: null,
    hazard: true,
  });
}

function populateOcean() {
  entities = [];
  const lanes = laneMode === "solo" ? [0] : [0, 1];
  const sea = SEA_MAPS[seaMapKey];
  lanes.forEach(l => {
    const count = laneMode === "solo" ? 18 : 11;
    for (let k = 0; k < count; k++) spawnEntityForLane(l, k % 3 === 0);
    const hazCnt = Math.round(count * sea.hazardRate * 0.6);
    for (let h = 0; h < hazCnt; h++) spawnJellyHazard(l);
  });
}

function startMatch() {
  timeLeft = MATCH_SECONDS;
  gameState = "play";
  rewardParticles = [];
  players.forEach(p => {
    const [a, b] = playerLaneBounds(p);
    p.score = 0;
    p.catches = 0;
    p.deepCombo = 0;
    p.maxDepthReachedPct = 0;
    p.held = null;
    p.reeling = false;
    p.reelEmpty = false;
    p.waitReleaseAtTop = false;
    p.lastRewardText = "";
    p.stun = 0;
    p.hookX = p.boatX = (a + b) / 2;
    p.hookY = SKY_H + 16;
  });
  populateOcean();
}

populateOcean();

function pushToast(p, text, good = true) {
  p.toasts.push({ text, good, x: p.hookX, y: Math.max(SKY_H + 28, p.hookY - 18), ttl: 1.85 });
}

function spawnRewardBurst(x, y, color, big = false) {
  const n = big ? 24 : 14;
  for (let i = 0; i < n; i++) {
    const ang = -Math.PI * (0.12 + 0.76 * Math.random());
    const spd = (big ? 165 : 115) * (0.45 + Math.random() * 0.75);
    rewardParticles.push({
      x,
      y,
      vx: Math.cos(ang) * spd,
      vy: Math.sin(ang) * spd - 35,
      r: big ? 3 + Math.random() * 3.5 : 2.2 + Math.random() * 2.5,
      col: i % 2 === 0 ? "#fde047" : color,
      ttl: 0.75 + Math.random() * 0.4,
    });
  }
}

function tryGrabNearest(p, extraRadius = 26) {
  if (p.held || p.stun > 0) return false;
  let best = null, bestDist = 1e9;
  for (const ent of entities) {
    if ((laneMode === "dual" && ent.lane !== p.i) || ent.caughtBy !== null) continue;
    const d = Math.hypot(ent.x - p.hookX, ent.y - p.hookY);
    if (d <= ent.sp.r + extraRadius && d < bestDist) {
      best = ent;
      bestDist = d;
    }
  }
  if (!best) return false;
  if (best.hazard) {
    p.stun = 1.2;
    p.reeling = false;
    p.reelEmpty = false;
    best.vx = -best.vx;
    pushToast(p, "⚡ Chạm Sứa Điện! Tê cò 1.2s", false);
    return false;
  }
  p.held = best;
  best.caughtBy = p.i;
  p.reelEmpty = false;
  if (gameState !== "play") {
    const { hookX, hookY, boatX } = p;
    startMatch();
    Object.assign(p, { hookX, hookY, boatX }); // Vẫn phải kéo cá lên từ độ sâu đang câu
  }
  // Re-attach caught item cleanly if startMatch reset ocean
  if (!entities.includes(best)) {
    entities.push(best);
    p.held = best;
    best.caughtBy = p.i;
  }
  return true;
}

function collectHeldReward(p) {
  const item = p.held;
  if (!item) return;
  const sea = SEA_MAPS[seaMapKey];
  const isDeep = item.depthNorm >= 0.55;
  p.deepCombo = isDeep ? Math.min(4, p.deepCombo + 1) : 0;
  const mult = p.deepCombo >= 3 ? 2.0 : p.deepCombo === 2 ? 1.5 : p.deepCombo === 1 ? 1.2 : 1.0;
  const pts = Math.round(item.sp.val * mult);
  p.score += pts;
  p.catches += 1;
  const depthM = Math.round(item.depthNorm * sea.maxMeters);
  const comboTxt = mult > 1 ? ` · Combo Sâu x${mult}!` : "";
  p.lastRewardText = `+$${pts} ${item.sp.name}`;
  pushToast(p, `💰 NHẬN THƯỞNG +$${pts} · ${item.sp.name} (${depthM}m)${comboTxt}`, true);
  spawnRewardBurst(p.boatX, SKY_H - 6, p.color, pts >= 500);
  const idx = entities.indexOf(item);
  if (idx >= 0) entities.splice(idx, 1);
  p.held = null;
  p.reeling = false;
  p.reelEmpty = false;
  // If user is still holding the gripper closed, park at boat until they release to cast again!
  if (p.closed && gripMode !== "manual_lift") {
    p.waitReleaseAtTop = true;
  }
}

/* ---------------- Keyboard Fallback ---------------- */
const KEY_MAP = [
  { KeyA: "l", KeyD: "r", KeyW: "u", KeyS: "d", KeyF: "grip" },
  { ArrowLeft: "l", ArrowRight: "r", ArrowUp: "u", ArrowDown: "d", Enter: "grip" },
];

let viaTab = false; // Đang đi bằng phím Tab tới một nút/danh sách: để trình duyệt xử lý phím cho điều khiển đó
window.addEventListener("pointerdown", () => { viaTab = false; }, true);

window.addEventListener("keydown", e => {
  if (e.key === "Tab") viaTab = true;
  if (viaTab && document.activeElement?.matches("a, button, select")) return;
  if (e.code === "Space" && document.activeElement?.tagName !== "SELECT") {
    if (gameState !== "play") {
      e.preventDefault();
      startMatch();
      return;
    }
  }
  KEY_MAP.forEach((map, idx) => {
    const k = map[e.code];
    if (k) {
      e.preventDefault();
      players[idx].kbd[k] = 1;
    }
  });
});

window.addEventListener("blur", () => {
  players.forEach(p => { p.kbd = { l: 0, r: 0, u: 0, d: 0, grip: 0 }; });
});

window.addEventListener("keyup", e => {
  KEY_MAP.forEach((map, idx) => {
    const k = map[e.code];
    if (k) players[idx].kbd[k] = 0;
  });
});

/* ---------------- Physics & Catch Loop ---------------- */
function stepSimulation(dt, now) {
  const sea = SEA_MAPS[seaMapKey];

  // Bubbles rise continuously
  for (const b of bubbles) {
    b.y -= b.spd * dt;
    b.wobble += dt * 2.2;
    if (b.y < SKY_H + 4) {
      b.y = SEA_BOTTOM - 4;
      b.x = Math.random() * W;
    }
  }

  // Swim entities even in ready screen for a living aquarium!
  for (const ent of entities) {
    if (ent.caughtBy !== null) continue;
    ent.phase += dt * (2.5 + ent.sp.spd * 0.04);
    ent.x += ent.vx * dt;
    const [xMin, xMax] = playerLaneBounds(players[ent.lane]);
    if (ent.x < xMin + 22) { ent.x = xMin + 22; ent.vx = Math.abs(ent.vx); ent.dir = 1; }
    if (ent.x > xMax - 22) { ent.x = xMax - 22; ent.vx = -Math.abs(ent.vx); ent.dir = -1; }
  }

  // Replenish ecosystem during play
  if (gameState === "play") {
    timeLeft -= dt;
    if (timeLeft <= 0) {
      timeLeft = 0;
      gameState = "end";
    }
    spawnClock -= dt;
    if (spawnClock <= 0) {
      spawnClock = 0.85;
      const lanes = laneMode === "solo" ? [0] : [0, 1];
      const cap = laneMode === "solo" ? 19 : 12;
      lanes.forEach(l => {
        const free = entities.filter(e => e.lane === l && !e.hazard);
        if (free.length < cap) spawnEntityForLane(l, Math.random() < 0.42);
      });
    }
  }

  // Update reward celebration particles
  for (const pt of rewardParticles) {
    pt.x += pt.vx * dt;
    pt.y += pt.vy * dt;
    pt.vy += 320 * dt;
    pt.ttl -= dt;
  }
  rewardParticles = rewardParticles.filter(pt => pt.ttl > 0);

  for (const p of activePlayers()) {
    updatePlayerChannels(p, now);
    const [xMin, xMax] = playerLaneBounds(p);

    if (p.ch.live) {
      p.targetX = lerp(xMin + 18, xMax - 18, p.ch.pan);
      p.targetY = SKY_H + 10 + p.ch.depth * (SEA_SPAN - 20);
      // Hysteresis on claw trigger (close >= 48%, open <= 32%)
      const trigClosed = p.closed ? p.ch.grip > 0.32 : p.ch.grip > 0.48;
      p.closed = trigClosed || Boolean(p.kbd.grip) || p.uiReelPulse;
    } else {
      p.targetX = clamp(p.targetX + (p.kbd.r - p.kbd.l) * 340 * dt, xMin + 18, xMax - 18);
      p.targetY = clamp(p.targetY + (p.kbd.d - p.kbd.u) * 290 * dt, SKY_H + 10, SEA_BOTTOM - 10);
      p.closed = Boolean(p.kbd.grip) || p.uiReelPulse;
      p.ch.depth = clamp((p.targetY - SKY_H - 10) / (SEA_SPAN - 20), 0, 1);
      p.ch.grip = p.closed ? 1 : 0;
    }
    p.uiReelPulse = false;

    if (p.stun > 0) p.stun = Math.max(0, p.stun - dt);
    if (p.sonarPulse > 0) p.sonarPulse = Math.max(0, p.sonarPulse - dt * 1.1);

    // Clear top dock lock as soon as user releases the gripper trigger
    if (!p.closed && p.waitReleaseAtTop) {
      p.waitReleaseAtTop = false;
    }

    const justClosed = p.closed && !p.prevClosed;
    p.prevClosed = p.closed;

    // ---- GRIPPER BUTTON = GRAB & REEL-IN WINCH TO COLLECT REWARD ----
    if (p.stun <= 0) {
      if (gripMode === "auto_reel") {
        if (justClosed) {
          if (!p.held) {
            const grabbed = tryGrabNearest(p, 28);
            // Engage motorized winch immediately whether it snagged a treasure OR reels up to sweep!
            if (grabbed || p.hookY > SKY_H + 42) {
              p.reeling = true;
              p.reelEmpty = !grabbed;
            }
          } else {
            p.reeling = true;
          }
        }
        // If reeling up empty-handed: snag any fish along the path while squeezed, or stop reeling if user releases trigger!
        if (p.reeling && p.reelEmpty) {
          if (p.closed) {
            tryGrabNearest(p, 24);
          } else {
            p.reeling = false;
            p.reelEmpty = false;
          }
        }
      } else if (gripMode === "hold_reel") {
        // Squeezing grabs fish & reels up while held; releasing pauses the winch!
        if (p.closed) {
          if (!p.held) tryGrabNearest(p, 28);
          if (p.held || p.hookY > SKY_H + 42) {
            p.reeling = true;
            p.reelEmpty = !p.held;
          }
        } else {
          p.reeling = false;
          p.reelEmpty = false;
        }
      } else if (gripMode === "two_tap") {
        // 1st squeeze = latch fish; 2nd squeeze = reel in to collect reward!
        if (justClosed) {
          if (!p.held) {
            tryGrabNearest(p, 28);
          } else {
            p.reeling = true;
            p.reelEmpty = false;
          }
        }
      } else {
        // "manual_lift": classic arm lift to surface
        if (justClosed && !p.held) tryGrabNearest(p, 28);
      }
    }

    // Horizontal boat & hook tracking (can still steer Left/Right while reeling to dodge Jellyfish!)
    const dragFactor = p.held ? Math.max(5.0, 14.0 - p.held.sp.wgt * 6.0 * sea.dragWeight) : 15.0;
    const alphaX = 1 - Math.exp(-dt * dragFactor);
    p.boatX = lerp(p.boatX, p.targetX, 1 - Math.exp(-dt * 11));
    p.hookX = lerp(p.hookX, p.targetX, alphaX);

    // Vertical hook motion: Winch Reel-In vs Docked at Boat vs Arm Depth Tracking
    if (p.reeling && p.stun <= 0) {
      const weightSlowdown = p.held ? (1 - p.held.sp.wgt * 0.42 * sea.dragWeight) : 1.05;
      // Holding gripper closed during auto_reel boosts winch speed (Turbo x1.55)!
      const turbo = (p.closed && gripMode === "auto_reel" && p.held) ? 1.55 : 1.0;
      const reelSpeed = Math.max(185, 430 * weightSlowdown) * turbo;
      p.hookY = Math.max(SKY_H + 18, p.hookY - reelSpeed * dt);
      p.reelPhase += dt * 16 * turbo;
      // If user also lifts their physical arm faster than the winch, follow whichever is higher!
      if (p.ch.live && p.targetY < p.hookY) p.hookY = lerp(p.hookY, p.targetY, alphaX);

      // Reached boat deck!
      if (p.hookY <= SKY_H + 34) {
        if (p.held) {
          collectHeldReward(p);
        } else {
          p.reeling = false;
          p.reelEmpty = false;
          if (p.closed) p.waitReleaseAtTop = true;
        }
      }
    } else if (p.waitReleaseAtTop) {
      p.hookY = lerp(p.hookY, SKY_H + 20, 1 - Math.exp(-dt * 14));
      if (!p.ch.live) p.targetY = SKY_H + 20;
    } else {
      p.hookY = lerp(p.hookY, p.targetY, alphaX);
    }

    const curDepthPct = Math.round(clamp((p.hookY - SKY_H - 10) / (SEA_SPAN - 20), 0, 1) * 100);
    if (gameState === "play") p.maxDepthReachedPct = Math.max(p.maxDepthReachedPct, curDepthPct);

    // Sonar magnet gently attracts nearby unhooked treasure
    if (p.sonarPulse > 0.15 && !p.held) {
      for (const ent of entities) {
        if (ent.lane !== p.i || ent.hazard || ent.caughtBy !== null) continue;
        const dx = p.hookX - ent.x, dy = p.hookY - ent.y;
        const dist = Math.hypot(dx, dy);
        if (dist < 130 && dist > 8) {
          ent.x += (dx / dist) * 95 * dt;
          ent.y += (dy / dist) * 95 * dt;
        }
      }
    }

    // Carrying item to water surface
    if (p.held) {
      p.held.x = p.hookX;
      p.held.y = p.hookY + p.held.sp.r * 0.72;

      // Check jellyfish collision while reeling up
      for (const haz of entities) {
        if (!haz.hazard || (laneMode === "dual" && haz.lane !== p.i)) continue;
        if (Math.hypot(haz.x - p.hookX, haz.y - p.hookY) < haz.sp.r + 15) {
          pushToast(p, `⚡ Sứa điện làm rơi ${p.held.sp.name}!`, false);
          const hIdx = entities.indexOf(p.held);
          if (hIdx >= 0) entities.splice(hIdx, 1);
          p.held = null;
          p.reeling = false;
          p.reelEmpty = false;
          p.stun = 1.1;
          p.deepCombo = 0;
          break;
        }
      }

      // Also cash in reward if lifted to surface manually!
      if (p.held && p.hookY <= SKY_H + 34) {
        collectHeldReward(p);
      }
    }

    for (const t of p.toasts) {
      t.ttl -= dt;
      t.y -= 24 * dt;
    }
    p.toasts = p.toasts.filter(t => t.ttl > 0);
  }
}

/* ---------------- Procedural Vector Artwork Renderer ---------------- */
function drawMarineEntity(ent) {
  const { sp, x, y, dir, phase } = ent;
  const r = sp.r;
  const wag = Math.sin(phase) * 0.22;

  ctx.save();
  ctx.translate(x, y + Math.sin(phase * 0.5) * 2.5);

  if (sp.glow) {
    const glow = ctx.createRadialGradient(0, 0, r * 0.2, 0, 0, r * 1.9);
    glow.addColorStop(0, sp.c2 + "66");
    glow.addColorStop(1, "transparent");
    ctx.fillStyle = glow;
    ctx.beginPath();
    ctx.arc(0, 0, r * 1.9, 0, Math.PI * 2);
    ctx.fill();
  }

  if (sp.kind === "chest") {
    // Treasure chest
    ctx.fillStyle = "#451a03";
    ctx.strokeStyle = sp.c1;
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    ctx.roundRect(-r, -r * 0.68, r * 2, r * 1.36, 5);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = sp.c1;
    ctx.fillRect(-r, -2, r * 2, 4);
    ctx.fillStyle = sp.c2;
    ctx.beginPath();
    ctx.arc(0, 0, 5, 0, Math.PI * 2);
    ctx.fill();
  } else if (sp.kind === "gem") {
    ctx.fillStyle = sp.c1;
    ctx.strokeStyle = sp.c2;
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(0, -r);
    ctx.lineTo(r * 0.9, -r * 0.2);
    ctx.lineTo(0, r);
    ctx.lineTo(-r * 0.9, -r * 0.2);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
  } else if (sp.kind === "pearl") {
    // Open clam shell + glowing pearl
    ctx.fillStyle = "#4c1d95";
    ctx.beginPath();
    ctx.ellipse(0, 5, r, r * 0.55, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = sp.c2;
    ctx.beginPath();
    ctx.arc(0, -1, r * 0.48, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = "#ffffff";
    ctx.beginPath();
    ctx.arc(-3, -4, r * 0.16, 0, Math.PI * 2);
    ctx.fill();
  } else if (sp.kind === "star") {
    ctx.rotate(wag * 0.5);
    ctx.fillStyle = sp.c1;
    ctx.strokeStyle = sp.c2;
    ctx.lineWidth = 1.8;
    ctx.beginPath();
    for (let k = 0; k < 10; k++) {
      const ang = (k * Math.PI) / 5 - Math.PI / 2;
      const rad = k % 2 === 0 ? r : r * 0.45;
      ctx.lineTo(Math.cos(ang) * rad, Math.sin(ang) * rad);
    }
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
  } else if (sp.kind === "jelly") {
    ctx.fillStyle = "rgba(244, 63, 94, 0.78)";
    ctx.strokeStyle = "#fda4af";
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.arc(0, -2, r * 0.85, Math.PI, 0);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
    for (let t = -2; t <= 2; t++) {
      ctx.beginPath();
      ctx.moveTo(t * 5, -2);
      ctx.quadraticCurveTo(t * 5 + Math.sin(phase + t) * 5, r * 0.5, t * 4, r);
      ctx.stroke();
    }
  } else if (sp.kind === "squid") {
    ctx.scale(dir, 1);
    ctx.fillStyle = sp.c1;
    ctx.beginPath();
    ctx.ellipse(2, 0, r * 0.85, r * 0.48, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = sp.c2;
    ctx.lineWidth = 2.2;
    for (let t = -1; t <= 1; t++) {
      ctx.beginPath();
      ctx.moveTo(-r * 0.7, t * 4);
      ctx.lineTo(-r * 1.3, t * 6 + Math.sin(phase + t) * 4);
      ctx.stroke();
    }
    ctx.fillStyle = "#fff";
    ctx.beginPath();
    ctx.arc(r * 0.35, -3, 3.2, 0, Math.PI * 2);
    ctx.fill();
  } else {
    // Directional swimming fish (fish, clown, sword, shark, angler)
    ctx.scale(dir, 1);
    // Animated tail fin
    ctx.fillStyle = sp.c2;
    ctx.beginPath();
    ctx.moveTo(-r * 0.75, 0);
    ctx.lineTo(-r * 1.32, -r * 0.55 + wag * r);
    ctx.lineTo(-r * 1.32, r * 0.55 + wag * r);
    ctx.closePath();
    ctx.fill();

    // Dorsal / shark fin
    if (sp.kind === "shark") {
      ctx.fillStyle = sp.c1;
      ctx.beginPath();
      ctx.moveTo(-4, -r * 0.45);
      ctx.lineTo(-r * 0.45, -r * 1.05);
      ctx.lineTo(r * 0.25, -r * 0.45);
      ctx.closePath();
      ctx.fill();
    }

    // Main body
    ctx.fillStyle = sp.c1;
    ctx.beginPath();
    ctx.ellipse(0, 0, r * 0.92, r * (sp.kind === "sword" ? 0.42 : 0.56), 0, 0, Math.PI * 2);
    ctx.fill();

    // Clownfish white stripes
    if (sp.kind === "clown") {
      ctx.fillStyle = "#ffffff";
      ctx.fillRect(-3, -r * 0.5, 5, r);
      ctx.fillRect(r * 0.3, -r * 0.4, 4, r * 0.8);
    }

    // Swordfish bill
    if (sp.kind === "sword") {
      ctx.strokeStyle = sp.c2;
      ctx.lineWidth = 2.6;
      ctx.beginPath();
      ctx.moveTo(r * 0.88, -1);
      ctx.lineTo(r * 1.65, -1);
      ctx.stroke();
    }

    // Bioluminescent anglerfish lantern!
    if (sp.kind === "angler") {
      ctx.strokeStyle = "#e9d5ff";
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(r * 0.3, -r * 0.48);
      ctx.quadraticCurveTo(r * 0.95, -r * 1.05, r * 1.15, -r * 0.35);
      ctx.stroke();
      ctx.fillStyle = "#fde047";
      ctx.beginPath();
      ctx.arc(r * 1.15, -r * 0.35, 4.5, 0, Math.PI * 2);
      ctx.fill();
    }

    // Eye
    ctx.fillStyle = "#ffffff";
    ctx.beginPath();
    ctx.arc(r * 0.48, -r * 0.14, 3.6, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = "#0f172a";
    ctx.beginPath();
    ctx.arc(r * 0.53, -r * 0.14, 1.8, 0, Math.PI * 2);
    ctx.fill();
  }

  // Price tag pill under valuable deep items
  if (sp.val >= 90 && ent.caughtBy === null) {
    ctx.fillStyle = "rgba(4, 17, 34, 0.78)";
    ctx.beginPath();
    ctx.roundRect(-22, r * 0.68, 44, 15, 4);
    ctx.fill();
    ctx.font = "700 10.5px 'Cascadia Mono', Consolas, monospace";
    ctx.fillStyle = sp.val >= 700 ? "#fde047" : "#bae6fd";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText("$" + sp.val, 0, r * 0.68 + 7.5);
  }

  ctx.restore();
}

function drawRoboticClawAndBoat(p, now) {
  const sea = SEA_MAPS[seaMapKey];
  // 1. Research Vessel / Mini Crane Boat at SKY_H
  const bx = p.boatX;
  const bob = Math.sin(now * 0.003 + p.i * 2) * 2.2;
  const by = SKY_H - 4 + bob;

  ctx.save();
  // Crane boom arm mimicking SO-101 silhouette!
  ctx.strokeStyle = p.color;
  ctx.lineWidth = 5;
  ctx.lineCap = "round";
  ctx.beginPath();
  ctx.moveTo(bx - 14, by - 10);
  ctx.lineTo(bx - 2, by - 32);
  ctx.lineTo(bx + 14, by - 24);
  ctx.stroke();

  // Spinning winch drum on crane tip when reeling!
  ctx.fillStyle = p.reeling ? "#fde047" : "#1e293b";
  ctx.strokeStyle = p.color;
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.arc(bx + 14, by - 24, p.reeling ? 6.5 : 4.5, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();
  if (p.reeling) {
    ctx.strokeStyle = "#1f1600";
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(bx + 14 - Math.cos(p.reelPhase) * 5, by - 24 - Math.sin(p.reelPhase) * 5);
    ctx.lineTo(bx + 14 + Math.cos(p.reelPhase) * 5, by - 24 + Math.sin(p.reelPhase) * 5);
    ctx.stroke();
  }

  // Boat hull
  ctx.fillStyle = "#0f2940";
  ctx.strokeStyle = p.color;
  ctx.lineWidth = 2.5;
  ctx.beginPath();
  ctx.moveTo(bx - 36, by - 8);
  ctx.lineTo(bx + 36, by - 8);
  ctx.lineTo(bx + 26, by + 7);
  ctx.lineTo(bx - 26, by + 7);
  ctx.closePath();
  ctx.fill();
  ctx.stroke();

  // Cabin label
  ctx.fillStyle = p.color;
  ctx.font = "800 11px 'Segoe UI', sans-serif";
  ctx.textAlign = "center";
  ctx.fillText(p.short, bx, by + 1);
  ctx.restore();

  // 2. Braided Steel Winch Cable (+ animated upward energy pulses while reeling!)
  ctx.save();
  ctx.strokeStyle = p.reeling ? "#fde047" : (p.held ? "#34d399" : p.color);
  ctx.lineWidth = p.reeling ? 3.0 : (p.held ? 2.5 : 1.9);
  ctx.beginPath();
  ctx.moveTo(bx + 14, by - 24);
  ctx.lineTo(p.hookX, p.hookY - 12);
  ctx.stroke();

  if (p.reeling) {
    const cx0 = bx + 14, cy0 = by - 24;
    const cx1 = p.hookX, cy1 = p.hookY - 12;
    const segLen = Math.hypot(cx1 - cx0, cy1 - cy0);
    const steps = Math.max(2, Math.floor(segLen / 46));
    ctx.fillStyle = "#fef08a";
    for (let k = 0; k < steps; k++) {
      // Moves upward from hook (t=1) toward boat (t=0)
      const u = 1 - (((k / steps) + (now * 0.0022)) % 1);
      const px = lerp(cx0, cx1, u);
      const py = lerp(cy0, cy1, u);
      ctx.beginPath();
      ctx.arc(px, py, 3.2, 0, Math.PI * 2);
      ctx.fill();
    }
  }

  // 3. Sonar Target Lock Ring around nearest catchable fish
  let lockTarget = null, bestD = 1e9;
  if (!p.held && p.stun <= 0) {
    for (const ent of entities) {
      if ((laneMode === "dual" && ent.lane !== p.i) || ent.caughtBy !== null || ent.hazard) continue;
      const d = Math.hypot(ent.x - p.hookX, ent.y - p.hookY);
      if (d <= ent.sp.r + 26 && d < bestD) { lockTarget = ent; bestD = d; }
    }
  }
  if (lockTarget) {
    ctx.strokeStyle = "#fde047";
    ctx.lineWidth = 2.2;
    ctx.setLineDash([5, 4]);
    ctx.beginPath();
    ctx.arc(lockTarget.x, lockTarget.y, lockTarget.sp.r + 10, 0, Math.PI * 2);
    ctx.stroke();
    ctx.setLineDash([]);
  }

  // Bonus wrist-roll Sonar wave
  if (p.sonarPulse > 0.05) {
    ctx.strokeStyle = `rgba(56, 189, 248, ${p.sonarPulse * 0.7})`;
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    ctx.arc(p.hookX, p.hookY, (1 - p.sonarPulse) * 125 + 14, 0, Math.PI * 2);
    ctx.stroke();
  }

  // 4. Articulated SO-101 Robotic Gripper Claw!
  const gripOpenAngle = lerp(0.58, 0.06, clamp(p.ch.grip, 0, 1));
  ctx.translate(p.hookX, p.hookY);
  ctx.fillStyle = p.stun > 0 ? "#fb7185" : "#1e293b";
  ctx.strokeStyle = p.stun > 0 ? "#ffe4e6" : p.color;
  ctx.lineWidth = 2.4;
  ctx.beginPath();
  ctx.arc(0, -8, 6, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();

  // Left & Right articulated jaws proportional to live ID 6 trigger!
  [-1, 1].forEach(side => {
    ctx.save();
    ctx.rotate(side * gripOpenAngle);
    ctx.strokeStyle = p.closed ? "#fde047" : "#f8fafc";
    ctx.lineWidth = 3.2;
    ctx.lineCap = "round";
    ctx.beginPath();
    ctx.moveTo(side * 3, -4);
    ctx.lineTo(side * 12, 7);
    ctx.lineTo(side * 5, 16);
    ctx.stroke();
    ctx.restore();
  });

  // Depth & Winch Status pill right next to the claw
  const curD = clamp((p.hookY - SKY_H - 10) / (SEA_SPAN - 20), 0, 1);
  const meters = Math.round(curD * sea.maxMeters);
  const statusTag = p.reeling
    ? (p.closed && p.held && gripMode === "auto_reel" ? "⚡ TỜI NHANH" : "⏫ THU CẦN")
    : p.waitReleaseAtTop
      ? "NHẢ KẸP ↓"
      : `${meters}m`;
  const pillW = p.reeling || p.waitReleaseAtTop ? 82 : 54;
  ctx.fillStyle = p.reeling ? "rgba(66, 32, 6, 0.92)" : "rgba(6, 20, 35, 0.82)";
  ctx.beginPath();
  ctx.roundRect(16, -12, pillW, 18, 5);
  ctx.fill();
  ctx.font = "700 10.5px 'Cascadia Mono', Consolas, monospace";
  ctx.fillStyle = p.reeling ? "#fde047" : p.accent;
  ctx.textAlign = "center";
  ctx.fillText(statusTag, 16 + pillW / 2, 1);
  ctx.restore();

  // 5. Precision Vertical Handle Threshold Gauge on outer edge of screen!
  const gx = p.i === 0 ? 26 : W - 26;
  const gTop = SKY_H + 10;
  const gH = SEA_SPAN - 20;
  ctx.save();
  ctx.fillStyle = "rgba(5, 16, 28, 0.82)";
  ctx.strokeStyle = "#285a7d";
  ctx.lineWidth = 1.2;
  ctx.beginPath();
  ctx.roundRect(gx - 11, gTop, 22, gH, 6);
  ctx.fill();
  ctx.stroke();

  // If physical mode caps max reachable depth < 100%, shade unreachable bottom!
  if (p.ch.maxReachPct < 100) {
    const capY = gTop + (p.ch.maxReachPct / 100) * gH;
    ctx.fillStyle = "rgba(251, 113, 133, 0.24)";
    ctx.fillRect(gx - 10, capY, 20, gTop + gH - capY);
  }

  // Active depth fill
  const fillH = curD * gH;
  ctx.fillStyle = p.color;
  ctx.beginPath();
  ctx.roundRect(gx - 8, gTop, 16, Math.max(4, fillH), 4);
  ctx.fill();

  // Zone threshold ticks (25%, 55%, 80%, 100% MAX)
  [0.25, 0.55, 0.80].forEach(th => {
    const ty = gTop + th * gH;
    ctx.strokeStyle = "#ffffff88";
    ctx.beginPath();
    ctx.moveTo(gx - 11, ty);
    ctx.lineTo(gx + 11, ty);
    ctx.stroke();
  });

  ctx.font = "700 10px 'Cascadia Mono', Consolas, monospace";
  ctx.fillStyle = "#ffffff";
  ctx.textAlign = "center";
  ctx.fillText(`${Math.round(curD * 100)}%`, gx, clamp(gTop + fillH + 12, gTop + 12, gTop + gH - 6));
  ctx.fillStyle = "#fde047";
  ctx.fillText("MAX", gx, gTop + gH + 13);
  ctx.restore();
}

function renderScene(now) {
  const sea = SEA_MAPS[seaMapKey];

  // 1. Sky & Horizon
  const skyGrad = ctx.createLinearGradient(0, 0, 0, SKY_H);
  skyGrad.addColorStop(0, "#081b2e");
  skyGrad.addColorStop(1, "#153d5c");
  ctx.fillStyle = skyGrad;
  ctx.fillRect(0, 0, W, SKY_H);

  // 2. 4-Zone Bathymetric Ocean Cross-Section
  ZONES.forEach(z => {
    const y0 = SKY_H + z.from * SEA_SPAN;
    const h = (z.to - z.from) * SEA_SPAN;
    const zg = ctx.createLinearGradient(0, y0, 0, y0 + h);
    zg.addColorStop(0, z.topCol);
    zg.addColorStop(1, z.botCol);
    ctx.fillStyle = zg;
    ctx.fillRect(0, y0, W, h + 1);

    if (z.from > 0) {
      ctx.strokeStyle = "rgba(186, 230, 253, 0.18)";
      ctx.setLineDash([7, 7]);
      ctx.beginPath();
      ctx.moveTo(52, y0);
      ctx.lineTo(W - 52, y0);
      ctx.stroke();
      ctx.setLineDash([]);
    }
    const mFrom = Math.round(z.from * sea.maxMeters);
    const mTo = Math.round(z.to * sea.maxMeters);
    ctx.font = "600 11.5px 'Segoe UI', sans-serif";
    ctx.fillStyle = "rgba(224, 242, 254, 0.56)";
    ctx.textAlign = "center";
    ctx.fillText(`${z.name} (${mFrom}–${mTo}m · Ngưỡng biên ${Math.round(z.from * 100)}–${Math.round(z.to * 100)}% · Giá trị ${z.mult})`, W / 2, y0 + 16);
  });

  // Sunlight rays piercing top zone
  ctx.save();
  ctx.globalAlpha = 0.07;
  ctx.fillStyle = "#e0f2fe";
  for (let i = 0; i < 5; i++) {
    const rx = 180 + i * 240 + Math.sin(now * 0.0007 + i) * 25;
    ctx.beginPath();
    ctx.moveTo(rx - 28, SKY_H);
    ctx.lineTo(rx + 28, SKY_H);
    ctx.lineTo(rx + 110, SKY_H + 220);
    ctx.lineTo(rx - 60, SKY_H + 220);
    ctx.closePath();
    ctx.fill();
  }
  ctx.restore();

  // Seabed ridge
  ctx.fillStyle = "#061423";
  ctx.fillRect(0, SEA_BOTTOM, W, H - SEA_BOTTOM);

  // Center lane divider in 2-arm mode
  if (laneMode === "dual") {
    ctx.strokeStyle = "rgba(255, 255, 255, 0.16)";
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.moveTo(W / 2, SKY_H);
    ctx.lineTo(W / 2, SEA_BOTTOM);
    ctx.stroke();
  }

  // Rising bubbles
  ctx.fillStyle = "rgba(186, 230, 253, 0.28)";
  for (const b of bubbles) {
    ctx.beginPath();
    ctx.arc(b.x + Math.sin(b.wobble) * 4, b.y, b.r, 0, Math.PI * 2);
    ctx.fill();
  }

  // Animated waves at SKY_H
  ctx.strokeStyle = "rgba(186, 230, 253, 0.72)";
  ctx.lineWidth = 2.4;
  ctx.beginPath();
  for (let x = 0; x <= W; x += 18) {
    const wy = SKY_H + Math.sin(x * 0.025 + now * 0.0035) * 3.2;
    if (x === 0) ctx.moveTo(x, wy); else ctx.lineTo(x, wy);
  }
  ctx.stroke();

  // Marine entities
  for (const ent of entities) drawMarineEntity(ent);

  // Boats, hooks, and threshold gauges
  for (const p of activePlayers()) drawRoboticClawAndBoat(p, now);

  // Golden reward burst particles at boat deck
  for (const pt of rewardParticles) {
    ctx.save();
    ctx.globalAlpha = clamp(pt.ttl, 0, 1);
    ctx.fillStyle = pt.col;
    ctx.beginPath();
    ctx.arc(pt.x, pt.y, pt.r, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }

  // Floating catch toasts
  for (const p of activePlayers()) {
    for (const t of p.toasts) {
      ctx.save();
      ctx.globalAlpha = clamp(t.ttl, 0, 1);
      ctx.font = "800 15px 'Segoe UI', sans-serif";
      ctx.textAlign = "center";
      const tw = ctx.measureText(t.text).width + 22;
      ctx.fillStyle = "rgba(5, 18, 32, 0.88)";
      ctx.strokeStyle = t.good ? "#34d399" : "#fb7185";
      ctx.lineWidth = 1.6;
      ctx.beginPath();
      ctx.roundRect(clamp(t.x - tw / 2, 12, W - tw - 12), t.y - 14, tw, 28, 8);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = t.good ? "#a7f3d0" : "#fecdd3";
      ctx.fillText(t.text, clamp(t.x, 12 + tw / 2, W - 12 - tw / 2), t.y + 5);
      ctx.restore();
    }
  }

  // Top Scoreboard Overlay inside Sky band
  drawScoreboard(now);

  // End-of-match summary banner
  if (gameState === "end") {
    ctx.save();
    ctx.fillStyle = "rgba(3, 12, 22, 0.78)";
    ctx.fillRect(W / 2 - 310, H / 2 - 92, 620, 184);
    ctx.strokeStyle = "#facc15";
    ctx.lineWidth = 2.2;
    ctx.strokeRect(W / 2 - 310, H / 2 - 92, 620, 184);
    ctx.textAlign = "center";
    ctx.fillStyle = "#fde047";
    ctx.font = "800 30px 'Segoe UI', sans-serif";
    const [p0, p1] = players;
    const headline = laneMode === "solo"
      ? `KẾT THÚC CHUYẾN ĐI BIỂN · $${p0.score}`
      : p0.score === p1.score
        ? `HÒA NHAU · $${p0.score} – $${p1.score}`
        : p0.score > p1.score
          ? `TÀU XANH CHIẾN THẮNG! ($${p0.score} vs $${p1.score})`
          : `TÀU CAM CHIẾN THẮNG! ($${p1.score} vs $${p0.score})`;
    ctx.fillText(headline, W / 2, H / 2 - 38);
    ctx.fillStyle = "#e2e8f0";
    ctx.font = "600 15px 'Segoe UI', sans-serif";
    ctx.fillText(
      `Xanh: ${p0.catches} vật phẩm (Sâu nhất ${p0.maxDepthReachedPct}% biên)` +
      (laneMode === "dual" ? `   |   Cam: ${p1.catches} vật phẩm (Sâu nhất ${p1.maxDepthReachedPct}% biên)` : ""),
      W / 2, H / 2 + 6
    );
    ctx.fillStyle = "#93c5fd";
    ctx.fillText("Nhấn phím Space hoặc nút '▶ Ra khơi' ở góc trên để chơi ván mới · Bóp cò gắp cá để bắt đầu ngay!", W / 2, H / 2 + 48);
    ctx.restore();
  }
}

function drawScoreboard() {
  const p0 = players[0], p1 = players[1];
  // Left Blue Score
  ctx.save();
  ctx.fillStyle = "rgba(6, 20, 34, 0.82)";
  ctx.beginPath();
  ctx.roundRect(14, 10, 320, 56, 10);
  ctx.fill();
  ctx.fillStyle = p0.color;
  ctx.font = "800 22px 'Segoe UI', sans-serif";
  ctx.textAlign = "left";
  ctx.fillText(`TÀU XANH  $${p0.score}`, 26, 35);
  ctx.font = "600 12px 'Segoe UI', sans-serif";
  ctx.fillStyle = "#9cc7dc";
  const p0Status = p0.ch.live
    ? `${p0.port} · Sâu ${Math.round(p0.ch.depth * 100)}% (Max biên ${p0.ch.maxCalDeg.toFixed(0)}°)`
    : "Bàn phím: WASD + F (hoặc chọn cổng COM bên dưới)";
  ctx.fillText(p0Status, 26, 54);

  // Center Timer
  ctx.fillStyle = "rgba(6, 20, 34, 0.86)";
  ctx.beginPath();
  ctx.roundRect(W / 2 - 110, 10, 220, 56, 10);
  ctx.fill();
  ctx.textAlign = "center";
  ctx.font = "800 27px 'Cascadia Mono', Consolas, monospace";
  ctx.fillStyle = timeLeft <= 10 && gameState === "play" ? "#fb7185" : "#fde047";
  const left = Math.ceil(timeLeft);
  const mins = Math.floor(left / 60);
  const secs = String(left % 60).padStart(2, "0");
  ctx.fillText(gameState === "ready" ? "SẴN SÀNG" : `${mins}:${secs}`, W / 2, 37);
  ctx.font = "600 11.5px 'Segoe UI', sans-serif";
  ctx.fillStyle = "#cbd5e1";
  ctx.fillText(`${SEA_MAPS[seaMapKey].label} · Đáy ${SEA_MAPS[seaMapKey].maxMeters}m`, W / 2, 55);

  // Right Orange Score
  if (laneMode === "dual") {
    ctx.fillStyle = "rgba(6, 20, 34, 0.82)";
    ctx.beginPath();
    ctx.roundRect(W - 334, 10, 320, 56, 10);
    ctx.fill();
    ctx.fillStyle = p1.color;
    ctx.font = "800 22px 'Segoe UI', sans-serif";
    ctx.textAlign = "right";
    ctx.fillText(`$${p1.score}  TÀU CAM`, W - 26, 35);
    ctx.font = "600 12px 'Segoe UI', sans-serif";
    ctx.fillStyle = "#9cc7dc";
    const p1Status = p1.ch.live
      ? `${p1.port} · Sâu ${Math.round(p1.ch.depth * 100)}% (Max biên ${p1.ch.maxCalDeg.toFixed(0)}°)`
      : "Bàn phím: Mũi tên + Enter (hoặc chọn cổng COM)";
    ctx.fillText(p1Status, W - 26, 54);
  }
  ctx.restore();
}

/* ---------------- Threshold Calibration Deck UI ---------------- */
function formatPortOption(name) {
  const info = hwPorts.find(a => a.device === name);
  if (!info) return name;
  const roleTxt = info.detected_role === "leader"
    ? `Leader 5V (${info.voltage_v}V)`
    : info.detected_role === "follower"
      ? `Follower 12V (${info.voltage_v}V)`
      : info.voltage_v ? `${info.voltage_v}V` : "";
  return roleTxt ? `${name} · ${roleTxt}` : name;
}

function deckBadge(p) {
  const online = p.ch.live;
  const cls = p.sweepJob ? "live" : (online && p.cal.calibrated ? "ok" : "");
  const txt = laneMode === "solo" && p.i === 1
    ? "Đang tắt (Chế độ 1 tay)"
    : p.sweepJob
      ? "Đang quét ngưỡng…"
      : online
        ? (p.cal.calibrated ? `Đã chốt Max Deep ${(p.cal.maxDeepDelta * TICKS_TO_DEG).toFixed(1)}°` : `${p.port} đang truyền 50Hz`)
        : (p.port ? `${p.port} chờ tín hiệu` : "Chế độ Bàn phím");
  return [`badge ${cls}`, txt];
}

function renderDeck() {
  const deck = $("#calibDeck");
  if (deck.hidden) return;
  const sea = SEA_MAPS[seaMapKey];

  deck.innerHTML = players.map(p => {
    const disabledLane = laneMode === "solo" && p.i === 1;
    const online = p.ch.live;
    const maxDeg = (p.cal.maxDeepDelta * TICKS_TO_DEG).toFixed(1);
    const [badgeCls, badgeTxt] = deckBadge(p);

    let bannerHtml = "";
    if (p.sweepJob) {
      const msg = p.sweepJob.phase === "surface"
        ? "Bước 1/2 (1.8s): Giữ yên tay cầm ở vị trí MẶT NƯỚC (0m) và thả mở cò kẹp…"
        : "Bước 2/2 (5s): Đẩy tay cầm xuống MAX BIÊN DEEP hết mức bạn muốn, xoay đế Trái-Phải và bóp hết Cò Kẹp!";
      bannerHtml = `<div class="cal-banner active"><strong>Đang đo tự động:</strong> ${esc(msg)}</div>`;
    } else if (online && scaleMode === "physical" && p.ch.maxReachPct < 100) {
      bannerHtml = `<div class="cal-banner">Biên sâu hiện tại (<b>${maxDeg}°</b>) chạm tới <b>${p.ch.maxReachPct}%</b> độ sâu ${esc(sea.label)} (yêu cầu ${sea.reqDeg}° để chạm đáy ${sea.maxMeters}m). Đẩy sâu hơn rồi bấm <b>2. Chốt Max Biên Deep</b> hoặc chuyển sang chế độ <i>Theo 100% Max Biên Deep</i>.</div>`;
    }

    const z25 = Math.round(p.cal.maxDeepDelta * 0.25);
    const z55 = Math.round(p.cal.maxDeepDelta * 0.55);
    const z80 = Math.round(p.cal.maxDeepDelta * 0.80);

    return `
      <article class="arm-card p${p.i}" style="${disabledLane ? "opacity:0.5" : ""}">
        <div class="card-top">
          <div class="card-title" style="color:${p.color}">
            <span>${esc(p.name)}</span>
            <span class="${badgeCls}" data-live-badge="${p.i}">${esc(badgeTxt)}</span>
          </div>
          <div class="config-row">
            <button type="button" class="inv-chip ${p.cal.invDepth ? "on" : ""}" data-act="inv" data-i="${p.i}" data-field="invDepth">⇄ Đảo Sâu</button>
            <button type="button" class="inv-chip ${p.cal.invPan ? "on" : ""}" data-act="inv" data-i="${p.i}" data-field="invPan">⇄ Đảo Ngang</button>
            <button type="button" class="inv-chip ${p.cal.invGrip ? "on" : ""}" data-act="inv" data-i="${p.i}" data-field="invGrip">⇄ Đảo Cò</button>
          </div>
        </div>

        <div class="config-row">
          <select data-act="port" data-i="${p.i}" aria-label="Chọn cổng COM cho ${esc(p.short)}">
            <option value="">Bàn phím (${p.i === 0 ? "WASD + F" : "Mũi tên + Enter"})</option>
            ${portNames.map(n => `<option value="${esc(n)}" ${n === p.port ? "selected" : ""}>${esc(formatPortOption(n))}</option>`).join("")}
          </select>
          <select data-act="axis" data-i="${p.i}" aria-label="Khớp đo biên độ sâu">
            ${DEPTH_AXIS_OPTIONS.map(o => `<option value="${o.key}" ${o.key === p.depthAxis ? "selected" : ""}>${esc(o.label)}</option>`).join("")}
          </select>
          <button type="button" class="btn-act" data-act="rescan">Quét USB</button>
        </div>

        <div class="btn-row">
          <button type="button" class="btn-gold" style="padding:5px 11px;font-size:12px;" data-act="oneTouchZero" data-i="${p.i}" ${online ? "" : "disabled"}>⚡ Đặt Gốc 1 Chạm</button>
          <button type="button" class="btn-act accent" data-act="lockSurf" data-i="${p.i}" ${online ? "" : "disabled"}>1. Chốt Mặt Nước</button>
          <button type="button" class="btn-act accent" data-act="lockDeep" data-i="${p.i}" ${online ? "" : "disabled"}>2. Chốt Max Deep</button>
          <button type="button" class="btn-act warn" data-act="autoSweep" data-i="${p.i}" ${online ? "" : "disabled"}>Đo 6s</button>
          <button type="button" class="btn-act" data-act="reelNow" data-i="${p.i}">⏫ Kẹp &amp; Thu cần</button>
        </div>

        ${bannerHtml}

        <div class="meters-grid">
          <div class="m-row">
            <span class="m-label">Biên độ sâu</span>
            <div class="m-track">
              <div class="m-fill" data-mfill="depth-${p.i}" style="width:${Math.round(p.ch.depth * 100)}%;background:${p.color};"></div>
              <span class="m-zone-tick" style="left:25%" title="Rạn San Hô 25%"></span>
              <span class="m-zone-tick" style="left:55%" title="Biển Thẳm 55%"></span>
              <span class="m-zone-tick" style="left:80%" title="Vực Mariana 80%"></span>
            </div>
            <span class="m-val" data-mval="depth-${p.i}">${Math.round(p.ch.depth * 100)}% (${Math.round(p.ch.depth * sea.maxMeters)}m)</span>
          </div>
          <div class="m-row">
            <span class="m-label">Xoay ngang (ID1)</span>
            <div class="m-track">
              <div class="m-fill" data-mfill="pan-${p.i}" style="width:${Math.round(p.ch.pan * 100)}%;background:#38bdf8;"></div>
            </div>
            <span class="m-val" data-mval="pan-${p.i}">${Math.round(p.ch.pan * 100)}%</span>
          </div>
          <div class="m-row">
            <span class="m-label">Nút kẹp &amp; Tời (ID6)</span>
            <div class="m-track">
              <div class="m-fill" data-mfill="grip-${p.i}" style="width:${Math.round(p.ch.grip * 100)}%;background:#facc15;"></div>
              <span class="m-zone-tick" style="left:48%" title="Ngưỡng kẹp & thu cần 48%"></span>
            </div>
            <span class="m-val" data-mval="grip-${p.i}">${p.reeling ? "⏫ THU CẦN" : (p.closed ? "ĐANG KẸP" : "THẢ CÂU")} (${Math.round(p.ch.grip * 100)}%)</span>
          </div>
        </div>

        <div class="threshold-summary">
          <span>Max Biên Deep: <b>${p.cal.maxDeepDelta} tick (${maxDeg}°)</b></span>
          <span>Ngưỡng tầng: San hô ${z25}t · Biển thẳm ${z55}t · Mariana ${z80}t</span>
        </div>
      </article>`;
  }).join("");
}

// Fast 20 Hz DOM meter updater (never recreates <select> elements so dropdowns never close mid-click!)
function updateLiveMetersOnly() {
  if ($("#calibDeck").hidden) return;
  const sea = SEA_MAPS[seaMapKey];
  players.forEach(p => {
    const df = $(`[data-mfill="depth-${p.i}"]`);
    const dv = $(`[data-mval="depth-${p.i}"]`);
    const pf = $(`[data-mfill="pan-${p.i}"]`);
    const pv = $(`[data-mval="pan-${p.i}"]`);
    const gf = $(`[data-mfill="grip-${p.i}"]`);
    const gv = $(`[data-mval="grip-${p.i}"]`);
    if (!df) return;
    const dPct = Math.round(p.ch.depth * 100);
    df.style.width = `${dPct}%`;
    dv.textContent = `${dPct}% (${Math.round(p.ch.depth * sea.maxMeters)}m · ${(p.ch.rawDepthDeg || 0).toFixed(0)}°)`;
    pf.style.width = `${Math.round(p.ch.pan * 100)}%`;
    pv.textContent = `${Math.round(p.ch.pan * 100)}%`;
    gf.style.width = `${Math.round(p.ch.grip * 100)}%`;
    gv.textContent = `${p.reeling ? "⏫ THU CẦN" : (p.closed ? "ĐANG KẸP" : "THẢ CÂU")} (${Math.round(p.ch.grip * 100)}%)`;

    // Buttons & badge follow the live signal both ways (first SSE packet arrives / signal lost)
    ["oneTouchZero", "lockSurf", "lockDeep", "autoSweep"].forEach(act => {
      $(`[data-act="${act}"][data-i="${p.i}"]`).disabled = !p.ch.live;
    });
    const badge = $(`[data-live-badge="${p.i}"]`);
    const [cls, txt] = deckBadge(p);
    if (badge.className !== cls) badge.className = cls;
    if (badge.textContent !== txt) badge.textContent = txt;
  });
  updateMode();
}

/* ---------------- UI Event Wiring ---------------- */
$("#startBtn").addEventListener("click", () => {
  startMatch();
  $("#startBtn").blur(); // Giữ focus thì phím Space giữa ván sẽ bấm lại nút và xóa điểm
});
$("#toggleCalPanelBtn").addEventListener("click", () => {
  const deck = $("#calibDeck");
  deck.hidden = !deck.hidden;
  $("#toggleCalPanelBtn").setAttribute("aria-expanded", String(!deck.hidden));
  if (!deck.hidden) renderDeck();
});

$("#seaMapSelect").addEventListener("change", e => {
  seaMapKey = e.target.value;
  store.set("seaMap", seaMapKey);
  populateOcean();
  renderDeck();
});
$("#scaleModeSelect").addEventListener("change", e => {
  scaleMode = e.target.value;
  store.set("scaleMode", scaleMode);
  renderDeck();
});
$("#gripModeSelect").addEventListener("change", e => {
  gripMode = e.target.value;
  store.set("gripMode", gripMode);
});
$("#laneModeSelect").addEventListener("change", e => {
  laneMode = e.target.value;
  store.set("laneMode", laneMode);
  populateOcean();
  renderDeck();
});

$("#calibDeck").addEventListener("change", e => {
  const t = e.target;
  const p = players[Number(t.dataset.i)];
  if (!p) return;
  if (t.dataset.act === "port") {
    connectPort(p, t.value);
  } else if (t.dataset.act === "axis") {
    p.depthAxis = t.value;
    store.set(`depthAxis.${p.i}`, t.value);
    renderDeck();
  }
});

$("#calibDeck").addEventListener("click", e => {
  const b = e.target.closest("button[data-act]");
  if (!b || b.disabled) return;
  const act = b.dataset.act;
  if (act === "rescan") { discoverPorts(); return; }
  const p = players[Number(b.dataset.i)];
  if (!p) return;
  if (act === "oneTouchZero") {
    if (!p.raw) return;
    p.cal = {
      ...defaultCalibration(),
      surfaceTicks: p.raw.slice(),
      panCenter: p.raw[0],
      panHalfSpan: 460,
      maxDeepDelta: 480,
      deepDir: 1,
      gripOpenTick: p.raw[5],
      gripCloseDelta: 210,
      gripCalibrated: false, // auto-bidirectional trigger!
      calibrated: true,
    };
    savePortCal(p);
    pushToast(p, "⚡ Đã đặt Gốc 1 Chạm (Mặt nước 0m + Tự nhận cò 2 chiều)!", true);
    renderDeck();
  }
  else if (act === "lockSurf") lockSurfacePose(p);
  else if (act === "lockDeep") lockMaxDeepPose(p);
  else if (act === "lockGrip") lockGripClosed(p);
  else if (act === "autoSweep") startGuidedSweep(p);
  else if (act === "reelNow") {
    p.uiReelPulse = true;
    if (!p.held) tryGrabNearest(p, 32);
    p.reeling = true;
    p.reelEmpty = !p.held;
  }
  else if (act === "inv") {
    const f = b.dataset.field;
    p.cal[f] = !p.cal[f];
    savePortCal(p);
    renderDeck();
  }
});

/* ---------------- Main 60 FPS Loop ---------------- */
let prevNow = performance.now();
let meterTick = 0;
function frame(now) {
  const dt = Math.min(0.05, Math.max(0.001, (now - prevNow) / 1000));
  prevNow = now;
  if (!gameVisible()) { // Studio đang mở tab khác: dừng ván thay vì chạy ngầm
    requestAnimationFrame(frame);
    return;
  }
  stepSimulation(dt, now);
  renderScene(now);
  if (++meterTick % 3 === 0) updateLiveMetersOnly();
  requestAnimationFrame(frame);
}

renderDeck();
requestAnimationFrame(frame);
