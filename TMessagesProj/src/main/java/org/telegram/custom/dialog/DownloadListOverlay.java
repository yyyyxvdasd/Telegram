package org.telegram.custom.dialog;

import android.widget.Toast;

import org.telegram.messenger.FileLog;
import org.telegram.messenger.ImageLoader;
import org.telegram.messenger.MessageObject;
import org.telegram.ui.ActionBar.BaseFragment;
import org.telegram.ui.ActionBar.INavigationLayout;
import org.telegram.ui.DialogsActivity;
import org.telegram.ui.PhotoViewer;

import java.util.ArrayList;

/** Full existing download UI in a dialog window above PhotoViewer, preserving its player. */
public final class DownloadListOverlay {
    private static DialogsActivity sheet;
    private static BaseFragment host;

    private DownloadListOverlay() {}

    public static boolean show(BaseFragment parent) {
        if (sheet != null) return true;
        if (parent == null || parent.getParentActivity() == null) return false;
        DialogsActivity downloads = new DialogsActivity(null);
        downloads.setCurrentAccount(parent.getCurrentAccount());
        BaseFragment.BottomSheetParams params = new BaseFragment.BottomSheetParams();
        params.occupyNavigationBar = true;
        params.onDismiss = () -> {
            ImageLoader.setPriorityCoverWindow(downloads, null);
            if (sheet == downloads) { sheet = null; host = null; }
        };
        params.onOpenAnimationFinished = () -> {
            if (sheet == downloads) ImageLoader.setPriorityCoverWindow(downloads, downloads.getFragmentView());
        };
        sheet = downloads;
        host = parent;
        try {
            INavigationLayout[] layouts = parent.showAsSheet(downloads, params);
            if (layouts == null || layouts.length == 0 || layouts[0] == null) {
                downloads.finishFragment();
                if (sheet == downloads) { sheet = null; host = null; }
                return false;
            }
            downloads.showSearch(true, true, false);
            ImageLoader.setPriorityCoverWindow(downloads, downloads.getFragmentView());
            return true;
        } catch (Exception e) {
            FileLog.e(e);
            downloads.finishFragment();
            if (sheet == downloads) { sheet = null; host = null; }
            return false;
        }
    }

    /** Preserve the current video on a same-media tap; replace it only for a newly selected preview. */
    public static boolean openMedia(BaseFragment requester, MessageObject message) {
        if (sheet == null || requester != sheet) return false;
        DialogsActivity currentSheet = sheet;
        BaseFragment origin = host;
        if (origin == null || origin.getParentActivity() == null) return true;
        if (PhotoViewer.hasInstance() && PhotoViewer.isShowingImage(message)) {
            currentSheet.finishFragment();
            return true;
        }
        Runnable open = () -> {
            currentSheet.finishFragment();
            if (origin.getParentActivity() == null) return;
            PhotoViewer viewer = PhotoViewer.getInstance();
            viewer.setParentActivity(origin);
            ArrayList<MessageObject> documents = new ArrayList<>();
            documents.add(message);
            viewer.openPhoto(documents, 0, 0, 0, 0, new PhotoViewer.EmptyPhotoViewerProvider());
        };
        if (PhotoViewer.hasInstance() && PhotoViewer.getInstance().isVisible()) {
            if (!PhotoViewer.getInstance().closeForMediaNavigation(open)) {
                Toast.makeText(origin.getParentActivity(), "视频正在切换或编辑，请稍后重试", Toast.LENGTH_SHORT).show();
            }
        } else {
            open.run();
        }
        return true;
    }
}
