#include "http.h"

#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <strings.h>
#include <stdlib.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

#define REQ_BUF  8192
#define FILE_BUF 65536
#define DOC_ROOT "www"        /* files are served from ./www */

/* write() can send fewer bytes than asked, so loop until everything is out. */
static int write_all(int fd, const char *buf, size_t len) {
    while (len > 0) {
        ssize_t n = write(fd, buf, len);
        if (n < 0) {
            if (errno == EINTR) continue;
            return -1;
        }
        buf += n;
        len -= (size_t)n;
    }
    return 0;
}

/* Read until we see the end of the headers ("\r\n\r\n"), the buffer is full,
 * or the client closes. */
static ssize_t read_request(int fd, char *buf, size_t cap) {
    size_t used = 0;
    while (used < cap - 1) {
        ssize_t n = read(fd, buf + used, cap - 1 - used);
        if (n < 0) {
            if (errno == EINTR) continue;
            return -1;
        }
        if (n == 0) break;                 /* client closed */
        used += (size_t)n;
        buf[used] = '\0';
        if (strstr(buf, "\r\n\r\n")) break; /* end of headers */
    }
    buf[used] = '\0';
    return (ssize_t)used;
}

/* Pick Content-Type from the file extension so the browser knows
 * whether to render HTML, show an image, etc. */
static const char *content_type(const char *path) {
    const char *dot = strrchr(path, '.');
    if (!dot) return "application/octet-stream";
    if (!strcasecmp(dot, ".html") || !strcasecmp(dot, ".htm")) return "text/html";
    if (!strcasecmp(dot, ".css"))  return "text/css";
    if (!strcasecmp(dot, ".js"))   return "application/javascript";
    if (!strcasecmp(dot, ".txt"))  return "text/plain";
    if (!strcasecmp(dot, ".png"))  return "image/png";
    if (!strcasecmp(dot, ".jpg") || !strcasecmp(dot, ".jpeg")) return "image/jpeg";
    if (!strcasecmp(dot, ".gif"))  return "image/gif";
    if (!strcasecmp(dot, ".svg"))  return "image/svg+xml";
    if (!strcasecmp(dot, ".ico"))  return "image/x-icon";
    return "application/octet-stream";
}

/* Send a small HTML error page, e.g. 404 Not Found. */
static void send_error(int fd, int code, const char *reason) {
    char body[256];
    int blen = snprintf(body, sizeof(body),
                        "<html><body><h1>%d %s</h1></body></html>\n", code, reason);
    char header[256];
    int hlen = snprintf(header, sizeof(header),
                        "HTTP/1.1 %d %s\r\n"
                        "Content-Type: text/html\r\n"
                        "Content-Length: %d\r\n"
                        "Connection: close\r\n"
                        "\r\n",
                        code, reason, blen);
    if (write_all(fd, header, (size_t)hlen) < 0) return;
    write_all(fd, body, (size_t)blen);
}

/* ------------------------------------------------------------------
 * Sprint 4: synthetic workload endpoints for the experiments.
 *   GET /io?ms=N   blocks the worker for N ms (sleep), like waiting on a
 *                  disk or a database. Uses no CPU.
 *   GET /cpu?us=N  burns N microseconds of this thread's CPU time.
 * Static files are cached in memory, so they never keep a worker busy
 * (see our Sprint 3 baseline). These two handlers let us control how
 * long a request holds a worker.
 * ------------------------------------------------------------------ */
#define MAX_IO_MS   10000
#define MAX_CPU_US  1000000

static void send_text(int fd, const char *text) {
    char header[256];
    size_t blen = strlen(text);
    int hlen = snprintf(header, sizeof(header),
                        "HTTP/1.1 200 OK\r\n"
                        "Content-Type: text/plain\r\n"
                        "Content-Length: %zu\r\n"
                        "Connection: close\r\n"
                        "\r\n",
                        blen);
    if (write_all(fd, header, (size_t)hlen) < 0) return;
    write_all(fd, text, blen);
}

/* Read "key=<int>" from a query string like "ms=20". Returns -1 if missing. */
static long query_int(const char *query, const char *key) {
    if (!query) return -1;
    size_t klen = strlen(key);
    const char *s = query;
    while (s && *s) {
        if (strncmp(s, key, klen) == 0 && s[klen] == '=')
            return strtol(s + klen + 1, NULL, 10);
        s = strchr(s, '&');
        if (s) s++;
    }
    return -1;
}

