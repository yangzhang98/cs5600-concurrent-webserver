#!/usr/bin/env python3
"""
run_bench.py - Automated baseline benchmark for our concurrent web server.

Treats the server as a black box: starts ./wserver with a given thread-pool
size, then hits it with wrk from the outside and records throughput + latency.

Independent variables : worker threads (-t), concurrent connections (wrk -c), file size
Dependent variables   : requests/sec, latency mean / p50 / p90 / p99, socket errors
Held constant         : buffer size, FIFO scheduling, wrk threads, test duration, machine
Before every run we wait until TIME_WAIT sockets drain (see cooldown()).

Usage (run from the repo root):
    python3 benchmarks/run_bench.py            # full run
    python3 benchmarks/run_bench.py --quick    # 1 trial, 3s each, smoke test
"""
import argparse, csv, datetime, os, platform, re, socket, subprocess, sys, time

ROOT     = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TRIALS   = os.path.join(ROOT, "benchmarks", "trials")
SERVER   = os.path.join(ROOT, "wserver")
PORT     = 8080

THREADS  = [1, 2, 4, 8]          # worker threads in the pool
CONNS    = [10, 50, 100, 200]    # concurrent client connections
FILES    = ["1k.bin", "100k.bin", "1m.bin"]
BUFFERS  = 16                    # bounded buffer size, kept constant
WRK_THREADS = 2

def sh(cmd):
    try:
        return subprocess.run(cmd, shell=True, capture_output=True, text=True).stdout.strip()
    except Exception:
        return "?"

def record_env(path):
    with open(path, "w") as f:
        f.write(f"date: {datetime.datetime.now().isoformat()}\n")
        f.write(f"os: {platform.platform()}\n")
        f.write(f"cpu: {sh('sysctl -n machdep.cpu.brand_string') or platform.processor()}\n")
        f.write(f"cores: {os.cpu_count()}\n")
        mem = sh("sysctl -n hw.memsize")
        if mem.isdigit():
            f.write(f"memory: {int(mem) // (1024**3)} GB\n")
        f.write(f"wrk: {sh('wrk -v 2>&1 | head -1')}\n")
        f.write(f"python: {platform.python_version()}\n")

