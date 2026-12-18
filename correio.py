"""E-mail da Host MCJB (nome.onemapasoficeal@host-mcjb.duckdns.org). Só o dono cria as contas (área Dono do ADM).
Cada pessoa entra em /email/ com o e-mail e a senha dela. Entre contas da Host entrega na hora; de fora chega pela
porta 25 desta VPS (o DuckDNS não tem MX, então o Gmail e os outros entregam no IP do domínio) e para fora sai
direto desta VPS. Dados em correio.json (fora do git): contas (só o hash da senha) e mensagens."""
import asyncio, email, email.policy, hashlib, hmac, json, os, random, re, secrets, smtplib, socket, ssl, struct
import threading, time, unicodedata
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr

DOMINIO = "host-mcjb.duckdns.org"
FIM = ".onemapasoficeal@" + DOMINIO  # final de todos os e-mails da Host
FORA_RE = re.compile(r"[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,200}\.[A-Za-z]{2,24}")
MAX_FORA_DIA = 30  # por conta: muito e-mail para fora põe o IP da VPS em lista de spam
ARQ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "correio.json")
MAX_MSGS = 5000  # guarda as mais novas
TRAVA = threading.Lock()


def _ler():
    try:
        return json.load(open(ARQ))
    except (OSError, ValueError):
        return {"contas": {}, "msgs": []}


def _gravar(d):
    with open(ARQ + ".tmp", "w") as f:
        json.dump(d, f, ensure_ascii=False)
    os.chmod(ARQ + ".tmp", 0o600)
    os.replace(ARQ + ".tmp", ARQ)


def _hash(s, sal):
    s = unicodedata.normalize("NFKC", s).strip()
    return hashlib.scrypt(s.encode(), salt=sal, n=2 ** 14, r=8, p=1).hex()


def endereco(nome):
    nome = nome.strip().lower()
    if nome.endswith(FIM):
        nome = nome[: -len(FIM)]
    if not re.fullmatch(r"[a-z0-9_-]{1,32}", nome):
        raise ValueError("nome do e-mail: só letras, números, _ e - (até 32)")
    return nome + FIM


def criar(nome, senha):  # o dono cria, ou troca a senha se já existe
    e = endereco(nome)
    if len(unicodedata.normalize("NFKC", senha).strip()) < 6:
        raise ValueError("senha com 6+ caracteres")
    sal = secrets.token_bytes(16)
    with TRAVA:
        d = _ler()
        d["contas"][e] = {"sal": sal.hex(), "hash": _hash(senha, sal), "criado": time.strftime("%Y-%m-%d")}
        _gravar(d)
    return e


def apagar_conta(nome):
    e = endereco(nome)
    with TRAVA:
        d = _ler()
        if not d["contas"].pop(e, None):
            raise ValueError("esse e-mail não existe")
        _gravar(d)
    return e


def contas():
    return sorted(_ler()["contas"])


def entrar(email, senha):
    try:
        e = endereco(email)
    except ValueError:
        return None
    c = _ler()["contas"].get(e)
    return e if c and hmac.compare_digest(_hash(senha, bytes.fromhex(c["sal"])), c["hash"]) else None


def caixa(e):
    msgs = _ler()["msgs"]
    return {"email": e, "entrada": [m for m in reversed(msgs) if e in m["para"] and e not in m.get("apagou", [])],
            "enviados": [m for m in reversed(msgs) if m["de"] == e and e not in m.get("apagou", [])]}


def _guardar(d, de, para, assunto, texto):
    m = {"id": secrets.token_hex(8), "de": de, "para": para, "assunto": assunto.strip()[:150] or "(sem assunto)",
         "texto": texto[:10000], "quando": time.strftime("%Y-%m-%d %H:%M"), "lida": []}
    d["msgs"] = (d["msgs"] + [m])[-MAX_MSGS:]
    return m


