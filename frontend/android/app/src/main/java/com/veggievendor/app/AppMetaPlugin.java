package com.veggievendor.app;

import android.content.pm.PackageInfo;
import android.os.Build;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

@CapacitorPlugin(name = "AppMeta")
public class AppMetaPlugin extends Plugin {
    @PluginMethod
    public void getInfo(PluginCall call) {
        long versionCode = 0L;
        String versionName = "";
        try {
            PackageInfo pkgInfo = getContext()
                .getPackageManager()
                .getPackageInfo(getContext().getPackageName(), 0);
            versionCode = Build.VERSION.SDK_INT >= Build.VERSION_CODES.P
                ? pkgInfo.getLongVersionCode()
                : pkgInfo.versionCode;
            if (pkgInfo.versionName != null) {
                versionName = pkgInfo.versionName.trim();
            }
        } catch (Exception ignored) {
            // Return 0 / empty string on lookup failure
        }

        JSObject ret = new JSObject();
        ret.put("buildNumber", versionCode);
        ret.put("versionName", versionName);
        call.resolve(ret);
    }
}
