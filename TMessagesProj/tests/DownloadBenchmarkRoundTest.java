package org.telegram.custom.download;

/** Standalone regression checks. Build/run locally; no Android runtime needed. */
public class DownloadBenchmarkRoundTest {
    private static void check(boolean value, String message) {
        if (!value) throw new AssertionError(message);
    }

    public static void main(String[] args) {
        DownloadBenchmarkRound pipeline = new DownloadBenchmarkRound(3, 0);
        pipeline.recordBytes(pipeline.getGeneration(), 0, 3000, 1024 * 1024L);
        check(pipeline.getMeasuredBytes() == 1024 * 1024L,
                "requests queued during warmup still contribute when data arrives during the sample");
        DownloadBenchmarkRound late = new DownloadBenchmarkRound(2, 0);
        late.recordBytes(late.getGeneration(), 5000, 6500, 100 * 1024 * 1024L);
        check(!late.finishPhase(6500).valid, "responses after the shortened window cannot inflate a profile score");
        DownloadBenchmarkRound round = new DownloadBenchmarkRound(2, 0);
        int generation = round.getGeneration();
        round.recordBytes(generation, 0, 1000, 100 * 1024 * 1024L);
        check(round.getMeasuredBytes() == 0, "warmup traffic cannot make a profile win");
        round.recordBytes(generation - 1, 3000, 4000, 100 * 1024 * 1024L);
        check(round.getMeasuredBytes() == 0, "late responses from another profile must be ignored");
        round.recordBytes(generation, 3000, 4000, 8 * 1024 * 1024L);
        check(!round.isPhaseComplete(5999), "each profile receives its full measurement window");
        DownloadBenchmarkRound.Result result = round.finishPhase(6000);
        check(result.valid && result.profile == DownloadProfile.FAST, "rotation can resume at a less-tested profile");
        check(result.bytesPerSecond() == 2 * 1024 * 1024, "speed uses the entire 4-second window, including stalls");
        check(!round.isPhaseComplete(6000), "a completed phase cannot be recorded twice");
        check(round.nextPhase(6000) && round.getProfile() == DownloadProfile.AGGRESSIVE, "profiles rotate automatically");
        round.recordBytes(round.getGeneration(), 9000, 10000, 1024);
        check(!round.finishPhase(12000).valid, "tiny/cache-only samples cannot participate in ranking");
        check(round.nextPhase(12000), "continue after an insufficient sample");
        round.recordBytes(round.getGeneration(), 15000, 16000, 8 * 1024 * 1024L);
        round.recordError(round.getGeneration());
        check(!round.finishPhase(18000).valid, "a failed or downgraded profile cannot win");
        check(round.nextPhase(18000), "rotation continues after an invalid profile");
        round.recordBytes(round.getGeneration(), 21000, 22000, 16 * 1024 * 1024L);
        check(round.finishPhase(24000).valid, "the next valid sample is accepted");
        check(round.nextPhase(24000), "fine-grained profiles follow the original four profiles");
        for (int i = 0; i < 4; i++) {
            long start = 24000 + i * 6000L;
            round.recordBytes(round.getGeneration(), start + 3000, start + 4000, 8 * 1024 * 1024L);
            check(round.finishPhase(start + 6000).valid, "fine-grained profile receives a full sample");
            check(round.nextPhase(start + 6000) == (i < 3), "rotation stops after all eight profiles");
        }
        check(DownloadProfile.fromId(3) == DownloadProfile.AGGRESSIVE,
                "existing saved profile ids must keep their old meaning");
        check(DownloadProfile.values().length == 8, "all eight chunk/concurrency combinations participate");

        check(DownloadProfile.requestChunkSize(128 * 1024, 256 * 1024, 1024 * 1024) == 128 * 1024,
                "a larger profile must respect an older smaller-chunk offset");
        check(DownloadProfile.requestChunkSize(0, 1024 * 1024, 128 * 1024) == 128 * 1024,
                "requests cannot overlap already downloaded ranges");
        check(DownloadProfile.requestChunkSize(1024 * 1024, 1024 * 1024, 1024 * 1024) == 1024 * 1024,
                "aligned ranges use the full selected chunk size");
        System.out.println("Download benchmark regression checks passed");
    }
}
