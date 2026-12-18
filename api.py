#!/usr/bin/env python3
"""API da Host MCJB. Roda na VPS na mesma pasta do "bedrock on java.py".

GET /api/servers
    Lista os servidores: nome, endereço, portas e se está online.
GET /api/creat-server?name=X&maxplayerset=N&parceria=0|1&e-mail=E&user-dc=U
    Cria servidores/<name>/, copia o "bedrock on java.py" para lá e liga
    (a cópia cria as pastas Java/ e bedrock/ dentro dela).
    parceria=1: paga. Se o servidor passar de 2 GB, recebe UM e-mail de cobrança
    "Ultrapassagem de servidor", R$ 20/mês, e fica com o limite maior.
    parceria=0: nada é cobrado.
GET /api/parar-server?name=X&token=T   /   GET /api/ligar-server?name=X&token=T
    Para (pagamento atrasado) ou liga de novo. Parado continua parado se a API reiniciar.
GET /api/delete-server?name=X&token=T
    Desliga o servidor (salvando o mundo), guarda um backup em backups/<name>-<data>.tar.gz
    e apaga a pasta, a senha do painel e a entrada. Sempre exige MCJB_TOKEN.

Variáveis de ambiente:
    MCJB_PORT=8080          porta da API
    MCJB_TOKEN=...          (opcional) exige &token=... para criar servidor
    MCJB_MAX_SERVERS=20     máximo de servidores na VPS
    MCJB_ACEITO_EULA=1      aceita o EULA da Mojang (https://aka.ms/MinecraftEULA)
    SMTP_HOST, SMTP_PORT=587, SMTP_USER, SMTP_PASS, SMTP_FROM   envio de e-mail
Uso: python3 api.py
"""
import hmac, importlib.util, json, os, re, shutil, smtplib, socket, subprocess, sys, tarfile, threading, time
from datetime import date, datetime
from email.message import EmailMessage
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

BASE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(BASE, "bedrock on java.py")
PASTA = os.path.join(BASE, "servidores")
DB = os.path.join(BASE, "servidores.json")
LIMITE = 2 * 1024 ** 3  # 2 GB
MENSAL = 20  # R$ por mês depois de ultrapassar
MAX_INT = 2 ** 31 - 1  # maior max-players que o server.properties aceita
EMAIL_RE = re.compile(r"[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}")
DISCORD = "https://discord.com/invite/hyJArcw3uK"

_spec = importlib.util.spec_from_file_location("boj", SCRIPT)
boj = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(boj)  # reusa a validação do nome (até 30 caracteres)

lock = threading.Lock()
procs = {}


def carregar():
    try:
        with open(DB) as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def salvar():
    tmp = DB + ".tmp"
    with open(tmp, "w") as f:
        json.dump(db, f, ensure_ascii=False, indent=1)
    os.replace(tmp, DB)  # nunca deixa o arquivo pela metade


db = {}


def iniciar(s):
    pasta = os.path.join(PASTA, s["name"])
    os.makedirs(pasta, exist_ok=True)
    copia = os.path.join(pasta, os.path.basename(SCRIPT))
    if not os.path.exists(copia):  # cada servidor roda a sua própria cópia
        shutil.copy2(SCRIPT, copia)
    cmd = [sys.executable, copia, s["name"], "--java-port", str(s["java_port"]),
           "--bedrock-port", str(s["bedrock_port"]), "--max-players", str(s["max_players"])]
    if os.environ.get("MCJB_ACEITO_EULA") == "1":
        cmd.append("--aceito-eula")
    log = open(os.path.join(pasta, "log.txt"), "ab")
    procs[s["name"]] = subprocess.Popen(cmd, cwd=pasta, stdin=subprocess.PIPE,
                                        stdout=log, stderr=subprocess.STDOUT)


def online(s):
    p = procs.get(s["name"])
    if not p or p.poll() is not None:
        return False
    try:
        socket.create_connection(("127.0.0.1", s["java_port"]), 0.5).close()
        return True
    except OSError:
        return False


