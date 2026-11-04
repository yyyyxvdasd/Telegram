# Download overlay and retained latest-video target

User: download list should cover PhotoViewer and dismiss back to the same player. Leaving playback should keep downloading only the latest played video; visible current-list covers remain first. Explicit answer: other queued tasks stay paused even after the latest video completes. No compilation.

Separate active-player owner from a retained account/file target (no viewer reference). Active playback updates retained target; clearing active playback keeps it. Cover admission remains first, then active/retained target. Queue scheduler recognizes retained focus; finished/failed/cancelled targets do not automatically resume unrelated work. Explicit manual task selection may replace the retained target when no player is active; the existing Resume All action can explicitly release focus. Cancel All outside playback still cancels the retained download.

PhotoViewer marks played native documents for download-store retention, preserves the current read cursor and in-flight data on source close, then continues ordinary prefetch/fill without player-read gating. Other videos stay queued. Opening another native video replaces focus, including a manually started non-streamable download.

Use BaseFragment.showAsSheet with a fresh DialogsActivity/download tab above the existing player (no close/release), preserve full actions. Dismiss only the overlay on Back. A small DownloadListOverlay helper handles duplicates/lifecycle/account and opening another preview safely: current completed-preview row just dismisses sheet; unfinished rows retain their original pause/cancel interaction, another preview closes/replaces the old viewer only when selected. Reuse and rename previous close callback to media navigation.

Visible download thumbnails opt in to cover priority; scroll/layout/detach update visibility. A foreground cover-window scope filters out underlying chat covers while the sheet is shown. ImageReceiver snapshots its UI window token; background image queue reads snapshots only. Scope release restores chat priority.

- [x] Regression fixtures first: retained focus across stop/new playback/cover completion, explicit manual override/resume-all; overlay no viewer release and preview routing; visibility/window scope. Do not execute Java.
- [x] Implement retained admission, source-close continuation and store registration.
- [x] Implement sheet UI and visible cover scope; preserve other list actions.
- [x] Static checks and fresh read-only review.

Retained focus is runtime state, not a persisted viewer or file handle. Do not auto-release on completion. No additional native changes, builds, commits or polling loops. Retain actual cancellation authority and avoid restarting a user-cancelled file. Retained targets carry a stopped flag, set by explicit cancel/delete/cancel-all; new operations for the same filename cannot pass admission until new playback/manual selection resets it.

Validation: 23 Python files parsed; 27 Java fixtures assembled across bounded batches (including real ImageReceiver window snapshots and actual retained queue state), plus queue service fixtures/admission source and dialog/provider XML. git diff --check clean. No Java/native compilation, Java test execution or Android device verification. Fresh read-only review identified a cancel/recreated-operation loophole, addressed via retained stopped state and queue regression coverage. Completed-preview and unfinished-row interactions are intentionally distinct so existing cancellation remains accessible.
