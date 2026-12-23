"""Initial metadata probe and extractor time handoff. JDK fixtures only; no auto-build."""
from pathlib import Path
import subprocess
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]
def method(source,signature):
    start=source.index(signature); end=source.index("{",start)+1; depth=1
    while depth: depth+=(source[end]=="{")-(source[end]=="}"); end+=1
    return source[start:end]
FIXTURE=r"""
import java.util.*;
class Queue { final ArrayList<Runnable> tasks=new ArrayList<>(); void postRunnable(Runnable r){tasks.add(r);} void drain(){while(!tasks.isEmpty())tasks.remove(0).run();} }
class Utilities { static final Queue stageQueue=new Queue(); }
class DownloadTrafficAudit { static void event(String kind,int account,String file,String detail){} }
class FileLoadOperation { int continued; void continueDownloadAfterProfileChange(){continued++;} }
class FileLoader {
    %STATE%
    static final FileLoader INSTANCE=new FileLoader();
    final HashMap<String,FileLoadOperation> loadOperationPaths=new HashMap<>();
    static FileLoader getInstance(int account){return INSTANCE;}
    static void install(Object owner){videoPlaybackDownload=new VideoPlaybackDownload(owner,0,"video.mp4");}
    %METHODS%
}
class Uri { final String scheme; Uri(String scheme){this.scheme=scheme;} String getScheme(){return scheme;} }
class DataSpec {
    static final int FLAG_DONT_CACHE_IF_LENGTH_UNKNOWN=1,FLAG_ALLOW_CACHE_FRAGMENTATION=2;
    Object customData; long position;
    static class Builder {
        final DataSpec spec=new DataSpec();
        Builder setUri(Uri uri){return this;} Builder setPosition(long p){spec.position=p;return this;}
        Builder setKey(String key){return this;} Builder setFlags(int flags){return this;}
        Builder setCustomData(Object data){spec.customData=data;return this;} Builder setHttpRequestHeaders(Object headers){return this;}
        DataSpec build(){return spec;}
    }
}
class ExtractingLoadable {
    Uri uri=new Uri("tg"); long seekTimeUs; String customCacheKey;
    final Object ICY_METADATA_HEADERS=new Object();
    %BUILD_SPEC%
    DataSpec spec(long position){return buildDataSpec(position);}
}
public class InitialProbeRegression {
    static void check(boolean v,String s){if(!v)throw new AssertionError(s);}
    public static void main(String[] args){
        Object owner=new Object(); FileLoader.install(owner);
        FileLoadOperation operation=new FileLoadOperation(); FileLoader.INSTANCE.loadOperationPaths.put("video.mp4",operation);
        FileLoader.setVideoPlaybackInitialPosition(owner,30000);
        ExtractingLoadable loadable=new ExtractingLoadable();
        DataSpec header=loadable.spec(0);
        check(header.customData instanceof Long && ((Long)header.customData)==0,"header probe carries time zero even when initial player position is nonzero");
        FileLoader.onVideoPlaybackStreamOpen(0,"video.mp4",(Long)header.customData,header.position);
        check(FileLoader.isVideoPlaybackInitialProbe(0,"video.mp4"),"metadata read must retain the small probe window");
        FileLoader.onVideoPlaybackStreamOpen(1,"video.mp4",30000000,900000);
        check(FileLoader.isVideoPlaybackInitialProbe(0,"video.mp4"),"other account cannot release this video's probe");
        loadable.seekTimeUs=30000000;
        DataSpec target=loadable.spec(900000);
        FileLoader.onVideoPlaybackStreamOpen(0,"video.mp4",(Long)target.customData,target.position);
        check(!FileLoader.isVideoPlaybackInitialProbe(0,"video.mp4"),"real target load immediately releases the full request window");
        Utilities.stageQueue.drain(); check(operation.continued==1,"resolved target schedules immediate refill");
        FileLoader.setVideoPlaybackInitialPosition(owner,30000);
        FileLoader.onVideoPlaybackReady(new Object());
        check(FileLoader.isVideoPlaybackInitialProbe(0,"video.mp4"),"unrelated player ready cannot release this owner's probe");
        FileLoader.onVideoPlaybackReady(owner);
        check(!FileLoader.isVideoPlaybackInitialProbe(0,"video.mp4"),"unseekable or fully cached playback cannot remain probe-limited after ready");
        Utilities.stageQueue.drain();
        check(operation.continued==2,"probe completion and ready must not schedule two refills");
        FileLoader.onVideoPlaybackReady(owner);
        Utilities.stageQueue.drain();check(operation.continued==2,"repeated ready events do not refill");
        FileLoader.setVideoPlaybackBuffering(owner,true);
        FileLoader.setVideoPlaybackBuffering(owner,false);
        FileLoader.onVideoPlaybackReady(owner);
        Utilities.stageQueue.drain();check(operation.continued==3,"ordinary rebuffer recovery must immediately refill");
        FileLoader.setVideoPlaybackBuffering(owner,true);
        FileLoader.onVideoPlaybackReady(owner);
        FileLoader.install(new Object());
        Utilities.stageQueue.drain();check(operation.continued==3,"replaced playback cannot refill its previous window");
        loadable.uri=new Uri("https");
        check(loadable.spec(0).customData==null,"other protocols preserve custom-data behavior");
        System.out.println("Initial probe handoff checks passed");
    }
}
"""
def fixture():
    loader=(ROOT/"src/main/java/org/telegram/messenger/FileLoader.java").read_text(encoding="utf-8")
    exo=(ROOT/"src/main/java/com/google/android/exoplayer2/source/ProgressiveMediaPeriod.java").read_text(encoding="utf-8")
    state=method(loader,"private static final class VideoPlaybackDownload")+"\n    private static volatile VideoPlaybackDownload videoPlaybackDownload;"
    signatures=("private static void refillPlaybackWindow(","public static void setVideoPlaybackBuffering(","public static void setVideoPlaybackInitialPosition(","public static boolean isVideoPlaybackInitialProbe(","private static void finishInitialPlaybackPosition(","public static void onVideoPlaybackStreamOpen(","public static void onVideoPlaybackReady(")
    methods="\n".join(method(loader,s) for s in signatures)
    return FIXTURE.replace("%STATE%",state).replace("%METHODS%",methods).replace("%BUILD_SPEC%",method(exo,"private DataSpec buildDataSpec("))
class InitialProbeTest(unittest.TestCase):
    def test_probe_waits_for_real_extractor_target(self):
        with tempfile.TemporaryDirectory(prefix="tg-probe-") as directory:
            folder=Path(directory); java=folder/"InitialProbeRegression.java"; java.write_text(fixture(),encoding="utf-8")
            result=subprocess.run(["javac","-encoding","UTF-8","-d",str(folder),str(java)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            result=subprocess.run(["java","-cp",str(folder),"InitialProbeRegression"],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
if __name__=="__main__": unittest.main()
