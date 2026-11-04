# Cached seek request reuse implementation plan

**Goal:** Avoid repeatedly cancelling the same future missing chunks when scrubbing inside cached video, preserving latest-position priority for uncached seeks.
**Authorization/spec:** User approved the preceding log-based proposal with “改一下”. No software decoder changes and no compilation.
**Architecture:** Keep the seek serial/engine acknowledgement barrier. Defer request reconciliation until the latest confirmed actual byte read. Retain only requests intersecting the first missing forward window (normal profile chunk size × concurrency); cancel other active/delayed requests and return their ranges. Rebind retained request diagnostics to the current seek serial. Keep 500ms prefetch recovery and global video/cover admission unchanged.

- [x] Add regression scenarios using actual seek/read/reconciliation methods: repeated cached seeks retain the same requests; uncached jump cancels unrelated data; useful delayed data survives; stale/unknown reads cannot refill; no-new-open cached reads still refill; budget restoration/admission remains intact.
- [x] Modify FileLoadOperation seek invalidation, reconciliation and startup hook; add bounded per-seek reuse diagnostics. Adapt existing test fixtures to the new delayed-cancellation semantics.
- [x] Verify Python syntax and fixture construction only, inspect local APIs and run git diff --check. Do not run Java, Gradle, javac, kotlinc or unittest.
- [x] Obtain independent read-only review and resolve substantive findings; record limits without claiming device validation.

**Review focus:** Cached islands and no forward gap; unaligned cursor inside an already-requested chunk; old callbacks arriving before the new read; paused/queued operation bound before initialization; deferred responses/freeResources and cancellation range restoration.
**Execution:** Inline in existing shared workspace to preserve cumulative edits; no commit, push or worktree migration.

**Validation result:** Python syntax parsed for 26 test files; 7 impacted Java fixtures assembled without execution; git diff --check clean. Independent read-only review found no substantive issue. Actual startup/refill and incoming payload disk writes require user device/build validation; service-double fixtures do not prove these paths at runtime. No compilation/test execution or native/decoder changes.
