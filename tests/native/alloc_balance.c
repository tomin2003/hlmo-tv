/* SPDX-License-Identifier: GPL-3.0-or-later */
/*
 * Test-only direct-allocation accounting. Unlike LSan, this requires no
 * ptrace privileges. It checks allocations made by our C translation units,
 * not allocations internal to libc or other shared libraries. It supplements,
 * never replaces, LeakSanitizer in the default CI run.
 */
#define _POSIX_C_SOURCE 200809L
#include <assert.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

void *__real_malloc(size_t);
void *__real_calloc(size_t,size_t);
char *__real_strdup(const char *);
void __real_free(void *);

static void *live[4096];
static size_t count;
static int registered;
static void check_balance(void)
{
    if (count) {
        fprintf(stderr,"Direct native allocations still live at exit: %zu\n",count);
        abort();
    }
}

static void *track(void *p)
{
    if (!registered) {
        if (atexit(check_balance)!=0) abort();
        registered=1;
    }
    if (p) {
        if (count==sizeof(live)/sizeof(*live)) abort();
        live[count++]=p;
    }
    return p;
}

void *__wrap_malloc(size_t n) { return track(__real_malloc(n)); }
void *__wrap_calloc(size_t n,size_t size) { return track(__real_calloc(n,size)); }
char *__wrap_strdup(const char *s) { return track(__real_strdup(s)); }

void __wrap_free(void *p)
{
    if (p) {
        for (size_t i=0;i<count;++i) {
            if (live[i]==p) {
                live[i]=live[--count];
                live[count]=NULL;
                break;
            }
        }
        /* e.g. getline can allocate internally in libc. ASan still handles
           invalid frees and LSan in the default run checks those allocations. */
    }
    __real_free(p);
}
