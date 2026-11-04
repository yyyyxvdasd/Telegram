"""Download request phase observations; no Java execution when compilation is disabled."""
from pathlib import Path
import subprocess
import tempfile
import runpy
import unittest
ROOT=Path(__file__).resolve().parents[1]

def timing_source():
    return (ROOT/'src/main/java/org/telegram/tgnet/RequestTiming.java').read_text(encoding='utf-8').replace('package org.telegram.tgnet;', '').replace('public final class RequestTiming','final class RequestTiming',1)

def fixture():
    return timing_source()+r'''
public class RequestTimingRegression {
    static void check(boolean b,String m){if(!b)throw new AssertionError(m);}
    public static void main(String[] args){
        var t=new RequestTiming(100);
        check(t.describe(600).contains("phase=dispatch_unobserved")&&t.describe(600).contains("nativeQueueMs=-1")&&t.describe(600).contains("unobservedDispatchMs=500"),"a missing native notification must remain unknown rather than prove local queuing");
        t.dispatched(900);check(t.describe(1900).contains("phase=await_response")&&t.describe(1900).contains("dispatchToResponseMs=1000"),"a selected transport request must show wait after dispatch");
        t.dispatched(1200);check(t.describe(1900).contains("dispatchCount=2")&&t.describe(1900).contains("lastDispatchToResponseMs=700"),"native redispatch must remain visible without resetting first-dispatch age");
        t.responseReceived(2300,1);check(t.describe(2400).contains("phase=response_decode")&&t.describe(2400).contains("decodeMs=100"),"native response and Java decode are separate stages");
        t.stageQueued(2450);check(t.describe(3000).contains("phase=stage_queue")&&t.describe(3000).contains("stageQueueMs=550"),"a queued response must not be labeled a network wait");
        t.callbackStarted(3200);t.processingStarted(3300);t.processingFinished(3800);
        String done=t.describe(9000);
        check(done.contains("phase=processed")&&done.contains("nativeQueueMs=800")&&done.contains("dispatchToResponseMs=1400")&&done.contains("decodeMs=150")&&done.contains("stageQueueMs=750")&&done.contains("processingMs=500"),"completed phase durations must stay frozen and distinguish the slow boundary");
        var error=new RequestTiming(0);error.responseReceived(100,0);error.stageQueued(110);error.callbackStarted(120);
        check(error.describe(130).contains("dispatchCount=0")&&error.describe(130).contains("dispatchToResponseMs=-1"),"errors before transport handoff must not imply a network RTT");
        var bad=new RequestTiming(100);bad.responseReceived(200,1);bad.decodingFailed(250);
        check(bad.describe(300).contains("phase=decode_failed")&&bad.describe(9000).contains("decodeMs=50"),"a deserialization failure must remain distinct from a slow response");
        var deferred=new RequestTiming(0);deferred.processingStarted(200);deferred.processingDeferred(210,"cdn_hash");
        check(deferred.describe(1200).contains("phase=deferred")&&deferred.describe(1200).contains("processingMs=10")&&deferred.describe(1200).contains("deferredMs=990"),"waiting for ordering/hash data must not inflate active processing time");
        deferred.processingStarted(2210);deferred.processingFinished(2220);
        check(deferred.describe(9000).contains("processingMs=20")&&deferred.describe(9000).contains("deferredMs=2000")&&deferred.describe(9000).contains("processingTotalMs=2020"),"resumed processing must separately freeze active, deferred and total durations");
        System.out.println("Request timing regression checks passed");
    }
}
'''


