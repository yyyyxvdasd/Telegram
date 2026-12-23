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

    // Logical request slots and independent tgnet download connections are different limits.
    public static final int MAX_VIDEO_CONNECTIONS = 8;

    public static int videoConnections(int requests) {
        return requests >= 24 ? MAX_VIDEO_CONNECTIONS : requests >= 16 ? 4 : 2;
    }

    /** Avoid starting an unaligned seek with a chain of 4, 8, 16 KiB requests.
     * Only move back if the whole aligned chunk belongs to the same unrequested gap. */
    public static long alignedReadStart(long offset, long start, long end, int preferred, long budget) {
        int size = Math.min(preferred, 128 * 1024);
        while (size > 4096) {
            long aligned = offset / size * size;
            if (aligned >= start && end - aligned >= size && budget >= size) return aligned;
            size /= 2;
        }
        return offset;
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
