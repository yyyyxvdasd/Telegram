# Download list entry and playback handoff

User reports download-list button hidden while a video is open, and sees two downloads after leaving two videos. No compile.

Evidence: TgUtils.enterDownloadAct navigates underlying fragment without closing PhotoViewer overlay; PhotoViewer.setImageIndex calls releasePlayer(false) before asynchronous prepare, clearing exclusive ownership and temporarily resuming all queues. Lists keep queued UI registrations; SharedDocumentCell uses isLoadingFile(registration) as loading, which includes paused/queued tasks. Normal viewer exit deliberately resumes queues, so two tasks after exit do not prove concurrent traffic during video2.

Fix navigation: guarded PhotoViewer closeForDownloadList callback runs after overlay removal, then open downloads on last fragment (null safe), with new DialogsActivity presented without transition and search invoked after view creation. Dismiss tools dialog first.

Fix media transition: for automatically starting streamable message videos, helper transfers exclusive target to new video account/name BEFORE releasing old player without clearing ownership; non-video/non-streamable/non-autoplay transitions retain ordinary release so a full-file download or inactive browser is not blocked. switchToNextIndex no longer releases the player before setImageIndex performs this transfer. prepare keeps existing registration lifecycle. Existing native per-dispatch allowance and HTTP gates remain. Add handoff event for exported diagnostics.

List presentation: opt-in queue-state subtitle for download-list document cells only; distinguish active, queued, priority-wait and manually stopped, retaining registered-task cancel actions. Refresh visible cells using existing 1s tick, without requiring an order change.

- [x] Write fixtures for viewer handoff order/overlay callback, queue ownership across two videos and normal exit. Static only, no Java execution.
- [x] Implement guarded overlay close/navigation and transfer without unrestricted gap.
- [x] Add list-only queue status and existing-tick refresh.
- [x] Static fixture/Python/whitespace checks and read-only review.

Constraints: no compile/test execution/commits; don't change exit auto-resume, delete queued resources, re-label queued as canceled, or promise that already transmitted old payload can be recalled. Callback must not navigate if closing fails/editing/animation blocks the close; shared document cells outside downloads keep prior behavior.

Validation: parsed 22 Python files; assembled 25 Java fixtures and the existing queue service fixtures without compiling or executing Java. Dialog/provider XML parsed; git diff --check clean. Read-only review found no initial blocker; subsequent call-chain audit removed duplicate releases in switchToNextIndex, covered by its actual-method fixture. UI and device behavior still require user verification. Exit intentionally restores normal queues; already transmitted old chunks may still arrive after cancellation.
