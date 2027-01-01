import { api, hub, state } from "./hub.js";
import { positions, summarize } from "./throughput.js";

const $ = (id) => document.getElementById(id);
const SVG = "http://www.w3.org/2000/svg";
const SIZES = [[1, 0.17], [1, 0.07], [0.5, 0.07]]; // 円の直径と的の大きさ。描ける幅に対する割合
const DEVICES = { trackball: "トラックボール", other: "ほかのマウス", mixed: "両方を使った" };
let run = null;

function node(tag, attributes, parent) {
  const made = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(attributes)) made.setAttribute(k, v);
  parent.append(made);
  return made;
}

export function table(head, rows) {
  const made = document.createElement("table");
  const line = (cells, tag, parent) => {
    const row = parent.insertRow();
    for (const cell of cells) row.append(Object.assign(document.createElement(tag), { textContent: cell }));
  };
  line(head, "th", made.createTHead());
  const body = made.createTBody();
  rows.forEach((row) => line(row, "td", body));
  return made;
}

// 1回分。押した位置を全部集めて返す。途中でやめたら null
function play(label) {
  return new Promise((resolve) => {
    const field = $("targets"), trials = [];
    const full = Math.min(field.clientWidth, field.clientHeight) * 0.8;
    const center = { x: field.clientWidth / 2, y: field.clientHeight / 2 };
    let group = 0, index = 0, last = null, at = 0, circles = [];

    const draw = () => {
      field.replaceChildren();
      const [distance, size] = SIZES[group];
      circles = positions(full * distance).map(({ x, y }) => ({ x: x + center.x, y: y + center.y }));
      circles.slice(0, -1).forEach(({ x, y }) => node("circle", { class: "target", cx: x, cy: y, r: full * size / 2 }, field));
      node("circle", { class: "target now", cx: circles[index].x, cy: circles[index].y, r: full * size / 2 }, field);
      $("aimGuide").textContent = `${label}青い的を、速く正確に押してください。残り ${SIZES.length * circles.length - group * circles.length - index} 個`;
    };
    const end = (result) => {
      field.removeEventListener("pointerdown", press);
      field.replaceChildren();
      run = null;
      resolve(result);
    };
    const press = (event) => {
      const box = field.getBoundingClientRect(), now = event.timeStamp;
      const click = { x: event.clientX - box.left, y: event.clientY - box.top };
      const target = circles[index], radius = full * SIZES[group][1] / 2;
      if (last) trials.push({ from: last, to: target, click, ms: now - at, group, hit: Math.hypot(click.x - target.x, click.y - target.y) <= radius });
      last = click;
      at = now;
      if (++index === circles.length) {
        index = 0;
        last = null; // 大きさが変わる最初の1個は、数に入れない
        if (++group === SIZES.length) return end(trials);
      }
      draw();
    };
    field.addEventListener("pointerdown", press);
    run = { stop: () => end(null) };
    draw();
  });
}

const used = (s) => Object.values(s.days).reduce(([a, b], d) => [a + d.trackball_seconds, b + d.other_seconds], [0, 0]);

// 1回やって、どのマウスで動かしたかを常駐ソフトの記録から決め、残す
async function measure(label, speed) {
  const before = hub && used(await state());
  const trials = await play(label);
  if (!trials) return null;
  const result = summarize(trials);
  if (hub) {
    const after = used(await state());
    const mine = after[0] - before[0], other = after[1] - before[1];
    result.device = mine > 4 * other ? "trackball" : other > 4 * mine ? "other" : "mixed";
    result.speed = speed;
    await api("aim", result);
  }
  return result;
}

const row = (name, r) => [name, r.throughput.toFixed(1), `${r.errors.toFixed(0)}%`, `${r.seconds.toFixed(2)}秒`];
const HEAD = ["", "速さと正確さ", "外した", "1個あたり"];

function busy(on) {
  $("aimStart").textContent = on ? "やめる" : "的当てを始める";
  $("speedStart").disabled = on;
}

function idle(text = "円に並んだ的を、30個押します。速さと正確さを1つの数にします。大きいほど、速く正確に指せています。") {
  busy(false);
  $("aimGuide").textContent = text;
}

$("aimStart").addEventListener("click", async () => {
  if (run) return run.stop();
  $("aimResult").replaceChildren();
  busy(true);
  try {
    const now = hub && await state();
    const result = await measure("", now?.values?.[1] ?? 100);
    if (result) $("aimResult").append(table(HEAD, [row(result.device ? DEVICES[result.device] : "今回", result)]));
    idle(result ? "もう一度押すと、続けて測れます。" : undefined);
  } catch (error) { idle(error.message); }
});

$("speedStart").addEventListener("click", async () => {
  const values = (await state())?.values;
  if (!values) return idle("トラックボールをつないでから、もう一度押してください。");
  const original = values[1];
  const speeds = [0.75, 1, 1.35].map((k) => Math.min(400, Math.max(20, Math.round(original * k / 5) * 5)));
  const order = speeds.map((speed) => [Math.random(), speed]).sort((a, b) => a[0] - b[0]).map(([, speed]) => speed);
  const back = () => api("send", { line: `speed ${original}` }).catch(() => {});
  const results = new Map();
  $("aimResult").replaceChildren();
  busy(true);
  addEventListener("pagehide", back);
  let message;
  try {
    for (const [i, speed] of order.entries()) {
      await api("send", { line: `speed ${speed}` });
      const result = await measure(`${i + 1}/3回目。`, speed);
      if (!result) break;
      results.set(speed, result);
    }
  } catch (error) { message = error.message; }
  removeEventListener("pagehide", back);
  await back();
  if (results.size < 3) return idle(message ?? `途中でやめました。速さは ${original}% のままです。`);
  const best = speeds.reduce((a, b) => (results.get(b).throughput > results.get(a).throughput ? b : a));
  $("aimResult").append(table(HEAD, speeds.map((speed) => row(`${speed}%`, results.get(speed)))));
  if ([...results.values()].some((r) => r.device !== "trackball")) return idle("ほかのマウスも動いていたので、速さは選べません。トラックボールだけでやり直してください。");
  if (best !== original) {
    const use = Object.assign(document.createElement("button"), { className: "plain", textContent: `速さを ${best}% にする` });
    use.addEventListener("click", async () => {
      try { await api("send", { line: `speed ${best}` }); use.remove(); idle(`${best}% にしました。`); } catch (error) { idle(error.message); }
    });
    $("aimResult").append(use);
  }
  idle(`いちばん良かったのは ${best}% です。1回ずつの結果なので、差が小さい時は、もう一度比べてください。`);
});

document.addEventListener("pagechange", () => { if ($("aim").hidden) run?.stop(); });
idle();
