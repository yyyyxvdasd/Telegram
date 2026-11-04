package org.telegram.custom.download;

/** Clock-independent sampling state; driven on Telegram's stage queue. */
public final class DownloadBenchmarkRound {
    public static final long WARMUP_MS = 2000;
    public static final long SAMPLE_MS = 4000;
    public static final long MIN_SAMPLE_BYTES = 256 * 1024;

    public static final class Result {
        public final DownloadProfile profile;
        public final long bytes;
        public final int errors;
        public final boolean valid;

        private Result(DownloadProfile profile, long bytes, int errors) {
            this.profile = profile;
            this.bytes = bytes;
            this.errors = errors;
            valid = bytes >= MIN_SAMPLE_BYTES && errors == 0;
        }

        public long bytesPerSecond() {
            return bytes * 1000 / SAMPLE_MS;
        }
    }

    private int index;
    private int completed;
    private int generation = 1;
    private long startedAt;
    private long bytes;
    private int errors;
    private boolean finished;

    public DownloadBenchmarkRound(int firstProfile, long now) {
        index = DownloadProfile.fromId(firstProfile).ordinal();
        startedAt = now;
    }

    public DownloadProfile getProfile() { return DownloadProfile.fromId(index); }
    public int getGeneration() { return generation; }
    public int getCompletedCount() { return completed; }
    public long getMeasuredBytes() { return bytes; }
    public long getStartedAt() { return startedAt; }

    public void recordBytes(int requestGeneration, long sentAt, long receivedAt, long count) {
        if (!finished && requestGeneration == generation && count > 0 && sentAt >= startedAt
                && receivedAt >= Math.max(sentAt, startedAt + WARMUP_MS)
                && receivedAt <= startedAt + WARMUP_MS + SAMPLE_MS) {
            bytes += count;
        }
    }

    public void recordError(int requestGeneration) {
        if (!finished && requestGeneration == generation) errors++;
    }

    public boolean isPhaseComplete(long now) {
        return !finished && now >= startedAt + WARMUP_MS + SAMPLE_MS;
    }

    public Result finishPhase(long now) {
        if (!isPhaseComplete(now)) throw new IllegalStateException("Measurement window is incomplete");
        completed++;
        finished = true;
        return new Result(getProfile(), bytes, errors);
    }

    public boolean nextPhase(long now) {
        if (completed >= DownloadProfile.values().length) return false;
        index = (index + 1) % DownloadProfile.values().length;
        generation++;
        startedAt = now;
        bytes = 0;
        errors = 0;
        finished = false;
        return true;
    }
}
