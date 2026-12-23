package org.telegram.custom.download;

import android.net.TrafficStats;
import android.os.Process;
import android.os.SystemClock;
import android.util.Log;

import org.telegram.messenger.FileLoader;
import org.telegram.messenger.UserConfig;
import org.telegram.messenger.Utilities;

import java.util.Locale;
import java.util.HashMap;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLongArray;

/** Low-rate Logcat diagnostics; byte counters do not run work on network threads. */
public final class DownloadTrafficAudit {
    public static final String TAG = "TgDownloadAudit";
    private static final long INTERVAL_MS = 3000;
    private static final long STARTUP_INTERVAL_MS = 1000, STARTUP_TRACE_MS = 10000;
    private static final int NATIVE_RX = 0, NATIVE_TX = 1, VIDEO = 2, COVER = 3, OTHER = 4,
            DISALLOWED = 5, LATE = 6, HTTP_COVER = 7, HTTP_OTHER = 8, HTTP_DISALLOWED = 9,
            SENT = 10, BLOCKED = 11, CLEARS = 12, CLEARED_REQUESTS = 13,
            VIDEO_SENT = 14, VIDEO_REQUESTED_BYTES = 15, URGENT_SENT = 16, BUFFERING_SENT = 17,
            VIDEO_RESPONSES = 18, VIDEO_RESPONSE_MS = 19, CHUNK_BUCKET_START = 20, COUNTER_COUNT = 29;
    private static final AtomicLongArray totals = new AtomicLongArray(COUNTER_COUNT);
    private static final AtomicLongArray accountRx = new AtomicLongArray(UserConfig.MAX_ACCOUNT_COUNT);
    private static final AtomicInteger dialogs = new AtomicInteger();
    private static final AtomicInteger cancelSequence = new AtomicInteger();
    private static final ConcurrentHashMap<String, Long> registrations = new ConcurrentHashMap<>();
    private static final long[] previous = new long[COUNTER_COUNT];
    private static final long[] previousAccountRx = new long[UserConfig.MAX_ACCOUNT_COUNT];
    private static volatile long watchUntil, lastCancelAt, playbackStartedAt;
    private static volatile String appSpeedText = "应用接收：采样中";
    private static boolean sampling;
    private static long lastSampleAt, uidRx, uidTx, deviceRx, deviceTx;
    private static final Runnable sample = DownloadTrafficAudit::sample;
    private static final HashMap<String, Long> anomalyWarnings = new HashMap<>();
    private static final AtomicInteger playbackSequence = new AtomicInteger();
    private static final DownloadAnomalyDetector missingOperationDetector = new DownloadAnomalyDetector();
    private static volatile int playbackAccount = -1;
    private static volatile String playbackFile;

    private DownloadTrafficAudit() {}

    private static void write(int priority, String message) {
        Log.println(priority, TAG, message);
        DownloadAuditRecorder.record(priority == Log.WARN ? 'W' : priority == Log.INFO ? 'I' : 'D', message);
    }

    public static boolean isWatching() {
        return dialogs.get() > 0 || FileLoader.isVideoPlaybackActive() || SystemClock.elapsedRealtime() < watchUntil;
    }

    public static void setDialogVisible(boolean visible) {
        if (visible) dialogs.incrementAndGet();
        else {
            int old;
            do { old = dialogs.get(); if (old == 0) break; } while (!dialogs.compareAndSet(old, old - 1));
        }
        if (visible) ensureSampling();
    }

    public static String getAppSpeedText() { return appSpeedText; }

    public static void onPlaybackChanged(int account, String file, boolean active) {
        long now = SystemClock.elapsedRealtime();
        if (active) playbackSequence.incrementAndGet();
        playbackAccount = account;
        playbackFile = file;
        playbackStartedAt = active ? now : 0;
        watchUntil = now + 15000;
        event(active ? "playback_start" : "playback_stop", account, file, "session=" + playbackSequence.get());
        ensureSampling();
    }

    public static int beginCancel() {
        int id = cancelSequence.incrementAndGet();
        lastCancelAt = SystemClock.elapsedRealtime();
        registrations.clear();
        watchUntil = lastCancelAt + 30000;
        event("cancel_begin", -1, null, "batch=" + id + " playback=" + FileLoader.isVideoPlaybackActive());
        ensureSampling();
        return id;
    }

    public static void event(String kind, int account, String file, String detail) {
        if (isWatching()) write(Log.DEBUG, kind + " account=" + account + " file=" + file + " " + detail);
    }

