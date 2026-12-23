"""Rapid-seek request budgets and automatic restoration. JDK fixtures only.

Do not execute when compilation is disabled; assembly does not run Java tests.
"""
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]

def policy_source():
    return (ROOT/'src/main/java/org/telegram/custom/download/RapidSeekPrefetch.java').read_text(encoding='utf-8').replace('package org.telegram.custom.download;', '').replace('public final class RapidSeekPrefetch', 'final class RapidSeekPrefetch',1)

def policy_fixture():
    return policy_source()+r'''
public class RapidSeekPolicyRegression {
    static void check(boolean ok,String message){if(!ok)throw new AssertionError(message);}
    public static void main(String[] args){
        RapidSeekPrefetch policy=new RapidSeekPrefetch();
        check(policy.getPipelineBytes()==2097152,"opening a cached video must not immediately queue 12 MiB");
        policy.onPayload(0,524288);
        policy.onPayload(1000,2097152);
        check(policy.getPipelineBytes()==4194304,"moderate delivery can feed eight 512 KiB requests");
        policy.onPayload(2000,12582912);
        check(policy.getPipelineBytes()==8388608,"a burst can at most double the window");
        policy.onPayload(3000,12582912);
        check(policy.getPipelineBytes()==15728640,"sustained fast delivery can grow beyond the startup window");
        policy.onPayload(4000,524288);
        check(policy.getPipelineBytes()==2097152,"slow delivery reduces future speculation");
        policy.onPayload(5000,8388608);
        policy.onSeek(5100);
        check(policy.getPipelineBytes()==2097152,"a new seek starts with a small pipeline");
        policy.reset();
        policy.onPayload(0,524288);
        policy.onPayload(400,1048576);
        check(policy.getPipelineBytes()==4194304,"fast responses open the first window early");
        policy.onPayload(1000,1048576);
        policy.onPayload(2000,2097152);
        check(policy.getPipelineBytes()==4194304,"steady delivery before probe");
        policy.onPayload(3000,2097152);
        check(policy.getPipelineBytes()==8388608,"try more parallelism after uninterrupted playback");
        policy.onPayload(4000,2097152);
        check(policy.getPipelineBytes()==4194304,"an unsuccessful probe shrinks back");
        policy.onPayload(5000,2097152);
        check(policy.getPipelineBytes()==4194304,"do not probe continuously on a slow link");
        policy.reset();
        check(policy.getByteBudget(0)==Long.MAX_VALUE,"opening a video has no rapid-seek restriction");
        policy.onSeek(0);
        check(policy.getByteBudget(0)==Long.MAX_VALUE,"an isolated first seek must not slow down");
        policy.onSeek(2500);
        check(policy.getByteBudget(2500)==2097152,"repeated seeks cap actual outstanding bytes at 2 MiB");
        check(policy.remainingMillis(2999)==1&&policy.getByteBudget(2999)==2097152,"limit remains until the quiet interval completes");
        check(policy.remainingMillis(3000)==0&&policy.getByteBudget(3000)==Long.MAX_VALUE,"exact deadline immediately restores the configured window");
        policy.onSeek(3100);
        check(policy.remainingMillis(3500)==100,"another nearby seek restarts the short quiet interval");
        policy.reset();
        check(policy.getByteBudget(5500)==Long.MAX_VALUE,"player exit releases throttling immediately");
        policy.onSeek(6000);policy.onSeek(9000);
        check(policy.getByteBudget(9000)==Long.MAX_VALUE,"seeks exactly three seconds apart are isolated");
        policy.onSeek(9500);policy.onSeek(9400);
        check(policy.getByteBudget(9400)==Long.MAX_VALUE,"clock rollback must not strand a budget restriction");
        System.out.println("Rapid seek policy checks passed");
    }
}
'''