def wait_for_port(port, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return True
        except OSError:
            time.sleep(0.1)
    return False

def count_time_wait():
    """Number of TCP sockets in TIME_WAIT (each one holds a local port for 2*MSL)."""
    out = sh("netstat -an -p tcp 2>/dev/null | grep -c TIME_WAIT")
    return int(out) if out.isdigit() else 0

def cooldown(limit, max_wait):
    """Wait until old connections release their ports, so every run starts clean.
    Our server closes the connection after each response, so wrk opens a new
    connection (and uses a new ephemeral port) for every request. On macOS there
    are only 16,384 ephemeral ports and each stays in TIME_WAIT for 30 s, so
    back-to-back runs can run out of ports and stall."""
    start = time.time()
    while time.time() - start < max_wait:
        tw = count_time_wait()
        if tw < limit:
            return tw, time.time() - start
        time.sleep(2)
    return count_time_wait(), time.time() - start

def to_ms(s):
    m = re.match(r"([\d.]+)(us|ms|s|m)", s)
    if not m:
        return None
    v, u = float(m.group(1)), m.group(2)
    return {"us": v / 1000, "ms": v, "s": v * 1000, "m": v * 60000}[u]

def parse_wrk(out):
    r = {}
    m = re.search(r"Requests/sec:\s+([\d.]+)", out);  r["rps"] = float(m.group(1)) if m else None
    m = re.search(r"Latency\s+(\S+)", out);           r["lat_avg_ms"] = to_ms(m.group(1)) if m else None
    for p in ("50", "90", "99"):
        m = re.search(rf"\s{p}%\s+(\S+)", out)
        r[f"p{p}_ms"] = to_ms(m.group(1)) if m else None
    m = re.search(r"Socket errors: connect (\d+), read (\d+), write (\d+), timeout (\d+)", out)
    r["socket_errors"] = sum(int(x) for x in m.groups()) if m else 0
    m = re.search(r"Non-2xx or 3xx responses: (\d+)", out)
    r["non2xx"] = int(m.group(1)) if m else 0
    return r

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--trials", type=int, default=5)
    ap.add_argument("--duration", default="5s")
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--adaptive", action="store_true",
                    help="Sprint 4: run the same matrix with AdaptivePool (-a -m 1 -t <threads as max>)")
    ap.add_argument("--tw-limit", type=int, default=2000,
                    help="start a run only when fewer TIME_WAIT sockets than this (default 2000)")
    ap.add_argument("--max-wait", type=int, default=60,
                    help="max seconds to wait for TIME_WAIT to drain (default 60)")
    a = ap.parse_args()
    if a.quick:
        a.trials, a.duration = 1, "3s"

    if not os.path.exists(SERVER):
        sys.exit("wserver not found - run `make` in the repo root first")

    run_id = datetime.datetime.now().strftime("%Y%m%d-%H%M%S") + ("-static-adaptive" if a.adaptive else "")
    run_dir = os.path.join(TRIALS, run_id)
    raw_dir = os.path.join(run_dir, "raw")
    os.makedirs(raw_dir, exist_ok=True)
    record_env(os.path.join(run_dir, "env.txt"))
    with open(os.path.join(run_dir, "env.txt"), "a") as ef:
        ef.write(f"mode: {'adaptive (-a -m 1, -t = max workers)' if a.adaptive else 'fixed pool'}\n")

    csv_path = os.path.join(run_dir, "results.csv")
    fields = ["threads", "conns", "file", "trial", "rps", "lat_avg_ms",
              "p50_ms", "p90_ms", "p99_ms", "socket_errors", "non2xx",
              "time_wait_before", "cooldown_s"]
    total = len(THREADS) * len(CONNS) * len(FILES) * a.trials
    done = 0
    print(f"Run {run_id}: {total} wrk runs x {a.duration}. Raw output -> {run_dir}")

    with open(csv_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for t in THREADS:
            mode = ["-a", "-m", "1"] if a.adaptive else []
            srv = subprocess.Popen([SERVER, "-p", str(PORT), "-t", str(t), "-b", str(BUFFERS)] + mode,
                                   cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                if not wait_for_port(PORT):
                    sys.exit(f"server with -t {t} did not start (is port {PORT} already in use?)")
                for c in CONNS:
                    for fname in FILES:
                        for trial in range(1, a.trials + 1):
                            tw, waited = cooldown(a.tw_limit, a.max_wait)
                            url = f"http://127.0.0.1:{PORT}/{fname}"
                            cmd = ["wrk", f"-t{WRK_THREADS}", f"-c{c}", f"-d{a.duration}", "--latency", url]
                            out = subprocess.run(cmd, capture_output=True, text=True).stdout
                            tag = f"t{t}_c{c}_{fname.split('.')[0]}_trial{trial}.txt"
                            with open(os.path.join(raw_dir, tag), "w") as rf:
                                rf.write(" ".join(cmd) + "\n\n" + out)
                            row = {"threads": t, "conns": c, "file": fname, "trial": trial,
                                   "time_wait_before": tw, "cooldown_s": round(waited, 1)}
                            row.update(parse_wrk(out))
                            w.writerow(row); f.flush()
                            done += 1
                            print(f"[{done}/{total}] threads={t} conns={c} file={fname} "
                                  f"trial={trial}: {row['rps']} req/s, p99={row['p99_ms']} ms "
                                  f"(waited {waited:.0f}s, TIME_WAIT={tw})")
            finally:
                srv.terminate(); srv.wait()
                time.sleep(1)

    print(f"\nDone. Now run: python3 benchmarks/summarize.py {run_dir}")

if __name__ == "__main__":
    main()
