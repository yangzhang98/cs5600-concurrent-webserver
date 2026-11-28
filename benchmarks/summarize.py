#!/usr/bin/env python3
"""
summarize.py - Turn raw per-trial results into mean / std-dev tables and graphs.

Usage:
    python3 benchmarks/summarize.py benchmarks/trials/<run_id>
Writes into that run directory:
    summary.csv       mean and std-dev for every (threads, conns, file) configuration
    fig_*.png         graphs for the paper (needs matplotlib: pip3 install matplotlib)
"""
import csv, os, statistics, sys
from collections import defaultdict

METRICS = ["rps", "lat_avg_ms", "p50_ms", "p90_ms", "p99_ms"]

def main():
    if len(sys.argv) != 2:
        sys.exit("usage: summarize.py <run_dir>")
    run_dir = sys.argv[1]
    groups = defaultdict(list)
    with open(os.path.join(run_dir, "results.csv")) as f:
        for r in csv.DictReader(f):
            groups[(int(r["threads"]), int(r["conns"]), r["file"])].append(r)

    rows = []
    for (t, c, fname), rs in sorted(groups.items()):
        row = {"threads": t, "conns": c, "file": fname, "trials": len(rs),
               "socket_errors": sum(int(r["socket_errors"] or 0) for r in rs)}
        for m in METRICS:
            vals = [float(r[m]) for r in rs if r[m] not in ("", "None")]
            row[f"{m}_mean"] = round(statistics.mean(vals), 3) if vals else ""
            row[f"{m}_std"]  = round(statistics.stdev(vals), 3) if len(vals) > 1 else 0.0
        rows.append(row)

    out = os.path.join(run_dir, "summary.csv")
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)
    print(f"wrote {out}")

    # quick console table
    print(f"\n{'threads':>7} {'conns':>5} {'file':>9} {'req/s':>14} {'p99 ms':>14}")
    for r in rows:
        print(f"{r['threads']:>7} {r['conns']:>5} {r['file']:>9} "
              f"{r['rps_mean']:>8} ±{r['rps_std']:<6} {r['p99_ms_mean']:>7} ±{r['p99_ms_std']}")

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("\nmatplotlib not installed - skipping graphs (pip3 install matplotlib)")
        return

    def get(t, c, fname, m):
        for r in rows:
            if r["threads"] == t and r["conns"] == c and r["file"] == fname:
                return r[f"{m}_mean"], r[f"{m}_std"]
        return None, None

    threads = sorted({r["threads"] for r in rows})
    conns   = sorted({r["conns"] for r in rows})
    files   = sorted({r["file"] for r in rows}, key=lambda s: ["1k.bin", "100k.bin", "1m.bin"].index(s)
                     if s in ["1k.bin", "100k.bin", "1m.bin"] else 9)

    def line_plot(fname, metric, ylabel, title, outname, log=False):
        plt.figure(figsize=(6, 4))
        for t in threads:
            ys, es = zip(*[get(t, c, fname, metric) for c in conns])
            plt.errorbar(conns, ys, yerr=es, marker="o", capsize=3, label=f"{t} threads")
        plt.xlabel("Concurrent connections"); plt.ylabel(ylabel); plt.title(title)
        if log: plt.yscale("log")
        plt.grid(alpha=0.3); plt.legend(); plt.tight_layout()
        plt.savefig(os.path.join(run_dir, outname), dpi=200); plt.close()
        print(f"wrote {outname}")

    for fname in files:
        tag = fname.split(".")[0]
        line_plot(fname, "rps", "Requests / sec",
                  f"Throughput vs. connections ({tag} file)", f"fig_throughput_{tag}.png")
        line_plot(fname, "p99_ms", "p99 latency (ms)",
                  f"p99 latency vs. connections ({tag} file)", f"fig_p99_{tag}.png", log=True)

    # throughput vs thread count, one line per file size, at a fixed connection count
    c_fixed = 100 if 100 in conns else conns[-1]
    plt.figure(figsize=(6, 4))
    for fname in files:
        ys, es = zip(*[get(t, c_fixed, fname, "rps") for t in threads])
        plt.errorbar(threads, ys, yerr=es, marker="o", capsize=3, label=fname)
    plt.xlabel("Worker threads in pool"); plt.ylabel("Requests / sec")
    plt.title(f"Throughput vs. pool size ({c_fixed} connections)")
    plt.xticks(threads); plt.yscale("log"); plt.grid(alpha=0.3); plt.legend(); plt.tight_layout()
    plt.savefig(os.path.join(run_dir, "fig_threads.png"), dpi=200); plt.close()
    print("wrote fig_threads.png")

if __name__ == "__main__":
    main()
