#!/usr/bin/env python3
"""
run_adaptive.py - Sprint 4 experiment: fixed pools vs. AdaptivePool.

For every (workload, pool config, trial) this script
  1. starts ./wserver (fixed: -t N; adaptive: -a -m MIN -t MAX -l <trace>),
  2. waits for TIME_WAIT sockets to drain (same cooldown as run_bench.py),
  3. runs benchmarks/loadgen.py (open-loop) against it,
  4. saves the per-request CSV, the pool-size trace and one summary row.

Trial k uses RNG seed k for every config, so all configs in a trial see the
exact same arrival schedule (paired comparison).

Usage (from the repo root, after `make`):
    python3 benchmarks/run_adaptive.py --quick        # 1 trial, 8 s runs, smoke test
    python3 benchmarks/run_adaptive.py                # 3 trials x 20 s (about 30 min)
    python3 benchmarks/run_adaptive.py --intervals 10,50,200 --workloads io-bursty
    python3 benchmarks/summarize_adaptive.py benchmarks/trials/<run_id>
"""
import argparse, csv, datetime, json, os, signal, subprocess, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_bench import ROOT, TRIALS, SERVER, PORT, BUFFERS, record_env, wait_for_port, cooldown

LOADGEN = os.path.join(ROOT, "benchmarks", "loadgen.py")

# Requests that hold a worker: /io sleeps (blocking I/O), /cpu computes.
# 80% cheap static file + 20% "slow" request. Average offered load ~1000 req/s.
BURSTY = ["--pattern", "bursty", "--rate", "400", "--burst-rate", "3000",
          "--burst-len", "0.5", "--period", "2.5"]        # average ~920 req/s
STEADY = ["--pattern", "steady", "--rate", "1000"]
WORKLOADS = {
    "io-steady":  STEADY + ["--mix", "/1k.bin:0.8,/io?ms=10:0.2"],
    "io-bursty":  BURSTY + ["--mix", "/1k.bin:0.8,/io?ms=10:0.2"],
    "cpu-steady": STEADY + ["--mix", "/1k.bin:0.8,/cpu?us=5000:0.2"],
    "cpu-bursty": BURSTY + ["--mix", "/1k.bin:0.8,/cpu?us=5000:0.2"],
}
FIXED = [1, 2, 4, 8]
ADAPTIVE_MIN, ADAPTIVE_MAX = 1, 8


def configs(intervals):
    out = [(f"fixed-{n}", ["-t", str(n)], n) for n in FIXED]
    for iv in intervals:
        name = f"adaptive-{ADAPTIVE_MIN}-{ADAPTIVE_MAX}" + ("" if iv == 50 else f"-i{iv}")
        out.append((name, ["-a", "-m", str(ADAPTIVE_MIN), "-t", str(ADAPTIVE_MAX), "-i", str(iv)], None))
    return out


