# 参考文献と、既にあるもの

2027-01-01 に原文を読んで確かめた。読めていないものは、そう書いた。

## 論文

**[1]** R. W. Soukoreff and I. S. MacKenzie, "Towards a standard for pointing device evaluation: Perspectives on 27 years of Fitts' law research in HCI," *International Journal of Human-Computer Studies*, vol. 61, pp. 751–789, 2004. [本文](https://www.yorku.ca/mack/ijhcs2004.html)

- 使った所：[的当ての計算](../web/throughput.js)。押した位置の標準偏差の 4.133 倍を的の幅とみなし、実際に動いた距離の平均を使う
- 違う所：論文は、条件ごとに15〜25回くり返すことを勧めている。この的当ては1条件9回なので、ばらつきが大きい。的の難しさは約2.8〜3.9ビットで、論文が勧める2〜8ビットの一部しか試していない

**[2]** I. S. MacKenzie, T. Kauppinen, and M. Silfverberg, "Accuracy measures for evaluating computer pointing devices," *Proc. CHI 2001*, pp. 9–16, 2001. [doi:10.1145/365024.365028](https://doi.org/10.1145/365024.365028)、[本文](https://www.yorku.ca/mack/CHI01.htm)

- 使った所：[的当ての結果](../README.md#自分に合う設定を測って選ぶ)と比べる値。12人の平均で、マウスが 4.9、トラックボールが 3.0 ビット/秒

**[3]** G. Casiez, D. Vogel, R. Balakrishnan, and A. Cockburn, "The impact of control-display gain on user performance in pointing tasks," *Human–Computer Interaction*, vol. 23, no. 3, pp. 215–250, 2008. [doi:10.1080/07370020802278163](https://doi.org/10.1080/07370020802278163)

- 使った所：カーソルの速さの結果と比べる
- 違う所：論文のマウスの実験では、遅くしすぎると成績が急に落ち、速くしてもあまり落ちなかった。この的当てでは、速いほど外した。装置も人数も違い、Windows のポインターの加速も入ったままなので、理由は分かっていない

**[4]** G. Kurtenbach and W. Buxton, "User learning and performance with marking menus," *Proc. CHI '94*, pp. 258–264, 1994. [doi:10.1145/191666.191759](https://doi.org/10.1145/191666.191759)、[本文](https://billbuxton.com/MMUserLearn.html)

- 近い所：「操作」を押してすぐ転がせば実行し、待てば図が出る。論文のメニューも、押して約1/3秒待つと表示され、待たずに線を引けばそのまま選べる
- この操作は、使っていてキーの場所を思い出しにくかったことから作った。論文は、作ったあとに見つけた

## 規格と、部品の資料

**[5]** ISO 9241-411。入力機器の評価方法の規格。有料のため原文は読んでいない。計算は [1] に従った。

**[6]** PixArt Imaging, *PMW3610DM-SUDU Low Power Laser Mouse Sensor Data Sheet*。

- 使った所：[レンズと球の距離](decisions/0001-sensor.md)。6ページに、標準 2.4mm、範囲 2.2〜2.6mm とある

**[7]** [badjeff/zmk-pmw3610-driver](https://github.com/badjeff/zmk-pmw3610-driver/blob/5c5af40de4d8cdf55dc63c4c5907af1e52da6a95/src/pmw3610.c)

- 使った所：[動きが消えていた原因](../measurements/README.md)を、コードから調べた

**[8]** [Raw Input](https://learn.microsoft.com/en-us/windows/win32/inputdev/raw-input)、Microsoft。計測と使った時間の記録で、どのマウスが動いたかを見分けるために使った。

**[9]** [Web Serial API](https://wicg.github.io/serial/)、WICG。ブラウザと本体を直接つなぐために使った。

## 向きを変える、既にあるもの

| もの | 角度の決め方 | 動く場所 | trackball6 との違い |
|---|---|---|---|
| **[10]** [Whisker](https://github.com/MrAshRhodes/whisker/blob/fc4295128bb79d15e224c123cb13961dfb870842/README.md) | 球を1回ずつ、3回以上転がす。数字でも入れられる | macOS のソフト | 考え方は同じで、先に公開されていた。trackball6 は本体の中で計算し、角度も本体が覚えるので、つなぐ PC にソフトが要らない |
| **[11]** [zmk-input-processor-rotate](https://github.com/nlazcani/zmk-input-processor-rotate) | 数字で決める | 本体 | 転がして決められない |
| **[12]** [zmk-input-processor-rotate-plane](https://github.com/efogdev/zmk-input-processor-rotate-plane) | 数字で決める | 本体 | 転がして決められない |

転がして決め、本体だけで動くものは、調べた範囲では見つかっていない。Web と GitHub を検索しただけで、特許は網羅していない。
