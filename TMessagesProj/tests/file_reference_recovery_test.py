"""Exercise production source selection and stream failure handling with JDK.

Do not run this harness when compilation is disabled. Cases catch sending local
negative IDs to Telegram, losing forwarded origins, and restarting failed streams.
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


SOURCES = r"""
import java.util.*;
class TLRPC {
    static class Peer { long channel_id, chat_id, user_id; }
    static class Chat { boolean channel; Chat(boolean channel) { this.channel = channel; } }
    static class MessageFwdHeader { Peer from_id, saved_from_peer; int channel_post, saved_from_msg_id; }
    static class Message { Map<String, String> params; MessageFwdHeader fwd_from; }
}
class MessageObject {
    TLRPC.Message messageOwner = new TLRPC.Message();
    int realId; long channelId, dialogId = 55; boolean scheduled;
    int getRealId() { return realId; }
    long getChannelId() { return channelId; }
    long getDialogId() { return dialogId; }
    static long getPeerId(TLRPC.Peer peer) { return peer.channel_id != 0 ? -peer.channel_id : peer.chat_id != 0 ? -peer.chat_id : peer.user_id; }
}
class Utilities {
    static Integer parseInt(String s) { try { return Integer.valueOf(s); } catch (Exception e) { return 0; } }
    static Long parseLong(String s) { try { return Long.valueOf(s); } catch (Exception e) { return 0L; } }
}
class DialogObject { static boolean isEncryptedDialog(long id) { return id != 0 && (int)id == 0; } }
class ChatObject { static boolean isChannel(TLRPC.Chat chat) { return chat != null && chat.channel; } }
public class FileReferenceSourcesRegression {
    final Map<Long, TLRPC.Chat> chats = new HashMap<>();
    FileReferenceSourcesRegression getMessagesController() { return this; }
    TLRPC.Chat getChat(long id) { return chats.get(id); }
    %METHODS%
    static void check(boolean value, String text) { if (!value) throw new AssertionError(text); }
    public static void main(String[] args) {
        FileReferenceSourcesRegression controller = new FileReferenceSourcesRegression();
        MessageObject message = new MessageObject();
        message.realId = -210620;
        message.messageOwner.params = new HashMap<>();
        message.messageOwner.params.put("fwd_id", "456");
        message.messageOwner.params.put("fwd_peer", "66");
        ArrayList<MessageReferenceSource> sources = controller.getMessageReferenceSources(message);
        check(sources.size() == 1 && sources.get(0).messageId == 456 && sources.get(0).channelId == 0, "private forward uses original server ID instead of negative local ID");
        controller.chats.put(77L, new TLRPC.Chat(true));
        message.messageOwner.params.put("fwd_peer", "-77");
        sources = controller.getMessageReferenceSources(message);
        check(sources.size() == 1 && sources.get(0).channelId == 77, "channel forward uses channel endpoint");
        message.messageOwner.params.clear();
        message.messageOwner.fwd_from = new TLRPC.MessageFwdHeader();
        message.messageOwner.fwd_from.saved_from_peer = new TLRPC.Peer();
        message.messageOwner.fwd_from.saved_from_peer.channel_id = 88;
        message.messageOwner.fwd_from.saved_from_msg_id = 789;
        sources = controller.getMessageReferenceSources(message);
        check(sources.size() == 1 && sources.get(0).channelId == 88 && sources.get(0).messageId == 789, "saved message origin does not require a channel_post");
        message.messageOwner.fwd_from.from_id = message.messageOwner.fwd_from.saved_from_peer;
        message.messageOwner.fwd_from.channel_post = 789;
        check(controller.getMessageReferenceSources(message).size() == 1, "same origin is queried once");
        message.realId = 10;
        sources = controller.getMessageReferenceSources(message);
        check(sources.get(0).messageId == 10 && sources.size() == 2, "real message is tried before forwarded fallback");
        message.scheduled = true;
        sources = controller.getMessageReferenceSources(message);
        check(sources.size() == 1 && sources.get(0).scheduled, "scheduled message keeps its peer and endpoint");
        message.scheduled = false; message.realId = -1; message.messageOwner.fwd_from.channel_post = 0;
        message.messageOwner.fwd_from.saved_from_msg_id = -1;
        check(controller.getMessageReferenceSources(message).isEmpty(), "missing source never produces request ID zero or negative");
    }
}
"""

STREAM = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.concurrent.CountDownLatch;
class C { static final int RESULT_END_OF_INPUT = -1; }
class BuildVars { static final boolean LOGS_ENABLED = false; }
class FileLog { static void d(String text) {} }
class Document { long id = 6239808193631887125L; }
interface FileLoadOperationStream { void newDataAvailable(); }
class FileStreamLoadOperation implements FileLoadOperationStream {
    int generation;
    int getOpenGeneration() { return generation; }
    public void newDataAvailable() {}
}
class FileLoadOperation {
    String failure; int available; File path; int playbackSeekSerial, confirmedPlaybackSeekSerial; Runnable onQuery;
    %DEMAND%
    long[] getDownloadedLengthFromOffset(long offset, int length, PlaybackReadDemand demand) { int result=Math.min(available,length);if(onQuery!=null)onQuery.run();return new long[]{result}; }
    String getStreamFailure() { return failure; }
    File getCurrentFileFast() { return path; }
    boolean isFinished() { return false; }
    void removeStreamListener(Object stream) {}
}
class FileLoader {
    static final FileLoader INSTANCE = new FileLoader(); int restarts;
    static FileLoader getInstance(int account) { return INSTANCE; }
    FileLoadOperation loadStreamFile(Object... args) { restarts++; FileLoadOperation op=(FileLoadOperation)args[7];if(op.failure!=null)throw new AssertionError("failed operation restarted");return op; }
}
public class FileReferenceStreamRegression extends FileStreamLoadOperation {
    FileLoadOperation loadOperation; Document document = new Document();
    Object parentObject; int currentAccount; long currentOffset, bytesRemaining = 4;
    boolean opened = true; CountDownLatch countDownLatch; RandomAccessFile file; File currentFile;
    int getCurrentPriority() { return 1; } void bytesTransferred(int bytes) {}
    %METHODS%
    static void check(boolean value, String text) { if (!value) throw new AssertionError(text); }
    public static void main(String[] args) throws Exception {
        FileReferenceStreamRegression stream = new FileReferenceStreamRegression();
        stream.loadOperation = new FileLoadOperation();
        stream.loadOperation.failure = "FILE_REFERENCE_REFRESH_FAILED";
        try { stream.read(new byte[4], 0, 4); throw new AssertionError("failed stream must return an error"); }
        catch (IOException expected) { check(expected.toString().contains("FILE_REFERENCE_REFRESH_FAILED"), "error preserves failure reason"); }
        check(FileLoader.INSTANCE.restarts == 0, "terminal reference failure creates no new transfer");
        Path path = Files.createTempFile("tg-stream", ".bin");
        try {
            Files.write(path, new byte[]{1, 2, 3, 4});
            stream.currentFile = stream.loadOperation.path = path.toFile();
            stream.file = new RandomAccessFile(path.toFile(), "r");
            Thread.currentThread().interrupt();
            try { stream.read(new byte[4],0,4); throw new AssertionError("cancelled loader read must exit"); }
            catch (InterruptedIOException expected) { check(Thread.interrupted(),"loader interrupt must remain set"); }
            stream.loadOperation.available = 4;
            byte[] bytes = new byte[4];
            check(stream.read(bytes, 0, 4) == 4 && Arrays.equals(bytes, new byte[]{1, 2, 3, 4}), "already cached bytes remain readable after network failure");
            stream.file.seek(0);stream.currentOffset=0;stream.bytesRemaining=4;
            stream.loadOperation.failure=null;stream.loadOperation.available=0;
            stream.loadOperation.onQuery=()->{stream.loadOperation.onQuery=null;stream.loadOperation.available=4;stream.newDataAvailable();};
            final Throwable[] failure=new Throwable[1];
            Thread reader=new Thread(()->{try{check(stream.read(new byte[4],0,4)==4,"early data must remain readable");}catch(Throwable e){failure[0]=e;}});
            reader.start();reader.join(1000);
            if(reader.isAlive()){reader.interrupt();reader.join(1000);throw new AssertionError("payload arriving before the query returns must wake this read");}
            check(failure[0]==null,"early payload must not wait for another fragment: "+failure[0]);
            stream.file.close(); stream.file = null; stream.opened = false; stream.bytesRemaining = 4;
            check(stream.read(bytes, 0, 4) == 0, "closed stream with no file exits instead of waiting forever");
        } finally { Files.deleteIfExists(path); }
    }
}
"""


