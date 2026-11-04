package org.telegram.custom.download;

public enum DownloadProfile {
    STABLE("稳健", 128, 4),
    BALANCED("均衡", 256, 8),
    FAST("高速", 512, 16),
    AGGRESSIVE("激进", 1024, 32),
    // Append rather than reorder: ordinal ids are already stored on devices.
    SMALL_PARALLEL("小片并行", 128, 8),
    BALANCED_PARALLEL("均衡并行", 256, 16),
    FAST_PARALLEL("高速并行", 512, 24),
    LARGE_BALANCED("大片均衡", 1024, 16);

    public final String title;
    public final int chunkKb;
    public final int requests;

    DownloadProfile(String title, int chunkKb, int requests) {
        this.title = title;
        this.chunkKb = chunkKb;
        this.requests = requests;
    }

    public String description() {
        return title + " · " + chunkKb + " KB × " + requests;
    }

    public static DownloadProfile fromId(int id) {
        DownloadProfile[] profiles = values();
        return profiles[Math.max(0, Math.min(profiles.length - 1, id))];
    }

    /** Keep requests aligned and inside a missing range after a profile change. */
    public static int requestChunkSize(long offset, int preferred, long available) {
        int size = preferred;
        while (size > 4096 && (offset % size != 0 || size > available)) {
            size /= 2;
        }
        return size;
    }
}
