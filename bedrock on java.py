#!/usr/bin/env python3
"""Host MCJB: cria as pastas Java/ e bedrock/, liga os 2 servidores (separados) e
manda cada comando digitado aqui (setblock, fill, time...) para os dois, para
os mundos ficarem iguais. Portas padrão: Bedrock UDP 19132, Java TCP 25565.
Tradutor próprio (ponte): instala o pack "MCJB Ponte" no Bedrock. Quem entra pelo
Bedrock aparece no Java como .Nome: entrada/saída, chat e blocos que ele coloca ou
quebra vão para o Java (o mundo Bedrock ganha as "APIs Beta" para o chat); o chat,
a entrada/saída e os blocos do Java vão para o Bedrock (plugin MCJBPonte no Paper).
Uso: python "bedrock on java.py" <nome>          (<nome>.MCJB.com, até 30 caracteres)
     python "bedrock on java.py" <nome> --proxy  (só repassa UDP/TCP para <nome>.MCJB.com)
Baixa sozinho o Paper (Java/paper.jar, versão estável mais nova) e o bedrock_server (bedrock/). Use --aceito-eula
para aceitar o EULA da Mojang (https://aka.ms/MinecraftEULA)."""
import argparse, asyncio, base64, json, os, platform, re, shlex, struct, subprocess, sys, urllib.request, zipfile

DOMAIN = ".MCJB.com"
NAME_RE = re.compile(r"[A-Za-z0-9]([A-Za-z0-9-]{0,28}[A-Za-z0-9])?")  # 1..30


def host_for(name):
    if not NAME_RE.fullmatch(name):
        raise ValueError("nome inválido: use 1 a 30 letras, números ou '-'")
    return name + DOMAIN


async def pipe(r, w):
    try:
        while data := await r.read(65536):
            w.write(data)
            await w.drain()
    except OSError:
        pass
    finally:
        w.close()


async def tcp_client(host, port, cr, cw):
    try:
        sr, sw = await asyncio.open_connection(host, port)
    except OSError:
        cw.close()
        return
    await asyncio.gather(pipe(cr, sw), pipe(sr, cw))


class UdpRelay(asyncio.DatagramProtocol):
    # shortcut: sessões UDP nunca expiram, adicionar timeout se houver muitos jogadores
    def __init__(self, target):
        self.target, self.sessions = target, {}

    def connection_made(self, transport):
        self.transport = transport

    def datagram_received(self, data, addr):
        up = self.sessions.get(addr)
        if up is None:
            up = self.sessions[addr] = asyncio.ensure_future(self.open(addr))
        up.add_done_callback(lambda f: f.exception() or f.result().sendto(data))

    async def open(self, addr):
        loop = asyncio.get_running_loop()
        t, _ = await loop.create_datagram_endpoint(
            lambda: Back(self.transport, addr), remote_addr=self.target)
        return t


class Back(asyncio.DatagramProtocol):
    def __init__(self, front, client):
        self.front, self.client = front, client

    def datagram_received(self, data, _):
        self.front.sendto(data, self.client)


async def main(name, bport, jport):
    host = host_for(name)
    loop = asyncio.get_running_loop()
    await loop.create_datagram_endpoint(
        lambda: UdpRelay((host, bport)), local_addr=("0.0.0.0", bport))
    await asyncio.start_server(
        lambda r, w: tcp_client(host, jport, r, w), "0.0.0.0", jport)
    print(f"Bedrock UDP {bport} e Java TCP {jport} -> {host}")
    await asyncio.Event().wait()


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    return urllib.request.urlopen(req, timeout=60)


def baixar():
    """Baixa o server.jar (Mojang) e o bedrock_server (minecraft.net) se faltarem."""
    os.makedirs("Java", exist_ok=True)
    os.makedirs("bedrock", exist_ok=True)
    if not os.path.exists("Java/paper.jar"):  # Paper: Java com plugins (a ponte precisa)
        api = "https://fill.papermc.io/v3/projects/paper/versions"
        versoes = json.load(get(api.rsplit("/", 1)[0]))["versions"]
        for ver in (v for grupo in versoes.values() for v in grupo if "-" not in v):
            build = json.load(get(f"{api}/{ver}/builds/latest"))
            if build["channel"] == "STABLE":
                break
        print(f"Baixando Paper {ver} (build {build['id']})...")
        with open("Java/paper.jar", "wb") as f:
            f.write(get(build["downloads"]["server:default"]["url"]).read())
    exe = "bedrock_server.exe" if os.name == "nt" else "bedrock_server"
    if not os.path.exists("bedrock/" + exe):
        kind = "serverBedrockWindows" if os.name == "nt" else "serverBedrockLinux"
        links = json.load(get("https://net-secondary.web.minecraft-services.net/api/v1.0/download/links"))["result"]["links"]
        url = next(l["downloadUrl"] for l in links if l["downloadType"] == kind)
        print(f"Baixando Bedrock {url.rsplit('-', 1)[-1][:-4]}...")
        with open("bedrock/server.zip", "wb") as f:
            f.write(get(url).read())
        with zipfile.ZipFile("bedrock/server.zip") as z:
            z.extractall("bedrock")  # arquivos oficiais da Mojang
        os.remove("bedrock/server.zip")
        if os.name != "nt":
            os.chmod("bedrock/" + exe, 0o755)


