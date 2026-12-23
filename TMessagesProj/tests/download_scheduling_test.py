"""Run the real download queue on a JVM without Android/Gradle dependencies.

The doubles replace Android services and file/network I/O; the production queue
is compiled unchanged. Run with: python tests/download_scheduling_test.py
"""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
JAVA = ROOT / "src/main/java"

FIXTURES = {
    "com/google/android/exoplayer2/util/Log.java": """
package com.google.android.exoplayer2.util;
public class Log {}
""",
    "org/telegram/custom/TgUtilsKt.java": """
package org.telegram.custom;
public class TgUtilsKt {
    public static boolean boost;
    public static boolean getDownloadBoostEnabled() { return boost; }
}
""",
    "org/telegram/custom/download/DownloadBenchmark.java": """
package org.telegram.custom.download;
public class DownloadBenchmark {
    public static void onPlaybackStarted(Object owner, int account, String file) {}
    public static void onPlaybackStopped(Object owner) {}
    public static void onSettingsChanged() {}
}
""",
    "org/telegram/custom/download/DownloadTrafficAudit.java": """
package org.telegram.custom.download;
public class DownloadTrafficAudit {
    public static void onPlaybackChanged(int account, String file, boolean active) {}
    public static void event(String type,int account,String file,String detail) {}
}
""",
    "org/telegram/messenger/QueueFixtures.java": """
package org.telegram.messenger;
class GoujiVideoRoute {
    static int account;
    static String file;
    static void playbackChanged(int a, String f) { account = a; file = f; }
}
class DispatchQueue {
    final java.util.ArrayList<Runnable> pending = new java.util.ArrayList<>();
    void cancelRunnable(Runnable r) { pending.remove(r); }
    void postRunnable(Runnable r) { pending.add(r); }
    void postRunnable(Runnable r, long delay) { pending.add(r); }
    void drain() { while (!pending.isEmpty()) pending.remove(0).run(); }
}
class BuildVars { static final boolean DEBUG_PRIVATE_VERSION = false; }
class FileLog { static void d(String s) {} }
class MessagesController {
    int largeQueueMaxActiveOperations = 2, smallQueueMaxActiveOperations = 5;
    static final MessagesController INSTANCE = new MessagesController();
    static MessagesController getInstance(int account) { return INSTANCE; }
}
class UserConfig { static final int MAX_ACCOUNT_COUNT = 2; }
class ImageLoader { static void onVideoPlaybackDownloadChanged() {} }
class FileLoadOperation {
    final String file;
    final int priority;
    boolean active = true, hardPaused, preFinished, isStory;
    FileLoadOperation(String f, int p) { file = f; priority = p; }
    String getFileName() { return file; }
    int getPriority() { return priority; }
    boolean wasStarted() { return active; }
    void pause() { active = false; }
    void pause(boolean cancelRequests) { active = false; hardPaused = cancelRequests; }
    boolean start() { active = true; return true; }
    void cancel() { active = false; }
    void updateDownloadSettings() {}
    void releasePlaybackSeekBarrier() {}
}
""",
    "org/telegram/messenger/QueueRegression.java": """
package org.telegram.messenger;
import org.telegram.custom.TgUtilsKt;
public class QueueRegression {
    static void check(boolean condition, String message) {
        if (!condition) throw new AssertionError(message);
    }
    public static void main(String[] args) {
        for (boolean boost : new boolean[]{false, true}) {
            TgUtilsKt.boost = boost;
            for (int type : new int[]{0, 1}) {
                Object owner = new Object();
                FileLoader.setVideoPlaybackDownload(owner, 0, "playing.mp4");
                FileLoaderPriorityQueue queue = new FileLoaderPriorityQueue(0, "test", type, new DispatchQueue());
                FileLoadOperation other = new FileLoadOperation("other.mp4", 1 << 21);
                FileLoadOperation playing = new FileLoadOperation("playing.mp4", 0);
                queue.add(other);
                queue.add(playing);
                queue.checkLoadingOperations(true);
                check(!other.active, "another high-priority video must stop; boost=" + boost);
                check(other.hardPaused, "in-flight background requests must be cancelled");
                check(playing.active, "current video must run even below unrelated priorities");

                FileLoaderPriorityQueue anotherAccount = new FileLoaderPriorityQueue(1, "other account", type, new DispatchQueue());
                FileLoadOperation sameName = new FileLoadOperation("playing.mp4", 1 << 21);
                anotherAccount.add(sameName);
                anotherAccount.checkLoadingOperations(true);
                check(!sameName.active, "matching filename on a different account must stop");

                FileLoadOperation newcomer = new FileLoadOperation("new.mp4", 1 << 21);
                newcomer.active = false;
                queue.add(newcomer);
                queue.checkLoadingOperations(true);
                check(!newcomer.active, "new background tasks must stay queued");
                FileLoader.setVideoPlaybackDownload(owner, 0, "new.mp4");
                queue.checkLoadingOperations(true);
                check(newcomer.active && !playing.active && playing.hardPaused && !other.active, "switching videos with the same viewer must admit only the new video and cancel old in-flight requests");
                FileLoader.setVideoPlaybackDownload(owner, 0, "playing.mp4");
                queue.checkLoadingOperations(true);
                check(playing.active && !newcomer.active, "switching back restores only the newly selected target");
                Object coverOwner = new Object();
                Object sharedCoverOwner = new Object();
                FileLoadOperation cover = new FileLoadOperation("cover.jpg", 0);
                queue.add(cover);
                FileLoader.setVisibleCoverDownload(coverOwner, 0, "cover.jpg", true);
                FileLoader.setVisibleCoverDownload(sharedCoverOwner, 0, "cover.jpg", true);
                queue.checkLoadingOperations(true);
                check(cover.active && !playing.active && playing.hardPaused, "visible cover preempts even current video's in-flight requests");
                check(!FileLoader.isDownloadAllowed(1, "cover.jpg"), "visible cover admission is scoped to its account");
                check(!other.active && !newcomer.active, "cover window never admits unrelated downloads");
                FileLoader.setVisibleCoverDownload(coverOwner, 0, null, false);
                queue.checkLoadingOperations(true);
                check(cover.active && !playing.active, "one shared receiver finishing does not release another receiver's cover");
                cover.preFinished = true;
                FileLoader.setVisibleCoverDownload(sharedCoverOwner, 0, null, false);
                queue.checkLoadingOperations(true);
                check(playing.active && !other.active, "last cover completion restores only current video");
                queue.remove(cover);
                FileLoader.clearVideoPlaybackDownload(owner);
                check(GoujiVideoRoute.file == null, "leaving playback releases the video route even when the download is retained");
                queue.checkLoadingOperations(true);
                check(playing.active && !other.active && !newcomer.active, "leaving playback retains only the latest video, not unrelated downloads");
                check(!FileLoader.isBackgroundDownloadAllowed(), "retained video blocks background HTTP after player exit");
                FileLoader.stopRetainedDownloadTargetForUser(0,"playing.mp4");queue.checkLoadingOperations(true);
                check(!playing.active&&!other.active&&!FileLoader.isDownloadAllowed(0,"playing.mp4"),"user cancellation must block recreated operations for the retained file");
                FileLoader.selectDownloadTargetForUser(0,"playing.mp4");queue.checkLoadingOperations(true);
                check(playing.active,"only explicit selection can resume a stopped retained target");
                playing.preFinished=true;queue.checkLoadingOperations(true);check(!other.active&&!newcomer.active,"latest target completion must not resume unrelated work");playing.preFinished=false;
                FileLoader.selectDownloadTargetForUser(0, "new.mp4");queue.checkLoadingOperations(true);
                check(newcomer.active&&!playing.active&&!other.active,"explicit manual selection replaces the retained target without resuming everything");
                FileLoader.clearRetainedDownloadTargetForUser();queue.checkLoadingOperations(true);
                check(other.active, "only explicit Resume All restores unrestricted downloads");

                FileLoader.setVideoPlaybackDownload(owner, 0, "playing.mp4");
                Object nextOwner = new Object();
                FileLoader.setVideoPlaybackDownload(nextOwner, 1, "next.mp4");
                FileLoader.clearVideoPlaybackDownload(owner);
                check(GoujiVideoRoute.account == 1 && "next.mp4".equals(GoujiVideoRoute.file), "stale viewer must leave the active route alone");
                check(!FileLoader.isDownloadAllowed(0, "playing.mp4"), "closing an old viewer must not release the new player");
                check(FileLoader.isDownloadAllowed(1, "next.mp4"), "new player owns exclusive download");
                FileLoader.clearVideoPlaybackDownload(nextOwner);
                check(!FileLoader.isDownloadAllowed(0, "other.mp4")&&FileLoader.isDownloadAllowed(1,"next.mp4"), "latest player exit preserves only its account/file target");
                FileLoader.clearRetainedDownloadTargetForUser();
                check(FileLoader.isDownloadAllowed(0,"other.mp4"),"explicit release can restore ordinary queues");
            }
        }
        Object owner = new Object();
        FileLoader.setVideoPlaybackDownload(owner, 0, null);
        check(!FileLoader.isDownloadAllowed(0, "other.mp4"), "local video without a download target still pauses background tasks");
        FileLoader.clearVideoPlaybackDownload(owner);
        check(FileLoader.hasRetainedDownloadTarget()&&!FileLoader.isDownloadAllowed(0,"other.mp4"),"a completed/local latest video still keeps unrelated tasks suspended");
        FileLoader.clearRetainedDownloadTargetForUser();
        System.out.println("Queue regression scenarios passed");
    }
}
""",
}


