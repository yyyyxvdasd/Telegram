"""Startup request-window regression. Requires Python + JDK to execute.

Codex only assembles these fixtures when the user disables compilation.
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


FIXTURE = r"""
package org.telegram.messenger;
import org.telegram.custom.download.DownloadProfile;
class FileLoader {
    static boolean initialProbe;
    static boolean isVideoPlaybackInitialProbe(int account, String file) { return initialProbe; }
}
class FileLoadOperation {
    int currentDownloadChunkSize, currentMaxDownloadRequests = 16, currentAccount;
    String getFileName() { return "video.mp4"; }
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
        op.currentDownloadChunkSize = 512 * 1024;
        FileLoader.initialProbe = true;
        check(op.getPlaybackRequestLimit() == 2, "saved-position metadata probe must not fill the whole old window");
        FileLoader.initialProbe = false;
        check(op.getPlaybackRequestLimit() == 16, "target reads immediately restore the configured request count");
        op.playbackStreamOffset = op.playbackUrgentOffset = 0;
        check(op.getPlaybackRequestChunkSize(0, true) == 128 * 1024, "first urgently needed chunk stays small");
        check(op.getPlaybackRequestChunkSize(512 * 1024, true) == 512 * 1024, "buffering must not shrink unrelated prefetch chunks");
        check(window(op, 16, 0) == 7 * 1024 * 1024L, "startup fills 7 MiB rather than a 2 MiB small-chunk window");
        check(op.getPlaybackRequestChunkSize(0, false) == 512 * 1024, "ready playback uses full profile chunks");

        op.playbackUrgentOffset = 256 * 1024;
        check(op.getPlaybackRequestChunkSize(0, true) == 512 * 1024, "small urgent chunk must not end before the demanded byte");
        op.playbackUrgentOffset = -1;
        op.playbackStreamOffset = 10 * 1024 * 1024L + 12345;
        long aligned = 10 * 1024 * 1024L + 12288;
        check(op.getPlaybackRequestChunkSize(aligned, true) == 128 * 1024, "unaligned seek keeps the demanded byte urgent");
        check(window(op, 16, aligned) >= 4 * 1024 * 1024L, "unaligned seek still grows a useful bulk window immediately");
        check(op.getPlaybackRequestChunkSize(aligned + 1024 * 1024, true) == 512 * 1024,
                "later prefetch remains large even while player state reports buffering");
        int tail = DownloadProfile.requestChunkSize(aligned, op.getPlaybackRequestChunkSize(aligned, true), 4096);
        check(tail == 4096, "request must stay inside a short missing range");

        op.playbackStreamOffset = op.playbackUrgentOffset = 0;
        op.currentDownloadChunkSize = 128 * 1024;
        check(window(op, 4, 0) == 512 * 1024, "small manual profile remains unchanged");
        op.currentDownloadChunkSize = 1024 * 1024;
        check(window(op, 32, 0) == 29 * 1024 * 1024L, "large manual profile fills its bulk window during startup");
        op.currentDownloadChunkSize = 32 * 1024;
        check(op.getPlaybackRequestChunkSize(0, true) == 32 * 1024, "urgent requests never enlarge a small fallback profile");
        System.out.println("Startup request window checks passed");
    }
}
"""


def fixture():
    source = (ROOT / "src/main/java/org/telegram/messenger/FileLoadOperation.java").read_text(encoding="utf-8")
    return FIXTURE.replace("%METHOD%", "\n".join(method(source, signature).replace("private int", "int", 1) for signature in ("private int getPlaybackRequestChunkSize(", "private int getPlaybackRequestLimit()")))


class StartupDownloadTest(unittest.TestCase):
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
