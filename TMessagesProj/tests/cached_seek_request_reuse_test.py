"""Retain useful requests across cached seeks; drop unrelated windows after the actual read.
Do not execute unittest when compilation is disabled: only assemble fixture().
"""
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]
def fixture():
    method=runpy.run_path(str(ROOT/'tests/seek_scheduling_test.py'))['method']
    source=(ROOT/'src/main/java/org/telegram/messenger/FileLoadOperation.java').read_text(encoding='utf-8')
    base=runpy.run_path(str(ROOT/'tests/cached_playback_continuation_test.py'))['fixture']().split('public class CachedPlaybackContinuationRegression {')[0]
    base=base.replace('Object notLoadedBytesRanges = new Object(), notRequestedBytesRanges = new Object();','static class Range {long start,end;Range(long s,long e){start=s;end=e;}}\n    ArrayList<Range> notLoadedBytesRanges=new ArrayList<>(); Object notRequestedBytesRanges=new Object();')
    base=base.replace('long getDownloadedLengthFromOffsetInternal(Object ranges, long offset, long length) { return missing ? 0 : length; }',method(source,'private long getDownloadedLengthFromOffsetInternal('))
    return base+r'''
public class CachedSeekRequestReuseRegression {
    static void check(boolean b,String m){if(!b)throw new AssertionError(m);}
    static void seek(FileLoadOperation op,FileStreamLoadOperation stream,long offset){
        Runnable acknowledged=op.onPlaybackSeek();Utilities.stageQueue.drain();
        acknowledged.run();Utilities.stageQueue.drain();
        op.getDownloadedLengthFromOffset(offset,4096,new FileLoadOperation.PlaybackReadDemand(stream,op));
    }
    public static void main(String[] args){
        var op=new FileLoadOperation();var stream=new FileStreamLoadOperation();
        op.currentDownloadChunkSize=524288;op.currentMaxDownloadRequests=16;op.totalBytesCount=600000000;
        op.stream=op.playbackStream=stream;op.playbackStreamGeneration=stream.generation;
        op.notLoadedBytesRanges.add(new FileLoadOperation.Range(0,1048576));
        op.notLoadedBytesRanges.add(new FileLoadOperation.Range(350748672,400000000));
        op.notLoadedBytesRanges.add(new FileLoadOperation.Range(450000000,600000000));
        var original=new java.util.ArrayList<FileLoadOperation.RequestInfo>();
        for(int i=0;i<16;i++){var part=new FileLoadOperation.RequestInfo(350748672L+i*524288,524288);part.requestToken=100+i;original.add(part);op.requestInfos.add(part);}
        long[] cachedPositions={314424290,317591052,320757739,324983020,311056462,323701030,334229688};
        for(long position:cachedPositions){
            seek(op,stream,position);
            check(op.requestInfos.equals(original)&&op.clears==0,"cached seeks with the same next gap must retain all existing request objects and tokens");
            for(var part:original)check(!part.cancelled&&part.playbackSeekSerial==op.playbackSeekSerial,"retained payloads belong to the current seek and must remain usable");
        }
        var oldDemand=new FileLoadOperation.PlaybackReadDemand(stream,op);
        Runnable next=op.onPlaybackSeek();Utilities.stageQueue.drain();int before=op.dispatches;
        check(op.requestInfos.equals(original),"unknown seek destination must not discard a possibly useful window");
        op.getDownloadedLengthFromOffset(100,4096,oldDemand);
        check(op.dispatches==before&&op.requestInfos.equals(original),"an old read cannot refill or reconcile before the new seek acknowledgement");
        next.run();Utilities.stageQueue.drain();
        op.getDownloadedLengthFromOffset(500000123,4096,new FileLoadOperation.PlaybackReadDemand(stream,op));
        check(op.requestInfos.isEmpty()&&op.clears==1&&op.playbackUrgentOffset==500000123,"an uncached jump must cancel the unrelated window and prioritize the exact new byte");

        var partial=new FileLoadOperation();var reader=new FileStreamLoadOperation();
        partial.currentDownloadChunkSize=524288;partial.currentMaxDownloadRequests=4;partial.totalBytesCount=100000000;
        partial.stream=partial.playbackStream=reader;partial.playbackStreamGeneration=reader.generation;
        partial.notLoadedBytesRanges.add(new FileLoadOperation.Range(50000000,100000000));
        var behind=new FileLoadOperation.RequestInfo(1000000,524288);behind.requestToken=201;
        var useful=new FileLoadOperation.RequestInfo(50000000,524288);useful.requestToken=202;
        var future=new FileLoadOperation.RequestInfo(50524288,524288);future.requestToken=203;
        var far=new FileLoadOperation.RequestInfo(90000000,524288);far.requestToken=204;
        partial.requestInfos.add(behind);partial.requestInfos.add(useful);partial.requestInfos.add(future);partial.requestInfos.add(far);
        var delayed=new FileLoadOperation.RequestInfo(51048576,524288);delayed.response=new FileLoadOperation.Response();
        var obsolete=new FileLoadOperation.RequestInfo(95000000,524288);obsolete.response=new FileLoadOperation.Response();
        partial.delayedRequestInfos.add(delayed);partial.delayedRequestInfos.add(obsolete);
        seek(partial,reader,50000123);
        check(partial.requestInfos.size()==2&&partial.requestInfos.contains(useful)&&partial.requestInfos.contains(future),"unaligned target keeps its containing chunk and nearby future requests");
        check(behind.cancelled&&far.cancelled&&!useful.cancelled,"only requests outside the new forward window are cancelled");
        check(partial.delayedRequestInfos.size()==1&&partial.delayedRequestInfos.contains(delayed)&&!delayed.response.freed&&obsolete.response.freed,"useful delayed data survives and obsolete buffers are released");
        check(partial.returnedStart==95000000&&partial.returnedEnd==95524288,"discarded delayed range must be requestable again");
        System.out.println("Cached seek request reuse regression checks passed");
    }
}
'''
class CachedSeekRequestReuseTest(unittest.TestCase):
    def test_repeated_cached_seeks_reuse_requests_and_new_gap_retargets(self):
        with tempfile.TemporaryDirectory(prefix='tg-seek-reuse-') as directory:
            folder=Path(directory);java=folder/'CachedSeekRequestReuseRegression.java';java.write_text(fixture(),encoding='utf-8')
            clock=folder/'android/os/SystemClock.java';clock.parent.mkdir(parents=True);clock.write_text('package android.os; public class SystemClock { public static long elapsedRealtime(){return 1000;} }',encoding='utf-8')
            result=subprocess.run(['javac','-encoding','UTF-8','-d',str(folder),str(clock),str(java)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            result=subprocess.run(['java','-cp',str(folder),'org.telegram.messenger.CachedSeekRequestReuseRegression'],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
if __name__=='__main__': unittest.main()
