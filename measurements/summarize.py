"""record.py の CSV から、レポート間隔をまとめて表と図にする。

    python summarize.py data

data には before_slow.csv、after_slow.csv のような名前で置く。
"""
import csv
import math
import statistics
import sys
from pathlib import Path

PAUSE = 0.1  # これより長くあいたら、球が止まっていたとみなして除く


def load(path):
    with open(path, encoding="utf-8") as f:
        return [(float(r["seconds"]), int(r["dx"]), int(r["dy"])) for r in csv.DictReader(f)]


def intervals(rows):
    """動き続けている間の、レポートどうしの間隔（ミリ秒）"""
    gaps = (b[0] - a[0] for a, b in zip(rows, rows[1:]))
    return [g * 1000 for g in gaps if g < PAUSE]


def jump_after_gap(rows):
    """間隔が約 16ms あいた直後の移動量が、前後 2 回ずつの平均の何倍か

    1 回分の動きが遅れて届いたなら約 2 倍、消えたなら約 1 倍になる。
    前後の間隔が 7〜9ms でそろっている所だけを使う。
    """
    gaps = [0] + [(b[0] - a[0]) * 1000 for a, b in zip(rows, rows[1:])]
    moves = [math.hypot(dx, dy) for _, dx, dy in rows]
    ratios = []
    for i in range(3, len(rows) - 2):
        around = [i - 2, i - 1, i + 1, i + 2]
        if 14.5 <= gaps[i] < 17 and all(7 <= gaps[j] < 9 for j in around):
            usual = statistics.mean(moves[j] for j in around)
            if usual >= 5:
                ratios.append(moves[i] / usual)
    return ratios


def percentile(values, p):
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(len(ordered) * p / 100))]


def main(folder):
    names = [("slow", "ゆっくり"), ("normal", "ふだん"), ("fast", "速く")]
    print("| 動かし方 | 版 | 回数 | 中央値 | 平均 | 95% | 99% | 12ms 超の割合 |")
    print("|---|---|---|---|---|---|---|---|")
    series = {}
    for key, label in names:
        for when, version in (("before", "前"), ("after", "後")):
            gaps = intervals(load(folder / f"{when}_{key}.csv"))
            series[key, when] = gaps
            late = 100 * sum(g > 12 for g in gaps) / len(gaps)
            print(f"| {label} | {version} | {len(gaps)} | {statistics.median(gaps):.1f}ms | "
                  f"{statistics.mean(gaps):.1f}ms | {percentile(gaps, 95):.1f}ms | "
                  f"{percentile(gaps, 99):.1f}ms | {late:.1f}% |")
    print()
    for when, version in (("before", "前"), ("after", "後")):
        rows = load(folder / f"{when}_still.csv")
        print(f"手を離した 30 秒間に届いた動き（{version}）：{len(rows)} 回")

    for key, label in names:
        ratios = jump_after_gap(load(folder / f"before_{key}.csv"))
        print(f"約 16ms あいた直後の移動量（前、{label}）：前後の {statistics.median(ratios):.2f} 倍、"
              f"{len(ratios)} か所")

    import matplotlib.pyplot as plt
    plt.rcParams["font.family"] = "Meiryo"
    fig, axes = plt.subplots(1, 3, figsize=(11, 3.4), sharey=True)
    for ax, (key, label) in zip(axes, names):
        for when, version, color in (("before", "前", "#9ca3af"), ("after", "後", "#1d4ed8")):
            gaps = sorted(series[key, when])
            ax.plot(gaps, [100 * (i + 1) / len(gaps) for i in range(len(gaps))],
                    color=color, linewidth=2, label={"前": "設定を変える前", "後": "設定を変えた後"}[version])
        ax.set_title(label)
        ax.set_xlim(0, 25)
        ax.set_xlabel("レポート間隔（ms）")
        ax.grid(color="#e5e7eb")
        ax.spines[["top", "right"]].set_visible(False)
    axes[0].set_ylabel("この間隔以下の割合（%）")
    axes[0].legend(frameon=False)
    fig.tight_layout()
    fig.savefig(folder.parent / "report-interval.png", dpi=150)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
