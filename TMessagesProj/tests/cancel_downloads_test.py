"""Standalone cancellation regression harness. Requires a local JDK; not run by Codex."""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def method(source, signature):
    start = source.index(signature)
    end = source.index("{", start) + 1
    depth = 1
    while depth:
        depth += (source[end] == "{") - (source[end] == "}")
        end += 1
    return source[start:end]


FIXTURE = """
package org.telegram.messenger;
import java.util.*;
import java.util.concurrent.ConcurrentHashMap;
class DownloadTrafficAudit {
    static void event(String kind, int account, String file, String detail) {}
}
class FileLoadOperation {
    final String file; boolean finished, cancelled;
    ArrayList<Object> requestInfos;
    %AUDIT_COUNT_METHOD%
    final FileLoaderPriorityQueue queue;
    FileLoadOperation(String file, FileLoaderPriorityQueue q) { this.file = file; queue = q; }
    FileLoaderPriorityQueue getQueue() { return queue; }
    boolean isActivelyDownloading() { return !finished && !cancelled; }
    boolean cancelByUser() { if (finished || cancelled) return false; cancelled = true; return true; }
}
class FileLoaderPriorityQueue {
    final ArrayList<FileLoadOperation> allOperations = new ArrayList<>();
    void remove(FileLoadOperation op) { allOperations.remove(op); }
}
class FileLoader {
    static boolean videoActive; static int playbackAccount; static String playbackFile;
    static boolean isVideoPlaybackActive() { return videoActive; }
    static boolean isDownloadAllowed(int account, String file) {
        return !videoActive || account == playbackAccount && Objects.equals(file, playbackFile);
    }
    static boolean isCurrentVideoDownload(int account, String file) {
        return videoActive && account == playbackAccount && Objects.equals(file, playbackFile);
    }
    static class Queue { void cancelRunnable(Runnable r) {} }
    static final Queue fileLoaderQueue = new Queue();
    static class LoadOperationUIObject { Runnable loadInternalRunnable; }
    final int currentAccount;
    FileLoader(int account) { currentAccount = account; }
    final ConcurrentHashMap<String, LoadOperationUIObject> loadOperationPathsUI = new ConcurrentHashMap<>();
    final ConcurrentHashMap<String, FileLoadOperation> loadOperationPaths = new ConcurrentHashMap<>();
    HashSet<String> cancelDownloads(String preserve) { return cancelRegisteredDownloads(preserve); }
    %METHOD%
}
public class CancelRegression {
    static void check(boolean value, String message) { if (!value) throw new AssertionError(message); }
    static FileLoadOperation add(FileLoader loader, String name, boolean finished) {
        FileLoaderPriorityQueue q = new FileLoaderPriorityQueue();
        FileLoadOperation op = new FileLoadOperation(name, q); op.finished = finished;
        q.allOperations.add(op); loader.loadOperationPaths.put(name, op);
        loader.loadOperationPathsUI.put(name, new FileLoader.LoadOperationUIObject());
        return op;
    }
    public static void main(String[] args) {
        FileLoadOperation notStarted = new FileLoadOperation("queued diagnostic", new FileLoaderPriorityQueue());
        check(notStarted.getInFlightRequestCount() == 0, "sampling a never-started queued task cannot crash");
        notStarted.requestInfos = new ArrayList<>();
        notStarted.requestInfos.add(new Object());
        check(notStarted.getInFlightRequestCount() == 1, "audit reports a started task request window");
        FileLoader loader = new FileLoader(0);
        FileLoadOperation active = add(loader, "one", false);
        add(loader, "done", true);
        loader.loadOperationPathsUI.put("stale", new FileLoader.LoadOperationUIObject());
        FileLoader.LoadOperationUIObject pending = new FileLoader.LoadOperationUIObject();
        pending.loadInternalRunnable = () -> {};
        loader.loadOperationPathsUI.put("queued", pending);
        check(loader.cancelDownloads(null).size() == 2, "count distinct live/pending tasks, not duplicate maps or finished/stale entries");
        check(active.cancelled && loader.loadOperationPathsUI.isEmpty(), "cancellation must remove UI and active registrations");
        check(loader.cancelDownloads(null).isEmpty(), "repeated cancellation cannot count the same task twice");

        add(loader, "retry", true);
        FileLoader.LoadOperationUIObject retry = new FileLoader.LoadOperationUIObject();
        retry.loadInternalRunnable = () -> {};
        loader.loadOperationPathsUI.put("retry", retry);
        check(loader.cancelDownloads(null).size() == 1,
                "a queued retry counts even if an older completed operation still owns the worker entry");

        FileLoader.videoActive = true; FileLoader.playbackAccount = 0; FileLoader.playbackFile = "playing";
        FileLoadOperation playing = add(loader, "playing", false);
        FileLoadOperation other = add(loader, "other", false);
        check(loader.cancelDownloads(null).size() == 1, "playing video must be excluded from cancellation count");
        check(!playing.cancelled && other.cancelled && loader.loadOperationPaths.containsKey("playing"), "only current account/file is protected");
        FileLoader another = new FileLoader(1);
        FileLoadOperation sameName = add(another, "playing", false);
        check(another.cancelDownloads(null).size() == 1 && sameName.cancelled, "same filename on another account is not protected");
        FileLoader.videoActive = false;
        check(loader.cancelDownloads("playing").isEmpty() && !playing.cancelled,
                "the click-time playback snapshot must survive a playback switch during the batch");
        check(loader.cancelDownloads(null).size() == 1 && playing.cancelled, "without playback every remaining task is cancelled");
        System.out.println("Cancellation regression checks passed");
    }
}
"""


class CancelDownloadsTest(unittest.TestCase):
    def test_counts_and_playback_protection(self):
        source = (ROOT / "src/main/java/org/telegram/messenger/FileLoader.java").read_text(encoding="utf-8")
        actual = method(source, "private HashSet<String> cancelRegisteredDownloads(")
        operation = (ROOT / "src/main/java/org/telegram/messenger/FileLoadOperation.java").read_text(encoding="utf-8")
        audit_count = method(operation, "public int getInFlightRequestCount()")
        with tempfile.TemporaryDirectory(prefix="tg-cancel-test-") as directory:
            folder = Path(directory)
            java = folder / "CancelRegression.java"
            java.write_text(FIXTURE.replace("%METHOD%", actual).replace("%AUDIT_COUNT_METHOD%", audit_count), encoding="utf-8")
            compiled = subprocess.run(["javac", "-encoding", "UTF-8", "-d", str(folder), str(java)], capture_output=True, text=True)
            self.assertEqual(compiled.returncode, 0, compiled.stderr)
            ran = subprocess.run(["java", "-cp", str(folder), "org.telegram.messenger.CancelRegression"], capture_output=True, text=True)
            self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)


if __name__ == "__main__":
    unittest.main()
