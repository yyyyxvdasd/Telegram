"""New-media navigation ordering and exclusive video-to-video handoff. Assembly only when builds are disabled."""
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]

def fixture():
    method=runpy.run_path(str(ROOT/'tests/seek_scheduling_test.py'))['method']
    viewer=(ROOT/'src/main/java/org/telegram/ui/PhotoViewer.java').read_text(encoding='utf-8')
    template=r'''
import java.util.*;
class DownloadTrafficAudit {static void anomaly(String c,int a,String f,String d){}static void event(String c,int a,String f,String d){}}
class FileLoader {
    static String target;static final List<String> events=new ArrayList<>();
    static FileLoader getInstance(int account){return new FileLoader();}void cancelLoadFile(Object doc){events.add("cancel");}
    static void setVideoPlaybackDownload(Object owner,int account,String file){target=file;events.add("target:"+file);}
}
class TLObject {}
class TLRPC {static class Document extends TLObject {}}
class SharedConfig {static boolean streamMedia=true,autoplay=true;static boolean isAutoplayVideo(){return autoplay;}}
class DialogObject {static boolean isEncryptedDialog(long id){return false;}}
class PhotoViewer {
    static final int EDIT_MODE_NONE=0;
    Object parentActivity=new Object(),placeProvider=new Object();int currentEditMode,currentAccount;
    boolean isVisible=true,animating,dontAutoPlay,playerAutoStarted;Runnable afterMediaNavigation;int closes,currentIndex;
    Object currentPageBlock;static class PageAdapter {TLObject getMedia(int index){return new TLRPC.Document();}}PageAdapter pageBlocksAdapter;
    static class GroupedPhotos {void setAnimateBackground(boolean b){}}GroupedPhotos groupedPhotosListView;
    static class Tagged {Object getTag(){return null;}}Tagged qualityChooseView;
    static class MessageObject {int currentAccount;boolean streamable=true;boolean canStreamVideo(){return streamable;}long getDialogId(){return 1;}Object getDocument(){return this;}}MessageObject currentMessageObject=new MessageObject();
    String[] currentFileNames={"second.mp4"};
    static class Window {boolean attached=true;Object getParent(){return attached?this:null;}}Window windowView=new Window();
    boolean checkAnimation(){return animating;}
    void closePhoto(boolean animated,boolean edit){closes++;}
    void releasePlayer(boolean close,boolean releaseDownload){FileLoader.events.add("release:"+releaseDownload);if(releaseDownload){FileLoader.target=null;FileLoader.events.add("unrestricted");}}
    void finish(){finishMediaNavigation();}void handoff(boolean video){releasePlayerForMediaSwitch(video);}void next(){switchToNextIndex(1,true);}
    void setImageIndex(int index,boolean init,boolean caption){currentIndex=index;releasePlayerForMediaSwitch(true);}
    boolean shouldMessageObjectAutoPlayed(MessageObject m){return false;}boolean shouldIndexAutoPlayed(int index){return false;}void onActionClick(boolean b){}void checkProgress(int a,boolean b,boolean c){}void checkFullscreenButton(){}
    %METHODS%
}
public class DownloadListHandoffRegression {
    static void check(boolean b,String m){if(!b)throw new AssertionError(m);}
    public static void main(String[] args){
        var viewer=new PhotoViewer();int[] navigation={0};
        check(viewer.closeForMediaNavigation(()->navigation[0]++),"video should accept a guarded close-and-open request");
        check(viewer.closes==1&&navigation[0]==0,"downloads must not navigate while the overlay is still present");
        check(!viewer.closeForMediaNavigation(()->navigation[0]+=10),"double taps must not replace or duplicate pending navigation");
        viewer.windowView.attached=false;viewer.finish();viewer.finish();
        check(navigation[0]==1,"overlay completion must navigate exactly once");
        viewer.animating=true;check(!viewer.closeForMediaNavigation(()->navigation[0]++),"an animation must not silently queue navigation behind an unclosed overlay");
        viewer.animating=false;viewer.currentEditMode=1;check(!viewer.closeForMediaNavigation(()->navigation[0]++),"media edits must not be discarded by a list shortcut");
        viewer.currentEditMode=0;viewer.windowView.attached=true;check(viewer.closeForMediaNavigation(()->navigation[0]++),"normal viewer can request close again");
        viewer.finish();check(navigation[0]==1&&viewer.afterMediaNavigation==null,"failed overlay removal must not navigate or leak a stale callback");
        FileLoader.target="first.mp4";FileLoader.events.clear();viewer.handoff(true);
        check(FileLoader.target.equals("second.mp4")&&FileLoader.events.equals(Arrays.asList("target:second.mp4","release:false")),"new video must take ownership before old player releases without any unrestricted interval");
        FileLoader.events.clear();viewer.handoff(false);
        check(FileLoader.target==null&&FileLoader.events.contains("unrestricted"),"switching to a non-video must restore ordinary downloads");
        FileLoader.events.clear();viewer.currentMessageObject.streamable=false;viewer.handoff(true);
        check(FileLoader.target==null,"a non-streamable file must not be blocked waiting for a data source that opens only after full download");
        viewer.currentMessageObject.streamable=true;SharedConfig.autoplay=false;viewer.handoff(true);
        check(FileLoader.target==null,"merely browsing a video with autoplay disabled must not reserve bandwidth indefinitely");
        SharedConfig.autoplay=true;FileLoader.target="first.mp4";FileLoader.events.clear();viewer.next();
        check(FileLoader.target.equals("second.mp4")&&!FileLoader.events.contains("unrestricted"),"the actual switchToNextIndex entry must not release exclusivity before setImageIndex hands off the target");
        System.out.println("Download-list handoff checks passed");
    }
}
'''
    signatures=('public boolean closeForMediaNavigation(','private void finishMediaNavigation()','private void releasePlayerForMediaSwitch(','private void switchToNextIndex(')
    return template.replace('%METHODS%','\n'.join(method(viewer,s) for s in signatures))

