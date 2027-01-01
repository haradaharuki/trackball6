import { table } from "./aim.js";
import { api, hub, state } from "./hub.js";

const $ = (id) => document.getElementById(id);
const PAGES = hub ? ["settings", "aim", "gestures", "record"] : ["settings", "aim"];
const ORDER = ["up", "left", "right", "down"];
let gestures = hub?.gestures;

function turn() {
  const wanted = location.hash.slice(1), page = PAGES.includes(wanted) ? wanted : "settings";
  for (const name of PAGES) $(name).hidden = name !== page;
  document.querySelectorAll("nav a").forEach((link) => {
    if (link.hash === `#${page}`) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
  document.dispatchEvent(new Event("pagechange"));
  if (page === "record") showRecord();
}

/* ---- 操作 ---- */

const title = (app) => (app === "default" ? "ふだん" : app.replace(/\.exe$/, ""));

function showApp() {
  const app = $("app").value, current = { ...(app in gestures ? gestures[app] : {}) };
  for (const direction of ORDER) {
    const select = $("gestureForm").elements[direction];
    const choices = [...hub.actions];
    const now = current[direction];
    if (now && !choices.some((a) => a.send === now.send)) choices.push(now);
    const empty = app === "default" ? "何もしない" : "「ふだん」と同じ";
    select.replaceChildren(new Option(empty, ""), ...choices.map((a) => new Option(a.name, a.send)));
    select.value = now?.send ?? "";
  }
  $("gestureReset").hidden = app === "default" || !(app in gestures);
  $("gestureNote").textContent = "";
}

async function save(actions) {
  const app = $("app").value;
  try {
    await api("gesture", { app, actions });
    gestures = (await state()).gestures;
    showApp();
    $("gestureNote").textContent = "保存しました。";
  } catch (error) { $("gestureNote").textContent = error.message; }
}

/* ---- 記録 ---- */

const DEVICES = { trackball: "トラックボール", other: "ほかのマウス", mixed: "両方を使った" };
const empty = (text) => Object.assign(document.createElement("p"), { textContent: text });

async function showRecord() {
  const now = await state();
  if (!now) return $("days").replaceChildren(empty("常駐ソフトが止まっています。"));
  $("problems").replaceChildren(...now.problems.map(empty));
  const days = Object.entries(now.days).sort().reverse().slice(0, 14);
  $("days").replaceChildren(days.length ? table(["日", "トラックボール", "マウス全体のうち"], days.map(([day, d]) => [
    day, `${Math.round(d.trackball_seconds / 60)}分`,
    `${Math.round(100 * d.trackball_seconds / Math.max(1, d.trackball_seconds + d.other_seconds))}%`])) : empty("球を動かすと、ここに残ります。"));
  // 同じマウスと速さの分をまとめる
  const groups = new Map();
  for (const aim of now.aims.filter((a) => a.device !== "mixed")) {
    const name = aim.device === "trackball" ? `${DEVICES.trackball} ${aim.speed}%` : DEVICES.other;
    groups.set(name, [...(groups.get(name) ?? []), aim]);
  }
  const mean = (list, key) => list.reduce((a, item) => a + item[key], 0) / list.length;
  $("aims").replaceChildren(groups.size ? table(["", "速さと正確さ", "外した", "回数"], [...groups].map(([name, list]) => [
    name, mean(list, "throughput").toFixed(1), `${mean(list, "errors").toFixed(0)}%`, String(list.length)])) : empty("的当てをすると、ここに残ります。"));
}

if (hub) {
  document.querySelectorAll(".hub").forEach((node) => { node.hidden = false; });
  const apps = [...new Set([...Object.keys(gestures), ...hub.apps])].filter((app) => app.endsWith(".exe")).sort();
  $("app").replaceChildren(...["default", ...apps].map((app) => new Option(title(app), app)));
  $("app").addEventListener("change", showApp);
  $("gestureForm").addEventListener("submit", (event) => {
    event.preventDefault();
    const chosen = ORDER.map((d) => [d, event.target.elements[d].value]).filter(([, send]) => send);
    save(Object.fromEntries(chosen));
  });
  $("gestureReset").addEventListener("click", () => save({}));
  showApp();
}
addEventListener("hashchange", turn);
turn();
