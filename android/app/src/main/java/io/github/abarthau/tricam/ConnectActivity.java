package io.github.abarthau.tricam;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.graphics.Typeface;
import android.os.Bundle;
import android.view.inputmethod.EditorInfo;
import android.widget.Button;
import android.widget.EditText;
import android.widget.TextView;
import java.io.IOException;
import java.security.GeneralSecurityException;

/** Saisie de l'adresse et des identifiants, vérifiés avant d'être enregistrés. */
public final class ConnectActivity extends Activity {
    static final String MESSAGE = "message";
    private EditText address, user, password;
    private TextView status;
    private Button connect;
    private Server known;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        setContentView(R.layout.connect);
        MainActivity.keepClearOfBars(findViewById(R.id.root));
        address = findViewById(R.id.address);
        user = findViewById(R.id.user);
        password = findViewById(R.id.password);
        password.setTypeface(Typeface.DEFAULT);  // un champ masqué passe sinon en chasse fixe
        status = findViewById(R.id.status);
        connect = findViewById(R.id.connect);
        known = Server.load(this);
        if (state == null) {
            address.setText(known == null ? "" : known.url);
            user.setText(known == null ? "admin" : known.user);
        }
        if (known != null) password.setHint(R.string.password_known);
        int message = getIntent().getIntExtra(MESSAGE, 0);
        if (message != 0) status.setText(message);
        connect.setOnClickListener(v -> start());
        password.setOnEditorActionListener((v, action, event) -> {
            if (action != EditorInfo.IME_ACTION_DONE) return false;
            start();
            return true;
        });
    }

    private void start() {
        if (!connect.isEnabled()) return;
        String url = Address.normalise(address.getText().toString());
        if (url == null) {
            status.setText(R.string.bad_address);
            return;
        }
        String typed = password.getText().toString();
        // Le mot de passe enregistré ne part jamais vers une autre machine.
        boolean keep = typed.isEmpty() && known != null && Address.sameServer(known.url, url);
        Server server = new Server(url, user.getText().toString().trim(), keep ? known.password : typed);
        if (url.startsWith("http:") && !Address.isLocal(url)) {
            new AlertDialog.Builder(this).setTitle(R.string.clear_title).setMessage(R.string.clear_text)
                    .setNegativeButton(R.string.cancel, null).setPositiveButton(R.string.connect, (d, w) -> check(server)).show();
        } else check(server);
    }

    private void check(Server server) {
        connect.setEnabled(false);
        status.setText(R.string.connecting);
        new Thread(() -> {
            int problem = server.check();
            if (problem == 0) {
                try {
                    server.save(this);
                } catch (GeneralSecurityException | IOException e) {
                    problem = R.string.unreachable;
                }
            }
            int result = problem;
            runOnUiThread(() -> {
                if (isDestroyed()) return;
                connect.setEnabled(true);
                if (result != 0) {
                    status.setText(result);
                    return;
                }
                startActivity(new Intent(this, MainActivity.class).setAction(MainActivity.RELOAD).addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP));
                finish();
            });
        }).start();
    }
}
