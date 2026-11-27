#include "network.h"
#include "portal_protocol.h"
#include "http_helpers.h"
#include <stdatomic.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/queue.h"
#include "esp_attr.h"
#include "esp_check.h"
#include "esp_event.h"
#include "esp_log.h"
#include "esp_mac.h"
#include "esp_netif.h"
#include "esp_random.h"
#include "esp_rom_crc.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "lwip/sockets.h"
#include "nvs_flash.h"

#define SETUP_SECONDS 180
#define RECONNECT_SECONDS 60
static const char *TAG = "network";
static atomic_bool s_setup, s_connected, s_stopping;
static atomic_uint s_ip;
static atomic_int s_dns_socket = -1;
static QueueHandle_t s_credentials;
static int64_t s_deadline, s_close_ap_at, s_retry_at, s_disconnected_at;
static bool s_have_credentials, s_wifi_started;
static char s_token[33];
extern const char setup_html_start[] asm("_binary_setup_html_start");
extern const char setup_html_end[] asm("_binary_setup_html_end");

static int64_t now_ms(void) { return esp_timer_get_time() / 1000; }

/* WLAN-Daten fuer genau ein Aufwachen: nach einem Update per WLAN (esp_restart)
 * oder aus dem Deep Sleep bis zur naechsten Beruehrung. Der RTC-Speicher
 * uebersteht beides, aber keinen Stromausfall; in den Flash kommt nichts.
 * Beim naechsten Start wird er gelesen und sofort geloescht.
 * Liegt die Variable in der neuen Firmware an anderer Stelle, passt die
 * Pruefsumme nicht und es kommt wie gewohnt das Setup-Portal. */
#define HANDOFF_MAGIC 0x49495057u
typedef struct {
    uint32_t magic, size;
    portal_credentials_t credentials;
    uint32_t crc;
} wifi_handoff_t;
static RTC_NOINIT_ATTR wifi_handoff_t s_handoff;

static uint32_t handoff_crc(void)
{
    return esp_rom_crc32_le(0, (const uint8_t *)&s_handoff, offsetof(wifi_handoff_t, crc));
}

void network_keep_for_restart(void)
{
    wifi_config_t config;
    if (!network_connected() || esp_wifi_get_config(WIFI_IF_STA, &config) != ESP_OK) return;
    memset(&s_handoff, 0, sizeof(s_handoff));
    const size_t ssid_len = strnlen((const char *)config.sta.ssid, sizeof(config.sta.ssid));
    const size_t password_len = strnlen((const char *)config.sta.password, sizeof(config.sta.password));
    if (ssid_len > 0 && ssid_len < sizeof(s_handoff.credentials.ssid)
        && password_len < sizeof(s_handoff.credentials.password)) {
        memcpy(s_handoff.credentials.ssid, config.sta.ssid, ssid_len);
        memcpy(s_handoff.credentials.password, config.sta.password, password_len);
        s_handoff.magic = HANDOFF_MAGIC;
        s_handoff.size = sizeof(s_handoff);
        s_handoff.crc = handoff_crc();
    }
    secure_clear(&config, sizeof(config));
}

/* Nur nach esp_restart() oder Deep Sleep und mit gueltiger Pruefsumme. Loescht immer. */
static bool take_handoff(portal_credentials_t *out)
{
    const portal_credentials_t *c = &s_handoff.credentials;
    const esp_reset_reason_t reset = esp_reset_reason();
    bool valid = (reset == ESP_RST_SW || reset == ESP_RST_DEEPSLEEP) && s_handoff.magic == HANDOFF_MAGIC
        && s_handoff.size == sizeof(s_handoff) && s_handoff.crc == handoff_crc()
        && c->ssid[0] && memchr(c->ssid, 0, sizeof(c->ssid)) && memchr(c->password, 0, sizeof(c->password));
    if (valid) *out = *c;
    secure_clear(&s_handoff, sizeof(s_handoff));
    return valid;
}

bool network_setup_active(void) { return atomic_load(&s_setup); }
bool network_connected(void)
{
    return atomic_load(&s_connected) && !atomic_load(&s_setup) && !atomic_load(&s_stopping);
}
int network_setup_seconds(void)
{
    int64_t remaining = s_deadline - now_ms();
    return atomic_load(&s_setup) && remaining > 0 ? (remaining + 999) / 1000 : 0;
}

