/*
 * 球の動きを本体の向きに合わせて回し、カーソル、スクロール、操作のどれかにする。
 * 向きと速さはフラッシュに残す。USB シリアルで PC から読み書きできる。
 */
#include <stdio.h>

#include <zephyr/device.h>
#include <zephyr/drivers/uart.h>
#include <zephyr/input/input.h>
#include <zephyr/kernel.h>
#include <zephyr/logging/log.h>
#include <zephyr/settings/settings.h>

#include <drivers/behavior.h>
#include <drivers/input_processor.h>
#include <dt-bindings/trackball6.h>
#include <zmk/behavior.h>
#include <zmk/behavior_queue.h>
#include <zmk/event_manager.h>
#include <zmk/events/layer_state_changed.h>
#include <zmk/events/position_state_changed.h>
#include <zmk/keymap.h>

#include "motion.h"

LOG_MODULE_DECLARE(zmk, CONFIG_ZMK_LOG_LEVEL);

#define SAVE_DELAY K_MSEC(1000)
/* 転がし始めるのを待つ時間。過ぎたら、向きを変えずにやめる */
#define ALIGN_START K_SECONDS(10)
/* 球がこれだけ止まったら、それまでの合計で向きを決める。人が転がす向きは 1 回ごとに
 * 5〜11 度ばらつくので、続けて何回か転がせるようにしている */
#define ALIGN_PAUSE K_MSEC(700)
/* PC の常駐ソフトからの連絡がこれだけ途切れたら、本体だけで操作を出す */
#define HOST_TIMEOUT_MS 5000
#define GESTURE_KEY_MS 20
/* 球がこれだけ止まったら、次の転がしとして数える */
#define STROKE_PAUSE_MS 150

static struct settings_values {
    int16_t angle;
    uint16_t speed, scroll;
} values = {.angle = 0, .speed = 100, .scroll = 100};

static bool aligning;
static struct motion_sum align_sum;
static struct motion_stroke stroke;
static int64_t stroke_time;
static struct motion_rest rest;
static uint32_t last_mode;
static bool watching;
static int64_t host_time = -HOST_TIMEOUT_MS;

/* ---- 保存 ---- */

static void save_values(struct k_work *work) {
    int ret = settings_save_one("tb6/values", &values, sizeof(values));
    if (ret < 0) {
        LOG_ERR("Failed to save the settings: %d", ret);
    }
}
static K_WORK_DELAYABLE_DEFINE(save_work, save_values);

static int load_values(const char *name, size_t len, settings_read_cb read_cb, void *cb_arg) {
    const char *next;
    struct settings_values loaded;

    if (!settings_name_steq(name, "values", &next) || next) {
        return -ENOENT;
    }
    if (len != sizeof(loaded)) {
        return -EINVAL;
    }
    int ret = read_cb(cb_arg, &loaded, sizeof(loaded));
    if (ret >= 0) {
        values = loaded;
    }
    return MIN(ret, 0);
}
SETTINGS_STATIC_HANDLER_DEFINE(tb6, "tb6", NULL, load_values, NULL, NULL);

/* ---- PC とのやりとり。1 行に 1 つ ---- */

static const struct device *const uart = DEVICE_DT_GET(DT_NODELABEL(settings_uart));
K_MSGQ_DEFINE(lines, 24, 4, 1);
K_MUTEX_DEFINE(send_lock);

static bool host_is_here(void) { return k_uptime_get() - host_time < HOST_TIMEOUT_MS; }

static void send_line(const char *format, ...) {
    char text[48];
    va_list args;
    va_start(args, format);
    vsnprintf(text, sizeof(text), format, args);
    va_end(args);

    k_mutex_lock(&send_lock, K_FOREVER);
    for (const char *c = text; *c; c++) {
        uart_poll_out(uart, *c);
    }
    uart_poll_out(uart, '\n');
    k_mutex_unlock(&send_lock);
}

static void send_values(void) {
    send_line("values %d %u %u", values.angle, values.speed, values.scroll);
}

static void set_angle(int angle) {
    aligning = false;
    values.angle = angle;
    k_work_reschedule(&save_work, SAVE_DELAY);
    send_values();
}