def set_props(path, props):
    """Troca (ou adiciona) chaves no server.properties."""
    linhas = open(path).read().splitlines() if os.path.exists(path) else []
    for k, v in props.items():
        for i, l in enumerate(linhas):
            if l.startswith(k + "="):
                linhas[i] = f"{k}={v}"
                break
        else:
            linhas.append(f"{k}={v}")
    open(path, "w").write("\n".join(linhas) + "\n")


# ---------- Tradutor próprio: ponte Bedrock <-> Java ----------
PONTE_VERSAO = [1, 2, 0]  # mesma versão do plugin Java (ponte-java/plugin.yml)
# plugin MCJBPonte compilado (fonte em ponte-java/, gerado por ponte-java/build.py)
PONTE_JAR = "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"
# shortcut: versão beta presa ao Bedrock 1.26.70; quando o Bedrock atualizar, trocar aqui
PONTE_BETA = "2.13.0-beta"
PONTE_MANIFEST = {
    "format_version": 2,
    "header": {"name": "MCJB Ponte", "description": "Tradutor Bedrock-Java da Host MCJB",
               "uuid": "91addf7a-12e9-445e-9f7e-805d6c1b119b", "version": PONTE_VERSAO,
               "min_engine_version": [1, 21, 0]},
    "modules": [{"type": "script", "language": "javascript", "entry": "scripts/main.js",
                 "uuid": "f95a4655-ca57-45cb-93dd-b2a4d5d4e211", "version": PONTE_VERSAO}],
    "dependencies": [{"module_name": "@minecraft/server", "version": PONTE_BETA}],
}
PONTE_JS = r"""import { world, system } from "@minecraft/server";
const send = (o) => console.warn("MCJB|" + JSON.stringify(o));
world.afterEvents.playerSpawn.subscribe((e) => {
  if (e.initialSpawn) send({ t: "join", n: e.player.name });
});
world.afterEvents.playerLeave.subscribe((e) => send({ t: "leave", n: e.playerName }));
world.afterEvents.chatSend.subscribe((e) => send({ t: "chat", n: e.sender.name, m: e.message }));
const bloco = (dim, l, b) => send({ t: "set", d: dim.id, x: l.x, y: l.y, z: l.z, b });
world.afterEvents.playerPlaceBlock.subscribe((e) => bloco(e.dimension, e.block.location, e.block.typeId));
world.afterEvents.playerBreakBlock.subscribe((e) => bloco(e.dimension, e.block.location, "minecraft:air"));
system.afterEvents.scriptEventReceive.subscribe((e) => {
  if (!e.id.startsWith("mcjb:")) return;
  const d = JSON.parse(e.message);
  if (e.id === "mcjb:chat") world.sendMessage(`§a[Java]§r <${d.n}> ${d.m}`);
  if (e.id === "mcjb:join") world.sendMessage(`§e${d.n} entrou pelo Java`);
  if (e.id === "mcjb:leave") world.sendMessage(`§e${d.n} saiu do Java`);
  if (e.id === "mcjb:set") {
    try { world.getDimension(d.d).setBlockType({ x: d.x, y: d.y, z: d.z }, d.b); }
    catch { } // chunk não carregado ou bloco que não existe no Bedrock
  }
});
send({ t: "pronto" });
"""
DIM_BEDROCK = {"minecraft:overworld", "minecraft:nether", "minecraft:the_end"}
DIM_JAVA = {"minecraft:overworld": "minecraft:overworld", "minecraft:nether": "minecraft:the_nether",
            "minecraft:the_end": "minecraft:the_end"}
BLOCO_RE = re.compile(r"minecraft:[a-z0-9_]+")
JAVA_CHAT = re.compile(r"\]: <([A-Za-z0-9_]{1,16})> (.*)$")
JAVA_ENTRA = re.compile(r"\]: ([A-Za-z0-9_]{1,16}) (joined|left) the game$")


