# Download Anomaly Recording Implementation Plan

> **For agentic workers:** Implement inline with superpowers:executing-plans; finish with read-only code review.

**Goal:** Capture enough bounded Logcat evidence to diagnose slow video downloads without changing scheduling.

**Architecture:** A pure time-driven detector consumes stage-queue operation snapshots. Existing traffic samples also report aggregate discard bursts; explicit request/final failures are recorded separately. All records use TgDownloadAudit, with per-code/account/file cooldowns.

**Tech Stack:** Existing Java audit sampler, FileLoader and FileLoadOperation; no dependencies.

## Design and constraints

- Detect requests older than 3 s, a stable missing playback target waiting 3 s, no requests for a missing target for 2 s, read binding pending for 3 s, reference refresh pending 3 s, no progress 5 s, and playback buffering 5 s.
- Detect disallowed in-flight requests persisting 2 s and player buffering without a registered operation for 5 s.
- Report recovered conditions. Reset condition duration on seek/ownership changes; suppress expected cover pauses and reference-refresh stalls in network classifiers.
- Flag app-wide discard bursts only when at least 2 MiB and 25% of payload in a sample; label them as observations, not proven bugs.
- Record non-cancel failures and symbolic RPC errors; do not log authentication data, URLs or local full paths.
- Limit repeated anomaly warnings to once per 15 s per code/account/file; bound static tracking maps.
- Snapshot reports include request/target ages, actual read state, offsets, datacenter, byte progress and prefetch state. Warn if a prefetch restoration callback runs over 1 s late.
- No new polling loops, retries, parameter changes, compilation, Java execution or commits.

## Review focus

- Cached playback and no-network conditions must not be labeled missing-target stalls.
- Intentional cover pauses, reference refresh, rapid seeks and operation replacement reset or classify waits correctly.
- Per-operation snapshots must remain on stageQueue; network/failure logging must not iterate mutable request arrays on other threads.
- Error strings must remain bounded and sanitized; monitor state must remain bounded.
- Warnings and recovery must be useful without flooding Logcat or affecting native byte callbacks.

## Task

- [x] Write pure detector and snapshot-integration regression fixtures before production changes.
- [x] Implement snapshot detection, aggregate diagnostics, and explicit failure records.
- [x] Assemble fixtures, check Python syntax and git diff whitespace; do not compile or execute Java tests.
- [x] Obtain read-only review, fix findings and provide Android Studio filter instructions.

Validation: parsed 18 Python files and assembled 17 Java fixtures without compiling or executing Java. Git whitespace check clean. Read-only review findings on native cancellation and stale observation clocks addressed; continuous-sampling fixture retains intermediate 11000/14000 ms samples. Device verification remains with the user.
