package org.telegram.custom.download;

import android.content.SharedPreferences;
import android.os.SystemClock;

import org.telegram.custom.TgUtilsKt;
import org.telegram.messenger.FileLoadOperation;
import org.telegram.messenger.FileLoader;
import org.telegram.messenger.Utilities;

import java.util.Locale;

/** Automatic video download A/B testing. Mutable sampling state belongs to stageQueue. */
public final class DownloadBenchmark {
    private static final String AUTO = "download_profile_auto";
    private static final String SELECTED = "download_profile_selected";
    private static final String PREFIX = "download_bench_";
    private static final DownloadSpeedMeter liveSpeed = new DownloadSpeedMeter();
    private static Session session;
    private static volatile String testingProfileText;
    private static volatile String status;
    private static final Runnable tick = DownloadBenchmark::tick;

    private static final class Session {
        final Object owner;
        final int account;
        final String fileName;
        long waitingSince = SystemClock.elapsedRealtime();
        FileLoadOperation operation;
        DownloadBenchmarkRound round;
        String context;

        Session(Object owner, int account, String fileName) {
            this.owner = owner;
            this.account = account;
            this.fileName = fileName;
        }
    }

    private DownloadBenchmark() {}

    private static SharedPreferences prefs() { return TgUtilsKt.getSp(); }
    public static boolean isAutoEnabled() { return prefs().getBoolean(AUTO, true); }
    public static DownloadProfile getSelectedProfile() {
        return DownloadProfile.fromId(prefs().getInt(SELECTED, DownloadProfile.AGGRESSIVE.ordinal()));
    }
    public static String getStatusText() {
        if (!TgUtilsKt.getDownloadBoostEnabled()) return "优化已关闭；视频独占仍生效";
        String text = status;
        return text != null ? text : isAutoEnabled() ? "打开未缓存视频开始轮测" : "已保存当前方案，可手动切换";
    }

    public static String getCurrentProfileText() {
        String testing = testingProfileText;
        return "方案：" + (testing != null ? testing : getSelectedProfile().description()
                + " · " + getProfileResultText(lastResultsContext(), getSelectedProfile()))
                + (TgUtilsKt.getDownloadBoostEnabled() ? "" : "（未启用）") + " ▾";
    }

    /** A manual choice always wins over a finished or still-running benchmark. */
    public static void selectProfile(DownloadProfile profile) {
        Utilities.stageQueue.postRunnable(() -> {
            prefs().edit().putBoolean(AUTO, false).putInt(SELECTED, profile.ordinal()).apply();
            stop(null);
            status = "已手动选择：" + profile.title;
            if (!TgUtilsKt.getDownloadBoostEnabled()) TgUtilsKt.setDownloadBoost(true);
            else FileLoader.onDownloadSettingsChanged();
        });
    }

    public static String getRealtimeSpeedText() {
        return "下载数据：" + speed(liveSpeed.bytesPerSecond(SystemClock.elapsedRealtime()), 1000) + "（3 秒均速）"
                + "\n" + DownloadTrafficAudit.getAppSpeedText();
    }

    public static void setAutoEnabled(boolean enabled) {
        prefs().edit().putBoolean(AUTO, enabled).apply();
        if (enabled) {
            if (!TgUtilsKt.getDownloadBoostEnabled()) TgUtilsKt.setDownloadBoost(true);
            FileLoader.restartVideoDownloadBenchmark();
        } else {
            Utilities.stageQueue.postRunnable(() -> stop("自动轮测已关闭，使用固定方案。"));
        }
    }

    public static void onSettingsChanged() {
        Utilities.stageQueue.postRunnable(() -> {
            if (!TgUtilsKt.getDownloadBoostEnabled()) {
                stop(null);
                status = null;
            } else if (!isAutoEnabled() && session != null) {
                // Preserve a completed round's winning result on settings refresh.
                stop("使用已保存的当前方案。");
            }
        });
    }

    public static void onPlaybackStarted(Object owner, int account, String fileName) {
        Utilities.stageQueue.postRunnable(() -> {
            liveSpeed.reset();
            stop(null);
            if (!isAutoEnabled() || !TgUtilsKt.getDownloadBoostEnabled()) {
                status = "自动轮测未开启；视频独占下载仍然生效。";
                return;
            }
            if (fileName == null) {
                status = "本地视频没有网络下载，不计入测速。";
                return;
            }
            if (!FileLoader.isCurrentVideoDownload(account, fileName)) return;
            session = new Session(owner, account, fileName);
            status = "等待当前视频的网络下载；已缓存内容不计入测速。";
            Utilities.stageQueue.postRunnable(tick, 500);
        });
    }

