# Rapid Seek Prefetch Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Implement inline; request a read-only review at the end.

**Goal:** Reduce cancelled prefetch traffic during repeated video seeks while sending the current read request immediately.

**Architecture:** A small synchronized, time-driven Java policy detects a second seek within 3000 ms and caps the sum of actual active and delayed request sizes at a 2 MiB budget. A stage-queue callback restores the configured window after 3000 ms without another seek. Playback ownership, read-generation admission and cancellation stay authoritative.

**Tech Stack:** Existing Java download scheduler and benchmark controller; no new dependencies.

**Spec:** Design below; implementation choices are the assistant's defaults for the user's authorized optimization.

## Design

- Keep the configured window for opening a video and the first isolated seek.
- Repeated seeks less than 3000 ms apart activate a 2 MiB actual byte budget until 3000 ms after the last seek. Keep configured concurrency so small aligned fragments can fill the budget.
- Include delayed payloads in the budget. When byte capacity is exhausted, release one far active request for a new urgent read even if request count is below the configured maximum.
- Send urgent requests immediately; do not change configured chunk sizes, startup buffering or rebuffer duration.
- Prefer a temporary window reduction over debouncing downloads (delays first data) or retaining old requests (conflicts with latest-position priority).
- Reset on player exit/replacement. Pause automatic benchmarking while the reduced window is active.
- Already transmitted bytes cannot be recalled; the first cancellation can still discard the previous full window.

## Global Constraints

- Do not compile, run Java/JVM tests, commit or discard existing workspace edits.
- Current-video exclusivity and the last seek/open generation remain mandatory.

## Review Focus

- First seek versus repeated seeks and the exact 3000 ms boundary.
- Profile chunks from 128 KiB to 1 MiB; never enlarge a small configured window.
- Quiet-time callback after another seek, pause, cancellation, exit or ownership replacement.
- Cached/queued actual reads still refill and resume after the quiet interval.
- Benchmark results must exclude the reduced-window interval.

## Task: Policy and integration

- [x] Write regression fixtures for single/burst seeks, byte budgets, expiry/reset, scheduler integration and benchmark suspension.
- [x] Implement the pure policy and connect request limits, restore scheduling, audit fields and benchmark pause.
- [x] Validate Python syntax and extracted Java fixture assembly; run git diff --check. Java tests remain unexecuted per user request.
- [x] Obtain read-only code review, address findings, and report limits without claiming device performance is verified.