def enviar(e, para, assunto, texto):
    destinos = []
    for p in re.split(r"[,;\s]+", para.strip()):
        if p:
            destinos.append(p.lower() if "@" in p and not p.lower().endswith(FIM) else endereco(p))
    destinos = list(dict.fromkeys(destinos))
    if not destinos or len(destinos) > 20:
        raise ValueError("coloque de 1 a 20 destinatários")
    fora = [p for p in destinos if not p.endswith(FIM)]
    ruins = [p for p in fora if not FORA_RE.fullmatch(p)]
    if ruins:
        raise ValueError("e-mail inválido: " + ", ".join(ruins))
    with TRAVA:
        d = _ler()
        faltam = [p for p in destinos if p.endswith(FIM) and p not in d["contas"]]
        if faltam:
            raise ValueError("não existe: " + ", ".join(faltam))
        hoje = time.strftime("%Y-%m-%d")
        conta = d["contas"][e]
        n = conta.get("fora", {}).get(hoje, 0) + len(fora)
        if n > MAX_FORA_DIA:
            raise ValueError(f"limite de {MAX_FORA_DIA} e-mails para fora por dia")
        if fora:
            conta["fora"] = {hoje: n}
        m = _guardar(d, e, destinos, assunto, texto)
        _gravar(d)
    for p in fora:  # para fora: sai desta VPS, sem travar a página
        threading.Thread(target=_mandar_fora, args=(e, p, m["assunto"], m["texto"]), daemon=True).start()
    return m


# ---------- para fora: acha o servidor de e-mail do destino (MX) e entrega ----------
def _nome(b, i):  # nome no formato do DNS (com ponteiros)
    partes, pulou, fim = [], False, i
    while b[i]:
        if b[i] & 0xC0 == 0xC0:
            if not pulou:
                fim = i + 2
            i, pulou = struct.unpack(">H", b[i:i + 2])[0] & 0x3FFF, True
            continue
        partes.append(b[i + 1:i + 1 + b[i]].decode())
        i += 1 + b[i]
    return ".".join(partes), (fim if pulou else i + 1)


def mx_de(resposta):
    _, _, qd, an, _, _ = struct.unpack(">6H", resposta[:12])
    i = 12
    for _ in range(qd):
        i = _nome(resposta, i)[1] + 4
    r = []
    for _ in range(an):
        i = _nome(resposta, i)[1]
        tipo, _, _, tam = struct.unpack(">HHIH", resposta[i:i + 10])
        i += 10
        if tipo == 15:
            r.append((struct.unpack(">H", resposta[i:i + 2])[0], _nome(resposta, i + 2)[0]))
        i += tam
    return [h for _, h in sorted(r)]


def mx(dominio):
    q = struct.pack(">6H", random.randrange(65536), 0x0100, 1, 0, 0, 0)
    q += b"".join(bytes([len(p)]) + p.encode() for p in dominio.split(".")) + b"\0" + struct.pack(">HH", 15, 1)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(5)
        s.sendto(q, ("1.1.1.1", 53))
        return mx_de(s.recv(4096)) or [dominio]


class _SMTP4(smtplib.SMTP):  # só IPv4: o IPv6 da VPS não tem PTR e o Gmail recusa (550 5.7.1)
    def _get_socket(self, host, port, timeout):
        return socket.create_connection(socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)[0][4], timeout)


def _mandar_fora(de, para, assunto, texto):
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = de, para, assunto
    msg["Date"], msg["Message-ID"] = formatdate(localtime=True), make_msgid(domain=DOMINIO)
    msg.set_content(texto)
    erro = "sem servidor de e-mail"
    try:
        hosts = mx(para.split("@")[1])
    except OSError as x:
        hosts, erro = [], f"DNS: {x}"
    for h in hosts[:3]:
        try:
            with _SMTP4(h, 25, local_hostname=DOMINIO, timeout=30) as s:
                s.ehlo()
                if s.has_extn("starttls"):
                    s.starttls(context=ssl.create_default_context())
                    s.ehlo()
                s.send_message(msg)
                return
        except (OSError, smtplib.SMTPException) as x:
            erro = f"{h}: {x}"
    with TRAVA:  # não foi: avisa quem mandou
        d = _ler()
        _guardar(d, "sistema" + FIM, [de], "Não entregue: " + assunto,
                 f"A mensagem para {para} não foi entregue.\n\nMotivo: {erro}")
        _gravar(d)


# ---------- de fora: servidor SMTP só para receber (porta 25); não repassa para ninguém ----------
def receber(bruto, para):
    m = email.message_from_bytes(bruto, policy=email.policy.default)
    de = parseaddr(str(m.get("From", "")))[1][:200] or "desconhecido"
    corpo = m.get_body(preferencelist=("plain", "html"))
    texto = corpo.get_content() if corpo else ""
    if corpo and corpo.get_content_type() == "text/html":
        texto = re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(script|style).*?</\1>", "", texto))
    with TRAVA:
        d = _ler()
        _guardar(d, de, para, str(m.get("Subject", "")), texto.replace("\r\n", "\n").strip())
        _gravar(d)


