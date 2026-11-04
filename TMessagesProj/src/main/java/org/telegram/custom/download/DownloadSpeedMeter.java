package org.telegram.custom.download;

import java.util.ArrayDeque;

/** Rolling network-payload speed, independent of optimization and benchmark settings. */
public final class DownloadSpeedMeter {
    private static final long WINDOW_MS = 3000;

    private static final class Sample {
        final long time;
        final long bytes;

        Sample(long time, long bytes) {
            this.time = time;
            this.bytes = bytes;
        }
    }

    private final ArrayDeque<Sample> samples = new ArrayDeque<>();
    private long bytes;

    public synchronized void recordBytes(long now, long count) {
        expire(now);
        if (count <= 0) return;
        samples.addLast(new Sample(now, count));
        bytes += count;
    }

    public synchronized long bytesPerSecond(long now) {
        expire(now);
        return bytes * 1000 / WINDOW_MS;
    }

    public synchronized void reset() {
        samples.clear();
        bytes = 0;
    }

    private void expire(long now) {
        while (!samples.isEmpty() && samples.peekFirst().time <= now - WINDOW_MS) {
            bytes -= samples.removeFirst().bytes;
        }
    }
}
