#include "imu_idle.h"
#include <stdatomic.h>
#include <stdio.h>
#include "brille_pins.h"
#include "esp_attr.h"
#include "driver/gpio.h"
#include "driver/i2c_master.h"
#include "esp_check.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

/* Register und Bits laut ST-Treiber lsm6dsm_reg.h (STMicroelectronics/lsm6dsm-pid). */
#define REG_CTRL1_XL    0x10  /* odr_xl bits 7-4, fs_xl bits 3-2 */
#define REG_CTRL2_G     0x11  /* Gyroskop, 0 = aus */
#define REG_CTRL3_C     0x12  /* bdu bit 6, h_lactive bit 5, pp_od bit 4, if_inc bit 2, sw_reset bit 0 */
#define REG_CTRL6_C     0x15  /* xl_hm_mode bit 4: 1 = Normal/Low-Power statt High-Performance */
#define REG_WAKE_UP_SRC 0x1B  /* sleep_state_ia bit 4 */
#define REG_TAP_CFG     0x58  /* interrupts_enable bit 7, inact_en bits 6-5, lir bit 0 */
#define REG_WAKE_UP_THS 0x5B  /* wk_ths bits 5-0 */
#define REG_WAKE_UP_DUR 0x5C  /* sleep_dur bits 3-0 (1 LSB = 512 / ODR) */
#define REG_MD1_CFG     0x5E  /* int1_inact_state bit 7 */

#define ODR_26HZ        (2u << 4)
#define FS_2G           (0u << 2)
#define INACT_XL_ONLY   (1u << 5)  /* Inaktivitaet erkennen, Gyroskop unberuehrt (ist ohnehin aus) */

/* Bewegungsschwelle: 1 LSB = Messbereich / 64, bei +-2 g also etwa 31 mg.
 * 3 = etwa 94 mg: Am Kopf bewegt man sich fast immer mehr, Klopfen auf den
 * Tisch ist nur ein kurzer Stoss. */
#define WAKE_THRESHOLD  3
/* Stillliegen bis zur Meldung: 1 LSB = 512 / 26 Hz = 19,7 s; 6 = etwa 2 min. */
#define SLEEP_DURATION  6

static const char *TAG = "imu";
static atomic_bool s_ready;
static atomic_uint s_rises, s_falls;

/* Zaehlt jede Flanke an INT1, damit auch kurze Pulse sichtbar werden. */
static void IRAM_ATTR int1_isr(void *arg)
{
    if (gpio_get_level(BRILLE_IMU_PIN_INT1)) atomic_fetch_add(&s_rises, 1);
    else atomic_fetch_add(&s_falls, 1);
}

static esp_err_t write_reg(i2c_master_dev_handle_t dev, uint8_t reg, uint8_t value)
{
    const uint8_t data[2] = {reg, value};
    return i2c_master_transmit(dev, data, sizeof(data), 50);
}

static esp_err_t read_reg(i2c_master_dev_handle_t dev, uint8_t reg, uint8_t *value)
{
    return i2c_master_transmit_receive(dev, &reg, 1, value, 1, 50);
}

static esp_err_t configure(i2c_master_dev_handle_t dev)
{
    uint8_t id = 0;
    ESP_RETURN_ON_ERROR(read_reg(dev, BRILLE_IMU_REG_WHO_AM_I, &id), TAG, "keine Antwort");
    ESP_RETURN_ON_FALSE(id == BRILLE_IMU_WHO_AM_I, ESP_ERR_NOT_FOUND, TAG, "WHO_AM_I 0x%02X", id);
    /* Die IMU bleibt bei einem Neustart des ESP32 an: erst zuruecksetzen. */
    ESP_RETURN_ON_ERROR(write_reg(dev, REG_CTRL3_C, 0x01), TAG, "reset");
    vTaskDelay(pdMS_TO_TICKS(20));
    /* BDU + Auto-Increment; INT1 push-pull, aktiv high (Standard). */
    ESP_RETURN_ON_ERROR(write_reg(dev, REG_CTRL3_C, 0x44), TAG, "ctrl3");
    ESP_RETURN_ON_ERROR(write_reg(dev, REG_CTRL2_G, 0x00), TAG, "gyro aus");
    ESP_RETURN_ON_ERROR(write_reg(dev, REG_CTRL6_C, 0x10), TAG, "low power");
    ESP_RETURN_ON_ERROR(write_reg(dev, REG_CTRL1_XL, ODR_26HZ | FS_2G), TAG, "accel");
    ESP_RETURN_ON_ERROR(write_reg(dev, REG_WAKE_UP_THS, WAKE_THRESHOLD), TAG, "schwelle");
    ESP_RETURN_ON_ERROR(write_reg(dev, REG_WAKE_UP_DUR, SLEEP_DURATION), TAG, "dauer");
    ESP_RETURN_ON_ERROR(write_reg(dev, REG_TAP_CFG, 0x80 | INACT_XL_ONLY), TAG, "inaktivitaet");
    ESP_RETURN_ON_ERROR(write_reg(dev, REG_MD1_CFG, 0x80), TAG, "int1");
    uint8_t src = 0;
    read_reg(dev, REG_WAKE_UP_SRC, &src);
    ESP_LOGI(TAG, "LSM6DSM bereit: Schwelle %d mg, still nach %d s, WAKE_UP_SRC 0x%02X",
             WAKE_THRESHOLD * 2000 / 64, SLEEP_DURATION * 512 / 26, src);
    return ESP_OK;
}

