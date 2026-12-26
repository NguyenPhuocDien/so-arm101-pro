import * as THREE from "three";
import { STLLoader } from "./vendor/three/STLLoader.js";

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
  sprite.scale.set(0.15, 0.032, 1);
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

function canvasTexture(width, height, paint) {
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  paint(canvas.getContext("2d"), width, height);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 8;
  return texture;
}

function buildStudio(scene) {
  let seed = 7;
  const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647; // vân gỗ giống nhau mỗi lần mở

  const wood = canvasTexture(1024, 640, (ctx, w, h) => {
    ctx.fillStyle = "#4a2517";
    ctx.fillRect(0, 0, w, h);
    for (let i = 0; i < 620; i++) {
      const y = random() * h;
      ctx.strokeStyle = random() > 0.5 ? `rgba(20,7,3,${0.1 + random() * 0.3})` : `rgba(160,90,52,${0.06 + random() * 0.18})`;
      ctx.lineWidth = 0.6 + random() * 3;
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.bezierCurveTo(w * 0.33, y + random() * 22 - 11, w * 0.66, y + random() * 22 - 11, w, y + random() * 16 - 8);
      ctx.stroke();
    }
  });
  const table = new THREE.Mesh(new THREE.BoxGeometry(1.5, 0.85, 0.05), new THREE.MeshStandardMaterial({ map: wood, roughness: 0.34, metalness: 0.05 }));
  table.position.set(0, 0.04, -0.026);
  table.receiveShadow = true;
  scene.add(table);

  const matTexture = canvasTexture(1024, 620, (ctx, w, h) => {
    ctx.fillStyle = "#0c2350";
    ctx.beginPath();
    ctx.roundRect(0, 0, w, h, 40);
    ctx.fill();
    ctx.strokeStyle = "#1f3d74";
    ctx.lineWidth = 8;
    ctx.stroke();
    ctx.textAlign = "center";
    ctx.fillStyle = "#c8e02c";
    ctx.font = "700 118px system-ui";
    ctx.fillText("SO-ARM101", w / 2, h * 0.68);
    ctx.fillStyle = "#f3f6fb";
    ctx.font = "700 70px system-ui";
    ctx.fillText("AI ROBOTICS LAB", w / 2, h * 0.85);
  });
  const mat = new THREE.Mesh(new THREE.PlaneGeometry(0.34, 0.206), new THREE.MeshStandardMaterial({ map: matTexture, roughness: 0.92, transparent: true }));
  mat.position.set(-0.07, -0.13, 0.0006);
  mat.receiveShadow = true;
  scene.add(mat);

  for (const [x, y] of [[-0.075, -0.125], [-0.047, -0.14]]) {
    const ball = solid(new THREE.SphereGeometry(0.0155, 32, 24), 0xd3101b, 0.18);
    ball.position.set(x, y, 0.0162);
    scene.add(ball);
  }
  // Quả dâu nằm nghiêng trên thảm: thân tiện tròn, lá ở cuống, hạt li ti
  const outline = [[0, -0.019], [0.006, -0.015], [0.012, -0.006], [0.0155, 0.004], [0.0145, 0.011], [0.009, 0.015], [0, 0.016]];
  const strawberry = new THREE.Group();
  strawberry.add(solid(new THREE.LatheGeometry(outline.map(([r, y]) => new THREE.Vector2(r, y)), 32), 0xd8202c, 0.28));
  for (let i = 0; i < 6; i++) {
    const leaf = solid(new THREE.ConeGeometry(0.004, 0.014, 8), 0x2f8a32);
    const angle = i * Math.PI / 3;
    leaf.position.set(Math.cos(angle) * 0.007, 0.0165, Math.sin(angle) * 0.007);
    leaf.rotation.set(Math.sin(angle) * 1.35, 0, -Math.cos(angle) * 1.35);
    strawberry.add(leaf);
  }
  for (let i = 0; i < 40; i++) {
    const row = 1 + Math.floor(random() * 4), angle = random() * Math.PI * 2;
    const seedDot = solid(new THREE.SphereGeometry(0.0008, 6, 6), 0xf2d35a, 0.4);
    seedDot.position.set(Math.cos(angle) * outline[row][0], outline[row][1], Math.sin(angle) * outline[row][0]);
    strawberry.add(seedDot);
  }
  strawberry.position.set(-0.185, -0.11, 0.0155);
  strawberry.rotation.set(0.25, 0, 1.2);
  scene.add(strawberry);
  for (const [y, tilt] of [[-0.078, 0.06], [-0.093, -0.03]]) {
    const pen = new THREE.Group();
    const barrel = solid(new THREE.CylinderGeometry(0.0062, 0.0062, 0.14, 16), 0xeeeeea);
    const cap = solid(new THREE.CylinderGeometry(0.0068, 0.0068, 0.034, 16), 0x15161a);
    cap.position.y = 0.066;
    const end = cap.clone();
    end.position.y = -0.066;
    pen.add(barrel, cap, end);
    pen.rotation.z = Math.PI / 2 + tilt;
    pen.position.set(-0.06, y, 0.007);
    scene.add(pen);
  }

  const curtain = canvasTexture(2048, 512, (ctx, w, h) => {
    for (let x = 0; x < w; x++) {
      const a = x / w * Math.PI * 2;
      const fold = Math.max(0, Math.sin(a * 46 + 2.4 * Math.sin(a * 7)));
      const side = 0.5 + 0.5 * Math.cos(a * 2 - 0.9); // sáng hơn về một phía như ảnh chụp
      const light = 0.18 + fold * (0.3 + 0.9 * side * side);
      ctx.fillStyle = `rgb(${Math.round(4 + 8 * light)},${Math.round(8 + 72 * light)},${Math.round(14 + 140 * light)})`;
      ctx.fillRect(x, 0, 1, h);
    }
    const shade = ctx.createLinearGradient(0, 0, 0, h);
    shade.addColorStop(0, "rgba(0,0,0,0.1)");
    shade.addColorStop(1, "rgba(0,0,0,0.55)");
    ctx.fillStyle = shade;
    ctx.fillRect(0, 0, w, h);
  });
  const backdrop = new THREE.Mesh(new THREE.CylinderGeometry(2.3, 2.3, 3, 72, 1, true),
    new THREE.MeshBasicMaterial({ map: curtain, side: THREE.BackSide, toneMapped: false }));
  backdrop.rotation.x = Math.PI / 2;
  backdrop.position.z = 0.4;
  scene.add(backdrop);
}