async def _sessao(r, w):
    def diz(t):
        w.write((t + "\r\n").encode())
    de, para = None, []
    diz(f"220 {DOMINIO} ESMTP Host MCJB")
    try:
        while True:
            await w.drain()
            linha = await asyncio.wait_for(r.readline(), 120)
            if not linha:
                break
            cmd = linha.decode("latin-1").strip()
            up = cmd.upper()
            if up.startswith("EHLO"):
                diz(f"250-{DOMINIO}")
                diz("250 SIZE 2000000")
            elif up.startswith("HELO"):
                diz(f"250 {DOMINIO}")
            elif up.startswith("MAIL FROM:"):
                de, para = cmd[10:], []
                diz("250 OK")
            elif up.startswith("RCPT TO:"):
                a = parseaddr(cmd[8:].split()[0] if cmd[8:].strip() else "")[1].lower()
                if de is None:
                    diz("503 MAIL antes")
                elif a in _ler()["contas"] and len(para) < 20:
                    para.append(a)
                    diz("250 OK")
                else:
                    diz("550 Esse e-mail não existe aqui")
            elif up == "DATA":
                if not para:
                    diz("503 RCPT antes")
                    continue
                diz("354 Pode mandar; termine com .")
                await w.drain()
                partes, tam = [], 0
                while True:
                    l = await asyncio.wait_for(r.readline(), 120)
                    if not l or l in (b".\r\n", b".\n"):
                        break
                    tam += len(l)
                    if tam <= 2_000_000:
                        partes.append(l[1:] if l.startswith(b"..") else l)
                if tam > 2_000_000:
                    diz("552 Grande demais")
                else:
                    receber(b"".join(partes), para)
                    diz("250 Recebido")
                de, para = None, []
            elif up == "RSET":
                de, para = None, []
                diz("250 OK")
            elif up == "NOOP":
                diz("250 OK")
            elif up == "QUIT":
                diz("221 Tchau")
                break
            else:
                diz("502 Não sei")
        await w.drain()
    except (asyncio.TimeoutError, OSError, ValueError):
        pass
    finally:
        w.close()


def servidor_smtp(porta=25):
    async def rodar():
        srv = await asyncio.start_server(_sessao, None, porta)  # None = IPv4 e IPv6
        async with srv:
            await srv.serve_forever()
    try:
        asyncio.run(rodar())
    except OSError as x:
        print(f"[email] porta {porta} não abriu: {x}", flush=True)


def marcar(e, mid, apagar=False):
    with TRAVA:
        d = _ler()
        for m in d["msgs"]:
            if m["id"] == mid and (e in m["para"] or m["de"] == e):
                lista = m.setdefault("apagou" if apagar else "lida", [])
                if e not in lista:
                    lista.append(e)
                _gravar(d)
                return
    raise ValueError("mensagem não existe")


