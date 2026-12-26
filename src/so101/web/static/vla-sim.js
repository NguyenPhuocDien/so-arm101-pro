// Tay SO-101 ảo cho Mô phỏng VLA. Hệ tọa độ: x ra trước, y sang trái, z lên; mặt bàn z = 0; đơn vị ngoài là mm.
// Chỉ vẽ và tính trong trình duyệt, không gửi gì tới server.
import * as THREE from "three";
import { loadArm } from "./arm3d-mesh.js";

const PANEL = 480;
const STEP_MS = 300; // thời gian hoạt cảnh của một bước
const TCP_LOCAL = new THREE.Vector3(0.004, 0, -0.085);
const JOINTS = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex"];
const HOME_DEG = [0, -25, 20, 70];
export const CUBES_MM = Object.freeze({ red: [250, 90, 15], blue: [180, -110, 15] });
const COLORS = { red: 0xd3101b, blue: 0x1f63e0 };
const rad = THREE.MathUtils.degToRad;

/* Hai góc nhìn vuông góc: từ trên xuống (trái) và từ bên phải tay (phải). Cả hai phủ 420 x 420 mm. */
function view(position, up, focus) {
  const camera = new THREE.OrthographicCamera(-0.21, 0.21, 0.21, -0.21, 0.01, 5);
  camera.position.set(...position);
  camera.up.set(...up);
  camera.lookAt(...focus);
  return camera;
}

