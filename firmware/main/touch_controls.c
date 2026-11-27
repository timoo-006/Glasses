#include "touch_controls.h"

#include <stdatomic.h>
#include "brille_board.h"
#include "driver/touch_sens.h"
#include "esp_check.h"
#include "esp_log.h"
#include "esp_sleep.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

enum touch_action { NO_ACTION, TOGGLE_RECOGNITION, SELECT_WALK, SELECT_DRIVE };
/* Zuordnung in der Reihenfolge TP1, TP2, TP3. */
static const enum touch_action actions[BRILLE_TOUCH_COUNT] = {
    TOGGLE_RECOGNITION, SELECT_WALK, SELECT_DRIVE,
};
static const int touch_pins[BRILLE_TOUCH_COUNT] = BRILLE_TOUCH_PINS;

#define ENABLED 1u
#define DRIVE 2u
#define READY 4u
#define FLAGS 7u
#define REVISION_SHIFT 3u
#define WAKE_IGNORE_MS 5000

/* Ein gemeinsamer Snapshot fuer HTTP-Server und Touch-Task. */
static atomic_uint s_state = ENABLED;
static atomic_uint s_last_press_ms;
/* Anfrage an den Touch-Task: 0 nichts, 1 Wecker einrichten, 2 fertig, 3 fehlgeschlagen. */
enum { ARM_IDLE, ARM_REQUESTED, ARM_DONE, ARM_FAILED };
static atomic_int s_arm = ARM_IDLE;

uint32_t touch_controls_last_press_ms(void) { return atomic_load(&s_last_press_ms); }

bool touch_controls_arm_wakeup(int timeout_ms)
{
    if (!(atomic_load(&s_state) & READY)) return false;
    atomic_store(&s_arm, ARM_REQUESTED);
    for (int waited = 0; waited < timeout_ms; waited += 10) {
        int arm = atomic_load(&s_arm);
        if (arm == ARM_DONE) return true;
        if (arm == ARM_FAILED) break;
        vTaskDelay(pdMS_TO_TICKS(10));
    }
    atomic_store(&s_arm, ARM_IDLE);
    return false;
}

/* Wecker fuer den Deep Sleep: Die Schwellen der Hardware muessen dafuer zum
 * gemessenen Ruhewert passen (gleiches Kriterium wie brille_touch_update:
 * Wert > Ruhewert x BRILLE_TOUCH_FAKTOR). Die Einstellungen gehen nur bei
 * gestopptem Sensor, deshalb kurz anhalten und wieder starten. */
static esp_err_t arm_wakeup(touch_sensor_handle_t sensor, touch_channel_handle_t *channels,
                            const brille_touch_t *touch, const touch_channel_config_t *base)
{
    ESP_RETURN_ON_ERROR(touch_sensor_stop_continuous_scanning(sensor), "touch", "stop");
    ESP_RETURN_ON_ERROR(touch_sensor_disable(sensor), "touch", "disable");
    for (int i = 0; i < BRILLE_TOUCH_COUNT; ++i) {
        if (!channels[i]) continue;
        touch_channel_config_t config = *base;
        uint32_t thresh = (uint32_t)(touch[i].ruhe * (BRILLE_TOUCH_FAKTOR - 1.0f));
        config.active_thresh[0] = thresh > 100 ? thresh : 100;
        ESP_RETURN_ON_ERROR(touch_sensor_reconfig_channel(channels[i], &config), "touch", "threshold");
        ESP_LOGI("touch", "Wecker TP%d: Ruhewert %.0f, Schwelle +%lu", i + 1, touch[i].ruhe,
                 (unsigned long)config.active_thresh[0]);
    }
    /* Alle Pads wecken; der RTC-Bereich bleibt dafuer im Deep Sleep an. */
    touch_sleep_config_t sleep = TOUCH_SENSOR_DEFAULT_DSLP_CONFIG();
    ESP_RETURN_ON_ERROR(touch_sensor_config_sleep_wakeup(sensor, &sleep), "touch", "sleep wakeup");
    ESP_RETURN_ON_ERROR(touch_sensor_enable(sensor), "touch", "enable");
    return touch_sensor_start_continuous_scanning(sensor);
}

touch_controls_state_t touch_controls_state(void)
{
    unsigned state = atomic_load(&s_state);
    return (touch_controls_state_t){
        .ready = (state & READY) != 0,
        .enabled = (state & ENABLED) != 0,
        .drive = (state & DRIVE) != 0,
        .revision = state >> REVISION_SHIFT,
    };
}

static void apply_action(enum touch_action action)
{
    unsigned state = atomic_load(&s_state);
    unsigned flags = state & FLAGS;
    switch (action) {
        case NO_ACTION: return;
        case TOGGLE_RECOGNITION: flags ^= ENABLED; break;
        case SELECT_WALK: flags &= ~DRIVE; break;
        case SELECT_DRIVE: flags |= DRIVE; break;
    }
    if (flags != (state & FLAGS)) {
        unsigned next_revision = (state >> REVISION_SHIFT) + 1u;
        atomic_store(&s_state, (next_revision << REVISION_SHIFT) | flags);
    }
}

