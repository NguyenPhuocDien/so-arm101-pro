import * as THREE from "three";
import { STLLoader } from "./vendor/three/STLLoader.js";

const root = "/static/so101/";
const jointNames = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll", "gripper"];
const arms = {
  follower: { file: "so101_new_calib.urdf", shell: 0x31adff, accent: 0x50ccff, label: "Follower 12V" },
  leader: { file: "so101_new_calib.urdf", shell: 0xff8637, accent: 0xf6bd68, label: "Leader 5V" },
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

async function loadArm(info) {
  const response = await fetchAsset(info.file);
  const robot = new DOMParser().parseFromString(await response.text(), "application/xml").documentElement;
  if (robot.localName !== "robot") throw new Error(`URDF không hợp lệ: ${info.file}.`);
  const links = new Map();
  const joints = new Map();
  const hardware = new THREE.MeshStandardMaterial({ color: 0x262c37, roughness: 0.50, metalness: 0.24 });
  const shell = new THREE.MeshStandardMaterial({ color: info.shell, roughness: 0.57, metalness: 0.03 });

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

  const group = new THREE.Group();
  const baseRoot = links.get("base_link");
  // Match `stage.mjs` orientation (`root.rotation.z = Math.PI / 2`) so both arms face forward!
  baseRoot.rotation.z = Math.PI / 2;
  group.add(baseRoot);
  const name = labelSprite(info.label, `#${info.accent.toString(16)}`);
  name.position.set(0, -0.16, 0.025);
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
  return { group, floor, joints, markers };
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
  scene.background = new THREE.Color(0x192638);
  scene.fog = new THREE.Fog(0x192638, 2.25, 4.0);
  const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.02, 8);
  camera.up.set(0, 0, 1);

  const floor = new THREE.Mesh(new THREE.PlaneGeometry(12, 12), new THREE.MeshStandardMaterial({ color: 0x253447, roughness: 0.88 }));
  floor.receiveShadow = true;
  floor.position.z = -0.002;
  scene.add(floor);

  const grid = new THREE.GridHelper(3, 30, 0x566a80, 0x3d5068);
  grid.rotation.x = Math.PI / 2;
  grid.position.z = 0.0005;
  grid.material.transparent = true;
  grid.material.opacity = 0.24;
  scene.add(grid);

  scene.add(new THREE.HemisphereLight(0xe4efff, 0x6b7890, 1.9));
  const key = new THREE.DirectionalLight(0xfff3e0, 2.8);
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
      const span = Math.max(roles.length > 1 ? 0.72 : 0.53, (roles.length > 1 ? 1.12 : 0.66) * height / width) / zoom;
      camera.left = -span * width / height / 2;
      camera.right = -camera.left;
      camera.top = span / 2;
      camera.bottom = -camera.top;
      camera.updateProjectionMatrix();
      const heading = THREE.MathUtils.degToRad(yaw);
      const tilt = THREE.MathUtils.degToRad(elevation + 4);
      target.set(0.0, 0.08, 0.16);
      camera.position.set(1.7 * Math.sin(heading) * Math.cos(tilt), -1.7 * Math.cos(heading) * Math.cos(tilt), 1.7 * Math.sin(tilt));
      camera.position.add(target);
      camera.lookAt(target);

      for (const [role, model] of Object.entries(models)) {
        const values = poses[role];
        const visible = roles.includes(role) && Boolean(values);
        model.group.visible = visible;
        model.markers.visible = visible;
        if (!visible) continue;
        const index = roles.indexOf(role);
        model.group.position.set(roles.length > 1 ? (index ? 0.25 : -0.25) : 0, 0, model.floor);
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
