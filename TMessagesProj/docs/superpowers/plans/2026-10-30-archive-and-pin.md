# Archive and pin implementation plan

**Goal/spec:** Change the custom ChatActivity upper-right archive action to archive the chat then pin it inside archive; show Toast on either failure. User requests direct implementation; no compilation.
**Architecture:** Add a narrowly scoped MessagesController archiveAndPinDialog callback API. Ordinary chats wait for folders.editPeerFolders confirmation, then synchronize archive state and send messages.toggleDialogPin. Apply local pinned state only after BoolTrue, using existing pinDialog(..., -1). Secret chats retain local-only behavior. Existing generic archive/pin APIs remain unchanged. Account-local in-progress guard prevents duplicate sequences. Kotlin bridge renders callback Toasts; menu label becomes 归档并置顶.

- [x] Add actual-method service fixtures for RPC ordering, archive failure/no pin, BoolFalse/RPC pin failure, success/archive-only pinned state, duplicate clicks, already archived/pinned and unsupported/secret chats.
- [x] Add scoped controller workflow, replace unconditional-success Kotlin bridge, update menu label.
- [x] Parse Python and construct fixtures only; inspect APIs, git diff --check; independent read-only review. Do not run Java/JVM/javac/Gradle/kotlinc/unittest.

**Failure semantics:** Archive failure leaves original local state; pin failure retains successful archive and reports partial failure. Do not toggle an already archived pinned dialog off. Do not pin archive container itself or use selectedAccount instead of fragment account. Do not change download/decoder code.

**Review finding resolved:** An archive response may queue folder updates behind a PTS gap. Server folder persistence now preserves pinned for same-folder replay, matching in-memory folder handling; actual folder changes clear pinned. Explicit local inputPeers/single moves retain their old reset behavior.

**Verification:** Python SQLite regression executed against SQL extracted from the actual MessagesStorage method. The old SQL failed the delayed-update case; updated SQL passes archive/unarchive, same-folder replay and explicit local reset cases. Python syntax and Java fixture construction checked only. Independent reviewer found no remaining substantive issue. No Java/JVM/Gradle/javac/kotlinc/unittest execution, no compilation. Device/RPC behavior still needs user validation.
