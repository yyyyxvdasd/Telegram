# Download anomaly records and sharing

User request: retain useful diagnostics without a computer, expose an anomaly-record button in the custom dialog and share a log attachment. Continue without compiling.

Design: record all existing TgDownloadAudit events, speeds, warning/recovery snapshots in a private rolling store (4 × 512 KiB). A dedicated bounded background queue keeps I/O off playback/network/UI threads. No logcat subprocess or broad application log collection. Records survive app restart; errors and queue overflow remain visible.

UI: add one compact button beside cancel. Show retained size/count and the latest five anomaly summaries. Share exports a stable chronological UTF-8 text snapshot through the existing FileProvider and system chooser; no automatic sending. Offer clear only inside the records dialog. Export snapshots live under files/cache (already supported by provider), retain at most five, and never expose the rolling files directly.

Files: new DownloadAuditFileStore.java (pure Java rotation/export/summary), DownloadAuditRecorder.java (bounded async Android adapter), tests/download_audit_store_test.py (real filesystem fixtures). Modify DownloadTrafficAudit.java central output sink, AppDialogUtils.kt and dialog_custom.xml.

- [x] Write store behavior fixtures before implementation: rotation order/size, restart, summary, stable export, clear; no Java execution.
- [x] Implement store/adapter and audit sink; preserve diagnostic/scheduling behavior.
- [x] Add compact button, records dialog, asynchronous share with content URI/grant and useful error states.
- [x] Static fixture assembly/XML/Python checks and read-only review.

Review focus: bounded disk and memory, queued writes included before export, no mutable rolling-file sharing, error recovery, context lifecycle, provider path/URI permission, preserve all four audit output paths, no main-thread disk work, no downloads modified.

Execution: inline in existing authorized workspace; no commits/builds/test execution.

Validation: parsed 19 Python files, assembled 19 Java fixtures (including real rolling-store and recorder behavior fixtures), parsed dialog/provider XML, and git diff --check clean. No compilation, Java execution or Android device verification performed. Read-only review found no important blocker; flush-time gap ordering and marker-presence assertions were corrected.