static double thread_cpu_us(void) {
    struct timespec ts;
    clock_gettime(CLOCK_THREAD_CPUTIME_ID, &ts);
    return ts.tv_sec * 1e6 + ts.tv_nsec / 1e3;
}

/* Returns 1 if the URI was one of the synthetic endpoints (and was answered). */
static int handle_synthetic(int fd, const char *path, const char *query) {
    char msg[64];
    if (strcmp(path, "/io") == 0) {
        long ms = query_int(query, "ms");
        if (ms < 0 || ms > MAX_IO_MS) { send_error(fd, 400, "Bad Request"); return 1; }
        struct timespec ts = { ms / 1000, (ms % 1000) * 1000000L };
        while (nanosleep(&ts, &ts) < 0 && errno == EINTR) { }
        snprintf(msg, sizeof(msg), "io %ld ms\n", ms);
        send_text(fd, msg);
        return 1;
    }
    if (strcmp(path, "/cpu") == 0) {
        long us = query_int(query, "us");
        if (us < 0 || us > MAX_CPU_US) { send_error(fd, 400, "Bad Request"); return 1; }
        /* Count CPU time, not wall time: if the OS preempts this thread,
         * the request still does the full amount of work. */
        double start = thread_cpu_us();
        volatile unsigned long x = 0;
        while (thread_cpu_us() - start < (double)us)
            for (int i = 0; i < 1000; i++) x += (unsigned long)i * 2654435761u;
        snprintf(msg, sizeof(msg), "cpu %ld us\n", us);
        send_text(fd, msg);
        return 1;
    }
    return 0;
}

void handle_request(int fd) {
    char req[REQ_BUF];
    ssize_t n = read_request(fd, req, sizeof(req));
    if (n <= 0) return;

    /* Only the request line matters, e.g. "GET /index.html HTTP/1.1" */
    char *eol = strstr(req, "\r\n");
    if (eol) *eol = '\0';
    printf("[http] %s\n", req);
    fflush(stdout);

    char method[16], uri[2048], version[16];
    if (sscanf(req, "%15s %2047s %15s", method, uri, version) != 3) {
        send_error(fd, 400, "Bad Request");
        return;
    }
    if (strcmp(method, "GET") != 0) {          /* we only support GET */
        send_error(fd, 501, "Not Implemented");
        return;
    }

    char *q = strchr(uri, '?');                /* split off "?a=b" query string */
    if (q) *q++ = '\0';

    if (handle_synthetic(fd, uri, q)) return;  /* Sprint 4: /io and /cpu */

    /* Security: don't let "/../../etc/passwd" escape the www folder. */
    if (uri[0] != '/' || strstr(uri, "..")) {
        send_error(fd, 403, "Forbidden");
        return;
    }

    /* "/" -> "www/index.html", "/a.png" -> "www/a.png" */
    char path[4096];
    if (strcmp(uri, "/") == 0)
        snprintf(path, sizeof(path), "%s/index.html", DOC_ROOT);
    else
        snprintf(path, sizeof(path), "%s%s", DOC_ROOT, uri);

    struct stat st;
    if (stat(path, &st) < 0) {
        send_error(fd, 404, "Not Found");
        return;
    }
    if (!S_ISREG(st.st_mode)) {                /* a folder, not a file */
        send_error(fd, 403, "Forbidden");
        return;
    }

    int file_fd = open(path, O_RDONLY);
    if (file_fd < 0) {
        send_error(fd, 403, "Forbidden");      /* e.g. no read permission */
        return;
    }

    char header[512];
    int hlen = snprintf(header, sizeof(header),
                        "HTTP/1.1 200 OK\r\n"
                        "Content-Type: %s\r\n"
                        "Content-Length: %lld\r\n"
                        "Connection: close\r\n"
                        "\r\n",
                        content_type(path), (long long)st.st_size);
    if (write_all(fd, header, (size_t)hlen) < 0) {
        close(file_fd);
        return;
    }

    /* Copy the file to the socket in 64KB chunks, so big files
     * don't need to fit in memory. */
    char buf[FILE_BUF];
    ssize_t r;
    while ((r = read(file_fd, buf, sizeof(buf))) > 0) {
        if (write_all(fd, buf, (size_t)r) < 0) break;   /* client went away */
    }
    close(file_fd);
}
