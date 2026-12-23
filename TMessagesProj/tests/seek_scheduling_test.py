"""Exercise real setStream/seek scheduling with stage/network service doubles.

Run locally with Python + JDK. Not executed by Codex when compilation is disabled.
"""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def method(source, signature):
    start = source.index(signature)
    brace = source.index("{", start)
    depth = 1
    end = brace + 1
    while depth:
        depth += (source[end] == "{") - (source[end] == "}")
        end += 1
    return source[start:end]


FIXTURE = """
package org.telegram.messenger;
import android.os.SystemClock;
import java.util.ArrayList;
class DispatchQueue {
    final ArrayList<Runnable> tasks = new ArrayList<>();
    final ArrayList<Scheduled> delayed = new ArrayList<>();
    static class Scheduled { final Runnable runnable; final long at; Scheduled(Runnable r,long at){runnable=r;this.at=at;} }
    void postRunnable(Runnable r) { tasks.add(r); }
    void postRunnable(Runnable r,long delay) { delayed.add(new Scheduled(r,SystemClock.elapsedRealtime()+delay)); }
    void cancelRunnable(Runnable r) { tasks.removeIf(job->job==r);delayed.removeIf(job->job.runnable==r); }
    void drain() { while (!tasks.isEmpty()) tasks.remove(0).run(); }
    void runDue() { while(true){Scheduled next=null;for(Scheduled job:delayed)if(job.at<=SystemClock.elapsedRealtime()){next=job;break;}if(next==null)return;delayed.remove(next);next.runnable.run();drain();} }
}
class Utilities { static final DispatchQueue stageQueue = new DispatchQueue(); }
class FileLog { static void e(String s) {} static void d(String s) {} }
class BuildVars { static final boolean LOGS_ENABLED = false; }
interface FileLoadOperationStream { void newDataAvailable(); }
class FileStreamLoadOperation implements FileLoadOperationStream {
    int generation = 1, wakeups;
    int getOpenGeneration() { return generation; }
    public void newDataAvailable() { wakeups++; }
}
class DownloadTrafficAudit {
    static void event(String kind, int account, String file, String detail) {}
    static void onRequestsCleared(int count) {}
    static void anomaly(String code,int account,String file,String detail) {}
}
class ConnectionsManager {
    static final int ConnectionTypeDownload = 2, ConnectionTypeDownload2 = 65538;
    static final ConnectionsManager instance = new ConnectionsManager();
    static ConnectionsManager getInstance(int account) { return instance; }
    void cancelRequest(int token, boolean notify) {}
}
class DownloadBenchmark {
    static void onPlaybackSeek(FileLoadOperation op) {}
}
class FileLoader {
    static boolean videoActive = true, allowed = true, retained;
    static boolean isDownloadAllowed(int account, String file) { return allowed; }
    static boolean isVideoPlaybackActive() { return videoActive; }
    static boolean isCurrentVideoDownload(int account, String file) { return videoActive; }
    static boolean isRetainedDownloadTarget(int account, String file) { return retained; }
    static boolean buffering;
    static boolean isVideoPlaybackBuffering(int account, String file) { return buffering; }
    static boolean isVideoPlaybackInitialProbe(int account, String file) { return false; }
}
class FileLoadOperation {
    static final int stateIdle = 0, stateDownloading = 1;
    int state = stateDownloading, currentDownloadChunkSize = 1024 * 1024, currentAccount, currentMaxDownloadRequests = 4;
    int playbackSeekSerial, confirmedPlaybackSeekSerial, appliedPlaybackSeekSerial, streamPlaybackSeekSerial, reconciledPlaybackSeekSerial;
    long auditSeekStartedAt, auditPrefetchRestoreAt; int auditSeekReadSerial;
    boolean cancelledByUser, isPreloadVideoOperation;
    final RapidSeekPrefetch seekPrefetch=new RapidSeekPrefetch();
    VideoConnectionTuner connectionTuner;
    final Runnable playbackPrefetchRestore=this::restorePlaybackPrefetch;
    int limit(){return getPlaybackRequestLimit();}
    long budget(){return getPlaybackPrefetchRemainingBytes();}
    boolean paused, started = true, requestingReference, reuploadingCdn;
    long downloadedBytes, playbackRetriedOffset = -1, totalBytesCount = 100 * 1024 * 1024L;
    int lastConnection = -1;
    FileLoadOperationStream stream, playbackStream, playbackReadStream;
    int playbackReadGeneration = -1, playbackReadSeekSerial = -1;
    boolean readPending() { return isPlaybackReadPending(); }
    int playbackStreamGeneration = -1, streamOpenGeneration = -1;
    long streamOffset, streamStartOffset, streamPriorityStartOffset, playbackStreamOffset = -1, playbackUrgentOffset = -1;
    boolean streamPriority;
    ArrayList<FileLoadOperationStream> streamListeners;
    Object notLoadedBytesRanges = new Object(), notRequestedBytesRanges = new Object();
    long returnedStart = -1, returnedEnd = -1;
    void removePart(Object ranges, long start, long end) { returnedStart = start; returnedEnd = end; }
    ArrayList<RequestInfo> requestInfos = new ArrayList<>(), delayedRequestInfos = new ArrayList<>();
    RequestInfo priorityRequestInfo, playbackBackup;
    Object downloadProfileOverride;
    void cancelPlaybackBackup(){playbackBackup=null;}
    void startPlaybackBackup(long offset, RequestInfo info, int connection, long age){throw new AssertionError("unexpected direct backup");}
    int clears, dispatches;
    FileLoadOperationStream queueStartStream;
    long queueStartOffset;
    boolean start(FileLoadOperationStream source, long offset, boolean priority, int generation, int seekSerial) {
        queueStartStream = source; queueStartOffset = offset; return true;
    }
    boolean missing = true;
    static class RequestInfo {
        Object directResult;
        long offset, benchmarkSentAt, playbackBytesAtSend;
        int chunkSize, requestToken, connectionType, playbackSeekSerial;
        boolean cancelled, cancelling;
        Response response, responseWeb, responseCdn;
        RequestInfo(long offset, int size) { this.offset = offset; chunkSize = size; }
    }
    static class Response { boolean disableFree, freed; void freeResources(){freed=true;} }
    String getFileName() { return "video.mp4"; }
    String getDownloadAuditState() { return "fixture"; }
    String getRequestTimingAudit(RequestInfo info,long now) { return "timing=fixture"; }
    long getDownloadedLengthFromOffsetInternal(Object ranges, long offset, long length) { return missing ? 0 : length; }
    void clearOperation(RequestInfo info, boolean preloadChanged, boolean acceptLateChunks) {
        if (acceptLateChunks) throw new AssertionError("seek must reject stale chunks");
        clears++;
        requestInfos.clear(); delayedRequestInfos.clear();
    }
    void startDownloadRequest(int type) { dispatches++; lastConnection = type; }
    %METHODS%
}
%PREFETCH_POLICY%
public class SeekRegression {
    static void check(boolean v, String message) { if (!v) throw new AssertionError(message); }
    public static void main(String[] args) {
        FileLoadOperation operation = new FileLoadOperation();
        FileStreamLoadOperation stream = new FileStreamLoadOperation();
        long target = 50 * 1024 * 1024L + 12345;
        FileLoadOperation.RequestInfo useful = new FileLoadOperation.RequestInfo(target / 4096 * 4096, 128 * 1024);
        operation.requestInfos.add(useful);
        operation.setStream(stream, false, target, new FileLoadOperation.PlaybackReadDemand(stream, operation));
        Utilities.stageQueue.drain();
        check(operation.streamStartOffset == target / 4096 * 4096, "player demand must update download cursor immediately");
        check(operation.clears == 0 && operation.requestInfos.contains(useful), "initial binding must preserve a useful in-flight chunk");

        operation.setStream(() -> {}, true, 1024);
        Utilities.stageQueue.drain();
        operation.start();
        check(operation.queueStartStream == stream && operation.queueStartOffset == target,
                "thumbnail demands must not replace the stored playback position during exclusivity");

        stream.generation++; // ExoPlayer closes/reopens while demuxing the same video
        operation.removeStreamListener(stream);
        stream.generation++;
        operation.setStream(stream, false, target + 1024, new FileLoadOperation.PlaybackReadDemand(stream, operation));
        Utilities.stageQueue.drain();
        check(operation.clears == 0 && operation.requestInfos.contains(useful),
                "internal close/reopen must not cancel an already requested chunk");

        operation.missing = false;
        stream.generation++;
        operation.removeStreamListener(stream);
        Utilities.stageQueue.drain();
        check(operation.requestInfos.contains(useful), "transient data-source close must retain current-video requests");
        stream.generation++;
        operation.setStream(stream, false, 0, new FileLoadOperation.PlaybackReadDemand(stream, operation));
        Utilities.stageQueue.drain();
        check(operation.clears == 0 && operation.requestInfos.contains(useful), "opening cached headers must not discard the active data window");

        operation.missing = true;
        operation.requestInfos.clear();
        for (int i = 0; i < 4; i++) operation.requestInfos.add(new FileLoadOperation.RequestInfo(i * 128 * 1024L, 128 * 1024));
        FileLoadOperation.RequestInfo near = operation.requestInfos.get(3);
        FileLoadOperation.RequestInfo far = operation.requestInfos.get(0);
        operation.setStream(stream, false, target, new FileLoadOperation.PlaybackReadDemand(stream, operation));
        Utilities.stageQueue.drain();
        check(operation.clears == 0 && operation.requestInfos.size() == 3 && operation.requestInfos.contains(near)
                && far.cancelled && !operation.requestInfos.contains(far), "uncached track switch must reclaim only one farthest slot");
        check(operation.returnedStart == 0 && operation.returnedEnd == 128 * 1024,
                "evicted chunk must return to missing request ranges");

        int wakesBeforeSeek = stream.wakeups;
        operation.onPlaybackSeek().run(); // actual user seek, including a target already cached
        operation.missing = false;
        stream.generation++;
        operation.setStream(stream, false, 0, new FileLoadOperation.PlaybackReadDemand(stream, operation));
        Utilities.stageQueue.drain();
        check(operation.clears == 1 && operation.requestInfos.isEmpty() && operation.streamStartOffset == 0,
                "a confirmed cached read cancels requests outside its next missing window");
        check(stream.wakeups > wakesBeforeSeek, "seek invalidation must wake readers to submit the latest confirmed cursor");

        operation.missing = true;
        operation.requestInfos.add(new FileLoadOperation.RequestInfo(0, 128 * 1024));
        for (int i = 1; i <= 3; i++) {
            operation.onPlaybackSeek().run();
            stream.generation++;
            operation.setStream(stream, false, i * 10 * 1024 * 1024L, new FileLoadOperation.PlaybackReadDemand(stream, operation));
        }
        int beforeDispatch = operation.dispatches;
        Utilities.stageQueue.drain();
        check(operation.streamStartOffset == 30 * 1024 * 1024L && operation.clears == 2,
                "queued consecutive user seeks must only apply the final location");
        check(operation.dispatches == beforeDispatch + 1, "superseded seeks must not dispatch requests");

        FileLoadOperation.PlaybackReadDemand oldDemand = new FileLoadOperation.PlaybackReadDemand(stream, operation);
        operation.onPlaybackSeek().run();
        operation.setStream(stream, false, 7 * 1024 * 1024L, oldDemand);
        operation.setStream(stream, false, target, new FileLoadOperation.PlaybackReadDemand(stream, operation));
        Utilities.stageQueue.drain();
        check(operation.streamStartOffset == target / 4096 * 4096, "read queued before a user seek must retain its old serial");

        operation.requestInfos.add(new FileLoadOperation.RequestInfo(0, 128 * 1024));
        operation.setStream(stream, false, 1024, new FileLoadOperation.PlaybackReadDemand(stream, operation)); // already queued when a newer user seek arrives
        operation.onPlaybackSeek().run();
        operation.setStream(stream, false, target, new FileLoadOperation.PlaybackReadDemand(stream, operation)); // same open: seek was satisfied from player buffer
        Utilities.stageQueue.drain();
        check(operation.streamStartOffset == target / 4096 * 4096 && operation.clears == 3,
                "a queued demand from before the user seek must not override it");
        check(operation.playbackStreamGeneration == stream.generation, "buffered seek must allow the existing data source to resume reading");

        operation.notLoadedBytesRanges = null;
        operation.requestInfos.add(useful);
        operation.onPlaybackSeek().run();
        operation.setStream(stream, false, target, new FileLoadOperation.PlaybackReadDemand(stream, operation));
        Utilities.stageQueue.drain();
        check(operation.clears == 3 && operation.requestInfos.contains(useful), "sequential/encrypted downloads cannot be rewound as random-access streams");
        long cursor = operation.streamStartOffset;
        operation.setStream(stream, false, 1024, new FileLoadOperation.PlaybackReadDemand(stream, operation));
        stream.generation++;
        Utilities.stageQueue.drain();
        check(operation.streamStartOffset == cursor, "a queued demand from an old open must not override the latest seek");
        operation.start();
        check(operation.queueStartStream == null && operation.queueStartOffset == 0,
                "queue restart must not bless an old offset with a reopened reader's generation");

        operation.notLoadedBytesRanges = new Object();
        stream.generation++;
        operation.setStream(stream, false, target, new FileLoadOperation.PlaybackReadDemand(stream, operation));
        Utilities.stageQueue.drain();
        stream.generation++;
        operation.removeStreamListener(stream);
        stream.generation++;
        operation.setStream(stream, false, 40 * 1024 * 1024L, new FileLoadOperation.PlaybackReadDemand(stream, operation));
        Utilities.stageQueue.tasks.remove(1).run(); // newer binding wins even if cleanup runs later
        Utilities.stageQueue.drain();
        check(operation.playbackStream == stream && operation.streamStartOffset == 40 * 1024 * 1024L,
                "late cleanup must not detach the new open generation");

        stream.generation++;
        FileLoader.videoActive = false;
        beforeDispatch = operation.dispatches;
        operation.removeStreamListener(stream);
        Utilities.stageQueue.drain();
        check(operation.playbackStream == null && operation.streamStartOffset == 0
                && operation.dispatches == beforeDispatch + 1, "leaving playback must resume normal gap filling");
        System.out.println("Seek scheduling regression checks passed");
    }
}
"""


