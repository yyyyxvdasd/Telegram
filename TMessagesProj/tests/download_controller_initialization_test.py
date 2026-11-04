"""Regression harness for constructor-time download queue requests.

Uses real singleton/request/storage methods with empty database and dispatch doubles.
Requires a local JDK. Not run by Codex while compilation is disabled.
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


FIXTURE = """
package org.telegram.messenger;
import java.util.*;
class DispatchQueue {
    final ArrayList<Runnable> pending = new ArrayList<>();
    void postRunnable(Runnable task) { pending.add(task); }
    void drain() { while (!pending.isEmpty()) pending.remove(0).run(); }
}
class AndroidUtilities {
    static final DispatchQueue ui = new DispatchQueue();
    static void runOnUIThread(Runnable task) { ui.postRunnable(task); }
}
class SQLiteCursor {
    boolean next() { return false; }
    int intValue(int i) { return 0; }
    long longValue(int i) { return 0; }
    String stringValue(int i) { return null; }
    NativeByteBuffer byteBufferValue(int i) { return null; }
    void dispose() {}
}
class SQLiteDatabase { SQLiteCursor queryFinalized(String sql) { return new SQLiteCursor(); } }
class NativeByteBuffer { int readInt32(boolean exception) { return 0; } void reuse() {} }
class TLRPC {
    static class Document {}
    static class Photo {}
    static class MessageMedia {
        Document document; Photo photo; int ttl_seconds, flags;
        static MessageMedia TLdeserialize(NativeByteBuffer b, int n, boolean e) { return null; }
    }
}
class DownloadObject { int type; long id; String parent; Object object; boolean secret, forceCache; }
class MessageObject {
    static boolean isVideoDocument(TLRPC.Document d) { return false; }
    static boolean isVoiceDocument(TLRPC.Document d) { return false; }
    static boolean isRoundVideoDocument(TLRPC.Document d) { return false; }
}
class MessagesStorage {
    final DispatchQueue storageQueue = new DispatchQueue();
    final SQLiteDatabase database = new SQLiteDatabase();
    DownloadController getDownloadController() { return DownloadController.getInstance(0); }
    void checkSQLException(Exception e) { throw new AssertionError(e); }
    %STORAGE_METHOD%
}
class DownloadController {
    static final DownloadController[] Instance = new DownloadController[1];
    static int constructors;
    static final MessagesStorage storage = new MessagesStorage();
    static final int AUTODOWNLOAD_TYPE_PHOTO=1, AUTODOWNLOAD_TYPE_AUDIO=2,
            AUTODOWNLOAD_TYPE_VIDEO=4, AUTODOWNLOAD_TYPE_DOCUMENT=8;
    final ArrayList<Object> photoDownloadQueue = new ArrayList<>(), audioDownloadQueue = new ArrayList<>(),
            videoDownloadQueue = new ArrayList<>(), documentDownloadQueue = new ArrayList<>();
    int automaticDownloadGeneration, deliveries, lastGeneration = -1;
    DownloadController(int account) {
        if (++constructors != 1) throw new AssertionError("queue request recursively constructs DownloadController");
        newDownloadObjectsAvailable(15);
    }
    int getAutomaticDownloadGeneration() { return automaticDownloadGeneration; }
    int getCurrentDownloadMask() { return 15; }
    MessagesStorage getMessagesStorage() { return storage; }
    void processDownloadObjects(int type, ArrayList<DownloadObject> objects, int generation) {
        deliveries++; lastGeneration = generation;
    }
    %CONTROLLER_METHODS%
}
public class DownloadInitializationRegression {
    static void check(boolean value, String message) { if (!value) throw new AssertionError(message); }
    public static void main(String[] args) {
        DownloadController controller = DownloadController.getInstance(0);
        check(DownloadController.constructors == 1, "initial auto-download requests must not reenter construction");
        check(DownloadController.storage.storageQueue.pending.size() == 4, "constructor still requests all enabled media queues");
        controller.automaticDownloadGeneration = 7;
        DownloadController.storage.storageQueue.drain();
        AndroidUtilities.ui.drain();
        check(controller.deliveries == 4 && controller.lastGeneration == 0,
                "delayed old results retain their request-time generation for cancellation filtering");
        controller.newDownloadObjectsAvailable(15);
        DownloadController.storage.storageQueue.drain(); AndroidUtilities.ui.drain();
        check(controller.lastGeneration == 7, "new queue requests capture the updated generation");
        System.out.println("Download controller initialization regression checks passed");
    }
}
"""


class DownloadControllerInitializationTest(unittest.TestCase):
    def test_constructor_requests_do_not_reenter_singleton(self):
        controller = (ROOT / "src/main/java/org/telegram/messenger/DownloadController.java").read_text(encoding="utf-8")
        storage = (ROOT / "src/main/java/org/telegram/messenger/MessagesStorage.java").read_text(encoding="utf-8")
        methods = "\n".join(method(controller, signature) for signature in (
            "public static DownloadController getInstance(", "protected void newDownloadObjectsAvailable("))
        source = FIXTURE.replace("%CONTROLLER_METHODS%", methods).replace(
            "%STORAGE_METHOD%", method(storage, "public void getDownloadQueue("))
        with tempfile.TemporaryDirectory(prefix="tg-download-init-test-") as directory:
            folder = Path(directory)
            java = folder / "DownloadInitializationRegression.java"
            java.write_text(source, encoding="utf-8")
            compiled = subprocess.run(["javac", "-encoding", "UTF-8", "-d", str(folder), str(java)], capture_output=True, text=True)
            self.assertEqual(compiled.returncode, 0, compiled.stderr)
            result = subprocess.run(["java", "-cp", str(folder), "org.telegram.messenger.DownloadInitializationRegression"], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
