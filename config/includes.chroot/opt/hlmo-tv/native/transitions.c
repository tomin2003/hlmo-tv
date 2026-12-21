/* SPDX-License-Identifier: GPL-3.0-or-later */
#define _POSIX_C_SOURCE 200809L
#include "hlmo.h"
#include <errno.h>
#include <pthread.h>
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

typedef struct { char name[HLMO_TRANSITION_NAME]; bool used, queued; } transition;
struct hlmo_transitions {
    pthread_mutex_t lock;
    pthread_cond_t available;
    transition entries[HLMO_TRANSITION_LIMIT];
    size_t fifo[HLMO_TRANSITION_LIMIT], first, count;
};

hlmo_transitions *hlmo_transitions_new(void)
{
    hlmo_transitions *queue=calloc(1,sizeof(*queue));
    if (!queue) return NULL;
    if (pthread_mutex_init(&queue->lock,NULL)) { free(queue); return NULL; }
    pthread_condattr_t attr;
    if (pthread_condattr_init(&attr)) { pthread_mutex_destroy(&queue->lock); free(queue); return NULL; }
    int error=pthread_condattr_setclock(&attr,CLOCK_MONOTONIC);
    if (!error) error=pthread_cond_init(&queue->available,&attr);
    pthread_condattr_destroy(&attr);
    if (error) { pthread_mutex_destroy(&queue->lock); free(queue); return NULL; }
    return queue;
}
void hlmo_transitions_free(hlmo_transitions *queue)
{
    if (!queue) return;
    pthread_cond_destroy(&queue->available);
    pthread_mutex_destroy(&queue->lock);
    free(queue);
}
int hlmo_transitions_put(hlmo_transitions *queue, const char *name)
{
    if (!queue || !name || !*name || strnlen(name,HLMO_TRANSITION_NAME)>=HLMO_TRANSITION_NAME) return EINVAL;
    int error=pthread_mutex_lock(&queue->lock);
    if (error) return error;
    size_t free_slot=HLMO_TRANSITION_LIMIT;
    for (size_t i=0;i<HLMO_TRANSITION_LIMIT;++i) {
        if (queue->entries[i].used) {
            if (!strcmp(queue->entries[i].name,name)) goto done;
        } else if (free_slot==HLMO_TRANSITION_LIMIT) free_slot=i;
    }
    if (free_slot==HLMO_TRANSITION_LIMIT) { error=ENOSPC; goto done; }
    transition *entry=&queue->entries[free_slot];
    memcpy(entry->name,name,strlen(name)+1);
    entry->used=entry->queued=true;
    queue->fifo[(queue->first+queue->count)%HLMO_TRANSITION_LIMIT]=free_slot;
    ++queue->count;
    pthread_cond_signal(&queue->available);
done:
    pthread_mutex_unlock(&queue->lock);
    return error;
}
int hlmo_transitions_get(hlmo_transitions *queue, char *out, size_t capacity, int timeout_ms)
{
    if (!queue || !out || capacity<HLMO_TRANSITION_NAME || timeout_ms < -1) return EINVAL;
    struct timespec deadline={0};
    if (timeout_ms>=0) {
        if (clock_gettime(CLOCK_MONOTONIC,&deadline)<0) return errno;
        deadline.tv_sec += timeout_ms/1000;
        deadline.tv_nsec += (long)(timeout_ms%1000)*1000000L;
        if (deadline.tv_nsec>=1000000000L) { ++deadline.tv_sec; deadline.tv_nsec-=1000000000L; }
    }
    int error=pthread_mutex_lock(&queue->lock);
    if (error) return error;
    while (!queue->count && !error) {
        if (!timeout_ms) error=ETIMEDOUT;
        else if (timeout_ms<0) error=pthread_cond_wait(&queue->available,&queue->lock);
        else error=pthread_cond_timedwait(&queue->available,&queue->lock,&deadline);
        /* Race at deadline: if a producer just enqueued, consume that item. */
        if (error==ETIMEDOUT && queue->count) error=0;
    }
    if (!error) {
        transition *entry=&queue->entries[queue->fifo[queue->first]];
        memcpy(out,entry->name,strlen(entry->name)+1);
        entry->queued=false;
        queue->first=(queue->first+1)%HLMO_TRANSITION_LIMIT;
        --queue->count;
    }
    pthread_mutex_unlock(&queue->lock);
    return error;
}
void hlmo_transitions_finish(hlmo_transitions *queue, const char *name)
{
    if (!queue || !name || pthread_mutex_lock(&queue->lock)) return;
    for (size_t i=0;i<HLMO_TRANSITION_LIMIT;++i) {
        transition *entry=&queue->entries[i];
        if (entry->used && !entry->queued && !strcmp(entry->name,name)) {
            entry->used=false;
            entry->name[0]='\0';
            break;
        }
    }
    pthread_mutex_unlock(&queue->lock);
}