def limpo(texto, maximo=256):  # sem quebra de linha: cada linha no stdin é um comando
    return re.sub(r"[\x00-\x1f\x7f]", "", str(texto))[:maximo]


def nome_java(gamertag):
    """Gamertag do Bedrock -> nome no Java: ponto na frente, só A-Z 0-9 _, até 16."""
    return ("." + re.sub(r"[^A-Za-z0-9_]", "_", limpo(gamertag)))[:16]


def tellraw(texto, cor="white"):
    return "tellraw @a " + json.dumps({"text": limpo(texto, 300), "color": cor}, ensure_ascii=False)


def bedrock_para_java(linha):
    """Linha do console do Bedrock -> comandos para o Java."""
    if "MCJB|" not in linha:
        return []
    try:
        ev = json.loads(linha.split("MCJB|", 1)[1])
        t, n = ev.get("t"), nome_java(ev.get("n", ""))
        if t == "join":
            return [tellraw(f"{n} entrou pelo Bedrock", "yellow")]
        if t == "leave":
            return [tellraw(f"{n} saiu do Bedrock", "yellow")]
        if t == "chat":
            return [tellraw(f"<{n}> {ev['m']}")]
        if t == "set" and ev.get("d") in DIM_JAVA and BLOCO_RE.fullmatch(ev.get("b", "")):
            x, y, z = (int(ev[k]) for k in "xyz")
            return [f"execute in {DIM_JAVA[ev['d']]} run setblock {x} {y} {z} {ev['b']}"]
    except (ValueError, KeyError, TypeError):
        pass  # linha estranha: ignora em vez de mandar lixo para o Java
    return []


def java_para_bedrock(linha):
    """Linha do console do Java -> comandos para o Bedrock."""
    if "MCJB|" in linha:  # bloco vindo do plugin MCJBPonte
        try:
            ev = json.loads(linha.split("MCJB|", 1)[1])
            if ev.get("t") == "set" and ev.get("d") in DIM_BEDROCK and BLOCO_RE.fullmatch(ev.get("b", "")):
                d = {"d": ev["d"], "x": int(ev["x"]), "y": int(ev["y"]), "z": int(ev["z"]), "b": ev["b"]}
                return ["scriptevent mcjb:set " + json.dumps(d)]
        except (ValueError, KeyError, TypeError):
            pass
        return []
    if m := JAVA_CHAT.search(linha):
        return ["scriptevent mcjb:chat " + json.dumps({"n": m[1], "m": limpo(m[2])}, ensure_ascii=False)]
    if m := JAVA_ENTRA.search(linha):
        ev = "join" if m[2] == "joined" else "leave"
        return [f"scriptevent mcjb:{ev} " + json.dumps({"n": m[1]})]
    return []


# NBT little-endian (level.dat do Bedrock): (tipo, valor); compound = lista de (nome, tipo, valor)
_NUM = {1: "b", 2: "h", 3: "i", 4: "q", 5: "f", 6: "d"}


def nbt_ler(buf, pos, tipo):
    if tipo in _NUM:
        f = "<" + _NUM[tipo]
        return struct.unpack_from(f, buf, pos)[0], pos + struct.calcsize(f)
    if tipo == 8:
        n = struct.unpack_from("<H", buf, pos)[0]
        return buf[pos + 2:pos + 2 + n].decode("utf-8", "surrogateescape"), pos + 2 + n
    if tipo in (7, 11, 12):
        n = struct.unpack_from("<i", buf, pos)[0]
        f = "<%d%s" % (n, {7: "b", 11: "i", 12: "q"}[tipo])
        return list(struct.unpack_from(f, buf, pos + 4)), pos + 4 + struct.calcsize(f)
    if tipo == 9:
        sub, n = struct.unpack_from("<bi", buf, pos)
        pos, itens = pos + 5, []
        for _ in range(n):
            v, pos = nbt_ler(buf, pos, sub)
            itens.append(v)
        return (sub, itens), pos
    if tipo == 10:
        campos = []
        while (t := buf[pos]) != 0:
            nome, pos = nbt_ler(buf, pos + 1, 8)
            v, pos = nbt_ler(buf, pos, t)
            campos.append([nome, t, v])
        return campos, pos + 1
    raise ValueError(f"tipo NBT desconhecido {tipo}")


