#!/usr/bin/env python3
"""Site da Host MCJB num endereço só (porta 80): as páginas de /var/www/mcjb, o painel de ADM em /adm/
e o painel de cada servidor (painel.py, porta 8081 só por dentro) sem precisar de :8081.
No painel de ADM só o dono e os ADMs entram (usuário + senha).

Mostra os servidores ativos e os parados, com busca por nome.
"Parar por pagamento": desliga o servidor pela API e o HOST MCJB | BOT manda em #servidores-parados "**Nome** pagar 20 reais".
"Pago": liga de novo e avisa no mesmo canal. "Mandar ativos no Discord": lista dos ligados em #servidores-ativos.

Na VPS (pasta do api.py):
    python3 adm.py --usuario NOME          cria ou troca a senha de um ADM (pede a senha sem mostrar)
    python3 adm.py --tirar NOME            tira um ADM
    python3 adm.py --dono NOME             esse ADM vira dono (muda senha de servidor e cria servidor)
    python3 adm.py --bot                   guarda o token do bot (pede sem mostrar; fica só em adm.json, fora do git)
    MCJB_TOKEN=... python3 adm.py          liga o site (o token é o mesmo da API)
"""
import functools, getpass, hashlib, hmac, http.client, json, os, re, secrets, shutil, subprocess, sys, threading, time
import unicodedata
import correio
import urllib.parse, urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

BASE = os.path.dirname(os.path.abspath(__file__))
CFG = os.path.join(BASE, "adm.json")  # usuários (hash) e token do bot: fora do git
API = "http://127.0.0.1:8080"
SITE = os.environ.get("MCJB_SITE", "/var/www/mcjb")
PAINEL = ("/painel.html", "/painel.css", "/painel.js", "/api/p/")  # vão para o painel.py (porta 8081)
MENSAL = 20
DONOS = {"arthurdevpromax"}  # + os de "python3 adm.py --dono NOME": mudam senha de servidor e criam servidor
SENHAS = os.path.join(BASE, "senhas")  # as mesmas do painel.py (painel de cada servidor)
CANAIS = {"parados": "1583482776479342785", "ativos": "1583484090076631111",  # #servidores-parados, #servidores-ativos
          "host-on": "1580676155701469284", "anuncios": "1580676193412186204"}       # #host-on, #anuncios
TRAVA = threading.Lock()
FALHAS = {}


def ler():
    try:
        return json.load(open(CFG))
    except (OSError, ValueError):
        return {"usuarios": {}}


def gravar(c):
    tmp = CFG + ".tmp"
    with open(tmp, "w") as f:
        json.dump(c, f, indent=1)
    os.chmod(tmp, 0o600)
    os.replace(tmp, CFG)


def _hash(s, sal):
    return hashlib.scrypt(s.encode(), salt=sal, n=2 ** 14, r=8, p=1).hex()


def senha_ok(u, s):
    d = ler()["usuarios"].get(u.lower())
    return bool(d) and hmac.compare_digest(_hash(s, bytes.fromhex(d["sal"])), d["hash"])


def senha_servidor(nome, senha):  # igual ao definir_senha do painel.py
    senha = unicodedata.normalize("NFKC", senha).strip()
    if len(senha) < 6:
        raise ValueError("senha com 6+ caracteres")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", nome) or not os.path.isdir(os.path.join(BASE, "servidores", nome)):
        raise ValueError("servidor não existe")
    os.makedirs(SENHAS, mode=0o700, exist_ok=True)
    sal = secrets.token_bytes(16)
    pf = os.path.join(SENHAS, nome + ".json")
    with open(pf + ".tmp", "w") as f:
        json.dump({"sal": sal.hex(), "hash": _hash(senha, sal)}, f)
    os.chmod(pf + ".tmp", 0o600)
    os.replace(pf + ".tmp", pf)


def bonito(nome):  # dominus-smp -> Dominus SMP
    return " ".join(p.upper() if len(p) <= 3 else p[:1].upper() + p[1:] for p in re.split(r"[-_]", nome) if p)


