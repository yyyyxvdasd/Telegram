# Request phase diagnostics

User wants to identify why an individual video request is slow, and to know the share range. Scope: observations only, no download scheduling changes and no compilation.

Use optional RequestTiming on synchronous download requests. Existing sync API delegates to an overload with a nullable timing; existing async/internal callers retain behavior. Stamp native dispatch using the existing write callback (handoff to transport, NOT proof of physical transmission/server receipt), raw JNI response entry before decoding, stage enqueue and stage execution. Stamp successful data processing separately. No JNI signature changes or quick-ack flag changes. Native initial-download dispatch notification is opt-in via unused local flag4096; legacy callbacks remain unchanged. Missing dispatch notification is explicitly unknown, supporting an older .so without misleading queue attribution. No raw request contents, credentials, addresses or message text.

Record slow/completed/current-target timing and include oldest/current target details in periodic anomaly snapshots and recovery attempts. Include token/DC/download connection/account connection state and per-connection recent receive age. Repeated native dispatch callbacks are counted (possible resend, not TCP retransmit count). Keep logging bounded with existing sampler and per-file/connection throttles; timing objects only for watched downloads.

Share: all retained rolling records (4x512KiB, not lifetime history), including warning/recovery/context; preview only latest5 anomaly lines. Exports remain separate snapshots. Update UI text/header to make this explicit.

- [x] Add pure timing + actual ConnectionsManager boundary fixtures before production; do not execute Java.
- [x] Optional transport/response/stage timing and FileLoadOperation contextual logs; preserve request flags/freeing/callback behavior. Add native initial-handoff observer flag in Defines.h/ConnectionsManager.cpp; no request scheduling or server semantics change.
- [x] Clarify sharing retention in dialog/export header.
- [x] Static checks, meaningful fixture assembly and read-only review.

Review focus: timing visibility across threads, native handoff terminology, backward compatibility, no per-fast-chunk log flood, queued/decoded/error paths, delayed/CDN processing, no stale owner attribution, nullable old requests. Server vs network remains indistinguishable from client evidence alone.

Validation: 21 Python files parsed, 23 Java fixtures assembled, dialog/provider XML parsed and git diff --check clean. No Java/native compilation, Java test execution or device testing. Fresh read-only review found the missing initial native write notification and deferred-wait accounting; both addressed. A separate limited review of the new native flag/path found no further definite risk. Native library must be rebuilt to receive initial-dispatch notifications; an older library safely reports dispatch_unobserved. The JNI signature and network scheduling are unchanged.
