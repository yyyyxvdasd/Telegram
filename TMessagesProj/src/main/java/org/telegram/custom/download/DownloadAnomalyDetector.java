package org.telegram.custom.download;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/** Time-driven observations only; never retries or changes download scheduling. */
public final class DownloadAnomalyDetector {
    public static final class Snapshot {
        public boolean video, running, allowed, paused, buffering, missing, readPending,
                referenceRefreshing, noOperation;
        public int epoch, requests;
        public long bytes, offset, oldestRequestAgeMs;
    }

    public static final class Signal {
        public final String code;
        public final boolean recovered;
        public final long durationMs;
        Signal(String code, boolean recovered, long durationMs) {
            this.code = code;
            this.recovered = recovered;
            this.durationMs = durationMs;
        }
    }

    private static final long COOLDOWN_MS = 15000;
    private static final long MAX_SAMPLE_GAP_MS = 7000;
    private static final class Condition {
        long since = -1, lastLogged = -1;
        boolean reported;
    }
    private final Map<String, Condition> conditions = new HashMap<>();
    private int epoch = Integer.MIN_VALUE;
    private long offset = -1, bytes = -1, lastProgressAt, lastSampleAt = -1;
    private boolean hadRequests;

    public List<Signal> sample(long now, Snapshot snapshot) {
        ArrayList<Signal> signals = new ArrayList<>();
        if (epoch != snapshot.epoch || (lastSampleAt >= 0 && (now < lastSampleAt || now - lastSampleAt > MAX_SAMPLE_GAP_MS))) {
            for (Condition condition : conditions.values()) { condition.since = -1; condition.reported = false; }
            epoch = snapshot.epoch;
            offset = snapshot.offset;
            bytes = snapshot.bytes;
            lastProgressAt = now;
            hadRequests = false;
        }
        lastSampleAt = now;
        if (offset != snapshot.offset) {
            recover("target_wait", now, signals);
            recover("no_requests", now, signals);
            offset = snapshot.offset;
        }
        boolean canRun = snapshot.running && snapshot.allowed && !snapshot.paused;
        if (bytes != snapshot.bytes || !canRun || snapshot.referenceRefreshing || snapshot.requests == 0 || !hadRequests) {
            bytes = snapshot.bytes;
            lastProgressAt = now;
        }
        hadRequests = canRun && !snapshot.referenceRefreshing && snapshot.requests > 0;
        boolean player = snapshot.video && snapshot.buffering && snapshot.allowed && !snapshot.paused;
        boolean target = player && !snapshot.noOperation && !snapshot.readPending && !snapshot.referenceRefreshing && snapshot.missing;
        observe("request_slow", canRun && !snapshot.referenceRefreshing && snapshot.requests > 0 && snapshot.oldestRequestAgeMs >= 3000,
                now, 3000, snapshot.oldestRequestAgeMs, signals);
        observe("download_stalled", canRun && !snapshot.referenceRefreshing && snapshot.requests > 0 && now - lastProgressAt >= 5000,
                now, 5000, now - lastProgressAt, signals);
        observe("target_wait", target, now, 3000, -1, signals);
        observe("no_requests", target && snapshot.running && snapshot.requests == 0, now, 2000, -1, signals);
        observe("read_gate_wait", player && !snapshot.noOperation && snapshot.readPending, now, 3000, -1, signals);
        observe("buffering_long", player, now, 5000, -1, signals);
        observe("reference_wait", canRun && snapshot.referenceRefreshing, now, 3000, -1, signals);
        observe("disallowed_inflight", !snapshot.allowed && snapshot.requests > 0, now, 2000, -1, signals);
        observe("buffering_without_operation", player && snapshot.noOperation, now, 5000, -1, signals);
        return signals;
    }

    private void observe(String code, boolean active, long now, long threshold, long measuredAge, List<Signal> signals) {
        if (!active) { recover(code, now, signals); return; }
        Condition condition = conditions.get(code);
        if (condition == null) { condition = new Condition(); conditions.put(code, condition); }
        if (condition.since < 0) condition.since = now;
        long age = measuredAge >= 0 ? measuredAge : now - condition.since;
        if (age >= threshold && (condition.lastLogged < 0 || now - condition.lastLogged >= COOLDOWN_MS)) {
            condition.lastLogged = now;
            condition.reported = true;
            signals.add(new Signal(code, false, age));
        }
    }

    private void recover(String code, long now, List<Signal> signals) {
        Condition condition = conditions.get(code);
        if (condition == null) return;
        if (condition.reported) signals.add(new Signal(code, true, Math.max(0, now - condition.since)));
        condition.since = -1;
        condition.reported = false;
    }

    public static boolean isDiscardBurst(long discardedBytes, long payloadBytes) {
        return discardedBytes >= 2 * 1024 * 1024 && payloadBytes > 0
                && discardedBytes / (double) payloadBytes >= 0.25;
    }
}
