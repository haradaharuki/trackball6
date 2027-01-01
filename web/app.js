import { rotate, upAngle } from "./motion.js";
import { api, hub } from "./hub.js";

const $ = (id) => document.getElementById(id);
const SVG = "http://www.w3.org/2000/svg";
const BOUNCE_MS = 30; // 人が続けて押すには短すぎる間隔
const COUNTS_PER_PX = 3;

// USB を右に置いて上から見た形。単位は mm、球の中心が原点
const KEYS = [
  ["左クリック", -66, 1, 20, 15], ["右クリック", -66, -16, 20, 15],
  ["戻る", -45, 1, 31, 16], ["進む", -45, -17, 31, 16],
  ["操作", 14, 1, 31, 16], ["スクロール", 14, -17, 31, 16],
];

const state = { body: 0, angle: 0, speed: 100, scroll: 100, aligning: false };
let port = null, writer = null;
let rest = { x: 0, y: 0 }, sum = { x: 0, y: 0 };
const cursor = { x: 0.5, y: 0.5 };
const roll = { x: 0, y: 0 };
const released = [];
let alignTimer;

/* ---- 図 ---- */

const make = (tag, attributes, parent) => {
  const node = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(attributes)) node.setAttribute(k, v);
  parent.append(node);
  return node;
};
const turning = make("g", {}, $("body"));
make("rect", { class: "case", x: -67.5, y: -17.7, width: 135, height: 35.4, rx: 3 }, turning);
make("rect", { class: "case", x: 67, y: -4, width: 5, height: 8 }, turning);
const keys = KEYS.map(([, x, y, width, height]) => make("rect", { class: "key", x, y, width, height, rx: 1.5 }, turning));
const labels = KEYS.map(([name]) => {
  const text = make("text", { class: "label" }, turning);
  text.textContent = name;
  return text;
});
make("circle", { class: "case", r: 16 }, turning);
const ball = make("circle", { class: "ball", r: 12.5, tabindex: 0, role: "button", "aria-label": "球。ドラッグか矢印キーで転がす" }, $("body"));
const marks = [[-6, -5], [5, -7], [7, 5], [-4, 7], [0, 0]].map(([x, y]) => ({ x, y, node: make("circle", { class: "mark", r: 1.2 }, $("body")) }));

function draw() {
  const shown = port ? state.angle : state.body;
  turning.setAttribute("transform", `rotate(${shown})`);
  KEYS.forEach(([, x, y, width, height], i) => labels[i].setAttribute("transform", `translate(${x + width / 2} ${y + height / 2}) rotate(${-shown})`));
  for (const mark of marks) {
    const wrap = (v) => ((v + 12) % 24 + 24) % 24 - 12;
    const x = wrap(mark.x + roll.x), y = wrap(mark.y + roll.y);
    mark.node.setAttribute("cx", x);
    mark.node.setAttribute("cy", y);
    mark.node.style.visibility = Math.hypot(x, y) < 11 ? "visible" : "hidden";
  }
  const screen = $("screen");
  $("cursor").style.transform = `translate(${cursor.x * (screen.clientWidth - 18)}px, ${cursor.y * (screen.clientHeight - 26)}px)`;
  $("bodyAngle").value = state.body;
  $("bodyOut").textContent = `${state.body}°`;
  for (const [name, unit] of [["angle", "°"], ["speed", "%"], ["scroll", "%"]]) {
    $(name).value = state[name];
    $(name + "Out").textContent = state[name] + unit;
  }
  $("align").disabled = state.aligning;
}

function guide() {
  $("guide").textContent = state.aligning
    ? "球を、画面の上へ2、3回転がして、手を止めてください。"
    : port ? "向きを変えて置いたら、ボタンを押して球を上へ転がしてください。"
    : Math.abs(((state.angle - state.body + 540) % 360) - 180) > 7
      ? "このまま球をドラッグすると、カーソルがずれて動きます。下のボタンで直せます。"
      : "向きが合っています。球をドラッグすると、同じ向きにカーソルが動きます。";
}

/* ---- 動き ---- */

// センサーが読んだ動きから、カーソルを動かす
function sensed(x, y) {
  if (!port && state.aligning) {
    sum.x += x;
    sum.y += y;
    waitForPause(700);
    return draw();
  }
  const [dx, dy] = rotate(rest, state.angle, state.speed, x, y);
  const clamp = (v) => Math.min(1, Math.max(0, v));
  cursor.x = clamp(cursor.x + dx / 1600);
  cursor.y = clamp(cursor.y + dy / 900);
  draw();
}

// 球が止まったら、それまでの合計で向きを決める
function waitForPause(ms) {
  clearTimeout(alignTimer);
  alignTimer = setTimeout(() => {
    if (port) return;
    const angle = upAngle(sum);
    if (angle === null && (sum.x || sum.y)) {
      sum = { x: 0, y: 0 };
      return waitForPause(10000);
    }
    Object.assign(state, { angle: angle ?? state.angle, aligning: false });
    guide();
    draw();
  }, ms);
}

// 見本の球を画面上で (x, y) px 転がす。センサーは本体と一緒に回っている
function rollBy(x, y) {
  if (port) return;
  roll.x += x / 4;
  roll.y += y / 4;
  sensed(...rotate({ x: 0, y: 0 }, (360 - state.body) % 360, 100, Math.round(x * COUNTS_PER_PX), Math.round(y * COUNTS_PER_PX)));
}

ball.addEventListener("pointerdown", (event) => ball.setPointerCapture(event.pointerId));
ball.addEventListener("pointermove", (event) => {
  if (ball.hasPointerCapture(event.pointerId)) rollBy(event.movementX, event.movementY);
});
ball.addEventListener("keydown", (event) => {
  const step = { ArrowUp: [0, -12], ArrowDown: [0, 12], ArrowLeft: [-12, 0], ArrowRight: [12, 0] }[event.key];
  if (!step) return;
  event.preventDefault();
  rollBy(...step);
});

