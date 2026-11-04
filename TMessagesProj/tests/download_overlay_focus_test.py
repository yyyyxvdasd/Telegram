"""Overlay route and cover-window filtering; Java fixtures are not executed when builds are disabled."""
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]

def overlay_fixture():
    source=(ROOT/'src/main/java/org/telegram/custom/dialog/DownloadListOverlay.java').read_text(encoding='utf-8')
    source='\n'.join(x for x in source.splitlines() if not x.startswith(('package ','import '))).replace('public final class DownloadListOverlay','final class DownloadListOverlay',1)
    return r'''
import java.util.*;
class View {}
class Activity {}
class Toast {static final int LENGTH_SHORT=0;static Toast makeText(Object a,String s,int t){return new Toast();}void show(){}}
class FileLog {static void e(Exception e){}}
interface INavigationLayout {}
class ImageLoader {static Object owner;static void setPriorityCoverWindow(Object o,View root){owner=root==null?null:o;}}
class MessageObject {}
class BaseFragment {int account=1,sheets,presents;boolean fail;BottomSheetParams params;DialogsActivity shown;Activity activity=new Activity();Activity getParentActivity(){return activity;}int getCurrentAccount(){return account;}INavigationLayout[] showAsSheet(DialogsActivity f,BottomSheetParams p){sheets++;params=p;shown=f;f.params=p;f.view=new View();if(fail)throw new IllegalStateException("unavailable window");return new INavigationLayout[]{new INavigationLayout(){}};}static class BottomSheetParams {Runnable onDismiss,onOpenAnimationFinished;boolean occupyNavigationBar;}}
class DialogsActivity extends BaseFragment {View view;int searches,finished;DialogsActivity(Object args){}void setCurrentAccount(int a){account=a;}View getFragmentView(){return view;}void showSearch(boolean a,boolean downloads,boolean animated){if(downloads)searches++;}void finishFragment(){finished++;if(params!=null&&params.onDismiss!=null)params.onDismiss.run();}}
class PhotoViewer {static final PhotoViewer instance=new PhotoViewer();static boolean visible=true,same=true;int closed,opened;static boolean hasInstance(){return true;}static PhotoViewer getInstance(){return instance;}boolean isVisible(){return visible;}static boolean isShowingImage(MessageObject m){return same;}boolean closeForMediaNavigation(Runnable r){closed++;visible=false;r.run();return true;}void setParentActivity(BaseFragment f){}boolean openPhoto(ArrayList<MessageObject> d,int i,long a,long b,long t,EmptyPhotoViewerProvider p){opened++;visible=true;return true;}static class EmptyPhotoViewerProvider {}}
'''+source+r'''
public class DownloadOverlayRegression {
    static void check(boolean b,String m){if(!b)throw new AssertionError(m);}
    public static void main(String[] args){
        var parent=new BaseFragment();check(DownloadListOverlay.show(parent),"overlay should open");
        check(parent.sheets==1&&parent.presents==0&&PhotoViewer.visible&&PhotoViewer.instance.closed==0,"downloads must be a sheet above the retained player, with no player close or underlying navigation");
        check(parent.shown.account==1&&parent.shown.searches==1,"overlay must use the host account and immediately select downloads");
        parent.params.onOpenAnimationFinished.run();check(ImageLoader.owner==parent.shown,"visible cover priority follows the overlay window");
        DownloadListOverlay.show(parent);check(parent.sheets==1,"repeated taps cannot stack duplicate overlays");
        check(DownloadListOverlay.openMedia(parent.shown,new MessageObject()),"current-media tap should be handled by overlay");
        check(parent.shown.finished==1&&PhotoViewer.visible&&PhotoViewer.instance.closed==0&&ImageLoader.owner==null,"selecting the current video dismisses only the sheet and restores cover scope");
        PhotoViewer.same=false;DownloadListOverlay.show(parent);var sheet=parent.shown;parent.params.onOpenAnimationFinished.run();
        check(DownloadListOverlay.openMedia(sheet,new MessageObject()),"another preview should be handled");
        check(PhotoViewer.instance.closed==1&&PhotoViewer.instance.opened==1&&sheet.finished==1,"choosing another media replaces the viewer only then and releases the sheet first");
        check(!DownloadListOverlay.openMedia(parent,new MessageObject()),"ordinary download pages keep their normal preview route");
        parent.fail=true;check(!DownloadListOverlay.show(parent)&&PhotoViewer.visible,"a failed overlay must leave playback intact");
        parent.fail=false;check(DownloadListOverlay.show(parent),"failed show must release duplicate guard so retry works");parent.shown.finishFragment();
        System.out.println("Download overlay regression checks passed");
    }
}
'''

