/* Standalone tests of the production C parser and battery policy.
 * Run with a host C compiler; no ESP or mock copy of the algorithm required. */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "portal_protocol.h"
#include "power_policy.h"

int main(void)
{
    assert(battery_must_sleep(-1, false));
    assert(battery_must_sleep(0, false));
    assert(battery_must_sleep(2499, false));
    assert(battery_must_sleep(3299, false));
    assert(!battery_must_sleep(3300, false));
    assert(battery_must_sleep(3500, true));
    assert(battery_must_sleep(3599, true));
    assert(!battery_must_sleep(3600, true));
    assert(!battery_must_sleep(4200, false));

    portal_credentials_t value;
    const char *valid = "ssid=Test+WLAN&password=pass%26word&token=0123456789abcdef0123456789abcdef";
    assert(portal_parse_form(valid, strlen(valid), &value));
    assert(strcmp(value.ssid, "Test WLAN") == 0);
    assert(strcmp(value.password, "pass&word") == 0);
    const char *bad[] = {
        "ssid=Test&password=short&token=0123456789abcdef0123456789abcdef",
        "ssid=Test&password=&token=0123456789abcdef0123456789abcdef",
        "ssid=Test&password=12345678&token=short",
        "ssid=Test%00bad&password=12345678&token=0123456789abcdef0123456789abcdef",
        "ssid=Test%GG&password=12345678&token=0123456789abcdef0123456789abcdef",
        "ssid=Test%&password=12345678&token=0123456789abcdef0123456789abcdef",
        "ssid=Test&password=12345678&token=0123456789abcdef0123456789abcdef&ssid=Again",
        "ssid=Test&password=12345678&token=0123456789abcdef0123456789abcdef&other=1",
        "ssid=123456789012345678901234567890123&password=12345678&token=0123456789abcdef0123456789abcdef",
        "ssid=&password=12345678&token=0123456789abcdef0123456789abcdef",
    };
    for (size_t i = 0; i < sizeof(bad)/sizeof(bad[0]); i++) {
        assert(!portal_parse_form(bad[i], strlen(bad[i]), &value));
        for (size_t j = 0; j < sizeof(value); j++) assert(((unsigned char *)&value)[j] == 0);
    }
    unsigned char query[] = {0x12,0x34,1,0,0,1,0,0,0,0,0,0,1,'a',0,0,1,0,1};
    unsigned char reply[528];
    size_t length = portal_dns_reply(query, sizeof(query), reply, sizeof(reply));
    assert(length == sizeof(query)+16 && reply[7] == 1 && reply[length-4] == 192 && reply[length-1] == 1);
    assert(reply[0] == 0x12 && reply[1] == 0x34);
    for (size_t n = 0; n < sizeof(query); n++) assert(portal_dns_reply(query, n, reply, sizeof(reply)) == 0);
    assert(portal_dns_reply(query, sizeof(query), reply, 10) == 0);
    query[16] = 28; /* AAAA: empty response, never an IPv4 answer in an AAAA RR */
    assert(portal_dns_reply(query, sizeof(query), reply, sizeof(reply)) == sizeof(query) && reply[7] == 0);
    query[12] = 0xc0; /* reject pointers/compressed names, including loops */
    assert(portal_dns_reply(query, sizeof(query), reply, sizeof(reply)) == 0);
    memset(&value, 0x55, sizeof(value));
    secure_clear(&value, sizeof(value));
    for (size_t j = 0; j < sizeof(value); j++) assert(((unsigned char *)&value)[j] == 0);
    puts("Battery thresholds/recovery, form validation and DNS bounds passed.");
    return 0;
}
