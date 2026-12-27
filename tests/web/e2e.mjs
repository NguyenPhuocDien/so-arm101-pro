// Test đầu-cuối Web UI trên trình duyệt thật (Edge) với server thật, mock backend, COM bị chặn.
//   npm install --prefix <thư mục> playwright-core
//   PLAYWRIGHT_DIR=<thư mục> node tests/web/e2e.mjs            chạy cả 5 nhóm song song
//   PLAYWRIGHT_DIR=<thư mục> node tests/web/e2e.mjs games      chỉ một nhóm: device | games | vla | model | streams
// Mặc định vẽ bằng GPU; đặt SOFTWARE_GL=1 nếu máy không có GPU (chậm hơn nhiều).
// Đặt SHOTS=<thư mục> để lưu ảnh màn hình.
import { createRequire } from "node:module";
import { spawn } from "node:child_process";
import { readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const require = createRequire(path.join(path.resolve(process.env.PLAYWRIGHT_DIR ?? ROOT), "x.js"));
const { chromium } = require("playwright-core");
const PYTHON = path.join(ROOT, ".venv", "Scripts", "python.exe");
const GAMES = ["fishing", "sort-duo", "orbit", "pingpong", "caro", "parcel", "peg", "wire", "pour", "stack", "hockey"].map(id => `/games/${id}/`);
const GROUPS = ["device", "games", "vla", "model", "streams"];
const only = process.argv[2];
if (!only) { // mỗi nhóm có server, trình duyệt và file ghi riêng
  const runGroup = g => new Promise(done =>
    spawn(process.execPath, [fileURLToPath(import.meta.url), g], { stdio: "inherit" }).once("exit", done));
  // streams đo thời gian dừng khẩn nên chạy riêng: năm trình duyệt cùng lúc thì số đo là của máy nghẽn, không phải của server
  const codes = await Promise.all(GROUPS.filter(g => g !== "streams").map(runGroup));
  codes.push(await runGroup("streams"));
  process.exit(codes.some(Boolean) ? 1 : 0);
}
if (!GROUPS.includes(only)) throw new Error("Nhóm phải là " + GROUPS.join(" | "));
const PORT = 18931 + GROUPS.indexOf(only) * 10, FAKE = PORT + 1, BASE = `http://127.0.0.1:${PORT}`;
const serialLog = path.join(tmpdir(), `so101_serial_${only}.log`), modelLog = path.join(tmpdir(), `so101_model_${only}.log`);
const sleep = ms => new Promise(r => setTimeout(r, ms));

const procs = [];
function start(script, args, env = {}) {
  const proc = spawn(PYTHON, [path.join(ROOT, "tests", "web", script), ...args], { env: { ...process.env, ...env }, stdio: ["ignore", "pipe", "inherit"] });
  procs.push(proc);
  return proc;
}
start("../../components/vla/tests/fake_claude.py", [String(FAKE), modelLog]);
const server = start("safe_server.py", [String(PORT), serialLog, ...(only === "streams" ? ["--stream"] : [])], {
  ANTHROPIC_API_KEY: "test-key-not-real", ANTHROPIC_BASE_URL: `http://127.0.0.1:${FAKE}`, ANTHROPIC_AUTH_TOKEN: "", SO101_VLA_MODEL: "",
});
await new Promise((ok, no) => { server.stdout.once("data", ok); server.once("exit", c => no(new Error("server thoát " + c))); });
await sleep(500);

const serialAttempts = () => readFileSync(serialLog, "utf8").split("\n").filter(Boolean);
const modelCalls = () => readFileSync(modelLog, "utf8").split("\n").filter(Boolean).map(JSON.parse);
const browser = await chromium.launch({ channel: "msedge", headless: true, args: process.env.SOFTWARE_GL ? ["--enable-unsafe-swiftshader", "--use-angle=swiftshader"] : ["--enable-gpu", "--use-angle=d3d11"] });
const context = await browser.newContext({ viewport: { width: 1400, height: 950 } });
const requests = [], problems = [];
context.on("request", r => requests.push(`${r.method()} ${r.url().replace(BASE, "")}`));
context.on("page", p => {
  p.on("pageerror", e => problems.push(`${p.url()} ${e.message}`));
  p.on("dialog", d => d.accept());
});
const page = await context.newPage();

let failed = 0, passed = 0, group = "device";
async function test(name, fn) {
  if (group !== only && group !== "all") return;
  try { await fn(); passed++; console.log("ok   ", `[${only}]`, name); }
  catch (e) { failed++; console.log("FAIL ", `[${only}]`, name, "—", e.message.split("\n")[0]); }
}
const ok = (v, m) => { if (!v) throw new Error(m); };
const until = async (f, ms = 15000) => {
  for (const end = Date.now() + ms; ; await sleep(50)) {
    const v = await f().catch(() => false);
    if (v || Date.now() > end) return v;
  }
};
const go = url => page.goto(BASE + url);
const shot = name => process.env.SHOTS && page.screenshot({ path: path.join(process.env.SHOTS, name + ".png"), fullPage: true });
const status = () => page.evaluate(() => fetch("/api/status").then(r => r.json()));
const posts = () => requests.filter(r => r.startsWith("POST "));

await test("trang chủ: 4 khu vực, không gọi API, không mở COM", async () => {
  requests.length = 0;
  await go("/");
  const links = await page.$$eval(".card", a => a.map(x => x.getAttribute("href")));
  ok(links.join() === "/device,/data,/vla,/games", links.join());
  await sleep(500);
  ok(!requests.some(r => /\/api\/|\/COM/.test(r)), requests.join(" | "));
  await shot("home");
  for (const href of links) {
    await go("/");
    await page.click(`.card[href="${href}"]`);
    ok(page.url() === BASE + href, page.url());
    await page.click('.site-nav a[href="/"]');
    ok(page.url() === BASE + "/", "không về được menu chính");
  }
});

await test("mở trực tiếp và tải lại từng đường dẫn", async () => {
  const marks = { "/": ".cards", "/device": "#jointRack", "/data": "#scene", "/vla": "#scene", "/games": "#gameList", "/games/fishing/": "#seaCanvas", "/games/sort-duo/": "#world", ...Object.fromEntries(GAMES.slice(2).map(url => [url, "#world"])) };
  for (const [url, selector] of Object.entries(marks)) {
    await go(url);
    await page.waitForSelector(selector, { state: "attached" });
    await page.reload();
    await page.waitForSelector(selector, { state: "attached" });
    ok(page.url() === BASE + url, `${url} -> ${page.url()}`);
  }
});

await test("đường dẫn cũ chuyển hướng đúng", async () => {
  const moves = { "/fishing": "/games/fishing/", "/fishing/": "/games/fishing/", "/sort-duo": "/games/sort-duo/", "/sort-duo/?a=1": "/games/sort-duo/?a=1", "/index.html": "/device", "/games/fishing": "/games/fishing/" };
  for (const [from, to] of Object.entries(moves)) {
    await go(from);
    ok(page.url() === BASE + to, `${from} -> ${page.url()}`);
  }
});

await test("trang thiết bị không còn tab game, còn đủ công cụ", async () => {
  await go("/device");
  await page.waitForSelector("[data-jcard]", { state: "attached" });
  const tabs = await page.$$eval('[data-act="stageTab"]', t => t.map(x => x.dataset.tab));
  ok(tabs.join() === "threeD,kinematics,camera", tabs.join());
  for (const id of ["#backendSeg", "#setupDrawer", "#calibModal", "#autotestModal", "#sp041Modal", "#estopLatchBar"]) ok(await page.$(id), id);
  ok((await page.textContent("#stBackend")).includes("Mô phỏng"), "không hiện backend");
  await shot("device");
});

await test("mock: kết nối, điều khiển, teleop, dừng khẩn", async () => {
  const stops = s => s.logs.filter(l => l.message.startsWith("EMERGENCY STOP")).length; // mock không báo trạng thái khóa
  await go("/device");
  await page.waitForSelector("[data-jcard]", { state: "attached" });
  const connected = await page.evaluate(() => fetch("/api/connect", { method: "POST", body: '{"side":"follower"}' }).then(r => r.json()));
  ok(connected.connected?.follower, "kết nối mock lỗi: " + connected.error);
  await page.fill('.deg-input[data-joint="elbow_flex"]', "30");
  await page.keyboard.press("Enter");
  ok(await until(async () => (await status()).arms.follower.elbow_flex.position_deg === 30), "lệnh khớp không tới server");
  await page.click('[data-act="pose"][data-pose="home"]');
  ok(await until(async () => (await status()).arms.follower.elbow_flex.position_deg === 0), "Về Home không chạy");
  await page.click("#teleopBtn");
  ok(await until(async () => (await status()).teleop_active), "teleop không bật");
  await page.keyboard.press("Escape");
  ok(await until(async () => { const s = await status(); return !s.teleop_active && stops(s) === 1; }), "Esc không dừng");
  await page.click("#teleopBtn");
  ok(await until(async () => (await status()).teleop_active), "không bật lại được teleop");
  await page.click('.topbar [data-act="estop"]');
  ok(await until(async () => { const s = await status(); return !s.teleop_active && stops(s) === 2; }), "nút dừng khẩn không chạy");
});

await test("mô phỏng: Reset và Teleop chỉ đổi tay ảo, không mở COM, không đổi chế độ", async () => {
  await go("/device");
  await page.waitForSelector("[data-jcard]", { state: "attached" });
  await page.evaluate(() => localStorage.setItem("so101s.backend", '"mock"'));
  const before = serialAttempts().length;
  for (const act of ["oneClickReady", "quickTeleop"]) {
    await page.evaluate(() => fetch("/api/teleop", { method: "POST", body: '{"enabled":false}' }));
    ok(await until(() => page.evaluate(() => S.backend === "mock" && !S.teleop_active)), "chưa về trạng thái đầu");
    await page.fill('.deg-input[data-joint="elbow_flex"]', "30");
    await page.keyboard.press("Enter");
    ok(await until(async () => (await status()).arms.follower.elbow_flex.position_deg === 30), "không đặt được tư thế thử");
    requests.length = 0;
    if (act === "oneClickReady") {
      ok((await page.textContent("#topOneClickBtn")).includes("tay ảo"), "nút không ghi là tay ảo");
      await page.click("#topOneClickBtn");
    } else await page.evaluate(() => document.querySelector("#quickTeleopBtn").click()); // nút này ẩn khi mô phỏng
    ok(await until(async () => (await status()).teleop_active), act + ": teleop ảo không bật");
    const s = await status();
    ok(s.backend === "mock", act + ": đổi chế độ sang " + s.backend);
    if (act === "oneClickReady") ok(s.arms.follower.elbow_flex.position_deg !== 30, "tay ảo không về gốc");
    ok(!posts().some(r => /backend|auto_connect|connect$/.test(r)), posts().join(" | "));
  }
  ok(serialAttempts().length === before, "mở COM: " + serialAttempts().join());
  ok(await page.evaluate(() => localStorage["so101s.backend"]) === '"mock"', "chế độ đã lưu bị đổi");
  // Trang đang hiện "Thực tế" nhưng server ở mô phỏng, hoặc ngược lại: từ chối
  for (const path of ["/api/one_click_ready", "/api/teleop"]) {
    const r = await page.evaluate(p => fetch(p, { method: "POST", body: '{"enabled":true,"simulation":false}' }).then(r => r.status), path);
    ok(r >= 400, path + " không từ chối khi lệch chế độ: " + r);
  }
  await page.evaluate(() => fetch("/api/teleop", { method: "POST", body: '{"enabled":false}' }));
});

await test("rời trang thiết bị thì teleop của trang đó tắt", async () => {
  await go("/device");
  await page.waitForSelector("[data-jcard]", { state: "attached" });
  await page.click("#teleopBtn");
  ok(await until(() => page.getAttribute("#teleopBtn", "aria-pressed").then(v => v === "true")), "teleop không bật");
  await page.click('.site-nav a[href="/"]');
  ok(await until(async () => !(await status()).teleop_active), "teleop vẫn chạy");
});

await test("dừng khẩn tay thật có ở menu, danh sách game, trang dữ liệu và trang VLA", async () => {
  const estops = () => posts().filter(r => r.includes("/api/estop")).length;
  for (const url of ["/", "/games"]) {
    await go(url);
    requests.length = 0;
    await page.keyboard.press("Escape");
    ok(await until(async () => estops() === 1), url + ": Esc không gửi dừng khẩn");
  }
  await go("/data");
  await page.waitForFunction(() => document.querySelector("#message").textContent.startsWith("Máy này chưa có")); // máy test không có data
  requests.length = 0;
  await page.keyboard.press("Escape");
  ok(await until(async () => estops() === 1), "/data: Esc không gửi dừng khẩn");
  await go("/vla");
  requests.length = 0;
  await page.keyboard.press("Escape");
  await sleep(300);
  ok(estops() === 0, "Esc ở VLA chỉ được dừng mô phỏng");
  await page.click("#realEstop");
  ok(await until(async () => (await page.textContent("#realEstop")).includes("Đã gửi")), "nút dừng khẩn tay thật không báo kết quả");
  ok(estops() === 1, "nút dừng khẩn tay thật không gửi lệnh");
});

group = "games";
await test("Tab tới thanh điều hướng rồi Enter thì chuyển trang", async () => {
  for (const url of ["/games/fishing/", "/games/sort-duo/"]) {
    await go(url);
    await sleep(500);
    await page.keyboard.press("Tab");
    ok(await page.evaluate(() => document.activeElement.matches(".site-nav a")), url + " focus đầu tiên không phải thanh điều hướng");
    await page.keyboard.press("Enter");
    ok(await until(async () => !page.url().includes(url)), url + ": Enter bị game nuốt");
  }
});

await test("danh sách đủ 11 game", async () => {
  await go("/games");
  const games = await page.$$eval("#gameList a", a => a.map(x => x.getAttribute("href")));
  ok(games.join() === GAMES.join(), games.join());
  await shot("games");
});

// Giả lập người từng chọn tay thật: cổng đã lưu không được tự mở lại
await context.addInitScript(() => {
  if (location.protocol === "about:" || sessionStorage.seeded) return;
  sessionStorage.seeded = 1;
  localStorage.setItem("so101fish.port.0", '"COM11"');
  localStorage.setItem("port0", "COM11");
  localStorage.setItem("so101s.backend", '"observe"');
});

await test("mở menu, game, mô phỏng, thiết bị: không mở COM", async () => {
  const before = serialAttempts().length;
  requests.length = 0;
  for (const url of ["/", "/games", ...GAMES, "/vla", "/device"]) {
    await go(url);
    await sleep(2500);
  }
  ok(serialAttempts().length === before, "mở COM: " + serialAttempts().join());
  ok(!requests.some(r => /\/COM\d|\/api\/hardware|\/api\/backend|\/api\/connect|\/api\/move/.test(r)), requests.filter(r => /COM|api/.test(r)).join(" | "));
});

await test("câu cá: chơi bằng phím, thoát, vào lại", async () => {
  for (let round = 1; round <= 2; round++) {
    await go("/games");
    await page.click('#gameList a[href="/games/fishing/"]');
    ok((await page.textContent("#inputMode")).includes("Bàn phím"), "không ghi chế độ");
    ok(await until(() => page.isVisible("#connectReal")), "thiếu nút kết nối");
    await page.click("#startBtn");
    ok(await until(() => page.evaluate(() => gameState === "play" && timeLeft < 89.5)), `ván ${round} không chạy`);
    const x = await page.evaluate(() => players[0].targetX);
    await page.keyboard.down("d"); await sleep(600); await page.keyboard.up("d");
    ok(await page.evaluate(x => players[0].targetX > x, x), `ván ${round}: phím D không điều khiển`);
    if (round === 1) await shot("fishing");
    await page.click('.site-nav a[href="/games"]');
    ok(page.url() === BASE + "/games", "không về danh sách");
  }
});

await test("sort duo: chơi bằng phím, thoát, vào lại, đổi game", async () => {
  for (let round = 1; round <= 2; round++) {
    await go("/games");
    await page.click('#gameList a[href="/games/sort-duo/"]');
    await page.waitForFunction(() => !document.querySelector("#start").disabled, null, { timeout: 60000 });
    ok((await page.textContent("#inputMode")).includes("Bàn phím"), "không ghi chế độ");
    await page.click("#start");
    ok(await until(() => page.isHidden("#action")), `ván ${round} không bắt đầu: ` + await page.evaluate(() => JSON.stringify({ text: document.querySelector("#start").textContent, startHidden: document.querySelector("#start").hidden, msg: document.querySelector("#message").textContent, hidden: document.hidden })));
    await page.keyboard.down("KeyD"); await sleep(400); await page.keyboard.up("KeyD");
    if (round === 1) await shot("sortduo");
    await page.click('.site-nav a[href="/games"]');
    await page.click('#gameList a[href="/games/fishing/"]');
    ok(await page.$("#seaCanvas"), "không chuyển được sang game khác");
  }
});

await test("game chỉ mở COM sau khi bấm kết nối", async () => {
  for (const url of ["/games/sort-duo/", "/games/fishing/"]) {
    await go(url);
    if (url.includes("sort")) await page.waitForFunction(() => !document.querySelector("#start").disabled, null, { timeout: 60000 });
    await sleep(800);
    const before = serialAttempts().length;
    await page.click("#connectReal");
    ok(await until(async () => serialAttempts().length > before), url + " không thử mở cổng sau khi bấm");
    ok(await until(async () => (await page.textContent("#inputMode")).includes("COM11")), url + " không ghi chế độ tay thật");
  }
  await go("/");
});

group = "vla";
const vlaReady = async () => {
  await go("/vla");
  await page.waitForFunction(() => window.vla, null, { timeout: 60000 });
};
const vlaRun = async (prompt, policy = "demo") => {
  await page.selectOption("#policy", policy);
  await page.fill("#prompt", prompt);
  // Nạp SDK Claude không tính vào giờ chạy: venv mới cài từng mất 88 giây khi máy bận
  await page.waitForFunction(() => !document.querySelector("#run").disabled, null, { timeout: 180000 });
  await page.click("#run");
};
const vlaStatus = () => page.evaluate(() => window.vla.runner.state.status);
const finished = () => until(async () => (await vlaStatus()) !== "running", 60000);
const tcp = () => page.evaluate(() => window.vla.sim.tcpMm().map(Math.round).join());

for (const [prompt, color] of [["Đưa đầu kẹp đến khối màu đỏ", "red"], ["Đưa đầu kẹp đến khối màu xanh", "blue"]]) {
  await test(`Demo: “${prompt}” hoàn thành, mỗi bước dùng ảnh mới`, async () => {
    await vlaReady();
    await page.evaluate(() => {
      window.seen = [];
      const observe = window.vla.sim.observe;
      window.vla.sim.observe = () => { const o = observe(); window.seen.push(o.image); return o; };
    });
    requests.length = 0;
    await vlaRun(prompt);
    await finished();
    ok((await vlaStatus()) === "success", `${await vlaStatus()} ${await page.textContent("#message")}`);
    ok((await page.evaluate(c => window.vla.sim.distanceMm(c), color)) <= 20, "xa đích");
    const images = await page.evaluate(() => window.seen);
    ok(images.length > 1 && images.every((v, i) => i === 0 || v !== images[i - 1]), "ảnh không đổi giữa các bước");
    ok(!posts().length, "Demo có gửi POST: " + posts().join());
    await shot("vla_" + color);
  });
}

await test("Demo: chỉ dẫn ngoài phạm vi báo lỗi, tay không nhúc nhích", async () => {
  await vlaReady();
  const home = await tcp();
  for (const prompt of ["Gắp khối đỏ bỏ vào hộp", "đừng chạm khối đỏ", "đưa đầu kẹp đến khối đỏ rồi sang khối xanh"]) {
    await vlaRun(prompt);
    await finished();
    ok((await vlaStatus()) === "error" && (await page.textContent("#message")).includes("ngoài phạm vi Demo"), prompt);
    ok((await tcp()) === home, "tay đã chạy");
  }
});

await test("Dừng giữa chừng và Esc: tay đứng yên", async () => {
  for (const how of ["click", "esc"]) {
    await vlaReady();
    const home = await tcp();
    await vlaRun("Đưa đầu kẹp đến khối màu đỏ");
    ok(await until(async () => (await tcp()) !== home), "tay không chạy");
    if (how === "click") await page.click("#stop"); else await page.keyboard.press("Escape");
    const at = await tcp();
    await sleep(1200);
    ok((await tcp()) === at && (await vlaStatus()) === "stopped", `${how}: ${at} -> ${await tcp()}`);
  }
});

await test("vượt giới hạn số bước", async () => {
  await vlaReady();
  await page.fill("#maxSteps", "2");
  await vlaRun("Đưa đầu kẹp đến khối màu đỏ");
  await finished();
  ok((await page.textContent("#message")).includes("hết 2 bước"), await page.textContent("#message"));
});

await test("kiểm tra hành động ở phía thực thi", async () => {
  await vlaReady();
  const rejected = await page.evaluate(async () => {
    const { validateAction } = await import("/vla/static/env.js");
    const bad = [null, "move", [], {}, { type: "set_servo" }, { type: "move_tcp", dx_mm: 1, dy_mm: 1 },
      { type: "move_tcp", dx_mm: "5", dy_mm: 0, dz_mm: 0 }, { type: "move_tcp", dx_mm: NaN, dy_mm: 0, dz_mm: 0 },
      { type: "move_tcp", dx_mm: 31, dy_mm: 0, dz_mm: 0 }, { type: "move_tcp", dx_mm: 0, dy_mm: 0, dz_mm: 0, joint: 1 },
      { type: "move_tcp", dx_mm: 0, dy_mm: 0, dz_mm: -10 }, { type: "done", dx_mm: 5 }];
    return bad.filter(a => { try { validateAction(a, [200, 0, 20]); return true; } catch { return false; } }).map(String);
  });
  ok(!rejected.length, "lọt: " + rejected.join());
});

group = "model";
await test("Model (API giả): chạy đến đích qua server, gửi ảnh JPEG mới mỗi bước", async () => {
  await vlaReady();
  requests.length = 0;
  const before = modelCalls().length;
  await vlaRun("Đưa đầu kẹp đến khối màu đỏ", "model");
  await finished();
  ok((await vlaStatus()) === "success", `${await vlaStatus()} ${await page.textContent("#message")}`);
  const calls = modelCalls().slice(before);
  ok(calls.length > 1 && calls.every((c, i) => i === 0 || c.image !== calls[i - 1].image), "ảnh không đổi");
  ok(calls[0].media_type === "image/jpeg" && calls[0].format === "json_schema" && calls[0].model === "claude-opus-5-6" && calls[0].fallbacks === "default", JSON.stringify(calls[0]));
  ok(calls[0].text.includes("khối màu đỏ") && !/250, 90|cube position/.test(calls[0].text), "lộ tọa độ khối: " + calls[0].text);
  ok(posts().every(r => r === "POST /api/vla/act"), posts().join());
});

await test("Model: hành động sai, từ chối, báo xong sớm đều bị chặn", async () => {
  for (const [word, expect] of [["BADRANGE", "vượt giới hạn"], ["BADTYPE", "không được hỗ trợ"], ["REFUSE", "stop_reason: refusal"], ["SAYDONE", "còn cách"]]) {
    await vlaReady();
    const home = await tcp();
    // Chỉ dẫn có từ khóa cho API giả không khớp mẫu kiểm chứng, nên SAYDONE cần mục tiêu đặt riêng
    await vlaRun(word === "SAYDONE" ? "Đưa đầu kẹp đến khối màu đỏ" : `thử ${word}`, "model");
    if (word === "SAYDONE") {
      await page.click("#reset");
      await page.route("**/api/vla/act", r => r.fulfill({ json: { action: { type: "done" } } }));
      await vlaRun("Đưa đầu kẹp đến khối màu đỏ", "model");
    }
    await finished();
    ok((await vlaStatus()) === "error" && (await page.textContent("#message")).includes(expect), `${word}: ${await page.textContent("#message")}`);
    ok((await tcp()) === home, word + ": tay đã chạy");
    await page.unroute("**/api/vla/act");
  }
});

await test("Reset / Dừng khi đang chờ model: phản hồi muộn bị bỏ", async () => {
  for (const button of ["#reset", "#stop"]) {
    await vlaReady();
    const home = await tcp();
    const before = modelCalls().length;
    await vlaRun("SLOW khối đỏ", "model");
    ok(await until(async () => modelCalls().length > before), "model chưa được gọi");
    await page.click(button);
    await sleep(3000);
    ok((await tcp()) === home, button + ": tay đã chạy sau phản hồi muộn");
    ok((await vlaStatus()) === (button === "#reset" ? "idle" : "stopped"), await vlaStatus());
  }
});

group = "vla";
await test("đổi backend thiết bị sang tay thật không chuyển lệnh VLA sang tay", async () => {
  await go("/device");
  await page.evaluate(() => fetch("/api/backend", { method: "POST", body: '{"backend":"feetech_raw"}' }));
  await vlaReady();
  requests.length = 0;
  const before = serialAttempts().length;
  await vlaRun("Đưa đầu kẹp đến khối màu đỏ");
  await finished();
  ok((await vlaStatus()) === "success", await vlaStatus());
  ok(!posts().length && serialAttempts().length === before, posts().join());
  await page.evaluate(() => fetch("/api/backend", { method: "POST", body: '{"backend":"mock"}' }));
});

group = "streams";
await test("dừng khẩn không phải xếp hàng sau luồng góc của hai game", async () => {
  for (const url of ["/games/fishing/", "/games/sort-duo/"]) { // hai tab game cùng đọc hai tay
    const tab = await context.newPage();
    await tab.goto(BASE + url);
    await tab.waitForFunction(() => !document.querySelector("#start")?.disabled, null, { timeout: 60000 });
    await tab.click("#connectReal");
    ok(await until(async () => /COM1[13]/.test(await tab.textContent("#inputMode"))), url + " chưa đọc tay");
  }
  await sleep(1500);
  const times = [];
  for (const url of ["/", "/device", "/vla"]) {
    await page.bringToFront();
    await go(url);
    if (url === "/device") await page.waitForSelector("[data-jcard]", { state: "attached" });
    const sent = page.waitForResponse(r => r.url().endsWith("/api/estop"), { timeout: 5000 });
    const started = Date.now();
    if (url === "/vla") await page.click("#realEstop"); else await page.keyboard.press("Escape");
    ok((await sent).ok(), url + ": dừng khẩn lỗi");
    times.push(Date.now() - started);
  }
  console.log("      thời gian trả lời dừng khẩn (ms):", times.join(", "));
  ok(times.every(t => t < 1000), "dừng khẩn chậm: " + times.join());
});

group = "all";
await test("không có lỗi JavaScript", async () => ok(!problems.length, problems.join(" | ")));

console.log(`[${only}] ${passed} đạt, ${failed} lỗi`);
await Promise.race([browser.close(), sleep(5000)]);
procs.forEach(p => p.kill());
process.exit(failed ? 1 : 0);