    /** Always record failures, including outside an open speed dialog; rate limit each key. */
    public static void anomaly(String code, int account, String file, String detail) {
        long now = SystemClock.elapsedRealtime();
        String key = code + ":" + account + ":" + file;
        synchronized (anomalyWarnings) {
            Long last = anomalyWarnings.get(key);
            if (last != null && now - last < 15000) return;
            if (anomalyWarnings.size() >= 512) anomalyWarnings.clear();
            anomalyWarnings.put(key, now);
        }
        write(Log.WARN, "anomaly code=" + code + " account=" + account + " file=" + file
                + " session=" + playbackSequence.get() + " " + detail);
    }

    public static void recovered(String code, int account, String file, String detail) {
        if (isWatching()) write(Log.INFO, "anomaly_recovered code=" + code + " account=" + account + " file=" + file
                + " session=" + playbackSequence.get() + " " + detail);
    }

    /** Telegram RPC error symbols only: never include arbitrary server text or URLs. */
    public static String safeErrorName(String text) {
        return text != null && text.length() <= 96 && text.matches("[A-Z][A-Z0-9_]*") ? text : "NON_SYMBOLIC_ERROR";
    }

    /** stageQueue; distinguishes a decoder/cache-only wait from an active transfer. */
    public static void onPlaybackOperationSnapshot(int account, String file, boolean buffering, boolean allowed, boolean hasOperation) {
        DownloadAnomalyDetector.Snapshot snapshot = new DownloadAnomalyDetector.Snapshot();
        snapshot.epoch = playbackSequence.get();
        snapshot.video = file != null && !hasOperation;
        snapshot.buffering = buffering;
        snapshot.allowed = allowed;
        snapshot.noOperation = !hasOperation;
        for (DownloadAnomalyDetector.Signal signal : missingOperationDetector.sample(SystemClock.elapsedRealtime(), snapshot)) {
            int reportAccount = file == null ? playbackAccount : account;
            String reportFile = file == null ? playbackFile : file;
            String detail = "scope=playback_without_transfer observedMs=" + signal.durationMs + " allowed=" + allowed
                    + " buffering=" + buffering + " hasOperation=" + hasOperation + " cachedState=unknown";
            if (signal.recovered) recovered(signal.code, reportAccount, reportFile, detail);
            else anomaly(signal.code, reportAccount, reportFile, detail);
        }
    }

    public static void onNativeBytes(int account, int bytes, boolean sent) {
        if (bytes <= 0) return;
        totals.addAndGet(sent ? NATIVE_TX : NATIVE_RX, bytes);
        if (!sent && account >= 0 && account < accountRx.length()) accountRx.addAndGet(account, bytes);
    }

    public static void onFileBytes(int account, String file, long bytes, boolean discarded, long sentAt) {
        if (bytes <= 0) return;
        int bucket = discarded ? LATE : !FileLoader.isDownloadAllowed(account, file) ? DISALLOWED
                : FileLoader.isCurrentVideoDownload(account, file) ? VIDEO
                : FileLoader.hasVisibleCoverDownloads() ? COVER : OTHER;
        totals.addAndGet(bucket, bytes);
        if (bucket == VIDEO) {
            totals.incrementAndGet(VIDEO_RESPONSES);
            totals.addAndGet(VIDEO_RESPONSE_MS, Math.max(0, SystemClock.elapsedRealtime() - sentAt));
        }
        if ((bucket == DISALLOWED || bucket == LATE) && isWatching()) {
            String key = "response:" + account + ":" + file;
            long now = SystemClock.elapsedRealtime();
            Long old = registrations.get(key);
            if (old == null || now - old >= INTERVAL_MS) {
                registrations.put(key, now);
                event("noncurrent_payload", account, file, "discarded=" + discarded + " bytes=" + bytes);
            }
        }
    }

    public static void onHttpBytes(long bytes, boolean cover, boolean allowed) {
        if (bytes <= 0) return;
        totals.addAndGet(!allowed ? HTTP_DISALLOWED : cover ? HTTP_COVER : HTTP_OTHER, bytes);
        if (allowed) DownloadBenchmark.onHttpNetworkBytes(bytes);
    }

