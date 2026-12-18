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

---

## Sprint 4 (Final, cumulative)

### Selena (Yang) Zhang

Looking back, my use of AI changed a lot over the four sprints. In Sprint 1 and 2 I mostly used Claude to understand things: the producer/consumer model, how the skeleton should be split into files, and whether our citations were real. In Sprint 3 I used it more during implementation, for the thread pool and the `wrk` benchmark scripts. In Sprint 4 I relied on it the most. The AdaptivePool design (watching the queue, growing fast and shrinking slowly) came from our own proposal in Sprint 1 and 2, and I used Claude to turn that design into a first implementation, along with the test endpoints, the open-loop load generator and a first draft of the paper. I then built and tested everything on my Mac, ran all the experiments, and checked every result and number in the paper against our data.

What worked: it was really fast, and it was good at catching measurement problems I wouldn't have noticed. For example, it pointed out that `wrk` is closed-loop, so a queue never builds up, and it added a check for how late the client itself sends requests. That check later explained an outlier in our data.

What didn't: it still made mistakes I had to catch, like the httpd "doubles threads" claim in Sprint 2, a citation I couldn't verify in Sprint 3, and in Sprint 4 a test command that didn't work in my Mac's shell. Also, our hypothesis turned out to be mostly wrong. AI can't make an idea work. It can only help you test it faster.

What I'd do differently: when AI writes a big chunk of code, I would go through it line by line before running anything, instead of reading it afterwards. Having working code is not the same as understanding it, and that gap is easy to miss when everything compiles on the first try.

My biggest lesson is that deep understanding comes from the data, not from the explanation. I only really understood why AdaptivePool lost when I looked at the timeline of pool size against latency and saw the pool still growing halfway through every burst. AI helped me get to that graph quickly, but I had to look at it and understand it myself.

### Minyuan Wang

This sprint I used both Claude and ChatGPT to understand and work through the AdaptivePool implementation. Compared with Sprint 3, the system became more complicated because the worker pool could now grow and shrink while the server was running. I used these tools to help reason about how the monitor thread should interact with the worker pool, how new workers could be added, and how idle workers could be retired without disrupting ongoing requests.

What helped most was using Claude and ChatGPT to break down the dynamic thread pool into smaller problems. They provided different explanations and implementation suggestions for thread coordination, synchronization, and the interaction between the queue and the number of active workers. This made it easier to understand the overall design and integration.

Where they went wrong: some suggestions did not fully account for our existing thread pool structure and synchronization rules. AI could explain a possible implementation, but that did not mean it would work safely with our actual code. We still had to review the logic and test the behavior ourselves.

My takeaway is that AI can help make complicated concurrency problems easier to approach, but correct integration and thread safety still require our own understanding.

### Yao Qin

This sprint I used both Claude and ChatGPT mainly to help with the performance evaluation of AdaptivePool and the interpretation of our experimental results. I used them to think through different workload patterns, including steady and bursty traffic, and to understand how fixed-size pools and adaptive pools might behave differently under I/O-bound and CPU-bound workloads.

What helped most was using Claude and ChatGPT to explore the relationship between queue length, worker pool size, throughput, and tail latency. They also helped me understand why we needed an open-loop load generator instead of relying only on wrk. With open-loop testing, requests are sent according to a planned schedule, making it possible to observe queue buildup and response delays under heavy bursts.

Where they went wrong: some of our original expectations about AdaptivePool were not supported by the experimental results. AI could help explain why an adaptive design might perform better, but that did not mean our implementation would actually outperform fixed-size pools. We had to look at the latency results and pool-size timelines rather than rely on theoretical explanations.

My biggest takeaway is that performance research is not about proving that our design works. It is about testing our assumptions honestly and accepting what the data shows.