bool network_request_from_setup(httpd_req_t *req)
{
    if (!atomic_load(&s_setup) || atomic_load(&s_stopping)) return false;
    struct sockaddr_storage local = {0};
    socklen_t len = sizeof(local);
    if (getsockname(httpd_req_to_sockfd(req), (struct sockaddr *)&local, &len) != 0) return false;
    const in_addr_t setup_ip = inet_addr("192.168.4.1");
    if (local.ss_family == AF_INET)
        return ((const struct sockaddr_in *)&local)->sin_addr.s_addr == setup_ip;
#if CONFIG_LWIP_IPV6
    /* Mit IPv6 oeffnet esp_http_server Dual-Stack-Sockets: Eine IPv4-Verbindung
     * meldet die lokale Adresse dann als ::ffff:192.168.4.1 (AF_INET6). */
    if (local.ss_family == AF_INET6) {
        static const uint8_t v4_mapped_prefix[12] = {0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0xff, 0xff};
        const uint8_t *addr = ((const struct sockaddr_in6 *)&local)->sin6_addr.s6_addr;
        in_addr_t v4;
        memcpy(&v4, addr + 12, sizeof(v4));
        return memcmp(addr, v4_mapped_prefix, sizeof(v4_mapped_prefix)) == 0 && v4 == setup_ip;
    }
#endif
    return false;
}

static bool canonical_host(httpd_req_t *req)
{
    char host[32];
    return httpd_req_get_hdr_value_str(req, "Host", host, sizeof(host)) == ESP_OK
        && (strcmp(host, "192.168.4.1") == 0 || strcmp(host, "192.168.4.1:80") == 0);
}

static void private_headers(httpd_req_t *req)
{
    httpd_resp_set_hdr(req, "Cache-Control", "no-store");
    httpd_resp_set_hdr(req, "X-Content-Type-Options", "nosniff");
    httpd_resp_set_hdr(req, "Referrer-Policy", "no-referrer");
    httpd_resp_set_hdr(req, "Content-Security-Policy", "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; form-action 'self'");
}

esp_err_t network_setup_page(httpd_req_t *req)
{
    if (!network_request_from_setup(req)) return httpd_resp_send_err(req, HTTPD_404_NOT_FOUND, "Not found");
    private_headers(req);
    if (!canonical_host(req)) {
        httpd_resp_set_status(req, "302 Found");
        httpd_resp_set_hdr(req, "Location", "http://192.168.4.1/");
        return httpd_resp_sendstr(req, "WLAN einrichten: http://192.168.4.1/");
    }
    httpd_resp_set_type(req, "text/html; charset=utf-8");
    return httpd_resp_send(req, setup_html_start, setup_html_end - setup_html_start);
}

static esp_err_t token_handler(httpd_req_t *req)
{
    if (!network_request_from_setup(req) || !canonical_host(req))
        return httpd_resp_send_err(req, HTTPD_403_FORBIDDEN, "Setup only");
    private_headers(req);
    httpd_resp_set_type(req, "text/plain");
    return httpd_resp_sendstr(req, s_token);
}

static esp_err_t setup_status_handler(httpd_req_t *req)
{
    if (!network_request_from_setup(req) || !canonical_host(req))
        return httpd_resp_send_err(req, HTTPD_404_NOT_FOUND, "Not found");
    esp_ip4_addr_t ip = {.addr = atomic_load(&s_ip)};
    char response[120];
    snprintf(response, sizeof(response), "{\"connected\":%s,\"ip\":\"" IPSTR "\",\"seconds\":%d}",
             atomic_load(&s_connected) ? "true" : "false", IP2STR(&ip), network_setup_seconds());
    private_headers(req);
    httpd_resp_set_type(req, "application/json");
    return httpd_resp_sendstr(req, response);
}