    public static void onRequestSent(int account, String file, long offset, int size, boolean urgent, boolean buffering) {
        totals.incrementAndGet(SENT);
        if (FileLoader.isCurrentVideoDownload(account, file)) {
            totals.incrementAndGet(VIDEO_SENT);
            totals.addAndGet(VIDEO_REQUESTED_BYTES, size);
            if (urgent) totals.incrementAndGet(URGENT_SENT);
            if (buffering) totals.incrementAndGet(BUFFERING_SENT);
            int bucket = 0;
            int limit = 4096;
            while (size > limit && bucket < 8) { bucket++; limit *= 2; }
            totals.incrementAndGet(CHUNK_BUCKET_START + bucket);
        }
        if (isWatching() && !FileLoader.isDownloadAllowed(account, file)) {
            anomaly("request_not_allowed", account, file, "offset=" + offset + " bytes=" + size
                    + " playback=" + FileLoader.isVideoPlaybackActive() + " covers=" + FileLoader.hasVisibleCoverDownloads());
        }
    }

    public static void onRequestBlocked() { totals.incrementAndGet(BLOCKED); }

    public static void onRequestsCleared(int count) {
        if (count <= 0) return;
        totals.incrementAndGet(CLEARS);
        totals.addAndGet(CLEARED_REQUESTS, count);
    }

    public static boolean shouldLogOperation(String kind, int account, String file) {
        if (!isWatching()) return false;
        long now = SystemClock.elapsedRealtime();
        String key = kind + ":" + account + ":" + file;
        Long old = registrations.get(key);
        if (old != null && now - old < INTERVAL_MS) return false;
        registrations.put(key, now);
        return true;
    }

    public static void onRegistered(int account, String file, Object parent, String source) {
        if (!isWatching()) return;
        long now = SystemClock.elapsedRealtime();
        String key = account + ":" + file;
        Long old = registrations.get(key);
        if (old != null && now - old < INTERVAL_MS) return;
        registrations.put(key, now);
        if (registrations.size() > 512) registrations.clear();
        StringBuilder detail = new StringBuilder("source=").append(source)
                .append(" parent=").append(parent == null ? "null" : parent.getClass().getSimpleName())
                .append(" allowed=").append(FileLoader.isDownloadAllowed(account, file));
        if (lastCancelAt > 0 && now - lastCancelAt < 30000) {
            detail.append(" afterCancelMs=").append(now - lastCancelAt).append(" batch=").append(cancelSequence.get()).append(" caller=");
            int frames = 0;
            for (StackTraceElement frame : Thread.currentThread().getStackTrace()) {
                String name = frame.getClassName();
                if (!name.startsWith("org.telegram.") || name.equals(DownloadTrafficAudit.class.getName())
                        || name.equals(FileLoader.class.getName())) continue;
                if (frames++ > 0) detail.append(" <- ");
                detail.append(name.substring(name.lastIndexOf('.') + 1)).append('.').append(frame.getMethodName()).append(':').append(frame.getLineNumber());
                if (frames == 5) break;
            }
        }
        event("register", account, file, detail.toString());
    }

    private static long nextSampleDelay() {
        long startedAt = playbackStartedAt;
        return startedAt > 0 && SystemClock.elapsedRealtime() - startedAt < STARTUP_TRACE_MS
                ? STARTUP_INTERVAL_MS : INTERVAL_MS;
    }

    private static void ensureSampling() {
        Utilities.stageQueue.postRunnable(() -> {
            if (sampling) return;
            sampling = true;
            lastSampleAt = SystemClock.elapsedRealtime();
            uidRx = readTraffic(0); uidTx = readTraffic(1);
            deviceRx = readTraffic(2); deviceTx = readTraffic(3);
            for (int i = 0; i < previous.length; i++) previous[i] = totals.get(i);
            for (int i = 0; i < previousAccountRx.length; i++) previousAccountRx[i] = accountRx.get(i);
            appSpeedText = "应用接收：采样中";
            Utilities.stageQueue.postRunnable(sample, nextSampleDelay());
        });
    }

    private static long readTraffic(int type) {
        try {
            switch (type) {
                case 0: return TrafficStats.getUidRxBytes(Process.myUid());
                case 1: return TrafficStats.getUidTxBytes(Process.myUid());
                case 2: return TrafficStats.getTotalRxBytes();
                default: return TrafficStats.getTotalTxBytes();
            }
        } catch (Exception ignored) { return -1; }
    }

    private static long difference(long value, long old) {
        return value < 0 || old < 0 || value < old ? -1 : value - old;
    }

    private static String rate(long bytes, long ms) {
        if (bytes < 0) return "unsupported";
        return String.format(Locale.US, "%.2fMB/s", bytes * 1000.0 / Math.max(1, ms) / (1024 * 1024));
    }

