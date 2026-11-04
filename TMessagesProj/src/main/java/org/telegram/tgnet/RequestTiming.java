package org.telegram.tgnet;

/** Client observations only. A native dispatch is transport handoff, not a server acknowledgement. */
public final class RequestTiming {
    private final long createdAt;
    private volatile long firstDispatchAt = -1, lastDispatchAt = -1, responseAt = -1, queuedAt = -1,
            callbackAt = -1, processingAt = -1, processedAt = -1, decodeFailedAt = -1,
            activeProcessingAt = -1, deferredAt = -1;
    private volatile long activeProcessingMs, deferredMs;
    private volatile String lastDeferredReason = "none";
    private volatile int dispatchCount, responseNetworkType = -1;

    public RequestTiming(long now) { createdAt = now; }
    public void dispatched(long now) {
        if (firstDispatchAt < 0) firstDispatchAt = now;
        lastDispatchAt = now;
        dispatchCount++;
    }
    public void responseReceived(long now, int networkType) { responseNetworkType = networkType; responseAt = now; }
    public void stageQueued(long now) { queuedAt = now; }
    public void callbackStarted(long now) { callbackAt = now; }
    public void decodingFailed(long now) { decodeFailedAt = now; }
    public void processingStarted(long now) {
        if (processingAt < 0) processingAt = now;
        if (deferredAt >= 0) { deferredMs += Math.max(0, now - deferredAt); deferredAt = -1; }
        activeProcessingAt = now;
    }
    public void processingDeferred(long now, String reason) {
        if (activeProcessingAt >= 0) { activeProcessingMs += Math.max(0, now - activeProcessingAt); activeProcessingAt = -1; }
        if (deferredAt < 0) deferredAt = now;
        lastDeferredReason = reason;
    }
    public void processingFinished(long now) {
        if (activeProcessingAt >= 0) { activeProcessingMs += Math.max(0, now - activeProcessingAt); activeProcessingAt = -1; }
        processedAt = now;
    }

    public long processingDuration(long now) {
        return processingAt < 0 ? -1 : activeProcessingMs + (activeProcessingAt < 0 ? 0 : Math.max(0, now - activeProcessingAt));
    }

    private static long duration(long start, long finish, long now) {
        return start < 0 ? -1 : Math.max(0, (finish >= 0 ? finish : now) - start);
    }

    public String describe(long now) {
        long first = firstDispatchAt, last = lastDispatchAt, response = responseAt, queued = queuedAt,
                callback = callbackAt, processing = processingAt, processed = processedAt, failed = decodeFailedAt, deferred = deferredAt;
        String phase = processed >= 0 ? "processed" : deferred >= 0 ? "deferred" : processing >= 0 ? "processing"
                : callback >= 0 ? "callback" : queued >= 0 ? "stage_queue" : failed >= 0 ? "decode_failed"
                : response >= 0 ? "response_decode" : first >= 0 ? "await_response" : "dispatch_unobserved";
        return "phase=" + phase + " dispatchCount=" + dispatchCount
                + " nativeQueueMs=" + (first < 0 ? -1 : duration(createdAt, first, now))
                + " unobservedDispatchMs=" + (first >= 0 ? -1 : duration(createdAt, response, now))
                + " dispatchToResponseMs=" + duration(first, response, now)
                + " lastDispatchToResponseMs=" + duration(last, response, now)
                + " decodeMs=" + duration(response, queued >= 0 ? queued : failed, now)
                + " stageQueueMs=" + duration(queued, callback, now)
                + " callbackToProcessMs=" + duration(callback, processing, now)
                + " processingMs=" + processingDuration(now)
                + " deferredMs=" + (deferredMs + (deferred < 0 ? 0 : Math.max(0, now - deferred)))
                + " lastDeferredReason=" + lastDeferredReason
                + " processingTotalMs=" + duration(processing, processed, now)
                + " responseNetworkType=" + responseNetworkType;
    }
}