    public static void onPlaybackStopped(Object owner) {
        Utilities.stageQueue.postRunnable(() -> {
            liveSpeed.reset();
            if (session != null && session.owner == owner) stop("播放已退出；未完成的采样不参与排名。");
        });
    }

    /** Called before filling the operation's network request window, on stageQueue. */
    public static void onOperationReady(FileLoadOperation operation) {
        Session s = session;
        if (s == null || operation.currentAccount != s.account || !s.fileName.equals(operation.getFileName())) return;
        if (!isAutoEnabled() || !TgUtilsKt.getDownloadBoostEnabled()) return;
        if (!FileLoader.isDownloadAllowed(s.account, s.fileName)) return;
        String context = operation.getDownloadBenchmarkContext();
        if (operation.isPlaybackBuffering() || operation.isPlaybackPrefetchLimited()) {
            s.operation = operation;
            s.context = context;
            onPlaybackSeek(operation);
            return;
        }
        if (s.operation == operation && context.equals(s.context) && s.round != null) return;
        if (s.operation != null && s.operation != operation) s.operation.finishDownloadProfile();
        s.operation = operation;
        s.context = context;
        int first = prefs().getInt(PREFIX + "next_" + context, 0);
        s.round = new DownloadBenchmarkRound(first, SystemClock.elapsedRealtime());
        if (!operation.applyDownloadProfile(s.round.getProfile())) {
            stop("当前视频不支持安全切换下载参数，未计入测速。请换一个较大的普通视频。" );
            return;
        }
        prefs().edit().putString(PREFIX + "context", context).apply();
        updateStatus(s);
    }

    public static int getRequestGeneration(FileLoadOperation operation) {
        Session s = session;
        return s != null && s.operation == operation && s.round != null ? s.round.getGeneration() : 0;
    }

    /** Seeking changes the download workload; never rank a partial seek sample. */
    public static void onPlaybackSeek(FileLoadOperation operation) {
        Session s = session;
        if (s != null && s.operation == operation) {
            s.round = null;
            if (testingProfileText != null) {
                testingProfileText = testingProfileText.replace("（轮测中）", "（播放优先，轮测暂缓）");
            }
            status = "优先缓存当前播放位置，自动轮测暂缓；播放与下载窗口恢复后继续测试。";
        }
    }

    public static void onNetworkBytes(FileLoadOperation operation, int generation, long sentAt, long bytes) {
        // Observe actual network payload even with optimization/automatic testing off.
        if (FileLoader.isDownloadAllowed(operation.currentAccount, operation.getFileName())) {
            liveSpeed.recordBytes(SystemClock.elapsedRealtime(), bytes);
        }
        Session s = session;
        if (s != null && s.operation == operation && s.round != null
                && s.context.equals(operation.getDownloadBenchmarkContext())) {
            s.round.recordBytes(generation, sentAt, SystemClock.elapsedRealtime(), bytes);
        }
    }

    /** HTTP bytes are observed while reading, independently of native benchmark samples. */
    public static void onHttpNetworkBytes(long bytes) {
        liveSpeed.recordBytes(SystemClock.elapsedRealtime(), bytes);
    }

    public static void onNetworkError(FileLoadOperation operation, int generation) {
        Session s = session;
        if (s != null && s.operation == operation && s.round != null) s.round.recordError(generation);
    }

    public static void onDownloadEnded(FileLoadOperation operation) {
        Utilities.stageQueue.postRunnable(() -> {
            Session s = session;
            if (s != null && s.operation == operation) {
                stop("本视频下载结束；采样不足不参与排名，换未缓存视频可继续轮测。" );
            }
        });
    }