def manager_fixture():
    method=runpy.run_path(str(ROOT/'tests/seek_scheduling_test.py'))['method']
    source=(ROOT/'src/main/java/org/telegram/tgnet/ConnectionsManager.java').read_text(encoding='utf-8')
    sync='public int sendRequestSync(final TLObject object, final RequestDelegate onComplete, final QuickAckDelegate onQuickAck, final WriteToSocketDelegate onWriteToSocket, final int flags, final int datacenterId, final int connectionType, final boolean immediate)'
    internal='private void sendRequestInternal(TLObject object, RequestDelegate onComplete, RequestDelegateTimestamp onCompleteTimestamp, QuickAckDelegate onQuickAck, WriteToSocketDelegate onWriteToSocket, int flags, int datacenterId, int connectionType, boolean immediate, int requestToken)'
    signatures=(sync,sync.replace('final boolean immediate)','final boolean immediate, final RequestTiming timing)'),internal,internal.replace('int requestToken)','int requestToken, RequestTiming timing)'))
    template=r'''
import java.util.*;
class SystemClock {static long now;static long elapsedRealtime(){return now;}}
class BuildVars {static final boolean LOGS_ENABLED=false,DEBUG_PRIVATE_VERSION=false;}
class FileLog {static void d(Object o){}static void e(Object o){}static void fatal(Object o){}static void dumpResponseAndRequest(Object... o){}}
class NativeByteBuffer {long address=1;boolean reused;NativeByteBuffer(int size){}static NativeByteBuffer wrap(long p){return new NativeByteBuffer(1);}int readInt32(boolean b){return 0;}}
class TLObject {int networkType;boolean freed,failDecode;TLObject returned;int getObjectSize(){return 1;}void serializeToStream(NativeByteBuffer b){}void freeResources(){freed=true;}TLObject deserializeResponse(NativeByteBuffer b,int magic,boolean exception){if(failDecode)throw new IllegalArgumentException();SystemClock.now+=100;return returned=new TLObject();}}
class TLRPC {static class TL_error {int code;String text;}}
interface RequestDelegate {void run(TLObject r,TLRPC.TL_error e);}
interface RequestDelegateTimestamp {void run(TLObject r,TLRPC.TL_error e,long t);}
interface RequestDelegateInternal {void run(long response,int code,String text,int network,long stamp,long msg);}
interface WriteToSocketDelegate {void run();}
interface QuickAckDelegate {void run();}
class Utilities {static final Stage stageQueue=new Stage();static class Stage {ArrayDeque<Runnable> jobs=new ArrayDeque<>();void postRunnable(Runnable r){jobs.add(r);}void drain(){while(!jobs.isEmpty())jobs.removeFirst().run();}}}
class ConnectionsManager {
    static final int RequestFlagObserveNativeDispatch=4096;
    int currentAccount,flags,dc,connection;boolean immediate;
    final java.util.concurrent.atomic.AtomicInteger lastRequestToken=new java.util.concurrent.atomic.AtomicInteger(1);
    RequestDelegateInternal raw;WriteToSocketDelegate write;
    void listen(int token,RequestDelegateInternal r,QuickAckDelegate q,WriteToSocketDelegate w){raw=r;write=w;}
    void native_sendRequest(int account,long address,int flags,int dc,int connection,boolean immediate,int token){this.flags=flags;this.dc=dc;this.connection=connection;this.immediate=immediate;}
    static class Config {boolean isClientActivated(){return true;}}Config getUserConfig(){return new Config();}
    void cleanup(boolean b){}int sendRequest(TLObject o,RequestDelegate d,RequestDelegateTimestamp t,QuickAckDelegate q,WriteToSocketDelegate w,int f,int dc,int c,boolean i){throw new AssertionError("unexpected private-debug retry");}
    %METHODS%
}
%TIMING%
public class RequestTimingBoundaryRegression {
    static void check(boolean b,String m){if(!b)throw new AssertionError(m);}
    public static void main(String[] args){
        var manager=new ConnectionsManager();var object=new TLObject();var timing=new RequestTiming(100);int[] completed={0},writes={0};
        SystemClock.now=100;manager.sendRequestSync(object,(r,e)->completed[0]++,null,()->writes[0]++,777,5,65538,true,timing);
        check(object.freed&&manager.flags==(777|4096)&&manager.dc==5&&manager.connection==65538&&manager.immediate,"instrumentation must preserve serialization/freeing, existing flags and native arguments while opting into dispatch observation");
        check(timing.describe(600).contains("phase=dispatch_unobserved"),"sync enqueue must not be mistaken for transport dispatch");
        SystemClock.now=900;manager.write.run();manager.write.run();
        check(writes[0]==2&&timing.describe(1000).contains("dispatchCount=2"),"write delegate must still forward while counting native handoffs");
        SystemClock.now=2000;manager.raw.run(1,0,null,1,0,0);
        check(completed[0]==0&&timing.describe(2500).contains("phase=stage_queue")&&timing.describe(2500).contains("decodeMs=100"),"response decode must occur before stage callback, with raw arrival separately stamped");
        SystemClock.now=2800;Utilities.stageQueue.drain();
        check(completed[0]==1&&object.returned.freed&&timing.describe(3000).contains("stageQueueMs=700"),"stage execution must freeze queue delay and still free the response after its callback");
        var legacy=new ConnectionsManager();int[] legacyWrites={0};legacy.sendRequestSync(new TLObject(),(r,e)->completed[0]++,null,()->legacyWrites[0]++,9,2,2,false);
        legacy.write.run();legacy.raw.run(0,400,"FILE_REFERENCE_EXPIRED",0,0,0);Utilities.stageQueue.drain();
        check(legacyWrites[0]==1&&completed[0]==2&&legacy.flags==9&&!legacy.immediate,"existing API without timing must preserve callbacks, errors and flags");
        var broken=new ConnectionsManager();var badObject=new TLObject();badObject.failDecode=true;var badTiming=new RequestTiming(3000);
        broken.sendRequestSync(badObject,(r,e)->{throw new AssertionError("failed decoding must not call completion");},null,null,0,5,2,true,badTiming);
        SystemClock.now=4000;broken.raw.run(1,0,null,1,0,0);
        check(badTiming.describe(4100).contains("phase=decode_failed")&&Utilities.stageQueue.jobs.isEmpty(),"actual decode failure path must expose the local boundary without changing its return behavior");
        System.out.println("Request timing boundary checks passed");
    }
}
'''
    return template.replace('%METHODS%','\n'.join(method(source,s) for s in signatures)).replace('%TIMING%',timing_source())

class RequestTimingTest(unittest.TestCase):
    def test_actual_native_decode_and_stage_boundaries_preserve_legacy_behavior(self):
        self.run_fixture("RequestTimingBoundaryRegression",manager_fixture())
    def test_request_phases_and_fixed_completed_durations(self):
        self.run_fixture('RequestTimingRegression',fixture())
    def run_fixture(self,name,source):
        with tempfile.TemporaryDirectory(prefix='tg-request-timing-') as directory:
            folder=Path(directory);java=folder/(name+'.java');java.write_text(source,encoding='utf-8')
            result=subprocess.run(['javac','-encoding','UTF-8','-d',str(folder),str(java)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            result=subprocess.run(['java','-cp',str(folder),name],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
if __name__=='__main__':unittest.main()