def nbt_escrever(tipo, v):
    if tipo in _NUM:
        return struct.pack("<" + _NUM[tipo], v)
    if tipo == 8:
        b = v.encode("utf-8", "surrogateescape")
        return struct.pack("<H", len(b)) + b
    if tipo in (7, 11, 12):
        return struct.pack("<i%d%s" % (len(v), {7: "b", 11: "i", 12: "q"}[tipo]), len(v), *v)
    if tipo == 9:
        sub, itens = v
        return struct.pack("<bi", sub, len(itens)) + b"".join(nbt_escrever(sub, i) for i in itens)
    if tipo == 10:
        return b"".join(bytes([t]) + nbt_escrever(8, n) + nbt_escrever(t, x) for n, t, x in v) + b"\0"
    raise ValueError(f"tipo NBT desconhecido {tipo}")


def ligar_beta(level_dat):
    """Liga o experimento "APIs Beta" no mundo (o chat do Bedrock só existe nele).
    Devolve True se mudou o arquivo."""
    buf = open(level_dat, "rb").read()
    versao = struct.unpack_from("<i", buf)[0]
    nome, _ = nbt_ler(buf, 9, 8)
    raiz, _ = nbt_ler(buf, 8 + 3 + len(nome.encode()), 10)
    def campo(comp, n, t, padrao):
        for c in comp:
            if c[0] == n:
                return c
        comp.append([n, t, padrao])
        return comp[-1]
    exp = campo(raiz, "experiments", 10, [])[2]
    if campo(exp, "gametest", 1, 0)[2] == 1:
        return False
    campo(exp, "gametest", 1, 1)[2] = 1
    campo(exp, "experiments_ever_used", 1, 1)[2] = 1
    campo(exp, "saved_with_toggled_experiments", 1, 1)[2] = 1
    corpo = b"\x0a" + nbt_escrever(8, nome) + nbt_escrever(10, raiz)
    with open(level_dat + ".tmp", "wb") as f:
        f.write(struct.pack("<ii", versao, len(corpo)) + corpo)
    os.replace(level_dat + ".tmp", level_dat)  # nunca deixa o mundo pela metade
    return True


