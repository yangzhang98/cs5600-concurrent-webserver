#include "threadpool.h"
#include "http.h"

#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

/* Consumer: each worker thread runs this loop forever.
 * Same pattern as nginx ngx_thread_pool_cycle (diagram 2). */
static void *worker_loop(void *arg) {
    threadpool_t *p = arg;

    for (;;) {
        pthread_mutex_lock(&p->lock);
        /* while, not if: after waking up, the queue might be empty again
         * (another worker got there first, or a spurious wakeup) */
        while (p->count == 0 && !p->shutdown)
            pthread_cond_wait(&p->not_empty, &p->lock);

        if (p->count == 0 && p->shutdown) {      /* nothing left, time to quit */
            pthread_mutex_unlock(&p->lock);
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
    }
    return NULL;
}

threadpool_t *pool_create(int n_workers, int queue_cap, sched_policy_t policy) {
    threadpool_t *p = calloc(1, sizeof(*p));
    if (!p) return NULL;

    p->buf = calloc((size_t)queue_cap, sizeof(int));
    p->workers = calloc((size_t)n_workers, sizeof(pthread_t));
    if (!p->buf || !p->workers) {
        free(p->buf);
        free(p->workers);
        free(p);
        return NULL;
    }

    p->cap = queue_cap;
    p->n_workers = n_workers;
    p->policy = policy;
    p->shutdown = 0;
    pthread_mutex_init(&p->lock, NULL);
    pthread_cond_init(&p->not_empty, NULL);
    pthread_cond_init(&p->not_full, NULL);

    /* Fixed number of workers, created once at startup. */
    for (int i = 0; i < n_workers; i++) {
        if (pthread_create(&p->workers[i], NULL, worker_loop, p) != 0) {
            perror("pthread_create");
            p->n_workers = i;              /* only join the ones we made */
            pool_destroy(p);
            return NULL;
        }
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

    /* Tell every worker to stop once the queue is drained. */
    pthread_mutex_lock(&p->lock);
    p->shutdown = 1;
    pthread_cond_broadcast(&p->not_empty);       /* wake ALL sleeping workers */
    pthread_mutex_unlock(&p->lock);

    for (int i = 0; i < p->n_workers; i++)
        pthread_join(p->workers[i], NULL);

    pthread_mutex_destroy(&p->lock);
    pthread_cond_destroy(&p->not_empty);
    pthread_cond_destroy(&p->not_full);
    free(p->buf);
    free(p->workers);
    free(p);
}
