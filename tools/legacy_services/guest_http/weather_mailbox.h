#ifndef OWN_WEATHER_MAILBOX_H
#define OWN_WEATHER_MAILBOX_H

#define WEATHER_PAGE 4096u
#define WEATHER_MAGIC_0 0x41455749u
#define WEATHER_MAGIC_1 0x4d524548u
#define WEATHER_MAGIC_2 0x4f424c41u
#define WEATHER_MAGIC_3 0x31564c58u

enum { WEATHER_IDLE, WEATHER_REQUESTED, WEATHER_PENDING, WEATHER_READY, WEATHER_FAILED };
enum { WEATHER_CUPERTINO = 1, WEATHER_NEW_YORK, WEATHER_BOTH, WEATHER_BOTH_REVERSED };
#define WEATHER_CLOCK_WAITING 0x434c4b31u
#define WEATHER_CLOCK_READY 0x434c4b32u

struct weather_mailbox {
    unsigned magic[4];
    unsigned sequence, state, cities, size;
    unsigned char xml[WEATHER_PAGE - 32];
};
_Static_assert(sizeof(struct weather_mailbox) == WEATHER_PAGE, "Weather bridge is one guest page");

int own_weather_live(const char *const *ids, unsigned count, unsigned char *output,
                     unsigned capacity, unsigned *length);
void own_weather_clock_start(void);
void own_weather_clock_poll(void);

#endif
