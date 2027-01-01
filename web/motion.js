// firmware/src/motion.c と同じ計算。test.mjs で、両方が同じ値になることを確かめている
const ONE = 16384;
const ALIGN_COUNTS = 300;
const SNAP_DEGREES = 7;

const sin = (deg) => Math.round(Math.sin((deg * Math.PI) / 180) * ONE);
const cos = (deg) => sin(deg + 90);

export function rotate(rest, angle, percent, x, y) {
  const c = cos(angle), s = sin(angle);
  rest.x += Math.trunc(((x * c - y * s) * percent) / 100);
  rest.y += Math.trunc(((x * s + y * c) * percent) / 100);
  const out = [Math.trunc(rest.x / ONE), Math.trunc(rest.y / ONE)];
  rest.x -= out[0] * ONE;
  rest.y -= out[1] * ONE;
  return out;
}

export function align(sum, x, y) {
  sum.x += x;
  sum.y += y;
  if (sum.x ** 2 + sum.y ** 2 < ALIGN_COUNTS ** 2) return null;
  let direction = 0, best = -Infinity;
  for (let deg = 0; deg < 360; deg++) {
    const dot = sum.x * cos(deg) + sum.y * sin(deg);
    if (dot > best) [best, direction] = [dot, deg];
  }
  const angle = (270 - direction + 360) % 360;
  const nearest = Math.floor((angle + 45) / 90) * 90;
  return Math.abs(angle - nearest) <= SNAP_DEGREES ? nearest % 360 : angle;
}
