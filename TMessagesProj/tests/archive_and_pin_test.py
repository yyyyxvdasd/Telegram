"""Archive and pin RPC ordering and real failure feedback. Fixture assembly only when compilation is disabled."""
from pathlib import Path
import runpy, subprocess, tempfile, unittest
ROOT=Path(__file__).resolve().parents[1]
def fixture():
    method=runpy.run_path(str(ROOT/'tests/seek_scheduling_test.py'))['method']
    source=(ROOT/'src/main/java/org/telegram/messenger/MessagesController.java').read_text(encoding='utf-8')
    signatures=('public void archiveAndPinDialog(', 'private void prepareArchiveAndPinDialog(', 'private void loadArchiveAndPinDialog(', 'private void archiveAndPinPrepared(', 'private void pinArchivedDialog(', 'private void finishArchiveAndPin(', 'private String archiveAndPinError(')
    return r'''
import java.util.*;
class Utilities {interface Callback<T>{void run(T value);}}
class AndroidUtilities {static ArrayDeque<Runnable> ui=new ArrayDeque<>();static void runOnUIThread(Runnable r){ui.add(r);}static void drain(){while(!ui.isEmpty())ui.removeFirst().run();}}
class TLRPC {
    static class TL_error {int code=400;String text;TL_error(String t){text=t;}}
    static class Dialog {long id;int folder_id,pinnedNum;boolean pinned;Dialog(long id){this.id=id;}}
    static class Chat {long id;boolean left,kicked,deactivated;Chat(long id,boolean left){this.id=id;this.left=left;}}
    static class User {}
    static class InputPeer {long dialogId;} static class TL_inputPeerEmpty extends InputPeer {}
    static class TL_inputFolderPeer {int folder_id;InputPeer peer;}
    static class TL_folders_editPeerFolders {ArrayList<TL_inputFolderPeer> folder_peers=new ArrayList<>();}
    static class TL_inputDialogPeer {InputPeer peer;}
    static class TL_messages_toggleDialogPin {boolean pinned;TL_inputDialogPeer peer;}
    static class messages_Dialogs {ArrayList<Dialog> dialogs=new ArrayList<>();ArrayList<Object> messages=new ArrayList<>(),users=new ArrayList<>();ArrayList<Chat> chats=new ArrayList<>();}
    static class TL_messages_dialogs extends messages_Dialogs {}
    static class TL_messages_peerDialogs extends messages_Dialogs {}
    static class TL_messages_getPeerDialogs {ArrayList<TL_inputDialogPeer> peers=new ArrayList<>();}
    static class Updates {} static class TL_boolTrue {} static class TL_boolFalse {}
}
class ChatObject {static boolean isNotInChat(TLRPC.Chat c){return c==null||c.left||c.kicked||c.deactivated;}static boolean isKickedFromChat(TLRPC.Chat c){return c==null||c.kicked||c.deactivated;}}
class DialogObject {static void initDialog(TLRPC.Dialog d){} static boolean isEncryptedDialog(long id){return id==99;}static boolean isChatDialog(long id){return id<0;}static boolean isUserDialog(long id){return id>0&&id!=99;}}
class NotificationCenter {static final int dialogsNeedReload=1;void postNotificationName(int id){}}
class Storage {void setDialogsFolderId(Object a,Object b,long did,int folder){}}
class Connections {interface Reply {void run(Object value,TLRPC.TL_error error);}static class Pending {Object request;Reply reply;Pending(Object r,Reply p){request=r;reply=p;}}ArrayList<Pending> sent=new ArrayList<>();void sendRequest(Object req,Reply callback){sent.add(new Pending(req,callback));}void complete(int index,Object value,TLRPC.TL_error error){sent.get(index).reply.run(value,error);AndroidUtilities.drain();}}
class Config {long getClientUserId(){return 100;}TLRPC.User getCurrentUser(){return new TLRPC.User();}}
class MessagesController {
    HashMap<Long,TLRPC.Dialog> dialogs_dict=new HashMap<>();HashSet<Long> archiveAndPinInProgress=new HashSet<>();boolean hasArchivedChats;boolean emptyPeer;int localArchiveCalls,localPinCalls;
    static final int DIALOGS_LOAD_TYPE_UNKNOWN=3;
    HashMap<Long,TLRPC.Chat> chats=new HashMap<>();Runnable joinComplete;ErrorDelegate joinError;int joinCalls;
    interface ErrorDelegate {boolean run(TLRPC.TL_error error);}
    TLRPC.Chat getChat(long id){return chats.get(id);}
    void putUsers(ArrayList<Object> users,boolean cache){}void putChats(ArrayList<TLRPC.Chat> list,boolean cache){for(var c:list)chats.put(c.id,c);}
    void addUserToChat(long id,TLRPC.User user,int count,String hash,Object fragment,boolean ignore,Runnable complete,ErrorDelegate error){joinCalls++;joinComplete=complete;joinError=error;}
    void processLoadedDialogs(TLRPC.messages_Dialogs result,Object encrypted,Object fullUsers,int folder,int offset,int count,int type,boolean reset,boolean migrate,boolean cache,Runnable complete){AndroidUtilities.runOnUIThread(()->{for(var d:result.dialogs)dialogs_dict.put(d.id,d);complete.run();});}
    Connections net=new Connections();Storage storage=new Storage();
    Connections getConnectionsManager(){return net;}Storage getMessagesStorage(){return storage;}NotificationCenter getNotificationCenter(){return new NotificationCenter();}Config getUserConfig(){return new Config();}
    boolean isPromoDialog(long did,boolean ignored){return false;}TLRPC.InputPeer getInputPeer(long did){TLRPC.InputPeer peer=emptyPeer?new TLRPC.TL_inputPeerEmpty():new TLRPC.InputPeer();peer.dialogId=did;return peer;}
    void processUpdates(TLRPC.Updates updates,boolean fromQueue){}void ensureFolderDialogExists(int folder,boolean[] created){if(folder!=1)throw new AssertionError("wrong folder");}void sortDialogs(Object unused){}
    int addDialogToFolder(long did,int folder,int pinned,long task){localArchiveCalls++;TLRPC.Dialog d=dialogs_dict.get(did);d.folder_id=folder;d.pinned=false;d.pinnedNum=0;return 1;}
    boolean pinDialog(long did,boolean pin,TLRPC.InputPeer peer,long task){TLRPC.Dialog d=dialogs_dict.get(did);if(d==null)return false;if(d.folder_id!=1||task!=-1||!pin)throw new AssertionError("must apply confirmed pin only within archive");d.pinned=true;d.pinnedNum=8;localPinCalls++;return true;}
    %METHODS%
}
public class ArchiveAndPinRegression {
    static void check(boolean b,String m){if(!b)throw new AssertionError(m);}
    public static void main(String[] args){
        var controller=new MessagesController();var dialog=new TLRPC.Dialog(42);dialog.pinned=true;dialog.pinnedNum=4;controller.dialogs_dict.put(42L,dialog);var messages=new ArrayList<String>();
        controller.archiveAndPinDialog(42,messages::add);
        check(controller.net.sent.size()==1&&controller.net.sent.get(0).request instanceof TLRPC.TL_folders_editPeerFolders,"archive RPC must precede pin");
        var archive=(TLRPC.TL_folders_editPeerFolders)controller.net.sent.get(0).request;check(archive.folder_peers.size()==1&&archive.folder_peers.get(0).folder_id==1,"archive request must target folder 1");
        check(dialog.folder_id==0&&dialog.pinned&&messages.isEmpty(),"do not claim success or mutate original pin before archive confirmation");
        controller.archiveAndPinDialog(42,messages::add);check(controller.net.sent.size()==1&&messages.get(0).contains("正在"),"duplicate clicks must not send duplicate operations");messages.clear();
        controller.net.complete(0,null,new TLRPC.TL_error("PEER_ID_INVALID"));
        check(messages.size()==1&&messages.get(0).contains("归档失败")&&controller.net.sent.size()==1&&dialog.folder_id==0&&dialog.pinned,"archive failure preserves original state and never pins");messages.clear();
        controller.archiveAndPinDialog(42,messages::add);controller.net.complete(1,new TLRPC.Updates(),null);
        check(dialog.folder_id==1&&!dialog.pinned&&controller.net.sent.size()==3&&messages.isEmpty(),"after archive success, pin in archive and wait for its reply");
        var pin=(TLRPC.TL_messages_toggleDialogPin)controller.net.sent.get(2).request;check(pin.pinned,"pin action must not unpin");
        controller.net.complete(2,new TLRPC.TL_boolFalse(),null);
        check(dialog.folder_id==1&&!dialog.pinned&&messages.get(0).contains("置顶失败"),"BoolFalse pin reply reports partial failure and retains archive");messages.clear();
        controller.archiveAndPinDialog(42,messages::add);check(controller.net.sent.size()==4&&controller.net.sent.get(3).request instanceof TLRPC.TL_messages_toggleDialogPin,"retry archived chat must not rearchive or clear its state");
        controller.net.complete(3,null,new TLRPC.TL_error("PINNED_DIALOGS_TOO_MUCH"));check(!dialog.pinned&&messages.get(0).contains("置顶失败"),"RPC pin failure never marks the chat pinned");messages.clear();
        controller.archiveAndPinDialog(42,messages::add);controller.net.complete(4,new TLRPC.TL_boolTrue(),null);
        check(dialog.folder_id==1&&dialog.pinned&&controller.localPinCalls==1&&messages.get(0).contains("已归档并"),"both stages succeed before final success feedback");messages.clear();
        controller.archiveAndPinDialog(42,messages::add);check(controller.net.sent.size()==5&&dialog.pinned&&messages.get(0).contains("已归档并"),"already archived/pinned action is idempotent");messages.clear();
        controller.emptyPeer=true;controller.archiveAndPinDialog(999,messages::add);check(messages.get(0).contains("归档失败")&&controller.net.sent.size()==5,"missing dialog without usable peer must give feedback");controller.emptyPeer=false;messages.clear();
        var secret=new TLRPC.Dialog(99);controller.dialogs_dict.put(99L,secret);controller.archiveAndPinDialog(99,messages::add);
        check(secret.folder_id==1&&secret.pinned&&controller.net.sent.size()==5&&controller.localArchiveCalls==1,"secret chats archive and pin locally without invalid RPCs");
        var forbidden=new TLRPC.Dialog(100);controller.dialogs_dict.put(100L,forbidden);messages.clear();controller.archiveAndPinDialog(100,messages::add);
        check(messages.get(0).contains("归档失败")&&controller.net.sent.size()==5,"unsupported self chat must not report archive success");
        var missingPeer=new TLRPC.Dialog(43);controller.dialogs_dict.put(43L,missingPeer);controller.emptyPeer=true;messages.clear();controller.archiveAndPinDialog(43,messages::add);
        check(messages.get(0).contains("归档失败")&&controller.net.sent.size()==5,"missing input peer must fail before archive RPC");controller.emptyPeer=false;
        var changed=new TLRPC.Dialog(44);changed.folder_id=1;controller.dialogs_dict.put(44L,changed);messages.clear();controller.archiveAndPinDialog(44,messages::add);
        changed.folder_id=0;controller.net.complete(5,new TLRPC.TL_boolTrue(),null);
        check(!changed.pinned&&messages.get(0).contains("置顶失败"),"a late pin response must not locally pin the chat after it leaves archive");
        var joined=new MessagesController();var joinMessages=new ArrayList<String>();joined.chats.put(7L,new TLRPC.Chat(7,true));
        joined.archiveAndPinDialog(-7,joinMessages::add);
        check(joined.joinCalls==1&&joined.net.sent.isEmpty(),"a channel preview without membership must join before loading or archiving");
        joined.archiveAndPinDialog(-7,joinMessages::add);check(joined.joinCalls==1,"duplicate action during join must not join again");joinMessages.clear();
        joined.joinError.run(new TLRPC.TL_error("INVITE_REQUEST_SENT"));
        check(joined.net.sent.isEmpty()&&joinMessages.get(0).contains("批准"),"pending approval must not be mistaken for successful membership or archive");joinMessages.clear();
        joined.archiveAndPinDialog(-7,joinMessages::add);joined.joinError.run(new TLRPC.TL_error("CHANNEL_PRIVATE"));
        check(joined.net.sent.isEmpty()&&joinMessages.get(0).contains("加入失败"),"a failed join must stop all archive/pin RPCs and release retry guard");joinMessages.clear();
        joined.archiveAndPinDialog(-7,joinMessages::add);joined.joinComplete.run();
        check(joined.net.sent.size()==1&&joined.net.sent.get(0).request instanceof TLRPC.TL_messages_getPeerDialogs,"successful join must load the real server dialog before archive");
        var loaded=new TLRPC.TL_messages_peerDialogs();loaded.dialogs.add(new TLRPC.Dialog(-7));loaded.chats.add(new TLRPC.Chat(7,false));
        joined.net.complete(0,loaded,null);
        check(joined.dialogs_dict.containsKey(-7L)&&joined.net.sent.size()==2&&joined.net.sent.get(1).request instanceof TLRPC.TL_folders_editPeerFolders,"archive starts only after the dialog has merged into UI state");
        joined.net.complete(1,new TLRPC.Updates(),null);joined.net.complete(2,new TLRPC.TL_boolTrue(),null);
        check(joined.dialogs_dict.get(-7L).folder_id==1&&joined.dialogs_dict.get(-7L).pinned,"join/load/archive/pin must finish inside archive");
        var member=new MessagesController();member.chats.put(8L,new TLRPC.Chat(8,false));var memberMessages=new ArrayList<String>();
        member.archiveAndPinDialog(-8,memberMessages::add);
        check(member.joinCalls==0&&member.net.sent.size()==1&&member.net.sent.get(0).request instanceof TLRPC.TL_messages_getPeerDialogs,"joined missing-cache chat must only load, never join again");
        member.net.complete(0,new TLRPC.TL_messages_peerDialogs(),null);
        check(member.net.sent.size()==1&&memberMessages.get(0).contains("归档失败"),"an empty peer-dialog response stops with feedback, without fabricating a local dialog");
        var blocked=new MessagesController();var blockedChat=new TLRPC.Chat(10,true);blockedChat.kicked=true;blocked.chats.put(10L,blockedChat);var blockedMessages=new ArrayList<String>();blocked.archiveAndPinDialog(-10,blockedMessages::add);
        check(blocked.joinCalls==0&&blocked.net.sent.isEmpty()&&blockedMessages.get(0).contains("加入失败"),"a banned/unavailable chat must fail without attempting an invalid join");
        var unknown=new MessagesController();var unknownMessages=new ArrayList<String>();unknown.archiveAndPinDialog(-9,unknownMessages::add);
        var preview=new TLRPC.TL_messages_peerDialogs();preview.chats.add(new TLRPC.Chat(9,true));unknown.net.complete(0,preview,null);
        check(unknown.joinCalls==1&&unknown.net.sent.size()==1,"fresh membership data can trigger the necessary join when no Chat was cached");
        unknown.joinComplete.run();unknown.net.complete(1,preview,null);
        check(unknown.net.sent.size()==2&&unknownMessages.get(0).contains("尚未确认"),"unconfirmed membership after join must stop instead of looping or claiming archive success");
        System.out.println("Archive and pin regression checks passed");
    }
}
'''.replace('%METHODS%','\n'.join(method(source,s) for s in signatures))
def storage_regression():
    """A delayed server folder update must preserve a pin set after archive success."""
    import re, sqlite3
    method=runpy.run_path(str(ROOT/'tests/seek_scheduling_test.py'))['method']
    source=(ROOT/'src/main/java/org/telegram/messenger/MessagesStorage.java').read_text(encoding='utf-8')
    body=method(source,'public void setDialogsFolderId(')
    queries=re.findall(r'"(UPDATE dialogs SET [^"]+)"',body)
    server_sql=queries[0]
    server_branch=body.split('if (peers != null) {',1)[1].split('} else if (inputPeers != null)',1)[0]
    binding=re.search(r'state.bindInteger\(2, ([^)]+)\);',server_branch).group(1)
    def apply_server(db, folder):
        values={'0':0, 'folderPeer.folder_id':folder}
        db.execute(server_sql,(folder,values[binding],42))
    with sqlite3.connect(':memory:') as db:
        db.execute('CREATE TABLE dialogs(did INTEGER PRIMARY KEY, folder_id INTEGER, pinned INTEGER)')
        db.execute('INSERT INTO dialogs VALUES(42,0,4)')
        apply_server(db,1)
        assert db.execute('SELECT folder_id,pinned FROM dialogs').fetchone()==(1,0), 'moving to archive must clear main-list pin'
        db.execute('UPDATE dialogs SET pinned=8 WHERE did=42')
        apply_server(db,1)
        assert db.execute('SELECT folder_id,pinned FROM dialogs').fetchone()==(1,8), 'late same-folder update must retain the confirmed archive pin'
        apply_server(db,0)
        assert db.execute('SELECT folder_id,pinned FROM dialogs').fetchone()==(0,0), 'moving out of archive must clear archive pin'
        local_sql=queries[-1]
        db.execute('UPDATE dialogs SET folder_id=1,pinned=8 WHERE did=42')
        db.execute(local_sql,(1,0,42))
        assert db.execute('SELECT folder_id,pinned FROM dialogs').fetchone()==(1,0), 'explicit local folder operations keep their existing reset semantics'

class ArchiveAndPinTest(unittest.TestCase):
    def test_delayed_folder_update_preserves_confirmed_pin(self):
        storage_regression()
    def test_ordered_confirmation_failures_retries_and_local_secret_chat(self):
        with tempfile.TemporaryDirectory(prefix='tg-archive-pin-') as directory:
            folder=Path(directory);java=folder/'ArchiveAndPinRegression.java';java.write_text(fixture(),encoding='utf-8')
            result=subprocess.run(['javac','-encoding','UTF-8','-d',str(folder),str(java)],capture_output=True,text=True);self.assertEqual(result.returncode,0,result.stderr)
            result=subprocess.run(['java','-cp',str(folder),'ArchiveAndPinRegression'],capture_output=True,text=True);self.assertEqual(result.returncode,0,result.stdout+result.stderr)
if __name__=='__main__':unittest.main()
