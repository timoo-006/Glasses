#pragma once
#include <stddef.h>
#include <stdint.h>
#include <stdbool.h>

typedef struct {
    char ssid[33];
    char password[64];
    char token[33];
} portal_credentials_t;

/* Strict URL-encoded form, exactly these three fields, no embedded NULs. */
bool portal_parse_form(const char *body, size_t len, portal_credentials_t *out);
/* One uncompressed DNS question, A/IN only; other types receive no answers. */
size_t portal_dns_reply(const uint8_t *query, size_t len, uint8_t *reply, size_t capacity);
void secure_clear(void *buffer, size_t length);
