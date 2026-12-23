"""Reproduce a missing read stuck behind a slow already-requested chunk. No Java execution when compilation is disabled."""
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]

def fixture():
    ns=runpy.run_path(str(ROOT/'tests/cached_playback_continuation_test.py'))
    source=ns['fixture']().split('public class CachedPlaybackContinuationRegression {')[0]
    return source+r'''
public class PlaybackTargetRecoveryRegression {
    static void check(boolean ok,String m){if(!ok)throw new AssertionError(m);}
    static void read(FileLoadOperation op,FileStreamLoadOperation stream,long offset){op.getDownloadedLengthFromOffset(offset,65536,new FileLoadOperation.PlaybackReadDemand(stream,op));}
    public static void main(String[] args){
        FileLoadOperation op=new FileLoadOperation();FileStreamLoadOperation stream=new FileStreamLoadOperation();
        long target=373293056L;
        FileLoadOperation.RequestInfo stuck=new FileLoadOperation.RequestInfo(target,524288);stuck.benchmarkSentAt=100;stuck.playbackBytesAtSend=1000;stuck.connectionType=ConnectionsManager.ConnectionTypeDownload;stuck.requestToken=11;
        FileLoadOperation.RequestInfo ahead=new FileLoadOperation.RequestInfo(target+524288,524288);ahead.benchmarkSentAt=100;
        op.requestInfos.add(stuck);op.requestInfos.add(ahead);op.downloadedBytes=2000;op.playbackUrgentOffset=327868885;
        android.os.SystemClock.now=1000;read(op,stream,target);
        check(op.playbackUrgentOffset==target,"urgency must follow a missing current read even when its request already exists");
        check(op.requestInfos.contains(stuck),"a young target must not be cancelled");
        android.os.SystemClock.now=2600;read(op,stream,target);
        check(stuck.cancelled&&!op.requestInfos.contains(stuck)&&op.requestInfos.contains(ahead),"only the stalled current chunk is replaced, preserving useful later requests");
        check(op.returnedStart==target&&op.returnedEnd==target+524288,"replacement must make the full original range eligible again");
        check(op.lastConnection==ConnectionsManager.ConnectionTypeDownload2,"replacement must try the other download connection");
        var replacement=new FileLoadOperation.RequestInfo(target,131072);replacement.benchmarkSentAt=2600;replacement.playbackBytesAtSend=2000;replacement.requestToken=22;replacement.connectionType=ConnectionsManager.ConnectionTypeDownload2;op.requestInfos.add(replacement);
        android.os.SystemClock.now=6000;op.downloadedBytes=3000;read(op,stream,target);
        check(op.requestInfos.contains(replacement)&&!replacement.cancelled,"an unchanged read target gets only one recovery attempt");
        stream.generation++;read(op,stream,target);
        check(op.requestInfos.contains(replacement)&&!replacement.cancelled,"reopening the same target must not clear its one-retry bound");
        stream.generation++;op.setStream(stream,false,target+1048576,new FileLoadOperation.PlaybackReadDemand(stream,op,false));Utilities.stageQueue.drain();
        read(op,stream,target);
        check(!replacement.cancelled,"a speculative open redirect must not reset the actual target retry bound");
        op.missing=false;read(op,stream,target+131072);
        check(op.playbackUrgentOffset==-1,"cached reads must release stale urgent positions");
        op.missing=true;read(op,stream,target);
        check(replacement.cancelled&&op.lastConnection==ConnectionsManager.ConnectionTypeDownload,"a different read episode can recover again and alternate back from the second connection");
        var waiting=new FileLoadOperation();var req=new FileLoadOperation.RequestInfo(target,524288);req.benchmarkSentAt=100;req.playbackBytesAtSend=1000;req.connectionType=ConnectionsManager.ConnectionTypeDownload;req.requestToken=12;waiting.downloadedBytes=1000;waiting.requestInfos.add(req);
        read(waiting,stream,target);check(!req.cancelled,"network-wide no progress must not restart slow requests indefinitely");
        waiting.downloadedBytes=2000;waiting.paused=true;read(waiting,stream,target);check(!req.cancelled,"cover/queue pause must not trigger recovery");
        waiting.paused=false;waiting.requestingReference=true;read(waiting,stream,target);check(!req.cancelled,"reference refresh must keep its request state");
        waiting.requestingReference=false;waiting.reuploadingCdn=true;read(waiting,stream,target);check(!req.cancelled,"CDN reupload waits must not be restarted");
        waiting.reuploadingCdn=false;FileLoader.allowed=false;read(waiting,stream,target);check(!req.cancelled,"a disallowed download must not send a recovery request");
        FileLoader.allowed=true;waiting.cancelledByUser=true;read(waiting,stream,target);check(!req.cancelled,"cancelled operations cannot be revived");waiting.cancelledByUser=false;
        req.response=new FileLoadOperation.Response();read(waiting,stream,target);check(!req.cancelled,"a received response pending processing must not be restarted");req.response=null;
        waiting.requestInfos.clear();waiting.delayedRequestInfos.add(req);read(waiting,stream,target);
        check(waiting.delayedRequestInfos.contains(req)&&!req.cancelled,"already received delayed/CDN responses must be preserved");
        waiting.delayedRequestInfos.clear();waiting.requestInfos.add(req);read(waiting,stream,target);
        check(req.cancelled,"once intentional gates clear, the same current target may be recovered");
        System.out.println("Playback target recovery checks passed");
    }
}
'''