    private static void tick() {
        Session s = session;
        if (s == null) return;
        if (!isAutoEnabled() || !TgUtilsKt.getDownloadBoostEnabled()) {
            stop("自动轮测已停止；视频独占下载仍然生效。");
            return;
        }
        if (!FileLoader.isCurrentVideoDownload(s.account, s.fileName)) {
            stop("播放已切换，未完成的采样不参与排名。");
            return;
        }
        long now = SystemClock.elapsedRealtime();
        if (!FileLoader.isDownloadAllowed(s.account, s.fileName)) {
            s.round = null;
            s.waitingSince = now;
            status = "优先加载当前屏幕封面，视频下载和轮测暂缓；封面完成后自动恢复。";
            Utilities.stageQueue.postRunnable(tick, 500);
            return;
        }
        if (s.operation == null) {
            if (now - s.waitingSince >= 8000) {
                stop("视频已缓存或没有网络下载，未计入测速。请点击尚未下载的大视频。" );
                return;
            }
        } else if (s.operation.isPlaybackBuffering() || s.operation.isPlaybackPrefetchLimited()) {
            onPlaybackSeek(s.operation);
        } else if (s.round == null || !s.context.equals(s.operation.getDownloadBenchmarkContext())) {
            onOperationReady(s.operation);
            if (session == s && s.round != null) s.operation.continueDownloadAfterProfileChange();
        } else if (s.round.isPhaseComplete(now)) {
            DownloadBenchmarkRound.Result result = s.round.finishPhase(now);
            boolean cycleComplete = saveResult(s.context, result);
            if (!cycleComplete && s.round.nextPhase(now)) {
                if (!s.operation.applyDownloadProfile(s.round.getProfile())) {
                    stop("下载状态已变化，轮测暂停；已完成的结果已保留。" );
                    return;
                }
                s.operation.continueDownloadAfterProfileChange();
            } else {
                stop(finishCycle(s.context));
                return;
            }
        }
        if (session == s) {
            if (s.operation != null && s.round != null) updateStatus(s);
            Utilities.stageQueue.postRunnable(tick, 500);
        }
    }

    private static void updateStatus(Session s) {
        long elapsed = Math.max(0, SystemClock.elapsedRealtime() - s.round.getStartedAt());
        String phase = elapsed < DownloadBenchmarkRound.WARMUP_MS ? "预热" : "测速";
        long remaining = Math.max(0, (DownloadBenchmarkRound.WARMUP_MS + DownloadBenchmarkRound.SAMPLE_MS - elapsed + 999) / 1000);
        int completed = Integer.bitCount(prefs().getInt(PREFIX + "cycle_" + s.context, 0));
        long measuredMs = Math.min(DownloadBenchmarkRound.SAMPLE_MS, elapsed - DownloadBenchmarkRound.WARMUP_MS);
        testingProfileText = s.round.getProfile().title + " · " + s.operation.getDownloadBenchmarkParameters() + "（轮测中）";
        status = "轮测 " + (completed + 1) + "/" + DownloadProfile.values().length + " · " + phase + " " + remaining + " 秒"
                + (measuredMs > 0 ? " · 均速 " + speed(s.round.getMeasuredBytes(), measuredMs) : "");
    }

    private static void stop(String message) {
        Session old = session;
        session = null;
        testingProfileText = null;
        Utilities.stageQueue.cancelRunnable(tick);
        long now = SystemClock.elapsedRealtime();
        if (old != null && old.round != null && old.round.isPhaseComplete(now)
                && old.context.equals(old.operation.getDownloadBenchmarkContext())) {
            boolean complete = saveResult(old.context, old.round.finishPhase(now));
            if (complete && isAutoEnabled() && TgUtilsKt.getDownloadBoostEnabled()) message = finishCycle(old.context);
        }
        if (old != null && old.operation != null) {
            old.operation.finishDownloadProfile();
        }
        if (message != null) status = message;
    }

    private static String key(String context, DownloadProfile profile) {
        return PREFIX + context + "_" + profile.ordinal() + "_";
    }