static esp_err_t credentials_handler(httpd_req_t *req)
{
    if (!network_request_from_setup(req) || !canonical_host(req))
        return httpd_resp_send_err(req, HTTPD_403_FORBIDDEN, "Setup only");
    char type[64];
    if (httpd_req_get_hdr_value_str(req, "Content-Type", type, sizeof(type)) != ESP_OK
        || strcmp(type, "application/x-www-form-urlencoded") != 0
        || req->content_len == 0 || req->content_len >= 512)
        return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Invalid form");
    char body[512];
    size_t received = 0;
    while (received < req->content_len) {
        int n = httpd_req_recv(req, body+received, req->content_len-received);
        if (n <= 0) {
            secure_clear(body, sizeof(body));
            return ESP_FAIL; /* bounded server receive timeout, no endless retry */
        }
        received += n;
    }
    portal_credentials_t credentials;
    bool valid = portal_parse_form(body, received, &credentials);
    secure_clear(body, sizeof(body));
    /* Fixed-size comparison, and token must originate from the local AP page. */
    unsigned mismatch = 0;
    for (size_t i = 0; i < 32; i++) mismatch |= (unsigned char)credentials.token[i] ^ (unsigned char)s_token[i];
    valid = valid && !mismatch && network_request_from_setup(req);
    BaseType_t queued = valid ? xQueueSend(s_credentials, &credentials, 0) : pdFALSE;
    secure_clear(&credentials, sizeof(credentials));
    private_headers(req);
    if (!valid) return httpd_resp_send_err(req, HTTPD_400_BAD_REQUEST, "Invalid credentials or token");
    if (queued != pdTRUE) return respond_unavailable(req, "Please wait");
    httpd_resp_set_status(req, "202 Accepted");
    return httpd_resp_sendstr(req, "Verbindung wird versucht. Zugangsdaten werden nur im RAM gehalten.");
}

static esp_err_t captive_handler(httpd_req_t *req, httpd_err_code_t error)
{
    if (network_request_from_setup(req)) return network_setup_page(req);
    return httpd_resp_send_err(req, HTTPD_404_NOT_FOUND, "Not found");
}

static void on_event(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        ip_event_got_ip_t *event = data;
        atomic_store(&s_ip, event->ip_info.ip.addr);
        atomic_store(&s_connected, true);
        ESP_LOGI(TAG, "Station verbunden, Webseite http://" IPSTR "/", IP2STR(&event->ip_info.ip));
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        atomic_store(&s_connected, false);
        atomic_store(&s_ip, 0);
    }
}

static void dns_task(void *arg)
{
    int sock = (int)(intptr_t)arg;
    uint8_t query[512], reply[528];
    while (atomic_load(&s_setup) && !atomic_load(&s_stopping)) {
        struct sockaddr_in peer;
        socklen_t size = sizeof(peer);
        int n = recvfrom(sock, query, sizeof(query), 0, (struct sockaddr *)&peer, &size);
        if (n <= 0) continue;
        size_t len = portal_dns_reply(query, n, reply, sizeof(reply));
        if (len) sendto(sock, reply, len, 0, (struct sockaddr *)&peer, size);
    }
    close(sock);
    atomic_store(&s_dns_socket, -1);
    vTaskDelete(NULL);
}

/* Setup-Passwort zum Abtippen: 10 Zeichen ohne Verwechsler (0/o, 1/l/i).
 * 31 Zeichen hoch 10 sind etwa 49 Bit. Das Passwort gilt nur einmal und
 * hoechstens 180 s, reicht aber auch gegen spaeteres Knacken eines
 * mitgeschnittenen WPA2-Handshakes. */
#define SETUP_PASSWORD_LEN 10
static void random_readable(char *out, size_t len)
{
    static const char alphabet[] = "23456789abcdefghjkmnpqrstuvwxyz";
    const uint32_t n = sizeof(alphabet) - 1;
    const uint32_t limit = UINT32_MAX - (UINT32_MAX % n); /* ohne Modulo-Verzerrung */
    for (size_t i = 0; i < len; i++) {
        uint32_t r;
        do { r = esp_random(); } while (r >= limit);
        out[i] = alphabet[r % n];
    }
    out[len] = 0;
}

static void random_hex(char *out, size_t bytes)
{
    const char hex_digits[] = "0123456789abcdef";
    for (size_t i = 0; i < bytes; i++) {
        uint8_t random;
        esp_fill_random(&random, 1);
        out[2*i] = hex_digits[random >> 4]; out[2*i+1] = hex_digits[random & 15];
    }
    out[bytes*2] = 0;
}

