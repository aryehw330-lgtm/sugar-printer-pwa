package com.sugarprinter.app;

import android.app.*;
import android.content.*;
import android.content.pm.ServiceInfo;
import android.net.*;
import android.net.wifi.WifiManager;
import android.os.*;

import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import java.net.Inet4Address;

/** Keeps the printer program running, also while the screen shows something else. */
public class PrinterService extends Service {
    static volatile String pin;
    static volatile String problem;
    private PowerManager.WakeLock awake;
    private WifiManager.WifiLock wifi;
    private WifiManager.MulticastLock hearing;
    private ConnectivityManager network;
    private ConnectivityManager.NetworkCallback watcher;
    private volatile String address = "";

    @Override
    public void onCreate() {
        super.onCreate();
        NotificationManager notes = getSystemService(NotificationManager.class);
        Notification.Builder builder;
        if (Build.VERSION.SDK_INT >= 26) {
            notes.createNotificationChannel(new NotificationChannel("run", "Printer running", NotificationManager.IMPORTANCE_LOW));
            builder = new Notification.Builder(this, "run");
        } else {
            builder = new Notification.Builder(this);
        }
        Notification note = builder.setContentTitle("Sugar Printer is running").setSmallIcon(R.drawable.icon)
                .setContentIntent(PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class), PendingIntent.FLAG_IMMUTABLE))
                .setOngoing(true).build();
        if (Build.VERSION.SDK_INT >= 29) startForeground(1, note, ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE);
        else startForeground(1, note);

        awake = getSystemService(PowerManager.class).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "sugar:run");
        awake.acquire();
        WifiManager manager = (WifiManager) getApplicationContext().getSystemService(WIFI_SERVICE);
        wifi = manager.createWifiLock(WifiManager.WIFI_MODE_FULL_HIGH_PERF, "sugar");
        wifi.acquire();
        hearing = manager.createMulticastLock("sugar");
        hearing.acquire();

        // Stay on the Wi-Fi even when it has no internet, or the printers cannot be reached.
        network = getSystemService(ConnectivityManager.class);
        watcher = new ConnectivityManager.NetworkCallback() {
            @Override
            public void onLinkPropertiesChanged(Network found, LinkProperties links) {
                network.bindProcessToNetwork(found);
                for (LinkAddress a : links.getLinkAddresses()) {
                    if (a.getAddress() instanceof Inet4Address) address = a.getAddress().getHostAddress();
                }
                tell();
            }

            @Override
            public void onLost(Network lost) {
                network.bindProcessToNetwork(null);
                address = "";
                tell();
            }
        };
        network.registerNetworkCallback(new NetworkRequest.Builder().addTransportType(NetworkCapabilities.TRANSPORT_WIFI)
                .removeCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET).build(), watcher);

        new Thread(() -> {
            try {
                if (!Python.isStarted()) Python.start(new AndroidPlatform(getApplicationContext()));
                pin = Python.getInstance().getModule("android_main").callAttr("start", getFilesDir().getAbsolutePath()).toString();
                tell();
            } catch (Throwable e) {
                problem = String.valueOf(e.getMessage());
            }
        }).start();
    }

    private void tell() {
        if (pin != null) Python.getInstance().getModule("android_main").callAttr("set_address", address);
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        return START_STICKY;
    }

    @Override
    public void onDestroy() {
        network.unregisterNetworkCallback(watcher);
        awake.release();
        wifi.release();
        hearing.release();
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