export async function createVlaSim(canvas) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
  const gl = renderer.getContext(), pixel = new Uint8Array(4);
  renderer.setPixelRatio(1);
  renderer.setSize(PANEL * 2, PANEL, false);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0xdfe3e8);
  scene.add(new THREE.HemisphereLight(0xffffff, 0x8a8478, 2.2));
  const sun = new THREE.DirectionalLight(0xffffff, 1.4);
  sun.position.set(-0.4, -0.6, 1);
  scene.add(sun);

  const table = new THREE.Mesh(new THREE.PlaneGeometry(0.8, 0.8), new THREE.MeshStandardMaterial({ color: 0xb9c0c8, roughness: 0.9 }));
  table.position.set(0.2, 0, -0.001);
  scene.add(table);
  const grid = new THREE.GridHelper(0.8, 16, 0x7c8591, 0x97a0ab); // ô 50 mm
  grid.rotation.x = Math.PI / 2;
  grid.position.set(0.2, 0, 0);
  scene.add(grid);

  for (const [color, mm] of Object.entries(CUBES_MM)) {
    const cube = new THREE.Mesh(new THREE.BoxGeometry(0.03, 0.03, 0.03), new THREE.MeshStandardMaterial({ color: COLORS[color], roughness: 0.4 }));
    cube.position.fromArray(mm).multiplyScalar(0.001);
    scene.add(cube);
  }

  const model = await loadArm({ file: "so101_new_calib.urdf", shell: 0xecebe6, accent: 0x50ccff, label: "Tay ảo", x: 0, y: 0, heading: 0 });
  model.name.visible = false;
  model.group.position.set(0, 0, model.floor);
  scene.add(model.group);

  const marker = new THREE.Mesh(new THREE.SphereGeometry(0.007, 20, 14), new THREE.MeshBasicMaterial({ color: 0xffd400, depthTest: false }));
  marker.renderOrder = 5;
  scene.add(marker);

  const cameras = [
    view([0.2, 0, 1.2], [1, 0, 0], [0.2, 0, 0]),
    view([0.18, -1.2, 0.15], [0, 0, 1], [0.18, 0, 0.15]),
  ];

  const joints = JOINTS.map(name => model.joints.get(name));
  const bounds = joints.map(j => [j.min, j.max]);
  const gripper = model.joints.get("gripper");
  gripper.revolute.quaternion.setFromAxisAngle(gripper.axis, gripper.min + (gripper.max - gripper.min) * 0.6);
  let angles = HOME_DEG.map(rad);

  function pose(q) {
    q.forEach((angle, i) => joints[i].revolute.quaternion.setFromAxisAngle(joints[i].axis, angle));
    model.group.updateMatrixWorld(true);
    return TCP_LOCAL.clone().applyMatrix4(model.gripper.matrixWorld);
  }

  // Phần dư: sai lệch vị trí, cộng một ít ưu tiên cho mũi kẹp chúc xuống
  function residual(q, goal) {
    const tip = pose(q);
    const down = model.gripper.getWorldPosition(new THREE.Vector3()).sub(tip).normalize().z;
    return [goal.x - tip.x, goal.y - tip.y, goal.z - tip.z, 0.006 * (down - 1)];
  }

  /* Động học ngược bằng bình phương tối thiểu có giảm chấn, bắt đầu từ tư thế hiện tại */
  function solve(goal, from) {
    let q = from.slice();
    for (let round = 0; round < 80; round++) {
      const r = residual(q, goal);
      if (Math.hypot(r[0], r[1], r[2]) < 0.0005) break;
      const J = q.map((_, i) => {
        const nudged = q.slice();
        nudged[i] += 1e-4;
        return residual(nudged, goal).map((v, k) => (r[k] - v) / 1e-4);
      });
      // (JᵀJ + λI) Δ = Jᵀr, giải bằng khử Gauss
      const A = J.map((a, i) => [...J.map((b, k) => a.reduce((s, v, n) => s + v * b[n], 0) + (i === k ? 2e-4 : 0)), a.reduce((s, v, n) => s + v * r[n], 0)]);
      for (let c = 0; c < 4; c++) for (let row = 0; row < 4; row++) {
        if (row === c) continue;
        const f = A[row][c] / A[c][c];
        for (let k = c; k < 5; k++) A[row][k] -= f * A[c][k];
      }
      q = q.map((v, i) => THREE.MathUtils.clamp(v + THREE.MathUtils.clamp(A[i][4] / A[i][i], -0.2, 0.2), ...bounds[i]));
    }
    return { q, miss: pose(q).distanceTo(goal) };
  }

  const tcpMm = () => pose(angles).toArray().map(v => v * 1000);

  function render() {
    marker.position.copy(pose(angles));
    renderer.setScissorTest(true);
    cameras.forEach((camera, i) => {
      renderer.setViewport(i * PANEL, 0, PANEL, PANEL);
      renderer.setScissor(i * PANEL, 0, PANEL, PANEL);
      renderer.render(scene, camera);
    });
  }

  render();
  return {
    render,
    tcpMm,
    targetMm: color => CUBES_MM[color]?.slice() ?? null,
    distanceMm: color => Math.hypot(...tcpMm().map((v, i) => v - CUBES_MM[color][i])),
    /** Ảnh chụp đúng cảnh đang hiển thị: vẽ rồi đọc canvas trong cùng một nhịp. */
    observe() {
      render();
      return { image: canvas.toDataURL("image/jpeg", 0.85), tcp_mm: tcpMm().map(v => Math.round(v * 10) / 10) };
    },
    /** Đưa đầu kẹp tới đích (mm) theo từng khung hình; dừng ngay khi cancelled() đúng. */
    async moveTo(targetMm, cancelled = () => false) {
      const start = pose(angles).clone();
      const goal = new THREE.Vector3().fromArray(targetMm).multiplyScalar(0.001);
      const end = solve(goal, angles);
      if (end.miss > 0.008) {
        pose(angles);
        throw new Error(`Đích (${targetMm.map(Math.round).join(", ")}) mm nằm ngoài tầm với của tay.`);
      }
      // Tính theo thời gian thực: máy yếu vẽ ít khung hơn chứ không chạy lâu hơn
      const began = performance.now();
      for (let t = 0; t < 1;) {
        await new Promise(done => setTimeout(done, 16));
        if (cancelled()) return false;
        t = Math.min(1, (performance.now() - began) / STEP_MS);
        // Đi thẳng theo đầu kẹp; khung cuối dùng đúng nghiệm đã kiểm tra
        angles = t === 1 ? end.q : solve(start.clone().lerp(goal, t), angles).q;
        render();
        gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, pixel); // chờ vẽ xong, để máy không có GPU không bị dồn khung
      }
      return true;
    },
    reset() {
      angles = HOME_DEG.map(rad);
      render();
    },
  };
}
