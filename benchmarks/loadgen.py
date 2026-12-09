#!/usr/bin/env python3
"""
loadgen.py - open-loop HTTP load generator for the Sprint 4 experiments.

Why not wrk? wrk is *closed-loop*: each connection waits for its response
before sending the next request, so when the server slows down, wrk slows
down too and never builds a queue ("coordinated omission"). To test a pool
that reacts to queueing we need requests that arrive on a schedule no matter
how the server is doing. That is what this script does:

  1. Build the whole arrival schedule up front from a seeded RNG
     (Poisson arrivals; for "bursty", the rate switches between a low and a
     high rate on a fixed period). Same seed = same schedule.
     A run therefore starts with a quiet part, then a burst, then quiet, ...
  2. At each scheduled time, open a new TCP connection and send one GET.
  3. Latency = time the response finished - time the request was SCHEDULED,
     so time spent waiting because the server was slow is counted.

Every request is written to a CSV, plus a one-line JSON summary.

Usage examples (server must already be running):
  python3 benchmarks/loadgen.py --rate 1000 --duration 20 \
      --mix "/1k.bin:0.8,/io?ms=10:0.2" --out run.csv
  python3 benchmarks/loadgen.py --pattern bursty --rate 400 --burst-rate 3000 \
      --burst-len 0.5 --period 2.5 --duration 20 --mix "/io?ms=10:1" --out run.csv
"""
import argparse, asyncio, csv, json, random, resource, socket, struct, sys, time


def build_schedule(a):
    """Return a sorted list of (send_time_s, path)."""
    rng = random.Random(a.seed)
    paths, weights = [], []
    for item in a.mix.split(","):
        path, w = item.rsplit(":", 1)
        paths.append(path.strip())
        weights.append(float(w))

    # Bursty: each period is a quiet part at --rate followed by a burst at
    # --burst-rate, so the run starts quiet and every burst looks the same.
    quiet = a.period - a.burst_len

    def rate_at(t):
        if a.pattern == "bursty" and (t % a.period) >= quiet:
            return a.burst_rate
        return a.rate

    sched, t = [], 0.0
    while True:
        # Piecewise-constant Poisson process: draw the next gap at the current
        # rate; if it crosses a rate change, restart from the boundary
        # (memoryless, so this is exact).
        r = rate_at(t)
        gap = rng.expovariate(r)
        if a.pattern == "bursty":
            phase = t % a.period
            boundary = t - phase + (quiet if phase < quiet else a.period)
            if t + gap >= boundary:
                t = boundary
                if t >= a.duration:
                    break
                continue
        t += gap
        if t >= a.duration:
            break
        sched.append((t, rng.choices(paths, weights)[0]))
    return sched


async def one_request(host, port, path, timeout):
    """Returns (status_code or 0 on error, error string)."""
    writer = None
    try:
        reader, writer = await asyncio.wait_for(asyncio.open_connection(host, port), timeout)
        writer.write(f"GET {path} HTTP/1.1\r\nHost: {host}\r\n\r\n".encode())
        await writer.drain()
        data = await asyncio.wait_for(reader.read(), timeout)  # until server closes
        status = int(data.split(b" ", 2)[1]) if data.startswith(b"HTTP/") else 0
        return status, ""
    except asyncio.TimeoutError:
        return 0, "timeout"
    except (ConnectionError, OSError) as e:
        return 0, type(e).__name__
    finally:
        if writer is not None:
            # The server already closed its side. Closing with SO_LINGER=0 sends
            # a RST, so neither side keeps the port in TIME_WAIT (see README:
            # macOS only has ~16k ephemeral ports).
            sock = writer.get_extra_info("socket")
            try:
                if sock is not None:
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
            except OSError:
                pass
            writer.close()


async def run(a, sched):
    loop = asyncio.get_running_loop()
    results = [None] * len(sched)
    inflight = 0
    max_inflight = 0
    t0 = loop.time() + 0.2          # small head start so the first sends are on time

    async def fire(i, t_sched, path):
        nonlocal inflight, max_inflight
        start = loop.time()
        late_ms = (start - (t0 + t_sched)) * 1000
        if inflight >= a.max_inflight:
            results[i] = (t_sched, path, None, 0, "client_overload", late_ms)
            return
        inflight += 1
        max_inflight = max(max_inflight, inflight)
        status, err = await one_request(a.host, a.port, path, a.timeout)
        inflight -= 1
        lat_ms = (loop.time() - (t0 + t_sched)) * 1000   # from SCHEDULED time
        results[i] = (t_sched, path, lat_ms, status, err, late_ms)

    tasks = []
    for i, (t_sched, path) in enumerate(sched):
        delay = t0 + t_sched - loop.time()
        if delay > 0:
            await asyncio.sleep(delay)
        tasks.append(asyncio.ensure_future(fire(i, t_sched, path)))
    await asyncio.gather(*tasks)
    return results, max_inflight


def pct(sorted_vals, p):
    if not sorted_vals:
        return None
    k = min(len(sorted_vals) - 1, int(round(p / 100 * (len(sorted_vals) - 1))))
    return sorted_vals[k]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--pattern", choices=["steady", "bursty"], default="steady")
    ap.add_argument("--rate", type=float, default=1000, help="requests/s (steady), or the low rate (bursty)")
    ap.add_argument("--burst-rate", type=float, default=3000, help="bursty: requests/s during a burst")
    ap.add_argument("--burst-len", type=float, default=0.5, help="bursty: seconds of burst per period")
    ap.add_argument("--period", type=float, default=2.5, help="bursty: seconds between burst starts")
    ap.add_argument("--duration", type=float, default=20)
    ap.add_argument("--mix", default="/1k.bin:1", help='"path:weight,path:weight"')
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--timeout", type=float, default=10)
    ap.add_argument("--max-inflight", type=int, default=4000)
    ap.add_argument("--out", required=True, help="per-request CSV")
    a = ap.parse_args()

    # Allow many open sockets at once.
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    want = min(hard if hard != resource.RLIM_INFINITY else 65536, 65536)
    try:
        resource.setrlimit(resource.RLIMIT_NOFILE, (max(soft, want), hard))
    except (ValueError, OSError):
        pass
    a.max_inflight = min(a.max_inflight, resource.getrlimit(resource.RLIMIT_NOFILE)[0] - 64)

    sched = build_schedule(a)
    wall0 = time.time()
    results, max_inflight = asyncio.run(run(a, sched))
    wall = time.time() - wall0

    with open(a.out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["t_sched_s", "path", "latency_ms", "status", "error", "send_late_ms"])
        for r in results:
            w.writerow([f"{r[0]:.4f}", r[1], "" if r[2] is None else f"{r[2]:.3f}", r[3], r[4], f"{r[5]:.3f}"])

    ok = sorted(r[2] for r in results if r[3] == 200)
    late = sorted(r[5] for r in results)
    summary = {
        "requests": len(results),
        "ok": len(ok),
        "errors": len(results) - len(ok),
        "offered_rps": round(len(results) / a.duration, 1),
        "achieved_rps": round(len(ok) / wall, 1),
        "lat_mean_ms": round(sum(ok) / len(ok), 3) if ok else None,
        "p50_ms": pct(ok, 50), "p90_ms": pct(ok, 90), "p99_ms": pct(ok, 99), "max_ms": ok[-1] if ok else None,
        "client_send_late_p99_ms": round(pct(late, 99), 3) if late else None,
        "max_inflight": max_inflight,
    }
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