static esp_err_t open_bus(i2c_master_bus_handle_t *bus, i2c_master_dev_handle_t *dev)
{
    i2c_master_bus_config_t bus_config = {
        .i2c_port = -1,
        .sda_io_num = BRILLE_I2C_PIN_SDA,
        .scl_io_num = BRILLE_I2C_PIN_SCL,
        .clk_source = I2C_CLK_SRC_DEFAULT,
        .glitch_ignore_cnt = 7,
        .flags.enable_internal_pullup = false, /* 4,7k auf der Platine */
    };
    i2c_device_config_t dev_config = {
        .dev_addr_length = I2C_ADDR_BIT_LEN_7,
        .device_address = BRILLE_IMU_I2C_ADDR,
        .scl_speed_hz = 100000,
    };
    esp_err_t err = i2c_new_master_bus(&bus_config, bus);
    if (err == ESP_OK) err = i2c_master_bus_add_device(*bus, &dev_config, dev);
    return err;
}

/* Bus sofort wieder freigeben, die Kamera braucht dieselben Pins. */
static void close_bus(i2c_master_bus_handle_t bus, i2c_master_dev_handle_t dev)
{
    if (dev) i2c_master_bus_rm_device(dev);
    if (bus) i2c_del_master_bus(bus);
}

esp_err_t imu_idle_init(void)
{
    i2c_master_bus_handle_t bus = NULL;
    i2c_master_dev_handle_t dev = NULL;
    esp_err_t err = open_bus(&bus, &dev);
    if (err == ESP_OK) err = configure(dev);
    close_bus(bus, dev);
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "IMU nicht eingerichtet (%s): keine Ruheerkennung", esp_err_to_name(err));
        return err;
    }
    gpio_set_intr_type(BRILLE_IMU_PIN_INT1, GPIO_INTR_ANYEDGE);
    esp_err_t isr = gpio_install_isr_service(0);
    if (isr == ESP_OK || isr == ESP_ERR_INVALID_STATE) gpio_isr_handler_add(BRILLE_IMU_PIN_INT1, int1_isr, NULL);
    atomic_store(&s_ready, true);
    return ESP_OK;
}

int imu_idle_sleep_state(void)
{
    i2c_master_bus_handle_t bus = NULL;
    i2c_master_dev_handle_t dev = NULL;
    uint8_t src = 0;
    esp_err_t err = open_bus(&bus, &dev);
    if (err == ESP_OK) err = read_reg(dev, REG_WAKE_UP_SRC, &src);
    close_bus(bus, dev);
    return err != ESP_OK ? -1 : (src & 0x10) != 0; /* sleep_state_ia, bit 4 */
}

int imu_idle_debug(char *out, size_t size)
{
    static const uint8_t regs[] = {REG_CTRL1_XL, REG_CTRL3_C, REG_CTRL6_C, REG_WAKE_UP_SRC,
                                   REG_TAP_CFG, REG_WAKE_UP_THS, REG_WAKE_UP_DUR, REG_MD1_CFG};
    static const char *names[] = {"ctrl1_xl", "ctrl3_c", "ctrl6_c", "wake_up_src",
                                  "tap_cfg", "wake_up_ths", "wake_up_dur", "md1_cfg"};
    int n = snprintf(out, size, "{\"ready\":%s,\"int1\":%d,\"rises\":%u,\"falls\":%u",
                     imu_idle_ready() ? "true" : "false", imu_idle_pin_level(),
                     atomic_load(&s_rises), atomic_load(&s_falls));
    i2c_master_bus_handle_t bus = NULL;
    i2c_master_dev_handle_t dev = NULL;
    esp_err_t err = open_bus(&bus, &dev);
    for (size_t i = 0; err == ESP_OK && i < sizeof(regs) && n > 0 && (size_t)n < size; i++) {
        uint8_t value = 0;
        err = read_reg(dev, regs[i], &value);
        if (err == ESP_OK) n += snprintf(out + n, size - n, ",\"%s\":\"0x%02X\"", names[i], value);
    }
    close_bus(bus, dev);
    if (n > 0 && (size_t)n < size)
        n += snprintf(out + n, size - n, ",\"i2c\":\"%s\"}", esp_err_to_name(err));
    return n;
}

bool imu_idle_ready(void) { return atomic_load(&s_ready); }
int imu_idle_pin_level(void) { return gpio_get_level(BRILLE_IMU_PIN_INT1); }
unsigned imu_idle_still_events(void) { return atomic_load(&s_rises); }
