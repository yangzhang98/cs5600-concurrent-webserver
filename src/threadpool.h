#ifndef THREADPOOL_H
#define THREADPOOL_H

#include <pthread.h>

typedef enum { SCHED_FIFO_POLICY, SCHED_SFF_POLICY } sched_policy_t;

typedef struct {
    /* Bounded queue (circular buffer) of connection fds */
    int *buf;
    int  cap, head, tail, count;

    /* One lock + two condition variables (sequence diagrams 1-3) */
    pthread_mutex_t lock;
    pthread_cond_t  not_empty;   /* workers wait here when queue is empty */
    pthread_cond_t  not_full;    /* main thread waits here when queue is full */

    /* Worker bookkeeping. Workers are detached threads, so the pool can
     * add and remove them at runtime (Sprint 4, AdaptivePool). In the
     * fixed-size mode the numbers below simply never change. */
    int  n_live;                 /* worker threads currently alive */
    int  n_idle;                 /* of those, how many are waiting in not_empty */
    int  retire_target;          /* AdaptivePool: idle workers that should exit */
    pthread_cond_t all_exited;   /* pool_destroy waits here until n_live == 0 */

    int  shutdown;               /* set by pool_destroy: workers exit */
    sched_policy_t policy;
} threadpool_t;

threadpool_t *pool_create(int n_workers, int queue_cap, sched_policy_t policy);
void          pool_submit(threadpool_t *p, int fd);   /* producer side */
void          pool_destroy(threadpool_t *p);

/* ---- Sprint 4: used by the AdaptivePool monitor (adaptive.c) ---- */

/* Start k more workers. Returns how many were actually started. */
int  pool_add_workers(threadpool_t *p, int k);

/* Ask k idle workers to exit. A worker only exits while it is idle,
 * never in the middle of a request (cooperative retirement). */
void pool_retire_workers(threadpool_t *p, int k);

/* Snapshot of the pool, taken under the lock. Any pointer may be NULL. */
void pool_stats(threadpool_t *p, int *queue_len, int *live, int *idle);

#endif
