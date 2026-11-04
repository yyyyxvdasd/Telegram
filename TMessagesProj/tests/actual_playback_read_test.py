"""A speculative MP4 open must not populate the download window before a real read.

Uses extracted production read-query and stream scheduling code. Not executed
when compilation is disabled.
"""
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]

def fixture():
    base=runpy.run_path(str(ROOT/'tests/cached_playback_continuation_test.py'))['fixture']()
    return base.split('public class CachedPlaybackContinuationRegression {')[0]+r'''
public class ActualPlaybackReadRegression {
    static void check(boolean ok,String message){if(!ok)throw new AssertionError(message);}
    public static void main(String[] args){
        FileLoadOperation op=new FileLoadOperation();FileStreamLoadOperation stream=new FileStreamLoadOperation();
        long seekMapMinimum=262779081L,actualTrack=1143311962L;
        op.setStream(stream,false,seekMapMinimum); // inherited stream from an ordinary loadFile is only a binding
        Utilities.stageQueue.drain();
        check(op.dispatches==0&&op.readPending(),"opening the minimum track offset must not populate a speculative request window");
        stream.generation++;op.setStream(stream,false,actualTrack,new FileLoadOperation.PlaybackReadDemand(stream,op,false));
        Utilities.stageQueue.drain();
        check(op.dispatches==0,"extractor reposition without a read must send no data requests");
        op.getDownloadedLengthFromOffset(actualTrack,65536,new FileLoadOperation.PlaybackReadDemand(stream,op));
        check(op.dispatches==1&&!op.readPending()&&op.playbackStreamOffset==1143311962L,
                "the real track read must immediately admit downloads at its own position");
        op.setStream(stream,false,seekMapMinimum,new FileLoadOperation.PlaybackReadDemand(stream,op,false));
        Utilities.stageQueue.drain();
        check(op.dispatches==1&&op.playbackStreamOffset==actualTrack&&op.streamOffset==actualTrack,
                "late same-open binding must not replace actual read cursor with speculative open offset");
        op.missing=false;op.getDownloadedLengthFromOffset(actualTrack+65536,65536,new FileLoadOperation.PlaybackReadDemand(stream,op));
        check(op.dispatches==2,"cached actual reads must continue downloading their following gaps");
        FileLoadOperation queued=new FileLoadOperation();queued.started=false;queued.state=FileLoadOperation.stateIdle;
        FileStreamLoadOperation queuedStream=new FileStreamLoadOperation();
        queued.setStream(queuedStream,false,seekMapMinimum,new FileLoadOperation.PlaybackReadDemand(queuedStream,queued,false));
        Utilities.stageQueue.drain();
        queued.getDownloadedLengthFromOffset(actualTrack,65536,new FileLoadOperation.PlaybackReadDemand(queuedStream,queued));
        check(!queued.readPending()&&queued.playbackStreamOffset==actualTrack&&queued.dispatches==0,
                "a queued operation must retain first read credentials before file initialization completes");
        queued.state=FileLoadOperation.stateDownloading;queued.started=true;
        queued.setStream(queuedStream,false,seekMapMinimum,new FileLoadOperation.PlaybackReadDemand(queuedStream,queued,false));
        Utilities.stageQueue.drain();
        check(queued.playbackStreamOffset==actualTrack&&!queued.readPending(),
                "starting the queued operation must preserve the first actual read target");
        System.out.println("Actual playback read admission checks passed");
    }
}
'''
class ActualPlaybackReadTest(unittest.TestCase):
    def test_open_waits_for_actual_read_without_blocking_cached_or_queued_reads(self):
        with tempfile.TemporaryDirectory(prefix='tg-actual-read-') as directory:
            folder=Path(directory);java=folder/'ActualPlaybackReadRegression.java';java.write_text(fixture(),encoding='utf-8')
            clock=folder/'android/os/SystemClock.java';clock.parent.mkdir(parents=True)
            clock.write_text('package android.os; public class SystemClock { public static long elapsedRealtime(){return 1000;} }',encoding='utf-8')
            result=subprocess.run(['javac','-encoding','UTF-8','-d',str(folder),str(clock),str(java)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            result=subprocess.run(['java','-cp',str(folder),'org.telegram.messenger.ActualPlaybackReadRegression'],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
if __name__=='__main__':unittest.main()
