package com.veggievendor.app;

import android.content.SharedPreferences;
import android.content.pm.PackageInfo;
import android.os.Build;
import android.os.Bundle;
import android.view.View;
import android.webkit.JavascriptInterface;
import android.webkit.WebSettings;
import android.webkit.WebView;
import androidx.activity.OnBackPressedCallback;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowInsetsCompat;
import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {
    private boolean bridgeAttached = false;

    public static final class NativeAppBridge {
        private final long buildNumber;
        private final String versionName;

        NativeAppBridge(long buildNumber, String versionName) {
            this.buildNumber = buildNumber;
            this.versionName = versionName;
        }

        @JavascriptInterface
        public long getBuildNumber() {
            return buildNumber;
        }

        @JavascriptInterface
        public String getVersionName() {
            return versionName;
        }
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        registerPlugin(AppMetaPlugin.class);
        super.onCreate(savedInstanceState);

        // Apply system status/navigation bar & notch insets across all Android versions (including API 35+)
        View rootView = findViewById(android.R.id.content);
        if (rootView != null) {
            ViewCompat.setOnApplyWindowInsetsListener(rootView, (view, windowInsets) -> {
                Insets bars = windowInsets.getInsets(
                    WindowInsetsCompat.Type.systemBars() | WindowInsetsCompat.Type.displayCutout()
                );
                view.setPadding(bars.left, bars.top, bars.right, bars.bottom);
                return WindowInsetsCompat.CONSUMED;
            });
        }
        attachNativeBridgeAndConfigureWebView();
        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override
            public void handleOnBackPressed() {
                WebView webView = getBridge() != null ? getBridge().getWebView() : null;
                if (webView != null && webView.canGoBack()) {
                    webView.goBack();
                } else {
                    setEnabled(false);
                    getOnBackPressedDispatcher().onBackPressed();
                    setEnabled(true);
                }
            }
        });
    }

    private void attachNativeBridgeAndConfigureWebView() {
        if (getBridge() == null || getBridge().getWebView() == null) {
            return;
        }
        WebView webView = getBridge().getWebView();
        WebSettings settings = webView.getSettings();
        settings.setUseWideViewPort(true);
        settings.setLoadWithOverviewMode(true);
        settings.setTextZoom(100);

        if (bridgeAttached) {
            return;
        }
        bridgeAttached = true;

        long versionCode = 1L;
        String versionName = "1.1";
        try {
            PackageInfo pkgInfo = getPackageManager().getPackageInfo(getPackageName(), 0);
            versionCode = Build.VERSION.SDK_INT >= Build.VERSION_CODES.P
                ? pkgInfo.getLongVersionCode()
                : pkgInfo.versionCode;
            if (pkgInfo.versionName != null && !pkgInfo.versionName.trim().isEmpty()) {
                versionName = pkgInfo.versionName.trim();
            }
        } catch (Exception ignored) {
            // Keep defaults if package metadata lookup fails
        }

        webView.addJavascriptInterface(
            new NativeAppBridge(versionCode, versionName),
            "VeggieNativeApp"
        );
        SharedPreferences prefs = getSharedPreferences("veggie_app_meta", MODE_PRIVATE);
        long lastCode = prefs.getLong("last_version_code", -1L);
        if (lastCode != versionCode) {
            prefs.edit().putLong("last_version_code", versionCode).apply();
            webView.clearCache(true);
            if (lastCode != -1L) {
                webView.post(webView::reload);
            }
        }
    }

    @Override
    public void onStart() {
        super.onStart();
        attachNativeBridgeAndConfigureWebView();
        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override
            public void handleOnBackPressed() {
                WebView webView = getBridge() != null ? getBridge().getWebView() : null;
                if (webView != null && webView.canGoBack()) {
                    webView.goBack();
                } else {
                    setEnabled(false);
                    getOnBackPressedDispatcher().onBackPressed();
                    setEnabled(true);
                }
            }
        });
    }
}
