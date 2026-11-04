"""Anomaly diagnostics regressions. Java fixtures are not executed when compilation is disabled."""
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]

def detector_source():
    return (ROOT/'src/main/java/org/telegram/custom/download/DownloadAnomalyDetector.java').read_text(encoding='utf-8').replace('package org.telegram.custom.download;', '').replace('public final class DownloadAnomalyDetector','final class DownloadAnomalyDetector',1)

def fixture():
    return detector_source()+r'''
public class DownloadAnomalyRegression {
    static void check(boolean ok,String message){if(!ok)throw new AssertionError(message);}
    static boolean has(java.util.List<DownloadAnomalyDetector.Signal> signals,String code,boolean recovered){for(var s:signals)if(s.code.equals(code)&&s.recovered==recovered)return true;return false;}
    static DownloadAnomalyDetector.Snapshot video(){var s=new DownloadAnomalyDetector.Snapshot();s.video=true;s.running=true;s.allowed=true;s.buffering=true;s.missing=true;s.offset=1000;return s;}
    public static void main(String[] args){
        var detector=new DownloadAnomalyDetector();var s=video();
        detector.sample(0,s);
        check(!has(detector.sample(1999,s),"no_requests",false),"normal short waits must not be flagged");
        check(has(detector.sample(2000,s),"no_requests",false),"a missing target with no scheduled request must be visible");
        var atThree=detector.sample(3000,s);
        check(!has(atThree,"no_requests",false)&&has(atThree,"target_wait",false),"repeated warnings are throttled while a target wait is classified");
        s.requests=1;s.oldestRequestAgeMs=4000;
        var signals=detector.sample(4000,s);
        check(has(signals,"no_requests",true)&&has(signals,"request_slow",false),"records must distinguish missing requests from a slow response");
        s.bytes=131072;s.missing=false;s.buffering=false;s.oldestRequestAgeMs=0;
        signals=detector.sample(5000,s);
        check(has(signals,"target_wait",true)&&has(signals,"request_slow",true),"recovery must be recorded when data arrives");
        s.requests=0;s.missing=true;s.buffering=true;detector.sample(6000,s);
        check(!has(detector.sample(8000,s),"no_requests",false),"new episodes must respect per-code cooldown");
        detector.sample(11000,s);detector.sample(14000,s);
        check(has(detector.sample(17000,s),"no_requests",false),"a continuing problem becomes visible again after cooldown");
        s.epoch++;s.readPending=true;detector.sample(18000,s);
        signals=detector.sample(21000,s);
        check(has(signals,"read_gate_wait",false)&&!has(signals,"target_wait",false),"pending actual-read admission must not be confused with a missing payload");
        s.epoch++;s.readPending=false;s.paused=true;detector.sample(22000,s);
        check(detector.sample(40000,s).isEmpty(),"intentional pause must not accumulate false playback/network stalls");
        s.paused=false;s.allowed=false;s.requests=1;detector.sample(41000,s);
        check(has(detector.sample(43000,s),"disallowed_inflight",false),"competing requests must be detected even on paused/noncurrent operations");
        s.epoch++;s.allowed=true;s.paused=false;s.referenceRefreshing=true;detector.sample(44000,s);
        signals=detector.sample(47000,s);
        check(has(signals,"reference_wait",false)&&!has(signals,"download_stalled",false),"reference refresh has its own cause rather than a network-stall diagnosis");
        s.epoch++;s.referenceRefreshing=false;s.buffering=true;s.missing=true;s.requests=1;s.bytes=0;detector.sample(48000,s);
        signals=detector.sample(53000,s);
        check(has(signals,"download_stalled",false)&&has(signals,"buffering_long",false),"long no-progress waits must preserve both transport and player symptoms");
        s.epoch++;s.offset=2000;s.bytes=262144;signals=detector.sample(54000,s);
        check(!has(signals,"target_wait",false)&&!has(signals,"download_stalled",false),"a new seek starts a fresh observation");
        var cached=new DownloadAnomalyDetector();var c=video();c.missing=false;c.buffering=false;
        cached.sample(0,c);check(cached.sample(30000,c).isEmpty(),"cached playback with no network is normal");
        var absent=new DownloadAnomalyDetector();var n=video();n.running=false;n.noOperation=true;
        absent.sample(0,n);check(has(absent.sample(5000,n),"buffering_without_operation",false),"decoder/cache-only buffering without any transfer must be distinguishable");
        var resumed=new DownloadAnomalyDetector();var r=video();r.requests=1;resumed.sample(0,r);resumed.sample(4000,r);
        r.oldestRequestAgeMs=100;signals=resumed.sample(30000,r);
        check(!has(signals,"download_stalled",false)&&!has(signals,"target_wait",false),"a sampling gap must reset observation duration for newly resumed requests");
        r.oldestRequestAgeMs=8000;signals=resumed.sample(31000,r);
        check(has(signals,"request_slow",false),"an actual old request must remain visible after a sampling gap");
        var idle=new DownloadAnomalyDetector();var i=video();i.buffering=false;i.missing=false;idle.sample(0,i);idle.sample(5000,i);i.requests=1;
        check(!has(idle.sample(6000,i),"download_stalled",false),"newly scheduled requests must not inherit idle time as a stall");
        check(DownloadAnomalyDetector.isDiscardBurst(2097152,8388608),"a large quarter of wasted traffic must be visible");
        check(!DownloadAnomalyDetector.isDiscardBurst(1048576,1048576)&&!DownloadAnomalyDetector.isDiscardBurst(2097152,10485760),"small tails and low discard ratios must not flood warnings");
        System.out.println("Download anomaly detector checks passed");
    }
}
'''


