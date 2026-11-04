"""Old data-source reads must not restart a new seek before Exo applies it.

Fixture only when compilation is disabled. Exercises real demand/query/seek code.
"""
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]

def fixture():
    ns=runpy.run_path(str(ROOT/'tests/cached_playback_continuation_test.py'))
    base=ns['fixture']()
    source=(ROOT/'src/main/java/org/telegram/messenger/FileLoadOperation.java').read_text(encoding='utf-8')
    method=runpy.run_path(str(ROOT/'tests/seek_scheduling_test.py'))['method']
    return base.split('public class CachedPlaybackContinuationRegression {')[0]+r'''
public class SeekAppliedBarrierRegression {
    static void check(boolean ok,String message){if(!ok)throw new AssertionError(message);}
    public static void main(String[] args){
        FileLoadOperation op=new FileLoadOperation();FileStreamLoadOperation stream=new FileStreamLoadOperation();
        op.stream=op.playbackStream=stream;op.playbackStreamGeneration=stream.generation;
        op.streamListeners=new java.util.ArrayList<>();op.streamListeners.add(stream);
        op.requestInfos.add(new FileLoadOperation.RequestInfo(0,128*1024));
        Runnable first=op.onPlaybackSeek();Utilities.stageQueue.drain();
        int before=op.dispatches;
        // UI has issued seek; Exo is still reading the previous data-source offset.
        FileLoadOperation.PlaybackReadDemand oldPosition=new FileLoadOperation.PlaybackReadDemand(stream,op);
        check(!oldPosition.isCurrent(),"a read during pending engine seek must not borrow the new serial");
        op.getDownloadedLengthFromOffset(1024,65536,oldPosition);
        check(op.dispatches==before&&op.playbackStreamGeneration==-1,"old offset cannot refill the cancelled window");
        Runnable last=op.onPlaybackSeek();Utilities.stageQueue.drain();
        first.run();Utilities.stageQueue.drain();
        check(op.confirmedPlaybackSeekSerial!=op.playbackSeekSerial,"superseded engine acknowledgements must not release the newest seek");
        int wakes=stream.wakeups;
        last.run();Utilities.stageQueue.drain();
        check(stream.wakeups>wakes,"an open/read queued before acknowledgement must wake and retry");
        Thread.currentThread().interrupt();
        check(!new FileLoadOperation.PlaybackReadDemand(stream,op).isCurrent(),"cancelled old extractor must not borrow an acknowledged serial");
        check(Thread.interrupted(),"demand validation must not consume cancellation interrupt");
        op.missing=true;stream.generation++; // new open at the final uncached seek target
        FileLoadOperation.PlaybackReadDemand target=new FileLoadOperation.PlaybackReadDemand(stream,op);
        op.getDownloadedLengthFromOffset(50*1024*1024L,65536,target);
        check(op.dispatches==before+1&&op.streamStartOffset==52428800L,"only the final target may refill after engine acknowledgement");
        int targetDispatches=op.dispatches;
        op.getDownloadedLengthFromOffset(1024,65536,oldPosition);
        check(op.dispatches==targetDispatches&&op.streamStartOffset==52428800L,"a delayed old read cannot become valid after acknowledgement");
        Runnable buffered=op.onPlaybackSeek();Utilities.stageQueue.drain();
        buffered.run();Utilities.stageQueue.drain();op.missing=false;
        int generation=stream.generation;
        op.getDownloadedLengthFromOffset(60*1024*1024L,65536,new FileLoadOperation.PlaybackReadDemand(stream,op));
        check(stream.generation==generation&&op.dispatches==targetDispatches+1&&op.streamStartOffset==62914560L,
                "confirmed buffered seek must continue prefetch with no new open");
        op.onPlaybackSeek();Utilities.stageQueue.drain();
        check(op.confirmedPlaybackSeekSerial!=op.playbackSeekSerial,"pending seek holds its barrier");
        op.releasePlaybackSeekBarrier();
        check(new FileLoadOperation.PlaybackReadDemand(stream,op).isCurrent(),"exiting playback must not strand background download or next playback on a dropped acknowledgement");
        System.out.println("Seek acknowledgement barrier checks passed");
    }
}
'''


