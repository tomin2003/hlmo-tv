/* SPDX-License-Identifier: GPL-3.0-or-later */
#ifndef HLMO_POWER_WAIT_H
#define HLMO_POWER_WAIT_H
#include <stdio.h>
#include <time.h>

/* The launcher owns the file and atomically replaces it on each key.
 * Sleep outside JavaScript and release even if the launcher disappears. */
static int power_current(const char *path, unsigned revision)
{
    FILE *file = fopen(path, "r");
    if (!file)
        return 0;
    unsigned current = 0;
    int matched = fscanf(file, "{\"revision\":%u", &current);
    fclose(file);
    return matched == 1 && current == revision;
}

static void power_wait(const char *path, unsigned revision, unsigned limit_ms)
{
    const struct timespec delay = { .tv_nsec = 25000000L };
    for (unsigned elapsed = 0; elapsed < limit_ms && power_current(path, revision); elapsed += 25)
        nanosleep(&delay, NULL);
}
#endif
