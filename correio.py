"""E-mail interno da Host MCJB: só entre contas da Host, não manda nem recebe de fora (Gmail, Outlook...).
Só o dono cria as contas (pela área Dono do ADM). Cada pessoa entra em /email/ com o e-mail e a senha dela.
Dados em correio.json (fora do git): contas (só o hash da senha) e mensagens."""
import hashlib, hmac, json, os, re, secrets, threading, time, unicodedata

FIM = ".onemapasoficeal@host.mcjb.com.net"  # final de todos os e-mails; mude só aqui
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


def enviar(e, para, assunto, texto):
    destinos = []
    for p in re.split(r"[,;\s]+", para.strip()):
        if p:
            destinos.append(endereco(p))
    destinos = list(dict.fromkeys(destinos))
    if not destinos or len(destinos) > 20:
        raise ValueError("coloque de 1 a 20 destinatários")
    with TRAVA:
        d = _ler()
        faltam = [p for p in destinos if p not in d["contas"]]
        if faltam:
            raise ValueError("não existe: " + ", ".join(faltam))
        m = {"id": secrets.token_hex(8), "de": e, "para": destinos, "assunto": assunto.strip()[:150] or "(sem assunto)",
             "texto": texto[:10000], "quando": time.strftime("%Y-%m-%d %H:%M"), "lida": []}
        d["msgs"] = (d["msgs"] + [m])[-MAX_MSGS:]
        _gravar(d)
    return m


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
<div class="aviso">⚠️ Este e-mail <b>só funciona dentro da Host</b>: manda e recebe só de outros e-mails da Host.
Não use ele para se cadastrar em jogos, redes sociais ou outros sites.</div>
<div id="login"><label>E-mail<input id="u" autocomplete="username" placeholder="nome.onemapasoficeal@host.mcjb.com.net"></label>
<label>Senha<input id="p" type="password" autocomplete="current-password"></label><button id="entrar">Entrar</button></div>
<div id="aviso"></div>
<div id="app" hidden><p><b id="eu"></b></p>
<button id="b-entrada">Entrada</button> <button class="sec" id="b-enviados">Enviados</button>
<button class="sec" id="b-escrever">Escrever</button> <button class="sec" id="sair">Sair</button>
<div id="escrever" hidden><label>Para (pode pôr vários, separados por vírgula)<input id="para"></label>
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
