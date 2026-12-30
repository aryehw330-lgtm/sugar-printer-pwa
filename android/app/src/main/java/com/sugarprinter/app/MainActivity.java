package com.sugarprinter.app;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.*;
import android.view.WindowManager;
import android.webkit.*;
import android.widget.FrameLayout;

import java.util.ArrayList;
import java.util.List;

/** Shows the program's own admin page. */
public class MainActivity extends Activity {
    private WebView web;
    private Ble ble;
    private final Handler later = new Handler(Looper.getMainLooper());

    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        web = new WebView(this);
        web.getSettings().setJavaScriptEnabled(true);
        web.getSettings().setDomStorageEnabled(true);
        web.setWebChromeClient(new WebChromeClient());  // lets the page show its questions
        web.setWebViewClient(new WebViewClient() {
            @Override
            public void onPageFinished(WebView view, String url) {
                // this tablet already knows its own PIN
                if (url.endsWith("/admin") && PrinterService.pin != null) {
                    view.evaluateJavascript("if (localStorage.getItem('pin') !== '" + PrinterService.pin + "') { localStorage.setItem('pin', '"
                            + PrinterService.pin + "'); location.reload(); }", null);
                }
            }
        });
        ble = new Ble(this, web);
        web.addJavascriptInterface(ble, "AndroidBle");
        FrameLayout screen = new FrameLayout(this);  // keeps the page clear of the battery and clock
        screen.setFitsSystemWindows(true);
        screen.addView(web);
        setContentView(screen);
        web.loadData("<h2 style='font-family:sans-serif'>Starting...</h2>", "text/html", "utf-8");

        List<String> ask = new ArrayList<>();
        if (Build.VERSION.SDK_INT >= 33) ask.add(Manifest.permission.POST_NOTIFICATIONS);
        if (Build.VERSION.SDK_INT >= 31) {
            ask.add(Manifest.permission.BLUETOOTH_CONNECT);
            ask.add(Manifest.permission.BLUETOOTH_SCAN);
        }
        ask.removeIf(p -> checkSelfPermission(p) == PackageManager.PERMISSION_GRANTED);
        if (ask.isEmpty()) begin();
        else requestPermissions(ask.toArray(new String[0]), 1);
    }

    @Override
    public void onRequestPermissionsResult(int code, String[] names, int[] results) {
        if (code == 1) begin();
        else if (code == 2) ble.find();
    }

    private void begin() {
        Intent service = new Intent(this, PrinterService.class);
        if (Build.VERSION.SDK_INT >= 26) startForegroundService(service);
        else startService(service);
        open();
    }

    private void open() {
        if (PrinterService.pin != null) web.loadUrl("http://127.0.0.1:8765/admin");
        else if (PrinterService.problem != null) web.loadData("Could not start: " + android.text.TextUtils.htmlEncode(PrinterService.problem), "text/html", "utf-8");
        else later.postDelayed(this::open, 500);
    }

    @Override
    public void onBackPressed() {
        if (web.canGoBack()) web.goBack();
        else moveTaskToBack(true);
    }

    @Override
    protected void onDestroy() {
        ble.close();
        later.removeCallbacksAndMessages(null);
        super.onDestroy();
    }
}
