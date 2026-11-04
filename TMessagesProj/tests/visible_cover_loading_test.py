"""Run production cover attachment policy with controlled image consumers.

Requires a JDK; not executed when compilation is disabled. This catches starting
cover requests for offscreen attached rows, failing to restore them, and duplicate
reattachment during repeated visibility updates.
"""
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


FIXTURE = r"""
class FileLoader { static final int PRIORITY_HIGH = 3, PRIORITY_NORMAL = 1, PRIORITY_LOW = 0; }
class ImageReceiver {
    boolean attached; int requests, stops, priority;
    void setFileLoadingPriority(int value) { priority = value; }
    void setVisibleMessageCover(boolean visible) {}
    boolean onAttachedToWindow() { if (!attached) { attached = true; requests++; } return true; }
    void onDetachedFromWindow() { if (attached) { attached = false; stops++; } }
}
public class VisibleCoverLoadingRegression {
    final ImageReceiver photoImage = new ImageReceiver();
    final ImageReceiver blurredPhotoImage = new ImageReceiver();
    final ImageReceiver replyImageReceiver = new ImageReceiver();
    boolean imageReceiversVisibleState, drawPhotoImage = true, shouldCheckVisibleOnScreen = true;
    Object currentMessageObject = new Object();
    void updateButtonState(boolean a, boolean b, boolean c) {}
    void fileAttach(boolean check, Object message) {}
    void fileDetach(Object message) {}
    %POLICY%
    static void check(boolean value, String message) { if (!value) throw new AssertionError(message); }
    public static void main(String[] args) {
        VisibleCoverLoadingRegression cell = new VisibleCoverLoadingRegression();
        cell.updateMediaImageReceiversAttachState(false);
        check(cell.photoImage.requests == 0 && cell.replyImageReceiver.requests == 0, "an attached offscreen row starts no cover request");
        cell.updateMediaImageReceiversAttachState(true);
        check(cell.photoImage.attached && cell.replyImageReceiver.attached && cell.blurredPhotoImage.attached, "visible row restores each media consumer");
        check(cell.photoImage.priority == 3 && cell.replyImageReceiver.priority == 3, "visible media gets high priority before attachment");
        cell.updateMediaImageReceiversAttachState(true);
        check(cell.photoImage.requests == 1, "repeated viewport updates do not restart covers");
        cell.updateMediaImageReceiversAttachState(false);
        check(!cell.photoImage.attached && cell.photoImage.stops == 1, "leaving viewport releases its loading consumer");
        cell.updateMediaImageReceiversAttachState(true);
        check(cell.photoImage.requests == 2 && cell.replyImageReceiver.requests == 2, "scrolling back restores covers");
    }
}
"""


def fixture():
    source = (ROOT / "src/main/java/org/telegram/ui/Cells/ChatMessageCell.java").read_text(encoding="utf-8")
    policy = method(source, "private void updateMediaImageReceiversAttachState(boolean visible)")
    return FIXTURE.replace("%POLICY%", policy)


class VisibleCoverLoadingTest(unittest.TestCase):
    def test_offscreen_pause_and_visible_resume(self):
        with tempfile.TemporaryDirectory(prefix="tg-cover-test-") as directory:
            folder = Path(directory)
            java = folder / "VisibleCoverLoadingRegression.java"
            java.write_text(fixture(), encoding="utf-8")
            compiled = subprocess.run(["javac", "-encoding", "UTF-8", "-d", str(folder), str(java)], capture_output=True, text=True)
            self.assertEqual(compiled.returncode, 0, compiled.stderr)
            result = subprocess.run(["java", "-cp", str(folder), "VisibleCoverLoadingRegression"], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
