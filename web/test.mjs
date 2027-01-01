// test_motion --cases が出した表を標準入力から読み、motion.js の値と比べる
import { readFileSync } from "node:fs";
import { rotate, align } from "./motion.js";

const rest = { x: 0, y: 0 };
let count = 0, wrong = 0;
for (const line of readFileSync(0, "utf8").trim().split(/\r?\n/)) {
  const [kind, ...n] = line.split(" ");
  const v = n.map(Number);
  const got = kind === "rotate" ? rotate(rest, ...v.slice(0, 4)).join() : String(align({ x: 0, y: 0 }, v[0], v[1]) ?? -1);
  const want = kind === "rotate" ? v.slice(4).join() : String(v[2]);
  count++;
  if (got !== want) { wrong++; console.log(`${line} -> ${got}`); }
}
console.log(`${count} cases, ${wrong} different`);
process.exit(wrong || !count ? 1 : 0);
