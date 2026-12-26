import * as THREE from "three";
import { STLLoader } from "./vendor/three/STLLoader.js";
import { createLabWorld } from "./lab-world.js";

const root = "/static/so101/";
const jointNames = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll", "gripper"];
const arms = {
  follower: { file: "so101_new_calib.urdf", shell: 0xecebe6, accent: 0x50ccff, label: "Follower 12V", x: 0.19, y: -0.01, heading: 188 },
  leader: { file: "so101_leader_new_calib.urdf", shell: 0x1d1f24, accent: 0xf6bd68, label: "Leader 5V", x: 0.01, y: 0.19, heading: 180 },
};
const geometries = new Map();
const stl = new STLLoader();

const child = (element, name) => [...element.children].find(node => node.localName === name);
const vector = (value, defaults = [0, 0, 0]) => value ? value.trim().split(/\s+/).map(Number) : defaults;

function applyOrigin(object, element) {
  const origin = child(element, "origin");
  if (!origin) return;
  object.position.fromArray(vector(origin.getAttribute("xyz")));
  object.rotation.set(...vector(origin.getAttribute("rpy")), "ZYX");
}

async function fetchAsset(path) {
  const response = await fetch(root + path);
  if (!response.ok) throw new Error(`Không tải được ${path} (${response.status}).`);
  return response;
}

function geometryFor(path) {
  if (!geometries.has(path)) {
    geometries.set(path, (async () => {
      const response = await fetchAsset(path + ".gz");
      const data = response.body.pipeThrough(new DecompressionStream("gzip"));
      return stl.parse(await new Response(data).arrayBuffer());
    })());
  }
  return geometries.get(path);
}

function labelSprite(text, color) {
  const canvas = document.createElement("canvas");
  canvas.width = 320;
  canvas.height = 68;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#172233";
  ctx.strokeStyle = "#44546b";
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.roundRect(2, 2, 316, 64, 15);
  ctx.fill();
  ctx.stroke();
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.font = "600 32px system-ui";
  ctx.fillStyle = color;
  ctx.fillText(text, 160, 34);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: texture, depthTest: false, toneMapped: false }));
  sprite.scale.set(0.1, 0.021, 1);
  sprite.renderOrder = 3;
  return sprite;
}

function solid(geometry, color, roughness = 0.5, metalness = 0.05) {
  const mesh = new THREE.Mesh(geometry, color.isMaterial ? color : new THREE.MeshStandardMaterial({ color, roughness, metalness }));
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  return mesh;
}

/* Cặp dây servo đỏ/trắng chạy dọc từng khâu, từ khớp trước tới khớp sau */
function addWires(joints, links) {
  const names = { shoulder_link: "shoulder_lift", upper_arm_link: "elbow_flex", lower_arm_link: "wrist_flex", wrist_link: "wrist_roll" };
  for (const [linkName, jointName] of Object.entries(names)) {
    const end = joints.get(jointName).anchor.position;
    const side = new THREE.Vector3(0, 0, 1).cross(end);
    if (side.lengthSq() < 1e-6) side.set(1, 0, 0);
    side.normalize();
    [[0xc8202a, 0.022], [0xe9e9e9, 0.0255]].forEach(([color, offset]) => {
      const mid = end.clone().multiplyScalar(0.5).addScaledVector(side, offset * 1.5);
      mid.z += offset * 0.6;
      const curve = new THREE.CatmullRomCurve3([
        side.clone().multiplyScalar(offset * 0.4), mid, end.clone().addScaledVector(side, offset * 0.4),
      ]);
      links.get(linkName).add(solid(new THREE.TubeGeometry(curve, 24, 0.0013, 6), color, 0.4));
    });
  }
}

