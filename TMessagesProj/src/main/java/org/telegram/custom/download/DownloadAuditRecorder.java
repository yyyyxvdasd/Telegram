package org.telegram.custom.download;

import android.os.Build;
import android.os.Process;
import android.os.SystemClock;
import android.util.Log;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.ApplicationLoader;
import org.telegram.messenger.BuildVars;
import org.telegram.messenger.DispatchQueue;

import java.io.File;
import java.io.IOException;
import java.text.SimpleDateFormat;
import java.util.ArrayDeque;
import java.util.Arrays;
import java.util.Date;
import java.util.Locale;
import java.util.UUID;

/** Bounded asynchronous sink for TgDownloadAudit only; never reads system Logcat. */
public final class DownloadAuditRecorder {
    public interface Callback<T> { void complete(T value, String error); }
    private static final int MAX_PENDING = 256, MAX_MESSAGE_CHARS = 8192;
    private static final ArrayDeque<Entry> pending = new ArrayDeque<>();
    private static boolean scheduled;
    private static long dropped;
    private static DownloadAuditFileStore store;
    private static volatile String storageError;
    private static long lastErrorLoggedAt;

    private static final class QueueHolder {
        static final DispatchQueue queue = new DispatchQueue("downloadAuditIo", true, Process.THREAD_PRIORITY_BACKGROUND);
    }
    private static final class Entry {
        final long wallTime = System.currentTimeMillis(), elapsed = SystemClock.elapsedRealtime();
        final long thread = Thread.currentThread().getId();
        final char level;
        final String message;
        Entry(char level, String message) { this.level = level; this.message = message; }
    }
    private DownloadAuditRecorder() {}

    public static void record(char level, String message) {
        if (message.length() > MAX_MESSAGE_CHARS) message = message.substring(0, MAX_MESSAGE_CHARS) + "… [truncated]";
        synchronized (pending) {
            if (pending.size() >= MAX_PENDING) { dropped++; return; }
            pending.addLast(new Entry(level, message));
            if (scheduled) return;
            scheduled = true;
        }
        QueueHolder.queue.postRunnable(DownloadAuditRecorder::drain);
    }

    private static DownloadAuditFileStore store() throws IOException {
        if (store == null) {
            if (ApplicationLoader.applicationContext == null) throw new IOException("Application is not ready");
            store = new DownloadAuditFileStore(new File(ApplicationLoader.applicationContext.getFilesDir(), "download_audit"), 512 * 1024, 4);
        }
        return store;
    }

    private static void storageFailed() {
        storageError = "日志保存失败，请检查手机存储空间后重试";
        long now = SystemClock.elapsedRealtime();
        if (lastErrorLoggedAt == 0 || now - lastErrorLoggedAt > 15000) {
            lastErrorLoggedAt = now;
            Log.w(DownloadTrafficAudit.TAG, "audit_storage_failed"); // Do not feed failure back into this sink.
        }
    }

    private static void drain() {
        ArrayDeque<Entry> batch;
        long lost;
        synchronized (pending) {
            batch = new ArrayDeque<>(pending); pending.clear();
            lost = dropped; dropped = 0; scheduled = false;
        }
        if (batch.isEmpty() && lost == 0) return;
        SimpleDateFormat format = new SimpleDateFormat("yyyy-MM-dd HH:mm:ss.SSS", Locale.US);
        try {
            DownloadAuditFileStore output = store();
            for (Entry entry : batch) output.append(format.format(new Date(entry.wallTime)) + " " + entry.level
                    + " TgDownloadAudit " + entry.message + " elapsedMs=" + entry.elapsed + " pid=" + Process.myPid() + " thread=" + entry.thread);
            // This timestamp is when the gap was reported, not when the missing events occurred.
            if (lost > 0) output.append(format.format(new Date()) + " W TgDownloadAudit recorder_gap maxLostRecords=" + lost);
            storageError = null;
        } catch (Exception ignored) {
            synchronized (pending) { dropped += batch.size() + lost; }
            storageFailed();
        }
    }

    public static void getSummary(Callback<DownloadAuditFileStore.Summary> callback) {
        QueueHolder.queue.postRunnable(() -> {
            drain();
            try {
                DownloadAuditFileStore.Summary result = store().summary();
                String error = storageError;
                AndroidUtilities.runOnUIThread(() -> callback.complete(result, error));
            } catch (Exception ignored) {
                storageFailed();
                String error = storageError;
                AndroidUtilities.runOnUIThread(() -> callback.complete(null, error));
            }
        });
    }

    public static void clear(Callback<Boolean> callback) {
        QueueHolder.queue.postRunnable(() -> {
            drain();
            try {
                store().clear(); storageError = null;
                AndroidUtilities.runOnUIThread(() -> callback.complete(true, null));
            } catch (Exception ignored) {
                storageFailed();
                String error = storageError;
                AndroidUtilities.runOnUIThread(() -> callback.complete(false, error));
            }
        });
    }

    public static void export(Callback<File> callback) {
        QueueHolder.queue.postRunnable(() -> {
            drain();
            try {
                // Recording errors must not block sharing older records and device context.
                String recordingWarning = storageError;
                long lostRecords;
                synchronized (pending) { lostRecords = dropped; }
                File folder = new File(ApplicationLoader.applicationContext.getFilesDir(), "cache/download_audit_exports");
                if (!folder.isDirectory() && !folder.mkdirs()) throw new IOException("Cannot create export directory");
                File[] old = folder.listFiles((dir, name) -> name.startsWith("tg-download-audit-") && name.endsWith(".txt"));
                if (old != null) {
                    Arrays.sort(old, (a, b) -> Long.compare(b.lastModified(), a.lastModified()));
                    for (int i = 4; i < old.length; i++) if (!old[i].delete()) throw new IOException("Cannot rotate exports");
                }
                String stamp = new SimpleDateFormat("yyyyMMdd-HHmmss", Locale.US).format(new Date());
                File file = new File(folder, "tg-download-audit-" + stamp + "-" + UUID.randomUUID().toString().substring(0, 8) + ".txt");
                String header = "TgDownloadAudit diagnostic snapshot\nExported: "
                        + new SimpleDateFormat("yyyy-MM-dd HH:mm:ss Z", Locale.US).format(new Date())
                        + "\nApp: " + ApplicationLoader.getApplicationId() + " " + BuildVars.BUILD_VERSION_STRING
                        + "\nDevice: " + Build.MANUFACTURER + " " + Build.MODEL + " Android " + Build.VERSION.RELEASE + " SDK " + Build.VERSION.SDK_INT
                        + "\nProcess: " + Process.myPid() + "\nRetention: newest 4 x 512 KiB; anomaly warnings are rate-limited."
                        + "\nShare scope: ALL retained records and context, not only the latest 5 preview warnings; older records may have rolled out."
                        + "\nNative dispatch means transport handoff, not physical transmission/server acknowledgement. dispatchCount is not a TCP retry count."
                        + "\nContains download diagnostics only; a warning is an observation, not a confirmed cause."
                        + "\nRecording warning: " + (recordingWarning == null ? "none" : recordingWarning)
                        + "\nPending records potentially lost (upper bound): " + lostRecords;
                store().export(file, header);
                AndroidUtilities.runOnUIThread(() -> callback.complete(file, null));
            } catch (Exception error) {
                Log.w(DownloadTrafficAudit.TAG, "audit_export_failed cause=" + error.getClass().getSimpleName());
                String message = "导出失败（" + error.getClass().getSimpleName() + "），请检查手机存储空间后重试";
                AndroidUtilities.runOnUIThread(() -> callback.complete(null, message));
            }
        });
    }
}
