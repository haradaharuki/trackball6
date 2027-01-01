/*
 * 球の動きの計算。Zephyr に頼らないので、PC でも試せる。
 * 座標は画面と同じで、x は右、y は下が正。
 */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/* 800cpi で約 1cm 転がすと、向きが決まる */
#define MOTION_ALIGN_COUNTS 300
/* 90 度ごとの向きに近ければ、そこにそろえる */
#define MOTION_SNAP_DEGREES 7
/* 800cpi で約 6mm 転がすと、操作が1回出る */
#define MOTION_GESTURE_COUNTS 200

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

/* 上へ転がした動きを足していき、向きが決まったら角度（0〜359）、まだなら -1 を返す */
int motion_align(struct motion_sum *sum, int32_t x, int32_t y);

enum motion_direction motion_gesture(struct motion_sum *sum, int32_t x, int32_t y);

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