def status_fixture():
    method=runpy.run_path(str(ROOT/'tests/seek_scheduling_test.py'))['method']
    cell=(ROOT/'src/main/java/org/telegram/ui/Cells/SharedDocumentCell.java').read_text(encoding='utf-8')
    return r'''
class FileLoader {static int priority;static boolean allowed=true,video,cover,retained;static FileLoader getInstance(int a){return new FileLoader();}int getDownloadListPriority(String f){return priority;}static boolean isDownloadAllowed(int a,String f){return allowed;}static boolean isVideoPlaybackActive(){return video;}static boolean hasVisibleCoverDownloads(){return cover;}static boolean hasRetainedDownloadTarget(){return retained;}}
class SharedDocumentCell {
    boolean showDownloadQueueState=true,loaded;int currentAccount;
    static class Message {Object getDocument(){return this;}String getFileName(){return "first.mp4";}}Message message=new Message();
    %STATUS%
}
public class DownloadListStatusRegression {
    static void check(boolean b,String m){if(!b)throw new AssertionError(m);}
    public static void main(String[] args){
        var cell=new SharedDocumentCell();
        FileLoader.priority=0;check(cell.getDownloadQueueStatus().equals("下载中"),"only active admitted operations are marked downloading");
        FileLoader.priority=1;check(cell.getDownloadQueueStatus().equals("排队中"),"registration alone is not active downloading");
        FileLoader.allowed=false;FileLoader.video=true;check(cell.getDownloadQueueStatus().equals("等待当前视频"),"previous video must show that its bandwidth is held for current playback");
        FileLoader.cover=true;check(cell.getDownloadQueueStatus().equals("等待封面"),"cover precedence has a distinct reason");
        FileLoader.video=false;FileLoader.cover=false;FileLoader.retained=true;
        check(cell.getDownloadQueueStatus().equals("非优先任务，已暂停"),"other tasks stay visibly paused after playback instead of implying automatic restoration");
        FileLoader.priority=2;check(cell.getDownloadQueueStatus().equals("已暂停"),"manually stopped tasks are distinct from priority waits");
        cell.loaded=true;check(cell.getDownloadQueueStatus().isEmpty(),"completed files have no active queue label");
        cell.loaded=false;cell.showDownloadQueueState=false;check(cell.getDownloadQueueStatus().isEmpty(),"document cells outside downloads retain their previous presentation");
        System.out.println("Download-list status checks passed");
    }
}
'''.replace('%STATUS%',method(cell,'private String getDownloadQueueStatus()').replace('private String','String',1))

class DownloadListHandoffTest(unittest.TestCase):
    def test_overlay_closes_before_navigation_and_new_video_keeps_exclusivity(self):
        self.run_fixture('DownloadListHandoffRegression',fixture())
    def test_queued_and_active_downloads_have_distinct_list_labels(self):
        self.run_fixture('DownloadListStatusRegression',status_fixture())
    def run_fixture(self,name,source):
        with tempfile.TemporaryDirectory(prefix='tg-download-list-') as directory:
            folder=Path(directory);java=folder/(name+'.java');java.write_text(source,encoding='utf-8')
            result=subprocess.run(['javac','-encoding','UTF-8','-d',str(folder),str(java)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            result=subprocess.run(['java','-cp',str(folder),name],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
if __name__=='__main__':unittest.main()