static void finish_align(struct k_work *work) {
    struct k_work_delayable *delayable = k_work_delayable_from_work(work);
    int angle = motion_up_angle(&align_sum);
    if (!aligning) {
        return;
    }
    if (angle >= 0) {
        set_angle(angle);
    } else if (align_sum.x != 0 || align_sum.y != 0) {
        /* 指が触れただけ。数え直して待つ */
        align_sum = (struct motion_sum){0};
        k_work_reschedule(delayable, ALIGN_START);
    } else {
        aligning = false;
        send_line("align failed");
    }
}
static K_WORK_DELAYABLE_DEFINE(align_work, finish_align);

static void start_align(void) {
    align_sum = (struct motion_sum){0};
    aligning = true;
    k_work_reschedule(&align_work, ALIGN_START);
    send_line("align");
}

static void handle_lines(struct k_work *work) {
    char line[24];
    while (k_msgq_get(&lines, line, K_NO_WAIT) == 0) {
        struct command command = command_parse(line);
        switch (command.type) {
        case COMMAND_GET:
            send_values();
            break;
        case COMMAND_ALIGN:
            start_align();
            break;
        case COMMAND_HOST:
            host_time = k_uptime_get();
            break;
        case COMMAND_WATCH:
            watching = command.value;
            break;
        case COMMAND_ANGLE:
            set_angle(command.value);
            break;
        case COMMAND_SPEED:
        case COMMAND_SCROLL:
            *(command.type == COMMAND_SPEED ? &values.speed : &values.scroll) = command.value;
            k_work_reschedule(&save_work, SAVE_DELAY);
            send_values();
            break;
        default:
            send_line("error");
        }
    }
}
static K_WORK_DEFINE(lines_work, handle_lines);

static void on_uart(const struct device *dev, void *user_data) {
    static char line[24];
    static size_t length;
    uint8_t c;

    while (uart_irq_update(dev) && uart_irq_rx_ready(dev) && uart_fifo_read(dev, &c, 1) == 1) {
        if (c == '\n') {
            /* 長すぎる行は、途中までを命令として扱わずに捨てる */
            if (length < sizeof(line)) {
                line[length] = '\0';
                k_msgq_put(&lines, line, K_NO_WAIT);
                k_work_submit(&lines_work);
            }
            length = 0;
        } else if (c != '\r') {
            if (length < sizeof(line) - 1) {
                line[length++] = c;
            } else {
                length = sizeof(line);
            }
        }
    }
}

static int start_uart(void) {
    if (!device_is_ready(uart)) {
        return -ENODEV;
    }
    uart_irq_callback_set(uart, on_uart);
    uart_irq_rx_enable(uart);
    return 0;
}
SYS_INIT(start_uart, APPLICATION, CONFIG_APPLICATION_INIT_PRIORITY);

/* ---- 球の動き ---- */

#define DT_DRV_COMPAT trackball6_motion

static const struct zmk_behavior_binding gesture_bindings[] = {
    LISTIFY(DT_INST_PROP_LEN(0, bindings), ZMK_KEYMAP_EXTRACT_BINDING, (, ), DT_DRV_INST(0))};
BUILD_ASSERT(ARRAY_SIZE(gesture_bindings) == 4, "left, right, up, down");

static void run_gesture(enum motion_direction direction) {
    static const char *const NAMES[] = {"left", "right", "up", "down"};
    int index = direction - MOTION_LEFT;

    send_line("gesture %s", NAMES[index]);
    if (host_is_here()) {
        return; /* 何をするかは、PC がアプリごとに決める */
    }
    struct zmk_behavior_binding_event event = {.position = INT32_MAX,
                                               .timestamp = k_uptime_get()};
    zmk_behavior_queue_add(&event, gesture_bindings[index], true, GESTURE_KEY_MS);
    zmk_behavior_queue_add(&event, gesture_bindings[index], false, 0);
}