def avg_live_workers(trace_path, start_ms):
    """Time-average of live workers over the load window (rows after start_ms)."""
    try:
        with open(trace_path) as f:
            rows = [r for r in csv.DictReader(f) if float(r["t_ms"]) >= start_ms]
    except FileNotFoundError:
        return None
    if not rows:
        return None
    return round(sum(int(r["live_workers"]) for r in rows) / len(rows), 3)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--trials", type=int, default=3)
    ap.add_argument("--duration", type=float, default=20)
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--workloads", default=",".join(WORKLOADS))
    ap.add_argument("--configs", default="", help="comma list of config names to run (default: all)")
    ap.add_argument("--intervals", default="50", help="AdaptivePool sampling intervals in ms, e.g. 10,50,200")
    ap.add_argument("--tw-limit", type=int, default=2000)
    ap.add_argument("--max-wait", type=int, default=60)
    a = ap.parse_args()
    if a.quick:
        a.trials, a.duration = 1, 8

    if not os.path.exists(SERVER):
        sys.exit("wserver not found - run `make` in the repo root first")

    workloads = [w for w in a.workloads.split(",") if w]
    cfgs = configs([int(x) for x in a.intervals.split(",")])
    if a.configs:
        keep = set(a.configs.split(","))
        cfgs = [c for c in cfgs if c[0] in keep]

    run_id = datetime.datetime.now().strftime("%Y%m%d-%H%M%S") + "-adaptive"
    run_dir = os.path.join(TRIALS, run_id)
    raw_dir = os.path.join(run_dir, "raw")
    os.makedirs(raw_dir, exist_ok=True)
    record_env(os.path.join(run_dir, "env.txt"))
    with open(os.path.join(run_dir, "workloads.json"), "w") as f:
        json.dump({"workloads": {w: WORKLOADS[w] for w in workloads},
                   "configs": {c[0]: c[1] for c in cfgs},
                   "buffers": BUFFERS, "duration_s": a.duration, "trials": a.trials}, f, indent=2)

    fields = ["workload", "config", "trial", "pool_avg_workers", "load_start_ms", "requests", "ok", "errors",
              "offered_rps", "achieved_rps", "lat_mean_ms", "p50_ms", "p90_ms", "p99_ms", "max_ms",
              "client_send_late_p99_ms", "max_inflight", "time_wait_before", "cooldown_s"]
    total = len(workloads) * len(cfgs) * a.trials
    done = 0
    print(f"Run {run_id}: {total} runs x {a.duration:g} s -> {run_dir}")

    with open(os.path.join(run_dir, "results.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for trial in range(1, a.trials + 1):
            for wl in workloads:
                for name, srv_args, fixed_n in cfgs:
                    tag = f"{wl}_{name}_trial{trial}"
                    trace = os.path.join(raw_dir, tag + "_pool.csv")
                    tw, waited = cooldown(a.tw_limit, a.max_wait)
                    cmd = [SERVER, "-p", str(PORT), "-b", str(BUFFERS)] + srv_args
                    if fixed_n is None:
                        cmd += ["-l", trace]
                    t_srv = time.monotonic()
                    srv = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.DEVNULL,
                                           stderr=subprocess.DEVNULL)
                    try:
                        if not wait_for_port(PORT):
                            sys.exit(f"server {cmd} did not start (is port {PORT} in use?)")
                        # trace time 0 ~ server start; load starts ~0.2 s after loadgen starts
                        lg = [sys.executable, LOADGEN, "--port", str(PORT), "--duration", str(a.duration),
                              "--seed", str(trial), "--out", os.path.join(raw_dir, tag + ".csv")] + WORKLOADS[wl]
                        load_start_ms = (time.monotonic() - t_srv) * 1000 + 200
                        out = subprocess.run(lg, cwd=ROOT, capture_output=True, text=True)
                        with open(os.path.join(raw_dir, tag + "_loadgen.txt"), "w") as rf:
                            rf.write(" ".join(cmd) + "\n" + " ".join(lg) + "\n\n" + out.stdout + out.stderr)
                        summ = json.loads(out.stdout.strip().splitlines()[-1])
                    finally:
                        srv.send_signal(signal.SIGINT)   # clean exit flushes the trace
                        srv.wait()
                    row = {"workload": wl, "config": name, "trial": trial,
                           "pool_avg_workers": fixed_n if fixed_n is not None
                           else avg_live_workers(trace, load_start_ms),
                           "load_start_ms": round(load_start_ms, 1),
                           "time_wait_before": tw, "cooldown_s": round(waited, 1)}
                    row.update({k: summ.get(k) for k in fields if k in summ})
                    w.writerow(row); f.flush()
                    done += 1
                    p99 = summ["p99_ms"]
                    print(f"[{done}/{total}] {tag}: {summ['achieved_rps']} req/s, "
                          f"p99={p99 if p99 is None else round(p99, 1)} ms, errors={summ['errors']}, "
                          f"avg workers={row['pool_avg_workers']}")

    print(f"\nDone. Now run: python3 benchmarks/summarize_adaptive.py {run_dir}")


if __name__ == "__main__":
    main()
