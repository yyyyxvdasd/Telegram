"""Download deletion removes complete + partial files without deleting unrelated resources.

Requires Python/JDK to execute. Codex does not execute it when compilation is disabled.
"""
from pathlib import Path
import subprocess
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]
def method(source,signature):
    start=source.index(signature); end=source.index("{",start)+1; depth=1
    while depth: depth+=(source[end]=="{")-(source[end]=="}"); end+=1
    return source[start:end]
FIXTURE=r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.concurrent.CountDownLatch;
class TLRPC { static class Document { String localPath; } }
class TextUtils { static boolean isEmpty(String value){return value==null||value.isEmpty();} }
class FileLog { static int errors; static void e(Exception e){errors++;} }
class DownloadTrafficAudit { static void event(String k,int a,String f,String d){} }
class CacheModel { static class FileInfo { final File file; FileInfo(File file){this.file=file;} } }
class SQLiteCursor {
    final boolean original; final SQLiteDatabase database;
    SQLiteCursor(boolean original, SQLiteDatabase database){this.original=original;this.database=database;}
    boolean next(){return original;} int intValue(int i){return 1;}
    void dispose(){database.disposed++;}
}
class SQLiteDatabase {
    final HashSet<String> originals=new HashSet<>(); boolean failQuery; int disposed;
    SQLiteCursor queryFinalized(String sql,Object... args) {
        if(failQuery)throw new IllegalStateException("query failure");
        if(!sql.equals("SELECT flags FROM paths WHERE path = ?")||args.length!=1)throw new AssertionError("path must be bound, including apostrophes");
        return new SQLiteCursor(originals.contains((String)args[0]),this);
    }
}
class FilePathDatabase {
    static final int FLAG_LOCALLY_CREATED=1;
    final SQLiteDatabase database=new SQLiteDatabase();
    final HashSet<String> originals=database.originals;
    final ArrayList<CacheModel.FileInfo> removed=new ArrayList<>();
    boolean failInit;
    void ensureDatabaseCreated(){if(failInit)throw new IllegalStateException("initialization failure");}
    void postRunnable(Runnable runnable){runnable.run();}
    %OWNERSHIP_METHOD%
    void removeFiles(List<CacheModel.FileInfo> files){removed.addAll(files);}
}
class FileLoader {
    static final int MEDIA_DIR_IMAGE=0,MEDIA_DIR_AUDIO=1,MEDIA_DIR_VIDEO=2,MEDIA_DIR_DOCUMENT=3,MEDIA_DIR_CACHE=4;
    static final HashMap<Integer,File> dirs=new HashMap<>(); static File internal;
    int currentAccount; File mapped; String name;
    final FilePathDatabase database=new FilePathDatabase();
    static File getDirectory(int type){return dirs.get(type);} static File getInternalCacheDir(){return internal;}
    File getPathToAttach(TLRPC.Document doc,boolean cache){return cache?new File(getDirectory(MEDIA_DIR_CACHE),name):mapped;}
    FilePathDatabase getFileDatabase(){return database;}
    %METHODS%
    ArrayList<File> files(String name,TLRPC.Document doc){return getDownloadCacheFiles(name,doc);}
    int delete(ArrayList<File> files){return deleteDownloadCacheFiles(files);}
}
public class DeleteDownloadCacheRegression {
    static void check(boolean v,String s){if(!v)throw new AssertionError(s);}
    static void write(File file) throws Exception { Files.createDirectories(file.toPath().getParent()); Files.write(file.toPath(),new byte[]{1,2,3}); }
    public static void main(String[] args)throws Exception{
        Path base=Files.createTempDirectory("tg-delete-cache-");
        try{
            for(int type=0;type<=4;type++) FileLoader.dirs.put(type,base.resolve("dir"+type).toFile());
            FileLoader.internal=base.resolve("internal").toFile();
            FileLoader loader=new FileLoader(); loader.name="5_123.mp4"; loader.mapped=base.resolve("custom/video name.mp4").toFile();
            TLRPC.Document doc=new TLRPC.Document();
            ArrayList<File> files=loader.files(loader.name,doc);
            File qualityThumb=new File(FileLoader.getDirectory(4),"q_5_123.jpg");
            check(files.contains(qualityThumb),"actual ImageLoader quality thumbnail must be collected");
            for(File file:files) write(file);
            File similar=new File(FileLoader.getDirectory(4),"5_1234.temp"); write(similar);
            File localOriginal=base.resolve("original/Camera's video.mp4").toFile(); write(localOriginal);
            loader.database.originals.add(localOriginal.getPath()); files.add(localOriginal);
            check(loader.delete(files)==0,"all app download artifacts should delete successfully");
            for(File file:files) check(file.equals(localOriginal)||!file.exists(),"complete, encrypted, partial, preload, range and IV files must disappear: "+file);
            check(similar.exists()&&localOriginal.exists(),"similar filenames and locally created originals must remain intact");
            check(loader.database.removed.size()>0,"deleted file metadata is invalidated");
            check(loader.database.database.disposed>0,"ownership query cursors must be disposed");
            loader.database.database.failQuery=true;
            check(loader.database.isLocallyCreated(localOriginal.toString()),"database query failure must preserve originals");
            loader.database.database.failQuery=false; loader.database.failInit=true;
            check(loader.database.isLocallyCreated(localOriginal.toString()),"database initialization failure must preserve files and release waiters");
            loader.database.failInit=false;
            Thread.currentThread().interrupt();
            check(loader.database.isLocallyCreated(similar.toString()),"interrupted ownership lookup must preserve the file");
            check(Thread.interrupted(),"interruption status must be restored");
            doc.localPath=localOriginal.toString();
            check(!loader.files(loader.name,doc).contains(loader.mapped),"local-source document path must not be included as a downloaded copy");
            check(loader.delete(loader.files(loader.name,doc))==0,"deleting a completed task with no operation or files remains safe");
            System.out.println("Download cache deletion checks passed");
        }finally{
            try(var paths=Files.walk(base)){paths.sorted(Comparator.reverseOrder()).forEach(path->{try{Files.deleteIfExists(path);}catch(IOException e){throw new RuntimeException(e);}});}
        }
    }
}
"""
def fixture():
    source=(ROOT/"src/main/java/org/telegram/messenger/FileLoader.java").read_text(encoding="utf-8")
    methods="\n".join(method(source,s) for s in ("private ArrayList<File> getDownloadCacheFiles(","private int deleteDownloadCacheFiles("))
    ownership=(ROOT/"src/main/java/org/telegram/messenger/FilePathDatabase.java").read_text(encoding="utf-8")
    return FIXTURE.replace("%METHODS%",methods).replace("%OWNERSHIP_METHOD%",method(ownership,"public boolean isLocallyCreated("))

PIPELINE_FIXTURE=r"""
import java.io.*;
import java.util.*;
import java.util.concurrent.ConcurrentHashMap;
class Queue {
    final ArrayDeque<Runnable> jobs=new ArrayDeque<>();
    void postRunnable(Runnable runnable){jobs.add(runnable);}
    void cancelRunnable(Runnable runnable){jobs.remove(runnable);}
    void drain(){while(!jobs.isEmpty())jobs.remove().run();}
}
class Utilities {static final Queue stageQueue=new Queue();}
class TLRPC {static class Document {} static class FileLocation {}}
class SecureDocument {} class WebFile {}
class TextUtils {static boolean isEmpty(String value){return value==null||value.isEmpty();}}
class DownloadTrafficAudit {static void event(String k,int a,String f,String d){}}
class AndroidUtilities {static void runOnUIThread(Runnable runnable){runnable.run();}}
class NotificationCenter {static final int onDownloadingFilesChanged=1;void postNotificationName(int n){}}
class OperationQueue {
    int removed,cancelled;
    void remove(FileLoadOperation operation){removed++;}
    void cancel(FileLoadOperation operation){cancelled++;}
}
class FileLoadOperation {
    static final Queue filesQueue=new Queue(); final OperationQueue queue=new OperationQueue();
    boolean cancelledByUser,paused,closed,requestsCancelled;
    OperationQueue getQueue(){return queue;}
    ArrayList<File> getFilesForDeletion(){return new ArrayList<>();}
    void cancelRequests(Runnable callback){if(callback!=null)throw new AssertionError("late requests must be discarded immediately");requestsCancelled=true;}
    void onFail(boolean increment,int state){if(!requestsCancelled)throw new AssertionError("cancel requests before closing streams");closed=true;}
    %CANCEL_OPERATION%
}
class LoadOperationUIObject {Runnable loadInternalRunnable;}
class FileLoader {
    static final FileLoader[] Instance=new FileLoader[1]; static final Queue fileLoaderQueue=new Queue();
    final ConcurrentHashMap<String,Integer> pendingFileDeletions=new ConcurrentHashMap<>();
    final HashMap<String,LoadOperationUIObject> loadOperationPathsUI=new HashMap<>();
    final HashMap<String,FileLoadOperation> loadOperationPaths=new HashMap<>();
    int currentAccount,cleaned,rechecks; FileLoadOperation operationBeingDeleted;
    static String getAttachFileName(Object value){return "5_123.mp4";}
    static String getAttachFileName(Object value,String ext){return "5_123.mp4";}
    NotificationCenter getNotificationCenter(){return new NotificationCenter();}
    void recheckDownloadQueues(){if(isFileDeletionPending(0,"5_123.mp4"))throw new AssertionError("do not resume while a deletion remains");rechecks++;}
    ArrayList<File> getDownloadCacheFiles(String name,TLRPC.Document document){return new ArrayList<>();}
    int deleteDownloadCacheFiles(ArrayList<File> files){cleaned++;return 0;}
    static void stopRetainedDownloadTargetForUser(int account,String file) {}
    void cancel(boolean delete){cancelLoadFile(null,null,null,null,null,"5_123.mp4",delete);}
    %CANCEL_LOADER%
    %PENDING%
}
public class DeleteDownloadPipelineRegression {
    static void check(boolean ok,String message){if(!ok)throw new AssertionError(message);}
    public static void main(String[] args){
        FileLoader loader=new FileLoader(); FileLoader.Instance[0]=loader;
        FileLoadOperation operation=new FileLoadOperation(); loader.loadOperationPaths.put("5_123.mp4",operation);
        loader.cancel(true);
        check(FileLoader.isFileDeletionPending(0,"5_123.mp4"),"new requests must be blocked immediately");
        FileLoader.fileLoaderQueue.drain();
        check(operation.cancelledByUser&&operation.paused,"old operation cannot resume while stage cancellation waits");
        check(operation.queue.removed==1&&operation.queue.cancelled==0,"delete uses terminal cancellation rather than pause");
        loader.cancel(true); FileLoader.fileLoaderQueue.drain();
        // The second delete has no registered operation, so its disk job can finish first.
        FileLoadOperation.filesQueue.drain(); FileLoader.fileLoaderQueue.drain();
        check(loader.cleaned==1&&FileLoader.isFileDeletionPending(0,"5_123.mp4"),"overlapping delete must not release the first delete's gate");
        check(loader.rechecks==0,"no early queue restart after the second delete");
        Utilities.stageQueue.drain();
        check(operation.closed&&operation.requestsCancelled,"active write streams must close before disk cleanup");
        FileLoadOperation.filesQueue.drain(); FileLoader.fileLoaderQueue.drain();
        check(loader.cleaned==2&&!FileLoader.isFileDeletionPending(0,"5_123.mp4"),"all cleanups release the gate");
        check(loader.rechecks==1,"resume downloads only when the final cleanup completes");
        FileLoadOperation ordinary=new FileLoadOperation();loader.loadOperationPaths.put("5_123.mp4",ordinary);
        loader.cancel(false);FileLoader.fileLoaderQueue.drain();
        check(ordinary.queue.cancelled==1&&loader.cleaned==2,"ordinary pause/cancel must retain partial caches");
        check(!FileLoader.isFileDeletionPending(0,"5_123.mp4"),"ordinary cancellation must not create deletion gates");
        System.out.println("Download deletion ordering checks passed");
    }
}
"""
def pipeline_fixture():
    loader=(ROOT/"src/main/java/org/telegram/messenger/FileLoader.java").read_text(encoding="utf-8")
    operation=(ROOT/"src/main/java/org/telegram/messenger/FileLoadOperation.java").read_text(encoding="utf-8")
    return (PIPELINE_FIXTURE.replace("%CANCEL_LOADER%",method(loader,"private void cancelLoadFile("))
            .replace("%PENDING%",method(loader,"public static boolean isFileDeletionPending("))
            .replace("%CANCEL_OPERATION%",method(operation,"public void cancelAndDelete(")))

class DeleteDownloadCacheTest(unittest.TestCase):
    def test_overlapping_deletions_wait_for_all_cleanup_jobs(self):
        self.run_fixture("DeleteDownloadPipelineRegression",pipeline_fixture())
    def test_delete_cleans_all_download_artifacts(self):
        self.run_fixture("DeleteDownloadCacheRegression",fixture())
    def run_fixture(self,name,source):
        with tempfile.TemporaryDirectory(prefix="tg-delete-regression-") as directory:
            folder=Path(directory); java=folder/(name+".java"); java.write_text(source,encoding="utf-8")
            result=subprocess.run(["javac","-encoding","UTF-8","-d",str(folder),str(java)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            result=subprocess.run(["java","-cp",str(folder),name],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
if __name__=="__main__":unittest.main()
