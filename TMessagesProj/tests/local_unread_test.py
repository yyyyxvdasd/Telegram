"""Exercise the production local unread store with in-memory Android preferences."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class LocalUnreadTest(unittest.TestCase):
    def test_persistence_account_isolation_and_read_progress(self):
        sources = {
            "android/content/SharedPreferences.java": """
package android.content;
import java.util.Set;
public interface SharedPreferences {
    Set<String> getStringSet(String key, Set<String> fallback);
    Editor edit();
    interface Editor {
        Editor remove(String key);
        Editor putStringSet(String key, Set<String> values);
        void apply();
    }
}
""",
            "org/telegram/messenger/MessagesController.java": """
package org.telegram.messenger;
import android.content.SharedPreferences;
import java.util.*;
public class MessagesController {
    public static final int UPDATE_MASK_READ_DIALOG_MESSAGE = 1;
    private static final Map<Integer, Prefs> accounts = new HashMap<>();
    public static SharedPreferences getNotificationsSettings(int account) {
        return accounts.computeIfAbsent(account, key -> new Prefs());
    }
    static class Prefs implements SharedPreferences, SharedPreferences.Editor {
        Map<String, Set<String>> values = new HashMap<>();
        public Set<String> getStringSet(String key, Set<String> fallback) {
            return values.getOrDefault(key, fallback);
        }
        public SharedPreferences.Editor edit() { return this; }
        public SharedPreferences.Editor remove(String key) { values.remove(key); return this; }
        public SharedPreferences.Editor putStringSet(String key, Set<String> value) {
            values.put(key, value); return this;
        }
        public void apply() {}
    }
}
""",
            "org/telegram/messenger/NotificationCenter.java": """
package org.telegram.messenger;
public class NotificationCenter {
    public static final int updateInterfaces = 1;
    public static NotificationCenter getInstance(int account) { return new NotificationCenter(); }
    public void postNotificationName(int id, int mask) {}
}
""",
            "Test.java": """
import org.telegram.custom.LocalUnread;
import java.util.*;
public class Test {
    static void check(boolean value) { if (!value) throw new AssertionError(); }
    public static void main(String[] args) {
        Set<String> source = new HashSet<>(Arrays.asList("10", "25", "90"));
        LocalUnread.replace(0, 123L, source);
        source.clear();
        check(LocalUnread.count(0, 123L) == 3);
        check(LocalUnread.first(0, 123L) == 10);
        check(LocalUnread.count(1, 123L) == 0);
        check(LocalUnread.count(0, 124L) == 0);
        LocalUnread.readThrough(0, 123L, 24);
        check(LocalUnread.count(0, 123L) == 2);
        check(LocalUnread.first(0, 123L) == 25);
        LocalUnread.readThrough(0, 123L, 10);
        check(LocalUnread.count(0, 123L) == 2);
        LocalUnread.replace(0, 123L, new HashSet<>(Arrays.asList("25", "90")));
        check(LocalUnread.count(0, 123L) == 2);
        LocalUnread.readThrough(0, 123L, 90);
        check(LocalUnread.count(0, 123L) == 0);
        check(LocalUnread.first(0, 123L) == 0);
    }
}
""",
        }
        sources["org/telegram/custom/LocalUnread.java"] = (
            ROOT / "src/main/java/org/telegram/custom/LocalUnread.java"
        ).read_text()
        java_home = os.environ.get("JAVA_HOME")
        javac = str(Path(java_home) / "bin/javac") if java_home else "javac"
        java = str(Path(java_home) / "bin/java") if java_home else "java"
        with tempfile.TemporaryDirectory() as directory:
            paths = []
            for name, content in sources.items():
                path = Path(directory) / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content)
                paths.append(str(path))
            subprocess.run([javac, "-d", directory, *paths], check=True)
            subprocess.run([java, "-cp", directory, "Test"], check=True)


if __name__ == "__main__":
    unittest.main()
