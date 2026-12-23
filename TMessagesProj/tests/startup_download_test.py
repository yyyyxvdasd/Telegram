"""Startup request-window regression. Requires Python + JDK to execute.

Codex only assembles these fixtures when the user disables compilation.
"""
from pathlib import Path
import re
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


FIXTURE = r"""
package org.telegram.messenger;
import java.util.ArrayList;
import java.util.Arrays;
import org.telegram.custom.download.DownloadProfile;
class ConnectionsManager { static final int ConnectionTypeDownload = 2, FileTypeVideo = 4; }
class TgUtilsKt {
    static boolean boost = true;
    static boolean getDownloadBoostEnabled() { return boost; }
}
class FileLoader {
    static boolean initialProbe, buffering, current, retained;
    static boolean isCurrentVideoDownload(int account, String file) { return current; }
    static boolean isRetainedDownloadTarget(int account, String file) { return retained; }
    static boolean isVideoPlaybackBuffering(int account, String file) { return buffering; }
    static boolean isVideoPlaybackInitialProbe(int account, String file) { return initialProbe; }
}
class FileLoadOperation {
    static class RequestInfo {
        int connectionType, chunkSize;
        boolean cancelled, cancelling;
        RequestInfo(int connection, int size) { connectionType = connection; chunkSize = size; }
    }
    ArrayList<RequestInfo> requestInfos = new ArrayList<>();
    int[] videoConnectionLoad;
    int nextVideoConnection;
    int currentDownloadChunkSize, currentMaxDownloadRequests = 16, currentAccount;
    int currentType = ConnectionsManager.FileTypeVideo;
    Object key, webLocation;
    boolean isCdn, isPreloadVideoOperation, forceSmallChunk;
    String getFileName() { return "video.mp4"; }
    Object playbackStream = new Object(), notLoadedBytesRanges = new Object();
    long playbackUrgentOffset = -1, playbackStreamOffset = -1;
    %METHOD%
}
public class StartupWindowRegression {
    static void check(boolean value, String message) { if (!value) throw new AssertionError(message); }
    static long window(FileLoadOperation op, int count, long start) {
        long offset = start;
        for (int i = 0; i < count; i++) {
            int preferred = op.getPlaybackRequestChunkSize(offset, true);
            int size = DownloadProfile.requestChunkSize(offset, preferred, 64 * 1024 * 1024L);
            check(size >= 4096 && offset % size == 0, "all chunks obey offset alignment");
            offset += size;
        }
        return offset - start;
    }
    public static void main(String[] args) {
        FileLoadOperation op = new FileLoadOperation();
        check(DownloadProfile.videoConnections(8) == 2 && DownloadProfile.videoConnections(16) == 4
                && DownloadProfile.videoConnections(24) == 8 && DownloadProfile.videoConnections(32) == 8,
                "connection counts scale with request slots");
        check(op.getVideoConnectionCount() == 2, "unfocused tasks retain the ordinary pool");
        FileLoader.current = true;
        check(op.getVideoConnectionCount() == 4, "boosted current video");
        op.isCdn = true;
        check(op.getVideoConnectionCount() == 2, "CDN uses the ordinary pool");
        op.isCdn = false;
        TgUtilsKt.boost = false;
        check(op.getVideoConnectionCount() == 2, "respect disabled boost");
        TgUtilsKt.boost = true;
        FileLoader.current = false;
        FileLoader.retained = true;
        check(op.getVideoConnectionCount() == 4, "retained video can continue after closing the player");
        op.currentType = 0;
        check(op.getVideoConnectionCount() == 2, "other retained files keep the ordinary pool");
        FileLoader.retained = false;
        for (int i = 0; i < 8; i++) {
            int connection = op.selectVideoConnection(8);
            check(connection == (2 | (i << 16)), "rotate ties across all download connections");
            op.requestInfos.add(new FileLoadOperation.RequestInfo(connection, 512 * 1024));
        }
        op.requestInfos.get(3).chunkSize = 128 * 1024;
        check(op.selectVideoConnection(8) == (2 | (3 << 16)), "prefer fewer waiting bytes at equal request count");
        op.requestInfos.get(6).cancelling = true;
        check(op.selectVideoConnection(8) == (2 | (6 << 16)), "ignore cancelled traffic");
        check(op.selectVideoConnection(4) == (2 | (3 << 16)), "stay in bounds after switching profile");
        op.requestInfos.clear();
        op.currentDownloadChunkSize = 512 * 1024;
        FileLoader.buffering = true;
        check(op.getPlaybackRequestLimit() == 4, "ordinary startup protects the first four chunks");
        check(window(op, op.getPlaybackRequestLimit(), 0) <= 2 * 1024 * 1024L, "startup bounds speculative traffic");
        op.notLoadedBytesRanges = null;
        check(op.getPlaybackRequestLimit() == 16, "sequential downloads keep the configured window");
        op.notLoadedBytesRanges = new Object();
        FileLoader.initialProbe = true;
        check(op.getPlaybackRequestLimit() == 2, "saved-position metadata probe must not fill the whole old window");
        FileLoader.initialProbe = false;
        FileLoader.buffering = false;
        check(op.getPlaybackRequestLimit() == 16, "target reads immediately restore the configured request count");
        op.playbackStreamOffset = op.playbackUrgentOffset = 0;
        check(op.getPlaybackRequestChunkSize(0, true) == 128 * 1024, "first urgently needed chunk stays small");
        check(op.getPlaybackRequestChunkSize(512 * 1024, true) == 512 * 1024, "buffering must not shrink unrelated prefetch chunks");
        check(window(op, 16, 0) == 7 * 1024 * 1024L, "bulk transfer can use the entire configured window");
        check(op.getPlaybackRequestChunkSize(0, false) == 512 * 1024, "ready playback uses full profile chunks");

        op.playbackUrgentOffset = 256 * 1024;
        check(op.getPlaybackRequestChunkSize(0, true) == 512 * 1024, "small urgent chunk must not end before the demanded byte");
        op.playbackUrgentOffset = -1;
        op.playbackStreamOffset = 10 * 1024 * 1024L + 12345;
        long aligned = 10 * 1024 * 1024L + 12288;
        check(op.getPlaybackRequestChunkSize(aligned, true) == 128 * 1024, "unaligned seek keeps the demanded byte urgent");
        long start = DownloadProfile.alignedReadStart(aligned, 0, aligned + 131072, 131072, 131072);
        check(start == 10 * 1024 * 1024L && start <= op.playbackStreamOffset && op.playbackStreamOffset < start + 131072,
                "use one aligned chunk for a non-aligned seek");
        check(DownloadProfile.alignedReadStart(aligned, aligned, aligned + 131072, 131072, 131072) == aligned,
                "never overlap preceding cached or reserved bytes");
        check(DownloadProfile.alignedReadStart(aligned, 0, aligned + 131072, 131072, 8192) == aligned - 4096,
                "reduce the alignment to fit the remaining budget");
        check(DownloadProfile.alignedReadStart(aligned, 0, aligned + 2048, 131072, 131072) == aligned,
                "do not move back across a partial tail");
        check(window(op, 16, aligned) >= 4 * 1024 * 1024L, "unaligned seek still grows a useful bulk window immediately");
        check(op.getPlaybackRequestChunkSize(aligned + 1024 * 1024, true) == 512 * 1024,
                "later prefetch remains large even while player state reports buffering");
        int tail = DownloadProfile.requestChunkSize(aligned, op.getPlaybackRequestChunkSize(aligned, true), 4096);
        check(tail == 4096, "request must stay inside a short missing range");

        op.playbackStreamOffset = op.playbackUrgentOffset = 0;
        op.currentDownloadChunkSize = 128 * 1024;
        check(window(op, 4, 0) == 512 * 1024, "small manual profile remains unchanged");
        op.currentDownloadChunkSize = 1024 * 1024;
        check(window(op, 32, 0) == 29 * 1024 * 1024L, "large manual profile fills its bulk window after startup");
        op.currentDownloadChunkSize = 32 * 1024;
        check(op.getPlaybackRequestChunkSize(0, true) == 32 * 1024, "urgent requests never enlarge a small fallback profile");
        System.out.println("Startup request window checks passed");
    }
}
"""