PREFETCH_POLICY=(ROOT/"src/main/java/org/telegram/custom/download/RapidSeekPrefetch.java").read_text(encoding="utf-8").replace("package org.telegram.custom.download;", "").replace("public final class RapidSeekPrefetch", "final class RapidSeekPrefetch",1)
TUNER=(ROOT/"src/main/java/org/telegram/custom/download/VideoConnectionTuner.java").read_text(encoding="utf-8").replace("package org.telegram.custom.download;", "").replace("public final class VideoConnectionTuner", "final class VideoConnectionTuner",1)
PROFILE=(ROOT/"src/main/java/org/telegram/custom/download/DownloadProfile.java").read_text(encoding="utf-8").replace("package org.telegram.custom.download;", "").replace("public enum DownloadProfile","enum DownloadProfile",1)
PREFETCH_POLICY += "\n" + TUNER + "\n" + PROFILE
FIXTURE=FIXTURE.replace("%PREFETCH_POLICY%",PREFETCH_POLICY)

class SeekSchedulingTest(unittest.TestCase):
    def test_stream_seek_preempts_stale_requests_and_keeps_useful_chunks(self):
        source = (ROOT / "src/main/java/org/telegram/messenger/FileLoadOperation.java").read_text(encoding="utf-8")
        methods = "\n".join(method(source, signature) for signature in (
            "static final class PlaybackReadDemand", "public void setStream(",
            "public void setStream(FileLoadOperationStream stream, boolean streamPriority, long streamOffset, PlaybackReadDemand demand)",
            "private void notifyStreamListeners()", "private boolean isPlaybackReadPending()", "private void updatePlaybackStreamOffset(", "private int recoverSlowPlaybackRequest(",
            "public synchronized Runnable onPlaybackSeek()", "private synchronized void onPlaybackSeekApplied(", "private void applyPlaybackSeek(", "private void reconcilePlaybackSeekRequests(", "private boolean isPlaybackSeekRequestUseful(",
            "private void schedulePlaybackPrefetchRestore()", "private void restorePlaybackPrefetch()",
            "public boolean isPlaybackPrefetchLimited()", "private long getPlaybackPipelineBytes()", "private long getPlaybackPrefetchRemainingBytes()", "private int getPlaybackRequestLimit()", "private void makePlaybackRequestSlot(", "protected void removeStreamListener(", "public boolean start()"))
        with tempfile.TemporaryDirectory(prefix="tg-seek-test-") as directory:
            folder = Path(directory)
            java_file = folder / "SeekRegression.java"
            java_file.write_text(FIXTURE.replace("%METHODS%", methods), encoding="utf-8")
            clock = folder / "android/os/SystemClock.java"
            clock.parent.mkdir(parents=True)
            clock.write_text("package android.os; public class SystemClock { public static long elapsedRealtime(){return 1000;} }", encoding="utf-8")
            compiled = subprocess.run(["javac", "-encoding", "UTF-8", "-d", str(folder), str(clock), str(java_file)], capture_output=True, text=True)
            self.assertEqual(compiled.returncode, 0, compiled.stderr)
            result = subprocess.run(["java", "-cp", str(folder), "org.telegram.messenger.SeekRegression"], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
