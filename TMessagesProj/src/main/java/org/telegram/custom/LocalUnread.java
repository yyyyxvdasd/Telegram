package org.telegram.custom;

import android.content.SharedPreferences;

import org.telegram.messenger.MessagesController;
import org.telegram.messenger.NotificationCenter;

import java.util.HashSet;
import java.util.Set;

/** Additional, device-local unread messages that were already read on the server. */
public final class LocalUnread {
    private LocalUnread() {
    }

    private static String key(long dialogId) {
        return "local_unread_messages_" + dialogId;
    }

    private static Set<String> messages(int account, long dialogId) {
        return MessagesController.getNotificationsSettings(account)
                .getStringSet(key(dialogId), java.util.Collections.emptySet());
    }

    public static int count(int account, long dialogId) {
        return messages(account, dialogId).size();
    }

    public static int first(int account, long dialogId) {
        int first = Integer.MAX_VALUE;
        for (String value : messages(account, dialogId)) {
            first = Math.min(first, Integer.parseInt(value));
        }
        return first == Integer.MAX_VALUE ? 0 : first;
    }

    public static void replace(int account, long dialogId, Set<String> ids) {
        SharedPreferences.Editor editor = MessagesController.getNotificationsSettings(account).edit();
        if (ids.isEmpty()) {
            editor.remove(key(dialogId));
        } else {
            editor.putStringSet(key(dialogId), new HashSet<>(ids));
        }
        editor.apply();
        NotificationCenter.getInstance(account).postNotificationName(
                NotificationCenter.updateInterfaces, MessagesController.UPDATE_MASK_READ_DIALOG_MESSAGE);
    }

    public static void readThrough(int account, long dialogId, int messageId) {
        Set<String> ids = new HashSet<>(messages(account, dialogId));
        if (ids.removeIf(value -> Integer.parseInt(value) <= messageId)) {
            replace(account, dialogId, ids);
        }
    }
}