async function loadArm(info) {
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
  name.position.set(0.01, -0.15, 0.004);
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
  return { group, floor, joints, markers, name, x: info.x, y: info.y };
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
  scene.background = new THREE.Color(0x05080d);
  const camera = new THREE.PerspectiveCamera(28, 1, 0.02, 12);
  camera.up.set(0, 0, 1);
  buildStudio(scene);

  scene.add(new THREE.HemisphereLight(0xeef3ff, 0x3a2a22, 1.25));
  const key = new THREE.DirectionalLight(0xfff3e0, 2.9);
  key.position.set(-0.8, -0.7, 1.3);
  key.castShadow = true;
  key.shadow.mapSize.set(1024, 1024);
  Object.assign(key.shadow.camera, { left: -0.77, right: 0.77, top: 0.68, bottom: -0.68, near: 0.15, far: 4 });
  key.shadow.normalBias = 0.0016;
  scene.add(key);
  const rim = new THREE.DirectionalLight(0x8ecbff, 1.65);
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

  return {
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
      target.set(two ? 0.01 : -0.11, 0.01, 0.15);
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
        model.group.position.set(roles.length > 1 ? model.x : 0, roles.length > 1 ? model.y : 0, model.floor);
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
      renderer.render(scene, camera);
    },
  };
}
