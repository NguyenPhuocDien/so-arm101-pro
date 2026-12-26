"use strict";

const arm3dRad = degrees => degrees * Math.PI / 180;
const arm3dAdd = (a, b) => a.map((value, i) => value + b[i]);
const arm3dScale = (v, factor) => v.map(value => value * factor);
const arm3dDot = (a, b) => a.reduce((sum, value, i) => sum + value * b[i], 0);
const arm3dClamp = (number, lo, hi) => Math.max(lo, Math.min(hi, number));
const arm3dAxes = [[1, 0, 0], [0, 1, 0], [0, 0, 1]];

function arm3dRotate(frame, axis, degrees) {
  const result = frame.slice();
  const a = (axis + 1) % 3;
  const b = (axis + 2) % 3;
  const c = Math.cos(arm3dRad(degrees));
  const s = Math.sin(arm3dRad(degrees));
  result[a] = arm3dAdd(arm3dScale(frame[a], c), arm3dScale(frame[b], s));
  result[b] = arm3dAdd(arm3dScale(frame[b], c), arm3dScale(frame[a], -s));
  return result;
}

function arm3dChain(position, offset) {
  const [, shoulder, elbow, wrist, , grip] = position;
  // Theo URDF: pan dương quay sang phải, roll dương quay ngược quanh hướng kẹp
  const pan = -position[0];
  const roll = -position[4];
  const base = [offset, 0.16, 0];
  const yaw = arm3dRotate(arm3dAxes, 1, pan);
  const shoulderPivot = arm3dAdd(base, [0, 0.33, 0]);
  const upper = arm3dRotate(yaw, 2, 90 - shoulder);
  const elbowPivot = arm3dAdd(shoulderPivot, arm3dScale(upper[0], 1.12));
  const lower = arm3dRotate(upper, 2, -90 - elbow);
  const wristPivot = arm3dAdd(elbowPivot, arm3dScale(lower[0], 1.0));
  const wristFrame = arm3dRotate(lower, 2, -wrist);
  const rollPivot = arm3dAdd(wristPivot, arm3dScale(wristFrame[0], 0.24));
  const flange = arm3dRotate(wristFrame, 0, roll);
  const jawPivot = arm3dAdd(rollPivot, arm3dScale(flange[0], 0.22));

  return {
    joints: [
      { point: base, axis: yaw[1] },
      { point: shoulderPivot, axis: yaw[2] },
      { point: elbowPivot, axis: upper[2] },
      { point: wristPivot, axis: lower[2] },
      { point: rollPivot, axis: wristFrame[0] },
      { point: jawPivot, axis: flange[1] },
    ],
    links: [
      { point: shoulderPivot, frame: upper, length: 1.12, width: 0.19 },
      { point: elbowPivot, frame: lower, length: 1, width: 0.16 },
      { point: wristPivot, frame: wristFrame, length: 0.24, width: 0.19 },
      { point: rollPivot, frame: flange, length: 0.22, width: 0.26 },
      ...[-1, 1].map(side => ({
        point: arm3dAdd(jawPivot, arm3dScale(flange[2], side * 0.085)),
        frame: arm3dRotate(flange, 1, -side * grip * 0.28), length: 0.30, width: 0.065,
      })),
    ],
  };
}

const SP041_ENDPOINT_POSE = [110.0, -100.0, 96.83, -95.0, 162.79, 100.0];