def native_range_fixture():
    method=runpy.run_path(str(ROOT/'tests/seek_scheduling_test.py'))['method']
    op=(ROOT/'src/main/java/org/telegram/messenger/FileLoadOperation.java').read_text(encoding='utf-8')
    start=method(op,'protected void startDownloadRequest(')
    selection=method(start,'if (notRequestedBytesRanges != null)')
    add=method(op,'private void addPart(').split('        if (save) {')[0]+'\n    }'
    profile=(ROOT/'src/main/java/org/telegram/custom/download/DownloadProfile.java').read_text(encoding='utf-8').replace('package org.telegram.custom.download;', '').replace('public enum DownloadProfile','enum DownloadProfile',1)
    template=r'''
import java.util.*;
class FileLoader {static boolean isVideoPlaybackBuffering(int a,String f){return false;}static boolean isCurrentVideoDownload(int a,String f){return true;}static boolean isDownloadAllowed(int a,String f){return true;}}
class DownloadTrafficAudit {static void onRequestsCleared(int n){}static void anomaly(String c,int a,String f,String d){}}
class ConnectionsManager {static final int ConnectionTypeDownload=2,ConnectionTypeDownload2=65538;static ConnectionsManager getInstance(int a){return new ConnectionsManager();}void cancelRequest(int t,boolean b){}}
class BuildVars {static final boolean LOGS_ENABLED=false;}
class FileLog {static void d(String s){}}
class FileLoadOperation {
    boolean cancelledByUser,paused,requestingReference,reuploadingCdn;
    static final boolean FULL_LOGS=false;
    int currentAccount,playbackSeekSerial,currentDownloadChunkSize=524288;
    long downloadedBytes=1000,playbackRetriedOffset=-1,playbackStreamOffset=373293056L,playbackUrgentOffset=373293056L,streamPriorityStartOffset,streamStartOffset;
    String fileName="video.mov";
    ArrayList<Range> notRequestedBytesRanges=new ArrayList<>();ArrayList<RequestInfo> requestInfos=new ArrayList<>();RequestInfo priorityRequestInfo;
    static class Range {long start,end;Range(long s,long e){start=s;end=e;}}
    static class RequestInfo {long offset,benchmarkSentAt=100,playbackBytesAtSend=0;int chunkSize,requestToken=1,connectionType=2;boolean cancelled,cancelling;Object response,responseWeb,responseCdn,directResult;RequestInfo(long o,int c){offset=o;chunkSize=c;}}
    String getFileName(){return fileName;}String getDownloadAuditState(){return "fixture";}String getRequestTimingAudit(RequestInfo info,long now){return "timing=fixture";}
    boolean isPlaybackPrefetchLimited(){return false;}
    void startPlaybackBackup(long o,RequestInfo i,int c,long age){throw new AssertionError("unexpected direct backup");}
    %RECOVERY%
    int recover(RequestInfo info){return recoverSlowPlaybackRequest(playbackStreamOffset,info);}
    %REMOVE%
    %ADD%
    %CHUNK%
    RequestInfo refillOne(){
        boolean playbackDownloading=true;long downloadOffset=-1;
        for(int once=0;once<1;once++){
            %SELECTION%
        }
        if(downloadOffset<0)return null;
        int bytes=getPlaybackRequestChunkSize(downloadOffset,true);
        for(Range range:notRequestedBytesRanges)if(range.start<=downloadOffset&&downloadOffset<range.end){bytes=DownloadProfile.requestChunkSize(downloadOffset,bytes,range.end-downloadOffset);break;}
        addPart(notRequestedBytesRanges,downloadOffset,downloadOffset+bytes,false);
        RequestInfo replacement=new RequestInfo(downloadOffset,bytes);requestInfos.add(replacement);return replacement;
    }
}
%PROFILE%
public class PlaybackTargetRangeRegression {
    static void check(boolean b,String m){if(!b)throw new AssertionError(m);}
    public static void main(String[] args){
        var op=new FileLoadOperation();long target=373293056L;
        var stuck=new FileLoadOperation.RequestInfo(target,524288);var ahead=new FileLoadOperation.RequestInfo(target+524288,524288);
        op.requestInfos.add(stuck);op.requestInfos.add(ahead);
        op.notRequestedBytesRanges.add(new FileLoadOperation.Range(0,target));
        op.notRequestedBytesRanges.add(new FileLoadOperation.Range(target+1048576,target+10485760));
        check(op.recover(stuck)==ConnectionsManager.ConnectionTypeDownload2,"eligible slow target must be returned for alternate-connection recovery");
        var replacement=op.refillOne();
        check(replacement!=null&&replacement.offset==373293056L&&replacement.chunkSize==131072,"actual native range selection must request current target first with an urgent small chunk");
        check(op.requestInfos.size()==2&&op.requestInfos.contains(ahead),"native refill must keep other useful requests without exceeding the existing count");
        var next=op.refillOne();check(next.offset==373424128L,"prefetch must continue immediately after the urgent target, before distant holes");
        var noUseful=new FileLoadOperation();noUseful.notRequestedBytesRanges.add(new FileLoadOperation.Range(0,target));
        check(noUseful.refillOne()==null,"playback must not wrap around to obsolete regions behind its current read");
        System.out.println("Playback target range selection checks passed");
    }
}
'''
    return template.replace('%RECOVERY%',method(op,'private int recoverSlowPlaybackRequest(')).replace('%REMOVE%',method(op,'private void removePart(')).replace('%ADD%',add).replace('%CHUNK%',method(op,'private int getPlaybackRequestChunkSize(')).replace('%SELECTION%',selection).replace('%PROFILE%',profile)