QUEUE = r"""
import java.util.*;
import java.util.concurrent.CountDownLatch;
class TLRPC { static class Document {} }
class ImageLocation { Object location; long currentSize; }
interface FileLoadOperationStream { void newDataAvailable(); }
class FileStreamLoadOperation implements FileLoadOperationStream {
    int generation, wakeups;
    int getOpenGeneration() { return generation; }
    public void newDataAvailable() { wakeups++; }
}
class FileLoadOperation {
    String failure; int playbackSeekSerial, confirmedPlaybackSeekSerial;
    %DEMAND%
    String getStreamFailure() { return failure; }
}
class DispatchQueue {
    final ArrayList<Runnable> tasks = new ArrayList<>();
    void postRunnable(Runnable task) { tasks.add(task); }
}
public class FileReferenceQueueRegression {
    final DispatchQueue fileLoaderQueue = new DispatchQueue();
    FileLoadOperation expected; boolean failBeforeExecution, seekBeforeExecution; int creations;
    final HashMap<String, FileLoadOperation> loadOperationPaths = new HashMap<>();
    static String getAttachFileName(Object... args) { return "video.mp4"; }
    FileLoadOperation loadFileInternal(Object... args) { creations++; return new FileLoadOperation(); }
    void awaitFileLoadOperation(CountDownLatch latch, boolean ignore) {
        if (failBeforeExecution) expected.failure = "FILE_REFERENCE_REFRESH_FAILED";
        if (seekBeforeExecution) expected.playbackSeekSerial++;
        fileLoaderQueue.tasks.remove(0).run();
        if (latch.getCount() != 0) throw new AssertionError("queued demand did not release its reader");
    }
    %METHODS%
    static void check(boolean value, String text) { if (!value) throw new AssertionError(text); }
    public static void main(String[] args) {
        FileReferenceQueueRegression loader = new FileReferenceQueueRegression();
        loader.expected = new FileLoadOperation();
        loader.failBeforeExecution = true;
        FileLoadOperation result = loader.loadStreamFile(null, new TLRPC.Document(), null, null, 0, false, 1, 0, loader.expected, null);
        check(result == loader.expected && loader.creations == 0, "failure after enqueue must survive without creating a replacement");
        loader.failBeforeExecution = false; loader.expected.failure = null;
        result = loader.loadStreamFile(null, new TLRPC.Document(), null, null, 4096, false, 1, 0, loader.expected, null);
        check(result != null && loader.creations == 1, "healthy stream demand still reaches normal loading");
        FileStreamLoadOperation stream = new FileStreamLoadOperation();
        loader.seekBeforeExecution = true;
        result = loader.loadStreamFile(stream, new TLRPC.Document(), null, null, 123456, false, 1, 0, loader.expected, null);
        check(result == loader.expected && loader.creations == 1 && stream.wakeups == 1,
                "seek while a read waits in file queue must reject old offset and wake the reader");
        loader.seekBeforeExecution = false;
        FileLoadOperation.PlaybackReadDemand oldRead = new FileLoadOperation.PlaybackReadDemand(stream, loader.expected);
        loader.expected.playbackSeekSerial++;
        result = loader.loadStreamFile(stream, new TLRPC.Document(), null, null, 654321, false, 1, 0, loader.expected, oldRead);
        check(result == loader.expected && loader.creations == 1 && loader.fileLoaderQueue.tasks.isEmpty() && stream.wakeups == 2,
                "read invalidated before file queue entry must retain its original serial and exit without enqueueing");
    }
}
"""


