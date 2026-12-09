#include <errno.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>
#include <pthread.h>

#include "adaptive.h"
#include "net.h"
#include "threadpool.h"

static volatile sig_atomic_t running = 1;

static void on_sigint(int sig) {
    (void)sig;
    running = 0;
}

static void usage(const char *prog) {
    fprintf(stderr, "usage: %s [-p port] [-t threads] [-b buffers] [-s FIFO|SFF]"
                    " [-a [-m min_threads] [-i interval_ms] [-l trace.csv]]\n", prog);
    fprintf(stderr, "  -a  AdaptivePool: start with min_threads workers and grow/shrink\n"
                    "      between min_threads (-m, default 1) and threads (-t);\n"
                    "      -i monitor sampling interval (default 50 ms), -l write pool-size trace\n");
    exit(1);
}

int main(int argc, char *argv[]) {
    int port = 10000, threads = 1, buffers = 1;
    sched_policy_t policy = SCHED_FIFO_POLICY;
    int adaptive = 0, min_threads = 1;          /* Sprint 4: AdaptivePool */
    const char *trace_path = NULL;
    int interval_ms = 50;                       /* monitor sampling interval */

    int c;
    while ((c = getopt(argc, argv, "p:t:b:s:am:l:i:")) != -1) {
        switch (c) {
        case 'p': port = atoi(optarg); break;
        case 't': threads = atoi(optarg); break;
        case 'b': buffers = atoi(optarg); break;
        case 's':
            if (strcmp(optarg, "FIFO") == 0)     policy = SCHED_FIFO_POLICY;
            else if (strcmp(optarg, "SFF") == 0) policy = SCHED_SFF_POLICY;
            else usage(argv[0]);
            break;
        case 'a': adaptive = 1; break;
        case 'm': min_threads = atoi(optarg); break;
        case 'l': trace_path = optarg; break;
        case 'i': interval_ms = atoi(optarg); break;
        default: usage(argv[0]);
        }
    }
    if (port <= 0 || port > 65535 || threads <= 0 || buffers <= 0) usage(argv[0]);
    if (adaptive && (min_threads <= 0 || min_threads > threads || interval_ms <= 0))
        usage(argv[0]);

    /* Ctrl+C -> running = 0. No SA_RESTART, so a blocked accept() returns EINTR
     * and the loop below can exit cleanly. */
    struct sigaction sa;
    memset(&sa, 0, sizeof(sa));
    sa.sa_handler = on_sigint;
    sigemptyset(&sa.sa_mask);
    sigaction(SIGINT, &sa, NULL);
    sigaction(SIGTERM, &sa, NULL);

    /* A client that disconnects mid-write would otherwise kill us with SIGPIPE. */
    signal(SIGPIPE, SIG_IGN);

    /* Block SIGINT/SIGTERM while we create threads: new threads inherit the
     * mask, so Ctrl+C is always delivered to this (main) thread and
     * interrupts accept() below. */
    sigset_t stop_sigs, old_mask;
    sigemptyset(&stop_sigs);
    sigaddset(&stop_sigs, SIGINT);
    sigaddset(&stop_sigs, SIGTERM);
    pthread_sigmask(SIG_BLOCK, &stop_sigs, &old_mask);

    /* Fixed mode: `threads` workers, forever.
     * AdaptivePool (-a): start at min_threads, monitor resizes up to `threads`. */
    threadpool_t *pool = pool_create(adaptive ? min_threads : threads, buffers, policy);
    if (!pool) {
        fprintf(stderr, "pool_create failed\n");
        return 1;
    }
    if (adaptive) {
        adaptive_cfg_t acfg;
        adaptive_defaults(&acfg, min_threads, threads);
        acfg.log_path = trace_path;
        acfg.interval_ms = interval_ms;
        if (adaptive_start(pool, &acfg) != 0) {
            pool_destroy(pool);
            return 1;
        }
    }
    pthread_sigmask(SIG_SETMASK, &old_mask, NULL);

    int listen_fd = open_listen_fd(port);
    if (listen_fd < 0) {
        adaptive_stop();
        pool_destroy(pool);
        return 1;
    }
    if (adaptive)
        printf("wserver listening on port %d (adaptive threads=%d..%d, buffers=%d, sched=%s)\n",
               port, min_threads, threads, buffers,
               policy == SCHED_FIFO_POLICY ? "FIFO" : "SFF");
    else
        printf("wserver listening on port %d (threads=%d, buffers=%d, sched=%s)\n",
               port, threads, buffers, policy == SCHED_FIFO_POLICY ? "FIFO" : "SFF");
    fflush(stdout);

    while (running) {
        int conn_fd = accept(listen_fd, NULL, NULL);
        if (conn_fd < 0) {
            if (errno == EINTR) continue;   /* woken by signal; re-check running */
            perror("accept");
            continue;
        }
        pool_submit(pool, conn_fd);
    }

    printf("\nshutting down...\n");
    close(listen_fd);
    adaptive_stop();
    pool_destroy(pool);
    return 0;
}