def publico(s):  # e-mail, Discord e cobrança não saem na lista pública
    return {"name": s["name"], "endereco": boj.host_for(s["name"]), "max_players": s["max_players"],
            "java_port": s["java_port"], "bedrock_port": s["bedrock_port"]}


def listar():
    with lock:
        lista = list(db.values())
    return {"total": len(lista), "servidores": [dict(publico(s), online=online(s), parado=bool(s.get("parado")))
                                                 for s in lista]}


def criar(q):
    name = q.get("name", "")
    try:
        boj.host_for(name)
    except ValueError as e:
        return 400, {"erro": str(e)}
    try:
        maxp = min(int(q.get("maxplayerset", "")), MAX_INT)
        if maxp < 1:
            raise ValueError
    except ValueError:
        return 400, {"erro": "maxplayerset deve ser um número a partir de 1"}
    if q.get("parceria") not in ("0", "1"):
        return 400, {"erro": "parceria deve ser 1 (pagar) ou 0 (nada)"}
    email = q.get("e-mail", "")
    if len(email) > 100 or not EMAIL_RE.fullmatch(email):
        return 400, {"erro": "e-mail inválido"}
    dc = q.get("user-dc", "").strip()
    if not 1 <= len(dc) <= 40 or "\n" in dc:
        return 400, {"erro": "user-dc deve ter de 1 a 40 caracteres"}
    with lock:
        if name.lower() in (n.lower() for n in db):
            return 409, {"erro": "já existe um servidor com esse nome"}
        if len(db) >= int(os.environ.get("MCJB_MAX_SERVERS", "20")):
            return 403, {"erro": "a VPS chegou no limite de servidores"}
        usadas = {s["java_port"] for s in db.values()}
        i = 0
        while 25565 + i in usadas:
            i += 1
        s = {"name": name, "max_players": maxp, "parceria": q["parceria"] == "1", "email": email,
             "user_dc": dc, "java_port": 25565 + i, "bedrock_port": 19132 + 2 * i,
             "criado": date.today().isoformat(), "excedeu": False, "cobranca": None}
        db[name] = s
        salvar()
        iniciar(s)
    return 201, publico(s)


def achar(nome):
    return next((v for n, v in db.items() if n.lower() == nome.lower()), None)


def parar(q, ligar):
    with lock:
        s = achar(q.get("name", ""))
        if not s:
            return 404, {"erro": "servidor não existe"}
        s["parado"] = not ligar
        salvar()
        p = procs.get(s["name"])
        vivo = p is not None and p.poll() is None
        if ligar and not vivo:
            iniciar(s)
        elif not ligar and vivo:
            p.terminate()  # SIGTERM: o .py manda "stop" e salva o mundo
    return 200, {"name": s["name"], "parado": s["parado"]}


def apagar(q):
    with lock:
        s = next((v for n, v in db.items() if n.lower() == q.get("name", "").lower()), None)
        if not s:
            return 404, {"erro": "servidor não existe"}
        name = s["name"]
        p = procs.pop(name, None)
        if p and p.poll() is None:
            p.terminate()  # SIGTERM: o .py manda "stop" e salva o mundo
            try:
                p.wait(120)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
        pasta = os.path.join(PASTA, name)
        os.makedirs(os.path.join(BASE, "backups"), exist_ok=True)
        backup = os.path.join(BASE, "backups", f"{name}-{datetime.now():%Y-%m-%d-%H%M%S}.tar.gz")
        try:
            with tarfile.open(backup, "w:gz") as t:
                if os.path.isdir(pasta):
                    t.add(pasta, arcname=name)
                t.addfile(*_json_tar("servidor.json", s))
        except OSError as e:  # sem backup não apaga nada
            iniciar(s)
            return 500, {"erro": f"backup falhou, nada foi apagado: {e}"}
        shutil.rmtree(pasta, ignore_errors=True)
        senha = os.path.join(BASE, "senhas", name + ".json")
        if os.path.exists(senha):
            os.remove(senha)
        del db[name]
        salvar()
    return 200, {"apagado": name, "backup": backup}


