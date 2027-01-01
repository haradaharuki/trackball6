#include "motion.h"

#include <stdlib.h>
#include <string.h>

#ifndef MAX
#define MAX(a, b) ((a) > (b) ? (a) : (b))
#define MIN(a, b) ((a) < (b) ? (a) : (b))
#endif

/* sin の 0〜90 度を 16384 倍した値 */
static const int16_t SIN[91] = {
    0, 286, 572, 857, 1143, 1428, 1713, 1997, 2280, 2563,
    2845, 3126, 3406, 3686, 3964, 4240, 4516, 4790, 5063, 5334,
    5604, 5872, 6138, 6402, 6664, 6924, 7182, 7438, 7692, 7943,
    8192, 8438, 8682, 8923, 9162, 9397, 9630, 9860, 10087, 10311,
    10531, 10749, 10963, 11174, 11381, 11585, 11786, 11982, 12176, 12365,
    12551, 12733, 12911, 13085, 13255, 13421, 13583, 13741, 13894, 14044,
    14189, 14330, 14466, 14598, 14726, 14849, 14968, 15082, 15191, 15296,
    15396, 15491, 15582, 15668, 15749, 15826, 15897, 15964, 16026, 16083,
    16135, 16182, 16225, 16262, 16294, 16322, 16344, 16362, 16374, 16382,
    16384,
};

static int32_t sin_q14(int deg) {
    deg = ((deg % 360) + 360) % 360;
    int sign = deg < 180 ? 1 : -1;
    deg %= 180;
    return sign * SIN[deg <= 90 ? deg : 180 - deg];
}

static int32_t cos_q14(int deg) { return sin_q14(deg + 90); }

static int32_t take(int64_t *rest) {
    int32_t whole = (int32_t)(*rest / 16384);
    *rest -= (int64_t)whole * 16384;
    return whole;
}

void motion_rotate(struct motion_rest *rest, int angle, int percent, int32_t *x, int32_t *y) {
    int32_t c = cos_q14(angle), s = sin_q14(angle);
    rest->x += ((int64_t)*x * c - (int64_t)*y * s) * percent / 100;
    rest->y += ((int64_t)*x * s + (int64_t)*y * c) * percent / 100;
    *x = take(&rest->x);
    *y = take(&rest->y);
}

int motion_up_angle(const struct motion_sum *sum) {
    if ((int64_t)sum->x * sum->x + (int64_t)sum->y * sum->y <
        (int64_t)MOTION_ALIGN_COUNTS * MOTION_ALIGN_COUNTS) {
        return -1;
    }

    /* 転がした方向にいちばん近い角度を探す */
    int direction = 0;
    int64_t best = INT64_MIN;
    for (int deg = 0; deg < 360; deg++) {
        int64_t dot = (int64_t)sum->x * cos_q14(deg) + (int64_t)sum->y * sin_q14(deg);
        if (dot > best) {
            best = dot;
            direction = deg;
        }
    }

    /* y は下が正なので、画面の上は 270 度 */
    int angle = (270 - direction + 360) % 360;
    int nearest = (angle + 45) / 90 * 90;
    if (abs(angle - nearest) <= MOTION_SNAP_DEGREES) {
        angle = nearest % 360;
    }
    return angle;
}

enum motion_direction motion_gesture(struct motion_stroke *stroke, int32_t x, int32_t y) {
    struct motion_sum *sum = &stroke->sum;
    sum->x += x;
    sum->y += y;
    int32_t ax = abs(sum->x), ay = abs(sum->y);
    if (stroke->done || MAX(ax, ay) < MOTION_GESTURE_COUNTS || MAX(ax, ay) < 2 * MIN(ax, ay)) {
        return MOTION_NONE;
    }
    stroke->done = true;
    return ax > ay ? (sum->x < 0 ? MOTION_LEFT : MOTION_RIGHT)
                   : (sum->y < 0 ? MOTION_UP : MOTION_DOWN);
}

static bool number(const char *text, int min, int max, int *value) {
    char *end;
    long n = strtol(text, &end, 10);
    if (end == text || *end != '\0' || n < min || n > max) {
        return false;
    }
    *value = (int)n;
    return true;
}

struct command command_parse(const char *line) {
    static const struct {
        const char *prefix;
        enum command_type type;
        int min, max;
    } WITH_VALUE[] = {
        {"angle ", COMMAND_ANGLE, 0, 359},
        {"speed ", COMMAND_SPEED, 20, 400},
        {"scroll ", COMMAND_SCROLL, 20, 400},
        {"watch ", COMMAND_WATCH, 0, 1},
    };
    struct command command = {COMMAND_UNKNOWN, 0};

    if (strcmp(line, "get") == 0) {
        command.type = COMMAND_GET;
    } else if (strcmp(line, "align") == 0) {
        command.type = COMMAND_ALIGN;
    } else if (strcmp(line, "host") == 0) {
        command.type = COMMAND_HOST;
    }
    for (size_t i = 0; i < sizeof(WITH_VALUE) / sizeof(WITH_VALUE[0]); i++) {
        size_t length = strlen(WITH_VALUE[i].prefix);
        if (strncmp(line, WITH_VALUE[i].prefix, length) == 0 &&
            number(line + length, WITH_VALUE[i].min, WITH_VALUE[i].max, &command.value)) {
            command.type = WITH_VALUE[i].type;
        }
    }
    return command;
}
