"""Round-trip production local message parameters; requires a JDK to run.

Not run when the user requests no compilation. A regression clearing the
intercepted-deletion flag, or overwriting existing transcription flags, fails.
"""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

FIXTURE = r"""
import java.io.*;
import java.util.*;
class AbstractSerializedData {
    ArrayList<Object> values = new ArrayList<>();
    int position;
    void writeInt32(int value) { values.add(value); }
    void writeInt64(long value) { values.add(value); }
    void writeString(String value) { values.add(value); }
    void writeBool(boolean value) { values.add(value); }
    int readInt32(boolean exception) { return (Integer) values.get(position++); }
    long readInt64(boolean exception) { return (Long) values.get(position++); }
    String readString(boolean exception) { return (String) values.get(position++); }
    boolean readBool(boolean exception) { return (Boolean) values.get(position++); }
}
class NativeByteBuffer extends AbstractSerializedData {
    NativeByteBuffer(int size) {}
}
class TLObject {
    int getObjectSize() { return 100; }
    public void serializeToStream(AbstractSerializedData stream) {}
    public void readParams(AbstractSerializedData stream, boolean exception) {}
}
class TLRPC {
    static class Message {
        String voiceTranscription, originalLanguage, translatedToLanguage;
        boolean voiceTranscriptionOpen, voiceTranscriptionFinal, voiceTranscriptionRated;
        boolean voiceTranscriptionForce, premiumEffectWasPlayed, deletionIntercepted;
        long voiceTranscriptionId;
        TL_textWithEntities translatedText;
    }
    static class TL_textWithEntities extends TLObject {
        public void serializeToStream(AbstractSerializedData stream) { stream.writeInt32(123); }
        static TL_textWithEntities TLdeserialize(AbstractSerializedData stream, int magic, boolean exception) {
            if (magic != 123) throw new AssertionError("translation data changed");
            return new TL_textWithEntities();
        }
    }
}
%HELPER%
public class MessageInterceptionRegression {
    static void check(boolean value, String message) { if (!value) throw new AssertionError(message); }
    public static void main(String[] args) {
        TLRPC.Message empty = new TLRPC.Message();
        check(MessageCustomParamsHelper.writeLocalParams(empty) == null, "ordinary messages need no local blob");
        empty.deletionIntercepted = true;
        NativeByteBuffer data = MessageCustomParamsHelper.writeLocalParams(empty);
        check(data != null, "a retained message needs a persistent marker even without other parameters");
        TLRPC.Message restored = new TLRPC.Message();
        MessageCustomParamsHelper.readLocalParams(restored, data);
        check(restored.deletionIntercepted, "retained marker survives reopening the cache");
        TLRPC.Message rich = new TLRPC.Message();
        rich.deletionIntercepted = true;
        rich.voiceTranscription = "hello";
        rich.voiceTranscriptionForce = true;
        rich.voiceTranscriptionOpen = true;
        rich.voiceTranscriptionFinal = true;
        rich.voiceTranscriptionRated = true;
        rich.voiceTranscriptionId = 42;
        rich.premiumEffectWasPlayed = true;
        rich.originalLanguage = "en";
        rich.translatedToLanguage = "zh";
        rich.translatedText = new TLRPC.TL_textWithEntities();
        restored = new TLRPC.Message();
        MessageCustomParamsHelper.readLocalParams(restored, MessageCustomParamsHelper.writeLocalParams(rich));
        check(restored.deletionIntercepted && restored.voiceTranscriptionForce, "independent flags survive together");
        check("hello".equals(restored.voiceTranscription) && restored.voiceTranscriptionId == 42, "transcription remains intact");
        check(restored.voiceTranscriptionOpen && restored.voiceTranscriptionFinal && restored.voiceTranscriptionRated, "transcription state remains intact");
        check(restored.premiumEffectWasPlayed && "en".equals(restored.originalLanguage) && "zh".equals(restored.translatedToLanguage) && restored.translatedText != null, "remaining local metadata stays intact");
        TLRPC.Message copied = new TLRPC.Message();
        MessageCustomParamsHelper.copyParams(rich, copied);
        check(copied.deletionIntercepted, "copying metadata preserves interception");
        rich.deletionIntercepted = false;
        restored = new TLRPC.Message();
        MessageCustomParamsHelper.readLocalParams(restored, MessageCustomParamsHelper.writeLocalParams(rich));
        check(!restored.deletionIntercepted, "legacy messages are not marked as revoked");
    }
}
"""


def fixture():
    source = (ROOT / "src/main/java/org/telegram/messenger/MessageCustomParamsHelper.java").read_text(encoding="utf-8")
    helper = "\n".join(line for line in source.splitlines() if not line.startswith(("package ", "import ")))
    helper = helper.replace("public class MessageCustomParamsHelper", "class MessageCustomParamsHelper")
    return FIXTURE.replace("%HELPER%", helper)


class MessageInterceptionTest(unittest.TestCase):
    def test_local_marker_survives_without_corrupting_existing_metadata(self):
        with tempfile.TemporaryDirectory(prefix="tg-interception-test-") as directory:
            folder = Path(directory)
            java = folder / "MessageInterceptionRegression.java"
            java.write_text(fixture(), encoding="utf-8")
            compiled = subprocess.run(["javac", "-encoding", "UTF-8", "-d", str(folder), str(java)], capture_output=True, text=True)
            self.assertEqual(compiled.returncode, 0, compiled.stderr)
            result = subprocess.run(["java", "-cp", str(folder), "MessageInterceptionRegression"], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
