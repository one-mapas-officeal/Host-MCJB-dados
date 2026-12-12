package com.mcjb.controletv;

import android.app.Activity;
import android.app.Presentation;
import android.hardware.display.DisplayManager;
import android.view.Display;
import android.content.SharedPreferences;
import android.os.Bundle;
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
        form.addView(host); form.addView(pin); form.addView(go);
        setContentView(form);
    }

    @Override public void onBackPressed() {
        if (web != null) { web = null; if (tv != null) { tv.dismiss(); tv = null; } setContentView(form); } else super.onBackPressed();
    }
}
