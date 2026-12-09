#include "adaptive.h"

#include <stdatomic.h>
#include <stdio.h>
#include <time.h>

/* One server = one pool = one monitor, so plain static state is enough. */
static pthread_t      monitor_tid;
static atomic_int     monitor_running;
static threadpool_t  *pool;
static adaptive_cfg_t cfg;
static FILE          *trace;

void adaptive_defaults(adaptive_cfg_t *c, int min_workers, int max_workers) {
    c->min_workers    = min_workers;
    c->max_workers    = max_workers;
    c->interval_ms    = 50;
    c->high_wm        = 1;
    c->grow_samples   = 2;
    c->shrink_samples = 20;
    c->max_spawn_rate = 8;
    c->log_path       = NULL;
}

static double now_ms(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec * 1000.0 + ts.tv_nsec / 1e6;
}

static void sleep_ms(int ms) {
    struct timespec ts = { ms / 1000, (long)(ms % 1000) * 1000000L };
    nanosleep(&ts, NULL);
}

static void *monitor_loop(void *arg) {
    (void)arg;
    int grow_hits = 0, shrink_hits = 0;
    int spawn_rate = 1;
    double t0 = now_ms();

    while (atomic_load(&monitor_running)) {
        sleep_ms(cfg.interval_ms);

        int q, live, idle;
        pool_stats(pool, &q, &live, &idle);
        const char *action = "-";
        int delta = 0;

        if (q >= cfg.high_wm && idle == 0) {
            /* Backed up: every worker is busy and requests are waiting. */
            shrink_hits = 0;
            if (++grow_hits >= cfg.grow_samples && live < cfg.max_workers) {
                int want = spawn_rate;
                if (want > cfg.max_workers - live) want = cfg.max_workers - live;
                delta = pool_add_workers(pool, want);
                action = "grow";
                grow_hits = 0;
                spawn_rate *= 2;                      /* 1, 2, 4, ... */
                if (spawn_rate > cfg.max_spawn_rate) spawn_rate = cfg.max_spawn_rate;
            }
        } else {
            grow_hits = 0;
            spawn_rate = 1;                           /* burst is over: start slow again */
            if (q == 0 && idle > 0) {
                if (++shrink_hits >= cfg.shrink_samples && live > cfg.min_workers) {
                    pool_retire_workers(pool, 1);     /* one per round: shrink slowly */
                    delta = -1;
                    action = "shrink";
                    shrink_hits = 0;
                }
            } else {
                shrink_hits = 0;
            }
        }

        if (trace) {
            fprintf(trace, "%.1f,%d,%d,%d,%s,%d\n",
                    now_ms() - t0, q, live, idle, action, delta);
        }
    }
    return NULL;
}

int adaptive_start(threadpool_t *p, const adaptive_cfg_t *c) {
    pool = p;
    cfg = *c;
    trace = NULL;
    if (cfg.log_path) {
        trace = fopen(cfg.log_path, "w");
        if (!trace) {
            perror(cfg.log_path);
            return -1;
        }
        fprintf(trace, "t_ms,queue_len,live_workers,idle_workers,action,delta\n");
    }
    atomic_store(&monitor_running, 1);
    if (pthread_create(&monitor_tid, NULL, monitor_loop, NULL) != 0) {
        perror("pthread_create(monitor)");
        atomic_store(&monitor_running, 0);
        if (trace) fclose(trace);
        trace = NULL;
        return -1;
    }
    return 0;
}

void adaptive_stop(void) {
    if (!atomic_load(&monitor_running)) return;   /* -a not used, or already stopped */
    atomic_store(&monitor_running, 0);
    pthread_join(monitor_tid, NULL);
    if (trace) fclose(trace);
    trace = NULL;
}
