"""Exercise PhotoViewer's actual fast position request and response guards."""
from pathlib import Path
import os
import runpy
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class MediaPositionTest(unittest.TestCase):
    def test_fast_count_and_stale_response_guards(self):
        extract = runpy.run_path(str(ROOT / "tests/seek_scheduling_test.py"))["method"]
        source = (ROOT / "src/main/java/org/telegram/ui/PhotoViewer.java").read_text()
        method = extract(source, "private void loadCurrentMediaPosition()")
        fixture = """
import java.util.*;
class TLRPC {
    static class InputPeer {}
    static class TL_inputPeerEmpty extends InputPeer {}
    static class TL_inputMessagesFilterPhotoVideo {}
    static class TL_messages_search {
        InputPeer peer; String q; Object filter; int offset_id, limit;
    }
    static class Message { int id; Message(int id) { this.id = id; } }
    static class messages_Messages {
        boolean inexact; int flags, count, offset_id_offset;
        ArrayList<Message> messages = new ArrayList<>();
    }
    static class TL_messages_messages extends messages_Messages {}
}
class MessageObject {
    boolean scheduled;
    int id = 50;
    int getId() { return id; }
    long getDialogId() { return 7; }
}
class DialogObject { static boolean isEncryptedDialog(long id) { return false; } }
class MediaDataController { static final int MEDIA_PHOTOVIDEO = 0; }
class MessagesController {
    static MessagesController getInstance(int account) { return new MessagesController(); }
    TLRPC.InputPeer getInputPeer(long id) { return new TLRPC.InputPeer(); }
}
class AndroidUtilities { static void runOnUIThread(Runnable runnable) { runnable.run(); } }
class ConnectionsManager {
    interface Callback { void run(Object response, Object error); }
    static final ConnectionsManager instance = new ConnectionsManager();
    static ConnectionsManager getInstance(int account) { return instance; }
    Callback callback; TLRPC.TL_messages_search request; int bound;
    int sendRequest(TLRPC.TL_messages_search request, Callback callback) {
        this.request = request; this.callback = callback; return 1;
    }
    void bindRequestToGuid(int id, int guid) { bound = guid; }
}
class Counter {
    int position, total;
    void updateShow(boolean show, boolean animated) {}
    void set(int position, int total) { this.position = position; this.total = total; }
}
public class Test {
    boolean needSearchImageInArr = true, opennedFromMedia, currentFiltered, isVisible = true;
    long mergeDialogId, topicId, currentDialogId = 7;
    int sharedMediaType, classGuid = 12, currentAccount;
    int quickMediaMessageId, quickMediaPosition, quickMediaTotal;
    MessageObject currentMessageObject = new MessageObject();
    Counter countView = new Counter();
METHOD
    static void check(boolean condition) { if (!condition) throw new AssertionError(); }
    static TLRPC.messages_Messages result() {
        TLRPC.messages_Messages result = new TLRPC.messages_Messages();
        result.flags = 4; result.count = 100; result.offset_id_offset = 98;
        result.messages.add(new TLRPC.Message(50));
        return result;
    }
    public static void main(String[] args) {
        ConnectionsManager network = ConnectionsManager.instance;
        Test viewer = new Test();
        viewer.loadCurrentMediaPosition();
        check(network.request.offset_id == 51 && network.request.limit == 1);
        check(network.bound == 12);
        network.callback.run(result(), null);
        check(viewer.countView.position == 2 && viewer.countView.total == 100);
        check(viewer.needSearchImageInArr); // Navigation's original paging remains active.
        viewer = new Test();
        viewer.loadCurrentMediaPosition();
        viewer.classGuid++;
        network.callback.run(result(), null);
        check(viewer.quickMediaTotal == 0);
        viewer = new Test();
        viewer.loadCurrentMediaPosition();
        TLRPC.messages_Messages response = result();
        response.flags = 0;
        network.callback.run(response, null);
        check(viewer.quickMediaTotal == 0);
        response = result(); response.inexact = true;
        network.callback.run(response, null);
        check(viewer.quickMediaTotal == 0);
        response = result(); response.messages.get(0).id = 49;
        network.callback.run(response, null);
        check(viewer.quickMediaTotal == 0);
        network.callback.run(null, new Object());
        check(viewer.quickMediaTotal == 0);
        viewer.mergeDialogId = 8;
        network.callback = null;
        viewer.loadCurrentMediaPosition();
        check(network.callback == null);
    }
}
""".replace("METHOD", method)
        java_home = os.environ.get("JAVA_HOME")
        javac = str(Path(java_home) / "bin/javac") if java_home else "javac"
        java = str(Path(java_home) / "bin/java") if java_home else "java"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "Test.java"
            path.write_text(fixture)
            subprocess.run([javac, str(path)], check=True)
            subprocess.run([java, "-cp", directory, "Test"], check=True)


if __name__ == "__main__":
    unittest.main()
