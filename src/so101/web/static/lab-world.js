// Phòng thí nghiệm ảo: căn phòng, đồ vật trên bàn và gắp/thả. Chỉ là hình ảnh, không gửi gì xuống tay thật.
import * as THREE from "three";

const TABLE = { x: 0.75, y0: -0.385, y1: 0.465 };
const FLOOR = -0.76;
const BIN = { x: -0.015, y: -0.175, half: 0.048, height: 0.035 };
const TCP = new THREE.Vector3(0.004, 0, -0.085); // giữa hai ngàm, trong hệ của gripper_link
const JAW = 0.07; // chiều dài ngàm tính từ trục (m)
const G = 9.81;

function solid(geometry, color, roughness = 0.5, metalness = 0.05) {
  const mesh = new THREE.Mesh(geometry, color.isMaterial ? color : new THREE.MeshStandardMaterial({ color, roughness, metalness }));
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  return mesh;
}

function box(parent, size, position, color, roughness, metalness) {
  const mesh = solid(new THREE.BoxGeometry(...size), color, roughness, metalness);
  mesh.position.set(...position);
  parent.add(mesh);
  return mesh;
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

function buildRoom(scene) {
  const room = new THREE.Group();
  scene.add(room);

  const tiles = canvasTexture(512, 512, (ctx, w) => {
    ctx.fillStyle = "#8d9299";
    ctx.fillRect(0, 0, w, w);
    ctx.strokeStyle = "#6f747c";
    ctx.lineWidth = 6;
    ctx.strokeRect(0, 0, w, w);
  });
  tiles.wrapS = tiles.wrapT = THREE.RepeatWrapping;
  tiles.repeat.set(9, 9);
  const floor = solid(new THREE.PlaneGeometry(5.4, 5.4), new THREE.MeshStandardMaterial({ map: tiles, roughness: 0.6 }));
  floor.position.z = FLOOR;
  room.add(floor);

  // Tường một mặt: xoay camera ra sau tường thì tường tự ẩn
  const wallMaterial = new THREE.MeshStandardMaterial({ color: 0xd9dde2, roughness: 0.95 });
  const walls = [[0, 2.3, 0], [-2.5, 0, Math.PI / 2], [2.5, 0, -Math.PI / 2], [0, -2.6, Math.PI]];
  for (const [x, y, turn] of walls) {
    const wall = solid(new THREE.PlaneGeometry(5.4, 2.8), wallMaterial);
    wall.rotation.set(Math.PI / 2, turn, 0, "XYZ");
    wall.position.set(x, y, FLOOR + 1.4);
    wall.castShadow = false;
    room.add(wall);
  }

  // Bàn thí nghiệm
  const depth = TABLE.y1 - TABLE.y0, middle = (TABLE.y0 + TABLE.y1) / 2;
  box(room, [TABLE.x * 2, depth, 0.04], [0, middle, -0.021], 0xb9c0c8, 0.55);
  box(room, [TABLE.x * 2 + 0.01, depth + 0.01, 0.012], [0, middle, -0.047], 0x2b3038, 0.6);
  for (const x of [-TABLE.x + 0.05, TABLE.x - 0.05]) {
    for (const y of [TABLE.y0 + 0.05, TABLE.y1 - 0.05]) box(room, [0.05, 0.05, -FLOOR - 0.05], [x, y, (FLOOR - 0.05) / 2], 0x3a414b, 0.4, 0.5);
  }

  // Kệ và dụng cụ trên tường sau
  for (const z of [0.28, 0.6]) {
    box(room, [1.1, 0.24, 0.025], [-0.75, 2.17, z], 0x8a6a48, 0.7);
    for (let i = 0; i < 7; i++) {
      const color = [0x3f7fd0, 0xd8a12c, 0x4a9d5b, 0xc24a4a, 0x7a6bd0][(i + (z > 0.4 ? 2 : 0)) % 5];
      if (i % 3 === 2) box(room, [0.11, 0.15, 0.12], [-1.22 + i * 0.155, 2.17, z + 0.073], color, 0.6);
      else {
        const bottle = solid(new THREE.CylinderGeometry(0.038, 0.038, 0.15, 24), color, 0.2);
        bottle.rotation.x = Math.PI / 2;
        bottle.position.set(-1.22 + i * 0.155, 2.17, z + 0.088);
        const cap = solid(new THREE.CylinderGeometry(0.018, 0.018, 0.03, 16), 0x20242b);
        cap.rotation.x = Math.PI / 2;
        cap.position.set(bottle.position.x, 2.17, z + 0.178);
        room.add(bottle, cap);
      }
    }
  }

  const board = canvasTexture(1024, 560, (ctx, w, h) => {
    ctx.fillStyle = "#fbfcfd";
    ctx.fillRect(0, 0, w, h);
    ctx.fillStyle = "#14315f";
    ctx.font = "700 78px system-ui";
    ctx.fillText("AI ROBOTICS LAB", 60, 110);
    ctx.font = "44px system-ui";
    ["SO-ARM101 · imitation learning", "1. Quan sát  2. Gắp  3. Đặt vào hộp", "Luôn để tay gần công tắc 12V"]
      .forEach((line, i) => ctx.fillText(line, 60, 215 + i * 90));
    ctx.strokeStyle = "#c8372d";
    ctx.lineWidth = 8;
    ctx.beginPath();
    ctx.moveTo(60, 480);
    ctx.bezierCurveTo(300, 400, 600, 540, 940, 450);
    ctx.stroke();
  });
  box(room, [0.9, 0.025, 0.52], [0.55, 2.27, 0.45], 0x6c737d, 0.4, 0.4);
  const face = new THREE.Mesh(new THREE.PlaneGeometry(0.86, 0.48), new THREE.MeshStandardMaterial({ map: board, roughness: 0.4 }));
  face.rotation.x = Math.PI / 2;
  face.position.set(0.55, 2.255, 0.45);
  room.add(face);

  // Cửa sổ bên trái, tủ bên phải, đèn trần
  const sky = canvasTexture(64, 256, (ctx, w, h) => {
    const fade = ctx.createLinearGradient(0, 0, 0, h);
    fade.addColorStop(0, "#9fd0ff");
    fade.addColorStop(1, "#eef7ff");
    ctx.fillStyle = fade;
    ctx.fillRect(0, 0, w, h);
  });
  const glass = new THREE.Mesh(new THREE.PlaneGeometry(1.2, 0.8), new THREE.MeshBasicMaterial({ map: sky, toneMapped: false }));
  glass.rotation.set(Math.PI / 2, Math.PI / 2, 0, "XYZ");
  glass.position.set(-2.49, 0.5, 0.55);
  room.add(glass);
  for (const y of [-0.1, 0.5, 1.1]) box(room, [0.03, 0.035, 0.84], [-2.47, y, 0.55], 0xffffff);
  for (const z of [0.15, 0.95]) box(room, [0.03, 1.24, 0.035], [-2.47, 0.5, z], 0xffffff);
  box(room, [0.45, 0.9, 1.3], [2.26, 1.2, FLOOR + 0.65], 0x49607c, 0.5, 0.2);
  for (const y of [1.15, 1.25]) box(room, [0.02, 0.02, 0.18], [2.02, y, 0.05], 0xd5dae0, 0.3, 0.8);
  const lamp = new THREE.MeshBasicMaterial({ color: 0xffffff, toneMapped: false });
  for (const x of [-1, 1]) {
    const panel = new THREE.Mesh(new THREE.BoxGeometry(0.9, 0.22, 0.02), lamp);
    panel.position.set(x, 0.6, FLOOR + 2.75);
    room.add(panel);
  }

  // Màn hình máy tính ở góc sau bàn
  const screen = canvasTexture(512, 300, (ctx, w, h) => {
    ctx.fillStyle = "#101826";
    ctx.fillRect(0, 0, w, h);
    ctx.font = "24px ui-monospace, monospace";
    ["$ so101 record --task pick_cube", "cameras: front, wrist", "state: ready", "episodes: 0/50"]
      .forEach((line, i) => { ctx.fillStyle = i ? "#8fe3a6" : "#e8eef7"; ctx.fillText(line, 24, 50 + i * 44); });
  });
  box(room, [0.32, 0.018, 0.2], [0.5, 0.38, 0.17], 0x14171c, 0.4);
  const picture = new THREE.Mesh(new THREE.PlaneGeometry(0.3, 0.18), new THREE.MeshBasicMaterial({ map: screen, toneMapped: false }));
  picture.rotation.x = Math.PI / 2;
  picture.position.set(0.5, 0.37, 0.17);
  room.add(picture);
  box(room, [0.03, 0.02, 0.08], [0.5, 0.39, 0.04], 0x2b3038);
  box(room, [0.13, 0.08, 0.008], [0.5, 0.38, 0.004], 0x2b3038);

  const mat = solid(new THREE.BoxGeometry(0.34, 0.3, 0.001), 0x12305c, 0.92);
  mat.position.set(-0.03, -0.09, 0.0005);
  room.add(mat);

  // Hộp trắng để bỏ đồ vào
  const white = new THREE.MeshStandardMaterial({ color: 0xf1f3f4, roughness: 0.4 });
  const side = BIN.half * 2;
  box(room, [side, side, 0.004], [BIN.x, BIN.y, 0.002], white);
  for (const s of [-1, 1]) {
    box(room, [0.004, side, BIN.height], [BIN.x + s * BIN.half, BIN.y, BIN.height / 2], white);
    box(room, [side, 0.004, BIN.height], [BIN.x, BIN.y + s * BIN.half, BIN.height / 2], white);
  }
}

function strawberry() {
  const outline = [[0, -0.017], [0.006, -0.013], [0.011, -0.005], [0.0135, 0.003], [0.0125, 0.01], [0.008, 0.013], [0, 0.014]];
  const group = new THREE.Group();
  group.add(solid(new THREE.LatheGeometry(outline.map(([r, y]) => new THREE.Vector2(r, y)), 32), 0xd8202c, 0.28));
  for (let i = 0; i < 6; i++) {
    const leaf = solid(new THREE.ConeGeometry(0.0035, 0.012, 8), 0x2f8a32);
    const a = i * Math.PI / 3;
    leaf.position.set(Math.cos(a) * 0.006, 0.0145, Math.sin(a) * 0.006);
    leaf.rotation.set(Math.sin(a) * 1.35, 0, -Math.cos(a) * 1.35);
    group.add(leaf);
  }
  return group;
}

// size: bề rộng giữa hai ngàm khi kẹp (m); rest: độ cao tâm khi nằm yên
const ITEMS = [
  { id: "cube", label: "Khối đỏ", size: 0.025, rest: 0.0125, home: [-0.04, -0.07], make: () => solid(new THREE.BoxGeometry(0.025, 0.025, 0.025), 0xd3101b, 0.35) },
  { id: "ball", label: "Bi đỏ", size: 0.027, rest: 0.0135, home: [-0.085, 0.01], make: () => solid(new THREE.SphereGeometry(0.0135, 32, 24), 0xc8101c, 0.15) },
  { id: "berry", label: "Quả dâu", size: 0.025, rest: 0.013, home: [-0.11, -0.075], tilt: [0, 0, 1.4], make: strawberry },
  { id: "block", label: "Khối xanh", size: 0.022, rest: 0.011, home: [0.015, 0.055], make: () => solid(new THREE.BoxGeometry(0.022, 0.022, 0.022), 0x1f7ae0, 0.35) },
];

export function createLabWorld(scene) {
  buildRoom(scene);
  const items = ITEMS.map(info => {
    const mesh = info.make();
    scene.add(mesh);
    return { ...info, mesh, speed: 0 };
  });
  let held = null, grip = new THREE.Matrix4(), last = null, previousOpening = null;

  function place(item) {
    item.mesh.position.set(item.home[0], item.home[1], item.rest);
    item.mesh.rotation.set(...(item.tilt ?? [0, 0, 0]));
    item.speed = 0;
  }
  function reset() {
    held = null;
    items.forEach(place);
  }
  reset();

  const inBin = p => Math.abs(p.x - BIN.x) < BIN.half && Math.abs(p.y - BIN.y) < BIN.half;
  function support(item) {
    const p = item.mesh.position;
    if (Math.abs(p.x) > TABLE.x || p.y < TABLE.y0 || p.y > TABLE.y1) return FLOOR + item.rest;
    return item.rest + (inBin(p) ? 0.004 : 0);
  }

  // Hai vật chạm nhau thì đẩy ra theo phương ngang, không cho lồng vào nhau; trong hộp thì không lọt qua thành
  function separate() {
    for (let round = 0; round < 8; round++) {
      items.forEach((a, i) => items.slice(i + 1).forEach(b => {
        if (a === held || b === held) return;
        const p = a.mesh.position, q = b.mesh.position;
        const gap = a.rest + b.rest + 0.001;
        if (Math.abs(p.z - q.z) >= a.rest + b.rest) return;
        const dx = q.x - p.x, dy = q.y - p.y, d = Math.hypot(dx, dy);
        if (d >= gap) return;
        const nx = d > 1e-5 ? dx / d : Math.cos(i * 2.1), ny = d > 1e-5 ? dy / d : Math.sin(i * 2.1), push = (gap - d) / 2;
        for (const [item, sign] of [[a, -1], [b, 1]]) {
          const at = item.mesh.position, contained = inBin(at), limit = BIN.half - 0.002 - item.rest;
          at.x += sign * nx * push;
          at.y += sign * ny * push;
          if (contained) {
            at.x = THREE.MathUtils.clamp(at.x, BIN.x - limit, BIN.x + limit);
            at.y = THREE.MathUtils.clamp(at.y, BIN.y - limit, BIN.y + limit);
          }
        }
      }));
    }
  }

  // gripAngle: góc mở (rad, 0 = khép hẳn) để hai ngàm vừa chạm vật
  const gripAngle = item => 2 * Math.asin(item.size / (2 * JAW));

  return {
    reset,
    tcpLocal: TCP,
    bin: BIN,
    items,
    get held() { return held; },
    /** link: gripper_link của follower (null nếu đang ẩn); opening: góc mở ngàm (rad). Trả về {busy, minOpening}. */
    step(link, opening, now) {
      const dt = Math.min(0.033, last === null ? 0.016 : (now - last) / 1000);
      last = now;
      let busy = false;
      if (link) {
        link.updateWorldMatrix(true, false);
        const tcp = TCP.clone().applyMatrix4(link.matrixWorld);
        if (held && opening > gripAngle(held) + 0.12) {
          held.speed = 0;
          held = null;
        }
        if (!held && previousOpening !== null && opening < previousOpening - 1e-4) {
          const found = items.filter(item => opening <= gripAngle(item) + 0.04 && previousOpening > gripAngle(item) - 0.04
            && item.mesh.position.distanceTo(tcp) < 0.03)
            .sort((a, b) => a.mesh.position.distanceTo(tcp) - b.mesh.position.distanceTo(tcp))[0];
          if (found) {
            held = found;
            found.mesh.updateMatrix();
            grip.copy(link.matrixWorld).invert().multiply(found.mesh.matrix);
            // Hai ngàm ép vật vào giữa: mặt ngàm cố định ở x = -0.008
            const at = new THREE.Vector3().setFromMatrixPosition(grip);
            grip.setPosition(found.size / 2 - 0.008, THREE.MathUtils.clamp(at.y, -0.006, 0.006), THREE.MathUtils.clamp(at.z, -0.092, -0.078));
          }
        }
        if (held) link.matrixWorld.clone().multiply(grip).decompose(held.mesh.position, held.mesh.quaternion, held.mesh.scale);
      }
      previousOpening = link ? opening : null;
      for (const item of items) {
        if (item === held) continue;
        const floor = support(item);
        const p = item.mesh.position;
        if (p.z > floor + 1e-4) {
          item.speed += G * dt;
          p.z = Math.max(floor, p.z - item.speed * dt);
          busy = true;
        } else {
          p.z = floor; // chạm mặt bàn (kể cả khi thả hơi thấp hơn mặt bàn)
          if (item.speed > 0) item.mesh.rotation.set(item.tilt?.[0] ?? 0, item.tilt?.[1] ?? 0, item.mesh.rotation.z);
          item.speed = 0;
        }
      }
      separate();
      return { busy, minOpening: held ? gripAngle(held) : null };
    },
  };
}
