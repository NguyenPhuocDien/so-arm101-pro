// Test bản ghép: npm test. Test riêng của từng phần chạy trong components/<phần>.
import { spawnSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const run = (command, ...args) => spawnSync(command, args, { cwd: ROOT, stdio: "inherit" }).status;
const python = path.join(ROOT, ".venv", "Scripts", "python.exe");
process.exit(run(python, "tests/test_components.py") || run(process.execPath, "tests/web/e2e.mjs") ? 1 : 0);
