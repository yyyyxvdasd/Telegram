"""Batch resource deletion uses a count chooser and the existing explicit confirmation. No Java execution when builds are disabled."""
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]
def fixture():
    method=runpy.run_path(str(ROOT/'tests/seek_scheduling_test.py'))['method']
    source=(ROOT/'src/main/java/org/telegram/ui/Components/SearchViewPager.java').read_text(encoding='utf-8')
    template=r'''
import java.util.*;
interface DialogInterface {int BUTTON_POSITIVE=-1;void dismiss();}
interface Listener {void click(DialogInterface d,int which);}
class TextView {void setTextColor(int c){}}
class AlertDialog implements DialogInterface {static Builder last;void clickPositive(){last.positive.click(this,-1);}public void dismiss(){}Object getButton(int id){return new TextView();}static class Builder {CharSequence[] items;Listener choose,positive;String title;Builder(Object a){last=this;}Builder setTitle(String t){title=t;return this;}Builder setMessage(Object m){return this;}Builder setItems(CharSequence[] a,Listener l){items=a;choose=l;return this;}Builder setNegativeButton(String s,Listener l){return this;}Builder setPositiveButton(String s,Listener l){positive=l;return this;}AlertDialog show(){last=this;return new AlertDialog();}}}
class SpannableStringBuilder {StringBuilder s=new StringBuilder();SpannableStringBuilder append(Object o){s.append(o);return this;}}
class AndroidUtilities {static String replaceTags(String s){return s;}}
class LocaleController {static String formatPluralString(String key,int n){return key+":"+n;}static String getString(String s,int r){return s;}}
class R {static class string {static final int Cancel=1,Delete=2,RemoveDocumentsAlertMessage=3;}}
class Theme {static final int key_text_RedBold=1;static int getColor(int k){return k;}}
class MessageObject {int id;long dialog;MessageObject(int i,long d){id=i;dialog=d;}int getId(){return id;}long getDialogId(){return dialog;}Object getDocument(){return this;}}
class FilteredSearchView {static class MessageHashId {int id;long dialog;MessageHashId(int i,long d){id=i;dialog=d;}public int hashCode(){return Objects.hash(id,dialog);}public boolean equals(Object o){return o instanceof MessageHashId&&((MessageHashId)o).id==id&&((MessageHashId)o).dialog==dialog;}}}
class SearchDownloadsContainer {ArrayList<MessageObject> currentLoadingFiles=new ArrayList<>(),recentLoadingFiles=new ArrayList<>();}
class Parent {ArrayList<MessageObject> deleted;Object getParentActivity(){return this;}Parent getDownloadController(){return this;}void deleteRecentFiles(ArrayList<MessageObject> list){deleted=list;}}
class SearchViewPager {boolean isActionModeShowed=true;Object current;Parent parent=new Parent();int hidden;Object getCurrentView(){return current;}void hideActionMode(){hidden++;}
    %METHODS%
    void chooseCount(){showBatchDeleteDownloads();}ArrayList<MessageObject> collect(int n){return getBatchDeleteDownloads(n);}
}
public class BatchDownloadDeleteRegression {
    static void check(boolean b,String m){if(!b)throw new AssertionError(m);}
    public static void main(String[] args){
        var page=new SearchViewPager();var downloads=new SearchDownloadsContainer();page.current=downloads;
        for(int i=1;i<=150;i++)downloads.currentLoadingFiles.add(new MessageObject(i,1));
        downloads.recentLoadingFiles.add(new MessageObject(1,1));
        for(int i=151;i<=900;i++)downloads.recentLoadingFiles.add(new MessageObject(i,1));
        page.chooseCount();var chooser=AlertDialog.last;
        check(Arrays.equals(chooser.items,new CharSequence[]{"100 项","200 项","300 项","400 项","500 项","600 项","700 项","800 项"}),"all eight deletion counts must be offered");
        check(page.parent.deleted==null,"showing a chooser must never delete files");
        chooser.choose.click(new AlertDialog(),7);
        check(page.parent.deleted==null&&AlertDialog.last.title.equals("RemoveDocumentsTitle:800"),"selecting 800 must confirm the actual batch before deleting");
        var confirmation=AlertDialog.last;confirmation.positive.click(new AlertDialog(),-1);
        check(page.parent.deleted.size()==800&&page.parent.deleted.get(0).id==1&&page.parent.deleted.get(799).id==800,"confirmed batch must follow current-list order and skip duplicate message rows");
        check(page.hidden==1,"successful deletion exits multi-select as before");
        check(page.collect(100).size()==100&&page.collect(900).size()==800,"count limit must not truncate all batches at the old selection cap of 100 or exceed 800");
        downloads.currentLoadingFiles.clear();downloads.recentLoadingFiles.clear();downloads.currentLoadingFiles.add(new MessageObject(8,1));downloads.recentLoadingFiles.add(new MessageObject(8,2));
        page.chooseCount();AlertDialog.last.choose.click(new AlertDialog(),7);
        check(AlertDialog.last.title.equals("RemoveDocumentsTitle:2"),"a short list confirms its real count; identical IDs in different dialogs remain distinct");
        page.parent.deleted=null;page.current=new Object();page.chooseCount();check(page.parent.deleted==null,"bulk deletion is available only in downloads");
        System.out.println("Batch download deletion regression checks passed");
    }
}
'''
    signatures=('private void showBatchDeleteDownloads()','private ArrayList<MessageObject> getBatchDeleteDownloads(','private void confirmDeleteDownloads(')
    return template.replace('%METHODS%','\n'.join(method(source,s) for s in signatures))
class BatchDownloadDeleteTest(unittest.TestCase):
    def test_count_choices_limits_duplicates_and_confirmation(self):
        with tempfile.TemporaryDirectory(prefix='tg-batch-delete-') as directory:
            folder=Path(directory);java=folder/'BatchDownloadDeleteRegression.java';java.write_text(fixture(),encoding='utf-8')
            result=subprocess.run(['javac','-encoding','UTF-8','-d',str(folder),str(java)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            result=subprocess.run(['java','-cp',str(folder),'BatchDownloadDeleteRegression'],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
if __name__=='__main__':unittest.main()
