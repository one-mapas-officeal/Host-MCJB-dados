#!/usr/bin/env python3
"""Linux Mint (X11) -> TV: transmite a tela e recebe mouse/teclado do app Android.
Uso: sudo apt install xdotool python3-pip && pip install mss pillow && python3 system.py
Na TV abra o link "TV" que aparece no terminal (navegador da TV). No celular, use o APK."""
import io, json, secrets, socket, subprocess, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
import mss
from PIL import Image

PORT, PIN = 8080, f"{secrets.randbelow(10000):04d}"  # PIN impede que outros da rede controlem o PC
FPS, LARG = 15, 1280

TV = b"<!doctype html><body style='margin:0;background:#000'><img src=/stream?p=%s style='width:100vw;height:100vh;object-fit:contain'>"
REMOTE = """<!doctype html><meta name=viewport content="width=device-width,user-scalable=no">
<body style="margin:0;background:#111;color:#fff;font:16px sans-serif;overflow:hidden">
<div id=pad style="height:calc(100vh - 60px);touch-action:none;display:flex;align-items:center;justify-content:center;color:#666">toque = clique | 2 dedos = rolar / botão direito</div>
<div style="height:60px;display:flex;gap:8px;padding:8px;box-sizing:border-box">
<button id=kb style="flex:1;font-size:18px">⌨ Teclado</button><button id=rc style="flex:1;font-size:18px">Botão direito</button></div>
<input id=in autocapitalize=off autocomplete=off style="position:fixed;left:-99px;top:0;opacity:0">
<script>
const P=new URLSearchParams(location.search).get('p');
const send=o=>fetch('/cmd?p='+P,{method:'POST',body:JSON.stringify(o)});
let last=null,acc={x:0,y:0},t0=0,moved=false,n=0,tm=setInterval(()=>{if(acc.x||acc.y){send({t:'move',dx:acc.x,dy:acc.y});acc={x:0,y:0}}},30);
const pad=document.getElementById('pad');
pad.ontouchstart=e=>{n=Math.max(n,e.touches.length);if(e.touches.length==1){t0=Date.now();moved=false}last=[e.touches[0].clientX,e.touches[0].clientY]};
pad.ontouchmove=e=>{const t=e.touches[0],dx=t.clientX-last[0],dy=t.clientY-last[1];last=[t.clientX,t.clientY];moved=true;
 if(e.touches.length>1)send({t:'scroll',d:dy>0?-1:1});else{acc.x+=Math.round(dx*2);acc.y+=Math.round(dy*2)}};
pad.ontouchend=e=>{if(e.touches.length==0){if(!moved&&Date.now()-t0<300)send({t:'click',b:n>1?3:1});n=0}};
rc.onclick=()=>send({t:'click',b:3});
const i=document.getElementById('in');kb.onclick=()=>i.focus();
i.oninput=e=>{if(e.data)send({t:'text',s:e.data});i.value=''};
i.onkeydown=e=>{const m={Backspace:'BackSpace',Enter:'Return'}[e.key];if(m){send({t:'key',k:m});e.preventDefault()}};
</script>"""

def xdo(*a): subprocess.run(["xdotool", *map(str, a)], check=False)

def cmd(c):
    t = c.get("t")
    if t == "move": xdo("mousemove_relative", "--", int(c["dx"]), int(c["dy"]))
    elif t == "click": xdo("click", {1: 1, 3: 3}.get(c.get("b"), 1))
    elif t == "scroll": xdo("click", 4 if c.get("d", 1) > 0 else 5)
    elif t == "key" and c.get("k") in ("BackSpace", "Return"): xdo("key", c["k"])
    elif t == "text": xdo("type", "--delay", 0, "--", str(c["s"])[:100])

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def ok(self, body, ctype="text/html"):
        self.send_response(200); self.send_header("Content-Type", ctype); self.end_headers(); self.wfile.write(body)
    def auth(self):
        u = urlparse(self.path)
        if parse_qs(u.query).get("p", [""])[0] == PIN: return u.path
        self.send_error(403)
    def do_GET(self):
        p = self.auth()
        if p == "/": self.ok(TV % PIN.encode())
        elif p == "/remote": self.ok(REMOTE.encode())
        elif p == "/stream": self.stream()
    def do_POST(self):
        if self.auth() != "/cmd": return
        try: cmd(json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0)))))
        except (ValueError, KeyError, TypeError): pass
        self.ok(b"ok", "text/plain")
    def stream(self):
        self.send_response(200); self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=f"); self.end_headers()
        with mss.mss() as s:
            try:
                while True:
                    t = time.time(); g = s.grab(s.monitors[1])
                    im = Image.frombytes("RGB", g.size, g.bgra, "raw", "BGRX")
                    im.thumbnail((LARG, LARG * 9)); b = io.BytesIO(); im.save(b, "JPEG", quality=60)
                    self.wfile.write(b"--f\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n%s\r\n" % (b.tell(), b.getvalue()))
                    time.sleep(max(0, 1 / FPS - (time.time() - t)))
            except (BrokenPipeError, ConnectionResetError): pass

if __name__ == "__main__":
    k = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); k.connect(("8.8.8.8", 80)); ip = k.getsockname()[0]
    print(f"TV (abra no navegador da TV): http://{ip}:{PORT}/?p={PIN}\nApp Android: IP {ip}  PORTA {PORT}  PIN {PIN}")
    ThreadingHTTPServer(("", PORT), H).serve_forever()
