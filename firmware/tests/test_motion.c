/* gcc -I../src test_motion.c ../src/motion.c -lm -o test_motion */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "motion.h"

static int failures;
#define CHECK(condition, ...)                                                                      \
    do {                                                                                           \
        if (!(condition)) {                                                                        \
            failures++;                                                                            \
            printf("FAIL %s:%d ", __func__, __LINE__);                                             \
            printf(__VA_ARGS__);                                                                   \
            puts("");                                                                              \
        }                                                                                          \
    } while (0)

static void right_angles_are_exact(void) {
    const int expected[4][2] = {{7, -3}, {3, 7}, {-7, 3}, {-3, -7}};
    for (int i = 0; i < 4; i++) {
        struct motion_rest rest = {0};
        int32_t x = 7, y = -3;
        motion_rotate(&rest, i * 90, 100, &x, &y);
        CHECK(x == expected[i][0] && y == expected[i][1], "%d deg: %d %d", i * 90, x, y);
    }
}

static void slow_motion_is_not_lost(void) {
    for (int angle = 0; angle < 360; angle++) {
        for (int percent = 20; percent <= 400; percent += 95) {
            struct motion_rest rest = {0};
            long sx = 0, sy = 0;
            for (int i = 0; i < 5000; i++) {
                int32_t x = 1, y = i % 2;
                motion_rotate(&rest, angle, percent, &x, &y);
                sx += x;
                sy += y;
            }
            double a = angle * M_PI / 180, k = percent / 100.0;
            double ex = (5000 * cos(a) - 2500 * sin(a)) * k, ey = (5000 * sin(a) + 2500 * cos(a)) * k;
            CHECK(fabs(sx - ex) < 3 && fabs(sy - ey) < 3, "%d deg %d%%: %ld %ld, want %.1f %.1f",
                  angle, percent, sx, sy, ex, ey);
        }
    }
}

static void rolling_up_sets_the_angle(void) {
    for (int body = 0; body < 360; body++) {
        /* 本体を body 度回して置き、画面の上へ転がした時に、センサーが読む動き */
        double a = -body * M_PI / 180;
        struct motion_sum sum = {0};
        for (int i = 0; i < 100; i++) {
            sum.x += lround(10 * sin(a));
            sum.y += lround(-10 * cos(a));
        }
        int angle = motion_up_angle(&sum);
        int error = abs((angle - body + 540) % 360 - 180);
        CHECK(error <= MOTION_SNAP_DEGREES + 3, "body %d: %d", body, angle);

        struct motion_rest rest = {0};
        int32_t x = lround(100 * sin(a)), y = lround(-100 * cos(a));
        motion_rotate(&rest, angle, 100, &x, &y);
        CHECK(y < -97 && abs(x) < 20, "body %d: cursor %d %d", body, x, y);
    }
}

static void near_right_angles_snap(void) {
    CHECK(motion_up_angle(&(struct motion_sum){30, -299}) == 0, "6 deg should snap");
    CHECK(motion_up_angle(&(struct motion_sum){60, -299}) == 349, "11 deg should stay");
    CHECK(motion_up_angle(&(struct motion_sum){0, -299}) == -1, "too short");
}

static void gestures(void) {
    const struct { int x, y; enum motion_direction want; } cases[] = {
        {-50, 5, MOTION_LEFT}, {50, 5, MOTION_RIGHT}, {5, -50, MOTION_UP}, {5, 50, MOTION_DOWN}};
    for (int i = 0; i < 4; i++) {
        struct motion_stroke stroke = {0};
        int fired = 0;
        for (int n = 0; n < 40; n++) { /* ふだんの 2 倍以上の長い転がし */
            enum motion_direction d = motion_gesture(&stroke, cases[i].x, cases[i].y);
            if (d != MOTION_NONE) {
                fired++;
                CHECK(d == cases[i].want, "case %d: %d", i, d);
            }
        }
        CHECK(fired == 1, "case %d fired %d", i, fired);
    }
    struct motion_stroke diagonal = {0};
    for (int n = 0; n < 40; n++) {
        CHECK(motion_gesture(&diagonal, 50, -45) == MOTION_NONE, "diagonal fired");
    }
}

static void commands(void) {
    CHECK(command_parse("get").type == COMMAND_GET, "get");
    CHECK(command_parse("align").type == COMMAND_ALIGN, "align");
    CHECK(command_parse("host").type == COMMAND_HOST, "host");
    struct command c = command_parse("angle 359");
    CHECK(c.type == COMMAND_ANGLE && c.value == 359, "angle");
    const char *bad[] = {"", "angle", "angle ", "angle 360", "angle -1", "angle 1x", "speed 0",
                         "speed 99999999999", "watch 2", "getx", "reboot"};
    for (size_t i = 0; i < sizeof(bad) / sizeof(bad[0]); i++) {
        CHECK(command_parse(bad[i]).type == COMMAND_UNKNOWN, "'%s'", bad[i]);
    }
}

/* web/motion.js が同じ値になるかを比べるための表 */
static void print_cases(void) {
    srand(1);
    struct motion_rest rest = {0};
    for (int i = 0; i < 2000; i++) {
        int angle = rand() % 360, percent = 20 + rand() % 381;
        int32_t x = rand() % 201 - 100, y = rand() % 201 - 100;
        printf("rotate %d %d %d %d", angle, percent, x, y);
        motion_rotate(&rest, angle, percent, &x, &y);
        printf(" %d %d\n", x, y);
        struct motion_sum sum = {rand() % 2001 - 1000, rand() % 2001 - 1000};
        printf("align %d %d %d\n", sum.x, sum.y, motion_up_angle(&sum));
    }
}

int main(int argc, char **argv) {
    if (argc > 1 && strcmp(argv[1], "--cases") == 0) {
        print_cases();
        return 0;
    }
    right_angles_are_exact();
    slow_motion_is_not_lost();
    rolling_up_sets_the_angle();
    near_right_angles_snap();
    gestures();
    commands();
    printf(failures ? "%d failed\n" : "all passed\n", failures);
    return failures != 0;
}