def _json_tar(nome, obj):
    import io
    data = json.dumps(obj, ensure_ascii=False, indent=1).encode()
    info = tarfile.TarInfo(nome)
    info.size = len(data)
    info.mtime = time.time()
    return info, io.BytesIO(data)


def tamanho(pasta):
    total = 0
    for raiz, _, arquivos in os.walk(pasta):
        for a in arquivos:
            try:
                total += os.lstat(os.path.join(raiz, a)).st_size
            except OSError:
                pass  # arquivo apagado no meio da contagem
    return total


def enviar_email(s):
    host = os.environ.get("SMTP_HOST")
    if not host:
        raise RuntimeError("SMTP_HOST não configurado")
    m = EmailMessage()
    m["Subject"] = "Host MCJB: ultrapassagem de servidor"
    m["From"] = os.environ.get("SMTP_FROM") or os.environ["SMTP_USER"]
    m["To"] = s["email"]
    m.set_content(f"""Olá, {s['user_dc']}!

O seu servidor {boj.host_for(s['name'])} passou do limite de 2 GB.

Cobrança: Ultrapassagem de servidor
Valor: R$ {MENSAL},00 por mês

O servidor continua com o novo limite enquanto o pagamento estiver em dia.
Para pagar, fale com a equipe no Discord: {DISCORD}

Host MCJB | sempre on""")
    with smtplib.SMTP(host, int(os.environ.get("SMTP_PORT", "587")), timeout=30) as c:
        c.starttls()
        c.login(os.environ["SMTP_USER"], os.environ["SMTP_PASS"])
        c.send_message(m)


def checar_limites():
    with lock:
        lista = [s for s in db.values() if s["parceria"] and not s["excedeu"]]
    for s in lista:
        if tamanho(os.path.join(PASTA, s["name"])) <= LIMITE:
            continue
        try:
            enviar_email(s)
        except Exception as e:  # sem marcar: tenta de novo na próxima volta
            print(f"[cobrança] e-mail para {s['name']} falhou: {e}", flush=True)
            continue
        with lock:  # passa uma vez só: o limite maior fica com ele
            s["excedeu"] = True
            s["cobranca"] = {"descricao": "Ultrapassagem de servidor", "valor_mensal": MENSAL,
                             "desde": date.today().isoformat()}
            salvar()


def vigiar():
    while True:
        checar_limites()
        time.sleep(600)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        token = os.environ.get("MCJB_TOKEN")
        if u.path == "/api/servers":
            code, body = 200, listar()
        elif u.path == "/api/creat-server":
            if token and not hmac.compare_digest(q.get("token", ""), token):
                code, body = 401, {"erro": "token inválido"}
            else:
                code, body = criar(q)
        elif u.path in ("/api/parar-server", "/api/ligar-server"):
            if not token or not hmac.compare_digest(q.get("token", ""), token):
                code, body = 401, {"erro": "token inválido"}
            else:
                code, body = parar(q, u.path == "/api/ligar-server")
        elif u.path == "/api/delete-server":
            if not token or not hmac.compare_digest(q.get("token", ""), token):
                code, body = 401, {"erro": "token inválido (apagar sempre exige MCJB_TOKEN)"}
            else:
                code, body = apagar(q)
        else:
            code, body = 404, {"erro": "rota não existe"}
        data = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_POST = do_GET


def main():
    global db
    os.makedirs(PASTA, exist_ok=True)
    db = carregar()
    for s in db.values():
        if not s.get("parado"):
            iniciar(s)
    threading.Thread(target=vigiar, daemon=True).start()
    porta = int(os.environ.get("MCJB_PORT", "8080"))
    print(f"API Host MCJB em http://0.0.0.0:{porta}/api/servers", flush=True)
    try:
        ThreadingHTTPServer(("0.0.0.0", porta), Handler).serve_forever()
    finally:
        for p in procs.values():  # SIGTERM: o .py manda "stop" e salva os mundos
            p.terminate()


if __name__ == "__main__":
    main()
