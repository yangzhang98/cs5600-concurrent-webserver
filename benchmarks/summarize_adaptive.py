#!/usr/bin/env python3
"""
summarize_adaptive.py - tables and graphs for a run_adaptive.py run.

Usage:
    python3 benchmarks/summarize_adaptive.py benchmarks/trials/<run_id>-adaptive
Writes into that run directory:
    summary.csv           mean and std-dev per (workload, config)
    fig_p99.png           p99 latency per config, one panel per workload
    fig_cost.png          p99 latency vs. average live workers (threads "bought")
    fig_timeline_*.png    bursty workloads, trial 1: latency and pool size over time
"""
import csv, os, statistics, sys
from collections import defaultdict

METRICS = ["achieved_rps", "lat_mean_ms", "p50_ms", "p90_ms", "p99_ms", "pool_avg_workers"]

# Fixed pools: one blue hue, light -> dark with pool size. AdaptivePool: orange.
BLUES = ["#9dc8f7", "#519ced", "#2370cd", "#0e3d7e"]
ORANGE = "#f47230"
ORANGES = ["#f47230", "#c4561d", "#f9a77c"]


def config_order(name):
    if name.startswith("fixed-"):
        return (0, int(name.split("-")[1]), name)
    return (1, 0, name)


def color_for(name, configs):
    fixed = [c for c in configs if c.startswith("fixed-")]
    adap = [c for c in configs if not c.startswith("fixed-")]
    if name in fixed:
        return BLUES[min(fixed.index(name), len(BLUES) - 1)]
    return ORANGES[min(adap.index(name), len(ORANGES) - 1)]


