/*
 * 球の動きの計算。Zephyr に頼らないので、PC でも試せる。
 * 座標は画面と同じで、x は右、y は下が正。
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/* 800cpi で約 1cm。これより短い動きでは、向きを決めない */
#define MOTION_ALIGN_COUNTS 300
/* 90 度ごとの向きに近ければ、そこにそろえる */
#define MOTION_SNAP_DEGREES 7
/* 800cpi で約 8mm 転がすと、操作が出る。ふだんの 1 回の転がしは約 760 カウント */
#define MOTION_GESTURE_COUNTS 250

/* 1 カウントに満たない分。捨てずに次へ回す */
struct motion_rest {
    int64_t x, y;
};

struct motion_sum {
    int32_t x, y;
};

enum motion_direction { MOTION_NONE, MOTION_LEFT, MOTION_RIGHT, MOTION_UP, MOTION_DOWN };

/* angle 度回し、percent % の速さにする */
void motion_rotate(struct motion_rest *rest, int angle, int percent, int32_t *x, int32_t *y);

/* 上へ転がした動きの合計から、本体の角度（0〜359）を返す。短すぎたら -1 */
int motion_up_angle(const struct motion_sum *sum);

struct motion_stroke {
    struct motion_sum sum;
    bool done;
};

/* ひと転がしで操作を 1 回だけ出す。ななめで、どの向きか決められない間は出さない。
 * 球が止まったら、呼ぶ側が stroke を 0 に戻す */
enum motion_direction motion_gesture(struct motion_stroke *stroke, int32_t x, int32_t y);

/* PC から届く 1 行の命令 */
enum command_type {
    COMMAND_UNKNOWN,
    COMMAND_GET,
    COMMAND_ALIGN,
    COMMAND_HOST,
    COMMAND_ANGLE,
    COMMAND_SPEED,
    COMMAND_SCROLL,
    COMMAND_WATCH,
};

struct command {
    enum command_type type;
    int value;
};

struct command command_parse(const char *line);
