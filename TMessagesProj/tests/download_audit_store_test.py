"""Persistent download audit behavior. Fixtures are assembled only when compilation is disabled."""
from pathlib import Path
import subprocess
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]

def fixture():
    source=(ROOT/'src/main/java/org/telegram/custom/download/DownloadAuditFileStore.java').read_text(encoding='utf-8').replace('package org.telegram.custom.download;', '').replace('public final class DownloadAuditFileStore','final class DownloadAuditFileStore',1)
    return source+r'''
public class DownloadAuditStoreRegression {
    static void check(boolean b,String m){if(!b)throw new AssertionError(m);}
    public static void main(String[] args)throws Exception {
        File dir=java.nio.file.Files.createTempDirectory("audit-store-").toFile();
        DownloadAuditFileStore store=new DownloadAuditFileStore(dir,128,3);
        store.append("2026 D TgDownloadAudit before_seek="+"a".repeat(50));
        store.append("2026 W TgDownloadAudit anomaly code=target_wait offset=4096");
        store.append("2026 I TgDownloadAudit anomaly_recovered code=target_wait");
        File export=new File(dir,"snapshot.txt");store.export(export,"test header");
        String text=java.nio.file.Files.readString(export.toPath());
        check(text.contains("before_seek")&&text.contains("anomaly code=target_wait")&&text.contains("anomaly_recovered"),"all before/anomaly/after markers must survive rotation");
        check(text.indexOf("before_seek")<text.indexOf("anomaly code=target_wait")&&text.indexOf("anomaly code=target_wait")<text.indexOf("anomaly_recovered"),"rotation must export before/anomaly/after in chronological order");
        var summary=store.summary();
        check(summary.anomalies==1&&summary.recent.contains("target_wait"),"warnings must be counted separately from recovery and preview the cause");
        store=new DownloadAuditFileStore(dir,128,3);
        check(store.summary().anomalies==1,"restarting must preserve anomaly history");
        for(int i=0;i<20;i++)store.append("2026 D TgDownloadAudit step="+i+" "+"x".repeat(65));
        check(store.summary().bytes<=384,"retained logs must stay within the disk bound");
        check(java.nio.file.Files.readString(export.toPath()).equals(text),"later writes and rotations must not alter a shared snapshot");
        File latest=new File(dir,"latest.txt");store.export(latest,"header");
        String recent=java.nio.file.Files.readString(latest.toPath());
        check(recent.contains("step=19")&&!recent.contains("step=0 "),"rotation must retain the newest context");
        store.clear();check(store.summary().bytes==0&&store.summary().anomalies==0,"clear must reset retained records");
        store.append("2026 W TgDownloadAudit anomaly code=request_slow\nforged second line");
        File single=new File(dir,"single.txt");store.export(single,"");
        check(java.nio.file.Files.readAllLines(single.toPath()).size()==1,"message newlines must not forge log records");
        store.append("z".repeat(1000));check(store.summary().bytes<=384,"an oversized record must not exceed the rotation bound");
        System.out.println("Download audit store regression checks passed");
    }
}
'''


