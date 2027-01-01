// 常駐ソフトが出しているページなら hub に今の状態が入る。ほかの場所に置いた見本では null
async function read() {
  try {
    const answer = await fetch("/api/state");
    return answer.ok ? await answer.json() : null;
  } catch {
    return null;
  }
}

export const hub = await read();
export const state = read;

export async function api(name, body) {
  const answer = await fetch(`/api/${name}`, { method: "POST", headers: { "X-Trackball": "1" }, body: JSON.stringify(body), keepalive: true });
  if (!answer.ok) throw new Error((await answer.json()).error);
}