def discord(qual, texto):
    token = ler().get("bot")
    if not token:
        return "token do bot não configurado (python3 adm.py --bot)"
    req = urllib.request.Request(f"https://discord.com/api/v10/channels/{CANAIS[qual]}/messages",
                                 json.dumps({"content": texto[:2000]}).encode(),
                                 {"Content-Type": "application/json", "User-Agent": "DiscordBot (HostMCJB-ADM, 1)",
                                  "Authorization": "Bot " + token})
    try:
        urllib.request.urlopen(req, timeout=10).close()
        return ""
    except OSError as e:
        return f"Discord recusou: {e}"


def api(rota, **q):
    q["token"] = os.environ.get("MCJB_TOKEN", "")
    with urllib.request.urlopen(f"{API}{rota}?{urllib.parse.urlencode(q)}", timeout=150) as r:
        return json.load(r)


def versao():
    m = re.search(r"PONTE_VERSAO = \[(\d+), (\d+), (\d+)\]", open(os.path.join(BASE, "bedrock on java.py")).read())
    return ".".join(m.groups())


def novidades(v):
    m = re.search(rf"^## {re.escape(v)}\n(.*?)(?=^## |\Z)", open(os.path.join(BASE, "novidades.md")).read(), re.S | re.M)
    return m[1].strip() if m else ""


def anunciar():  # versão nova da Host (depois do git pull): manda em #anuncios uma vez só
    try:
        v = versao()
        c = ler()
        if c.get("anunciado") == v:
            return
        texto = f"📣 **Host MCJB {v}**\n" + (novidades(v) or "Nova versão no ar!")
        erro = discord("anuncios", texto)
        if erro:
            print(f"[adm] anúncio {v}: {erro}", flush=True)
        else:
            c = ler()
            c["anunciado"] = v
            gravar(c)
    except OSError as e:
        print(f"[adm] anúncio: {e}", flush=True)


def vigiar():  # servidor caiu ou voltou: avisa em #host-on
    antes = None
    while True:
        try:
            agora = {s["name"]: s["online"] for s in servidores()}
            for nome, on in agora.items():
                if antes is not None and antes.get(nome, on) != on:
                    discord("host-on", f"{'🟢' if on else '🔴'} O servidor **{bonito(nome)}** está {'on' if on else 'off'}")
            antes = agora
        except (OSError, ValueError, KeyError):
            pass  # API reiniciando: tenta de novo
        time.sleep(60)


def servidores():
    return api("/api/servers")["servidores"]


