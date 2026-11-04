# Join or load before archive-and-pin

**Goal/spec:** The user authorizes joining a group/channel when necessary before archive-and-pin. A missing cached dialog alone is not evidence that joining is required. No compilation.
**Design:** Preserve the account-local duplicate guard across preparation, archive and pin. Inspect cached Chat membership; reuse addUserToChat(self, ignoreAlreadyExists=true, error delegate) only for a left/inactive joinable chat. On join success fetch messages.getPeerDialogs and merge via the existing dialog-loading pipeline before continuing. Already joined but missing dialog only fetches, no join. Pending approval/blocked join/load errors stop and Toast. Never fabricate an empty local dialog. Add an optional completion callback to processLoadedDialogs while preserving existing callers.

- [x] Add fixtures for not-joined join→load→archive→pin order, already joined missing-cache load-only, approval/failure/empty response/duplicate guards and correct callback readiness.
- [x] Implement preparation helpers and dialog-load completion overload; keep confirmed archive/pin and database replay protection.
- [x] Python syntax/fixture construction and existing direct SQLite regression only, diff check and independent review. No Java/JVM/Gradle/javac/kotlinc/unittest execution.

**Verification:** Python syntax parsed for 27 test files and expanded archive/join fixture constructed only. Existing direct SQLite regression passed. Independent read-only review found no substantive issue, confirming actual addUserToChat UI callbacks and processLoadedDialogs UNKNOWN-path completion after UI merge. No Java/JVM/Gradle/javac/kotlinc/unittest execution; membership/RPC and Android runtime validation remains for user.