static void touch_task(void *arg)
{
    touch_sensor_sample_config_t sample_config[] = {
        TOUCH_SENSOR_V2_DEFAULT_SAMPLE_CONFIG(500, TOUCH_VOLT_LIM_L_0V5, TOUCH_VOLT_LIM_H_2V2),
    };
    touch_sensor_config_t sensor_config = TOUCH_SENSOR_DEFAULT_BASIC_CONFIG(1, sample_config);
    touch_channel_config_t channel_config = {
        .active_thresh = {2000},
        .charge_speed = TOUCH_CHARGE_SPEED_7,
        .init_charge_volt = TOUCH_INIT_CHARGE_VOLT_DEFAULT,
    };
    touch_sensor_filter_config_t filter_config = TOUCH_SENSOR_DEFAULT_FILTER_CONFIG();
    touch_sensor_handle_t sensor = NULL;
    touch_channel_handle_t channels[BRILLE_TOUCH_COUNT] = {0};
    brille_touch_t touch[BRILLE_TOUCH_COUNT] = {0};
    unsigned readings[BRILLE_TOUCH_COUNT] = {0};
    bool held[BRILLE_TOUCH_COUNT] = {0};
    bool enabled = false, scanning = false;
    /* Der Finger, der die Brille geweckt hat, ist keine Bedienung, auch kein
     * zweites Tippen, weil sich noch nichts tut: Nach dem Wecken per Touch
     * zaehlen Beruehrungen der ersten Sekunden nicht. */
    const int64_t ignore_until_us = (esp_sleep_get_wakeup_causes() & BIT(ESP_SLEEP_WAKEUP_TOUCHPAD))
        ? WAKE_IGNORE_MS * 1000LL : 0;
    esp_err_t err = touch_sensor_new_controller(&sensor_config, &sensor);
    if (err != ESP_OK) goto fail;
    for (int i = 0; i < BRILLE_TOUCH_COUNT; ++i) {
        if (actions[i] == NO_ACTION) continue;
        err = touch_sensor_new_channel(sensor, touch_pins[i], &channel_config, &channels[i]);
        if (err != ESP_OK) goto fail;
    }
    err = touch_sensor_config_filter(sensor, &filter_config);
    if (err != ESP_OK) goto fail;
    err = touch_sensor_enable(sensor);
    if (err != ESP_OK) goto fail;
    enabled = true;
    err = touch_sensor_start_continuous_scanning(sensor);
    if (err != ESP_OK) goto fail;
    scanning = true;
    vTaskDelay(pdMS_TO_TICKS(400));  /* Messwerte vor der Ruhewert-Kalibrierung stabilisieren. */

    for (;;) {
        bool calibrated = true;
        for (int i = 0; i < BRILLE_TOUCH_COUNT; ++i) {
            if (!channels[i]) continue;
            uint32_t data[TOUCH_SAMPLE_CFG_NUM] = {0};
            err = touch_channel_read_data(channels[i], TOUCH_CHAN_DATA_TYPE_SMOOTH, data);
            if (err != ESP_OK) goto fail;
            if (!data[0]) {
                calibrated = false;
                continue;
            }
            bool touched = brille_touch_update(&touch[i], data[0]);
            readings[i] = ((readings[i] << 1) | (unsigned)touched) & 7u;
            if (readings[i] == 0) held[i] = false;
            else if (readings[i] == 7u && !held[i]) {
                held[i] = true;
                const int64_t now_us = esp_timer_get_time();
                atomic_store(&s_last_press_ms, (uint32_t)(now_us / 1000));
                if ((atomic_load(&s_state) & READY) && now_us >= ignore_until_us) apply_action(actions[i]);
            }
        }
        if (calibrated) atomic_fetch_or(&s_state, READY);
        if (atomic_load(&s_arm) == ARM_REQUESTED) {
            scanning = false; /* arm_wakeup stoppt und startet selbst */
            enabled = false;
            err = arm_wakeup(sensor, channels, touch, &channel_config);
            atomic_store(&s_arm, err == ESP_OK ? ARM_DONE : ARM_FAILED);
            if (err != ESP_OK) goto fail;
            enabled = scanning = true;
        }
        vTaskDelay(pdMS_TO_TICKS(30));
    }

fail:
    atomic_fetch_and(&s_state, ~READY);
    ESP_LOGW("touch", "Touchpads nicht verfuegbar: %s", esp_err_to_name(err));
    if (scanning) touch_sensor_stop_continuous_scanning(sensor);
    if (enabled) touch_sensor_disable(sensor);
    for (int i = 0; i < BRILLE_TOUCH_COUNT; ++i) {
        if (channels[i]) touch_sensor_del_channel(channels[i]);
    }
    if (sensor) touch_sensor_del_controller(sensor);
    vTaskDelete(NULL);
}

esp_err_t touch_controls_start(void)
{
    for (int i = 0; i < BRILLE_TOUCH_COUNT; ++i) {
        if (actions[i] != NO_ACTION) {
            return xTaskCreate(touch_task, "touch_controls", 3072, NULL, 3, NULL) == pdPASS
                ? ESP_OK : ESP_ERR_NO_MEM;
        }
    }
    return ESP_OK;
}
