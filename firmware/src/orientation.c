/*
 * 本体を置く向きに合わせて、カーソルとスクロールの向きを 90 度ずつ切り替える。
 * 最後の向きはフラッシュに残し、USB を抜いても覚えておく。
 */
#include <errno.h>

#include <zephyr/device.h>
#include <zephyr/input/input.h>
#include <zephyr/kernel.h>
#include <zephyr/logging/log.h>
#include <zephyr/settings/settings.h>

#include <drivers/behavior.h>
#include <drivers/input_processor.h>
#include <zmk/behavior.h>

LOG_MODULE_DECLARE(zmk, CONFIG_ZMK_LOG_LEVEL);

#define SAVE_DELAY K_MSEC(1000)

/* 本体を上から見て、右へ 90 度ずつ回した回数（0〜3） */
static uint8_t step;

static void save_step(struct k_work *work) {
    uint8_t value = step;
    int ret = settings_save_one("tb6/orientation", &value, sizeof(value));
    if (ret < 0) {
        LOG_ERR("Failed to save the orientation: %d", ret);
    }
}
static K_WORK_DELAYABLE_DEFINE(save_work, save_step);

static int load_step(const char *name, size_t len, settings_read_cb read_cb, void *cb_arg) {
    const char *next;
    uint8_t value;

    if (!settings_name_steq(name, "orientation", &next) || next) {
        return -ENOENT;
    }
    if (len != sizeof(value)) {
        return -EINVAL;
    }
    int ret = read_cb(cb_arg, &value, sizeof(value));
    if (ret < 0) {
        return ret;
    }
    step = value & 3;
    return 0;
}
SETTINGS_STATIC_HANDLER_DEFINE(tb6, "tb6", NULL, load_step, NULL, NULL);

/*
 * 画面の向き（x は右、y は下が正）で、1 回ごとに (x, y) を (-y, x) に置き換える。
 */
static void orientation_map(bool *is_y, int32_t *value) {
    for (uint8_t i = 0; i < (step & 3); i++) {
        if (*is_y) {
            *value = -*value;
        }
        *is_y = !*is_y;
    }
}

/* 球の動きの向きを変える */
#define DT_DRV_COMPAT trackball6_input_processor_orientation

static int handle_event(const struct device *dev, struct input_event *event, uint32_t param1,
                        uint32_t param2, struct zmk_input_processor_state *state) {
    if (event->type != INPUT_EV_REL ||
        (event->code != INPUT_REL_X && event->code != INPUT_REL_Y)) {
        return ZMK_INPUT_PROC_CONTINUE;
    }

    bool is_y = event->code == INPUT_REL_Y;
    int32_t value = event->value;
    orientation_map(&is_y, &value);
    event->code = is_y ? INPUT_REL_Y : INPUT_REL_X;
    event->value = value;
    return ZMK_INPUT_PROC_CONTINUE;
}

static const struct zmk_input_processor_driver_api processor_api = {
    .handle_event = handle_event,
};

DEVICE_DT_INST_DEFINE(0, NULL, NULL, NULL, NULL, POST_KERNEL, CONFIG_KERNEL_INIT_PRIORITY_DEFAULT,
                      &processor_api);

/* キーごとに決めた向きにする。引数は、本体を右へ 90 度ずつ回した回数 */
#undef DT_DRV_COMPAT
#define DT_DRV_COMPAT trackball6_behavior_orientation

static int on_pressed(struct zmk_behavior_binding *binding,
                      struct zmk_behavior_binding_event event) {
    step = binding->param1 & 3;
    k_work_reschedule(&save_work, SAVE_DELAY);
    return ZMK_BEHAVIOR_OPAQUE;
}

static int on_released(struct zmk_behavior_binding *binding,
                       struct zmk_behavior_binding_event event) {
    return ZMK_BEHAVIOR_OPAQUE;
}

static const struct behavior_driver_api behavior_api = {
    .binding_pressed = on_pressed,
    .binding_released = on_released,
};

BEHAVIOR_DT_INST_DEFINE(0, NULL, NULL, NULL, NULL, POST_KERNEL, CONFIG_KERNEL_INIT_PRIORITY_DEFAULT,
                        &behavior_api);
