#!/usr/bin/env python3
"""Make the Sprint 4 (final paper) figures from the benchmark runs.

Usage (from the repo root):
    python3 docs/paper/make_figures_final.py \
        benchmarks/trials/20261208-184615-adaptive \
        benchmarks/trials/20261125-211155 \
        benchmarks/trials/20261208-190754-static-adaptive
Writes PDFs into docs/paper/figures/.
"""
import csv, os, sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

openloop, base, static_ad = (sys.argv[1:4] if len(sys.argv) >= 4 else
                             ("benchmarks/trials/20261208-184615-adaptive",
                              "benchmarks/trials/20261125-211155",
                              "benchmarks/trials/20261208-190754-static-adaptive"))
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "figures")
os.makedirs(out, exist_ok=True)

plt.rcParams.update({"font.size": 7.5, "font.family": "serif", "axes.linewidth": 0.6,
                     "legend.fontsize": 6.5, "legend.frameon": False,
                     "axes.spines.top": False, "axes.spines.right": False})

# Fixed pools: one blue hue, light -> dark with pool size; AdaptivePool: orange.
CFGS = ["fixed-1", "fixed-2", "fixed-4", "fixed-8", "adaptive-1-8"]
LABEL = {"fixed-1": "F1", "fixed-2": "F2", "fixed-4": "F4", "fixed-8": "F8", "adaptive-1-8": "A1-8"}
COLOR = {"fixed-1": "#9dc8f7", "fixed-2": "#519ced", "fixed-4": "#2370cd",
         "fixed-8": "#0e3d7e", "adaptive-1-8": "#f47230"}
WORKLOADS = ["io-steady", "io-bursty", "cpu-steady", "cpu-bursty"]

summ = {(r["workload"], r["config"]): r for r in csv.DictReader(open(os.path.join(openloop, "summary.csv")))}
results = list(csv.DictReader(open(os.path.join(openloop, "results.csv"))))

# ---- Fig: p99 per config, one panel per workload ----
fig, axes = plt.subplots(1, 4, figsize=(7.0, 1.75), sharey=True)
for ax, wl in zip(axes, WORKLOADS):
    for i, c in enumerate(CFGS):
        r = summ[(wl, c)]
        y, e = float(r["p99_ms_mean"]), float(r["p99_ms_std"])
        ax.bar(i, y, yerr=[[min(e, y * 0.95)], [e]], color=COLOR[c], width=0.78,
               capsize=1.5, error_kw={"lw": 0.6}, edgecolor="white", linewidth=0.8)
    ax.set_xticks(range(len(CFGS)))
    ax.set_xticklabels([LABEL[c] for c in CFGS])
    ax.set_yscale("log")
    ax.set_title(wl)
    ax.grid(axis="y", lw=0.3, alpha=0.5)
axes[0].set_ylabel("p99 latency (ms)")
fig.tight_layout(pad=0.3, w_pad=0.6)
fig.savefig(os.path.join(out, "p99_openloop.pdf")); plt.close(fig)

# ---- Fig: io-bursty timeline, trial 1, first 10 s ----
def load_start(wl, c, t):
    for r in results:
        if r["workload"] == wl and r["config"] == c and r["trial"] == str(t):
            return float(r["load_start_ms"])
    return 0.0

wl, T, XMAX = "io-bursty", 1, 10.0
fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(3.45, 2.7), sharex=True,
                               gridspec_kw={"height_ratios": [3, 2]})
for b in range(4):                                   # shade the bursts
    for ax in (ax1, ax2):
        ax.axvspan(b * 2.5 + 2.0, b * 2.5 + 2.5, color="0.9", lw=0)
for c in ["fixed-4", "fixed-8", "adaptive-1-8"]:
    pts = [(float(x["t_sched_s"]), float(x["latency_ms"]))
           for x in csv.DictReader(open(os.path.join(openloop, "raw", f"{wl}_{c}_trial{T}.csv")))
           if x["status"] == "200" and float(x["t_sched_s"]) <= XMAX]
    ax1.scatter([p[0] for p in pts], [p[1] for p in pts], s=0.6, color=COLOR[c],
                alpha=0.6, lw=0, rasterized=True, label=LABEL[c])
    if c.startswith("fixed"):
        ax2.axhline(int(c.split("-")[1]), color=COLOR[c], lw=1.2, label=LABEL[c])
    else:
        s = load_start(wl, c, T)
        tr = [((float(x["t_ms"]) - s) / 1000, int(x["live_workers"]))
              for x in csv.DictReader(open(os.path.join(openloop, "raw", f"{wl}_{c}_trial{T}_pool.csv")))]
        tr = [p for p in tr if 0 <= p[0] <= XMAX]
        ax2.step([p[0] for p in tr], [p[1] for p in tr], where="post", color=COLOR[c], lw=1.4,
                 label=LABEL[c])