/* ---- 操作 ---- */

$("bodyAngle").addEventListener("input", (event) => { state.body = +event.target.value; guide(); draw(); });
for (const name of ["angle", "speed", "scroll"]) {
  $(name).addEventListener("input", (event) => { state[name] = +event.target.value; guide(); draw(); });
  $(name).addEventListener("change", () => send(`${name} ${state[name]}`));
}
$("align").addEventListener("click", () => {
  if (port) return send("align");
  sum = { x: 0, y: 0 };
  state.aligning = true;
  waitForPause(10000);
  guide();
  draw();
  ball.focus();
});

/* ---- 実物 ---- */

const send = (line) => port === "hub"
  ? api("send", { line }).catch((error) => { $("status").textContent = error.message; })
  : writer?.write(new TextEncoder().encode(line + "\n")).catch(() => {});
function received(line) {
  const [kind, ...rest_] = line.split(" ");
  const n = rest_.map(Number);
  if (kind === "link") {
    port = n[0] ? "hub" : null;
    state.aligning = false;
    return showMode();
  }
  if (kind === "values") {
    [state.angle, state.speed, state.scroll] = n;
    state.aligning = false;
  } else if (kind === "align") {
    state.aligning = rest_[0] !== "failed";
  } else if (kind === "move") {
    roll.x += n[0] / 12;
    roll.y += n[1] / 12;
    return state.aligning ? draw() : sensed(...n);
  } else if (kind === "key") {
    const [index, down] = n, now = performance.now();
    if (down && now - (released[index] ?? -Infinity) < BOUNCE_MS) {
      $("bounce").textContent = `${KEYS[index][0]}が、1回で2回届きました。`;
    }
    if (!down) released[index] = now;
    keys[index].classList.toggle("down", Boolean(down));
    keys[index].classList.add("seen");
    labels[index].classList.add("seen");
    return;
  }
  guide();
  draw();
}

function showMode() {
  document.querySelectorAll(".real").forEach((node) => { node.hidden = !port; });
  document.querySelectorAll(".demo").forEach((node) => { node.hidden = Boolean(port); });
  $("status").textContent = port ? "つながっています" : hub ? "トラックボールが抜けています" : "実物がなくても試せます";
  $("connect").textContent = port ? "切る" : "実物につなぐ";
  guide();
  draw();
}

async function connect() {
  let opened;
  try {
    opened = await navigator.serial.requestPort({ filters: [{ usbVendorId: 0x1d50, usbProductId: 0x615e }] });
  } catch {
    return; // 選ばずに閉じた
  }
  try {
    await opened.open({ baudRate: 115200 });
  } catch {
    $("status").textContent = "つなげません。常駐ソフトが動いていたら、止めてからもう一度押してください。";
    return;
  }
  port = opened;
  writer = port.writable.getWriter();
  keys.forEach((key, i) => { key.classList.remove("seen", "down"); labels[i].classList.remove("seen"); });
  $("bounce").textContent = "";
  showMode();
  send("get");
  send("watch 1");

  const reader = port.readable.getReader();
  connect.reader = reader;
  const decoder = new TextDecoder();
  let text = "";
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      const lines = (text + decoder.decode(value, { stream: true })).split("\n");
      text = lines.pop();
      lines.forEach(received);
    }
  } catch { /* USB が抜けた */ }
  reader.releaseLock();
  writer.releaseLock();
  await port.close().catch(() => {});
  port = writer = null;
  state.aligning = false;
  state.body = state.angle;
  showMode();
}

$("connect").addEventListener("click", async () => {
  if (!port) return connect();
  await send("watch 0");
  connect.reader.cancel();
});
if (hub || !("serial" in navigator)) $("connect").hidden = true;

/* ---- 常駐ソフトごしにつなぐ ---- */

let events = null;
function follow() {
  const wanted = hub && !$("settings").hidden && !document.hidden;
  if (wanted && !events) {
    events = new EventSource("/api/events");
    events.onmessage = (event) => received(event.data);
    events.onerror = () => { port = null; showMode(); $("status").textContent = "常駐ソフトが止まっています"; };
  } else if (!wanted && events) {
    events.close();
    events = null;
  }
}
document.addEventListener("visibilitychange", follow);
document.addEventListener("pagechange", follow);

if (hub) {
  port = hub.connected ? "hub" : null;
  if (hub.values) [state.angle, state.speed, state.scroll] = hub.values;
  let places = hub.places;
  const show = () => {
    $("places").replaceChildren(...places.map((place, i) => {
      const item = document.createElement("li"), use = document.createElement("button"), remove = document.createElement("button");
      use.type = remove.type = "button";
      use.className = remove.className = "plain";
      use.textContent = `${place.name}にする`;
      use.addEventListener("click", async () => { for (const name of ["angle", "speed", "scroll"]) await send(`${name} ${place[name]}`); });
      remove.textContent = "消す";
      remove.setAttribute("aria-label", `${place.name}を消す`);
      remove.addEventListener("click", () => save(places.filter((_, n) => n !== i)));
      item.append(use, remove);
      return item;
    }));
  };
  const save = async (next) => {
    try { await api("places", { places: next }); places = next; show(); } catch (error) { $("status").textContent = error.message; }
  };
  $("placeForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const name = $("placeName").value.trim();
    const { angle, speed, scroll } = state;
    await save([...places.filter((place) => place.name !== name), { name, angle, speed, scroll }]);
    event.target.reset();
  });
  show();
  showMode();
}
addEventListener("resize", draw);
state.body = 35;
showMode();