    private static boolean saveResult(String context, DownloadBenchmarkRound.Result result) {
        String key = key(context, result.profile);
        SharedPreferences p = prefs();
        int mask = p.getInt(PREFIX + "cycle_" + context, 0) | (1 << result.profile.ordinal());
        boolean complete = mask == (1 << DownloadProfile.values().length) - 1;
        SharedPreferences.Editor editor = p.edit().putInt(PREFIX + "next_" + context,
                (result.profile.ordinal() + 1) % DownloadProfile.values().length)
                .putInt(PREFIX + "cycle_" + context, complete ? 0 : mask)
                .putString(PREFIX + "last_context", context)
                .putLong(key + "last_bytes", result.bytes)
                .putLong(key + "last_ms", result.valid ? DownloadBenchmarkRound.SAMPLE_MS : 0);
        if (result.valid) {
            editor.putLong(key + "bytes", p.getLong(key + "bytes", 0) + result.bytes)
                    .putLong(key + "ms", p.getLong(key + "ms", 0) + DownloadBenchmarkRound.SAMPLE_MS)
                    .putInt(key + "count", p.getInt(key + "count", 0) + 1);
        } else {
            editor.putInt(key + "invalid", p.getInt(key + "invalid", 0) + 1);
        }
        editor.apply();
        return complete;
    }

    private static String finishCycle(String context) {
        DownloadProfile best = bestForContext(context);
        if (best == null) return "本轮没有足够的有效数据，请换一个较大的未缓存视频重测。";
        prefs().edit().putInt(SELECTED, best.ordinal()).putBoolean(AUTO, false).apply();
        // Also refresh already-running downloads, not just the sampled operation.
        FileLoader.onDownloadSettingsChanged();
        return "轮测完成，已应用最佳：" + best.title + "；仍可手动选档";
    }

    private static String lastResultsContext() {
        // Display the persisted last measurement even before network/account initialization.
        String context = prefs().getString(PREFIX + "last_context", prefs().getString(PREFIX + "context", ""));
        return context == null ? "" : context;
    }

    private static long sampleMillis(String context, DownloadProfile profile) {
        String key = key(context, profile);
        return prefs().getLong(key + "last_ms", prefs().getLong(key + "ms", 0));
    }

    private static long sampleBytes(String context, DownloadProfile profile) {
        String key = key(context, profile);
        return prefs().getLong(key + "last_bytes", prefs().getLong(key + "bytes", 0));
    }

    private static String getProfileResultText(String context, DownloadProfile profile) {
        if (context.isEmpty()) return "未测";
        long ms = sampleMillis(context, profile);
        boolean last = prefs().contains(key(context, profile) + "last_ms");
        if (ms <= 0) return last ? "上次无效" : "未测";
        return (last ? "上次 " : "历史均速 ") + speed(sampleBytes(context, profile), ms);
    }

    private static DownloadProfile bestForContext(String context) {
        if (context.isEmpty()) return null;
        DownloadProfile best = null;
        double speed = -1;
        for (DownloadProfile profile : DownloadProfile.values()) {
            long ms = sampleMillis(context, profile);
            if (ms <= 0) continue;
            double candidate = sampleBytes(context, profile) * 1000.0 / ms;
            if (candidate > speed) { best = profile; speed = candidate; }
        }
        return best;
    }

    private static String speed(long bytes, long ms) {
        double perSecond = bytes * 1000.0 / Math.max(1, ms);
        return perSecond >= 1024 * 1024 ? String.format(Locale.US, "%.2f MB/s", perSecond / (1024 * 1024)) :
                String.format(Locale.US, "%.0f KB/s", perSecond / 1024);
    }

    public static String getResultsSummaryText() {
        String context = lastResultsContext();
        DownloadProfile best = bestForContext(context);
        if (best == null) return "最佳：暂无有效记录";
        String key = key(context, best);
        return (prefs().contains(key + "last_ms") ? "上次最佳：" : "历史最佳：") + best.title
                + " · " + speed(sampleBytes(context, best), sampleMillis(context, best));
    }

    public static String[] getProfileChoices() {
        String context = lastResultsContext();
        DownloadProfile best = bestForContext(context);
        DownloadProfile[] profiles = DownloadProfile.values();
        String[] choices = new String[profiles.length];
        for (int i = 0; i < profiles.length; i++) {
            choices[i] = profiles[i].description() + " · " + getProfileResultText(context, profiles[i])
                    + (profiles[i] == best ? " ★" : "");
        }
        return choices;
    }

    public static void clearResults() {
        Utilities.stageQueue.postRunnable(() -> {
            prefs().edit().putBoolean(AUTO, false).apply();
            stop("测速记录已清空，当前方案保留");
            SharedPreferences.Editor editor = prefs().edit();
            for (String key : prefs().getAll().keySet()) {
                if (key.startsWith(PREFIX)) editor.remove(key);
            }
            editor.apply();
        });
    }
}
