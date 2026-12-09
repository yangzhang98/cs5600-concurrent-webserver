#include "threadpool.h"
#include "http.h"

#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

/* Consumer: each worker thread runs this loop.
 * Same pattern as nginx ngx_thread_pool_cycle (diagram 2).
 *
 * Sprint 4: a worker can also be asked to retire (AdaptivePool). It only
 * checks for that while it is idle, so no request is ever cut off. */
static void *worker_loop(void *arg) {
    threadpool_t *p = arg;

    pthread_mutex_lock(&p->lock);
    for (;;) {
        /* while, not if: after waking up, the queue might be empty again
         * (another worker got there first, or a spurious wakeup) */
        p->n_idle++;
        while (p->count == 0 && !p->shutdown && p->retire_target == 0)
            pthread_cond_wait(&p->not_empty, &p->lock);
        p->n_idle--;

        if (p->count == 0) {
            /* Woken up with no work: either the server is shutting down
             * or the monitor wants fewer workers. Either way, exit. */
            if (!p->shutdown) p->retire_target--;
            break;
        }

        int fd = p->buf[p->head];                /* FIFO: take from head */
        p->head = (p->head + 1) % p->cap;
        p->count--;

        pthread_cond_signal(&p->not_full);       /* a slot is free now */
        pthread_mutex_unlock(&p->lock);

        /* Serve the request OUTSIDE the lock, so other workers can
         * grab the next connection in parallel. */
        handle_request(fd);
        close(fd);

        pthread_mutex_lock(&p->lock);
    }

    /* still holding the lock here */
    p->n_live--;
    if (p->n_live == 0)
        pthread_cond_signal(&p->all_exited);     /* last one out tells pool_destroy */
    pthread_mutex_unlock(&p->lock);
    return NULL;
}

/* Start one detached worker. Caller must hold p->lock. */
static int spawn_worker_locked(threadpool_t *p) {
    pthread_t tid;
    pthread_attr_t attr;
    pthread_attr_init(&attr);
    pthread_attr_setdetachstate(&attr, PTHREAD_CREATE_DETACHED);
    int rc = pthread_create(&tid, &attr, worker_loop, p);
    pthread_attr_destroy(&attr);
    if (rc != 0) return -1;
    p->n_live++;
    return 0;
}

threadpool_t *pool_create(int n_workers, int queue_cap, sched_policy_t policy) {
    threadpool_t *p = calloc(1, sizeof(*p));
    if (!p) return NULL;

    p->buf = calloc((size_t)queue_cap, sizeof(int));
    if (!p->buf) {
        free(p);
        return NULL;
    }

    p->cap = queue_cap;
    p->policy = policy;
    pthread_mutex_init(&p->lock, NULL);
    pthread_cond_init(&p->not_empty, NULL);
    pthread_cond_init(&p->not_full, NULL);
    pthread_cond_init(&p->all_exited, NULL);

    /* Start with n_workers. Without -a this number never changes. */
    if (pool_add_workers(p, n_workers) != n_workers) {
        perror("pthread_create");
        pool_destroy(p);
        return NULL;
    }
    return p;
}

/* Producer: called by the main thread for every accepted connection
 * (diagram 1; diagram 3 when the queue is full). */
void pool_submit(threadpool_t *p, int fd) {
    pthread_mutex_lock(&p->lock);
    while (p->count == p->cap)                   /* queue full: backpressure */
        pthread_cond_wait(&p->not_full, &p->lock);

    p->buf[p->tail] = fd;                        /* put at tail */
    p->tail = (p->tail + 1) % p->cap;
    p->count++;

    pthread_cond_signal(&p->not_empty);          /* wake one worker */
    pthread_mutex_unlock(&p->lock);
}

void pool_destroy(threadpool_t *p) {
    if (!p) return;

    /* Tell every worker to stop once the queue is drained, then wait
     * until the last one has exited (workers are detached, so we can't
     * pthread_join them). */
    pthread_mutex_lock(&p->lock);
    p->shutdown = 1;
    pthread_cond_broadcast(&p->not_empty);       /* wake ALL sleeping workers */
    while (p->n_live > 0)
        pthread_cond_wait(&p->all_exited, &p->lock);
    pthread_mutex_unlock(&p->lock);

    pthread_mutex_destroy(&p->lock);
    pthread_cond_destroy(&p->not_empty);
    pthread_cond_destroy(&p->not_full);
    pthread_cond_destroy(&p->all_exited);
    free(p->buf);
    free(p);
}

/* ---------------- Sprint 4: AdaptivePool support ---------------- */

int pool_add_workers(threadpool_t *p, int k) {
    int started = 0;
    pthread_mutex_lock(&p->lock);
    /* If some workers were asked to retire but haven't yet, cancel that
     * first: keeping an existing thread is cheaper than making a new one. */
    while (k > 0 && p->retire_target > 0) {
        p->retire_target--;
        k--;
        started++;
    }
    for (; k > 0 && !p->shutdown; k--) {
        if (spawn_worker_locked(p) != 0) break;
        started++;
    }
    pthread_mutex_unlock(&p->lock);
    return started;
}

void pool_retire_workers(threadpool_t *p, int k) {
    pthread_mutex_lock(&p->lock);
    p->retire_target += k;
    /* never retire the last worker */
    if (p->retire_target > p->n_live - 1)
        p->retire_target = p->n_live - 1;
    if (p->retire_target > 0)
        pthread_cond_broadcast(&p->not_empty);   /* idle workers wake and check */
    pthread_mutex_unlock(&p->lock);
}

void pool_stats(threadpool_t *p, int *queue_len, int *live, int *idle) {
    pthread_mutex_lock(&p->lock);
    if (queue_len) *queue_len = p->count;
    /* workers that are already marked to retire don't count as live */
    if (live)      *live = p->n_live - p->retire_target;
    if (idle)      *idle = p->n_idle;
    pthread_mutex_unlock(&p->lock);
}