def recorder_fixture():
    source=(ROOT/'src/main/java/org/telegram/custom/download/DownloadAuditRecorder.java').read_text(encoding='utf-8')
    source='\n'.join(line for line in source.splitlines() if not line.startswith(('package ', 'import '))).replace('public final class DownloadAuditRecorder','final class DownloadAuditRecorder',1)
    store=fixture().split('public class DownloadAuditStoreRegression')[0]
    return 'import java.text.SimpleDateFormat;\nimport java.util.*;\n'+store+r'''
class SystemClock {static long elapsedRealtime(){return 10000;}}
class Process {static final int THREAD_PRIORITY_BACKGROUND=10;static int myPid(){return 123;}}
class Build {static final String MANUFACTURER="test",MODEL="test";static class VERSION {static final String RELEASE="test";static final int SDK_INT=30;}}
class Log {static void w(String t,String m){}}
class BuildVars {static final String BUILD_VERSION_STRING="test-version";}
class DownloadTrafficAudit {static final String TAG="TgDownloadAudit";}
class AndroidUtilities {static void runOnUIThread(Runnable r){r.run();}}
class ApplicationLoader {
    static TestContext applicationContext;
    static String getApplicationId(){return "test.app";}
    static class TestContext {File directory;TestContext(File d){directory=d;}File getFilesDir(){return directory;}}
}
class DispatchQueue {
    static final ArrayDeque<Runnable> tasks=new ArrayDeque<>();
    DispatchQueue(String name,boolean start,int priority){}
    boolean postRunnable(Runnable r){tasks.addLast(r);return true;}
    static void runAll(){int count=0;while(!tasks.isEmpty()){if(++count>10000)throw new AssertionError("unbounded queue");tasks.removeFirst().run();}}
}
'''+source+r'''
public class DownloadAuditRecorderRegression {
    static void check(boolean b,String m){if(!b)throw new AssertionError(m);}
    static DownloadAuditFileStore.Summary summary;static String error;static File exported;
    public static void main(String[] args)throws Exception {
        File dir=java.nio.file.Files.createTempDirectory("audit-recorder-").toFile();
        ApplicationLoader.applicationContext=new ApplicationLoader.TestContext(dir);
        File blocked=new File(dir,"download_audit");java.nio.file.Files.writeString(blocked.toPath(),"not a directory");
        DownloadAuditRecorder.record('W',"anomaly code=first_failure");
        DownloadAuditRecorder.getSummary((s,e)->{summary=s;error=e;});DispatchQueue.runAll();
        check(error!=null,"failed writes must remain visible across empty/manual drains");
        DownloadAuditRecorder.export((f,e)->{exported=f;error=e;});DispatchQueue.runAll();
        check(exported!=null&&error==null,"a recording failure must not prevent sharing available diagnostic context");
        String failedText=java.nio.file.Files.readString(exported.toPath());
        check(failedText.contains("Recording warning:")&&failedText.contains("Pending records potentially lost (upper bound):"),"a partial diagnostic export must disclose the recording failure and missing records");
        check(blocked.delete(),"test filesystem should be writable");
        DownloadAuditRecorder.record('D',"before_seek offset=4096");
        DownloadAuditRecorder.record('W',"anomaly code=target_wait offset=4096");
        DownloadAuditRecorder.record('I',"anomaly_recovered code=target_wait");
        DownloadAuditRecorder.getSummary((s,e)->{summary=s;error=e;});DispatchQueue.runAll();
        check(error==null&&summary.anomalies==1,"successful writes must recover storage and retain actual anomaly count");
        DownloadAuditRecorder.export((f,e)->{exported=f;error=e;});DispatchQueue.runAll();
        check(error==null&&exported!=null,"recorded logs must be shareable");
        String text=java.nio.file.Files.readString(exported.toPath());
        check(text.contains("recorder_gap")&&text.contains("App: test.app test-version"),"export must expose recording gaps and application metadata");
        check(text.contains("before_seek")&&text.contains("anomaly code=target_wait")&&text.contains("anomaly_recovered"),"queued context markers must all be present before comparing order");
        check(text.indexOf("before_seek")<text.indexOf("anomaly code=target_wait")&&text.indexOf("anomaly code=target_wait")<text.indexOf("anomaly_recovered"),"queued records must reach export in event order");
        DownloadAuditRecorder.record('D',"later_event");DispatchQueue.runAll();
        check(java.nio.file.Files.readString(exported.toPath()).equals(text),"future records must not mutate a shared attachment");
        for(int i=0;i<400;i++)DownloadAuditRecorder.record('D',"burst="+i);
        check(DispatchQueue.tasks.size()==1,"a producer burst must schedule bounded drain work");
        DownloadAuditRecorder.export((f,e)->{exported=f;error=e;});DispatchQueue.runAll();
        text=java.nio.file.Files.readString(exported.toPath());
        check(text.indexOf("burst=255")>=0&&text.lastIndexOf("recorder_gap")>text.indexOf("burst=255"),"the flush-time gap marker must follow retained events");
        check(text.contains("maxLostRecords=144"),"overflow must be explicit rather than silently losing diagnostic context");
        for(int i=0;i<7;i++){DownloadAuditRecorder.export((f,e)->{exported=f;error=e;});DispatchQueue.runAll();check(error==null,"repeated export must succeed");}
        check(exported.getParentFile().listFiles().length<=5,"repeated shares must not create unbounded export files");
        DownloadAuditRecorder.clear((ok,e)->check(ok&&e==null,"clear should succeed"));DispatchQueue.runAll();
        DownloadAuditRecorder.getSummary((s,e)->{summary=s;error=e;});DispatchQueue.runAll();
        check(summary.bytes==0&&summary.anomalies==0,"clear and subsequent summary must see the same ordered state");
        DownloadAuditRecorder.export((f,e)->{exported=f;error=e;});DispatchQueue.runAll();
        check(exported!=null&&error==null&&java.nio.file.Files.readString(exported.toPath()).contains("App: test.app"),"empty logs must still allow exporting application and device diagnostics");
        System.out.println("Download audit recorder regression checks passed");
    }
}
'''

class DownloadAuditStoreTest(unittest.TestCase):
    def test_async_fault_recovery_pending_flush_and_queue_bounds(self):
        self.run_fixture("DownloadAuditRecorderRegression",recorder_fixture())
    def test_retention_restart_summary_and_stable_share(self):
        self.run_fixture("DownloadAuditStoreRegression",fixture())
    def run_fixture(self,name,source):
        with tempfile.TemporaryDirectory(prefix='tg-audit-store-') as directory:
            folder=Path(directory);java=folder/(name+'.java');java.write_text(source,encoding='utf-8')
            result=subprocess.run(['javac','-encoding','UTF-8','-d',str(folder),str(java)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            result=subprocess.run(['java','-cp',str(folder),name],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
if __name__=='__main__':unittest.main()