    private static void sample() {
        if (!isWatching()) { sampling = false; return; }
        long now = SystemClock.elapsedRealtime(), elapsed = Math.max(1, now - lastSampleAt);
        long nextRx = readTraffic(0), nextTx = readTraffic(1), nextDeviceRx = readTraffic(2), nextDeviceTx = readTraffic(3);
        long appBytes = difference(nextRx, uidRx);
        long[] delta = new long[previous.length];
        for (int i = 0; i < delta.length; i++) { long value = totals.get(i); delta[i] = value - previous[i]; previous[i] = value; }
        appSpeedText = (appBytes < 0 ? "应用接收：系统不支持统计" : "应用接收：" + rate(appBytes, elapsed))
                + (delta[LATE] > 0 ? "\n已取消请求仍收到：" + rate(delta[LATE], elapsed) : "");
        StringBuilder accounts = new StringBuilder();
        for (int i = 0; i < previousAccountRx.length; i++) {
            long value = accountRx.get(i), bytes = value - previousAccountRx[i]; previousAccountRx[i] = value;
            if (bytes > 0) accounts.append(" a").append(i).append('=').append(rate(bytes, elapsed));
        }
        StringBuilder chunks = new StringBuilder();
        for (int i = 0; i < 9; i++) {
            if (i > 0) chunks.append(',');
            chunks.append(4 << i).append("KB:").append(delta[CHUNK_BUCKET_START + i]);
        }
        long responseMs = delta[VIDEO_RESPONSES] == 0 ? -1 : delta[VIDEO_RESPONSE_MS] / delta[VIDEO_RESPONSES];
        long startedAt = playbackStartedAt;
        write(Log.DEBUG, "speed windowMs=" + elapsed + " uidRx=" + rate(appBytes, elapsed) + " uidTx=" + rate(difference(nextTx, uidTx), elapsed)
                + " deviceRx=" + rate(difference(nextDeviceRx, deviceRx), elapsed) + " deviceTx=" + rate(difference(nextDeviceTx, deviceTx), elapsed)
                + " nativeRx=" + rate(delta[NATIVE_RX], elapsed) + " nativeTx=" + rate(delta[NATIVE_TX], elapsed)
                + " video=" + rate(delta[VIDEO], elapsed) + " cover=" + rate(delta[COVER], elapsed) + " other=" + rate(delta[OTHER], elapsed)
                + " disallowed=" + rate(delta[DISALLOWED], elapsed) + " discarded=" + rate(delta[LATE], elapsed)
                + " httpCover=" + rate(delta[HTTP_COVER], elapsed) + " httpOther=" + rate(delta[HTTP_OTHER], elapsed)
                + " httpDisallowed=" + rate(delta[HTTP_DISALLOWED], elapsed) + " sent=" + delta[SENT] + " blocked=" + delta[BLOCKED]
                + " clears=" + delta[CLEARS] + " clearedReq=" + delta[CLEARED_REQUESTS]
                + " playbackAgeMs=" + (startedAt > 0 ? now - startedAt : -1)
                + " videoSent=" + delta[VIDEO_SENT] + " requestedKB=" + delta[VIDEO_REQUESTED_BYTES] / 1024
                + " urgentSent=" + delta[URGENT_SENT] + " bufferingSent=" + delta[BUFFERING_SENT]
                + " actualChunks=" + chunks + " videoResponseAvgMs=" + responseMs
                + " playback=" + FileLoader.isVideoPlaybackActive() + " covers=" + FileLoader.hasVisibleCoverDownloads() + accounts);
        long payloadBytes = delta[VIDEO] + delta[COVER] + delta[OTHER] + delta[DISALLOWED] + delta[LATE]
                + delta[HTTP_COVER] + delta[HTTP_OTHER] + delta[HTTP_DISALLOWED];
        if (DownloadAnomalyDetector.isDiscardBurst(delta[LATE], payloadBytes)) {
            anomaly("discard_burst", -1, null, "scope=app_sample windowMs=" + elapsed
                    + " discardedBytes=" + delta[LATE] + " payloadBytes=" + payloadBytes
                    + " discardedPct=" + Math.round(delta[LATE] * 100.0 / payloadBytes)
                    + " clearedReq=" + delta[CLEARED_REQUESTS] + " playback=" + FileLoader.isVideoPlaybackActive()
                    + " currentAccount=" + playbackAccount + " currentFile=" + playbackFile);
        }
        uidRx = nextRx; uidTx = nextTx; deviceRx = nextDeviceRx; deviceTx = nextDeviceTx; lastSampleAt = now;
        FileLoader.logDownloadAuditSnapshot();
        Utilities.stageQueue.postRunnable(sample, nextSampleDelay());
    }
}