PAGINA = r'''<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>E-mail da Host MCJB</title>
<style>body{font-family:system-ui,sans-serif;background:#12141a;color:#e8e8ee;margin:0;padding:16px;max-width:820px;margin:auto}
input,button,textarea{font:inherit;padding:10px;border-radius:8px;border:1px solid #333;background:#1c1f27;color:inherit;box-sizing:border-box}
input,textarea{width:100%}button{background:#3b82f6;border:0;cursor:pointer}button.sec{background:#2a2d38}
.msg{background:#1c1f27;border-radius:10px;padding:12px;margin:8px 0;cursor:pointer}.nova{border-left:4px solid #3b82f6}
.msg pre{white-space:pre-wrap;word-break:break-word;font-family:inherit}small{color:#8a8fa3}label{display:block;margin:8px 0}
.aviso{background:#3a2a10;border-radius:8px;padding:10px;margin:10px 0}#aviso{white-space:pre-wrap}.bom{color:#6f6}.erro{color:#f77}</style></head><body>
<h1>E-mail da Host MCJB</h1>
<div class="aviso">⚠️ E-mail grátis da Host: e-mails que você manda para fora (Gmail, Outlook...) podem cair no <b>spam</b>.
Peça para a pessoa marcar "não é spam". Limite de 30 e-mails para fora por dia.</div>
<div id="login"><label>E-mail<input id="u" autocomplete="username" placeholder="nome.onemapasoficeal@host-mcjb.duckdns.org"></label>
<label>Senha<input id="p" type="password" autocomplete="current-password"></label><button id="entrar">Entrar</button></div>
<div id="aviso"></div>
<div id="app" hidden><p><b id="eu"></b></p>
<button id="b-entrada">Entrada</button> <button class="sec" id="b-enviados">Enviados</button>
<button class="sec" id="b-escrever">Escrever</button> <button class="sec" id="sair">Sair</button>
<div id="escrever" hidden><label>Para (qualquer e-mail; pode pôr vários, separados por vírgula)<input id="para"></label>
<label>Assunto<input id="assunto" maxlength="150"></label><label>Mensagem<textarea id="texto" rows="8" maxlength="10000"></textarea></label>
<button id="mandar">Mandar</button></div><div id="lista"></div></div>
<script>
const $ = (i) => document.getElementById(i);
let U = '', P = '', dados = null, aba = 'entrada';
function aviso(t, ruim) { $('aviso').textContent = t; $('aviso').className = ruim ? 'erro' : 'bom'; }
async function req(rota, corpo) {
  const r = await fetch('/email/api/' + rota, {method: 'POST', headers: {'X-Email': encodeURIComponent(U),
    'X-Senha': encodeURIComponent(P), 'Content-Type': 'application/json'}, body: JSON.stringify(corpo || {})});
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.erro || ('erro ' + r.status));
  return j;
}
function mostrar() {
  $('escrever').hidden = aba !== 'escrever';
  $('lista').hidden = aba === 'escrever';
  for (const a of ['entrada', 'enviados', 'escrever']) $('b-' + a).className = a === aba ? '' : 'sec';
  if (aba === 'escrever') return;
  const ms = dados[aba];
  $('lista').replaceChildren(...ms.map((m) => {
    const d = document.createElement('div'); d.className = 'msg' + (aba === 'entrada' && !m.lida.includes(dados.email) ? ' nova' : '');
    const t = document.createElement('b'); t.textContent = m.assunto;
    const s = document.createElement('small'); s.textContent = (aba === 'entrada' ? ' de ' + m.de : ' para ' + m.para.join(', ')) + ' · ' + m.quando;
    const c = document.createElement('div'); c.hidden = true;
    const pre = document.createElement('pre'); pre.textContent = m.texto;
    const r = document.createElement('button'); r.className = 'sec'; r.textContent = 'Responder';
    r.onclick = (ev) => { ev.stopPropagation(); $('para').value = m.de; $('assunto').value = 'Re: ' + m.assunto; aba = 'escrever'; mostrar(); };
    const x = document.createElement('button'); x.className = 'sec'; x.textContent = 'Apagar';
    x.onclick = async (ev) => { ev.stopPropagation(); await req('apagar', {id: m.id}).catch((e) => aviso(e.message, true)); carregar(); };
    c.append(pre, r, ' ', x);
    d.append(t, s, c);
    d.onclick = () => { c.hidden = !c.hidden; if (aba === 'entrada' && !m.lida.includes(dados.email)) req('lida', {id: m.id}).then(carregar); };
    return d;
  }));
  if (!ms.length) $('lista').textContent = 'Nada aqui.';
}
async function carregar() { dados = await req('caixa'); $('eu').textContent = dados.email; mostrar(); }
$('entrar').onclick = async () => {
  U = $('u').value.trim(); P = $('p').value;
  try { await carregar(); $('p').value = ''; $('login').hidden = true; $('app').hidden = false; aviso(''); }
  catch (e) { aviso(e.message, true); }
};
$('p').onkeydown = (e) => { if (e.key === 'Enter') $('entrar').click(); };
for (const a of ['entrada', 'enviados', 'escrever']) $('b-' + a).onclick = () => { aba = a; mostrar(); };
$('mandar').onclick = async () => {
  try {
    await req('enviar', {para: $('para').value, assunto: $('assunto').value, texto: $('texto').value});
    $('para').value = $('assunto').value = $('texto').value = ''; aviso('Mandado!'); aba = 'enviados'; carregar();
  } catch (e) { aviso(e.message, true); }
};
$('sair').onclick = () => location.reload();
setInterval(() => { if (dados) carregar().catch(() => {}); }, 30000);
</script></body></html>'''