def operation_fixture():
    ns=runpy.run_path(str(ROOT/'tests/cached_playback_continuation_test.py'))
    source=ns['fixture']().split('public class CachedPlaybackContinuationRegression {')[0]
    return source+r'''
public class RapidSeekOperationRegression {
    static void check(boolean ok,String message){if(!ok)throw new AssertionError(message);}
    static void time(long value){android.os.SystemClock.now=value;}
    static void seek(FileLoadOperation op){op.onPlaybackSeek().run();Utilities.stageQueue.drain();}
    static void trial(VideoConnectionTuner tuner,long start,long rate){
        check(!tuner.onPayload(start+2000,start-1,64L*1048576),"ignore earlier queued replies");
        check(!tuner.onPayload(start+2100,start+1,524288),"allow the new connection pool to warm up");
        for(int i=1;i<=5;i++){
            boolean complete=tuner.onPayload(start+2100+i*1000,start+2000+i*1000,rate);
            check(complete==(i==5),"complete only after five seconds");
        }
        check(tuner.lastRate()==rate,"only count committed bytes from the new pool");
    }
    public static void main(String[] args){
        for(int fastest:new int[]{2,4,8}){
            VideoConnectionTuner tuner=new VideoConnectionTuner();
            check(tuner.connections()==2&&tuner.minimumWindow()==0,"open with two sockets and a bounded window");
            tuner.onPayload(100,10,1048576);
            check(tuner.minimumWindow()==8388608,"allow a sustained 16 by 512 KiB window");
            long start=100;
            for(int count:new int[]{2,4,8}){
                check(tuner.connections()==count,"advance without cancelling existing work");
                trial(tuner,start,(count==fastest?9L:2L)*1048576);
                start+=7100;
            }
            check(tuner.finished()&&tuner.connections()==fastest,"retain the measured winner");
            tuner.interrupt();
            check(tuner.minimumWindow()==0&&tuner.connections()==fastest,"seek resets speculation but keeps the winner");
        }
        FileLoadOperation op=new FileLoadOperation();FileStreamLoadOperation stream=new FileStreamLoadOperation();
        op.currentDownloadChunkSize=524288;op.currentMaxDownloadRequests=16;op.stream=stream;
        time(0);seek(op);check(op.limit()==16,"first seek keeps full speed");
        time(2500);seek(op);check(op.limit()==16&&op.budget()==2097152,"repeat seek caps bytes without reducing small-fragment concurrency");
        op.requestInfos.add(new FileLoadOperation.RequestInfo(0,4096));
        op.requestInfos.add(new FileLoadOperation.RequestInfo(4096,8192));
        op.delayedRequestInfos.add(new FileLoadOperation.RequestInfo(12288,16384));
        check(op.budget()==2068480,"active and delayed payloads consume their actual sizes, not full preferred chunks");
        op.requestInfos.clear();op.delayedRequestInfos.clear();
        long cursor=97619968L,total=0;int requests=0;
        for(int i=0;i<op.limit()&&op.budget()>=4096;i++) {
            int bytes=DownloadProfile.requestChunkSize(cursor,op.currentDownloadChunkSize,op.budget());
            op.requestInfos.add(new FileLoadOperation.RequestInfo(cursor,bytes));cursor+=bytes;total+=bytes;requests++;
            check(total<=2097152,"each admitted aligned fragment must stay inside the byte budget");
        }
        check(requests>4&&total>1048576,"unaligned small fragments must fill a useful first window rather than stop after four tiny requests");
        op.requestInfos.clear();
        for(int i=0;i<4;i++)op.requestInfos.add(new FileLoadOperation.RequestInfo(i*524288L,524288));
        check(op.budget()==0,"four full preferred chunks consume the byte budget below the configured count limit");
        int before=op.dispatches;
        op.getDownloadedLengthFromOffset(50*1024*1024L,65536,new FileLoadOperation.PlaybackReadDemand(stream,op));
        check(op.dispatches==before+1,"the current uncached read is scheduled immediately, not debounced");
        check(op.requestInfos.isEmpty(),"the first confirmed read reconciles an unrelated pre-seek window");
        for(int i=0;i<4;i++)op.requestInfos.add(new FileLoadOperation.RequestInfo(i*524288L,524288));
        op.getDownloadedLengthFromOffset(50*1024*1024L+4096,65536,new FileLoadOperation.PlaybackReadDemand(stream,op));
        check(op.requestInfos.size()==3&&op.returnedStart==0&&op.returnedEnd==524288&&op.budget()==524288,"byte-full window must release a far request for an urgent track switch even below the count limit");
        time(2700);seek(op);check(op.budget()==524288&&op.requestInfos.size()==3,"a new seek defers cancelling the existing window until its confirmed read");
        op.getDownloadedLengthFromOffset(60*1024*1024L,65536,new FileLoadOperation.PlaybackReadDemand(stream,op));
        time(3000);Utilities.stageQueue.runDue();check(op.budget()==2097152,"old timeout cannot restore the window early");
        time(3199);check(op.budget()==2097152,"quiet time has not completed yet");
        before=op.dispatches;time(3200);Utilities.stageQueue.runDue();
        check(op.budget()==2097152&&op.dispatches==before+1,"quiet timer refills immediately using the measured pipeline");
        op.seekPrefetch.onPayload(3200,524288);op.seekPrefetch.onPayload(4200,4194304);
        check(op.budget()==4194304,"normal playback grows its pipeline after useful responses");
        op.downloadProfileOverride=new Object();
        check(op.budget()==Long.MAX_VALUE,"automatic profile measurements keep their configured window");
        op.downloadProfileOverride=null;
        time(7500);seek(op);check(op.limit()==16,"a seek after a quiet gap is isolated again");
        time(8000);seek(op);check(op.budget()==2097152,"the next rapid seek reactivates the budget");
        op.releasePlaybackSeekBarrier();before=op.dispatches;
        time(11000);Utilities.stageQueue.runDue();check(op.limit()==16&&op.dispatches==before,"releasing the previous player drops its timer even before ownership changes");
        FileLoader.videoActive=true;
        FileLoadOperation sequential=new FileLoadOperation();sequential.notLoadedBytesRanges=null;
        sequential.currentDownloadChunkSize=524288;sequential.currentMaxDownloadRequests=16;
        time(20000);seek(sequential);time(21000);seek(sequential);
        check(sequential.limit()==16&&sequential.budget()==Long.MAX_VALUE,"sequential/encrypted transfers without random ranges must retain their normal window");
        sequential.cancelledByUser=true;before=sequential.dispatches;
        time(24000);Utilities.stageQueue.runDue();check(sequential.dispatches==before,"timer must never revive a cancelled operation");
        System.out.println("Rapid seek scheduling checks passed");
    }
}
'''