esp_err_t network_start(void)
{
    ESP_RETURN_ON_ERROR(nvs_flash_init(), TAG, "NVS init; no automatic erasure");
    ESP_RETURN_ON_ERROR(esp_netif_init(), TAG, "netif");
    ESP_RETURN_ON_ERROR(esp_event_loop_create_default(), TAG, "events");
    esp_netif_t *ap = esp_netif_create_default_wifi_ap();
    esp_netif_t *sta = esp_netif_create_default_wifi_sta();
    ESP_RETURN_ON_FALSE(ap && sta, ESP_ERR_NO_MEM, TAG, "network interfaces");
    ESP_RETURN_ON_ERROR(esp_netif_set_hostname(sta, "iip-brille"), TAG, "hostname");
    s_credentials = xQueueCreate(1, sizeof(portal_credentials_t));
    ESP_RETURN_ON_FALSE(s_credentials, ESP_ERR_NO_MEM, TAG, "credentials queue");
    wifi_init_config_t init = WIFI_INIT_CONFIG_DEFAULT();
    init.nvs_enable = 0;
    ESP_RETURN_ON_ERROR(esp_wifi_init(&init), TAG, "wifi init");
    ESP_RETURN_ON_ERROR(esp_wifi_set_storage(WIFI_STORAGE_RAM), TAG, "RAM credentials");
    ESP_RETURN_ON_ERROR(esp_event_handler_register(WIFI_EVENT, WIFI_EVENT_STA_DISCONNECTED, on_event, NULL), TAG, "events");
    ESP_RETURN_ON_ERROR(esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, on_event, NULL), TAG, "IP events");
    /* Start in station mode first so the hardware RNG has RF entropy. No AP
     * is ever broadcast with an empty/default password. */
    ESP_RETURN_ON_ERROR(esp_wifi_set_mode(WIFI_MODE_STA), TAG, "station");
    ESP_RETURN_ON_ERROR(esp_wifi_start(), TAG, "radio");
    s_wifi_started = true;
    random_hex(s_token, 16);
    char password[SETUP_PASSWORD_LEN + 1];
    random_readable(password, SETUP_PASSWORD_LEN);
    ESP_RETURN_ON_ERROR(esp_wifi_stop(), TAG, "pause radio for AP configuration");
    uint8_t mac[6];
    ESP_RETURN_ON_ERROR(esp_read_mac(mac, ESP_MAC_WIFI_SOFTAP), TAG, "MAC");
    wifi_config_t config = {.ap = {.channel = 6, .max_connection = 1, .authmode = WIFI_AUTH_WPA2_PSK}};
    snprintf((char *)config.ap.ssid, sizeof(config.ap.ssid), "IIP-Brille-%02X%02X%02X", mac[3], mac[4], mac[5]);
    config.ap.ssid_len = strlen((char *)config.ap.ssid);
    strlcpy((char *)config.ap.password, password, sizeof(config.ap.password));
    ESP_RETURN_ON_ERROR(esp_wifi_set_mode(WIFI_MODE_APSTA), TAG, "setup mode");
    ESP_RETURN_ON_ERROR(esp_wifi_set_config(WIFI_IF_AP, &config), TAG, "setup config");
    ESP_RETURN_ON_ERROR(esp_wifi_start(), TAG, "start protected setup AP");
    ESP_RETURN_ON_ERROR(esp_wifi_set_ps(WIFI_PS_MIN_MODEM), TAG, "power saving");
    esp_netif_dhcps_stop(ap);
    esp_netif_dns_info_t dns = {.ip = {.type = ESP_IPADDR_TYPE_V4, .u_addr.ip4.addr = inet_addr("192.168.4.1")}};
    ESP_RETURN_ON_ERROR(esp_netif_set_dns_info(ap, ESP_NETIF_DNS_MAIN, &dns), TAG, "DHCP DNS");
    uint8_t offer_dns = 1;
    ESP_RETURN_ON_ERROR(esp_netif_dhcps_option(ap, ESP_NETIF_OP_SET, ESP_NETIF_DOMAIN_NAME_SERVER, &offer_dns, sizeof(offer_dns)), TAG, "DNS offer");
    ESP_RETURN_ON_ERROR(esp_netif_dhcps_start(ap), TAG, "DHCP start");
    s_deadline = now_ms() + SETUP_SECONDS * 1000;
    atomic_store(&s_setup, true);
    int sock = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
    ESP_RETURN_ON_FALSE(sock >= 0, ESP_FAIL, TAG, "DNS socket");
    struct sockaddr_in addr = {.sin_family = AF_INET, .sin_port = htons(53), .sin_addr.s_addr = inet_addr("192.168.4.1")};
    struct timeval timeout = {.tv_sec = 1};
    setsockopt(sock, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout));
    if (bind(sock, (struct sockaddr *)&addr, sizeof(addr)) != 0) { close(sock); return ESP_FAIL; }
    atomic_store(&s_dns_socket, sock);
    if (xTaskCreate(dns_task, "portal_dns", 3072, (void *)(intptr_t)sock, 4, NULL) != pdPASS) {
        close(sock); atomic_store(&s_dns_socket, -1); return ESP_ERR_NO_MEM;
    }
    /* Bootstrap key is available only at the physically connected USB console.
     * Never log the user's router/hotspot password or return it via HTTP. */
    printf("\nSetup-WLAN: %s\nEinmaliges Setup-Passwort (nur USB): %s\nPortal: http://192.168.4.1/ (max. %d s)\n",
           config.ap.ssid, password, SETUP_SECONDS);
    secure_clear(password, sizeof(password));
    secure_clear(&config, sizeof(config));
    /* Nach Update oder Deep Sleep: gerettete WLAN-Daten wie aus dem Portal verwenden. Das
     * Setup-WLAN laeuft trotzdem, falls die Verbindung nicht klappt. */
    portal_credentials_t kept;
    if (take_handoff(&kept)) {
        if (xQueueSend(s_credentials, &kept, 0) == pdTRUE)
            ESP_LOGI(TAG, "WLAN-Daten vom Neustart uebernommen, verbinde ohne Portal");
        secure_clear(&kept, sizeof(kept));
    }
    return ESP_OK;
}

