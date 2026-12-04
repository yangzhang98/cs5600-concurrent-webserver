# AI Reflection Log

Each team member writes a short personal entry (~100–200 words) every sprint.

---

## Sprint 2

### Selena (Yang) Zhang

I mainly used Claude (in the claude.ai app) this sprint. I used it to plan how to split the skeleton into files, to generate the first version of the C skeleton (`net.c`, `http.c`, `main.c`, the thread pool stubs), and to help check our bibliography citations.

What helped most: it mapped each source file to a role in our sequence diagrams, which made the code easier for me to explain. It also pulled up the real nginx and httpd source, and while doing that we noticed something we'd missed: nginx does *not* block when its thread pool queue is full, it just returns an error. That ended up in our Research Extension Update.

Where it went wrong: its first summary of httpd said the pool "doubles threads" each round, but after reading the actual source it turned out httpd doubles *child processes*, not threads. Also, its own test script had a bug at first (it read an old log file and fired requests before the server was up), so it looked like the server was broken when it wasn't. And it couldn't verify one of our book citations at first, so we went back to the actual PDF and checked the edition and chapter ourselves. Main lesson: I still have to check everything against the real source myself.

### Minyuan Wang

   I used ChatGPT and Claude this sprint, mostly to look up papers for our bibliography, to think through how our code should be structured, and to help write some of the code.

   Where it helped most was designing the main function for our skeleton. Talking it through with AI gave me a starting point for how the server should be laid out, which saved time compared to starting from a blank file.

   Where it went wrong: when we were designing the main function, some of what AI suggested didn't match the structure our team had already agreed on, so we ended up not using it. AI doesn't know how our team wants the pieces to fit together, so I couldn't just take its code as is and had to bring in my own thinking for each function. In the end, AI was a helper, but the main logic and design ideas came from the three of us working together.

### Yao Qin

I used ChatGPT and Claude this sprint, mainly to understand the concurrency ideas behind our server, like the producer-consumer model, bounded queues, and how worker threads get scheduled, and to think through how we should evaluate AdaptivePool.

What helped most was talking through how different pool sizes might behave under different workloads. It pushed me to look beyond throughput and see why p99 latency, queueing delay, and average thread count matter for an adaptive pool. It also helped me understand why our pool grows fast under queue pressure but shrinks slowly when idle.

Where it went wrong: AI sometimes made performance explanations sound more convincing than our evidence supported. In our Sprint 1 exploration, our CPU workload used wall-clock busy waiting, which looked reasonable but counted time spent waiting for the CPU as real work, so the results were misleading. We had to go back to the code and redefine the workload ourselves. My takeaway is that AI is good for exploring ideas, but it can’t replace carefully designed experiments and our own reasoning about the results.

---

## Sprint 3

### Selena (Yang) Zhang

This sprint I used Claude as a helper in three places: writing the thread pool and bounded buffer, building the benchmark scripts with `wrk`, and getting ideas for the first half of our IEEE paper.

The most helpful part was the benchmarks. I didn't really know how to test a web server before, and Claude helped me set up a script that runs different thread counts, connection counts and file sizes and turns the results into graphs. Seeing our server hit around 22,000 requests per second with no errors was a nice moment, and it gave us real numbers for the paper.

But it also made mistakes I had to catch. One citation it suggested for the paper didn't have a real source I could check, so I didn't use it. When it updated the README, it overwrote some of our Sprint 3 content, and I had to restore it from git. I also found out `wrk` is a closed-loop tool, so our latency numbers might look better than they really are. We'll list that as a limitation and try an open-loop tool like wrk2 in Sprint 4.

My takeaway: AI is great for getting a first version fast, but I still need to check every number and every reference myself.

### Minyuan Wang

This sprint I used ChatGPT and Claude mainly to think through the implementation and integration of our concurrent web server. I used AI to help reason about how the main server loop, worker threads, and bounded buffer should work together, and to get suggestions when I was unsure how to organize or debug parts of the implementation.

What helped most was using AI as a second perspective when connecting the different components. It helped me break down problems and identify possible edge cases, especially around coordinating the master thread and worker threads. This made it easier to understand how the pieces fit together.

Where it went wrong: some suggestions were too generic and did not fully match our existing architecture or implementation decisions. I still had to compare the suggestions with our actual code, test the behavior, and make adjustments rather than accepting the generated solution directly.

My takeaway is that AI can speed up implementation and debugging, but understanding the overall system and verifying that the components work together is still our responsibility.

### Yao Qin

This sprint I used ChatGPT and Claude mainly to help reason about the performance evaluation of our concurrent web server and the research questions for our paper. I used AI to discuss how worker thread counts and concurrent connections could affect throughput and latency, and why metrics such as p50, p90, and p99 latency are useful in addition to requests per second.

What helped most was having AI explain possible interpretations of benchmark results and help organize technical ideas for the paper. It helped me think more carefully about the trade-offs between throughput, response time, and resource usage, which will also matter when we evaluate AdaptivePool in Sprint 4.

Where it went wrong: AI sometimes suggested explanations that sounded reasonable but were not necessarily supported by our actual benchmark data. A performance result alone does not prove why the system behaved that way. We still needed to examine the measurements and distinguish observations from hypotheses.

My takeaway is that AI is useful for exploring performance questions and organizing technical writing, but conclusions must come from our experiments and verified evidence.
