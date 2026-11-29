#pragma once
#include <stdbool.h>
#include "esp_err.h"
#include "esp_http_server.h"

esp_err_t network_start(void);
esp_err_t network_register_handlers(httpd_handle_t server);
/* Called every second. True means setup expired: switch radio off and sleep. */
bool network_poll(void);
bool network_connected(void);
bool network_setup_active(void);
bool network_request_from_setup(httpd_req_t *req);
int network_setup_seconds(void);
esp_err_t network_setup_page(httpd_req_t *req);
void network_shutdown(void);
/* Vor esp_restart() oder Deep Sleep: WLAN-Daten im RTC-Speicher fuer genau ein
 * Aufwachen merken (nicht im Flash, Stromausfall loescht sie). */
void network_keep_for_restart(void);