/* Camera cổ tay nhìn xuống hai ngón kẹp (URDF không có chi tiết này) */
function addWristCamera(link, shell, hardware) {
  const mount = solid(new THREE.BoxGeometry(0.03, 0.04, 0.008), shell);
  mount.position.set(0, 0.04, -0.012);
  const board = solid(new THREE.BoxGeometry(0.038, 0.008, 0.038), shell);
  board.position.set(0, 0.062, -0.02);
  const lens = solid(new THREE.CylinderGeometry(0.0095, 0.0095, 0.024, 24), hardware);
  lens.rotation.x = Math.PI / 2;
  lens.position.set(0, 0.062, -0.047);
  const glass = solid(new THREE.CylinderGeometry(0.0055, 0.0055, 0.003, 20), 0x2b4a7a, 0.08, 0.6);
  glass.rotation.x = Math.PI / 2;
  glass.position.set(0, 0.062, -0.0602);
  link.add(mount, board, lens, glass);
}

/* Kẹp bàn màu cam ở đế */
function addClamp(group, floor) {
  const body = solid(new THREE.BoxGeometry(0.028, 0.022, 0.012), 0xf28c18);
  body.position.set(0.048, -0.022, -floor + 0.006);
  const knob = solid(new THREE.CylinderGeometry(0.008, 0.008, 0.02, 20), 0xf28c18);
  knob.rotation.z = Math.PI / 2;
  knob.position.set(0.07, -0.022, -floor + 0.012);
  group.add(body, knob);
}

export async function loadArm(info) {
  const response = await fetchAsset(info.file);
  const robot = new DOMParser().parseFromString(await response.text(), "application/xml").documentElement;
  if (robot.localName !== "robot") throw new Error(`URDF không hợp lệ: ${info.file}.`);
  const links = new Map();
  const joints = new Map();
  const hardware = new THREE.MeshStandardMaterial({ color: 0x121317, roughness: 0.42, metalness: 0.20 });
  const shell = new THREE.MeshStandardMaterial({ color: info.shell, roughness: 0.46, metalness: 0.03 });

  await Promise.all([...robot.children].filter(element => element.localName === "link").map(async element => {
    const link = new THREE.Group();
    links.set(element.getAttribute("name"), link);
    await Promise.all([...element.children].filter(node => node.localName === "visual").map(async visual => {
      const mesh = child(child(visual, "geometry"), "mesh");
      if (!mesh) return;
      const material = child(visual, "material")?.getAttribute("name") === "sts3215" ? hardware : shell;
      const part = new THREE.Mesh(await geometryFor(mesh.getAttribute("filename")), material);
      part.scale.fromArray(vector(mesh.getAttribute("scale"), [1, 1, 1]));
      applyOrigin(part, visual);
      part.castShadow = true;
      part.receiveShadow = true;
      link.add(part);
    }));
  }));

  for (const element of [...robot.children].filter(node => node.localName === "joint")) {
    const anchor = new THREE.Group();
    const revolute = new THREE.Group();
    const axis = new THREE.Vector3().fromArray(vector(child(element, "axis")?.getAttribute("xyz"), [1, 0, 0])).normalize();
    const limit = child(element, "limit");
    applyOrigin(anchor, element);
    links.get(child(element, "parent").getAttribute("link")).add(anchor);
    anchor.add(revolute);
    revolute.add(links.get(child(element, "child").getAttribute("link")));
    joints.set(element.getAttribute("name"), {
      anchor, revolute, axis,
      min: Number(limit?.getAttribute("lower")), max: Number(limit?.getAttribute("upper")),
    });
  }

  addWires(joints, links);
  if (info.label.startsWith("Follower")) addWristCamera(links.get("gripper_link"), shell, hardware);

  const group = new THREE.Group();
  const baseRoot = links.get("base_link");
  // Match `stage.mjs` orientation (`root.rotation.z = Math.PI / 2`) so both arms face forward!
  baseRoot.rotation.z = Math.PI / 2;
  const robotRoot = new THREE.Group();
  robotRoot.rotation.z = THREE.MathUtils.degToRad(info.heading - 90);
  robotRoot.add(baseRoot);
  group.add(robotRoot);
  const name = labelSprite(info.label, `#${info.accent.toString(16)}`);
  name.position.set(0.085, 0.02, 0.012);
  group.add(name);

  const ring = new THREE.LineLoop(
    new THREE.BufferGeometry().setFromPoints(Array.from({ length: 48 }, (_, i) => {
      const angle = i * Math.PI / 24;
      return new THREE.Vector3(Math.cos(angle) * 0.037, Math.sin(angle) * 0.037, 0);
    })),
    new THREE.LineBasicMaterial({ color: info.accent, depthTest: false, transparent: true, opacity: 0.9 }),
  );
  const spoke = new THREE.Line(
    new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(0, 0, -0.055), new THREE.Vector3(0, 0, 0.055)]),
    new THREE.LineBasicMaterial({ color: info.accent, depthTest: false }),
  );
  const markers = new THREE.Group();
  markers.add(ring, spoke);
  markers.renderOrder = 2;
  group.updateMatrixWorld(true);
  const floor = -new THREE.Box3().setFromObject(links.get("base_link")).min.z;
  addClamp(group, floor);
  return { group, floor, joints, markers, name, x: info.x, y: info.y, gripper: links.get("gripper_link") };
}