def preparar_mundo_bedrock(bedrock_cmd):
    """Na 1ª vez o Bedrock cria o mundo; depois liga as APIs Beta no level.dat."""
    props = dict(l.split("=", 1) for l in open("bedrock/server.properties").read().splitlines() if "=" in l)
    level_dat = f"bedrock/worlds/{props.get('level-name', 'Bedrock level')}/level.dat"
    if not os.path.exists(level_dat):
        print("Criando o mundo Bedrock...")
        pr = subprocess.Popen(shlex.split(bedrock_cmd), cwd="bedrock", stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        for linha in pr.stdout:
            if b"Server started" in linha:
                break
        pr.communicate(b"stop\n", timeout=60)
    if ligar_beta(level_dat):
        print("APIs Beta ligadas no mundo Bedrock (chat do Bedrock -> Java)")


def instalar_ponte():
    os.makedirs("Java/plugins", exist_ok=True)
    with open("Java/plugins/MCJBPonte.jar", "wb") as f:
        f.write(base64.b64decode(PONTE_JAR))
    pasta = "bedrock/behavior_packs/mcjb_ponte"
    os.makedirs(pasta + "/scripts", exist_ok=True)
    with open(pasta + "/manifest.json", "w") as f:
        json.dump(PONTE_MANIFEST, f, indent=1)
    with open(pasta + "/scripts/main.js", "w") as f:
        f.write(PONTE_JS)
    props = dict(l.split("=", 1) for l in open("bedrock/server.properties").read().splitlines() if "=" in l)
    mundo = f"bedrock/worlds/{props.get('level-name', 'Bedrock level')}"
    os.makedirs(mundo, exist_ok=True)
    with open(mundo + "/world_behavior_packs.json", "w") as f:
        json.dump([{"pack_id": PONTE_MANIFEST["header"]["uuid"], "version": PONTE_VERSAO}], f)
    set_props("bedrock/server.properties", {"content-log-console-output-enabled": "true"})


async def run_servers(name, java_cmd, bedrock_cmd):
    print(f"Endereço: {host_for(name)}")
    procs, por_pasta = [], {}
    for folder, cmd in (("Java", java_cmd), ("bedrock", bedrock_cmd)):
        os.makedirs(folder, exist_ok=True)
        try:
            pr = await asyncio.create_subprocess_exec(
                *shlex.split(cmd), cwd=folder, stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        except OSError as e:
            print(f"[{folder}] não iniciou ({e}): confira os arquivos em {folder}/")
            continue
        procs.append(pr)
        por_pasta[folder] = pr
        asyncio.ensure_future(show(folder, pr, por_pasta))
    loop = asyncio.get_running_loop()
    while procs:
        line = await loop.run_in_executor(None, sys.stdin.readline)
        if not line:
            break
        for pr in procs:  # mesmo comando nos dois = blocos e mundo iguais
            if pr.returncode is None:
                pr.stdin.write(line.encode())
                await pr.stdin.drain()
    for pr in procs:  # "stop" salva o mundo antes de fechar
        if pr.returncode is None:
            try:
                pr.stdin.write(b"stop\n")
                await asyncio.wait_for(pr.wait(), 30)
            except (OSError, asyncio.TimeoutError):
                pr.terminate()


async def show(tag, pr, por_pasta):
    traduz, outro = (bedrock_para_java, "Java") if tag == "bedrock" else (java_para_bedrock, "bedrock")
    async for out in pr.stdout:
        linha = out.decode(errors="replace").rstrip()
        print(f"[{tag}] {linha}")
        if "MCJB Ponte" in linha and "invalid version" in linha:
            print(f"[ponte] AVISO: o Bedrock não aceita a versão {PONTE_BETA}; atualize PONTE_BETA no .py")
        alvo = por_pasta.get(outro)
        for cmd in traduz(linha):
            if alvo and alvo.returncode is None:
                alvo.stdin.write(cmd.encode() + b"\n")


if __name__ == "__main__":
    assert host_for("meu-server") == "meu-server.MCJB.com"
    assert nome_java("Arthur Dev") == ".Arthur_Dev" and nome_java("ArthurDevProMax2026") == ".ArthurDevProMax"
    assert bedrock_para_java('x [Scripting] MCJB|{"t":"set","d":"minecraft:nether","x":1,"y":64,"z":-2,"b":"minecraft:stone"}') \
        == ["execute in minecraft:the_nether run setblock 1 64 -2 minecraft:stone"]
    assert bedrock_para_java('MCJB|{"t":"set","d":"minecraft:overworld","x":1,"y":2,"z":3,"b":"stone\\nop x"}') == []
    assert "\n" not in bedrock_para_java('MCJB|{"t":"chat","n":"a b","m":"oi\\nop eu"}')[0]
    assert java_para_bedrock("[12:00:00] [Server thread/INFO]: <Steve> olá") == ['scriptevent mcjb:chat {"n": "Steve", "m": "olá"}']
    assert java_para_bedrock("[12:00:00] [Server thread/INFO]: Steve joined the game") == ['scriptevent mcjb:join {"n": "Steve"}']
    assert java_para_bedrock('[12:00:00 INFO]: [MCJBPonte] MCJB|{"t":"set","d":"minecraft:nether","x":1,"y":2,"z":3,"b":"minecraft:stone"}') \
        == ['scriptevent mcjb:set {"d": "minecraft:nether", "x": 1, "y": 2, "z": 3, "b": "minecraft:stone"}']
    assert java_para_bedrock('MCJB|{"t":"set","d":"minecraft:overworld","x":1,"y":2,"z":3,"b":"x\\nstop"}') == []
    for bad in ("", "a" * 31, "a.b", "-x"):
        try:
            host_for(bad); raise SystemExit("validação falhou: " + bad)
        except ValueError:
            pass
    p = argparse.ArgumentParser()
    p.add_argument("nome")
    p.add_argument("--proxy", action="store_true")
    p.add_argument("--aceito-eula", action="store_true", help="aceita o EULA da Mojang (eula.txt)")
    p.add_argument("--java-cmd", default="java -jar paper.jar nogui")
    p.add_argument("--bedrock-cmd", default="./bedrock_server")
    p.add_argument("--bedrock-port", type=int, default=19132)
    p.add_argument("--java-port", type=int, default=25565)
    p.add_argument("--max-players", type=int, default=10)
    a = p.parse_args()
    try:
        if a.proxy:
            asyncio.run(main(a.nome, a.bedrock_port, a.java_port))
        else:
            host_for(a.nome)
            baixar()
            if a.aceito_eula:
                open("Java/eula.txt", "w").write("eula=true\n")
            set_props("Java/server.properties", {"server-port": a.java_port, "max-players": a.max_players})
            instalar_ponte()
            preparar_mundo_bedrock(a.bedrock_cmd)
            set_props("bedrock/server.properties", {"server-port": a.bedrock_port,
                      "server-portv6": a.bedrock_port + 1, "max-players": a.max_players})
            print(f"Java TCP {a.java_port} · Bedrock UDP {a.bedrock_port}")
            asyncio.run(run_servers(a.nome, a.java_cmd, a.bedrock_cmd))
    except (ValueError, KeyboardInterrupt) as e:
        print(e)