esp_err_t network_register_handlers(httpd_handle_t server)
{
    ESP_RETURN_ON_ERROR(httpd_register_uri_handler(server, &(httpd_uri_t){.uri="/setup/token", .method=HTTP_GET, .handler=token_handler}), TAG, "token route");
    ESP_RETURN_ON_ERROR(httpd_register_uri_handler(server, &(httpd_uri_t){.uri="/setup/status", .method=HTTP_GET, .handler=setup_status_handler}), TAG, "setup status");
    ESP_RETURN_ON_ERROR(httpd_register_uri_handler(server, &(httpd_uri_t){.uri="/setup", .method=HTTP_POST, .handler=credentials_handler}), TAG, "setup route");
    return httpd_register_err_handler(server, HTTPD_404_NOT_FOUND, captive_handler);
}

bool network_poll(void)
{
    int64_t now = now_ms();
    if (atomic_load(&s_setup) && now >= s_deadline) {
        atomic_store(&s_setup, false);
        if (!atomic_load(&s_connected)) { network_shutdown(); return true; }
        ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    }
    if (atomic_load(&s_setup) && atomic_load(&s_connected)) {
        if (!s_close_ap_at) s_close_ap_at = now + 3000; /* status page can show IP */
        if (now >= s_close_ap_at) {
            atomic_store(&s_setup, false);
            ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
            ESP_LOGI(TAG, "Setup-AP beendet; nur Station aktiv");
        }
    } else if (!atomic_load(&s_connected)) s_close_ap_at = 0;
    portal_credentials_t credentials;
    if (xQueueReceive(s_credentials, &credentials, 0) == pdTRUE) {
        if (atomic_load(&s_setup) && !atomic_load(&s_connected)) {
            wifi_config_t config = {0};
            memcpy(config.sta.ssid, credentials.ssid, strlen(credentials.ssid));
            memcpy(config.sta.password, credentials.password, strlen(credentials.password));
            config.sta.threshold.authmode = WIFI_AUTH_WPA2_PSK;
            config.sta.pmf_cfg.capable = true;
            esp_wifi_disconnect();
            esp_err_t err = esp_wifi_set_config(WIFI_IF_STA, &config);
            secure_clear(&config, sizeof(config));
            if (err == ESP_OK) { s_have_credentials = true; esp_wifi_connect(); s_retry_at = now + 5000; }
            else ESP_LOGW(TAG, "WLAN-Konfiguration abgelehnt: %s", esp_err_to_name(err));
        }
        secure_clear(&credentials, sizeof(credentials));
    }
    if (s_have_credentials && !atomic_load(&s_connected)) {
        if (!s_disconnected_at) s_disconnected_at = now;
        if (!atomic_load(&s_setup) && now - s_disconnected_at >= RECONNECT_SECONDS * 1000) {
            network_shutdown(); return true;
        }
        if (now >= s_retry_at) { esp_wifi_connect(); s_retry_at = now + 5000; }
    } else s_disconnected_at = 0;
    return false;
}

void network_shutdown(void)
{
    atomic_store(&s_stopping, true);
    atomic_store(&s_setup, false);
    atomic_store(&s_connected, false);
    if (s_wifi_started) esp_wifi_stop();
}
