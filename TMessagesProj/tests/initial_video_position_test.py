"""Prepare streaming playback at the saved position before loading. JDK harness only."""
from pathlib import Path
import subprocess
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]
def method(source, signature):
    start=source.index(signature); end=source.index("{",start)+1; depth=1
    while depth: depth+=(source[end]=="{")-(source[end]=="}"); end+=1
    return source[start:end]
FIXTURE=r"""
class C { static final long TIME_UNSET=-9223372036854775807L; }
class Uri { String getScheme() { return "tg"; } }
class FileLoader { static final int PRIORITY_HIGH=3; }
class MediaSource {}
class FakePlayer {
    boolean positioned, prepared; long start=-1;
    void setMediaSource(MediaSource source, boolean reset) { positioned=false; }
    void setMediaSource(MediaSource source, long position) { positioned=true; start=position; }
    void prepare() { prepared=true; if(!positioned) start=-1; }
}
class VideoPlayer {
    Uri videoUri,audioUri,currentUri; String videoType,audioType;
    boolean loopingMediaSource,videoPlayerReady,mixedAudio,isStreaming;
    FakePlayer player=new FakePlayer();
    void ensurePlayerCreated() {}
    MediaSource mediaSourceFromUri(Uri uri,String type) { return new MediaSource(); }
    %PREPARE_METHODS%
}
public class InitialVideoPositionRegression {
    %POSITION_METHOD%
    static void check(boolean value,String message) { if(!value) throw new AssertionError(message); }
    public static void main(String[] args) {
        check(getInitialVideoPositionMs(0.25f,120000)==30000,"restore position from known duration before preparing");
        check(getInitialVideoPositionMs(0,120000)==C.TIME_UNSET,"start from zero preserves default behavior");
        check(getInitialVideoPositionMs(0.5f,0)==C.TIME_UNSET,"unknown duration keeps deferred seek fallback");
        check(getInitialVideoPositionMs(Float.NaN,120000)==C.TIME_UNSET,"invalid progress cannot become a bogus initial position");
        VideoPlayer video=new VideoPlayer();
        video.preparePlayer(new Uri(),"other",FileLoader.PRIORITY_HIGH,30000);
        check(video.player.prepared && video.player.positioned && video.player.start==30000,"set initial position before prepare starts loading");
        video.preparePlayer(new Uri(),"other",FileLoader.PRIORITY_HIGH,C.TIME_UNSET);
        check(video.player.prepared && !video.player.positioned,"default prepare remains compatible");
        System.out.println("Initial video position checks passed");
    }
}
"""
def fixture():
    viewer=(ROOT/"src/main/java/org/telegram/ui/PhotoViewer.java").read_text(encoding="utf-8")
    player=(ROOT/"src/main/java/org/telegram/ui/Components/VideoPlayer.java").read_text(encoding="utf-8")
    prepare=method(player,"public void preparePlayer(Uri uri, String type, int priority, long startPositionMs)")
    position=method(viewer,"private static long getInitialVideoPositionMs(")
    return FIXTURE.replace("%PREPARE_METHODS%",prepare).replace("%POSITION_METHOD%",position)
class InitialVideoPositionTest(unittest.TestCase):
    def test_restore_position_is_set_before_preparing(self):
        with tempfile.TemporaryDirectory(prefix="tg-initial-position-") as directory:
            folder=Path(directory); java=folder/"InitialVideoPositionRegression.java"; java.write_text(fixture(),encoding="utf-8")
            result=subprocess.run(["javac","-encoding","UTF-8","-d",str(folder),str(java)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            result=subprocess.run(["java","-cp",str(folder),"InitialVideoPositionRegression"],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
if __name__=="__main__": unittest.main()
