"""Cached reads must resume prefetch after a seek without a new data-source open.

The Java fixture uses real read-query/seek scheduling code. Do not run when
compilation is disabled; fixture assembly alone does not execute the regression.
"""
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]

def fixture():
    base=runpy.run_path(str(ROOT/'tests/seek_scheduling_test.py'))
    method=base['method']
    source=(ROOT/'src/main/java/org/telegram/messenger/FileLoadOperation.java').read_text(encoding='utf-8')
    signatures=(
        'static final class PlaybackReadDemand',
        'public void setStream(',
        'public void setStream(FileLoadOperationStream stream, boolean streamPriority, long streamOffset, PlaybackReadDemand demand)',
        'private boolean isPlaybackReadPending()',
        'public synchronized Runnable onPlaybackSeek()',
        'private synchronized void onPlaybackSeekApplied(',
        'public synchronized void releasePlaybackSeekBarrier()',
        'private void schedulePlaybackPrefetchRestore()',
        'private void restorePlaybackPrefetch()',
        'public boolean isPlaybackPrefetchLimited()',
        'private long getPlaybackPipelineBytes()',
        'private long getPlaybackPrefetchRemainingBytes()',
        'private void applyPlaybackSeek(',
        'private void reconcilePlaybackSeekRequests(',
        'private boolean isPlaybackSeekRequestUseful(',
        'private void notifyStreamListeners()',
        'private void updatePlaybackStreamOffset(',
        'private int recoverSlowPlaybackRequest(',
        'private int getPlaybackRequestLimit()',
        'private void makePlaybackRequestSlot(',
        'public boolean start()',
        'protected void removeStreamListener(',
    )
    try:
        query=method(source,'protected long[] getDownloadedLengthFromOffset(final long offset, final long length, final PlaybackReadDemand demand)')
    except ValueError:
        # Exercise the pre-fix cached-query behavior with the test demand argument.
        query=method(source,'protected long[] getDownloadedLengthFromOffset(final long offset, final long length)')
        query=query.replace('final long length)', 'final long length, final PlaybackReadDemand demand)',1)
    fixture=base['FIXTURE'].split('public class SeekRegression {')[0]
    fixture=fixture.replace('static final int stateIdle = 0, stateDownloading = 1;', 'static final int stateIdle = 0, stateDownloading = 1, stateFinished = 2;')
    fixture=fixture.replace('static void e(String s) {}', 'static void e(String s) {} static void e(Throwable e) { throw new AssertionError(e); }')
    fixture=fixture.replace('%METHODS%', '\n'.join(method(source,s) for s in signatures)+'\n'+query)
    # The existing fixture simulates stageQueue; await drains that controlled queue.
    fixture+='''
class CountDownLatch {
    int count; CountDownLatch(int count){this.count=count;}
    void countDown(){count--;}
    void await() throws InterruptedException {if(Thread.interrupted())throw new InterruptedException();Utilities.stageQueue.drain();if(count!=0)throw new AssertionError("query did not release its waiter");}
}
public class CachedPlaybackContinuationRegression {
    static void check(boolean ok,String message){if(!ok)throw new AssertionError(message);}
    public static void main(String[] args){
        FileLoadOperation op=new FileLoadOperation();FileStreamLoadOperation stream=new FileStreamLoadOperation();
        op.stream=op.playbackStream=stream;op.playbackStreamGeneration=stream.generation;
        op.playbackStreamOffset=1024;op.streamStartOffset=0;
        op.requestInfos.add(new FileLoadOperation.RequestInfo(0,128*1024));
        op.onPlaybackSeek().run();Utilities.stageQueue.drain();
        check(op.requestInfos.size()==1&&op.playbackStreamGeneration==-1,"seek invalidates the reader while deferring cancellation until the latest actual cursor is known");
        op.missing=false; // target bytes are already on disk, no loadStreamFile/open occurs
        long[] cached=op.getDownloadedLengthFromOffset(50*1024*1024L,65536,new FileLoadOperation.PlaybackReadDemand(stream,op));
        check(cached[0]==65536,"cached bytes must remain immediately readable");
        check(op.dispatches==1&&op.streamStartOffset==52428800L,"a cached read must resume prefetch from its current position");
        check(op.playbackStreamGeneration==stream.generation,"same-open cached reads must rebind after a seek");
        op.start();
        check(op.queueStartOffset==52428800L,"queue restart after a cached read must retain the latest read position");
        FileLoadOperation.PlaybackReadDemand staleSeek=new FileLoadOperation.PlaybackReadDemand(stream,op);
        op.onPlaybackSeek().run();Utilities.stageQueue.drain();int before=op.dispatches;
        long[] stale=op.getDownloadedLengthFromOffset(1024,65536,staleSeek);
        check(stale[0]==0&&op.dispatches==before,"reads from a superseded seek must not advance or resume its old window");
        FileLoadOperation.PlaybackReadDemand staleOpen=new FileLoadOperation.PlaybackReadDemand(stream,op);stream.generation++;
        op.getDownloadedLengthFromOffset(1024,65536,staleOpen);
        check(op.dispatches==before,"reads from a closed open generation must not start requests");
        op.missing=true;
        long[] missing=op.getDownloadedLengthFromOffset(60*1024*1024L,65536,new FileLoadOperation.PlaybackReadDemand(stream,op));
        check(missing[0]==0&&op.dispatches==before+1&&op.playbackUrgentOffset==62914560L,"uncached reads must still request their exact target urgently");
        op.state=FileLoadOperation.stateFinished;op.missing=false;before=op.dispatches;
        long[] finished=op.getDownloadedLengthFromOffset(0,65536,new FileLoadOperation.PlaybackReadDemand(stream,op));
        check(finished[0]==65536&&finished[1]==1&&op.dispatches==before,"fully cached files need no network requests");
        Thread.currentThread().interrupt();
        op.getDownloadedLengthFromOffset(0,65536,new FileLoadOperation.PlaybackReadDemand(stream,op));
        check(Thread.interrupted(),"cancelled query must preserve the loader interrupt");
        Utilities.stageQueue.drain();
        FileLoader.videoActive=false;FileLoader.retained=true;
        var retained=new FileLoadOperation();var oldStream=new FileStreamLoadOperation();
        retained.streamListeners=new java.util.ArrayList<>();retained.streamListeners.add(oldStream);retained.stream=retained.playbackStream=oldStream;
        retained.playbackStreamGeneration=oldStream.generation;retained.playbackStreamOffset=52428923L;
        var useful=new FileLoadOperation.RequestInfo(52428800,524288);retained.requestInfos.add(useful);
        oldStream.generation++;retained.removeStreamListener(oldStream);Utilities.stageQueue.drain();
        check(retained.playbackStream==null&&retained.streamStartOffset==52428800L&&retained.requestInfos.contains(useful),"latest-video source close preserves the read cursor and in-flight data for post-playback continuation");
        check(retained.dispatches==1,"closing the latest source refills prefetch without requiring another player read");
        FileLoader.retained=false;
        System.out.println("Cached playback continuation checks passed");
    }
}
'''
    return fixture

class CachedPlaybackContinuationTest(unittest.TestCase):
    def test_cached_seek_resumes_prefetch_without_reopen(self):
        with tempfile.TemporaryDirectory(prefix='tg-cached-continuation-') as directory:
            folder=Path(directory);java=folder/'CachedPlaybackContinuationRegression.java'
            java.write_text(fixture(),encoding='utf-8')
            clock=folder/'android/os/SystemClock.java';clock.parent.mkdir(parents=True)
            clock.write_text('package android.os; public class SystemClock { public static long elapsedRealtime(){return 1000;} }',encoding='utf-8')
            result=subprocess.run(['javac','-encoding','UTF-8','-d',str(folder),str(clock),str(java)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            result=subprocess.run(['java','-cp',str(folder),'org.telegram.messenger.CachedPlaybackContinuationRegression'],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
if __name__=='__main__':unittest.main()
