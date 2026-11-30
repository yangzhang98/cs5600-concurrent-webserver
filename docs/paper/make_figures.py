#!/usr/bin/env python3
"""Make the paper figures from the baseline benchmark summary.

Usage (from the repo root):
    python3 docs/paper/make_figures.py benchmarks/trials/20261125-211155
Writes PDFs into docs/paper/figures/.
"""
import csv, os, sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

run = sys.argv[1] if len(sys.argv) > 1 else "benchmarks/trials/20261125-211155"
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "figures")
os.makedirs(out, exist_ok=True)

plt.rcParams.update({"font.size": 8, "font.family": "serif", "axes.linewidth": 0.6,
                     "lines.linewidth": 1.1, "legend.fontsize": 7, "legend.frameon": False})

rows = list(csv.DictReader(open(os.path.join(run, "summary.csv"))))
def get(t, c, f, m):
    for r in rows:
        if int(r["threads"]) == t and int(r["conns"]) == c and r["file"] == f:
            return float(r[m])
    raise KeyError((t, c, f, m))

THREADS = [1, 2, 4, 8]
CONNS = [10, 50, 100, 200]
FILES = [("1k.bin", "1 KB"), ("100k.bin", "100 KB"), ("1m.bin", "1 MB")]
MARK = {10: "o", 50: "s", 100: "^", 200: "D"}
GRAY = {10: "0.0", 50: "0.3", 100: "0.5", 200: "0.7"}

# Fig: throughput vs. worker threads, one panel per file size
fig, axes = plt.subplots(1, 3, figsize=(7.0, 2.0))
for ax, (f, label) in zip(axes, FILES):
    for c in CONNS:
        y = [get(t, c, f, "rps_mean") / 1000 for t in THREADS]
        e = [get(t, c, f, "rps_std") / 1000 for t in THREADS]
        ax.errorbar(THREADS, y, yerr=e, marker=MARK[c], ms=3.5, color=GRAY[c],
                    capsize=2, label=f"{c} conns")
    ax.set_xscale("log", base=2); ax.set_xticks(THREADS); ax.set_xticklabels(THREADS)
    ax.set_title(label); ax.set_xlabel("Worker threads")
    lo = min(get(t, c, f, "rps_mean") for t in THREADS for c in CONNS) / 1000
    hi = max(get(t, c, f, "rps_mean") for t in THREADS for c in CONNS) / 1000
    ax.set_ylim(0, hi * 1.15)
    ax.grid(True, lw=0.3, alpha=0.5)
axes[0].set_ylabel("Throughput (k req/s)")
axes[0].legend(loc="lower right", ncol=2)
fig.tight_layout()
fig.savefig(os.path.join(out, "throughput_vs_threads.pdf")); plt.close(fig)

# Fig: p50 / p90 / p99 latency at 50 connections, 1 KB vs 1 MB
fig, axes = plt.subplots(1, 2, figsize=(3.5, 2.0), sharey=True)
w = 0.25
for ax, (f, label) in zip(axes, [FILES[0], FILES[2]]):
    for i, (m, name, col) in enumerate([("p50_ms", "p50", "0.85"), ("p90_ms", "p90", "0.55"),
                                         ("p99_ms", "p99", "0.15")]):
        xs = [j + (i - 1) * w for j in range(len(THREADS))]
        ys = [get(t, 50, f, m + "_mean") for t in THREADS]
        es = [get(t, 50, f, m + "_std") for t in THREADS]
        ax.bar(xs, ys, w, yerr=es, color=col, edgecolor="black", lw=0.4,
               capsize=1.5, error_kw={"lw": 0.5}, label=name)
    ax.set_yscale("log"); ax.set_xticks(range(len(THREADS))); ax.set_xticklabels(THREADS)
    ax.set_title(f"{label}, 50 conns"); ax.set_xlabel("Worker threads")
    ax.grid(True, axis="y", lw=0.3, alpha=0.5)
axes[0].set_ylabel("Latency (ms, log scale)")
axes[0].legend(loc="upper left", ncol=3, handlelength=1, columnspacing=0.6)
axes[0].set_ylim(0.1, 300)
fig.tight_layout()
fig.savefig(os.path.join(out, "latency_percentiles.pdf")); plt.close(fig)

# Fig: planned Sprint 4 results, labeled but empty (single column)
fig, axes = plt.subplots(1, 3, figsize=(3.5, 1.45))
specs = [("Time (s)", "p99 latency (ms)", "(a)"),
         ("Time (s)", "Live workers", "(b)"),
         ("Avg. live workers", "p99 latency (ms)", "(c)")]
for ax, (xl, yl, title) in zip(axes, specs):
    ax.set_xlabel(xl, fontsize=6.5); ax.set_ylabel(yl, fontsize=6.5)
    ax.set_title(title, fontsize=7)
    ax.set_xticks([]); ax.set_yticks([])
    ax.text(0.5, 0.5, "Sprint 4", ha="center", va="center",
            transform=ax.transAxes, color="0.6", fontsize=6.5)
fig.tight_layout(w_pad=0.6)
fig.savefig(os.path.join(out, "planned_results.pdf")); plt.close(fig)
print("wrote figures to", out)
