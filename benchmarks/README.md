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
