// node web/test_throughput.mjs
import assert from "node:assert/strict";
import { positions, summarize, TARGETS } from "./throughput.js";

// 9個の的を1回ずつ通り、最初の的へ戻る。どの移動も同じ長さになる
const p = positions(300);
assert.equal(new Set(p.slice(0, -1).map(({ x, y }) => `${x.toFixed(3)},${y.toFixed(3)}`)).size, TARGETS);
assert.deepEqual(p[0], p[TARGETS]);
const lengths = p.slice(1).map((q, i) => Math.hypot(q.x - p[i].x, q.y - p[i].y));
lengths.forEach((length) => assert.ok(Math.abs(length - lengths[0]) < 1e-9));

// 手で計算できる例。300 動いて、押した位置のずれは -10, 0, 10（標準偏差 10）、1個 0.5秒
const trial = (off, ms = 500, hit = true) => ({ from: { x: 0, y: 0 }, to: { x: 300, y: 0 }, click: { x: 300 + off, y: 7 }, ms, hit, group: 0 });
const result = summarize([trial(-10), trial(0), trial(10, 500, false)]);
assert.ok(Math.abs(result.throughput - Math.log2(300 / 41.33 + 1) / 0.5) < 1e-9);
assert.ok(Math.abs(result.errors - 100 / 3) < 1e-9);
// 速くても、ばらつきが大きければ数は上がらない
assert.ok(summarize([trial(-90, 400), trial(0, 400), trial(90, 400)]).throughput < result.throughput);
console.log("ok");