def fixtures():
    controller = (ROOT / "src/main/java/org/telegram/messenger/FileRefController.java").read_text(encoding="utf-8")
    sources = "\n".join(method(controller, signature) for signature in (
        "private static class MessageReferenceSource", "private ArrayList<MessageReferenceSource> getMessageReferenceSources(",
        "private void addMessageReferenceSource("))
    stream = (ROOT / "src/main/java/org/telegram/messenger/FileStreamLoadOperation.java").read_text(encoding="utf-8")
    methods = "\n".join(method(stream, signature) for signature in (
        "private static void throwIfReadInterrupted()", "private void throwIfDownloadFailed()", "public void newDataAvailable()", "public int read(byte[] buffer, int offset, int readLength)"))
    loader = (ROOT / "src/main/java/org/telegram/messenger/FileLoader.java").read_text(encoding="utf-8")
    queue = method(loader, "private FileLoadOperation loadStreamFile(")
    operation = (ROOT / "src/main/java/org/telegram/messenger/FileLoadOperation.java").read_text(encoding="utf-8")
    demand = method(operation, "static final class PlaybackReadDemand")
    return [("FileReferenceSourcesRegression", SOURCES.replace("%METHODS%", sources)),
            ("FileReferenceStreamRegression", STREAM.replace("%METHODS%", methods).replace("%DEMAND%", demand)),
            ("FileReferenceQueueRegression", QUEUE.replace("%METHODS%", queue).replace("%DEMAND%", demand))]


class FileReferenceRecoveryTest(unittest.TestCase):
    def test_sources_and_terminal_stream_failure(self):
        for name, source in fixtures():
            with self.subTest(name=name), tempfile.TemporaryDirectory(prefix="tg-fileref-test-") as directory:
                folder = Path(directory)
                java = folder / (name + ".java")
                java.write_text(source, encoding="utf-8")
                compiled = subprocess.run(["javac", "-encoding", "UTF-8", "-d", str(folder), str(java)], capture_output=True, text=True)
                self.assertEqual(compiled.returncode, 0, compiled.stderr)
                result = subprocess.run(["java", "-cp", str(folder), name], capture_output=True, text=True, timeout=10)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
