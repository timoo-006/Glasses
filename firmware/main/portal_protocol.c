#include "portal_protocol.h"
#include <string.h>

void secure_clear(void *buffer, size_t length)
{
    volatile unsigned char *p = buffer;
    while (length--) *p++ = 0;
}

static int hex(char c)
{
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

static bool decode(const char *src, size_t n, char *dest, size_t cap)
{
    size_t written = 0;
    for (size_t i = 0; i < n; i++) {
        unsigned char c = src[i];
        if (c == '+') c = ' ';
        else if (c == '%') {
            if (i + 2 >= n || hex(src[i+1]) < 0 || hex(src[i+2]) < 0) return false;
            c = (hex(src[i+1]) << 4) | hex(src[i+2]);
            i += 2;
        }
        if (c == 0 || c < 32 || c == 127 || written + 1 >= cap) return false;
        dest[written++] = c;
    }
    dest[written] = 0;
    return true;
}

bool portal_parse_form(const char *body, size_t len, portal_credentials_t *out)
{
    memset(out, 0, sizeof(*out));
    size_t pos = 0;
    unsigned fields = 0;
    while (pos < len) {
        size_t end = pos;
        while (end < len && body[end] != '&') end++;
        size_t eq = pos;
        while (eq < end && body[eq] != '=') eq++;
        if (eq == end) goto invalid;
        unsigned bit;
        char *dest;
        size_t cap;
        if (eq-pos == 4 && memcmp(body+pos, "ssid", 4) == 0) {
            bit = 1; dest = out->ssid; cap = sizeof(out->ssid);
        } else if (eq-pos == 8 && memcmp(body+pos, "password", 8) == 0) {
            bit = 2; dest = out->password; cap = sizeof(out->password);
        } else if (eq-pos == 5 && memcmp(body+pos, "token", 5) == 0) {
            bit = 4; dest = out->token; cap = sizeof(out->token);
        } else goto invalid;
        if ((fields & bit) || !decode(body+eq+1, end-eq-1, dest, cap)) goto invalid;
        fields |= bit;
        pos = end + 1;
    }
    /* No open target networks. 8..63 byte WPA2/WPA3 passphrase. */
    if (fields == 7 && out->ssid[0] && strlen(out->password) >= 8 && strlen(out->token) == 32) return true;
invalid:
    secure_clear(out, sizeof(*out));
    return false;
}

size_t portal_dns_reply(const uint8_t *query, size_t len, uint8_t *reply, size_t capacity)
{
    if (len < 17 || len > 512 || (query[2] & 0xf8) || query[4] != 0 || query[5] != 1) return 0;
    size_t pos = 12, name_len = 0;
    while (pos < len && query[pos]) {
        unsigned label = query[pos++];
        if (label > 63 || pos + label >= len || (name_len += label + 1) > 254) return 0;
        pos += label;
    }
    if (pos >= len || pos + 5 > len) return 0;
    pos++;
    bool ipv4 = query[pos] == 0 && query[pos+1] == 1 && query[pos+2] == 0 && query[pos+3] == 1;
    size_t question_end = pos + 4;
    size_t total = question_end + (ipv4 ? 16 : 0);
    if (total > capacity) return 0;
    memcpy(reply, query, question_end);
    reply[2] = 0x80 | (query[2] & 1); /* response, preserve recursion-desired */
    reply[3] = 0;
    reply[6] = 0; reply[7] = ipv4 ? 1 : 0;
    memset(reply+8, 0, 4);
    if (ipv4) {
        const uint8_t answer[16] = {0xc0,12, 0,1, 0,1, 0,0,0,0, 0,4, 192,168,4,1};
        memcpy(reply+question_end, answer, sizeof(answer));
    }
    return total;
}
