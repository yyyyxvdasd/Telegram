package org.telegram.custom.download;

import android.content.Context;
import android.content.Intent;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.Parcel;
import android.os.ParcelFileDescriptor;
import android.os.ResultReceiver;

import org.telegram.messenger.ApplicationLoader;
import org.telegram.messenger.FileLoader;
import org.telegram.tgnet.ConnectionsManager;

import java.net.InetSocketAddress;
import java.net.Socket;

/** One optional socket per playback. Normal download requests never wait for the VPN app. */
public final class GoujiVideoRoute {
    private static final String ACTION = "com.example.xposed.action.GOUJI_TG_VIDEO_SOCKET_V1";
    public static final int SLOT = 8;
    private static final Handler MAIN = new Handler(Looper.getMainLooper());
    private static Attempt current;
    private static int serial;

    public static synchronized void playbackChanged(int account, String file) {
        if (current != null && !current.matches(account, file)) {
            current.close();
            current = null;
        }
    }

    public static synchronized int readySession(int account, String file) {
        if (Build.VERSION.SDK_INT < 34 || !FileLoader.isCurrentVideoDownload(account, file)) return 0;
        if (current == null) {
            current = new Attempt(account, file, ++serial);
            MAIN.post(current::start);
        }
        if (!current.matches(account, file) || !current.submitted || current.closed) return 0;
        boolean ready = ConnectionsManager.native_isVideoSocketReady(account, current.id);
        if (ready != current.active) {
            current.active = ready;
            current.log(ready ? "active" : "fallback");
        }
        return ready ? current.id : 0;
    }

    public static synchronized void stalled(int id) {
        if (current != null && !current.closed && current.id == id) {
            current.log("stalled");
            current.close();
        }
    }

    private static final class Attempt extends ResultReceiver {
        final int account, id;
        final String file;
        boolean connecting, submitted, active, closed, watching;
        ConnectivityManager connectivity;
        Network vpn;

        Attempt(int account, String file, int id) {
            super(MAIN);
            this.account = account;
            this.file = file;
            this.id = id;
        }

        boolean matches(int account, String file) {
            return this.account == account && this.file.equals(file);
        }

        private final ConnectivityManager.NetworkCallback networkCallback = new ConnectivityManager.NetworkCallback() {
            @Override public void onLost(Network network) {
                if (network.equals(vpn)) close();
            }

            @Override public void onAvailable(Network network) {
                if (!network.equals(vpn)) close();
            }
        };

        private boolean eligible(Context app) {
            if (current != this || closed || !FileLoader.isCurrentVideoDownload(account, file)
                    || !"org.telegram.messenger.beta".equals(app.getPackageName())
                    || app.getSharedPreferences("mainconfig", Context.MODE_PRIVATE).getBoolean("proxy_enabled", false)
                    || vpn == null || !vpn.equals(connectivity.getActiveNetwork())) return false;
            NetworkCapabilities caps = connectivity.getNetworkCapabilities(vpn);
            return caps != null && caps.hasTransport(NetworkCapabilities.TRANSPORT_VPN);
        }

        void start() {
            synchronized (GoujiVideoRoute.class) {
                if (closed || current != this) return;
                try {
                    Context app = ApplicationLoader.applicationContext;
                    connectivity = app.getSystemService(ConnectivityManager.class);
                    vpn = connectivity.getActiveNetwork();
                    if (!eligible(app)) {
                        close();
                        return;
                    }
                    connectivity.registerDefaultNetworkCallback(networkCallback, MAIN);
                    watching = true;
                    Intent intent = new Intent(ACTION).setPackage("com.mosquito.column")
                            .addFlags(Intent.FLAG_RECEIVER_FOREGROUND | Intent.FLAG_RECEIVER_REGISTERED_ONLY)
                            .putExtra("reply", frameworkReceiver());
                    // These public Android 14 APIs are absent from this project's SDK 33 stubs.
                    Class<?> optionsType = Class.forName("android.app.BroadcastOptions");
                    Object options = optionsType.getMethod("makeBasic").invoke(null);
                    optionsType.getMethod("setShareIdentityEnabled", boolean.class).invoke(options, true);
                    Bundle bundle = (Bundle) optionsType.getMethod("toBundle").invoke(options);
                    Context.class.getMethod("sendBroadcast", Intent.class, String.class, Bundle.class)
                            .invoke(app, intent, null, bundle);
                    log("requested");
                    MAIN.postDelayed(this::timeout, 4200);
                } catch (Exception e) {
                    log("unavailable");
                    close();
                }
            }
        }

        // Parcel the framework type only. The VPN process cannot load Attempt.
        private ResultReceiver frameworkReceiver() {
            Parcel parcel = Parcel.obtain();
            try {
                writeToParcel(parcel, 0);
                parcel.setDataPosition(0);
                return ResultReceiver.CREATOR.createFromParcel(parcel);
            } finally {
                parcel.recycle();
            }
        }

        @Override protected void onReceiveResult(int code, Bundle data) {
            synchronized (GoujiVideoRoute.class) {
                if (closed || submitted || connecting) return;
                try {
                    int port = data == null ? 0 : data.getInt("port");
                    byte[] token = data == null ? null : data.getByteArray("token");
                    if (code != 1 || port < 1024 || port > 65535 || token == null || token.length != 32
                            || !eligible(ApplicationLoader.applicationContext)) {
                        log("rejected");
                        close();
                        return;
                    }
                    connecting = true;
                    new Thread(() -> connect(port, token), "TG-video-local").start();
                } catch (Exception e) {
                    log("failed");
                    close();
                }
            }
        }

        private void connect(int port, byte[] token) {
            try (Socket client = new Socket()) {
                client.connect(new InetSocketAddress("127.0.0.1", port), 600);
                client.setSoTimeout(900);
                client.setTcpNoDelay(true);
                client.getOutputStream().write(token);
                if (client.getInputStream().read() != 1) throw new java.io.IOException("No acknowledgement");
                client.setSoTimeout(0);
                try (ParcelFileDescriptor socket = ParcelFileDescriptor.fromSocket(client)) {
                    synchronized (GoujiVideoRoute.class) {
                        if (!eligible(ApplicationLoader.applicationContext)) {
                            close();
                            return;
                        }
                        // Native takes its own descriptor before we close the Java references.
                        ConnectionsManager.native_setVideoSocket(account, socket.getFd(), id);
                        submitted = true;
                        log("received");
                    }
                }
            } catch (Exception e) {
                log("failed");
                close();
            }
        }

        void timeout() {
            synchronized (GoujiVideoRoute.class) {
                if (!closed && (!submitted || !ConnectionsManager.native_isVideoSocketReady(account, id))) {
                    log("timeout");
                    close();
                }
            }
        }

        void close() {
            synchronized (GoujiVideoRoute.class) {
                if (closed) return;
                closed = true;
                if (submitted) ConnectionsManager.native_setVideoSocket(account, -1, id);
                if (watching) {
                    try {
                        connectivity.unregisterNetworkCallback(networkCallback);
                    } catch (RuntimeException ignored) {
                    }
                }
            }
        }

        void log(String state) {
            DownloadTrafficAudit.event("video_ipv6", account, file, "state=" + state + " session=" + id);
        }
    }
}
