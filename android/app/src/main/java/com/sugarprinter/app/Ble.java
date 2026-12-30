package com.sugarprinter.app;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.bluetooth.*;
import android.bluetooth.le.*;
import android.content.pm.PackageManager;
import android.os.*;
import android.util.Base64;
import android.webkit.JavascriptInterface;
import android.webkit.WebView;

import org.json.JSONObject;

import java.nio.charset.StandardCharsets;
import java.util.UUID;

/** Bluetooth is only used to tell a printer which Wi-Fi to join. */
@SuppressLint("MissingPermission")
public class Ble {
    private static final UUID SERVICE = UUID.fromString("0000fa86-0000-1000-8000-00805f9b34fb");
    private static final UUID CHANNEL = UUID.fromString("0000ea01-0000-1000-8000-00805f9b34fb");
    private static final UUID NOTIFY = UUID.fromString("00002902-0000-1000-8000-00805f9b34fb");

    private final Activity activity;
    private final WebView web;
    private final Handler main = new Handler(Looper.getMainLooper());
    private BluetoothLeScanner scanner;
    private ScanCallback scan;
    private BluetoothGatt gatt;
    private BluetoothGattCharacteristic channel;

    Ble(Activity activity, WebView web) {
        this.activity = activity;
        this.web = web;
    }

    private void page(String function, String text) {
        main.post(() -> web.evaluateJavascript("window." + function + " && window." + function + "(" + JSONObject.quote(text) + ")", null));
    }

    @JavascriptInterface
    public void find() {
        main.post(() -> {
            try {
                String need = Build.VERSION.SDK_INT >= 31 ? Manifest.permission.BLUETOOTH_SCAN : Manifest.permission.ACCESS_FINE_LOCATION;
                if (activity.checkSelfPermission(need) != PackageManager.PERMISSION_GRANTED) {
                    String[] ask = Build.VERSION.SDK_INT >= 31 ? new String[]{need, Manifest.permission.BLUETOOTH_CONNECT} : new String[]{need};
                    activity.requestPermissions(ask, 2);
                    page("bleFail", "Allow Bluetooth, then tap Find the printer again.");
                    return;
                }
                close();
                BluetoothAdapter adapter = activity.getSystemService(BluetoothManager.class).getAdapter();
                if (adapter == null || !adapter.isEnabled()) {
                    page("bleFail", "Turn Bluetooth on, then try again.");
                    return;
                }
                scanner = adapter.getBluetoothLeScanner();
                scan = new ScanCallback() {
                    @Override
                    public void onScanResult(int type, ScanResult result) {
                        ScanRecord record = result.getScanRecord();
                        String name = record == null ? null : record.getDeviceName();
                        if (name == null || !name.startsWith("SYE") || scan != this) return;
                        stopScan();
                        connect(result.getDevice(), name);
                    }
                };
                ScanCallback mine = scan;
                scanner.startScan(mine);
                main.postDelayed(() -> {
                    if (scan == mine) {
                        stopScan();
                        page("bleFail", "No printer found. Is it on and close by?");
                    }
                }, 15000);
            } catch (SecurityException e) {
                page("bleFail", "Bluetooth is not allowed for this app.");
            }
        });
    }

    private void stopScan() {
        if (scan != null && scanner != null) scanner.stopScan(scan);
        scan = null;
    }

    private void connect(BluetoothDevice device, String name) {
        gatt = device.connectGatt(activity, false, new BluetoothGattCallback() {
            @Override
            public void onConnectionStateChange(BluetoothGatt g, int status, int state) {
                if (state == BluetoothProfile.STATE_CONNECTED) g.requestMtu(517);
                else if (state == BluetoothProfile.STATE_DISCONNECTED) {
                    channel = null;
                    g.close();
                    if (status != BluetoothGatt.GATT_SUCCESS) page("bleFail", "Bluetooth dropped. Tap Find the printer again.");
                }
            }

            @Override
            public void onMtuChanged(BluetoothGatt g, int mtu, int status) {
                g.discoverServices();
            }

            @Override
            public void onServicesDiscovered(BluetoothGatt g, int status) {
                BluetoothGattService service = g.getService(SERVICE);
                channel = service == null ? null : service.getCharacteristic(CHANNEL);
                if (channel == null) {
                    page("bleFail", "That printer did not offer Wi-Fi setup.");
                    return;
                }
                g.setCharacteristicNotification(channel, true);
                BluetoothGattDescriptor switchOn = channel.getDescriptor(NOTIFY);
                if (switchOn != null) {
                    switchOn.setValue(BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE);
                    g.writeDescriptor(switchOn);
                } else {
                    ready(g);
                }
            }

            @Override
            public void onDescriptorWrite(BluetoothGatt g, BluetoothGattDescriptor d, int status) {
                ready(g);
            }

            private void ready(BluetoothGatt g) {
                page("bleFound", name);
                main.postDelayed(() -> {
                    if (channel != null) g.readCharacteristic(channel);  // the printer lists the Wi-Fi it can see
                }, 100);
            }

            @Override
            public void onCharacteristicRead(BluetoothGatt g, BluetoothGattCharacteristic c, int status) {
                if (status == BluetoothGatt.GATT_SUCCESS) send64(c.getValue());
            }

            @Override
            public void onCharacteristicChanged(BluetoothGatt g, BluetoothGattCharacteristic c) {
                send64(c.getValue());
            }

            private void send64(byte[] value) {
                if (value != null) page("bleData", Base64.encodeToString(value, Base64.NO_WRAP));
            }
        }, BluetoothDevice.TRANSPORT_LE);
    }

    @JavascriptInterface
    public void send(String message) {
        main.post(() -> {
            if (gatt == null || channel == null) {
                page("bleFail", "Tap Find the printer again.");
                return;
            }
            channel.setWriteType(BluetoothGattCharacteristic.WRITE_TYPE_DEFAULT);
            channel.setValue(message.getBytes(StandardCharsets.UTF_8));
            if (!gatt.writeCharacteristic(channel)) page("bleFail", "Could not send. Try again.");
        });
    }

    void close() {
        stopScan();
        if (gatt != null) {
            gatt.disconnect();
            gatt.close();
        }
        gatt = null;
        channel = null;
    }
}
