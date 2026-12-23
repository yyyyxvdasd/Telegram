package org.telegram.custom.download;

/** A connected TCP stream may deliver only partial frames. Promote it on complete chunks. */
public final class VideoRoutePolicy {
    public static final int PROBE_BYTES = 128 * 1024;
    private long sampleStart = -1, sampleBytes, lastPayload = -1;
    private boolean fast;

    public void onPayload(long now, long bytes) {
        if (bytes <= 0) return;
        if (sampleStart < 0 || now < sampleStart || now - sampleStart > 1200) {
            if (sampleBytes < 1024 * 1024 || now - lastPayload > 1500) fast = false;
            sampleStart = now;
            sampleBytes = 0;
        }
        lastPayload = now;
        sampleBytes += bytes;
        if (sampleBytes >= 1024 * 1024) fast = true;
    }

    public int limit(long now) {
        if (lastPayload < 0 || now - lastPayload > 1500) return 1;
        return fast ? Integer.MAX_VALUE : 3;
    }

    public static boolean useDirect(int limit, int pending, boolean blockingRead) {
        return pending < limit && (limit > 1 || !blockingRead);
    }

    public boolean stalled(long now, long oldestPending) {
        if (oldestPending < 0) return false;
        return now - Math.max(oldestPending, lastPayload) >= (fast ? 3500 : 9000);
    }
}
