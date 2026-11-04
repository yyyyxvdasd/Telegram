"""Exercise production list-order methods with controlled download states.

Run locally with Python/JDK. Not executed when compilation is disabled.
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
import java.util.*;
class MessageObject {
    final String name;
    long downloadListDate;
    MessageObject(String name) { this.name = name; }
    String getFileName() { return name; }
}
class FileLoader {
    static final FileLoader INSTANCE = new FileLoader();
    final HashMap<String, Integer> states = new HashMap<>();
    static FileLoader getInstance(int account) { return INSTANCE; }
    int getDownloadListPriority(String file) { return states.get(file); }
}
public class DownloadListOrderRegression {
    int currentAccount;
    final ArrayList<MessageObject> currentLoadingFiles = new ArrayList<>();
    %METHODS%
    static void check(boolean value, String message) { if (!value) throw new AssertionError(message); }
    public static void main(String[] args) {
        DownloadListOrderRegression page = new DownloadListOrderRegression();
        FileLoader loader = FileLoader.INSTANCE;
        for (String name : new String[]{"paused1", "queued1", "active1", "active2", "queued2", "paused2"}) {
            page.currentLoadingFiles.add(new MessageObject(name));
        }
        loader.states.put("paused1", 2); loader.states.put("paused2", 2);
        loader.states.put("queued1", 1); loader.states.put("queued2", 1);
        loader.states.put("active1", 0); loader.states.put("active2", 0);
        check(page.needsDownloadOrderUpdate(), "a paused item before a live transfer must trigger reordering");
        for (int i = 0; i < page.currentLoadingFiles.size(); i++) page.currentLoadingFiles.get(i).downloadListDate = (i + 1) * 100;
        page.sortCurrentDownloads();
        String result = String.join(",", page.currentLoadingFiles.stream().map(MessageObject::getFileName).toArray(String[]::new));
        check(result.equals("active2,active1,queued2,queued1,paused2,paused1"), "active first, queued next, paused last; newest task first inside each state");
        check(!page.needsDownloadOrderUpdate(), "an already ordered list must not be refreshed repeatedly");
        loader.states.put("paused2", 0);
        check(page.needsDownloadOrderUpdate(), "starting a lower task must trigger promotion");
        page.sortCurrentDownloads();
        check(page.currentLoadingFiles.get(0).getFileName().equals("paused2"), "recent task promoted to active must lead older active tasks");
        MessageObject resumed = page.currentLoadingFiles.get(2);
        resumed.downloadListDate = 1000;
        check(page.needsDownloadOrderUpdate(), "a restart date change must reorder even when states stay unchanged");
        page.sortCurrentDownloads();
        check(page.currentLoadingFiles.get(0) == resumed, "recently restarted task leads its state group");
        page.currentLoadingFiles.clear();
        check(!page.needsDownloadOrderUpdate(), "empty list needs no reorder");
        System.out.println("Download list ordering regression checks passed");
    }
}
"""


class DownloadListOrderTest(unittest.TestCase):
    def test_active_downloads_are_promoted_stably(self):
        source = (ROOT / "src/main/java/org/telegram/ui/Components/SearchDownloadsContainer.java").read_text(encoding="utf-8")
        methods = "\n".join(method(source, signature) for signature in (
            "private int compareCurrentDownloads(", "private void sortCurrentDownloads()", "private boolean needsDownloadOrderUpdate()"))
        with tempfile.TemporaryDirectory(prefix="tg-download-list-test-") as directory:
            folder = Path(directory)
            java = folder / "DownloadListOrderRegression.java"
            java.write_text(FIXTURE.replace("%METHODS%", methods), encoding="utf-8")
            compiled = subprocess.run(["javac", "-encoding", "UTF-8", "-d", str(folder), str(java)], capture_output=True, text=True)
            self.assertEqual(compiled.returncode, 0, compiled.stderr)
            result = subprocess.run(["java", "-cp", str(folder), "DownloadListOrderRegression"], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
