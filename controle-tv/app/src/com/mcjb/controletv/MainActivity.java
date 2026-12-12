package com.mcjb.controletv;

import android.app.Activity;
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

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        SharedPreferences sp = getPreferences(MODE_PRIVATE);
        form = new LinearLayout(this);
        form.setOrientation(LinearLayout.VERTICAL);
        form.setPadding(40, 80, 40, 40);
        EditText host = new EditText(this), pin = new EditText(this);
        host.setHint("IP:porta (ex: 192.168.0.10:8080)");
        host.setText(sp.getString("host", ""));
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
        });
        form.addView(host); form.addView(pin); form.addView(go);
        setContentView(form);
    }

    @Override public void onBackPressed() {
        if (web != null) { web = null; setContentView(form); } else super.onBackPressed();
    }
}
