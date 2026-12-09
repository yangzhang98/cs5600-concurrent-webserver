#!/usr/bin/env python3
"""
compare_static.py - side-by-side comparison on the ORIGINAL Sprint 3 rig
(wrk, static files): fixed pool (Sprint 3 baseline) vs. AdaptivePool.

Both runs must already be summarized with summarize.py.

Usage:
    python3 benchmarks/compare_static.py benchmarks/trials/20261125-211155 \
        benchmarks/trials/<run_id>-static-adaptive [--conns 100]
Writes into the adaptive run directory:
    compare_vs_baseline.csv   every configuration, both systems, % change
    fig_compare_rps.png       throughput, base vs. extended, per file size
"""
import argparse, csv, os


def load(d):
    with open(os.path.join(d, "summary.csv")) as f:
        return {(int(r["threads"]), int(r["conns"]), r["file"]): r for r in csv.DictReader(f)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("base_dir")
    ap.add_argument("ext_dir")
    ap.add_argument("--conns", type=int, default=100, help="connections shown in the figure")
    a = ap.parse_args()
    base, ext = load(a.base_dir), load(a.ext_dir)

    rows = []
    for key in sorted(base):
        if key not in ext:
            continue
        b, e = base[key], ext[key]
        row = {"threads_or_max": key[0], "conns": key[1], "file": key[2]}
        for m in ("rps", "p50_ms", "p99_ms"):
            bm, em = float(b[f"{m}_mean"]), float(e[f"{m}_mean"])
            row[f"{m}_base"] = f"{bm} ± {b[f'{m}_std']}"
            row[f"{m}_adaptive"] = f"{em} ± {e[f'{m}_std']}"
            row[f"{m}_change_pct"] = round((em - bm) / bm * 100, 1) if bm else ""
        rows.append(row)

    out = os.path.join(a.ext_dir, "compare_vs_baseline.csv")
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)
    print(f"wrote {out}")
    for r in rows:
        print(f"t={r['threads_or_max']} c={r['conns']:>3} {r['file']:>8}: rps {r['rps_change_pct']:>6}%  "
              f"p99 {r['p99_ms_change_pct']:>6}%")

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib not installed - skipping graph")
        return
    plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False})
    files = ["1k.bin", "100k.bin", "1m.bin"]
    threads = sorted({k[0] for k in base})
    fig, axes = plt.subplots(1, 3, figsize=(9, 3))
    for ax, fname in zip(axes, files):
        for j, (src, label, color) in enumerate(((base, "fixed pool (S3)", "#257de0"),
                                                 (ext, "AdaptivePool (S4)", "#f47230"))):
            ys, es = [], []
            for t in threads:
                r = src.get((t, a.conns, fname))
                ys.append(float(r["rps_mean"]) if r else 0)
                es.append(float(r["rps_std"]) if r else 0)
            xs = [i + (j - 0.5) * 0.38 for i in range(len(threads))]
            ax.bar(xs, ys, width=0.38, yerr=es, capsize=2, color=color, label=label,
                   edgecolor="white", linewidth=1)
        ax.set_xticks(range(len(threads)))
        ax.set_xticklabels([str(t) for t in threads])
        ax.set_xlabel("threads (fixed) / max threads (adaptive)")
        ax.set_title(f"{fname}, {a.conns} connections")
        ax.grid(axis="y", alpha=0.3)
    axes[0].set_ylabel("requests / s")
    axes[0].legend(fontsize=7, frameon=False)
    fig.tight_layout()
    fig.savefig(os.path.join(a.ext_dir, "fig_compare_rps.png"), dpi=200)
    print("wrote fig_compare_rps.png")


if __name__ == "__main__":
    main()
