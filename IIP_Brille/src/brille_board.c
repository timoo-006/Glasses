/* IIP Brille – Board-Helfer, siehe brille_board.h */
#include "brille_board.h"

#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "driver/gpio.h"
#include "esp_log.h"

#ifdef ARDUINO
#include "esp32-hal-adc.h"
#else
#include "esp_adc/adc_oneshot.h"
#include "esp_adc/adc_cali.h"
#include "esp_adc/adc_cali_scheme.h"
#include "esp_vfs_fat.h"
#include "driver/sdmmc_host.h"
#endif

static const char *TAG = "brille";

static void warte_ms(uint32_t ms)
{
    TickType_t t = pdMS_TO_TICKS(ms);
    vTaskDelay(t ? t : 1);
}

/* ======================= Allgemein ======================= */

static void open_drain(int pin, int pegel)
{
    gpio_set_level((gpio_num_t)pin, pegel);
    gpio_config_t io = {
        .pin_bit_mask = 1ULL << pin,
        .mode = GPIO_MODE_INPUT_OUTPUT_OD,   /* Eingang bleibt lesbar */
        .pull_up_en = GPIO_PULLUP_DISABLE,   /* Pull-up 10k auf 2,8 V ist extern */
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    gpio_config(&io);
    gpio_set_level((gpio_num_t)pin, pegel);
}

esp_err_t brille_board_init(void)
{
    gpio_config_t led = {
        .pin_bit_mask = (1ULL << BRILLE_LED_GRUEN_PIN) | (1ULL << BRILLE_LED_ROT_PIN),
        .mode = GPIO_MODE_OUTPUT,
        .pull_up_en = GPIO_PULLUP_DISABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    esp_err_t e = gpio_config(&led);
    if (e != ESP_OK) return e;
    brille_led_gruen(false);
    brille_led_rot(false);

    gpio_config_t irq = {
        .pin_bit_mask = 1ULL << BRILLE_IMU_PIN_INT1,
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_DISABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    e = gpio_config(&irq);
    if (e != ESP_OK) return e;

    brille_cam_power_off();   /* Kamera braucht erst Strom, wenn sie gestartet wird */
    return ESP_OK;
}

/* ======================= LEDs ======================= */

void brille_led_gruen(bool an)
{
    gpio_set_level((gpio_num_t)BRILLE_LED_GRUEN_PIN, an ? BRILLE_LED_AN : !BRILLE_LED_AN);
}

void brille_led_rot(bool an)
{
    gpio_set_level((gpio_num_t)BRILLE_LED_ROT_PIN, an ? BRILLE_LED_AN : !BRILLE_LED_AN);
}

/* ======================= Akku ======================= */

#ifndef ARDUINO
static adc_oneshot_unit_handle_t s_adc;
static adc_cali_handle_t s_cali;
static bool s_adc_bereit;

static esp_err_t akku_adc_init(void)
{
    adc_oneshot_unit_init_cfg_t u = { .unit_id = ADC_UNIT_1 };
    esp_err_t e = adc_oneshot_new_unit(&u, &s_adc);
    if (e != ESP_OK) return e;
    adc_oneshot_chan_cfg_t ch = { .atten = ADC_ATTEN_DB_12, .bitwidth = ADC_BITWIDTH_DEFAULT };
    e = adc_oneshot_config_channel(s_adc, (adc_channel_t)BRILLE_AKKU_ADC_KANAL, &ch);
    if (e != ESP_OK) return e;
    adc_cali_curve_fitting_config_t cc = {
        .unit_id = ADC_UNIT_1, .atten = ADC_ATTEN_DB_12, .bitwidth = ADC_BITWIDTH_DEFAULT,
    };
    e = adc_cali_create_scheme_curve_fitting(&cc, &s_cali);
    if (e != ESP_OK) return e;
    s_adc_bereit = true;
    return ESP_OK;
}
#endif

int brille_akku_mv(void)
{
    const int n = 16;
    int32_t summe = 0;
#ifdef ARDUINO
    for (int i = 0; i < n; i++) summe += (int32_t)analogReadMilliVolts(BRILLE_AKKU_PIN);
#else
    if (!s_adc_bereit && akku_adc_init() != ESP_OK) {
        ESP_LOGE(TAG, "ADC fuer Akkumessung nicht verfuegbar");
        return -1;
    }
    for (int i = 0; i < n; i++) {
        int mv = 0;
        if (adc_oneshot_get_calibrated_result(s_adc, s_cali,
                (adc_channel_t)BRILLE_AKKU_ADC_KANAL, &mv) != ESP_OK) return -1;
        summe += mv;
    }
#endif
    return (int)((float)summe / n * BRILLE_AKKU_TEILER * BRILLE_AKKU_KORR + 0.5f);
}

int brille_akku_prozent(int mv)
{
    /* Grobe LiPo-Kennlinie bei kleiner Last. Unter WLAN-Last liegt die Spannung
     * tiefer, Prozent also nur als Richtwert anzeigen. */
    static const int16_t tab[][2] = {
        {4200, 100}, {4100, 90}, {4000, 78}, {3900, 65}, {3800, 50},
        {3750, 40},  {3700, 30}, {3650, 20}, {3600, 12}, {3500, 5}, {3300, 0},
    };
    const int n = sizeof(tab) / sizeof(tab[0]);
    if (mv >= tab[0][0]) return 100;
    if (mv <= tab[n - 1][0]) return 0;
    for (int i = 1; i < n; i++) {
        if (mv >= tab[i][0]) {
            int dv = tab[i - 1][0] - tab[i][0];
            int dp = tab[i - 1][1] - tab[i][1];
            return tab[i][1] + (mv - tab[i][0]) * dp / dv;
        }
    }
    return 0;
}

brille_akku_zustand_t brille_akku_zustand(int mv)
{
    if (mv < BRILLE_AKKU_KEINER_MV) return BRILLE_AKKU_KEINER;
    if (mv < BRILLE_AKKU_AUS_MV)    return BRILLE_AKKU_LEER;
    if (mv < BRILLE_AKKU_WARN_MV)   return BRILLE_AKKU_SCHWACH;
    return BRILLE_AKKU_OK;
}

/* ======================= Touch ======================= */

bool brille_touch_update(brille_touch_t *t, uint32_t rohwert)
{
    float v = (float)rohwert;
    if (!t->bereit) { t->ruhe = v; t->an = false; t->bereit = true; return false; }
    float schwelle = t->an ? BRILLE_TOUCH_FAKTOR - 0.10f : BRILLE_TOUCH_FAKTOR; /* Hysterese */
    t->an = v > t->ruhe * schwelle;
    if (!t->an) t->ruhe += (v - t->ruhe) * 0.01f;   /* Ruhewert langsam nachführen */
    return t->an;
}

/* ======================= Kamera ======================= */

void brille_cam_power_on(void)
{
    open_drain(BRILLE_CAM_PIN_PWDN, 0);    /* PWDN low = Kamera an */
    open_drain(BRILLE_CAM_PIN_RESET, 0);   /* Reset halten */
    warte_ms(10);
    gpio_set_level((gpio_num_t)BRILLE_CAM_PIN_RESET, 1);  /* loslassen, R31 zieht hoch */
    warte_ms(30);
}

void brille_cam_power_off(void)
{
    open_drain(BRILLE_CAM_PIN_RESET, 1);
    open_drain(BRILLE_CAM_PIN_PWDN, 1);    /* losgelassen -> 2,8 V -> Power-down */
}

int brille_cam_check_2v8(void)
{
    open_drain(BRILLE_CAM_PIN_PWDN, 1);
    open_drain(BRILLE_CAM_PIN_RESET, 1);
    warte_ms(5);
    return (gpio_get_level((gpio_num_t)BRILLE_CAM_PIN_PWDN) ? 1 : 0) |
           (gpio_get_level((gpio_num_t)BRILLE_CAM_PIN_RESET) ? 2 : 0);
}

#if BRILLE_HAT_KAMERA
void brille_cam_standard_config(camera_config_t *c, int i2c_port_geteilt)
{
    memset(c, 0, sizeof(*c));
    c->pin_pwdn  = -1;                    /* selbst als Open-Drain gesteuert */
    c->pin_reset = -1;
    c->pin_xclk  = BRILLE_CAM_PIN_XCLK;
    if (i2c_port_geteilt < 0) {
        c->pin_sccb_sda = BRILLE_I2C_PIN_SDA;
        c->pin_sccb_scl = BRILLE_I2C_PIN_SCL;
    } else {
        c->pin_sccb_sda  = -1;            /* vorhandenen Bus benutzen */
        c->pin_sccb_scl  = -1;
        c->sccb_i2c_port = i2c_port_geteilt;
    }
    c->pin_d0 = BRILLE_CAM_PIN_D0;  c->pin_d1 = BRILLE_CAM_PIN_D1;
    c->pin_d2 = BRILLE_CAM_PIN_D2;  c->pin_d3 = BRILLE_CAM_PIN_D3;
    c->pin_d4 = BRILLE_CAM_PIN_D4;  c->pin_d5 = BRILLE_CAM_PIN_D5;
    c->pin_d6 = BRILLE_CAM_PIN_D6;  c->pin_d7 = BRILLE_CAM_PIN_D7;
    c->pin_vsync = BRILLE_CAM_PIN_VSYNC;
    c->pin_href  = BRILLE_CAM_PIN_HREF;
    c->pin_pclk  = BRILLE_CAM_PIN_PCLK;
    c->xclk_freq_hz = BRILLE_CAM_XCLK_HZ;
    c->ledc_timer   = LEDC_TIMER_0;       /* XCLK belegt LEDC Timer 0 / Kanal 0 */
    c->ledc_channel = LEDC_CHANNEL_0;
    c->pixel_format = PIXFORMAT_JPEG;
    c->frame_size   = FRAMESIZE_HD;       /* 1280 x 720 */
    c->jpeg_quality = 12;                 /* kleiner = schöner, aber grössere Dateien */
    c->fb_count     = 2;
    c->fb_location  = CAMERA_FB_IN_PSRAM;
    c->grab_mode    = CAMERA_GRAB_LATEST;
}

esp_err_t brille_cam_init(const camera_config_t *cfg)
{
    camera_config_t std;
    if (!cfg) { brille_cam_standard_config(&std, -1); cfg = &std; }

    brille_cam_power_on();
    esp_err_t e = esp_camera_init(cfg);
    if (e != ESP_OK) {
        ESP_LOGE(TAG, "Kamera-Init fehlgeschlagen: 0x%x (0x105 = keine Antwort, 0x106 = unbekannter Sensor)", e);
        brille_cam_power_off();
        return e;
    }
    sensor_t *s = esp_camera_sensor_get();
    if (s->id.PID != BRILLE_CAM_PID)
        ESP_LOGW(TAG, "Sensor-ID 0x%04x, erwartet 0x%04x", s->id.PID, BRILLE_CAM_PID);

    s->set_whitebal(s, 1);      s->set_awb_gain(s, 1);
    s->set_exposure_ctrl(s, 1); s->set_gain_ctrl(s, 1);
    s->set_lenc(s, 1);          s->set_bpc(s, 1);     s->set_wpc(s, 1);
    s->set_vflip(s, BRILLE_CAM_VFLIP);
    s->set_hmirror(s, BRILLE_CAM_HMIRROR);
    return ESP_OK;
}

esp_err_t brille_cam_deinit(void)
{
    esp_err_t e = esp_camera_deinit();
    brille_cam_power_off();
    return e;
}
#endif /* BRILLE_HAT_KAMERA */

/* ======================= SD-NAND (ESP-IDF) ======================= */

#ifndef ARDUINO
esp_err_t brille_sd_mount(const char *mountpunkt, bool formatieren, sdmmc_card_t **karte)
{
    sdmmc_host_t host = SDMMC_HOST_DEFAULT();
    host.max_freq_khz = BRILLE_SD_FREQ_KHZ;

    sdmmc_slot_config_t slot = SDMMC_SLOT_CONFIG_DEFAULT();
    slot.clk = (gpio_num_t)BRILLE_SD_PIN_CLK;
    slot.cmd = (gpio_num_t)BRILLE_SD_PIN_CMD;
    slot.d0  = (gpio_num_t)BRILLE_SD_PIN_D0;
    slot.d1  = (gpio_num_t)BRILLE_SD_PIN_D1;
    slot.d2  = (gpio_num_t)BRILLE_SD_PIN_D2;
    slot.d3  = (gpio_num_t)BRILLE_SD_PIN_D3;

    esp_vfs_fat_sdmmc_mount_config_t mc = {
        .format_if_mount_failed = formatieren,
        .max_files = 5,
        .allocation_unit_size = 16 * 1024,
    };

    esp_err_t e = ESP_FAIL;
    for (int breite = 4; breite >= 1; breite -= 3) {
        slot.width = breite;
        e = esp_vfs_fat_sdmmc_mount(mountpunkt, &host, &slot, &mc, karte);
        if (e == ESP_OK) {
            if (breite == 1) ESP_LOGW(TAG, "SD-NAND nur im 1-Bit-Modus, D1-D3 pruefen");
            return ESP_OK;
        }
    }
    ESP_LOGE(TAG, "SD-NAND nicht gefunden: 0x%x", e);
    return e;
}
#endif
