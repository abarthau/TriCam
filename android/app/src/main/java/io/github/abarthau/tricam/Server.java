package io.github.abarthau.tricam;

import android.content.Context;
import android.content.SharedPreferences;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.KeyStore;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;
import javax.net.ssl.SSLException;
import org.json.JSONException;
import org.json.JSONObject;

/** Serveur choisi. Le mot de passe est chiffré par une clé que le téléphone ne laisse pas sortir. */
final class Server {
    private static final String KEY = "tricam";
    final String url, user, password;

    Server(String url, String user, String password) {
        this.url = url;
        this.user = user;
        this.password = password;
    }

    private static SharedPreferences store(Context c) {
        return c.getSharedPreferences("server", Context.MODE_PRIVATE);
    }

    /** Null si aucun serveur n'est réglé, ou si la clé du téléphone a changé. */
    static Server load(Context c) {
        SharedPreferences s = store(c);
        String url = s.getString("url", null), secret = s.getString("password", null);
        if (url == null || secret == null) return null;
        try {
            byte[] all = Base64.decode(secret, Base64.NO_WRAP);
            Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
            cipher.init(Cipher.DECRYPT_MODE, key(), new GCMParameterSpec(128, all, 0, 12));
            return new Server(url, s.getString("user", ""), new String(cipher.doFinal(all, 12, all.length - 12), StandardCharsets.UTF_8));
        } catch (GeneralSecurityException | IOException | IllegalArgumentException e) {
            return null;
        }
    }

    void save(Context c) throws GeneralSecurityException, IOException {
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.ENCRYPT_MODE, key());
        byte[] iv = cipher.getIV(), secret = cipher.doFinal(password.getBytes(StandardCharsets.UTF_8)), all = new byte[12 + secret.length];
        System.arraycopy(iv, 0, all, 0, 12);
        System.arraycopy(secret, 0, all, 12, secret.length);
        store(c).edit().putString("url", url).putString("user", user).putString("password", Base64.encodeToString(all, Base64.NO_WRAP)).apply();
    }

    private static SecretKey key() throws GeneralSecurityException, IOException {
        KeyStore keys = KeyStore.getInstance("AndroidKeyStore");
        keys.load(null);
        if (keys.getKey(KEY, null) instanceof SecretKey known) return known;
        KeyGenerator maker = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore");
        maker.init(new KeyGenParameterSpec.Builder(KEY, KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).setKeySize(256).build());
        return maker.generateKey();
    }

    String authorization() {
        return "Basic " + Base64.encodeToString((user + ":" + password).getBytes(StandardCharsets.UTF_8), Base64.NO_WRAP);
    }

    /** Essai de connexion, hors du fil de l'interface. Renvoie 0 si tout va bien, sinon le message à afficher. */
    int check() {
        HttpURLConnection link = null;
        try {
            link = (HttpURLConnection) new URL(url + "api/version").openConnection();
            link.setConnectTimeout(8000);
            link.setReadTimeout(8000);
            link.setInstanceFollowRedirects(false);  // le mot de passe ne doit pas suivre vers une autre machine
            link.setRequestProperty("Authorization", authorization());
            int code = link.getResponseCode();
            if (code == 401 || code == 403) return R.string.refused;
            if (code != 200) return R.string.not_tricam;
            ByteArrayOutputStream text = new ByteArrayOutputStream();
            try (InputStream in = link.getInputStream()) {
                byte[] part = new byte[4096];
                for (int n; (n = in.read(part)) > 0 && text.size() < 65536; ) text.write(part, 0, n);
            }
            return new JSONObject(text.toString("UTF-8")).has("current") ? 0 : R.string.not_tricam;
        } catch (JSONException e) {
            return R.string.not_tricam;
        } catch (SSLException e) {
            return R.string.bad_certificate;
        } catch (IOException e) {
            return R.string.unreachable;
        } finally {
            if (link != null) link.disconnect();
        }
    }
}
