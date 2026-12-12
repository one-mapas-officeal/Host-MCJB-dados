package com.mcjb.controletv;

import android.app.Activity;
import android.app.Presentation;
import android.hardware.display.DisplayManager;
import android.view.Display;
import android.content.SharedPreferences;
import android.content.Intent;
import android.os.Bundle;
import android.util.Base64;
import android.widget.Toast;
import java.io.InputStream;
import android.text.InputType;
import android.view.ViewGroup;
import android.webkit.WebView;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;

/** Pede IP:porta e PIN mostrados pelo system.py e abre a tela de controle (touchpad + teclado do celular). */
public class MainActivity extends Activity {
    WebView web;
    LinearLayout form;
    Presentation tv;

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        SharedPreferences sp = getPreferences(MODE_PRIVATE);
        form = new LinearLayout(this);
        form.setOrientation(LinearLayout.VERTICAL);
        form.setPadding(40, 80, 40, 40);
        EditText host = new EditText(this), pin = new EditText(this);
        host.setHint("IP:porta (ex: 192.168.0.10:8080)");
        host.setText(sp.getString("host", "127.0.0.1:8080"));
        pin.setHint("PIN");
        pin.setInputType(InputType.TYPE_CLASS_NUMBER);
        pin.setText(sp.getString("pin", ""));
        Button go = new Button(this);
        go.setText("Conectar");
        go.setOnClickListener(v -> {
            String h = host.getText().toString().trim(), p = pin.getText().toString().trim();
            if (h.isEmpty() || p.isEmpty()) return;
            if (!h.contains(":")) h += ":8080";
            sp.edit().putString("host", h).putString("pin", p).apply();
            web = new WebView(this);
            web.getSettings().setJavaScriptEnabled(true);
            setContentView(web, new ViewGroup.LayoutParams(-1, -1));
            web.loadUrl("http://" + h + "/remote?p=" + p);
            // tela externa (HDMI/Miracast) mostra o desktop; sem ela, use o link da TV do system.py
            Display[] d = ((DisplayManager) getSystemService(DISPLAY_SERVICE)).getDisplays(DisplayManager.DISPLAY_CATEGORY_PRESENTATION);
            if (d.length > 0) {
                tv = new Presentation(this, d[0]);
                WebView w = new WebView(tv.getContext());
                w.getSettings().setJavaScriptEnabled(true);
                tv.setContentView(w);
                w.loadUrl("http://" + h + "/?p=" + p);
                tv.show();
            }
        });
        Button start = new Button(this);
        start.setText("Iniciar sistema (via Termux)");
        start.setOnClickListener(v -> iniciar());
        form.addView(start);
        form.addView(host); form.addView(pin); form.addView(go);
        setContentView(form);
        requestPermissions(new String[]{"com.termux.permission.RUN_COMMAND"}, 1);
    }

    /** Copia os scripts embutidos para o Termux e inicia o system.py (1a vez instala o Ubuntu: demora e baixa ~2 GB). */
    void iniciar() {
        try {
            StringBuilder sh = new StringBuilder("mkdir -p ~/controle-tv && cd ~/controle-tv\n");
            for (String f : new String[]{"system.py", "iniciar.sh", "instalar-termux.sh"}) {
                InputStream in = getAssets().open(f);
                byte[] b = new byte[in.available()];
                in.read(b); in.close();
                sh.append("echo ").append(Base64.encodeToString(b, Base64.NO_WRAP)).append(" | base64 -d > ").append(f).append("\n");
            }
            sh.append("[ -d $PREFIX/var/lib/proot-distro/installed-rootfs/ubuntu ] || sh instalar-termux.sh\n")
              .append("pkill -f system.py; nohup sh iniciar.sh > log.txt 2>&1 &\n");
            Intent i = new Intent("com.termux.RUN_COMMAND");
            i.setClassName("com.termux", "com.termux.app.RunCommandService");
            i.putExtra("com.termux.RUN_COMMAND_PATH", "/data/data/com.termux/files/usr/bin/sh");
            i.putExtra("com.termux.RUN_COMMAND_ARGUMENTS", new String[]{"-c", sh.toString()});
            i.putExtra("com.termux.RUN_COMMAND_BACKGROUND", true);
            startService(i);
            Toast.makeText(this, "Iniciando... espere ~1 min (1a vez: bem mais) e toque em Conectar", Toast.LENGTH_LONG).show();
        } catch (Exception e) {
            Toast.makeText(this, "Falhou: " + e + " (Termux instalado? allow-external-apps=true?)", Toast.LENGTH_LONG).show();
        }
    }

    @Override public void onBackPressed() {
        if (web != null) { web = null; if (tv != null) { tv.dismiss(); tv = null; } setContentView(form); } else super.onBackPressed();
    }
}