export async function createDetailedScene(host) {
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
  renderer.domElement.className = "arm-3d-mesh";
  renderer.domElement.setAttribute("aria-hidden", "true");
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.6));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.24;
  renderer.shadowMap.enabled = true;
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0xc9ced4);
  const camera = new THREE.PerspectiveCamera(28, 1, 0.02, 12);
  camera.up.set(0, 0, 1);
  const world = createLabWorld(scene);

  scene.add(new THREE.HemisphereLight(0xf4f7ff, 0x777066, 1.35));
  const key = new THREE.DirectionalLight(0xfff3e0, 2.2);
  key.position.set(-0.8, -0.7, 1.3);
  key.castShadow = true;
  key.shadow.mapSize.set(1024, 1024);
  Object.assign(key.shadow.camera, { left: -0.77, right: 0.77, top: 0.68, bottom: -0.68, near: 0.15, far: 4 });
  key.shadow.normalBias = 0.0016;
  scene.add(key);
  const rim = new THREE.DirectionalLight(0x8ecbff, 0.8);
  rim.position.set(0.75, 0.6, 0.8);
  scene.add(rim);
  const fill = new THREE.DirectionalLight(0xc3d8f3, 0.87);
  fill.position.set(0.50, -0.85, 0.35);
  scene.add(fill);

  let models;
  try {
    models = Object.fromEntries(await Promise.all(Object.entries(arms).map(async ([role, info]) => [role, await loadArm(info)])));
  } catch (error) {
    renderer.dispose();
    throw error;
  }
  for (const model of Object.values(models)) scene.add(model.group, model.markers);
  host.prepend(renderer.domElement);
  let previousSize = "";
  const worldZ = new THREE.Vector3(0, 0, 1);
  const q = new THREE.Quaternion();
  const target = new THREE.Vector3();
  const currentAxis = new THREE.Vector3();

  /* Góc khớp (độ) để tâm kẹp follower tới điểm đích, mũi kẹp chúc xuống */
  function solve(point, limits) {
    const model = models.follower;
    const joints = jointNames.slice(0, 4).map(name => model.joints.get(name));
    const bounds = joints.map((joint, i) => {
      const [lo, hi] = limits?.[jointNames[i]] ?? [-180, 180];
      return [Math.max(lo, THREE.MathUtils.radToDeg(joint.min)), Math.min(hi, THREE.MathUtils.radToDeg(joint.max))];
    });
    const saved = joints.map(joint => joint.revolute.quaternion.clone());
    model.group.position.set(model.x, model.y, model.floor);
    const tcp = new THREE.Vector3(), origin = new THREE.Vector3();
    const goal = new THREE.Vector3(...point);
    const cost = angles => {
      angles.forEach((angle, i) => joints[i].revolute.quaternion.setFromAxisAngle(joints[i].axis, THREE.MathUtils.degToRad(angle)));
      model.group.updateMatrixWorld(true);
      tcp.copy(world.tcpLocal).applyMatrix4(model.gripper.matrixWorld);
      model.gripper.getWorldPosition(origin);
      const down = origin.sub(tcp).normalize().z; // 1 = mũi kẹp chỉ thẳng xuống
      return { total: tcp.distanceTo(goal) + 0.012 * (1 - down), miss: tcp.distanceTo(goal) };
    };
    let best = null;
    for (const start of [[0, -30, 30, 60], [0, 0, 0, 80], [0, 20, -20, 90], [0, -60, 70, 60]]) {
      const angles = start.map((v, i) => THREE.MathUtils.clamp(v, ...bounds[i]));
      let score = cost(angles).total;
      for (let step = 24; step > 0.2; step /= 2) {
        for (let moved = true, round = 0; moved && round < 30; round++) {
          moved = false;
          for (let i = 0; i < 4; i++) {
            for (const sign of [1, -1]) {
              const trial = angles.slice();
              trial[i] = THREE.MathUtils.clamp(trial[i] + sign * step, ...bounds[i]);
              const next = cost(trial).total;
              if (next < score - 1e-7) { angles[i] = trial[i]; score = next; moved = true; }
            }
          }
        }
      }
      if (!best || score < best.score) best = { score, angles, miss: cost(angles).miss };
    }
    joints.forEach((joint, i) => joint.revolute.quaternion.copy(saved[i]));
    return best.miss < 0.012 ? best.angles.map(v => Math.round(v * 10) / 10) : null;
  }

  return {
    world,
    solve,
    render({ roles, poses, selected, width, height, yaw, elevation, zoom }) {
      const size = `${width}x${height}`;
      if (size !== previousSize) {
        renderer.setSize(width, height, false);
        previousSize = size;
      }
      const two = roles.length > 1;
      camera.aspect = width / height;
      camera.updateProjectionMatrix();
      const fit = Math.max(two ? 0.5 : 0.53, (two ? 0.68 : 0.62) / camera.aspect);
      const distance = fit / (2 * Math.tan(THREE.MathUtils.degToRad(camera.fov / 2))) / zoom;
      const heading = THREE.MathUtils.degToRad(yaw);
      const tilt = THREE.MathUtils.degToRad(Math.max(2, elevation));
      const focus = two ? { x: 0.01, y: 0.01 } : { x: models[roles[0]].x - 0.11, y: models[roles[0]].y };
      target.set(focus.x, focus.y, 0.12);
      camera.position.set(Math.sin(heading) * Math.cos(tilt), -Math.cos(heading) * Math.cos(tilt), Math.sin(tilt)).multiplyScalar(distance);
      camera.position.add(target);
      camera.lookAt(target);

      for (const [role, model] of Object.entries(models)) {
        const values = poses[role];
        const visible = roles.includes(role) && Boolean(values);
        model.group.visible = visible;
        model.markers.visible = visible;
        if (!visible) continue;
        model.name.visible = roles.length > 1; // một tay: ô "Hiển thị" đã ghi tên, nhãn chỉ che vật
        model.group.position.set(model.x, model.y, model.floor);
        jointNames.forEach((joint, i) => {
          const { axis, revolute, min, max } = model.joints.get(joint);
          const angle = i === 5
            ? THREE.MathUtils.lerp(min, max, THREE.MathUtils.clamp(values[i] / 100, 0, 1))
            : THREE.MathUtils.clamp(THREE.MathUtils.degToRad(values[i]), min, max);
          revolute.quaternion.setFromAxisAngle(axis, angle);
        });
        const selectedJoint = model.joints.get(jointNames[selected]);
        selectedJoint.anchor.getWorldPosition(model.markers.position);
        selectedJoint.anchor.getWorldQuaternion(q);
        currentAxis.copy(selectedJoint.axis).applyQuaternion(q);
        model.markers.quaternion.setFromUnitVectors(worldZ, currentAxis);
      }
      const follower = models.follower;
      const jaw = follower.joints.get("gripper");
      const opening = THREE.MathUtils.lerp(jaw.min, jaw.max, THREE.MathUtils.clamp((poses.follower?.[5] ?? 0) / 100, 0, 1));
      const shown = follower.group.visible;
      const { busy, minOpening } = world.step(shown ? follower.gripper : null, opening - jaw.min, performance.now());
      // Đang kẹp vật thì ngàm dừng ở bề mặt vật, không xuyên qua
      if (shown && minOpening !== null) jaw.revolute.quaternion.setFromAxisAngle(jaw.axis, Math.max(opening, jaw.min + minOpening));
      renderer.render(scene, camera);
      return busy;
    },
  };
}
