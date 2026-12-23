package org.telegram.custom.download;

/**
 * Compare connection counts on the same file using committed bytes only.
 * Runs on stageQueue. Changing the count only routes future requests.
 */
public final class VideoConnectionTuner {
    private static final long MIB = 1024L * 1024;
    private static final long WARMUP_MS = 2000;
    private static final long SAMPLE_MS = 5000;
    private static final long IDLE_MS = 10000;
    private int connections = 2, bestConnections = 2;
    private long bestRate, lastRate;
    private long lastPayload = -1, windowOpened = -1, sampleStart = -1;
    private long warmupBytes, sampleBytes;
    private boolean finished;

    public int connections() {
        return connections;
    }

    public long minimumWindow() {
        // Give each configuration at least the 16 x 512 KiB bulk window.
        // Leave slow links and the first read to the ordinary prefetch policy.
        if (windowOpened < 0 || (finished && bestRate < MIB)) return 0;
        return 8 * MIB;
    }

    public void interrupt() {
        lastPayload = windowOpened = sampleStart = -1;
        warmupBytes = sampleBytes = 0;
    }

    public long lastRate() {
        return lastRate;
    }

    public boolean finished() {
        return finished;
    }

    /** True when a complete measurement is available for the audit log. */
    public boolean onPayload(long now, long sentAt, long bytes) {
        if (bytes <= 0 || sentAt > now) return false;
        if (lastPayload >= 0 && (now < lastPayload || now - lastPayload > IDLE_MS)) interrupt();
        lastPayload = now;
        if (windowOpened < 0) {
            warmupBytes += bytes;
            if (warmupBytes >= MIB) windowOpened = now;
            return false;
        }
        // Replies still draining from the preceding count must not win the next trial.
        if (finished || sentAt < windowOpened) return false;
        if (sampleStart < 0) {
            if (now - windowOpened >= WARMUP_MS) sampleStart = now;
            return false;
        }
        sampleBytes += bytes;
        long elapsed = now - sampleStart;
        if (elapsed < SAMPLE_MS) return false;
        lastRate = sampleBytes * 1000 / elapsed;
        // Prefer fewer sockets when small differences are just sample jitter.
        if (lastRate > bestRate + bestRate / 20) {
            bestRate = lastRate;
            bestConnections = connections;
        }
        if (connections < DownloadProfile.MAX_VIDEO_CONNECTIONS) {
            connections *= 2;
            windowOpened = now;
            sampleStart = -1;
            sampleBytes = 0;
        } else {
            connections = bestConnections;
            finished = true;
        }
        return true;
    }
}