def operation_fixture():
    method=runpy.run_path(str(ROOT/'tests/seek_scheduling_test.py'))['method']
    op=(ROOT/'src/main/java/org/telegram/messenger/FileLoadOperation.java').read_text(encoding='utf-8')
    audit=(ROOT/'src/main/java/org/telegram/custom/download/DownloadTrafficAudit.java').read_text(encoding='utf-8')
    template=r'''
class FileLoader {
    static boolean allowed=true,video=true,buffering=true;
    static boolean isCurrentVideoDownload(int a,String file){return video;}
    static boolean isDownloadAllowed(int a,String file){return allowed;}
    static boolean isVideoPlaybackBuffering(int a,String file){return buffering;}
}
class DownloadTrafficAudit {
    static final List<String> records=new ArrayList<>();static boolean isWatching(){return true;}
    static void anomaly(String code,int a,String file,String detail){records.add("warning "+code+" "+detail);}
    static void recovered(String code,int a,String file,String detail){records.add("recovered "+code+" "+detail);}
    %SAFE_ERROR%
}
class TLRPC {static class TL_error {int code;String text;TL_error(int c,String t){code=c;text=t;}}}
class android {static class os {static class SystemClock {static long elapsedRealtime(){return 10000;}}}}
class FileLoadOperation {
    static final int stateDownloading=1;int state=1,currentAccount,playbackSeekSerial;
    boolean started=true,cancelledByUser,paused,requestingReference,reuploadingCdn,readPending,missing=true;
    long downloadedBytes,totalBytesCount=1048576,playbackStreamOffset=4096;
    Object playbackStream=new Object(),notLoadedBytesRanges=new Object();
    DownloadAnomalyDetector anomalyDetector;
    static class RequestInfo {boolean cancelled,cancelling;long benchmarkSentAt=100,offset=4096;int chunkSize=131072,requestToken=11,connectionType=2;RequestTiming requestTiming=new RequestTiming(100); }
    final List<RequestInfo> requestInfos=new ArrayList<>(),delayedRequestInfos=new ArrayList<>();
    String getFileName(){return "5_123.mp4";}String getDownloadAuditState(){return "op=fixture requests="+requestInfos.size();}
    String getDownloadBenchmarkContext(){return "0_wifi_5_direct";}
    boolean isPlaybackReadPending(){return readPending;}
    long getDownloadedLengthFromOffsetInternal(Object ranges,long offset,long length){return missing?0:length;}
    %COLLECTOR%
    %TIMING_SUMMARY%
    %REQUEST_ERROR%
    void recordError(RequestInfo info,TLRPC.TL_error error){auditRequestError(info,error);}
}
public class DownloadAnomalySnapshotRegression {
    static void check(boolean ok,String message){if(!ok)throw new AssertionError(message);}
    static boolean contains(String value){for(String s:DownloadTrafficAudit.records)if(s.contains(value))return true;return false;}
    public static void main(String[] args){
        var op=new FileLoadOperation();var request=new FileLoadOperation.RequestInfo();request.requestTiming.dispatched(200);op.requestInfos.add(request);
        op.auditDownloadAnomalies(1000);op.auditDownloadAnomalies(5000);
        check(contains("warning request_slow")&&contains("targetRequestMs=4900")&&contains("context=0_wifi_5_direct")&&contains("readOffset=4096"),"actual operation collector must preserve target age, offset and network context");
        check(contains("targetTiming=")&&contains("token=11 connection=2 phase=await_response")&&contains("nativeQueueMs=100"),"actual snapshot must connect a slow current target to its native phase and download connection");
        op.requestInfos.clear();op.downloadedBytes=131072;op.missing=false;FileLoader.buffering=false;
        op.auditDownloadAnomalies(6000);
        check(contains("recovered target_wait")&&contains("recovered request_slow"),"collector must report data/player recovery");
        FileLoader.allowed=false;op.paused=true;op.requestInfos.add(request);
        op.auditDownloadAnomalies(7000);op.auditDownloadAnomalies(10000);
        check(contains("warning disallowed_inflight")&&contains("allowed=false"),"a non-admitted operation retaining requests must be visible");
        check(op.requestInfos.size()==1&&op.requestInfos.get(0)==request&&op.paused,"diagnostics must not cancel or modify requests");
        FileLoader.allowed=true;FileLoader.buffering=true;op.paused=false;op.playbackSeekSerial++;op.playbackStream=null;
        op.auditDownloadAnomalies(11000);op.auditDownloadAnomalies(15000);
        check(contains("warning read_gate_wait"),"no actual read binding must get a distinct diagnostic");
        check(DownloadTrafficAudit.safeErrorName("FILE_REFERENCE_EXPIRED").equals("FILE_REFERENCE_EXPIRED"),"symbolic failure reason must survive");
        check(DownloadTrafficAudit.safeErrorName("https://host/path?token=secret").equals("NON_SYMBOLIC_ERROR"),"arbitrary server text and URLs must not enter shared logs");
        check(DownloadTrafficAudit.safeErrorName("A".repeat(97)).equals("NON_SYMBOLIC_ERROR"),"error symbols must remain bounded");
        int before=DownloadTrafficAudit.records.size();
        op.recordError(request,new TLRPC.TL_error(-2000,"CANCELLED_REQUEST"));
        check(DownloadTrafficAudit.records.size()==before,"normal native queued-request cancellation must not be logged as an anomaly");
        op.recordError(request,new TLRPC.TL_error(400,"FILE_REFERENCE_EXPIRED"));
        check(contains("warning request_error_FILE_REFERENCE_EXPIRED"),"real RPC failures must still be logged");
        System.out.println("Download anomaly snapshot checks passed");
    }
}
'''
    timing=runpy.run_path(str(ROOT/'tests/request_timing_test.py'))['timing_source']()
    return detector_source()+timing+template.replace('%TIMING_SUMMARY%',method(op,'private String getRequestTimingAudit(')).replace('%COLLECTOR%',method(op,'public void auditDownloadAnomalies(')).replace('%SAFE_ERROR%',method(audit,'public static String safeErrorName(')).replace('%REQUEST_ERROR%',method(op,'private void auditRequestError('))

class DownloadAnomalyTest(unittest.TestCase):
    def test_operation_snapshot_preserves_context_without_changing_requests(self):
        self.run_fixture("DownloadAnomalySnapshotRegression",operation_fixture())
    def test_classifier_cooldown_recovery_and_expected_waits(self):
        self.run_fixture("DownloadAnomalyRegression",fixture())
    def run_fixture(self,name,source):
        with tempfile.TemporaryDirectory(prefix='tg-anomaly-') as directory:
            folder=Path(directory);java=folder/(name+'.java');java.write_text(source,encoding='utf-8')
            result=subprocess.run(['javac','-encoding','UTF-8','-d',str(folder),str(java)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            result=subprocess.run(['java','-cp',str(folder),name],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
if __name__=='__main__':unittest.main()