class DownloadSchedulingTest(unittest.TestCase):
    def test_only_current_video_runs_and_downloads_resume_on_exit(self):
        with tempfile.TemporaryDirectory(prefix="tg-download-test-") as folder:
            folder = Path(folder)
            sources = dict(FIXTURES)
            # Compile the actual playback state and lifecycle methods, replacing
            # only the surrounding Android controller and its service fields.
            loader = (JAVA / "org/telegram/messenger/FileLoader.java").read_text(encoding="utf-8")
            playback = loader[loader.index("    private static final class VideoPlaybackDownload"):loader.index("    private int priorityIncreasePointer;")]
            sources["org/telegram/messenger/FileLoader.java"] = """
package org.telegram.messenger;
import java.util.HashMap;
import java.util.concurrent.ConcurrentHashMap;
import org.telegram.custom.download.DownloadBenchmark;
import org.telegram.custom.download.DownloadTrafficAudit;
class FileLoader {
    static final DispatchQueue fileLoaderQueue = new DispatchQueue();
    static final FileLoader[] Instance = new FileLoader[2];
    final HashMap<String, FileLoadOperation> loadOperationPaths = new HashMap<>();
    final FileLoaderPriorityQueue[] smallFilesQueue = new FileLoaderPriorityQueue[0];
    final FileLoaderPriorityQueue[] largeFilesQueue = new FileLoaderPriorityQueue[0];
""" + playback + "\n}"
            sources["org/telegram/messenger/FileLoaderPriorityQueue.java"] = (
                JAVA / "org/telegram/messenger/FileLoaderPriorityQueue.java"
            ).read_text(encoding="utf-8")
            files = []
            for name, content in sources.items():
                path = folder / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
                files.append(str(path))
            compiled = subprocess.run(["javac", "-encoding", "UTF-8", "-d", str(folder), *files], capture_output=True, text=True)
            self.assertEqual(compiled.returncode, 0, compiled.stderr)
            result = subprocess.run(["java", "-cp", str(folder), "org.telegram.messenger.QueueRegression"], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