ax1.set_yscale("log"); ax1.set_ylabel("latency (ms)")
ax1.legend(markerscale=6, ncol=3, loc="upper left", handletextpad=0.2, columnspacing=0.8)
ax1.grid(lw=0.3, alpha=0.5)
ax2.set_ylabel("live workers"); ax2.set_xlabel("time since load start (s)")
ax2.set_ylim(0, 9); ax2.set_yticks([0, 2, 4, 6, 8]); ax2.grid(lw=0.3, alpha=0.5)
ax2.set_xlim(0, XMAX)
fig.tight_layout(pad=0.3, h_pad=0.4)
fig.savefig(os.path.join(out, "timeline_io_bursty.pdf"), dpi=300); plt.close(fig)

# ---- Fig (appendix): p99 vs average live workers ----
fig, axes = plt.subplots(1, 4, figsize=(7.0, 1.8), sharey=True)
for ax, wl in zip(axes, WORKLOADS):
    for c in CFGS:
        r = summ[(wl, c)]
        ax.errorbar(float(r["pool_avg_workers_mean"]), float(r["p99_ms_mean"]),
                    xerr=float(r["pool_avg_workers_std"]), yerr=float(r["p99_ms_std"]),
                    fmt="o", ms=3.5, capsize=1.5, lw=0.6, color=COLOR[c], label=LABEL[c])
    ax.set_yscale("log"); ax.set_title(wl); ax.set_xlabel("avg. live workers")
    ax.set_xticks([1, 2, 4, 6, 8]); ax.grid(lw=0.3, alpha=0.5)
axes[0].set_ylabel("p99 latency (ms)")
axes[-1].legend(loc="upper right", handletextpad=0.1)
fig.tight_layout(pad=0.3, w_pad=0.6)
fig.savefig(os.path.join(out, "cost_openloop.pdf")); plt.close(fig)

# ---- Fig (appendix): static-file rig, Sprint 3 fixed vs Sprint 4 adaptive, 50 conns ----
def load_static(d):
    return {(int(r["threads"]), int(r["conns"]), r["file"]): r
            for r in csv.DictReader(open(os.path.join(d, "summary.csv")))}
B, A = load_static(base), load_static(static_ad)
fig, axes = plt.subplots(1, 3, figsize=(7.0, 1.7))
for ax, (f, lab) in zip(axes, [("1k.bin", "1 KB"), ("100k.bin", "100 KB"), ("1m.bin", "1 MB")]):
    for j, (src, name, col) in enumerate(((B, "fixed pool (S3)", "#257de0"),
                                          (A, "AdaptivePool, max = t (S4)", "#f47230"))):
        xs = [i + (j - 0.5) * 0.38 for i in range(4)]
        ys = [float(src[(t, 50, f)]["rps_mean"]) / 1000 for t in (1, 2, 4, 8)]
        es = [float(src[(t, 50, f)]["rps_std"]) / 1000 for t in (1, 2, 4, 8)]
        ax.bar(xs, ys, width=0.38, yerr=es, capsize=1.5, error_kw={"lw": 0.6},
               color=col, label=name, edgecolor="white", linewidth=0.8)
    ax.set_xticks(range(4)); ax.set_xticklabels(["1", "2", "4", "8"])
    ax.set_xlabel("threads t"); ax.set_title(f"{lab}, 50 connections")
    ax.grid(axis="y", lw=0.3, alpha=0.5)
axes[0].set_ylabel("throughput (k req/s)")
h, l = axes[0].get_legend_handles_labels()
fig.legend(h, l, loc="upper center", ncol=2, bbox_to_anchor=(0.5, 1.02))
fig.tight_layout(pad=0.3, w_pad=0.6, rect=(0, 0, 1, 0.9))
fig.savefig(os.path.join(out, "static_compare.pdf")); plt.close(fig)
print("wrote figures to", out)