class H(SimpleHTTPRequestHandler):
    def resp(self, code, corpo, tipo="application/json; charset=utf-8"):
        data = corpo if isinstance(corpo, bytes) else json.dumps(corpo, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass

    def painel(self):  # repassa para o painel.py, com o IP de verdade (a trava de senha é por IP)
        n = int(self.headers.get("Content-Length") or 0)
        cab = {k: v for k, v in self.headers.items() if k.lower() in ("content-type", "x-senha", "content-length")}
        cab["X-Real-IP"] = self.client_address[0]
        c = http.client.HTTPConnection("127.0.0.1", 8081, timeout=600)
        try:
            c.request(self.command, self.path, body=self.rfile.read(n) if n else None, headers=cab)
            r = c.getresponse()
            self.send_response(r.status)
            for k, v in r.getheaders():
                if k.lower() not in ("connection", "transfer-encoding", "server", "date"):
                    self.send_header(k, v)
            self.end_headers()
            shutil.copyfileobj(r, self.wfile)  # backup e mundo podem ser grandes: vai em pedaços
        except OSError:
            self.resp(502, {"erro": "painel dos servidores fora do ar"})
        finally:
            c.close()

    def do_GET(self):
        if self.path.startswith(PAINEL):
            return self.painel()
        if self.path.split("?")[0] in ("/adm", "/adm/", "/adm/index.html"):
            return self.resp(200, PAGINA.encode(), "text/html; charset=utf-8")
        if self.path.split("?")[0] in ("/email", "/email/", "/email/index.html"):
            return self.resp(200, correio.PAGINA.encode(), "text/html; charset=utf-8")
        super().do_GET()  # páginas do site

    def travado(self):
        with TRAVA:
            n, t = FALHAS.get(self.client_address[0], (0, 0))
            return n >= 8 and time.time() - t < 300

    def falhou(self):
        with TRAVA:
            ip = self.client_address[0]
            FALHAS[ip] = (FALHAS.get(ip, (0, 0))[0] + 1, time.time())

    def corpo(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(min(n, 20000)) or b"{}")

    def email(self, rota):  # /email/api/<rota>: cada pessoa na sua caixa
        if self.travado():
            return self.resp(429, {"erro": "muitas tentativas erradas: espere 5 minutos"})
        e = correio.entrar(urllib.parse.unquote(self.headers.get("X-Email", "")),
                           urllib.parse.unquote(self.headers.get("X-Senha", "")))
        if not e:
            self.falhou()
            return self.resp(401, {"erro": "e-mail ou senha incorretos"})
        FALHAS.pop(self.client_address[0], None)
        try:
            d = self.corpo()
            if rota == "caixa":
                return self.resp(200, correio.caixa(e))
            if rota == "enviar":
                correio.enviar(e, str(d.get("para", "")), str(d.get("assunto", "")), str(d.get("texto", "")))
                return self.resp(200, {"ok": True})
            if rota in ("lida", "apagar"):
                correio.marcar(e, str(d.get("id", "")), apagar=rota == "apagar")
                return self.resp(200, {"ok": True})
        except ValueError as x:
            return self.resp(400, {"erro": str(x)})
        return self.resp(404, {"erro": "não existe"})

    def do_POST(self):
        if self.path.startswith(PAINEL):
            return self.painel()
        u = urllib.parse.urlparse(self.path)
        if u.path.startswith("/email/api/"):
            return self.email(u.path[len("/email/api/"):])
        if not u.path.startswith("/adm/api/"):
            return self.resp(404, {"erro": "não existe"})
        u = u._replace(path=u.path[4:])
        if self.travado():
            return self.resp(429, {"erro": "muitas tentativas erradas: espere 5 minutos"})
        usuario = urllib.parse.unquote(self.headers.get("X-Usuario", "")).strip()
        if not senha_ok(usuario, urllib.parse.unquote(self.headers.get("X-Senha", ""))):
            self.falhou()
            return self.resp(401, {"erro": "usuário ou senha incorretos"})
        FALHAS.pop(self.client_address[0], None)
        nome = urllib.parse.parse_qs(u.query).get("s", [""])[0]
        dono = usuario.lower() in DONOS | set(ler().get("donos", []))
        try:
            if u.path == "/api/lista":
                return self.resp(200, {"servidores": servidores(), "dono": dono, "emails": correio.contas() if dono else []})
            if u.path in ("/api/email-criar", "/api/email-apagar"):
                if not dono:
                    return self.resp(403, {"erro": "só o dono pode"})
                d = self.corpo()
                try:
                    if u.path == "/api/email-criar":
                        e = correio.criar(str(d.get("nome", "")), str(d.get("senha", "")))
                    else:
                        e = correio.apagar_conta(str(d.get("nome", "")))
                except ValueError as x:
                    return self.resp(400, {"erro": str(x)})
                print(f"[adm] {usuario}: {'criou' if u.path.endswith('criar') else 'apagou'} o e-mail {e}", flush=True)
                return self.resp(200, {"ok": True, "email": e})
            if u.path in ("/api/senha", "/api/criar"):
                if not dono:
                    return self.resp(403, {"erro": "só o dono pode"})
                n = int(self.headers.get("Content-Length") or 0)
                d = json.loads(self.rfile.read(min(n, 10000)) or b"{}")
                if u.path == "/api/senha":
                    try:
                        senha_servidor(nome, str(d.get("senha", "")))
                    except ValueError as e:
                        return self.resp(400, {"erro": str(e)})
                    print(f"[adm] {usuario}: trocou a senha de {nome}", flush=True)
                    return self.resp(200, {"ok": True})
                r = api("/api/creat-server", **{"name": d.get("name", ""), "maxplayerset": d.get("max", ""),
                        "parceria": "1" if d.get("parceria") else "0", "e-mail": d.get("email", ""),
                        "user-dc": d.get("dc", "")})
                try:  # libera as portas novas no firewall (Bedrock 1.26 usa TCP)
                    for porta, proto in ((r["java_port"], "tcp"), (r["bedrock_port"], "tcp"), (r["bedrock_port"], "udp")):
                        subprocess.run(["ufw", "allow", f"{porta}/{proto}"], capture_output=True)
                except FileNotFoundError:
                    pass  # VPS sem ufw
                print(f"[adm] {usuario}: criou {r['name']}", flush=True)
                return self.resp(200, {"ok": True, **r})
            if u.path in ("/api/parar", "/api/pago"):
                pago = u.path == "/api/pago"
                r = api("/api/ligar-server" if pago else "/api/parar-server", name=nome)
                if "erro" in r:
                    return self.resp(400, r)
                msg = (f"**{bonito(r['name'])}** pago, servidor ligado de novo" if pago
                       else f"**{bonito(r['name'])}** pagar {MENSAL} reais")
                print(f"[adm] {usuario}: {msg}", flush=True)
                return self.resp(200, {"ok": True, "aviso": discord("parados", msg)})
            if u.path == "/api/ativos":
                ativos = [s for s in servidores() if s["online"] and not s.get("parado")]
                texto = "**Servidores ativos**\n" + ("\n".join(
                    f"🟢 **{bonito(s['name'])}** · {s['endereco']} · Java {s['java_port']} · Bedrock {s['bedrock_port']}"
                    for s in ativos) or "nenhum")
                return self.resp(200, {"ok": True, "aviso": discord("ativos", texto)})
        except (ValueError, KeyError):
            return self.resp(400, {"erro": "dados inválidos"})
        except urllib.error.HTTPError as e:
            return self.resp(e.code, {"erro": json.loads(e.read() or b"{}").get("erro", str(e))})
        except OSError as e:
            return self.resp(502, {"erro": f"API da Host fora do ar: {e}"})
        return self.resp(404, {"erro": "não existe"})


PAGINA = r'''<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>ADM Host MCJB</title>
<style>body{font-family:system-ui,sans-serif;background:#12141a;color:#e8e8ee;margin:0;padding:16px;max-width:820px;margin:auto}
input,button{font:inherit;padding:10px;border-radius:8px;border:1px solid #333;background:#1c1f27;color:inherit}
button{background:#3b82f6;border:0;cursor:pointer}button.sec{background:#2a2d38}button.ruim{background:#b91c1c}
.card{background:#1c1f27;border-radius:10px;padding:12px;margin:8px 0;display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.card b{flex:1}label{display:block;margin:8px 0}#aviso{white-space:pre-wrap;margin:10px 0}.bom{color:#6f6}.erro{color:#f77}
h2{margin-top:24px}small{color:#8a8fa3}</style></head><body>
<h1>ADM da Host MCJB</h1>
<div id="login"><label>Usuário<input id="u" autocomplete="username"></label>
<label>Senha<input id="p" type="password" autocomplete="current-password"></label><button id="entrar">Entrar</button></div>
<div id="app" hidden>
<input id="busca" placeholder="Pesquisar servidor..." style="width:100%;box-sizing:border-box">
<div id="aviso"></div>
<button class="sec" id="mandar">Mandar ativos no Discord</button> <button class="sec" id="sair">Sair</button>
<h2>Servidores ativos</h2><div id="ativos"></div>
<h2>Servidores parados</h2><div id="parados"></div>
<div id="dono" hidden><h2>Dono</h2>
<div class="card" style="display:block"><b>Mudar senha do painel de um servidor</b>
<label>Servidor<select id="ss"></select></label><label>Nova senha<input id="sn" type="password" autocomplete="new-password"></label>
<button id="mudar">Mudar senha</button></div>
<div class="card" style="display:block"><b>Criar servidor novo</b>
<label>Nome (letras, números e -)<input id="cn"></label><label>Máximo de jogadores<input id="cm" type="number" value="20" min="1"></label>
<label>E-mail do dono<input id="ce" type="email"></label><label>Discord do dono<input id="cd"></label>
<label><input id="cp" type="checkbox"> Parceria (paga R$ 20 se passar de 2 GB)</label>
<button id="criar">Criar servidor</button></div>
<div class="card" style="display:block"><b>E-mails da Host</b> <small>(a pessoa entra em /email/)</small>
<label>Nome do e-mail<input id="en" placeholder="nome"></label><small id="ef"></small>
<label>Senha (para criar, ou nova senha se já existe)<input id="es" type="password" autocomplete="new-password"></label>
<button id="ecriar">Criar e-mail</button><div id="emails"></div></div></div></div>
<script>
const $ = (i) => document.getElementById(i);
let U = '', P = '', lista = [], confirmar = null;
function aviso(t, ruim) { $('aviso').textContent = t; $('aviso').className = ruim ? 'erro' : 'bom'; }
async function req(rota, s, corpo) {
  const r = await fetch(`/adm/api/${rota}${s ? '?s=' + encodeURIComponent(s) : ''}`,
    {method: 'POST', headers: {'X-Usuario': encodeURIComponent(U), 'X-Senha': encodeURIComponent(P), 'Content-Type': 'application/json'},
     body: corpo ? JSON.stringify(corpo) : undefined});
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.erro || ('erro ' + r.status));
  return j;
}
function card(s, botao, classe, rota) {
  const d = document.createElement('div'); d.className = 'card';
  const b = document.createElement('b'); b.textContent = s.name; d.append(b);
  const i = document.createElement('small');
  i.textContent = `${s.online ? 'ligado' : 'desligado'} · ${s.endereco} · Java ${s.java_port} · Bedrock ${s.bedrock_port}`;
  d.append(i);
  const bt = document.createElement('button'); bt.textContent = botao; bt.className = classe;
  bt.onclick = async () => {  // dois toques: confirm() não funciona em todo navegador
    if (confirmar !== bt) { confirmar = bt; bt.textContent = 'Tem certeza? Toque de novo'; return; }
    confirmar = null; bt.disabled = true; aviso('Aguarde...');
    try { const r = await req(rota, s.name); aviso(r.aviso ? 'Feito, mas: ' + r.aviso : 'Feito e avisado no Discord', !!r.aviso); }
    catch (e) { aviso(e.message, true); }
    carregar();
  };
  d.append(bt); return d;
}
function mostrar() {
  const q = $('busca').value.trim().toLowerCase();
  const f = lista.filter((s) => s.name.toLowerCase().includes(q));
  $('ativos').replaceChildren(...f.filter((s) => !s.parado).map((s) => card(s, 'Parar por pagamento', 'ruim', 'parar')));
  $('parados').replaceChildren(...f.filter((s) => s.parado).map((s) => card(s, 'Pago: ligar de novo', '', 'pago')));
  if (!$('ativos').children.length) $('ativos').textContent = 'nenhum';
  if (!$('parados').children.length) $('parados').textContent = 'nenhum';
}
async function carregar() {
  const j = await req('lista'); lista = j.servidores; mostrar();
  $('dono').hidden = !j.dono;
  $('emails').replaceChildren(...j.emails.map((e) => {
    const d = document.createElement('div'); d.className = 'card';
    const b = document.createElement('b'); b.textContent = e; d.append(b);
    const x = document.createElement('button'); x.className = 'ruim'; x.textContent = 'Apagar';
    x.onclick = async () => {
      if (confirmar !== x) { confirmar = x; x.textContent = 'Tem certeza? Toque de novo'; return; }
      try { await req('email-apagar', '', {nome: e}); aviso(e + ' apagado'); } catch (er) { aviso(er.message, true); }
      carregar();
    };
    d.append(x); return d;
  }));
  const v = $('ss').value;
  $('ss').replaceChildren(...lista.map((s) => { const o = document.createElement('option'); o.textContent = s.name; return o; }));
  if (v) $('ss').value = v;
}
$('en').oninput = () => { $('ef').textContent = $('en').value.trim().toLowerCase() + '.onemapasoficeal@host-mcjb.duckdns.org'; };
$('ecriar').onclick = async () => {
  try { const r = await req('email-criar', '', {nome: $('en').value, senha: $('es').value}); $('es').value = '';
    aviso('E-mail ' + r.email + ' pronto. A pessoa entra em ' + location.origin + '/email/'); carregar(); }
  catch (e) { aviso(e.message, true); }
};
$('mudar').onclick = async () => {
  try { await req('senha', $('ss').value, {senha: $('sn').value}); $('sn').value = ''; aviso('Senha de ' + $('ss').value + ' trocada'); }
  catch (e) { aviso(e.message, true); }
};
$('criar').onclick = async () => {
  try {
    const r = await req('criar', '', {name: $('cn').value.trim(), max: $('cm').value, email: $('ce').value.trim(),
      dc: $('cd').value.trim(), parceria: $('cp').checked});
    aviso(`Servidor ${r.name} criado: ${r.endereco} · Java ${r.java_port} · Bedrock ${r.bedrock_port}. Agora defina a senha dele acima.`);
    carregar();
  } catch (e) { aviso(e.message, true); }
};
$('entrar').onclick = async () => {
  U = $('u').value.trim(); P = $('p').value;
  try { await carregar(); $('p').value = ''; $('login').hidden = true; $('app').hidden = false; aviso(''); }
  catch (e) { aviso(e.message, true); $('login').after($('aviso')); }
};
$('p').onkeydown = (e) => { if (e.key === 'Enter') $('entrar').click(); };
$('busca').oninput = mostrar;
$('mandar').onclick = async () => {
  try { const r = await req('ativos'); aviso(r.aviso || 'Lista mandada no Discord', !!r.aviso); } catch (e) { aviso(e.message, true); }
};
$('sair').onclick = () => location.reload();
</script></body></html>'''


def main():
    a = sys.argv[1:]
    if a[:1] == ["--usuario"] and len(a) == 2 and re.fullmatch(r"[A-Za-z0-9_.-]{1,32}", a[1]):
        s = getpass.getpass(f"Senha para {a[1]}: ").strip()
        if len(s) < 8 or s != getpass.getpass("Repita a senha: ").strip():
            sys.exit("senha com 8+ caracteres, igual nas duas vezes")
        c = ler()
        sal = secrets.token_bytes(16)
        c["usuarios"][a[1].lower()] = {"sal": sal.hex(), "hash": _hash(s, sal)}
        gravar(c)
        print(f"ADM {a[1]} salvo")
    elif a[:1] == ["--tirar"] and len(a) == 2:
        c = ler()
        print("tirado" if c["usuarios"].pop(a[1].lower(), None) else "não existe")
        gravar(c)
    elif a[:1] == ["--dono"] and len(a) == 2:
        c = ler()
        if a[1].lower() not in c["usuarios"]:
            sys.exit(f"crie o ADM antes: python3 adm.py --usuario {a[1]}")
        c["donos"] = sorted(set(c.get("donos", [])) | {a[1].lower()})
        gravar(c)
        print(f"{a[1]} agora é dono")
    elif a == ["--bot"]:
        t = getpass.getpass("Token do HOST MCJB | BOT (não aparece): ").strip()
        if not re.fullmatch(r"[\w-]{20,}\.[\w-]{4,}\.[\w-]{20,}", t):
            sys.exit("isso não parece um token de bot do Discord")
        c = ler()
        c["bot"] = t
        gravar(c)
        print("token do bot salvo")
    elif a:
        sys.exit(__doc__)
    else:
        if not ler()["usuarios"]:
            print("AVISO: nenhum ADM ainda (python3 adm.py --usuario SEU_NOME); o site funciona mesmo assim", flush=True)
        threading.Thread(target=anunciar, daemon=True).start()
        threading.Thread(target=vigiar, daemon=True).start()
        threading.Thread(target=correio.servidor_smtp, daemon=True).start()  # recebe e-mail de fora (porta 25)
        porta = int(os.environ.get("MCJB_ADM_PORT", "80"))
        print(f"Site Host MCJB em http://0.0.0.0:{porta}/ (ADM em /adm/)", flush=True)
        ThreadingHTTPServer(("0.0.0.0", porta), functools.partial(H, directory=SITE)).serve_forever()


if __name__ == "__main__":
    main()
