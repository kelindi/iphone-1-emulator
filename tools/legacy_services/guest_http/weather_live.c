#include "weather_mailbox.h"
#include "weather.h"

static volatile struct weather_mailbox mailbox __attribute__((aligned(WEATHER_PAGE)));
extern void own_weather_wait(void);
extern void own_weather_set_clock(unsigned seconds);
static volatile struct weather_mailbox clock_mailbox __attribute__((aligned(WEATHER_PAGE)));

void own_weather_clock_start(void) {
    clock_mailbox.magic[0] = WEATHER_MAGIC_0;
    clock_mailbox.magic[1] = WEATHER_MAGIC_1;
    clock_mailbox.magic[2] = WEATHER_MAGIC_2;
    clock_mailbox.magic[3] = WEATHER_MAGIC_3;
    clock_mailbox.state = WEATHER_CLOCK_WAITING;
}

void own_weather_clock_poll(void) {
    if (clock_mailbox.state == WEATHER_CLOCK_READY) {
        unsigned seconds = clock_mailbox.size;
        clock_mailbox.state = 0;
        if (seconds >= 946684800u && seconds <= 2147483647u)
            own_weather_set_clock(seconds);
    }
}

static int equals(const char *a, const char *b) {
    while (*a && *a == *b) { a++; b++; }
    return *a == *b;
}

int own_weather_live(const char *const *ids, unsigned count, unsigned char *output,
                     unsigned capacity, unsigned *length) {
    unsigned first = 0, selected = 0;
    if (!count || count > OWN_WEATHER_MAX_IDS) return 0;
    for (unsigned i = 0; i < count; i++) {
        unsigned city = equals(ids[i], "USCA0273|12797509") ? WEATHER_CUPERTINO :
                        equals(ids[i], "USNY0996|2459115") ? WEATHER_NEW_YORK : 0;
        if (!city) continue;
        if (!first) first = city;
        selected |= city;
    }
    if (!selected) return 0;
    mailbox.magic[0] = WEATHER_MAGIC_0;
    mailbox.magic[1] = WEATHER_MAGIC_1;
    mailbox.magic[2] = WEATHER_MAGIC_2;
    mailbox.magic[3] = WEATHER_MAGIC_3;
    if (!++mailbox.sequence) mailbox.sequence = 1;
    mailbox.cities = selected == WEATHER_BOTH && first == WEATHER_NEW_YORK ?
                    WEATHER_BOTH_REVERSED : selected;
    mailbox.size = 0;
    mailbox.state = WEATHER_REQUESTED;
    for (unsigned i = 0; i < 90; i++) {
        if (mailbox.state != WEATHER_REQUESTED && mailbox.state != WEATHER_PENDING) break;
        own_weather_wait();
    }
    unsigned size = mailbox.size;
    int ok = mailbox.state == WEATHER_READY && size && size <= sizeof(mailbox.xml) && size <= capacity;
    if (ok) {
        for (unsigned i = 0; i < size; i++) output[i] = mailbox.xml[i];
        *length = size;
    }
    mailbox.state = WEATHER_IDLE;
    return ok ? 1 : -1;
}