static void move(const struct device *dev, uint32_t mode, int32_t x, int32_t y) {
    if (watching) {
        send_line("move %d %d", x, y);
    }
    if (aligning) {
        align_sum.x += x;
        align_sum.y += y;
        k_work_reschedule(&align_work, ALIGN_PAUSE);
        return;
    }
    if (mode != last_mode) {
        rest = (struct motion_rest){0};
        last_mode = mode;
    }

    motion_rotate(&rest, values.angle, mode == MOTION_SCROLL ? values.scroll
                                       : mode == MOTION_POINTER ? values.speed : 100, &x, &y);
    if (mode == MOTION_GESTURE) {
        int64_t now = k_uptime_get();
        if (now - stroke_time > STROKE_PAUSE_MS) {
            stroke = (struct motion_stroke){0};
        }
        stroke_time = now;
        enum motion_direction direction = motion_gesture(&stroke, x, y);
        if (direction != MOTION_NONE) {
            run_gesture(direction);
        }
    } else if (x != 0 || y != 0) {
        input_report_rel(dev, INPUT_REL_X, x, false, K_NO_WAIT);
        input_report_rel(dev, INPUT_REL_Y, y, true, K_NO_WAIT);
    }
}

static int handle_event(const struct device *dev, struct input_event *event, uint32_t mode,
                        uint32_t param2, struct zmk_input_processor_state *state) {
    static int32_t x, y;

    if (event->type == INPUT_EV_REL && event->code == INPUT_REL_X) {
        x += event->value;
    } else if (event->type == INPUT_EV_REL && event->code == INPUT_REL_Y) {
        y += event->value;
    }
    if (event->sync) {
        move(dev, mode, x, y);
        x = y = 0;
    }
    return ZMK_INPUT_PROC_STOP;
}

static const struct zmk_input_processor_driver_api motion_api = {.handle_event = handle_event};

DEVICE_DT_INST_DEFINE(0, NULL, NULL, NULL, NULL, POST_KERNEL, CONFIG_KERNEL_INIT_PRIORITY_DEFAULT,
                      &motion_api);

static int on_event(const zmk_event_t *eh) {
    if (as_zmk_layer_state_changed(eh)) {
        stroke = (struct motion_stroke){0};
    }
    const struct zmk_position_state_changed *key = as_zmk_position_state_changed(eh);
    if (key && (watching || host_is_here())) {
        send_line("key %u %d", key->position, key->state);
    }
    return ZMK_EV_EVENT_BUBBLE;
}
ZMK_LISTENER(trackball6, on_event);
ZMK_SUBSCRIPTION(trackball6, zmk_layer_state_changed);
ZMK_SUBSCRIPTION(trackball6, zmk_position_state_changed);

/* ---- キーで向きを決める ---- */

static int on_released(struct zmk_behavior_binding *binding,
                       struct zmk_behavior_binding_event event) {
    return ZMK_BEHAVIOR_OPAQUE;
}

static int on_face(struct zmk_behavior_binding *binding, struct zmk_behavior_binding_event event) {
    set_angle(binding->param1 % 360);
    return ZMK_BEHAVIOR_OPAQUE;
}

static int on_align(struct zmk_behavior_binding *binding,
                    struct zmk_behavior_binding_event event) {
    start_align();
    return ZMK_BEHAVIOR_OPAQUE;
}

#undef DT_DRV_COMPAT
#define DT_DRV_COMPAT trackball6_behavior_face
static const struct behavior_driver_api face_api = {.binding_pressed = on_face,
                                                    .binding_released = on_released};
BEHAVIOR_DT_INST_DEFINE(0, NULL, NULL, NULL, NULL, POST_KERNEL, CONFIG_KERNEL_INIT_PRIORITY_DEFAULT,
                        &face_api);

#undef DT_DRV_COMPAT
#define DT_DRV_COMPAT trackball6_behavior_align
static const struct behavior_driver_api align_api = {.binding_pressed = on_align,
                                                     .binding_released = on_released};
BEHAVIOR_DT_INST_DEFINE(0, NULL, NULL, NULL, NULL, POST_KERNEL, CONFIG_KERNEL_INIT_PRIORITY_DEFAULT,
                        &align_api);
