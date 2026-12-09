#ifndef ADAPTIVE_H
#define ADAPTIVE_H

#include "threadpool.h"

/* AdaptivePool monitor thread (research extension, Sprint 4).
 *
 * Every interval_ms the monitor samples the queue length and the number
 * of idle workers.
 *   - Grow:   queue >= high_wm and no idle worker for grow_samples samples
 *             in a row -> start spawn_rate workers, then double spawn_rate
 *             (1, 2, 4, ...), like Apache httpd's idle_spawn_rate.
 *   - Shrink: queue empty and at least one idle worker for shrink_samples
 *             samples in a row -> retire one worker.
 * The pool always stays within [min_workers, max_workers]. Growing fast
 * and shrinking slowly (different windows) is the hysteresis that stops
 * the pool from oscillating. */
typedef struct {
    int min_workers;
    int max_workers;
    int interval_ms;      /* sampling interval (default 50 ms) */
    int high_wm;          /* queue length that counts as "backed up" (default 1) */
    int grow_samples;     /* consecutive busy samples before growing (default 2) */
    int shrink_samples;   /* consecutive idle samples before shrinking (default 20 = 1 s) */
    int max_spawn_rate;   /* cap on workers added in one step (default 8) */
    const char *log_path; /* CSV trace of the pool size over time, or NULL */
} adaptive_cfg_t;

/* Fill cfg with the defaults above. */
void adaptive_defaults(adaptive_cfg_t *cfg, int min_workers, int max_workers);

/* Start / stop the monitor thread. adaptive_start returns 0 on success. */
int  adaptive_start(threadpool_t *p, const adaptive_cfg_t *cfg);
void adaptive_stop(void);

#endif
