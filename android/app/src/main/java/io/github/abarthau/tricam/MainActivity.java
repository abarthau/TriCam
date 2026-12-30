package io.github.abarthau.tricam;

import android.app.Activity;
import android.app.DownloadManager;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.ContentValues;
import android.content.Intent;
import android.content.pm.ActivityInfo;
import android.graphics.Color;
import android.net.Uri;
import android.net.http.SslError;
import android.os.Bundle;
import android.os.Environment;
import android.provider.MediaStore;
import android.util.Base64;
import android.view.Gravity;
import android.view.View;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;
import android.webkit.CookieManager;
import android.webkit.HttpAuthHandler;
import android.webkit.JavascriptInterface;
import android.webkit.SslErrorHandler;
import android.webkit.URLUtil;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebStorage;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.webkit.WebViewDatabase;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;
import java.io.IOException;
import java.io.OutputStream;

/** Affiche l'interface du serveur TriCam, et lui prête la galerie, le partage et le plein écran du téléphone. */
public final class MainActivity extends Activity {
    static final String RELOAD = "io.github.abarthau.tricam.RELOAD", SERVER = "io.github.abarthau.tricam.SERVER";
    private FrameLayout root;
    private static final int PICK = 1;
    private ValueCallback<Uri[]> picked;
    private WebView web;
    private LinearLayout failure;
    private TextView reason;
    private View full;
    private WebChromeClient.CustomViewCallback leaveFull;
    private Server server;
    private boolean failed;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        root = new FrameLayout(this);
        setContentView(root);
        keepClearOfBars(root);
        web = new WebView(this);
        root.addView(web);
        failure = failureView();
        root.addView(failure);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        s.setMediaPlaybackRequiresUserGesture(false);
        web.addJavascriptInterface(new Bridge(), "TriCamApp");
        web.setWebViewClient(new Client());
        web.setWebChromeClient(new Chrome());
        web.setDownloadListener((url, agent, disposition, type, size) -> download(url, disposition, type));
        open(getIntent());
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        String action = intent.getAction();
        if (RELOAD.equals(action) || SERVER.equals(action)) open(intent);
    }

    private void open(Intent intent) {
        Server chosen = Server.load(this);
        if (chosen == null || SERVER.equals(intent.getAction())) {
            changeServer(0);
            if (chosen == null) finish();
            if (chosen == null || server != null) return;
        }
        if (server != null && !Address.sameServer(server.url, chosen.url)) {
            WebStorage.getInstance().deleteAllData();
            CookieManager.getInstance().removeAllCookies(null);
            web.clearCache(true);
        }
        WebViewDatabase.getInstance(this).clearHttpAuthUsernamePassword();
        server = chosen;
        load();
    }

    private void load() {
        failed = false;
        failure.setVisibility(View.GONE);
        web.setVisibility(View.VISIBLE);
        web.loadUrl(server.url);
    }

    private void changeServer(int message) {
        startActivity(new Intent(this, ConnectActivity.class).putExtra(ConnectActivity.MESSAGE, message));
    }

    /** Depuis Android 15, une application s'affiche aussi sous les barres du système. */
    static void keepClearOfBars(View view) {
        view.setOnApplyWindowInsetsListener((v, insets) -> {
            if (android.os.Build.VERSION.SDK_INT >= 30) {
                android.graphics.Insets i = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                v.setPadding(i.left, i.top, i.right, i.bottom);
                return WindowInsets.CONSUMED;
            }
            return v.onApplyWindowInsets(insets);
        });
    }

    private LinearLayout failureView() {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setGravity(Gravity.CENTER);
        int space = Math.round(24 * getResources().getDisplayMetrics().density);
        box.setPadding(space, space, space, space);
        reason = new TextView(this);
        reason.setGravity(Gravity.CENTER);
        reason.setPadding(0, 0, 0, space);
        Button retry = new Button(this), change = new Button(this);
        retry.setText(R.string.retry);
        retry.setOnClickListener(v -> load());
        change.setText(R.string.change_server);
        change.setOnClickListener(v -> changeServer(0));
        box.addView(reason);
        box.addView(retry);
        box.addView(change);
        box.setVisibility(View.GONE);
        return box;
    }

    private void fail(int message) {
        failed = true;
        reason.setText(message);
        web.setVisibility(View.GONE);
        failure.setVisibility(View.VISIBLE);
    }

    /** Une vidéo part dans les téléchargements. Les images passent par Bridge. */
    private void download(String url, String disposition, String type) {
        if (!Address.sameServer(server.url, url)) return;
        String name = Address.fileName(URLUtil.guessFileName(url, disposition, type));
        getSystemService(DownloadManager.class).enqueue(new DownloadManager.Request(Uri.parse(url)).addRequestHeader("Authorization", server.authorization())
                .setTitle(name).setMimeType(type).setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
                .setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, name));
        Toast.makeText(this, getString(R.string.downloading, name), Toast.LENGTH_SHORT).show();
    }

    // La page sait si elle peut revenir en arrière : visionneuse, réglages, caméra seule.
    @Override
    @SuppressWarnings("deprecation")
    public void onBackPressed() {
        if (full != null) leaveFull.onCustomViewHidden();
        else if (failed) super.onBackPressed();
        else web.evaluateJavascript("window.appBack ? appBack() : false", done -> {
            if (!"true".equals(done)) moveTaskToBack(true);
        });
    }

    @Override
    protected void onPause() {
        web.onPause();
        super.onPause();
    }

    @Override
    protected void onResume() {
        super.onResume();
        web.onResume();
    }

    @Override
    protected void onDestroy() {
        root.removeView(web);
        web.destroy();
        super.onDestroy();
    }

    private final class Client extends WebViewClient {
        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            Uri url = request.getUrl();
            if (Address.sameServer(server.url, url.toString())) return false;
            String scheme = String.valueOf(url.getScheme());
            if (scheme.equals("https") || scheme.equals("http") || scheme.equals("mailto")) {
                try {
                    startActivity(new Intent(scheme.equals("mailto") ? Intent.ACTION_SENDTO : Intent.ACTION_VIEW, url));
                } catch (ActivityNotFoundException e) {
                    Toast.makeText(MainActivity.this, R.string.no_app, Toast.LENGTH_SHORT).show();
                }
            }
            return true;
        }

        @Override
        public void onReceivedHttpAuthRequest(WebView view, HttpAuthHandler handler, String host, String realm) {
            String mine = Uri.parse(server.url).getHost();
            // useHttpAuthUsernamePassword() : faux si ce mot de passe vient d'être refusé.
            if (handler.useHttpAuthUsernamePassword() && (host.equalsIgnoreCase(mine) || host.toLowerCase(java.util.Locale.ROOT).startsWith(mine + ":"))) {
                handler.proceed(server.user, server.password);
            } else {
                handler.cancel();
                if (!failed) {
                    fail(R.string.refused);
                    changeServer(R.string.refused);
                }
            }
        }

        @Override
        public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
            if (request.isForMainFrame()) fail(R.string.unreachable);
        }

        @Override
        public void onReceivedSslError(WebView view, SslErrorHandler handler, SslError error) {
            handler.cancel();
            fail(R.string.bad_certificate);
        }
    }

    /** Photo de profil ou sauvegarde : Android montre son sélecteur, et la page ne reçoit que le fichier choisi. */
    @Override
    @SuppressWarnings("deprecation")
    protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request != PICK || picked == null) return;
        picked.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(result, data));
        picked = null;
    }

    private final class Chrome extends WebChromeClient {
        @Override
        @SuppressWarnings("deprecation")
        public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback, FileChooserParams params) {
            boolean image = String.join(",", params.getAcceptTypes()).startsWith("image/");  // sinon une sauvegarde, d'un type inconnu d'Android
            if (picked != null) picked.onReceiveValue(null);
            picked = callback;
            try {
                startActivityForResult(new Intent(Intent.ACTION_GET_CONTENT).addCategory(Intent.CATEGORY_OPENABLE).setType(image ? "image/*" : "*/*"), PICK);
            } catch (ActivityNotFoundException e) {
                picked = null;
                Toast.makeText(MainActivity.this, R.string.no_app, Toast.LENGTH_SHORT).show();
                return false;
            }
            return true;
        }

        @Override
        public void onShowCustomView(View view, CustomViewCallback callback) {
            if (full != null) onHideCustomView();
            full = view;
            leaveFull = callback;
            setRequestedOrientation(ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE);  // même si la rotation est bloquée
            view.setBackgroundColor(Color.BLACK);
            ((FrameLayout) getWindow().getDecorView()).addView(view, new FrameLayout.LayoutParams(-1, -1));
            bars(false);
        }

        @Override
        public void onHideCustomView() {
            if (full == null) return;
            ((FrameLayout) getWindow().getDecorView()).removeView(full);
            full = null;
            leaveFull = null;
            setRequestedOrientation(ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED);
            bars(true);
        }
    }

    @SuppressWarnings("deprecation")
    private void bars(boolean shown) {
        if (android.os.Build.VERSION.SDK_INT >= 30) {
            WindowInsetsController c = getWindow().getInsetsController();
            if (c == null) return;
            c.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
            if (shown) c.show(WindowInsets.Type.systemBars());
            else c.hide(WindowInsets.Type.systemBars());
        } else {
            getWindow().getDecorView().setSystemUiVisibility(shown ? 0 : View.SYSTEM_UI_FLAG_FULLSCREEN | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY);
        }
    }

    /** Fonctions offertes à la page. Seul le serveur choisi peut s'afficher ici, donc les appeler. */
    private final class Bridge {
        @JavascriptInterface
        public boolean save(String name, String type, String data) {
            ContentValues v = new ContentValues();
            v.put(MediaStore.Images.Media.DISPLAY_NAME, Address.fileName(name));
            v.put(MediaStore.Images.Media.MIME_TYPE, "image/png".equals(type) ? "image/png" : "image/jpeg");
            v.put(MediaStore.Images.Media.RELATIVE_PATH, Environment.DIRECTORY_PICTURES + "/TriCam");
            Uri uri = null;
            try {
                uri = getContentResolver().insert(MediaStore.Images.Media.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY), v);
                if (uri == null) return false;
                try (OutputStream out = getContentResolver().openOutputStream(uri)) {
                    if (out == null) throw new IOException();
                    out.write(Base64.decode(data, Base64.DEFAULT));
                }
                return true;
            } catch (IOException | RuntimeException e) {
                if (uri != null) getContentResolver().delete(uri, null, null);
                return false;
            }
        }

        @JavascriptInterface
        public boolean share(String name, String type, String data, String text) {
            try {
                Uri uri = SharedImages.put(MainActivity.this, name, Base64.decode(data, Base64.DEFAULT));
                Intent send = new Intent(Intent.ACTION_SEND).setType("image/png".equals(type) ? "image/png" : "image/jpeg")
                        .putExtra(Intent.EXTRA_STREAM, uri).putExtra(Intent.EXTRA_TEXT, text).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                send.setClipData(ClipData.newRawUri(name, uri));
                runOnUiThread(() -> startActivity(Intent.createChooser(send, getString(R.string.share))));
                return true;
            } catch (IOException | IllegalArgumentException e) {
                return false;
            }
        }

        /** Garde l'écran allumé pendant le direct. */
        @JavascriptInterface
        public void awake(boolean on) {
            runOnUiThread(() -> {
                if (on) getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
                else getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
            });
        }

        @JavascriptInterface
        public void server() {
            runOnUiThread(() -> changeServer(0));
        }
    }
}
