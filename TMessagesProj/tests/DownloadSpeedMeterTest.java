package org.telegram.custom.download;

/** Run locally with a JDK; not run when compilation is disabled. */
public class DownloadSpeedMeterTest {
    private static void check(boolean value, String message) {
        if (!value) throw new AssertionError(message);
    }

    public static void main(String[] args) {
        DownloadSpeedMeter meter = new DownloadSpeedMeter();
        check(meter.bytesPerSecond(0) == 0, "no network data means zero speed");
        meter.recordBytes(1000, 3 * 1024 * 1024L);
        check(meter.bytesPerSecond(1000) == 1024 * 1024L,
                "a burst is averaged over the full three-second window");
        meter.recordBytes(2000, 3 * 1024 * 1024L);
        check(meter.bytesPerSecond(3000) == 2 * 1024 * 1024L,
                "network responses in the window contribute together");
        check(meter.bytesPerSecond(4000) == 1024 * 1024L,
                "old responses expire even without more traffic");
        check(meter.bytesPerSecond(5000) == 0, "a stalled or finished download settles to zero");
        meter.recordBytes(6000, -1);
        check(meter.bytesPerSecond(6000) == 0, "invalid byte counts cannot change the meter");
        meter.recordBytes(7000, 3 * 1024 * 1024L);
        meter.reset();
        check(meter.bytesPerSecond(7000) == 0, "changing videos must discard the previous video's speed");
        System.out.println("Download speed meter regression checks passed");
    }
}