def player_fixture():
    method=runpy.run_path(str(ROOT/'tests/seek_scheduling_test.py'))['method']
    video=(ROOT/'src/main/java/org/telegram/ui/Components/VideoPlayer.java').read_text(encoding='utf-8')
    loader=(ROOT/'src/main/java/org/telegram/messenger/FileLoader.java').read_text(encoding='utf-8')
    source=r'''
package org.telegram.messenger;
import java.util.*;
import java.util.concurrent.CountDownLatch;
class Utilities {static int parseInt(String value){return Integer.parseInt(value);}}
class Uri {String getScheme(){return "tg";}String getAuthority(){return "video.mp4";}String getQueryParameter(String key){return "0";}}
class SeekParameters {static final SeekParameters CLOSEST_SYNC=new SeekParameters(),EXACT=new SeekParameters();}
class FileLoader {
    static final FileLoader instance=new FileLoader();int requested,acknowledged;
    static FileLoader getInstance(int account){return instance;}
    Runnable onVideoPlaybackSeek(String file){requested++;return ()->acknowledged++;}
    %AWAIT%
    void waitForOperation(CountDownLatch latch){awaitFileLoadOperation(latch,true);}
}
class FakePlayer {
    interface Target {void handleMessage(int type,Object payload);}
    final ArrayDeque<Runnable> messages=new ArrayDeque<>(); long position;
    void setSeekParameters(SeekParameters params){}
    void seekTo(long position){messages.add(()->this.position=position);}
    Object getPlaybackLooper(){return this;}
    Message createMessage(Target target){return new Message(target);}
    class Message {
        final Target target;Message(Target target){this.target=target;}
        Message setLooper(Object looper){if(looper!=FakePlayer.this)throw new AssertionError("ack must run on playback looper");return this;}
        void send(){messages.add(()->target.handleMessage(0,null));}
    }
}
public class VideoPlayerSeekBarrierRegression {
    final FakePlayer player=new FakePlayer();final Uri currentUri=new Uri();
    %SEEK%
    static void check(boolean ok,String message){if(!ok)throw new AssertionError(message);}
    public static void main(String[] args)throws Exception{
        VideoPlayerSeekBarrierRegression video=new VideoPlayerSeekBarrierRegression();
        video.seekTo(50000,false);
        check(FileLoader.instance.requested==1&&FileLoader.instance.acknowledged==0,"UI invalidates old seek without acknowledging it immediately");
        video.player.messages.remove().run();
        check(video.player.position==50000&&FileLoader.instance.acknowledged==0,"engine seek must run before acknowledgement");
        video.player.messages.remove().run();
        check(FileLoader.instance.acknowledged==1,"only the queued playback-thread message confirms the seek");
        CountDownLatch operationReady=new CountDownLatch(1);
        Thread worker=new Thread(operationReady::countDown);worker.start();
        Thread.currentThread().interrupt();FileLoader.instance.waitForOperation(operationReady);
        check(operationReady.getCount()==0&&Thread.interrupted(),"operation wait must complete while preserving loader cancellation");
        worker.join();
        System.out.println("Video player seek barrier and cancellation wait checks passed");
    }
}
'''
    return source.replace('%SEEK%',method(video,'public void seekTo(long positionMs, boolean fast)')).replace('%AWAIT%',method(loader,'private void awaitFileLoadOperation('))

class SeekAppliedBarrierTest(unittest.TestCase):
    def test_player_confirms_seek_on_playback_thread(self):
        self.run_fixture("VideoPlayerSeekBarrierRegression",player_fixture())
    def test_old_reads_cannot_refill_before_engine_applies_seek(self):
        self.run_fixture("SeekAppliedBarrierRegression",fixture())
    def run_fixture(self,name,source):
        with tempfile.TemporaryDirectory(prefix='tg-seek-barrier-') as directory:
            folder=Path(directory);java=folder/(name+'.java');java.write_text(source,encoding='utf-8')
            clock=folder/'android/os/SystemClock.java';clock.parent.mkdir(parents=True)
            clock.write_text('package android.os; public class SystemClock { public static long elapsedRealtime(){return 1000;} }',encoding='utf-8')
            result=subprocess.run(['javac','-encoding','UTF-8','-d',str(folder),str(clock),str(java)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            result=subprocess.run(['java','-cp',str(folder),'org.telegram.messenger.'+name],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
if __name__=='__main__':unittest.main()