def benchmark_fixture():
    method=runpy.run_path(str(ROOT/'tests/seek_scheduling_test.py'))['method']
    source=(ROOT/'src/main/java/org/telegram/custom/download/DownloadBenchmark.java').read_text(encoding='utf-8')
    template=r'''
import android.os.SystemClock;
class TgUtilsKt {static boolean getDownloadBoostEnabled(){return true;}}
class FileLoader {static boolean isDownloadAllowed(int account,String file){return true;}}
class Prefs {
    int getInt(String key,int fallback){return fallback;}
    Prefs edit(){return this;}Prefs putString(String key,String value){return this;}void apply(){}
}
class DownloadBenchmarkRound {DownloadBenchmarkRound(int first,long now){}Object getProfile(){return this;}}
class FileLoadOperation {
    int currentAccount,applied;boolean limited,buffering;
    String getFileName(){return "video.mp4";}String getDownloadBenchmarkContext(){return "context";}
    boolean isPlaybackBuffering(){return buffering;}boolean isPlaybackPrefetchLimited(){return limited;}
    boolean applyDownloadProfile(Object profile){applied++;return true;}void finishDownloadProfile(){}
}
class DownloadBenchmark {
    static final String PREFIX="bench_";static String status,testingProfileText;
    static class Session {int account;String fileName="video.mp4",context;FileLoadOperation operation;DownloadBenchmarkRound round;}
    static Session session=new Session();static Prefs prefs(){return new Prefs();}
    static boolean isAutoEnabled(){return true;}static void stop(String text){throw new AssertionError(text);}
    static void updateStatus(Session s){}
    %METHODS%
}
public class RapidSeekBenchmarkRegression {
    static void check(boolean ok,String message){if(!ok)throw new AssertionError(message);}
    public static void main(String[] args){
        FileLoadOperation op=new FileLoadOperation();op.limited=true;
        DownloadBenchmark.onOperationReady(op);
        check(DownloadBenchmark.session.round==null&&op.applied==0,"reduced prefetch window must not be sampled as a profile's actual performance");
        op.limited=false;DownloadBenchmark.onOperationReady(op);
        check(DownloadBenchmark.session.round!=null&&op.applied==1,"normal profile sampling resumes when the window is restored");
        op.limited=true;DownloadBenchmark.onOperationReady(op);
        check(DownloadBenchmark.session.round==null&&op.applied==1,"a second rapid seek invalidates an ongoing partial sample");
        System.out.println("Rapid seek benchmark suspension checks passed");
    }
}
'''
    return template.replace('%METHODS%','\n'.join(method(source,s) for s in ('public static void onOperationReady(','public static void onPlaybackSeek(')))

class RapidSeekPrefetchTest(unittest.TestCase):
    def test_policy_bounds_wasted_prefetch_without_slowing_isolated_seeks(self):
        self.run_fixture('RapidSeekPolicyRegression',policy_fixture(),False)
    def test_benchmark_does_not_rank_a_temporarily_reduced_window(self):
        self.run_fixture("RapidSeekBenchmarkRegression",benchmark_fixture(),False,True)
    def test_operation_refills_after_quiet_period_and_preserves_cancellation(self):
        self.run_fixture('RapidSeekOperationRegression',operation_fixture(),True)
    def run_fixture(self,name,source,packaged,needs_clock=False):
        with tempfile.TemporaryDirectory(prefix='tg-rapid-seek-') as directory:
            folder=Path(directory);java=folder/(name+'.java');java.write_text(source,encoding='utf-8');files=[str(java)]
            if packaged or needs_clock:
                clock=folder/'android/os/SystemClock.java';clock.parent.mkdir(parents=True)
                clock.write_text('package android.os; public class SystemClock { public static long now;public static long elapsedRealtime(){return now;} }',encoding='utf-8');files.append(str(clock))
            result=subprocess.run(['javac','-encoding','UTF-8','-d',str(folder),*files],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            qualified=('org.telegram.messenger.' if packaged else '')+name
            result=subprocess.run(['java','-cp',str(folder),qualified],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
if __name__=='__main__':unittest.main()