def fnum(x):
    return None if x in ("", "None", None) else float(x)


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: summarize_adaptive.py <run_dir>")
    run_dir = sys.argv[1]
    with open(os.path.join(run_dir, "results.csv")) as f:
        results = list(csv.DictReader(f))

    groups = defaultdict(list)
    for r in results:
        groups[(r["workload"], r["config"])].append(r)
    workloads = list(dict.fromkeys(r["workload"] for r in results))
    configs = sorted({r["config"] for r in results}, key=config_order)

    rows = []
    for wl in workloads:
        for cfg in configs:
            rs = groups.get((wl, cfg))
            if not rs:
                continue
            row = {"workload": wl, "config": cfg, "trials": len(rs),
                   "requests_total": sum(int(r["requests"]) for r in rs),
                   "errors_total": sum(int(r["errors"]) for r in rs)}
            for m in METRICS:
                vals = [fnum(r[m]) for r in rs if fnum(r[m]) is not None]
                row[f"{m}_mean"] = round(statistics.mean(vals), 3) if vals else ""
                row[f"{m}_std"] = round(statistics.stdev(vals), 3) if len(vals) > 1 else 0.0
            rows.append(row)

    out = os.path.join(run_dir, "summary.csv")
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)
    print(f"wrote {out}\n")
    print(f"{'workload':<11} {'config':<18} {'req/s':>14} {'p50 ms':>8} {'p99 ms':>18} {'workers':>8} {'errors':>7}")
    for r in rows:
        print(f"{r['workload']:<11} {r['config']:<18} {r['achieved_rps_mean']:>7} ±{r['achieved_rps_std']:<5} "
              f"{r['p50_ms_mean']:>8} {r['p99_ms_mean']:>9} ±{r['p99_ms_std']:<7} "
              f"{r['pool_avg_workers_mean']:>8} {r['errors_total']:>7}")

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("\nmatplotlib not installed - skipping graphs (pip3 install matplotlib)")
        return
    plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False})

    def get(wl, cfg, m):
        for r in rows:
            if r["workload"] == wl and r["config"] == cfg:
                return r[f"{m}_mean"], r[f"{m}_std"]
        return None, None

    # ---- fig_p99: one panel per workload, one bar per config ----
    n = len(workloads)
    fig, axes = plt.subplots(1, n, figsize=(3.0 * n, 3.2), sharey=True, squeeze=False)
    for ax, wl in zip(axes[0], workloads):
        xs, ys, es, cs = [], [], [], []
        for i, cfg in enumerate(configs):
            y, e = get(wl, cfg, "p99_ms")
            if y in (None, ""):
                continue
            xs.append(i); ys.append(y); es.append(e); cs.append(color_for(cfg, configs))
        ax.bar(xs, ys, yerr=es, color=cs, width=0.8, capsize=2, edgecolor="white", linewidth=1)
        ax.set_xticks(range(len(configs)))
        ax.set_xticklabels([c.replace("adaptive-", "adapt ").replace("fixed-", "fixed ") for c in configs],
                           rotation=45, ha="right")
        ax.set_yscale("log")
        ax.set_title(wl)
        ax.grid(axis="y", alpha=0.3)
    axes[0][0].set_ylabel("p99 latency (ms, log scale)")
    fig.tight_layout()
    fig.savefig(os.path.join(run_dir, "fig_p99.png"), dpi=200); plt.close(fig)
    print("wrote fig_p99.png")

    # ---- fig_cost: p99 vs average live workers ----
    fig, axes = plt.subplots(1, n, figsize=(3.0 * n, 3.0), sharey=True, squeeze=False)
    for ax, wl in zip(axes[0], workloads):
        for cfg in configs:
            x, xe = get(wl, cfg, "pool_avg_workers")
            y, ye = get(wl, cfg, "p99_ms")
            if x in (None, "") or y in (None, ""):
                continue
            ax.errorbar([x], [y], xerr=[xe], yerr=[ye], fmt="o", ms=6, capsize=2,
                        color=color_for(cfg, configs), label=cfg)
        ax.set_yscale("log")
        ax.set_xlabel("average live workers")
        ax.set_title(wl)
        ax.grid(alpha=0.3)
    axes[0][0].set_ylabel("p99 latency (ms, log scale)")
    axes[0][-1].legend(fontsize=7, frameon=False)
    fig.tight_layout()
    fig.savefig(os.path.join(run_dir, "fig_cost.png"), dpi=200); plt.close(fig)
    print("wrote fig_cost.png")

    # ---- fig_timeline_<wl>: bursty workloads, trial 1 ----
    raw = os.path.join(run_dir, "raw")
    for wl in workloads:
        if "bursty" not in wl:
            continue
        fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(6.5, 4.4), sharex=True,
                                       gridspec_kw={"height_ratios": [3, 2]})
        drew = False
        for cfg in configs:
            req = os.path.join(raw, f"{wl}_{cfg}_trial1.csv")
            if not os.path.exists(req):
                continue
            with open(req) as f:
                pts = [(float(r["t_sched_s"]), float(r["latency_ms"]))
                       for r in csv.DictReader(f) if r["latency_ms"] and r["status"] == "200"]
            c = color_for(cfg, configs)
            ax1.scatter([p[0] for p in pts], [p[1] for p in pts], s=2, color=c, alpha=0.5,
                        label=cfg, rasterized=True)
            drew = True
            # pool size over time
            if cfg.startswith("fixed-"):
                ax2.axhline(int(cfg.split("-")[1]), color=c, linewidth=1.5)
            else:
                start = next((fnum(r["load_start_ms"]) for r in results
                              if r["workload"] == wl and r["config"] == cfg and r["trial"] == "1"), 0) or 0
                tr = os.path.join(raw, f"{wl}_{cfg}_trial1_pool.csv")
                if os.path.exists(tr):
                    with open(tr) as f:
                        trace = [((float(r["t_ms"]) - start) / 1000, int(r["live_workers"]))
                                 for r in csv.DictReader(f)]
                    trace = [t for t in trace if t[0] >= 0]
                    ax2.step([t[0] for t in trace], [t[1] for t in trace], where="post",
                             color=c, linewidth=2, label=cfg)
        if not drew:
            plt.close(fig); continue
        ax1.set_yscale("log")
        ax1.set_ylabel("latency (ms, log)")
        ax1.set_title(f"{wl}, trial 1")
        ax1.legend(markerscale=4, fontsize=7, frameon=False, ncol=3)
        ax1.grid(alpha=0.3)
        ax2.set_ylabel("live workers")
        ax2.set_xlabel("time since load start (s)")
        ax2.grid(alpha=0.3)
        fig.tight_layout()
        name = f"fig_timeline_{wl}.png"
        fig.savefig(os.path.join(run_dir, name), dpi=200); plt.close(fig)
        print(f"wrote {name}")


if __name__ == "__main__":
    main()