function createArm3dView(canvas, controls, joints) {
  const ctx = canvas.getContext("2d");
  const colors = {
    follower: { link: [177, 213, 235], motor: [54, 142, 182], accent: "#6cd7ff", name: "Follower" },
    leader: { link: [197, 145, 84], motor: [120, 76, 43], accent: "#ffc170", name: "Leader" },
  };
  const facesForBox = [[0, 3, 2, 1], [4, 5, 6, 7], [0, 4, 7, 3], [1, 2, 6, 5], [0, 1, 5, 4], [3, 7, 6, 2]];
  const boxNormals = [[2, -1], [2, 1], [0, -1], [0, 1], [1, -1], [1, 1]];
  const vertexSigns = [[-1, -1, -1], [1, -1, -1], [1, 1, -1], [-1, 1, -1], [-1, -1, 1], [1, -1, 1], [1, 1, 1], [-1, 1, 1]];
  const lamp = [0.38, 0.82, 0.42];
  let selected = 1;
  let angles = {};
  let displayed = {};
  let reference = {};
  let latestState = null;
  let detailedScene = null;
  let previewSync = false;
  let roleFocus = "follower";
  let yaw = 4;
  let elevation = 26;
  let zoom = 1;
  let drag = null;
  let frame = null;
  let lastTime = null;
  const detail = document.getElementById("arm3dDetail");
  import("./arm3d-mesh.js").then(module => module.createDetailedScene(canvas.parentElement)).then(scene => {
    detailedScene = scene;
    detail.textContent = "Mô hình CAD SO‑101";
    queueDraw();
  }).catch(error => {
    detail.textContent = "Đang dùng mô hình đơn giản";
    detail.title = error.message;
  });

  const chips = joints.map((joint, index) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "arm-3d-joint";
    const label = document.createElement("strong");
    label.textContent = `${joint.idx} ${joint.label}`;
    const values = document.createElement("span");
    values.className = "arm-3d-values";
    button.append(label, values);
    button.addEventListener("click", () => {
      selected = index;
      refreshChips();
      queueDraw();
    });
    controls.joints.append(button);
    return { button, values };
  });

  function refreshChips() {
    chips.forEach(({ button, values }, i) => {
      button.setAttribute("aria-pressed", String(i === selected));
      const value = entry => {
        if (!entry) return "—";
        const isGrip = i === 5 && entry.percent;
        return `${entry.values[i].toFixed(1)}${isGrip ? "%" : "°"}`;
      };
      const follower = value(angles.follower);
      const leader = value(angles.leader);
      values.textContent = controls.role.value === "both" ? `${follower} / ${leader}` : value(angles[controls.role.value]);
      values.title = `Follower: ${follower} · Leader: ${leader}`;
    });
  }

  function queueDraw() {
    if (frame === null && canvas.clientWidth && canvas.clientHeight) frame = requestAnimationFrame(draw);
  }

  function draw(timestamp) {
    frame = null;
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    if (!width || !height) return;
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    if (canvas.width !== Math.round(width * ratio) || canvas.height !== Math.round(height * ratio)) {
      canvas.width = Math.round(width * ratio);
      canvas.height = Math.round(height * ratio);
    }
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);

    const step = 1 - Math.exp(-Math.max(0, timestamp - (lastTime ?? timestamp - 16)) / 95);
    lastTime = timestamp;
    let animating = false;
    for (const [role, data] of Object.entries(angles)) {
      if (!data.model) continue;
      const old = displayed[role] ?? data.model;
      displayed[role] = data.model.map((target, i) => {
        let delta = target - old[i];
        if (i === 0 || i === 4) delta = ((delta + 180) % 360 + 360) % 360 - 180;
        if (Math.abs(delta) < 0.1) return target;
        animating = true;
        return old[i] + delta * step;
      });
    }

    const activePorts = latestState?.observed_ports ?? {};
    const both = (!previewSync && latestState?.backend === "observe" && Object.keys(activePorts).length === 1)
      ? Object.keys(activePorts) : ["follower", "leader"];
    const roles = controls.role.value === "both" ? both : [controls.role.value];
    if (detailedScene) {
      const falling = detailedScene.render({ roles, poses: displayed, selected, width, height, yaw, elevation, zoom });
      if (animating || falling) queueDraw();
      return;
    }

    const spin = arm3dRad(yaw);
    const tilt = arm3dRad(elevation);
    const right = [Math.cos(spin), 0, -Math.sin(spin)];
    const up = [-Math.sin(spin) * Math.sin(tilt), Math.cos(tilt), -Math.cos(spin) * Math.sin(tilt)];
    const front = [Math.sin(spin) * Math.cos(tilt), Math.sin(tilt), Math.cos(spin) * Math.cos(tilt)];
    const scale = Math.min(width / (roles.length > 1 ? 7.9 : 5.6), height / 3.8) * zoom;
    const origin = roles.length > 1 ? [0.65, 0.9, 0] : [0.40, 0.9, 0];
    const project = point => {
      const shifted = arm3dAdd(point, arm3dScale(origin, -1));
      return [width / 2 + arm3dDot(shifted, right) * scale, height / 2 - arm3dDot(shifted, up) * scale];
    };
    function line(a, b, color, weight) {
      ctx.beginPath();
      ctx.moveTo(...project(a));
      ctx.lineTo(...project(b));
      ctx.lineWidth = weight;
      ctx.strokeStyle = color;
      ctx.stroke();
    }

    const gradient = ctx.createLinearGradient(0, 0, 0, height);
    gradient.addColorStop(0, "#182232");
    gradient.addColorStop(1, "#121821");
    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, width, height);
    for (let i = -10; i <= 10; i++) {
      const v = i * 0.5;
      const color = i % 2 === 0 ? "#3a4658" : "#2a3443";
      line([-5, 0, v], [5, 0, v], color, 1);
      line([v, 0, -5], [v, 0, 5], color, 1);
    }

    const faces = [];
    const labels = [];
    function box(center, basis, dimensions, color) {
      const vertices = vertexSigns.map(signs => basis.reduce((p, v, i) => (
        arm3dAdd(p, arm3dScale(v, signs[i] * dimensions[i] / 2))
      ), center));
      facesForBox.forEach((indices, i) => {
        const [axis, sign] = boxNormals[i];
        const normal = arm3dScale(basis[axis], sign);
        if (arm3dDot(front, normal) <= 0) return;
        const light = 0.62 + Math.max(0, arm3dDot(lamp, normal)) * 0.37;
        const points = indices.map(index => vertices[index]);
        const depth = points.reduce((sum, p) => sum + arm3dDot(front, p), 0) / points.length;
        faces.push({ points, depth, fill: `rgb(${color.map(n => Math.round(n * light)).join(",")})` });
      });
    }

    roles.forEach((role, index) => {
      const offset = roles.length > 1 ? (index ? 1.65 : -1.80) : 0;
      const color = colors[role];
      const basePoint = [offset, 0.09, 0];
      box(basePoint, arm3dAxes, [0.65, 0.18, 0.63], [72, 83, 99]);
      const model = displayed[role];
      labels.push({ role, basePoint, chain: model ? arm3dChain(model, offset) : null });
      if (!model) return;
      const chain = labels.at(-1).chain;
      const pedestal = arm3dAdd(basePoint, [0, 0.22, 0]);
      box(pedestal, arm3dRotate(arm3dAxes, 1, -model[0]), [0.34, 0.32, 0.34], color.motor);
      chain.links.forEach(link => {
        const center = arm3dAdd(link.point, arm3dScale(link.frame[0], link.length / 2));
        box(center, link.frame, [link.length, link.width, link.width], color.link);
      });
      chain.joints.slice(1, 5).forEach(({ point }, j) => {
        const basis = chain.links[j].frame;
        box(point, basis, [0.23, 0.24, 0.29], color.motor);
      });
    });

    faces.sort((a, b) => a.depth - b.depth).forEach(face => {
      const [head, ...tail] = face.points.map(project);
      ctx.beginPath();
      ctx.moveTo(...head);
      tail.forEach(p => ctx.lineTo(...p));
      ctx.closePath();
      ctx.fillStyle = face.fill;
      ctx.fill();
      ctx.lineWidth = 1;
      ctx.strokeStyle = "#1b2636";
      ctx.stroke();
    });

    labels.forEach(({ role, basePoint, chain }) => {
      const color = colors[role].accent;
      const [x, y] = project(arm3dAdd(basePoint, [0, 0, 0.53]));
      ctx.font = "600 13px system-ui";
      ctx.textAlign = "center";
      ctx.fillStyle = color;
      const portLabel = activePorts[role] ? ` · ${activePorts[role]}` : "";
      ctx.fillText(colors[role].name + portLabel + (chain ? "" : " · chưa có dữ liệu"), x, y + 16);
      if (!chain) return;
      chain.joints.forEach(({ point, axis }, i) => {
        const active = i === selected;
        const [px, py] = project(point);
        ctx.beginPath();
        ctx.arc(px, py, active ? 7 : 3, 0, Math.PI * 2);
        ctx.fillStyle = active ? "#fde68a" : color;
        ctx.fill();
        if (!active) return;
        const offset = arm3dScale(axis, 0.34);
        ctx.setLineDash([4, 3]);
        line(arm3dAdd(point, arm3dScale(offset, -1)), arm3dAdd(point, offset), "#fde68a", 2);
        ctx.setLineDash([]);
        const text = joints[i].idx;
        ctx.font = `700 ${roleFocus === role ? 13 : 11}px system-ui`;
        ctx.fillStyle = "#10151d";
        ctx.fillRect(px - 13, py - 27, 26, 17);
        ctx.fillStyle = "#fde68a";
        ctx.fillText(text, px, py - 14);
      });
    });
    if (animating) queueDraw();
  }

  function changeView(spin, tilt, factor = 1) {
    yaw += spin;
    elevation = arm3dClamp(elevation + tilt, -12, 82);
    zoom = arm3dClamp(zoom * factor, 0.58, 2.25);
    queueDraw();
  }

  canvas.addEventListener("pointerdown", event => {
    if (event.button !== 0) return;
    canvas.setPointerCapture(event.pointerId);
    drag = { id: event.pointerId, x: event.clientX, y: event.clientY };
  });
  canvas.addEventListener("pointermove", event => {
    if (drag?.id !== event.pointerId) return;
    changeView((event.clientX - drag.x) * 0.48, (event.clientY - drag.y) * 0.40);
    drag.x = event.clientX;
    drag.y = event.clientY;
  });
  canvas.addEventListener("lostpointercapture", () => { drag = null; });
  canvas.addEventListener("wheel", event => {
    event.preventDefault();
    changeView(0, 0, Math.exp(-event.deltaY * 0.001));
  }, { passive: false });
  canvas.addEventListener("keydown", event => {
    const moves = { ArrowLeft: [-8, 0], ArrowRight: [8, 0], ArrowUp: [0, 7], ArrowDown: [0, -7], "+": [0, 0, 1.12], "-": [0, 0, 0.89] };
    if (!Object.hasOwn(moves, event.key)) return;
    event.preventDefault();
    changeView(...moves[event.key]);
  });
  controls.reset.addEventListener("click", () => {
    yaw = 4;
    elevation = 26;
    zoom = 1;
    queueDraw();
  });
  controls.role.addEventListener("change", () => {
    refreshChips();
    queueDraw();
  });
  controls.zero.addEventListener("click", () => {
    reference = {};
    displayed = {};
    for (const arm of ["follower", "leader"]) {
      const port = latestState?.observed_ports?.[arm];
      const values = joints.map(joint => latestState?.arms[arm]?.[joint.key]?.position_deg);
      if (port && values.every(Number.isFinite)) reference[arm] = { port, values };
    }
    update(latestState, roleFocus);
  });
  new ResizeObserver(queueDraw).observe(canvas);
  refreshChips();

  function setSyncPreview(on) {
    previewSync = Boolean(on);
    if (controls.syncPreview) {
      controls.syncPreview.setAttribute("aria-pressed", String(previewSync));
      controls.syncPreview.textContent = previewSync ? "Thoát tư thế Sync" : "Xem tư thế Sync";
    }
    detail.textContent = previewSync
      ? "Mốc Sync SP041 · Đế +110° · Vai −100° · Khuỷu +96.8° · Cổ tay −95° · Xoay +162.8° · Kẹp +100°"
      : (detailedScene ? "Mô hình CAD SO‑101" : "Đang dùng mô hình đơn giản");
    if (latestState) update(latestState, roleFocus);
    else queueDraw();
  }

  if (controls.syncPreview) {
    controls.syncPreview.addEventListener("click", () => setSyncPreview(!previewSync));
  }

  function update(state, role) {
    if (!state) return;
    if (latestState?.backend !== state.backend) {
      reference = {};
      displayed = {};
    }
    latestState = state;
    roleFocus = role;
    angles = {};
    if (previewSync) {
      const refPose = state.sp041_reference || SP041_ENDPOINT_POSE;
      for (const arm of ["follower", "leader"]) {
        angles[arm] = {
          values: refPose,
          percent: false,
          model: [...refPose.slice(0, 5), 100],
        };
      }
      refreshChips();
      queueDraw();
      return;
    }
    const observing = state.backend === "observe";
    const ports = state.observed_ports ?? {};
    const anyUnsyncedObserve = observing && Object.keys(ports).some(r => !state.sp041_state?.[r]?.synced);
    controls.zero.hidden = !anyUnsyncedObserve;
    controls.zero.disabled = !Object.keys(ports).length;
    controls.observed.hidden = !observing;
    const observation = Object.entries(ports).map(([key, port]) => {
      const tag = state.sp041_state?.[key]?.synced ? " (SP041)" : "";
      return `${colors[key].name} ${port}${tag}`;
    }).join(" · ");
    const observationText = observation
      ? `${observation}`
      : "Đang dò tay qua USB";
    if (controls.observed.textContent !== observationText) controls.observed.textContent = observationText;
    for (const arm of ["follower", "leader"]) {
      const values = joints.map(joint => state.arms[arm]?.[joint.key]?.position_deg);
      if (values.some(value => !Number.isFinite(value))) {
        delete displayed[arm];
        if (!ports[arm]) delete reference[arm];
        continue;
      }
      const percent = state.backend === "lerobot";
      const gbArm = state.config.gripper_bounds?.[arm];
      const [lo, hi] = (gbArm && Number.isFinite(gbArm.closed_deg) && Number.isFinite(gbArm.open_deg))
        ? [gbArm.closed_deg, gbArm.open_deg]
        : state.config.joint_limits_deg.gripper;
      const isSp041 = Boolean(state.sp041_state?.[arm]?.synced);
      let model = values.slice(0, 5);
      // In URDF degrees [-10..100], -10 is closed (0%) and +100 is wide open (100%)
      let opening = percent ? values[5] : (100 * (values[5] - lo)) / (hi - lo);
      if (observing && !isSp041 && reference[arm] && reference[arm].port === ports[arm]) {
        const origin = reference[arm].values;
        const relative = (n, i) => ((n - origin[i] + 180) % 360 + 360) % 360 - 180;
        model = model.map(relative);
        opening = 50 + (100 * relative(values[5], 5)) / (hi - lo);
      }
      angles[arm] = { values, percent, model: [...model, arm3dClamp(opening, 0, 100)] };
    }
    refreshChips();
    queueDraw();
  }

  return {
    update, setSyncPreview, isSyncPreview: () => previewSync,
    lab: () => detailedScene,
    redraw: queueDraw,
  };
}
