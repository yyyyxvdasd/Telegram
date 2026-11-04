# Restore fast playback target loading

Evidence from fa65d4a6 exported audit: cursor 373293056 waits on a request at the same offset from 13:02:59.521 until at least 13:03:12.013 (12493 ms). Other video data arrives at 3–5 MB/s and no competing download bytes are reported. Urgent cursor remains327868885 while reads advance; missing requested chunks bypass urgent update. In another seek, rapid budget holds 2 MiB until 13:03:49.073, initially yielding3–4MB/s; full window restores at its current deadline. First seek payload is often a later chunk, not the demanded one. Network/server cause of the slow RPC is not known.

Fix: update urgent position on every valid actual read; cached reads clear stale urgency. When current missing active request is >=2500ms old AND other bytes have progressed since it was enqueued, replace that single request once per unchanged read cursor/seek on the alternate download connection; preserve all other active/delayed requests. Never retry a delayed/decrypting response, cached target, paused/disallowed/cancelled transfer, pending reference/CDN reupload, or a network-wide no-progress wait. No new poller: existing read wakes trigger the check. Track byte progress at request dispatch.

Separate rapid-seek detection (within3s) from the quiet hold (500ms), so the last target's full window refills after0.5s without another read/packet. Add target-specific payload logs distinct from first arbitrary payload. Preserve latest-seek acknowledgement, visible-cover gating, download exclusivity and 3s rebuffer target.

- [x] Regression fixtures: actual read moves urgent cursor for preexisting requests; stale-target replacement is bounded, uses alternate connection and returns only its range; intentional waits don't retry. Update rapid policy/timer boundary cases. No Java execution.
- [x] Implement targeted recovery and 500ms hold; add truthful target payload evidence.
- [x] Static fixture/Python/whitespace checks and read-only review.

Constraints: no compilation, Java/unit execution, commits, UI buffer percentage redesign or unrelated thumbnail/file-reference fixes. Existing normal recovery of references is out of this seek-specific fix scope.

Validation: 20 Python files parsed and 21 Java fixtures assembled, including native range selection/return and same-offset generation reopening cases; XML parsed and git diff --check clean. No compilation or Java/device tests executed. Read-only review confirmed range selection/late-response handling; its same-offset generation retry-reset finding was fixed and covered in fixture. Slow server/network RPC root cause remains unknown; this change adds bounded client recovery rather than asserting the network is fixed.