def cover_fixture():
    method=runpy.run_path(str(ROOT/'tests/seek_scheduling_test.py'))['method']
    source=(ROOT/'src/main/java/org/telegram/messenger/ImageLoader.java').read_text(encoding='utf-8')
    scope=method(source,'private static final class PriorityCoverWindow')
    selection=method(source,'private static boolean isCoverReceiverInPriorityWindow(')
    setter=method(source,'public static void setPriorityCoverWindow(')
    receiver=(ROOT/'src/main/java/org/telegram/messenger/ImageReceiver.java').read_text(encoding='utf-8')
    receiver_methods='\n'.join(method(receiver,s) for s in ('public void setVisibleMessageCover(','public boolean isVisibleMessageCover()','public Object getVisibleMessageCoverWindowToken()'))
    return r'''
import java.util.*;
class View {Object token;View(Object t){token=t;}Object getWindowToken(){return token;}}
class ImageReceiver {boolean visibleMessageCover=true;Object visibleMessageCoverWindowToken;View parentView;ImageReceiver(Object t){parentView=new View(t);visibleMessageCoverWindowToken=t;}%RECEIVER%}
class ImageLoader {
    static ImageLoader Instance;static volatile PriorityCoverWindow priorityCoverWindow;
    static void onMessageCoverVisibilityChanged(ImageReceiver r){}
    static class Queue {void postRunnable(Runnable r){r.run();}}Queue imageLoadQueue=new Queue();
    static class CacheImage {void updateVisibleCoverDownload(){}}Map<String,CacheImage> imageLoadingByUrl=new HashMap<>();
    %SCOPE%
    %SETTER%
    %SELECT%
    static boolean allowed(ImageReceiver r){return isCoverReceiverInPriorityWindow(r);}
}
public class DownloadCoverWindowRegression {
    static void check(boolean b,String m){if(!b)throw new AssertionError(m);}
    public static void main(String[] args){
        Object chatWindow=new Object(),sheetWindow=new Object(),owner=new Object();
        var chat=new ImageReceiver(chatWindow);var sheet=new ImageReceiver(sheetWindow);
        check(ImageLoader.allowed(chat)&&ImageLoader.allowed(sheet),"normal visible chat covers retain their existing priority");
        ImageLoader.setPriorityCoverWindow(owner,new View(sheetWindow));
        check(!ImageLoader.allowed(chat)&&ImageLoader.allowed(sheet),"only the top download-list window can reserve cover bandwidth");
        sheet.setVisibleMessageCover(false);check(!ImageLoader.allowed(sheet),"offscreen list covers never keep video paused");sheet.setVisibleMessageCover(true);
        sheet.parentView=new View(chatWindow);sheet.setVisibleMessageCover(true);check(!ImageLoader.allowed(sheet),"a recycled receiver must refresh its UI window snapshot even when its visible flag stays true");
        sheet.parentView=new View(sheetWindow);sheet.setVisibleMessageCover(true);
        ImageLoader.setPriorityCoverWindow(new Object(),null);check(!ImageLoader.allowed(chat),"a stale unrelated dismissal cannot clear the active scope");
        ImageLoader.setPriorityCoverWindow(owner,null);check(ImageLoader.allowed(chat),"dismissing the overlay restores chat covers before retained-video prefetch");
        System.out.println("Download cover-window checks passed");
    }
}
'''.replace('%SCOPE%',scope).replace('%SETTER%',setter).replace('%SELECT%',selection).replace('%RECEIVER%',receiver_methods)

class DownloadOverlayFocusTest(unittest.TestCase):
    def test_download_sheet_keeps_player_and_handles_selected_media(self):
        self.run_fixture('DownloadOverlayRegression',overlay_fixture())
    def test_cover_priority_tracks_only_the_visible_overlay_window(self):
        self.run_fixture('DownloadCoverWindowRegression',cover_fixture())
    def run_fixture(self,name,source):
        with tempfile.TemporaryDirectory(prefix='tg-download-overlay-') as directory:
            folder=Path(directory);java=folder/(name+'.java');java.write_text(source,encoding='utf-8')
            result=subprocess.run(['javac','-encoding','UTF-8','-d',str(folder),str(java)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            result=subprocess.run(['java','-cp',str(folder),name],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
if __name__=='__main__':unittest.main()
