# Benchmarks

Black-box performance tests for our web server. The scripts start `wserver`, load it from the outside with [`wrk`](https://github.com/wg/wrk), and save every raw result.

## Requirements

- `wrk` (`brew install wrk` on macOS, `sudo apt install wrk` on Ubuntu)
- Python 3
- `matplotlib` for graphs only (`pip3 install matplotlib`)

## How to run

From the repo root:

```bash
make
python3 benchmarks/run_bench.py --quick                  # smoke test, about 20 min
python3 benchmarks/run_bench.py                          # full baseline, about 1.5 to 2.5 hours
python3 benchmarks/summarize.py benchmarks/trials/<run_id>
```

Close other apps and don't use the machine while the full run is going.

## What it measures

| | |
|---|---|
| **Independent variables** | worker threads in the pool (1, 2, 4, 8); concurrent connections (10, 50, 100, 200); requested file size (1 KB, 100 KB, 1 MB) |
| **Dependent variables** | requests/sec; latency mean, p50, p90, p99; socket errors and non-2xx responses |
| **Held constant** | bounded buffer size (16), FIFO scheduling, 2 wrk threads, 5 s per run, same machine |
| **Trials** | `--trials` per configuration (default 5), reported as mean ± standard deviation. Our baseline (`trials/20261125-211155`) used 3 trials: 48 configurations, 144 runs |

The server is restarted for each thread count.

**Cooldown between runs.** Our server closes the connection after every response, so `wrk` opens a new TCP connection, and uses a new local port, for every request. macOS only has 16,384 ephemeral ports (49152 to 65535), and a closed connection keeps its port in TIME_WAIT for 30 s (2 × MSL of 15 s). In our first attempt, with only 1 s between runs, back-to-back 100 KB runs used up all the ports and `wrk` stalled (throughput dropped from about 16,000 to about 200 req/s, with no errors reported). The script now waits before each run until there are fewer than 2,000 sockets in TIME_WAIT (up to 60 s). The TIME_WAIT count and wait time for each run are saved in `results.csv`.

## Output

Each run creates `trials/<run_id>/`:

- `env.txt`: machine specs (OS, CPU, cores, memory, wrk version)
- `raw/`: the full, unedited `wrk` output for every single run
- `results.csv`: one row per run, parsed from the raw output
- `summary.csv`: mean and standard deviation per configuration (made by `summarize.py`)
- `fig_*.png`: graphs used in the paper (made by `summarize.py`)

---

# Sprint 4: fixed pools vs. AdaptivePool

Sprint 4 uses two experiments.

## Experiment A: the Sprint 3 rig, unchanged

Same script, same machine, same matrix (1/2/4/8 threads × 10/50/100/200 connections × 1 KB/100 KB/1 MB, 3 trials, 5 s). The only change is `--adaptive`, which starts the server as `wserver -a -m 1 -t <threads>`, so `<threads>` is now the *maximum* pool size.

```bash
make
python3 benchmarks/run_bench.py --trials 3 --adaptive          # ~1.5 h, writes trials/<id>-static-adaptive/
python3 benchmarks/summarize.py benchmarks/trials/<id>-static-adaptive
python3 benchmarks/compare_static.py benchmarks/trials/20261125-211155 benchmarks/trials/<id>-static-adaptive
```

`compare_static.py` writes `compare_vs_baseline.csv` (every configuration, base vs. extended, % change) and `fig_compare_rps.png`.

## Experiment B: workloads that keep workers busy

The Sprint 3 baseline showed that cached static files never keep a worker busy, so pool size barely matters there. Experiment B adds requests that hold a worker:

- `GET /io?ms=N`: the worker sleeps N ms (blocking I/O, no CPU)
- `GET /cpu?us=N`: the worker burns N µs of CPU time

and sends them with an **open-loop** load generator (`loadgen.py`) instead of wrk. wrk is closed-loop: a slow server makes wrk slow down too, so a queue never builds up. `loadgen.py` sends each request at its scheduled time no matter how the server is doing, and measures latency from the *scheduled* time.

| | |
|---|---|
| **Workloads** | `io-steady`, `io-bursty`, `cpu-steady`, `cpu-bursty` (defined at the top of `run_adaptive.py`) |
| **Mix** | 80% `/1k.bin` + 20% `/io?ms=10` (io) or `/cpu?us=5000` (cpu) |
| **Steady** | Poisson arrivals, 1000 req/s |
| **Bursty** | every 2.5 s: 2.0 s at 400 req/s, then a 0.5 s burst at 3000 req/s (average ~920 req/s) |
| **Configs** | fixed 1, 2, 4, 8 workers; AdaptivePool min 1, max 8, 50 ms sampling |
| **Held constant** | buffer 16, FIFO, 20 s per run, same machine |
| **Trials** | 3; trial *k* uses seed *k* for every config, so all configs in a trial get the **same** arrival schedule |
| **Measured** | throughput, latency mean/p50/p90/p99/max, errors, time-averaged live workers |

```bash
make
python3 benchmarks/run_adaptive.py --quick                 # smoke test, ~5 min
python3 benchmarks/run_adaptive.py                         # full: 4 workloads x 5 configs x 3 trials, ~30 min
python3 benchmarks/summarize_adaptive.py benchmarks/trials/<id>-adaptive
# optional: sensitivity to the monitor's sampling interval
python3 benchmarks/run_adaptive.py --intervals 10,50,200 --workloads io-bursty,cpu-bursty --configs adaptive-1-8-i10,adaptive-1-8,adaptive-1-8-i200
```

Output in `trials/<id>-adaptive/`:

- `workloads.json`: the exact workload and server arguments used
- `raw/<workload>_<config>_trial<k>.csv`: one row per request (scheduled time, path, latency, status, how late the client sent it)
- `raw/..._pool.csv`: AdaptivePool trace, one row per 50 ms sample (queue length, live and idle workers, grow/shrink)
- `raw/..._loadgen.txt`: the exact server and loadgen commands and the loadgen summary
- `results.csv`, `summary.csv` (mean ± std over trials), `fig_p99.png`, `fig_cost.png`, `fig_timeline_*.png`

**Checking the client.** The load generator runs on the same machine. `client_send_late_p99_ms` in `results.csv` says how late (p99) the client sent requests compared with the schedule; if it is more than a few ms, the client, not the server, is the bottleneck and the run should not be trusted.

**No TIME_WAIT problem here.** `loadgen.py` closes each socket with `SO_LINGER = 0` after the server has closed its side. That sends a RST, so no socket stays in TIME_WAIT, and the ephemeral-port problem from Sprint 3 does not happen.
