// 的当ての速さと正確さを、Soukoreff & MacKenzie (2004) の方法で1つの数（ビット/秒）にする。
// 出典と、論文と違う所は docs/references.md の [1]
// 実際に押した位置のばらつきから的の大きさを決め直すので、雑に速く押しても数は上がらない。

export const TARGETS = 9;

// 円の上の的を、ほぼ向かい側へ交互に移る順番で返す
export function positions(distance) {
  return Array.from({ length: TARGETS + 1 }, (_, i) => {
    const turn = 2 * Math.PI * ((i * 5) % TARGETS) / TARGETS;
    return { x: distance / 2 * Math.sin(turn), y: -distance / 2 * Math.cos(turn) };
  });
}

const mean = (values) => values.reduce((a, b) => a + b, 0) / values.length;

// trials: [{ from, to, click, ms, hit, group }]。from は前に実際に押した位置
export function summarize(trials) {
  const groups = Map.groupBy ? [...Map.groupBy(trials, (t) => t.group).values()]
    : [...new Set(trials.map((t) => t.group))].map((g) => trials.filter((t) => t.group === g));
  const each = groups.map((group) => {
    const rows = group.map(({ from, to, click }) => {
      const length = Math.hypot(to.x - from.x, to.y - from.y);
      const off = ((click.x - to.x) * (to.x - from.x) + (click.y - to.y) * (to.y - from.y)) / length;
      return { off, distance: length + off };
    });
    const center = mean(rows.map((row) => row.off));
    const spread = Math.sqrt(rows.reduce((a, row) => a + (row.off - center) ** 2, 0) / (rows.length - 1));
    const width = Math.max(1, 4.133 * spread);
    return Math.log2(mean(rows.map((row) => row.distance)) / width + 1) / (mean(group.map((t) => t.ms)) / 1000);
  });
  return {
    throughput: mean(each),
    errors: 100 * trials.filter((t) => !t.hit).length / trials.length,
    seconds: mean(trials.map((t) => t.ms)) / 1000,
  };
}
