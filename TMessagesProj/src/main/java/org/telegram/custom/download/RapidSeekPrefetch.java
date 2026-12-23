package org.telegram.custom.download;

/** Bound speculative video traffic by useful throughput. Callers supply monotonic time. */
public final class RapidSeekPrefetch {
    private static final long REPEATED_SEEK_INTERVAL_MS = 3000;
    private static final long QUIET_INTERVAL_MS = 500;
    private static final int WINDOW_BYTES = 2 * 1024 * 1024;
    private static final long SAMPLE_MS = 800;
    private static final long PIPELINE_MS = 1250;
    private static final long STEP_BYTES = 256 * 1024;
    private static final long CRUISE_BYTES = 4 * 1024 * 1024;
    private static final long PROBE_AFTER_MS = 3000;
    private long pipelineBytes = WINDOW_BYTES;
    private long sampleStart = -1, sampleBytes, probeAt;
    private long lastSeekAt = -1;
    private long limitedUntil;

    public synchronized void onSeek(long now) {
        resetPipeline();
        if (lastSeekAt >= 0 && now >= lastSeekAt && now - lastSeekAt < REPEATED_SEEK_INTERVAL_MS) {
            limitedUntil = now + QUIET_INTERVAL_MS;
        } else {
            limitedUntil = 0;
        }
        lastSeekAt = now;
    }

    /** Count only committed network data, never late cancelled replies or local preload reads. */
    public synchronized void onPayload(long now, long bytes) {
        if (bytes <= 0) return;
        if (sampleStart < 0 || now < sampleStart || now - sampleStart > 3000) {
            resetPipeline();
            sampleStart = now;
            probeAt = now + PROBE_AFTER_MS;
            return;
        }
        sampleBytes += bytes;
        long elapsed = now - sampleStart;
        if (elapsed < SAMPLE_MS) {
            // Enough useful data for one 512 KiB request per connection on the fast profile.
            if (sampleBytes >= 1024 * 1024) pipelineBytes = Math.max(pipelineBytes, CRUISE_BYTES);
            return;
        }
        long target = sampleBytes * PIPELINE_MS / elapsed;
        target = (target + STEP_BYTES - 1) / STEP_BYTES * STEP_BYTES;
        if (target >= WINDOW_BYTES) {
            target = Math.max(target, CRUISE_BYTES);
            // A window estimated only from its own throughput can stay too small on
            // a high-latency link. Try one larger sample after uninterrupted playback.
            if (now >= probeAt && pipelineBytes >= CRUISE_BYTES) {
                target = Math.max(target, 2 * CRUISE_BYTES);
                probeAt = Long.MAX_VALUE;
            }
        }
        pipelineBytes = Math.max(WINDOW_BYTES, Math.min(pipelineBytes * 2, target));
        sampleStart = now;
        sampleBytes = 0;
    }

    public synchronized long getPipelineBytes() {
        return pipelineBytes;
    }

    private void resetPipeline() {
        pipelineBytes = WINDOW_BYTES;
        sampleStart = -1;
        sampleBytes = 0;
    }

    public synchronized long getByteBudget(long now) {
        return now < limitedUntil ? WINDOW_BYTES : Long.MAX_VALUE;
    }

    public synchronized long remainingMillis(long now) {
        return Math.max(0, limitedUntil - now);
    }

    public synchronized void reset() {
        resetPipeline();
        lastSeekAt = -1;
        limitedUntil = 0;
    }
}