def backup_fixture():
    method=runpy.run_path(str(ROOT/'tests/seek_scheduling_test.py'))['method']
    op=(ROOT/'src/main/java/org/telegram/messenger/FileLoadOperation.java').read_text(encoding='utf-8')
    methods='\n'.join(method(op,s) for s in (
        'protected static class RequestInfo', 'public static class Range', 'private int recoverSlowPlaybackRequest(',
        'private void startPlaybackBackup(', 'private static int directPayloadSize(', 'private void cancelPlaybackBackup(',
        'private void deliverOriginal(', 'private int getPlaybackRequestLimit(', 'private int getPlaybackDispatchLimit(',
        'private boolean hasUnrequestedPlaybackTarget('))
    return r'''
import java.util.*;
class TLObject {}
class NativeByteBuffer { int size; NativeByteBuffer(int n){size=n;} int limit(){return size;} }
class TLRPC {
    static class TL_upload_getFile extends TLObject {Object location;long offset;int limit;boolean cdn_supported;}
    static class TL_upload_file extends TLObject {NativeByteBuffer bytes;TL_upload_file(int n){bytes=new NativeByteBuffer(n);}}
    static class TL_upload_webFile {}
    static class TL_upload_cdnFile {}
    static class TL_error {}
}
interface RequestDelegate {void run(TLObject response,TLRPC.TL_error error);}
class RequestTiming {RequestTiming(long now){}}
class Utilities {
    static final Utilities stageQueue=new Utilities();
    Runnable task;long delay;
    void postRunnable(Runnable job,long ms){task=job;delay=ms;}
}
class ConnectionsManager {
    static final int ConnectionTypeDownload=2,ConnectionTypeDownload2=65538,RequestFlagListenAfterCancel=4,RequestFlagForceDownload=8;
    static ConnectionsManager instance=new ConnectionsManager();
    static ConnectionsManager getInstance(int a){return instance;}
    int cancelled,sent,expectedConnection=65538;RequestDelegate backup;
    void cancelRequest(int token,boolean notify){cancelled=token;}
    int sendRequestSync(TLRPC.TL_upload_getFile req,RequestDelegate cb,Object ack,Object socket,int flags,int dc,int conn,boolean immediate,RequestTiming timing){
        if(conn!=expectedConnection||req.offset!=131072||req.limit!=131072||!immediate)throw new AssertionError("wrong alternate request");
        backup=cb;sent++;return 42;
    }
}
class FileLoader {
    static boolean buffering=true;
    static boolean isCurrentVideoDownload(int a,String s){return true;}
    static boolean isVideoPlaybackBuffering(int a,String s){return buffering;}
    static boolean isVideoPlaybackInitialProbe(int a,String s){return false;}
    static boolean isDownloadAllowed(int a,String s){return true;}
    static boolean isFileDeletionPending(int a,String s){return false;}
}
class DownloadTrafficAudit {
    static void event(Object...args){}static void onRequestSent(Object...args){}static void onFileBytes(Object...args){}
    static void onRequestsCleared(int n){}static void anomaly(Object...args){}
}
public class PlaybackBackupRegression {
    static final long PLAYBACK_BACKUP_DELAY_MS=1500;
    int currentAccount,datacenterId,state=1,stateDownloading=1,playbackSeekSerial,confirmedPlaybackSeekSerial,currentMaxDownloadRequests=24;
    long playbackRetriedOffset=-1,downloadedBytes=524288,playbackStreamOffset=131072,playbackUrgentOffset=131072,totalBytesCount=400000;
    boolean started=true,cancelledByUser,paused,requestingReference,reuploadingCdn,isForceRequest,isPreloadVideoOperation;
    Object playbackStream=new Object(),notLoadedBytesRanges=new Object(),location=new Object();
    ArrayList<Range> notRequestedBytesRanges=new ArrayList<>();
    ArrayList<RequestInfo> requestInfos=new ArrayList<>(),delayedRequestInfos=new ArrayList<>();
    RequestInfo priorityRequestInfo,playbackBackup,original=new RequestInfo();
    boolean isPlaybackReadPending(){return false;}boolean isPlaybackPrefetchLimited(){return false;}
    long getDownloadedLengthFromOffsetInternal(Object ranges,long offset,long length){return 0;}
    void removePart(Object ranges,long start,long end){throw new AssertionError("must not reopen an active range");}
    String getFileName(){return "video.mp4";}String getDownloadAuditState(){return "";}String getRequestTimingAudit(RequestInfo i,long now){return "";}
    %METHODS%
    int writes;
    PlaybackBackupRegression(){
        ConnectionsManager.instance=new ConnectionsManager();
        original.offset=131072;original.chunkSize=131072;original.requestToken=11;original.connectionType=2;original.benchmarkSentAt=100;
        original.directResult=(r,e)->writes++;requestInfos.add(original);
    }
    void recover(){recoverSlowPlaybackRequest(playbackUrgentOffset,original);}
    static void check(boolean ok,String msg){if(!ok)throw new AssertionError(msg);}
    public static void main(String[] args){
        var op=new PlaybackBackupRegression();var cm=ConnectionsManager.instance;
        android.os.SystemClock.now=1100;op.recover();
        check(cm.sent==0&&Utilities.stageQueue.delay==500,"wait until the actual deadline");
        android.os.SystemClock.now=1600;Utilities.stageQueue.task.run();op.recover();
        check(cm.sent==1&&cm.cancelled==0&&op.requestInfos.size()==1,"one alternate, still one reserved range");
        var data=new TLRPC.TL_upload_file(131072);
        cm.backup.run(data,null);op.deliverOriginal(op.original,data,null);
        check(op.writes==1&&cm.cancelled==11&&op.original.connectionType==65538,"late primary must not double-count");
        op=new PlaybackBackupRegression();cm=ConnectionsManager.instance;op.recover();
        op.deliverOriginal(op.original,data,null);cm.backup.run(data,null);
        check(op.writes==1&&cm.cancelled==42,"primary win cancels only its backup");
        op=new PlaybackBackupRegression();cm=ConnectionsManager.instance;op.recover();
        cm.backup.run(null,new TLRPC.TL_error());op.recover();
        check(cm.sent==1&&op.writes==0&&cm.cancelled==0,"failed backup cannot invalidate primary or loop");
        op.deliverOriginal(op.original,data,null);check(op.writes==1,"primary can still succeed");
        op=new PlaybackBackupRegression();cm=ConnectionsManager.instance;op.recover();
        cm.backup.run(new TLRPC.TL_upload_file(10),null);check(op.writes==0&&cm.cancelled==0,"short backup cannot truncate the file");
        op=new PlaybackBackupRegression();cm=ConnectionsManager.instance;op.recover();op.cancelPlaybackBackup();cm.backup.run(data,null);
        check(op.writes==0&&cm.cancelled==42,"cancelled backup cannot write after seek or release");
        op=new PlaybackBackupRegression();cm=ConnectionsManager.instance;
        op.original.connectionType=2|(7<<16);cm.expectedConnection=2|(6<<16);op.recover();
        check(cm.sent==1,"eighth connection can retry on its paired connection");
        cm.backup.run(data,null);op.deliverOriginal(op.original,data,null);
        check(op.writes==1&&op.original.connectionType==cm.expectedConnection,"only the winning connection gets credit");
        op=new PlaybackBackupRegression();cm=ConnectionsManager.instance;FileLoader.buffering=false;op.recover();
        check(cm.sent==0&&op.getPlaybackRequestLimit()==24,"ready playback keeps full throughput without duplicates");
        FileLoader.buffering=true;
        for(int i=0;i<8;i++)op.requestInfos.add(new RequestInfo());
        check(op.getPlaybackDispatchLimit(op.hasUnrequestedPlaybackTarget())==4,"no duplicate admission while already requested");
        op.requestInfos.remove(op.original);op.notRequestedBytesRanges.add(new Range(131072,262144));
        check(op.getPlaybackDispatchLimit(op.hasUnrequestedPlaybackTarget())==9,"retained bulk window must admit the missing target");
    }
}
'''.replace('%METHODS%',methods)

class PlaybackTargetRecoveryTest(unittest.TestCase):
    def test_direct_playback_backup_writes_exactly_once(self):
        self.run_fixture("PlaybackBackupRegression",backup_fixture(),False)
    def test_native_range_selection_reissues_current_target_before_prefetch(self):
        self.run_fixture("PlaybackTargetRangeRegression",native_range_fixture(),False)
    def test_missing_target_recovery_does_not_disturb_other_requests(self):
        self.run_fixture("PlaybackTargetRecoveryRegression",fixture(),True)
    def run_fixture(self,name,source,packaged):
        with tempfile.TemporaryDirectory(prefix='tg-target-recovery-') as directory:
            folder=Path(directory);java=folder/(name+'.java');java.write_text(source,encoding='utf-8')
            clock=folder/'android/os/SystemClock.java';clock.parent.mkdir(parents=True);clock.write_text('package android.os; public class SystemClock {public static long now=2600;public static long elapsedRealtime(){return now;}}',encoding='utf-8')
            result=subprocess.run(['javac','-encoding','UTF-8','-d',str(folder),str(clock),str(java)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            result=subprocess.run(['java','-cp',str(folder),('org.telegram.messenger.' if packaged else '')+name],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
if __name__=='__main__':unittest.main()
