# Profiling x86-64 Metal under Rosetta

On 2026-12-07, a standalone x86-64 Mach-O ran on an Apple M5 Max with
macOS 27.0.1 (26A434) and Xcode 27.2 (27B52). The process reported
`sysctl.proc_translated = 1` for each run. Its CPU mode ran a deliberately
non-inlined integer loop. Its GPU mode issued five serial 1 MiB Metal buffer
fills with distinct byte values and checked both command completion and
readback. EU4 was never launched.

| Tool | Observed signal |
| --- | --- |
| `/usr/bin/sample` | A 3-second attach at 1 ms requested spacing reported 2,464 samples on the translated main thread. The call graph attributed 2,462 to the loop call site in `main` at probe line 28. Inner translated frames were unresolved addresses. |
| `/Applications/Xcode.app/Contents/Developer/usr/bin/xctrace` | Time Profiler attached with `--no-prompt` and a 5-second limit, saved a trace and exported 5,432 `time-profile` rows. The exported stack identifies the x86-64 image, `main` and probe line 28. The hot leaf appeared as translated addresses without the `cpu_probe` symbol. |
| `MTLCommandBuffer.GPUStartTime` and `GPUEndTime` | All five buffers completed and returned expected bytes 1–5. After completion, start and end were nonzero and ordered. End minus start was 11.79–12.54 µs. |
| `mach_absolute_time()` | The process reported a 1:1 nanosecond timebase and strictly ordered encode-start, post-commit and post-wait ticks. First iteration encode-to-commit was 3,554.62 µs and encode-to-completion was 6,150.25 µs. Iterations 2–5 measured 10.00–62.25 µs and 580.58–651.33 µs respectively. |

The two profiler attaches were separate from the timed Metal run. The sample
count and trace weights describe sampling, and attaching adds unmeasured
observer overhead. The first-iteration difference shows why startup must be
tracked separately. This probe does not estimate warm renderer variance,
timestamp overhead or whether EU4's own translated hot paths will symbolize
more fully.

For Step 2, use the external profilers for exploratory CPU attribution at
resolvable call sites. Neither of the verified modes provides the paired
per-frame CPU encode/submit/completion and GPU durations required for automated
A/B/A trials. Use the existing timing surface if it can delimit those events
on the faithful baseline. Otherwise use the planned opt-in timestamps, read
GPU times after completion, and measure observer overhead and A/A noise on that
baseline. Command-buffer duration alone does not establish frame duration.
Metal System Trace and live EU4 profiling remain untested.

The probe source, report and trace exports are retained under
`$EU4_EVIDENCE_ROOT/research/live-metal-feasibility.hGpWSu/profiler/`.
These are the invocations from the experiment, with the original PIDs
represented by the process variables.

```sh
xcrun clang -arch x86_64 -g -O2 -fno-inline -fobjc-arc -framework Foundation -framework Metal -o probe probe.m
./probe | tee gpu.txt

./probe 24 > sample-process.txt & sample_pid=$!
sample "$sample_pid" 3 1 -file sample.txt > sample.stdout 2> sample.stderr

./probe 24 > trace-process.txt & trace_pid=$!
xcrun xctrace record --no-prompt --template 'Time Profiler' --attach "$trace_pid" --time-limit 5s --output probe.trace > trace.stdout 2> trace.stderr
xcrun xctrace export --input probe.trace --toc --output toc.xml
xcrun xctrace export --input probe.trace --xpath '/trace-toc/run/data/table[@schema="time-profile"]' --output cpu.xml
```

The two CPU probes were stopped and reaped separately after their respective
sampler and recorder returned. Verify the retained exports against these digests.

| Record | SHA-256 |
| --- | --- |
| `probe.m` | `0b2499d5a742fb657296ec0db2b7b84d3bad890233c76bb00338d0880cf28730` |
| `probe` | `ad370c7a3c9af5bbe4e08d2c521a360cbedb311edf7c256bbe72010be45d16c0` |
| `sample.txt` | `1f5e5e2913af53714e5addce8f4afbc0eb03cd4b96ee1d5ad2017ea6fa4b926a` |
| `cpu.xml` | `baa22509b3525b882fb0cbdade08e1cdf91ca2b2c26cf1d387fc67af18b746eb` |
| `gpu.txt` | `09f5dcade12a09814af8edc47a0bcab4ba9169f1160a16b0d3dcf53294d0b42f` |
