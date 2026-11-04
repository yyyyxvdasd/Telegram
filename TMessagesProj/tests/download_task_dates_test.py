"""Download task dates and resume ordering; JDK harness, not run without approval to compile."""
from pathlib import Path
import subprocess
import tempfile
import unittest
ROOT = Path(__file__).resolve().parents[1]
def method(source, signature):
    start=source.index(signature); end=source.index("{", start)+1; depth=1
    while depth:
        depth += (source[end]=="{")-(source[end]=="}"); end+=1
    return source[start:end]
FIXTURE = r"""
import java.util.*;
class TLRPC {
    static class Document { long id; int dc_id = 5; Document(long id) { this.id=id; } }
    static class Message { int id; int getObjectSize() { return 1; } void serializeToStream(NativeByteBuffer b) {} }
}
class MessageObject {
    final TLRPC.Document document; final TLRPC.Message messageOwner = new TLRPC.Message();
    long downloadListDate;
    MessageObject(long id) { document=new TLRPC.Document(id); messageOwner.id=(int)id; }
    TLRPC.Document getDocument() { return document; } int getId() { return messageOwner.id; }
}
class NativeByteBuffer { NativeByteBuffer(int size) {} void reuse() {} }
class AndroidUtilities { static void runOnUIThread(Runnable r) { r.run(); } }
class FileLog { static void e(Exception e) { throw new AssertionError(e); } }
class Queue { void postRunnable(Runnable r) { r.run(); } }
class SQLitePreparedStatement {
    final Object[] values = new Object[5]; final SQLiteDatabase db;
    SQLitePreparedStatement(SQLiteDatabase db) { this.db=db; }
    void bindByteBuffer(int i, NativeByteBuffer b) { values[i-1]=b; }
    void bindInteger(int i, int value) { values[i-1]=value; }
    void bindLong(int i, long value) { values[i-1]=value; }
    void step() { db.rows.put(((Number)values[2]).longValue(), values.clone()); }
    void dispose() {}
}
class SQLiteDatabase {
    final HashMap<Long,Object[]> rows = new HashMap<>();
    SQLitePreparedStatement executeFast(String sql) { return new SQLitePreparedStatement(this); }
}
class MessagesStorage { final SQLiteDatabase db=new SQLiteDatabase(); Queue getStorageQueue() { return new Queue(); } SQLiteDatabase getDatabase() { return db; } }
class NotificationCenter { static int onDownloadingFilesChanged=1; void postNotificationName(int kind) {} }
class DownloadController {
    final ArrayList<MessageObject> downloadingFiles=new ArrayList<>(), recentDownloadingFiles=new ArrayList<>();
    final HashMap<Integer,MessageObject> unviewedDownloads=new HashMap<>();
    long lastDownloadDate; int downloadListGeneration;
    int reloads; void loadDownloadingFiles() { reloads++; }
    final MessagesStorage storage=new MessagesStorage();
    MessagesStorage getMessagesStorage() { return storage; } NotificationCenter getNotificationCenter() { return new NotificationCenter(); }
    %METHODS%
}
public class DownloadTaskDatesRegression {
    static void check(boolean ok, String text) { if(!ok) throw new AssertionError(text); }
    public static void main(String[] args) {
        DownloadController c=new DownloadController();
        MessageObject older=new MessageObject(1), newer=new MessageObject(2);
        c.startDownloadFile(older.getDocument(),older);
        c.startDownloadFile(newer.getDocument(),newer);
        check(c.downloadingFiles.get(0)==newer && newer.downloadListDate>older.downloadListDate,"newest task leads even inside the same millisecond");
        Object[] row=c.storage.db.rows.get(1L);
        check(((Number)row[3]).intValue()==0 && ((Number)row[4]).longValue()==older.downloadListDate,"database stores state and task date in their distinct columns");
        long firstDate=older.downloadListDate;
        c.startDownloadFile(older.getDocument(),older);
        check(older.downloadListDate==firstDate && c.downloadingFiles.get(0)==newer,"background priority/read refresh must not make an old task newest");
        MessageObject restoredCopy=new MessageObject(1);
        c.startDownloadFile(restoredCopy.getDocument(),restoredCopy,true);
        check(c.downloadingFiles.get(0)==older && older.downloadListDate>newer.downloadListDate,"resuming an existing task moves its canonical record to the front");
        check(restoredCopy.downloadListDate==older.downloadListDate,"new message wrapper receives the canonical task date");
        row=c.storage.db.rows.get(1L);
        check(((Number)row[4]).longValue()==older.downloadListDate,"resume date is persisted for restart");
        c.downloadingFiles.remove(older); c.recentDownloadingFiles.add(older);
        c.startDownloadFile(restoredCopy.getDocument(),restoredCopy,true);
        check(c.recentDownloadingFiles.isEmpty() && c.downloadingFiles.get(0)==restoredCopy,"redownloading a completed task returns it to current tasks");
        int staleGeneration=c.downloadListGeneration;
        ArrayList<MessageObject> stale=new ArrayList<>(c.downloadingFiles);
        MessageObject latest=new MessageObject(3);
        c.startDownloadFile(latest.getDocument(),latest,true);
        c.applyDownloadingFiles(staleGeneration,stale,new ArrayList<>(),stale);
        check(c.downloadingFiles.get(0)==latest && c.reloads==1,"old startup query cannot overwrite newly requested tasks and must refresh from storage");
        System.out.println("Download task date checks passed");
    }
}
"""
def fixture():
    source=(ROOT/"src/main/java/org/telegram/messenger/DownloadController.java").read_text(encoding="utf-8")
    signatures=("private long nextDownloadDate()", "private void saveDownloadingFile(", "private void applyDownloadingFiles(", "public void startDownloadFile(TLRPC.Document document, MessageObject parentObject)", "public void startDownloadFile(TLRPC.Document document, MessageObject parentObject, boolean markRecent)")
    return FIXTURE.replace("%METHODS%", "\n".join(method(source,s).replace("private void applyDownloadingFiles", "void applyDownloadingFiles", 1) for s in signatures))
class DownloadTaskDatesTest(unittest.TestCase):
    def test_task_dates_survive_resume_and_persistence(self):
        with tempfile.TemporaryDirectory(prefix="tg-task-dates-") as directory:
            folder=Path(directory); java=folder/"DownloadTaskDatesRegression.java"; java.write_text(fixture(),encoding="utf-8")
            result=subprocess.run(["javac","-encoding","UTF-8","-d",str(folder),str(java)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            result=subprocess.run(["java","-cp",str(folder),"DownloadTaskDatesRegression"],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
if __name__=="__main__": unittest.main()