def fixture():
    source = (ROOT / "src/main/java/org/telegram/messenger/FileLoadOperation.java").read_text(encoding="utf-8")
    signatures = ("private int getPlaybackRequestChunkSize(", "private int getPlaybackRequestLimit()",
                  "private int getVideoConnectionCount()", "private int selectVideoConnection(")
    return FIXTURE.replace("%METHOD%", "\n".join(method(source, signature).replace("private int", "int", 1) for signature in signatures))


class StartupDownloadTest(unittest.TestCase):
    def test_video_connection_indices_fit_native_pool(self):
        profile = (ROOT / "src/main/java/org/telegram/custom/download/DownloadProfile.java").read_text()
        native = (ROOT / "jni/tgnet/Defines.h").read_text()
        limit = int(re.search(r"MAX_VIDEO_CONNECTIONS\s*=\s*(\d+)", profile).group(1))
        capacity = int(re.search(r"#define\s+DOWNLOAD_CONNECTIONS_COUNT\s+(\d+)", native).group(1))
        self.assertLessEqual(limit, capacity)
        self.assertEqual(limit % 2, 0, "alternate downloads use paired connections")

    def test_urgent_chunk_does_not_shrink_bulk_prefetch(self):
        with tempfile.TemporaryDirectory(prefix="tg-startup-test-") as directory:
            folder = Path(directory)
            java = folder / "StartupWindowRegression.java"
            java.write_text(fixture(), encoding="utf-8")
            profile = ROOT / "src/main/java/org/telegram/custom/download/DownloadProfile.java"
            compiled = subprocess.run(["javac", "-encoding", "UTF-8", "-d", str(folder), str(java), str(profile)], capture_output=True, text=True)
            self.assertEqual(compiled.returncode, 0, compiled.stderr)
            result = subprocess.run(["java", "-cp", str(folder), "org.telegram.messenger.StartupWindowRegression"], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
