# Glossary

Terms we use in our code, diagrams, benchmarks and paper (`docs/paper/main.tex`).
Each term links the concept to where it shows up in our project.

## Server architecture

**Master thread**: The main thread of `wserver`. It loops on `accept()` and puts each new connection into the bounded buffer. It never serves requests itself (`src/main.c`).

**Worker thread**: A thread in the pool that takes a connection out of the bounded buffer, reads the HTTP request, sends the response and closes the connection (`src/threadpool.c`, `src/http.c`).

**Thread pool**: The set of worker threads. In the baseline it has a fixed size, set with `-t` at startup.

**Bounded buffer**: A fixed-size circular queue of connection descriptors shared by the master thread and the workers. Its size is set with `-b`.

**Producer/consumer**: The pattern behind the bounded buffer: the master thread produces work (connections) and the worker threads consume it.

**Mutex**: A lock that lets only one thread change the bounded buffer at a time.

**Condition variable**: A pthread object a thread can sleep on until another thread signals that something changed. We use two: `not_empty` (workers wait on it when the buffer is empty) and `not_full` (the master waits on it when the buffer is full).

**Spurious wakeup**: A wakeup from `pthread_cond_wait()` that happens even though no thread signaled. POSIX allows it, so every wait is inside a `while` loop that re-checks the condition.

**Backpressure**: What happens when the buffer is full: the master thread blocks and stops accepting connections, so new clients wait in the kernel's listen backlog instead of being dropped.

**Listen backlog**: The kernel queue of connections that have arrived but have not been `accept()`ed yet. Ours is 128 (`src/net.c`).

**FIFO scheduling**: Workers serve connections in the order they were accepted. This is the only policy used in the baseline.

**SFF (Smallest File First)**: An optional OSTEP scheduling policy that serves requests for the smallest files first. The `-s SFF` flag is parsed but not yet implemented.

**Connection: close**: Our server closes the TCP connection after every response, so each request uses a new connection.

## Research extension

**AdaptivePool**: Our research extension: a thread pool whose size changes at runtime between a minimum and a maximum based on queue length.

**Monitor thread**: The AdaptivePool thread that wakes up every sampling interval, reads the queue length and the number of idle workers, and decides whether to grow or shrink the pool.

**Sampling interval**: How often the monitor thread checks the queue (about 50 ms in our design).

**High / low watermark**: Queue-length thresholds. Staying above the high watermark triggers growth; staying empty with idle workers triggers shrinking.

**Spawn rate**: How many workers AdaptivePool adds in one round. It doubles each round while the queue stays long (grow fast), following Apache httpd.

**Worker retirement**: How AdaptivePool shrinks: the monitor increases a `retire_target` counter, and an idle worker that sees it exits on its own, so no worker is stopped in the middle of a request (shrink slowly, one worker per round).

**Hysteresis**: Using different thresholds and time windows for growing and shrinking so the pool size does not oscillate.

## Measurement

**Throughput**: Requests completed per second (req/s).

**Latency**: Time from sending a request to receiving the full response.

**p50 / p90 / p99**: Latency percentiles. p99 is the time within which 99% of requests finish; the slowest 1% take longer. p50 is the median.

**Tail latency**: The latency of the slowest requests, usually measured as p99. It is what users notice most.

**Baseline / control group**: The unmodified server with a fixed thread pool. Its Sprint 3 numbers are what we compare AdaptivePool against in Sprint 4.

**Configuration / trial**: One combination of thread count, connection count and file size is a configuration; each configuration is run several times (trials), and we report mean and standard deviation.

**Closed-loop load generator**: A client that sends the next request on a connection only after the previous response arrives (for example `wrk`). It slows down when the server slows down and cannot create bursts.

**Open-loop load generator**: A client that sends requests on a fixed schedule whether or not earlier requests have finished. Needed for bursty traffic (planned for Sprint 4).

**Coordinated omission**: A measurement error of closed-loop tools: when the server stalls, the client also stops sending, so the slow period is under-counted in the latency numbers.

**Steady vs. bursty traffic**: Steady traffic arrives at a roughly constant rate; bursty (high-volatility) traffic alternates between quiet periods and sudden spikes.

**CPU-bound vs. I/O-bound request**: A CPU-bound request spends its time computing; an I/O-bound request spends its time waiting (for disk, network or a sleep). Pool size matters most for I/O-bound work.

**Ephemeral port**: The temporary local port the client's OS picks for each outgoing connection. macOS uses 49152–65535 (16,384 ports).

**TIME_WAIT**: The TCP state a closed connection stays in (30 s on macOS) before its port can be reused. Too many connections in TIME_WAIT used up the ephemeral ports in our first benchmark run.
