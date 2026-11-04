package org.telegram.custom.download;

/** A temporary byte budget for repeated seeks; callers supply monotonic time. */
public final class RapidSeekPrefetch {
    private static final long REPEATED_SEEK_INTERVAL_MS = 3000;
    private static final long QUIET_INTERVAL_MS = 500;
    private static final int WINDOW_BYTES = 2 * 1024 * 1024;
    private long lastSeekAt = -1;
    private long limitedUntil;

    public synchronized void onSeek(long now) {
        if (lastSeekAt >= 0 && now >= lastSeekAt && now - lastSeekAt < REPEATED_SEEK_INTERVAL_MS) {
            limitedUntil = now + QUIET_INTERVAL_MS;
        } else {
            limitedUntil = 0;
        }
        lastSeekAt = now;
    }

    public synchronized long getByteBudget(long now) {
        return now < limitedUntil ? WINDOW_BYTES : Long.MAX_VALUE;
    }

    public synchronized long remainingMillis(long now) {
        return Math.max(0, limitedUntil - now);
    }

    public synchronized void reset() {
        lastSeekAt = -1;
        limitedUntil = 0;
    }
}
