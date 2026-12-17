#!/usr/bin/env python3
"""Host MCJB: cria as pastas Java/ e bedrock/, liga os 2 servidores (separados) e
manda cada comando digitado aqui (setblock, fill, time...) para os dois, para
os mundos ficarem iguais. Portas padrão: Bedrock UDP 19132, Java TCP 25565.
Tradutor próprio (ponte): instala o pack "MCJB Ponte" no Bedrock. Quem entra pelo
Bedrock aparece no Java como .Nome: entrada/saída, chat e blocos que ele coloca ou
quebra vão para o Java (o mundo Bedrock ganha as "APIs Beta" para o chat); o chat,
a entrada/saída e os blocos do Java vão para o Bedrock (plugin MCJBPonte no Paper).
Uso: python "bedrock on java.py" <nome>          (<nome>-mcjb.duckdns.org, até 30 caracteres)
     python "bedrock on java.py" <nome> --proxy  (só repassa UDP/TCP para <nome>-mcjb.duckdns.org)
Baixa sozinho o Paper (Java/paper.jar, versão estável mais nova) e o bedrock_server (bedrock/). Use --aceito-eula
para aceitar o EULA da Mojang (https://aka.ms/MinecraftEULA)."""
import argparse, asyncio, base64, json, os, platform, random, re, shlex, signal, struct, subprocess, sys, threading, urllib.request, zipfile

DOMAIN = "-mcjb.duckdns.org"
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
PONTE_VERSAO = [1, 6, 2]  # mesma versão do plugin Java (ponte-java/plugin.yml)
# plugin MCJBPonte compilado (fonte em ponte-java/, gerado por ponte-java/build.py)
PONTE_JAR = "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"
# pacote de texturas dos blocos novos no Java (servido pelo site; gerado por ponte-java/build.py)
PACOTE_URL = "https://one-mapas-officeal.github.io/Host-MCJB-dados/mcjb-blocos.zip"
PACOTE_SHA1 = "d71672ec6df7a5754c0418a531f035138f4cd262"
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
PONTE_JS = r"""import { world, system, BlockPermutation, DisplaySlotId, ItemStack, EnchantmentTypes, EquipmentSlot } from "@minecraft/server";
const send = (o) => console.warn("MCJB|" + JSON.stringify(o));
const k = (l) => ({ x: Math.floor(l.x), y: Math.floor(l.y), z: Math.floor(l.z) });
const MOBS = new Set(__MOBS__);      // mobs que o Java controla (o Bedrock só mostra a cópia)
const POTAVEIS = new Set(__VASO__);  // plantas que cabem no vaso
const TAG_MOB = "mcjb_mob", TAG_CORPO = "mcjb_corpo";
// cor na ordem do Java, com o nome que o Bedrock usa na tradução do item ("item.bed.red.name")
const CORES = ["white", "orange", "magenta", "lightBlue", "yellow", "lime", "pink", "gray", "silver", "cyan",
  "purple", "blue", "brown", "green", "red", "black"];
const MOLDES = { "minecraft:bed": "cama_", "minecraft:standing_banner": "bandeira_", "minecraft:wall_banner": "bandeira_parede_" };
const FACES = { Up: [0, 1, 0], Down: [0, -1, 0], North: [0, 0, -1], South: [0, 0, 1], East: [1, 0, 0], West: [-1, 0, 0] };

// ---- itens ----
function corDaChave(chave) {
  const p = (chave || "").split(".");
  const i = CORES.indexOf(p[p.length - 2]);
  return i >= 0 ? i : undefined;
}
function lerItem(it) {
  if (!it) return undefined;
  const r = { id: it.typeId, n: it.amount };
  try { const d = it.getComponent("minecraft:durability"); if (d?.damage) r.dano = d.damage; } catch { }
  try {
    const en = it.getComponent("minecraft:enchantable")?.getEnchantments();
    if (en?.length) r.enc = en.map((e) => [e.type.id, e.level]);
  } catch { }
  if (it.nameTag) r.nome = it.nameTag;
  const c = corDaChave(it.localizationKey);
  if (c !== undefined) r.cor = c;
  return r;
}
function fazerItem(d) {
  if (!d) return undefined;
  let it;
  for (const c of d.c || []) { try { it = new ItemStack(c, d.n || 1); break; } catch { } }  // id que não existe aqui
  if (!it) return undefined;
  if (d.dano) try { it.getComponent("minecraft:durability").damage = d.dano; } catch { }
  for (const [id, nivel] of d.enc || []) {
    try {
      const tipo = EnchantmentTypes.get(id) ?? EnchantmentTypes.get(id.replace("minecraft:", ""));
      it.getComponent("minecraft:enchantable").addEnchantment({ type: tipo, level: nivel });
    } catch { }
  }
  if (d.nome) it.nameTag = d.nome;
  return it;
}

// ---- memória de cor (cama/bandeira) e planta (vaso): a API não lê isso do bloco ----
const COM_DADO = new Set([...Object.keys(MOLDES), "minecraft:flower_pot"]);
const chaveM = (dim, l) => `m:${dim}:${l.x},${l.y},${l.z}`;
const lembrado = (dim, l) => world.getDynamicProperty(chaveM(dim, k(l)));
function lembrar(dim, l, v) {
  if (v === undefined && lembrado(dim, l) === undefined) return;
  try { world.setDynamicProperty(chaveM(dim, k(l)), v); } catch { }
}

// ---- blocos: manda o bloco como está (tipo + estados + cor/planta) ----
function enviar(dim, l) {
  let b;
  try { b = dim.getBlock(l); } catch { return; }
  if (!b) return;
  const o = { t: "set", d: dim.id, ...k(l), b: b.typeId, e: b.permutation.getAllStates() };
  const m = lembrado(dim.id, l);
  if (m !== undefined) {
    if (!COM_DADO.has(b.typeId)) lembrar(dim.id, l, undefined);
    else if (typeof m === "number") o.c = m;
    else o.p = m;
  }
  send(o);
}
// porta, planta alta e cama ocupam 2 blocos: manda os dois
function parceiros(l, estados) {
  const r = [k(l)];
  if (estados.upper_block_bit !== undefined) r.push({ ...k(l), y: k(l).y + (estados.upper_block_bit ? -1 : 1) });
  if (estados.head_piece_bit !== undefined && estados.direction !== undefined) {
    const [dx, dz] = [[0, 1], [-1, 0], [0, -1], [1, 0]][estados.direction];
    const s = estados.head_piece_bit ? -1 : 1;
    r.push({ ...k(l), x: k(l).x + dx * s, z: k(l).z + dz * s });
  }
  return r;
}
const depois = (dim, ls, ticks = 1) => system.runTimeout(() => ls.forEach((l) => enviar(dim, l)), ticks);
const naMao = new Map();  // cor do item que o jogador acabou de usar (cama/bandeira)
world.beforeEvents.playerInteractWithBlock.subscribe((e) => {
  if (e.isFirstEvent) naMao.set(e.player.name, corDaChave(e.itemStack?.localizationKey));
});
world.afterEvents.playerPlaceBlock.subscribe((e) => {
  const ls = parceiros(e.block.location, e.block.permutation.getAllStates());
  const cor = naMao.get(e.player.name);
  if (MOLDES[e.block.typeId] && cor !== undefined) ls.forEach((l) => lembrar(e.dimension.id, l, cor));
  depois(e.dimension, ls);
});
world.afterEvents.playerBreakBlock.subscribe((e) => {
  send({ t: "set", d: e.dimension.id, ...k(e.block.location), b: "minecraft:air", e: {} });
  depois(e.dimension, parceiros(e.block.location, e.brokenBlockPermutation.getAllStates()));
});
world.afterEvents.playerInteractWithBlock.subscribe((e) => {  // porta, alavanca, botão, repetidor, vaso, balde...
  const b = e.block, dim = b.dimension, item = e.beforeItemStack?.typeId;
  if (b.typeId === "minecraft:flower_pot") {
    const m = lembrado(dim.id, b.location);
    if (m !== undefined && !item) lembrar(dim.id, b.location, undefined);  // mão vazia tira a planta
    else if (m === undefined && POTAVEIS.has(item)) lembrar(dim.id, b.location, item);
  }
  const ls = parceiros(b.location, b.permutation.getAllStates());
  if (item?.includes("bucket")) {  // a água/lava vai para o bloco da frente
    const [dx, dy, dz] = FACES[e.blockFace] || [0, 0, 0];
    ls.push({ x: b.location.x + dx, y: b.location.y + dy, z: b.location.z + dz });
  }
  depois(dim, ls, 1);
  depois(dim, ls, 32);  // o botão volta sozinho
});
world.afterEvents.blockExplode.subscribe((e) =>
  send({ t: "set", d: e.dimension.id, ...k(e.block.location), b: "minecraft:air", e: {} }));
world.afterEvents.pistonActivate.subscribe((e) => {
  const dim = e.dimension, p = k(e.piston.block.location);
  const presos = e.piston.getAttachedBlocksLocations().map(k);
  system.runTimeout(() => {
    const vizinhos = [[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]];
    let dir = [0, 0, 0];
    for (const [dx, dy, dz] of vizinhos) {  // a cabeça do pistão mostra para onde ele aponta
      const b = dim.getBlock({ x: p.x + dx, y: p.y + dy, z: p.z + dz });
      if (b && b.typeId.includes("piston_arm_collision")) dir = [dx, dy, dz];
    }
    const s = e.isExpanding ? 1 : -1, ls = [p, { x: p.x + dir[0], y: p.y + dir[1], z: p.z + dir[2] }];
    for (const l of presos) ls.push(l, { x: l.x + dir[0] * s, y: l.y + dir[1] * s, z: l.z + dir[2] * s });
    ls.forEach((l) => enviar(dim, l));
  }, 3);
});

// ---- baús, fornalhas, barris...: manda tudo quando o jogador fecha ----
function enviarInv(b) {
  const c = b.getComponent("minecraft:inventory")?.container;
  if (!c) return;
  const i = [];
  for (let s = 0; s < c.size; s++) {
    const it = c.getItem(s);
    if (it) i.push({ s, ...lerItem(it) });
  }
  send({ t: "inv", d: b.dimension.id, ...k(b.location), b: b.typeId, i });
}
world.afterEvents.blockContainerClosed.subscribe((e) => system.run(() => enviarInv(e.block)));

// ---- blocos e baús vindos do Java; área não carregada fica na fila ----
const fila = [];
function bloco(d, tipo) {
  let b;
  try { b = world.getDimension(d.d).getBlock(d); } catch { }
  if (!b && fila.length < 20000) fila.push([tipo, d]);
  return b;
}
function colocar(d) {
  const b = bloco(d, "set");
  if (!b) return;
  let perm;
  try { perm = BlockPermutation.resolve(d.b); } catch { return; }  // bloco que não existe aqui
  for (const [n, v] of d.e || []) {
    try { perm = perm.withState(n, v); } catch { }  // estado que este bloco não tem
  }
  // cor e planta só existem nos dados do bloco: vêm de uma estrutura pronta do pacote
  const molde = d.cor !== undefined && MOLDES[d.b] ? MOLDES[d.b] + d.cor
    : d.planta ? "vaso_" + d.planta.replace("minecraft:", "") : undefined;
  if (molde) try { world.structureManager.place("mcjb:" + molde, b.dimension, k(d)); } catch { }
  try { b.setPermutation(perm); } catch { }
  lembrar(b.dimension.id, d, d.cor ?? d.planta);
}
function colocarInv(d) {
  const c = bloco(d, "inv")?.getComponent("minecraft:inventory")?.container;
  if (!c) return;
  if (d.limpa) c.clearAll();
  for (const it of d.i) if (it.s < c.size) try { c.setItem(it.s, fazerItem(it)); } catch { }
}
system.runInterval(() => fila.splice(0, fila.length).forEach(([t, d]) => (t === "set" ? colocar(d) : colocarInv(d))), 40);
system.runInterval(() => world.sendMessage("§6EI VENHA PARA O NOSSO SERVIDOR HOST MCJB: https://discord.gg/hyJArcw3uK"), 1800);  // a cada 1 min 30 s

// ---- jogadores: corpo, posição, vida, o que veste ----
const ultimo = new Map(), corpos = new Map(), vidas = new Map(), equipUlt = new Map();
system.runInterval(() => {
  for (const p of world.getAllPlayers()) {
    const l = p.location, r = p.getRotation();
    const pos = { x: +l.x.toFixed(2), y: +l.y.toFixed(2), z: +l.z.toFixed(2), yaw: Math.round(r.y), pitch: Math.round(r.x) };
    const chave = p.dimension.id + JSON.stringify(pos);
    if (ultimo.get(p.name) === chave) continue;
    ultimo.set(p.name, chave);
    send({ t: "pos", n: p.name, d: p.dimension.id, ...pos });
  }
}, 2);
const SLOTS = [EquipmentSlot.Mainhand, EquipmentSlot.Offhand, EquipmentSlot.Head, EquipmentSlot.Chest,
  EquipmentSlot.Legs, EquipmentSlot.Feet];
system.runInterval(() => {  // o corpo no Java segura e veste o mesmo
  for (const p of world.getAllPlayers()) {
    const eq = p.getComponent("minecraft:equippable");
    if (!eq) continue;
    const i = SLOTS.map((s) => lerItem(eq.getEquipment(s)) ?? null);
    const j = JSON.stringify(i);
    if (equipUlt.get(p.name) === j) continue;
    equipUlt.set(p.name, j);
    send({ t: "equip", n: p.name, i });
  }
}, 10);
world.afterEvents.entityHealthChanged.subscribe((e) => {
  send({ t: "vida", n: e.entity.name, v: Math.max(0, Math.round(e.newValue * 10) / 10) });
}, { entityTypes: ["minecraft:player"] });
function nomeCorpo(n) { return vidas.has(n) ? `${n}\n§c❤ ${vidas.get(n)}` : n; }
function corpo(d) {  // jogador do Java aparece no Bedrock como NPC com o nome dele
  const dim = world.getDimension(d.d);
  let c = corpos.get(d.n);
  if (c && (!c.isValid || c.dimension.id !== dim.id)) { try { c.remove(); } catch { } c = undefined; }
  if (!c) {
    try { c = dim.spawnEntity("minecraft:npc", d); } catch { return; }
    c.nameTag = nomeCorpo(d.n);
    c.addTag(TAG_CORPO);
    corpos.set(d.n, c);
  }
  try { c.teleport(d, { rotation: { x: d.pitch, y: d.yaw } }); } catch { }
}
function tirarCorpo(n) { try { corpos.get(n)?.remove(); } catch { } corpos.delete(n); }
function donoDoCorpo(en) { for (const [n, c] of corpos) if (c.isValid && c.id === en.id) return n; }
let lista; // scoreboard não pode ser lido na execução inicial
world.afterEvents.worldLoad.subscribe(() => {
  lista = world.scoreboard.getObjective("mcjb_java") ?? world.scoreboard.addObjective("mcjb_java", "§aNo Java");
  lista.getParticipants().forEach((p) => lista.removeParticipant(p));
  world.scoreboard.setObjectiveAtDisplaySlot(DisplaySlotId.Sidebar, { objective: lista });
  world.gameRules.doMobSpawning = false;  // os mobs nascem no Java e aparecem aqui como cópia
  world.gameRules.mobGriefing = false;    // a cópia não mexe em bloco: quem mexe é o mob do Java
});

// ---- mobs e itens no chão: o Java manda, o Bedrock mostra a cópia ----
const espelhos = new Map(), doEspelho = new Map(), pedidos = new Set();
function criar(m) {
  const d = m.d, dim = world.getDimension(d.d);
  if (m.e) { doEspelho.delete(m.e.id); try { m.e.remove(); } catch { } }
  m.e = undefined;
  try { m.e = d.b === "minecraft:item" ? dim.spawnItem(fazerItem(d.i), d) : dim.spawnEntity(d.b, d); } catch { return; }
  m.e.addTag(TAG_MOB);
  if (d.bebe) for (const ev of ["minecraft:entity_born", "minecraft:as_baby"]) try { m.e.triggerEvent(ev); } catch { }
  if (d.cor !== undefined) try { m.e.getComponent("minecraft:color").value = d.cor; } catch { }
  try { m.e.addEffect("fire_resistance", 20000000, { showParticles: false }); } catch { }
  doEspelho.set(m.e.id, d.u);
  Object.assign(m, { b: d.b, dim: d.d, ij: JSON.stringify(d.i) });
}
function mover(m) { try { m.e.teleport(m.d, { rotation: { x: m.d.pitch, y: m.d.yaw } }); } catch { } }
function espelho(d) {
  let m = espelhos.get(d.u);
  if (!m) espelhos.set(d.u, m = { d });
  m.d = d;
  if (!m.e?.isValid || m.b !== d.b || m.dim !== d.d || m.ij !== JSON.stringify(d.i)) criar(m);
  else mover(m);
}
function tirarEspelho(u) {
  const m = espelhos.get(u);
  if (m?.e) { doEspelho.delete(m.e.id); try { m.e.remove(); } catch { } }
  espelhos.delete(u);
  pedidos.delete(u);
}
let tique = 0;
system.runInterval(() => {  // a IA do Bedrock não leva a cópia para longe
  tique++;
  for (const m of espelhos.values()) {
    if (m.e?.isValid) mover(m);
    else if (tique % 10 === 0) criar(m);  // sumiu ou área não carregada: tenta de novo
  }
  if (tique % 100 === 0) pedidos.clear();
}, 2);
function mandarProJava(en) {  // mob ou item que nasceu no Bedrock vira do Java
  if (!en.isValid || en.hasTag(TAG_MOB) || en.hasTag(TAG_CORPO)) return;
  const l = en.location, base = { t: "nasce", d: en.dimension.id, x: l.x, y: l.y, z: l.z, b: en.typeId };
  if (en.typeId === "minecraft:item") {
    const it = en.getComponent("minecraft:item")?.itemStack;
    if (!it) return;
    send({ ...base, i: lerItem(it) });
  } else if (MOBS.has(en.typeId)) {
    send({ ...base, bebe: !!en.getComponent("minecraft:is_baby") });
  } else return;
  en.remove();
}
world.afterEvents.entitySpawn.subscribe((e) => mandarProJava(e.entity));
world.afterEvents.entityLoad.subscribe((e) => {
  const en = e.entity;
  if (en.hasTag(TAG_MOB) && !doEspelho.has(en.id)) return en.remove();  // cópia velha de antes de reiniciar
  if (en.hasTag(TAG_CORPO) && ![...corpos.values()].includes(en)) return en.remove();
  mandarProJava(en);
});
world.beforeEvents.entityItemPickup.subscribe((e) => {  // pegar item do Java: o Java tira do chão e dá
  if (!e.item.hasTag(TAG_MOB)) return;
  e.cancel = true;
  const u = doEspelho.get(e.item.id);
  if (u !== undefined && e.entity.typeId === "minecraft:player" && !pedidos.has(u)) {
    pedidos.add(u);
    send({ t: "pega", n: e.entity.name, u });
  }
});
world.beforeEvents.explosion.subscribe((e) => { if (e.source?.hasTag(TAG_MOB)) e.cancel = true; });

// ---- PvP e dano: o golpe vai para o Java; o dano do Java volta para cá ----
function bater(p, alvo, dano) {
  const o = { t: "bate", n: p.name };
  const u = doEspelho.get(alvo.id);
  if (u !== undefined) o.u = u;
  else if ((o.a = donoDoCorpo(alvo)) === undefined) return;
  if (dano !== undefined) o.dano = dano;
  send(o);
}
world.beforeEvents.entityHurt.subscribe((e) => {
  const alvo = e.hurtEntity, atk = e.damageSource.damagingEntity;
  if (alvo.hasTag(TAG_MOB) || alvo.hasTag(TAG_CORPO)) {
    e.cancel = true;  // a cópia não morre aqui: quem leva o dano é o do Java
    if (e.damageSource.damagingProjectile && atk?.typeId === "minecraft:player") bater(atk, alvo, e.damage);
  } else if (alvo.typeId === "minecraft:player" && atk?.hasTag(TAG_MOB)) {
    e.cancel = true;  // o mob do Java já bate pelo Java
  }
});
world.afterEvents.entityHitEntity.subscribe((e) => {
  const p = e.damagingEntity, alvo = e.hitEntity;
  if (p.typeId === "minecraft:player" && (alvo.hasTag(TAG_MOB) || alvo.hasTag(TAG_CORPO))) bater(p, alvo);
});
const jogador = (n) => world.getAllPlayers().find((p) => p.name === n);

world.afterEvents.playerSpawn.subscribe((e) => {
  if (e.initialSpawn) send({ t: "join", n: e.player.name });
});
world.afterEvents.playerLeave.subscribe((e) => {
  ultimo.delete(e.playerName);
  equipUlt.delete(e.playerName);
  send({ t: "leave", n: e.playerName });
});
world.afterEvents.chatSend.subscribe((e) => send({ t: "chat", n: e.sender.name, m: e.message }));

system.afterEvents.scriptEventReceive.subscribe((e) => {
  if (!e.id.startsWith("mcjb:")) return;
  const d = JSON.parse(e.message);
  if (e.id === "mcjb:lote") d.l.forEach(([t, x]) => { try { tratar("mcjb:" + t, x); } catch { } });
  else tratar(e.id, d);
});
function tratar(id, d) {
  switch (id) {
    case "mcjb:chat": world.sendMessage(`§a[Java]§r <${d.n}> ${d.m}`); break;
    case "mcjb:join": world.sendMessage(`§e${d.n} entrou pelo Java`); lista?.setScore(d.n, 0); break;
    case "mcjb:leave": world.sendMessage(`§e${d.n} saiu do Java`); lista?.removeParticipant(d.n); tirarCorpo(d.n); break;
    case "mcjb:set": colocar(d); break;
    case "mcjb:inv": colocarInv(d); break;
    case "mcjb:pos": corpo(d); break;
    case "mcjb:vida": {
      vidas.set(d.n, d.v);
      const c = corpos.get(d.n);
      if (c?.isValid) c.nameTag = nomeCorpo(d.n);
      break;
    }
    case "mcjb:mob": espelho(d); break;
    case "mcjb:mobsai": if (d.u === -1) [...espelhos.keys()].forEach(tirarEspelho); else tirarEspelho(d.u); break;
    case "mcjb:dano": try { jogador(d.n)?.applyDamage(d.v, { cause: "entityAttack" }); } catch { } break;
    case "mcjb:ganha": {
      const p = jogador(d.n), it = fazerItem(d.i);
      if (!p || !it) break;
      const sobra = p.getComponent("minecraft:inventory").container.addItem(it);
      if (sobra) p.dimension.spawnItem(sobra, p.location);  // inventário cheio: cai no chão (e vai pro Java)
      break;
    }
  }
}
send({ t: "pronto" });
"""
DIM_BEDROCK = {"minecraft:overworld", "minecraft:nether", "minecraft:the_end"}
DIM_JAVA = {"minecraft:overworld": "minecraft:overworld", "minecraft:nether": "minecraft:the_nether",
            "minecraft:the_end": "minecraft:the_end"}
BLOCO_RE = re.compile(r"minecraft:[a-z0-9_]+")
ESTADO_RE = re.compile(r"[a-z0-9_=,]*")
JAVA_CHAT = re.compile(r"\]: <([A-Za-z0-9_]{1,16})> (.*)$")
JAVA_ENTRA = re.compile(r"\]: ([A-Za-z0-9_]{1,16}) (joined|left) the game$")


# ---------- Tradução dos nomes dos blocos (tiradas das listas reais Java 26.3 x Bedrock 1.26.70) ----------
# Java -> Bedrock: o mesmo bloco com outro nome. O contrário é o inverso desta tabela.
RENOMES = {
    "cobweb": "web", "bricks": "brick_block", "melon": "melon_block", "sugar_cane": "reeds",
    "lily_pad": "waterlily", "magma_block": "magma", "slime_block": "slime", "spawner": "mob_spawner",
    "dirt_path": "grass_path", "terracotta": "hardened_clay", "nether_bricks": "nether_brick",
    "red_nether_bricks": "red_nether_brick", "oak_door": "wooden_door", "oak_trapdoor": "trapdoor",
    "oak_button": "wooden_button", "oak_pressure_plate": "wooden_pressure_plate", "oak_fence_gate": "fence_gate",
    "snow_block": "snow", "snow": "snow_layer", "dead_bush": "deadbush", "frogspawn": "frog_spawn",
    "tripwire": "trip_wire", "end_stone_bricks": "end_bricks", "end_stone_brick_stairs": "end_brick_stairs",
    "cobblestone_stairs": "stone_stairs", "stone_stairs": "normal_stone_stairs", "stone_slab": "normal_stone_slab",
    "prismarine_brick_stairs": "prismarine_bricks_stairs", "light_gray_glazed_terracotta": "silver_glazed_terracotta",
    "nether_quartz_ore": "quartz_ore", "powered_rail": "golden_rail", "rooted_dirt": "dirt_with_roots",
    "small_dripleaf": "small_dripleaf_block", "shulker_box": "undyed_shulker_box", "waxed_copper_block": "waxed_copper",
    "flowering_azalea_leaves": "azalea_leaves_flowered", "moving_piston": "moving_block",
    "piston_head": "piston_arm_collision", "nether_portal": "portal", "beetroots": "beetroot",
    "jack_o_lantern": "lit_pumpkin", "oak_sign": "standing_sign", "oak_wall_sign": "wall_sign",
    "dark_oak_sign": "darkoak_standing_sign", "dark_oak_wall_sign": "darkoak_wall_sign",
    "comparator": "unpowered_comparator", "repeater": "unpowered_repeater", "note_block": "noteblock",
    "stonecutter": "stonecutter_block",
}
# Java -> Bedrock só de ida: no Bedrock é o mesmo bloco com o detalhe guardado à parte
SO_JAVA_B = {
    "cave_air": "air", "void_air": "air", "kelp_plant": "kelp", "cave_vines_plant": "cave_vines",
    "twisting_vines_plant": "twisting_vines", "weeping_vines_plant": "weeping_vines",
    "big_dripleaf_stem": "big_dripleaf", "tall_seagrass": "seagrass", "attached_melon_stem": "melon_stem",
    "attached_pumpkin_stem": "pumpkin_stem", "wall_torch": "torch", "redstone_wall_torch": "redstone_torch",
    "soul_wall_torch": "soul_torch", "copper_wall_torch": "copper_torch", "water_cauldron": "cauldron",
    "lava_cauldron": "cauldron", "powder_snow_cauldron": "cauldron",
}
# Bedrock -> Java só de ida
SO_BEDROCK_J = {
    "lit_furnace": "furnace", "lit_blast_furnace": "blast_furnace", "lit_smoker": "smoker",
    "lit_redstone_lamp": "redstone_lamp", "lit_redstone_ore": "redstone_ore",
    "lit_deepslate_redstone_ore": "deepslate_redstone_ore", "powered_comparator": "comparator",
    "powered_repeater": "repeater", "unlit_redstone_torch": "redstone_torch",
    "daylight_detector_inverted": "daylight_detector", "flowing_water": "water", "flowing_lava": "lava",
    "cave_vines_body_with_berries": "cave_vines_plant", "cave_vines_head_with_berries": "cave_vines",
    "sticky_piston_arm_collision": "piston_head", "bed": "red_bed", "standing_banner": "white_banner",
    "wall_banner": "white_wall_banner", "invisible_bedrock": "barrier",
}
DESRENOMES = {b: j for j, b in RENOMES.items()}
# sem par na outra edição e sem sentido copiar (técnicos, antigos, ou entidade no Java)
IGNORAR = {"test_block", "test_instance_block", "client_request_placeholder_block", "deprecated_anvil",
           "deprecated_purpur_block_1", "deprecated_purpur_block_2", "frame", "glow_frame", "info_update",
           "info_update2", "reserved6", "unknown"}
# Blocos só do Bedrock que viram bloco novo no Java (bloco de nota + pacote de texturas).
# A posição na lista é o estado do bloco de nota: NUNCA reordene, só acrescente no fim.
BLOCOS_NOVOS = [
    "element_0", "element_1", "element_2", "element_3", "element_4", "element_5", "element_6",
    "element_7", "element_8", "element_9", "element_10", "element_11", "element_12", "element_13",
    "element_14", "element_15", "element_16", "element_17", "element_18", "element_19",
    "element_20", "element_21", "element_22", "element_23", "element_24", "element_25",
    "element_26", "element_27", "element_28", "element_29", "element_30", "element_31",
    "element_32", "element_33", "element_34", "element_35", "element_36", "element_37",
    "element_38", "element_39", "element_40", "element_41", "element_42", "element_43",
    "element_44", "element_45", "element_46", "element_47", "element_48", "element_49",
    "element_50", "element_51", "element_52", "element_53", "element_54", "element_55",
    "element_56", "element_57", "element_58", "element_59", "element_60", "element_61",
    "element_62", "element_63", "element_64", "element_65", "element_66", "element_67",
    "element_68", "element_69", "element_70", "element_71", "element_72", "element_73",
    "element_74", "element_75", "element_76", "element_77", "element_78", "element_79",
    "element_80", "element_81", "element_82", "element_83", "element_84", "element_85",
    "element_86", "element_87", "element_88", "element_89", "element_90", "element_91",
    "element_92", "element_93", "element_94", "element_95", "element_96", "element_97",
    "element_98", "element_99", "element_100", "element_101", "element_102", "element_103",
    "element_104", "element_105", "element_106", "element_107", "element_108", "element_109",
    "element_110", "element_111", "element_112", "element_113", "element_114", "element_115",
    "element_116", "element_117", "element_118", "allow", "border_block", "brittle_ice",
    "calcite_double_slab", "calcite_pillar", "calcite_slab", "calcite_stairs", "calcite_wall",
    "camera", "chalkboard", "chemical_heat", "chiseled_packed_ice", "chiseled_soulshale",
    "colored_torch_blue", "colored_torch_green", "colored_torch_purple", "colored_torch_red",
    "compound_creator", "deny", "element_constructor", "glowingobsidian",
    "hard_black_stained_glass", "hard_black_stained_glass_pane", "hard_blue_stained_glass",
    "hard_blue_stained_glass_pane", "hard_brown_stained_glass", "hard_brown_stained_glass_pane",
    "hard_cyan_stained_glass", "hard_cyan_stained_glass_pane", "hard_glass", "hard_glass_pane",
    "hard_gray_stained_glass", "hard_gray_stained_glass_pane", "hard_green_stained_glass",
    "hard_green_stained_glass_pane", "hard_light_blue_stained_glass",
    "hard_light_blue_stained_glass_pane", "hard_light_gray_stained_glass",
    "hard_light_gray_stained_glass_pane", "hard_lime_stained_glass", "hard_lime_stained_glass_pane",
    "hard_magenta_stained_glass", "hard_magenta_stained_glass_pane", "hard_orange_stained_glass",
    "hard_orange_stained_glass_pane", "hard_pink_stained_glass", "hard_pink_stained_glass_pane",
    "hard_purple_stained_glass", "hard_purple_stained_glass_pane", "hard_red_stained_glass",
    "hard_red_stained_glass_pane", "hard_white_stained_glass", "hard_white_stained_glass_pane",
    "hard_yellow_stained_glass", "hard_yellow_stained_glass_pane", "ice_crystal", "icicle",
    "lab_table", "material_reducer", "netherreactor", "packed_ice_brick_double_slab",
    "packed_ice_brick_slab", "packed_ice_brick_stairs", "packed_ice_brick_wall",
    "packed_ice_bricks", "polished_calcite", "polished_calcite_brick_double_slab",
    "polished_calcite_brick_slab", "polished_calcite_brick_stairs", "polished_calcite_brick_wall",
    "polished_calcite_bricks", "polished_calcite_double_slab", "polished_calcite_slab",
    "polished_calcite_stairs", "polished_calcite_wall", "snow_brick_double_slab", "snow_brick_slab",
    "snow_brick_stairs", "snow_brick_wall", "snow_bricks", "stonecutter_block", "underwater_tnt",
    "underwater_torch",
]
NOTA_INSTRUMENTOS = ["harp", "basedrum", "snare", "hat", "bass", "flute", "bell", "guitar", "chime",
                     "xylophone", "iron_xylophone", "cow_bell", "didgeridoo", "bit", "banjo", "pling",
                     "trumpet", "trumpet_exposed", "trumpet_oxidized", "trumpet_weathered", "zombie",
                     "skeleton", "creeper", "dragon", "wither_skeleton", "piglin", "custom_head"]


def estado_nota(i):
    """Bloco novo nº i (a partir de 1) -> estado do bloco de nota que o representa no Java.
    O estado 0 (harp, 0, false) fica para o bloco de nota de verdade."""
    nota, resto = i % 25, i // 25
    inst, ligado = NOTA_INSTRUMENTOS[resto % len(NOTA_INSTRUMENTOS)], resto // len(NOTA_INSTRUMENTOS)
    assert ligado < 2, "blocos novos demais para os estados do bloco de nota"
    return f"minecraft:note_block[instrument={inst},note={nota},powered={'true' if ligado else 'false'}]"


NOVO_PARA_NOTA = {f"minecraft:{n}": estado_nota(i) for i, n in enumerate(BLOCOS_NOVOS, 1)}
MADEIRAS = {"dark_oak": "darkoak"}


def _laje_dupla_bedrock(laje):  # nome da laje no Bedrock -> laje dupla no Bedrock
    if "cut_copper_slab" in laje:
        return laje.replace("cut_copper_slab", "double_cut_copper_slab")
    return laje[:-len("_slab")] + "_double_slab"


def java_para_bedrock_bloco(bloco, estado=""):
    """Bloco do Java ("minecraft:x" + estado do Java) -> id do Bedrock."""
    n = bloco.removeprefix("minecraft:")
    if n in IGNORAR:
        return None
    if n == "light":
        m = re.search(r"level=(\d+)", estado)
        return f"minecraft:light_block_{m[1] if m else 15}"
    if n.endswith("_slab") and "type=double" in estado:
        return "minecraft:" + _laje_dupla_bedrock(RENOMES.get(n, n))
    if n in RENOMES:
        return "minecraft:" + RENOMES[n]
    if n in SO_JAVA_B:
        return "minecraft:" + SO_JAVA_B[n]
    if m := re.fullmatch(r"(\w+?)_wall_hanging_sign", n):
        return f"minecraft:{m[1]}_hanging_sign"
    if (m := re.fullmatch(r"(\w+?)_sign", n)) and "_wall_" not in n and "hanging" not in n:
        return f"minecraft:{MADEIRAS.get(m[1], m[1])}_standing_sign"
    if n in ("water", "lava") and re.search(r"level=[1-9]", estado):
        return f"minecraft:flowing_{n}"  # água/lava escorrendo
    if (cor := cor_de(n)) is not None:
        return "minecraft:" + {"bed": "bed", "wall_banner": "wall_banner", "banner": "standing_banner"}[cor[1]]
    if n.startswith("potted_"):
        return "minecraft:flower_pot"
    if m := re.fullmatch(r"(\w+)_wall_(head|skull)", n):
        return f"minecraft:{m[1]}_{m[2]}"
    return bloco


def bedrock_para_java_bloco(bloco):
    """Id do Bedrock -> bloco do Java (pode vir com estado, ex. laje dupla ou bloco novo)."""
    n = bloco.removeprefix("minecraft:")
    if n == "noteblock":
        return estado_nota(0)
    if n in DESRENOMES:
        return "minecraft:" + DESRENOMES[n]
    if bloco in NOVO_PARA_NOTA:
        return NOVO_PARA_NOTA[bloco]
    if n in IGNORAR:
        return None
    if n in SO_BEDROCK_J:
        return "minecraft:" + SO_BEDROCK_J[n]
    if m := re.fullmatch(r"light_block_(\d+)", n):
        return f"minecraft:light[level={m[1]}]"
    if "double" in n and n.endswith("_slab"):
        laje = n.replace("double_cut_copper_slab", "cut_copper_slab").replace("_double_slab", "_slab")
        return f"minecraft:{DESRENOMES.get(laje, laje)}[type=double]"
    if m := re.fullmatch(r"(\w+?)_standing_sign", n):
        return f"minecraft:{ {v: k for k, v in MADEIRAS.items()}.get(m[1], m[1]) }_sign"
    return bloco


# ---------- Estados dos blocos (direção, metade, aberto...) ----------
DIR4 = {"south": 0, "west": 1, "north": 2, "east": 3}  # "direction" do Bedrock
ESCADA = {"east": 0, "west": 1, "south": 2, "north": 3}  # "weirdo_direction" do Bedrock
FACE6 = {"down": 0, "up": 1, "north": 2, "south": 3, "west": 4, "east": 5}
TRILHO = ["north_south", "east_west", "ascending_east", "ascending_west", "ascending_north",
          "ascending_south", "south_east", "south_west", "north_west", "north_east"]
EIXOS = {"x", "y", "z"}
# Java "chave" -> estado do Bedrock: (nome, função valor do Java -> valor do Bedrock)
_INT = lambda d=0: (lambda v: int(v) + d)
_SIM = lambda sim: (lambda v: v == sim)
JAVA_ESTADOS = {
    "half": [("upside_down_bit", lambda v: {"top": True, "bottom": False}[v]),
             ("upper_block_bit", lambda v: {"upper": True, "lower": False}[v])],
    "type": [("minecraft:vertical_half", lambda v: {"top": "top", "bottom": "bottom"}[v])],
    "axis": [("pillar_axis", lambda v: v if v in EIXOS else None)],
    "open": [("open_bit", _SIM("true"))], "hinge": [("door_hinge_bit", _SIM("right"))],
    "rotation": [("ground_sign_direction", _INT())], "shape": [("rail_direction", TRILHO.index)],
    "age": [("growth", _INT()), ("age", _INT())], "persistent": [("persistent_bit", _SIM("true"))],
    "in_wall": [("in_wall_bit", _SIM("true"))], "power": [("redstone_signal", _INT())],
    "delay": [("repeater_delay", _INT(-1))], "mode": [("output_subtract_bit", _SIM("subtract"))],
    "part": [("head_piece_bit", _SIM("head"))], "candles": [("candles", _INT(-1))],
    "lit": [("lit", _SIM("true"))], "hanging": [("hanging", _SIM("true"))], "level": [("liquid_depth", _INT())],
    "layers": [("height", _INT(-1))], "eye": [("end_portal_eye_bit", _SIM("true"))],
}


def estados_java_para_bedrock(estado):
    """"facing=north,half=top" -> [[estado do Bedrock, valor], ...]; o script tenta cada um."""
    e = []
    for par in filter(None, estado.split(",")):
        chave, _, v = par.partition("=")
        if chave == "facing":
            e += [["minecraft:cardinal_direction", v], ["minecraft:facing_direction", v]]
            if v in ESCADA:
                e += [["weirdo_direction", ESCADA[v]], ["direction", DIR4[v]]]
            if v in FACE6:
                e.append(["facing_direction", FACE6[v]])
        for nome, f in JAVA_ESTADOS.get(chave, []):
            try:
                if (valor := f(v)) is not None:
                    e.append([nome, valor])
            except (KeyError, ValueError):
                pass  # valor que o Bedrock não tem
    return e


def estados_bedrock_para_java(estados):
    """{"weirdo_direction": 2, ...} -> ["facing=south", ...]; o plugin tenta cada um."""
    inv = {"weirdo_direction": {v: k for k, v in ESCADA.items()}, "direction": {v: k for k, v in DIR4.items()},
           "facing_direction": {v: k for k, v in FACE6.items()}}
    p = []
    for nome, v in (estados or {}).items():
        if not isinstance(v, (bool, int, str)) or not re.fullmatch(r"[a-z0-9_:]+", nome):
            continue
        if nome in ("minecraft:cardinal_direction", "minecraft:facing_direction") and v in FACE6:
            p.append(f"facing={v}")
        elif nome in inv and v in inv[nome]:
            p.append(f"facing={inv[nome][v]}")
        elif nome == "rail_direction" and isinstance(v, int) and 0 <= v < len(TRILHO):
            p.append(f"shape={TRILHO[v]}")
        elif nome == "minecraft:vertical_half" and v in ("top", "bottom"):
            p.append(f"type={v}")
        elif nome == "pillar_axis" and v in EIXOS:
            p.append(f"axis={v}")
        else:
            for chave, lista in JAVA_ESTADOS.items():
                for n2, _ in lista:
                    if n2 != nome:
                        continue
                    if isinstance(v, bool):  # bits: acha o valor do Java que dá esse bit
                        java = {"half": "top" if nome == "upside_down_bit" else "upper", "hinge": "right",
                                "mode": "subtract", "part": "head"}.get(chave, "true")
                        nao = {"top": "bottom", "upper": "lower", "right": "left", "subtract": "compare",
                               "head": "foot", "true": "false"}[java]
                        p.append(f"{chave}={java if v else nao}")
                    elif isinstance(v, int):
                        d = {"delay": 1, "candles": 1, "layers": 1}.get(chave, 0)
                        p.append(f"{chave}={v + d}")
    return [x for x in p if re.fullmatch(r"[a-z_]+=[a-z0-9_]+", x)]


# ---------- Cores (cama e bandeira), vasos, itens e mobs ----------
CORES = ["white", "orange", "magenta", "light_blue", "yellow", "lime", "pink", "gray", "light_gray", "cyan",
         "purple", "blue", "brown", "green", "red", "black"]  # ordem do Java = "cor" mandada aos dois lados
COR_RE = re.compile(r"(%s)_(bed|wall_banner|banner)" % "|".join(sorted(CORES, key=len, reverse=True)))


def cor_de(n):
    """"red_bed" -> (14, "bed"); None se não for cama/bandeira colorida."""
    m = COR_RE.fullmatch(n)
    return (CORES.index(m[1]), m[2]) if m else None


# plantas que o vaso do Java aceita (blocos potted_*); nome do Java -> nome do bloco no Java
VASO_JAVA = {p: {"azalea_bush": "azalea", "flowering_azalea_bush": "flowering_azalea"}.get(p, p) for p in (
    "acacia_sapling", "allium", "azalea_bush", "azure_bluet", "bamboo", "birch_sapling", "blue_orchid",
    "brown_mushroom", "cactus", "cherry_sapling", "closed_eyeblossom", "cornflower", "crimson_fungus",
    "crimson_roots", "dandelion", "dark_oak_sapling", "dead_bush", "fern", "flowering_azalea_bush",
    "golden_dandelion", "jungle_sapling", "lily_of_the_valley", "mangrove_propagule", "oak_sapling",
    "open_eyeblossom", "orange_tulip", "oxeye_daisy", "pale_oak_sapling", "pink_tulip", "poplar_sapling", "poppy",
    "red_mushroom", "red_tulip", "spruce_sapling", "torchflower", "warped_fungus", "warped_roots", "white_tulip",
    "wither_rose")}
VASO_BEDROCK = {java_para_bedrock_bloco("minecraft:" + b): "minecraft:potted_" + p for p, b in VASO_JAVA.items()}

# itens que não seguem a tabela dos blocos
ITENS_JB = {"map": "empty_map", "item_frame": "frame", "glow_item_frame": "glow_frame", "spectral_arrow": "arrow",
            "tipped_arrow": "arrow", "zombified_piglin_spawn_egg": "zombie_pigman_spawn_egg",
            "furnace_minecart": "minecart"}
ITENS_BJ = {"banner": "white_banner", "empty_map": "map", "frame": "item_frame", "glow_frame": "glow_item_frame",
            "zombie_pigman_spawn_egg": "zombified_piglin_spawn_egg", "netherbrick": "nether_brick",
            "lodestone_compass": "compass"}
ENCANTOS_JB = {"binding_curse": "binding", "vanishing_curse": "vanishing"}
ENCANTOS_BJ = {b: j for j, b in ENCANTOS_JB.items()}
# mobs (os que têm ovo no Java); Java -> Bedrock quando o nome muda
MOBS_JB = {"zombified_piglin": "zombie_pigman", "evoker": "evocation_illager", "tropical_fish": "tropicalfish",
           "villager": "villager_v2", "zombie_villager": "zombie_villager_v2"}
MOBS_BJ = {b: j for j, b in MOBS_JB.items()}
MOBS_JAVA = {
    "allay", "armadillo", "axolotl", "bat", "bee", "blaze", "bogged", "breeze", "camel", "camel_husk", "cat",
    "cave_spider", "chicken", "cod", "copper_golem", "cow", "creaking", "creeper", "dolphin", "donkey", "drowned",
    "elder_guardian", "ender_dragon", "enderman", "endermite", "evoker", "fox", "frog", "ghast", "glow_squid", "goat",
    "guardian", "happy_ghast", "hoglin", "horse", "husk", "iron_golem", "llama", "magma_cube", "mooshroom", "mule",
    "nautilus", "ocelot", "panda", "parched", "parrot", "phantom", "pig", "piglin", "piglin_brute", "pillager",
    "polar_bear", "pufferfish", "rabbit", "ravager", "salmon", "sheep", "shulker", "silverfish", "skeleton",
    "skeleton_horse", "slime", "sniffer", "snow_golem", "spider", "squid", "stray", "strider", "sulfur_cube", "tadpole",
    "trader_llama", "tropical_fish", "turtle", "vex", "villager", "vindicator", "wandering_trader", "warden", "witch",
    "wither", "wither_skeleton", "wolf", "zoglin", "zombie", "zombie_horse", "zombie_nautilus", "zombie_villager",
    "zombified_piglin"}
MOBS_BEDROCK = {MOBS_JB.get(m, m) for m in MOBS_JAVA} - {"ender_dragon"}  # o dragão de cada End fica onde está
NOMES = {}  # nome no Java (".Nome") -> gamertag do Bedrock


def _sem_estado(b):
    return b.split("[")[0] if b else None


def item_jb(it):
    """Item do Java (do plugin) -> item para o Bedrock: lista de ids que o script tenta em ordem."""
    n = it["id"].removeprefix("minecraft:")
    if it.get("novo"):
        c = [it["id"]]
    elif n in ITENS_JB:
        c = ["minecraft:" + ITENS_JB[n]]
    elif (cor := cor_de(n)) and cor[1] != "bed":
        c = ["minecraft:banner"]  # shortcut: o script não consegue pintar bandeira/cama no inventário do Bedrock
    else:
        c = list(dict.fromkeys([java_para_bedrock_bloco(it["id"]) or it["id"], it["id"]]))
    r = {"c": c, "n": max(1, min(64, int(it.get("n", 1))))}
    if it.get("dano"):
        r["dano"] = int(it["dano"])
    if it.get("enc"):
        r["enc"] = [["minecraft:" + ENCANTOS_JB.get(e.removeprefix("minecraft:"), e.removeprefix("minecraft:")), int(l)]
                    for e, l in it["enc"]]
    if it.get("nome"):
        r["nome"] = limpo(it["nome"], 50)
    return r


def item_bj(it):
    """Item do Bedrock (do script) -> item para o plugin (que tenta cada id da lista)."""
    i = it["id"]
    n = i.removeprefix("minecraft:")
    r = {"n": max(1, min(64, int(it.get("n", 1))))}
    if i in NOVO_PARA_NOTA:
        r["c"], r["novo"] = [i], 1
    elif n in ("bed", "banner") and isinstance(it.get("cor"), int) and 0 <= it["cor"] < 16:
        r["c"] = [f"minecraft:{CORES[it['cor']]}_{n}"]
    elif n in ITENS_BJ:
        r["c"] = ["minecraft:" + ITENS_BJ[n]]
    else:
        r["c"] = list(dict.fromkeys([_sem_estado(bedrock_para_java_bloco(i)) or i, i]))
    if it.get("dano"):
        r["dano"] = int(it["dano"])
    if it.get("enc"):
        r["enc"] = [["minecraft:" + ENCANTOS_BJ.get(e.removeprefix("minecraft:"), e.removeprefix("minecraft:")), int(l)]
                    for e, l in it["enc"]]
    if it.get("nome"):
        r["nome"] = limpo(it["nome"], 50)
    return r


BREWING_JB = {0: 1, 1: 2, 2: 3, 3: 0, 4: 4}  # suporte de poções: os slots têm outra ordem
BREWING_BJ = {b: j for j, b in BREWING_JB.items()}


def inv_partes(base, itens, limite=1500):
    """scriptevent aceita até 2048 letras: divide o baú em partes; a 1ª manda limpar."""
    partes, atual = [], []
    for it in itens:
        if atual and len(json.dumps(atual)) + len(json.dumps(it)) > limite:
            partes.append(atual)
            atual = []
        atual.append(it)
    partes.append(atual)
    return ["scriptevent mcjb:inv " + json.dumps({**base, "i": p, **({"limpa": 1} if i == 0 else {})},
                                                  separators=(",", ":"), ensure_ascii=False)
            for i, p in enumerate(partes)]


def para_plugin(obj):
    """Evento -> comando "mcjb j <base64 do JSON>" (uma palavra: nada do texto vira comando)."""
    return "mcjb j " + base64.b64encode(json.dumps(obj, separators=(",", ":")).encode()).decode()


def limpo(texto, maximo=256):  # sem quebra de linha: cada linha no stdin é um comando
    return re.sub(r"[\x00-\x1f\x7f]", "", str(texto))[:maximo]


def nome_java(gamertag):
    """Gamertag do Bedrock -> nome no Java: ponto na frente, só A-Z 0-9 _, até 16."""
    return ("." + re.sub(r"[^A-Za-z0-9_]", "_", limpo(gamertag)))[:16]


def tellraw(texto, cor="white"):
    return "tellraw @a " + json.dumps({"text": limpo(texto, 300), "color": cor}, ensure_ascii=False)


def _xyz(ev, inteiro=False):
    f = int if inteiro else (lambda v: round(float(v), 2))
    return {k: f(ev[k]) for k in ("x", "y", "z")}


def _se(nome, d):
    return f"scriptevent mcjb:{nome} " + json.dumps(d, separators=(",", ":"), ensure_ascii=False)


def bedrock_para_java(linha):
    """Linha do console do Bedrock -> comandos para o Java."""
    if "MCJB|" not in linha:
        return []
    try:
        ev = json.loads(linha.split("MCJB|", 1)[1])
        t, n = ev.get("t"), nome_java(ev.get("n", ""))
        if ev.get("n"):
            NOMES[n] = limpo(ev["n"], 64)
        d = DIM_JAVA.get(ev.get("d"))
        if t == "join":
            return [tellraw(f"{n} entrou pelo Bedrock", "yellow"), f"mcjb entra {n}"]
        if t == "leave":
            return [tellraw(f"{n} saiu do Bedrock", "yellow"), f"mcjb sai {n}"]
        if t == "pos" and d:
            x, y, z, yaw, pitch = (float(ev[k]) for k in ("x", "y", "z", "yaw", "pitch"))
            return [f"mcjb pos {n} {d} {x:.2f} {y:.2f} {z:.2f} {yaw:.0f} {pitch:.0f}"]
        if t == "chat":
            return [tellraw(f"<{n}> {ev['m']}")]
        if t == "set" and d and BLOCO_RE.fullmatch(ev.get("b", "")):
            x, y, z = (int(ev[k]) for k in "xyz")
            b = ev["b"].removeprefix("minecraft:")
            c, planta = ev.get("c"), ev.get("p")
            if b in ("bed", "standing_banner", "wall_banner") and isinstance(c, int) and 0 <= c < 16:
                bloco = f"minecraft:{CORES[c]}_" + {"bed": "bed", "standing_banner": "banner", "wall_banner": "wall_banner"}[b]
            elif b == "flower_pot" and planta in VASO_BEDROCK:
                bloco = VASO_BEDROCK[planta]
            else:
                bloco = bedrock_para_java_bloco(ev["b"])  # vem da tabela: nome e estado do Java
            if not bloco:
                return []
            extra = ",".join(estados_bedrock_para_java(ev.get("e"))) or "-"
            return [f"mcjb set {d} {x} {y} {z} {bloco} {extra}"]
        if t == "inv" and d:
            troca = BREWING_BJ if "brewing_stand" in ev.get("b", "") else {}
            itens = [{**item_bj(it), "s": troca.get(int(it["s"]), int(it["s"]))} for it in ev["i"]]
            return [para_plugin({"t": "inv", "d": d, **_xyz(ev, True), "i": itens})]
        if t == "equip":
            return [para_plugin({"t": "equip", "n": n, "i": [item_bj(it) if it else None for it in ev["i"][:6]]})]
        if t == "vida":
            return [para_plugin({"t": "vida", "n": n, "v": round(float(ev["v"]), 1)})]
        if t == "bate":
            o = {"t": "bate", "n": n}
            if "u" in ev:
                o["u"] = int(ev["u"])
            elif re.fullmatch(r"[A-Za-z0-9_]{1,16}", ev.get("a", "")):
                o["a"] = ev["a"]
            else:
                return []
            if "dano" in ev:
                o["dano"] = round(float(ev["dano"]), 2)
            return [para_plugin(o)]
        if t == "pega":
            return [para_plugin({"t": "pega", "n": n, "u": int(ev["u"])})]
        if t == "morreu":  # RankedSMPX: quem morreu no Bedrock (e quem matou, se foi outro jogador do Bedrock)
            o = {"t": "morreu", "n": n}
            if ev.get("k"):
                NOMES[nome_java(ev["k"])] = limpo(ev["k"], 64)
                o["k"] = nome_java(ev["k"])
            return [para_plugin(o)]
        if t == "msg" and re.fullmatch(r"[A-Za-z0-9_.]{1,16}", ev.get("p", "")):
            return [para_plugin({"t": "msg", "n": n, "p": ev["p"], "m": limpo(ev.get("m", ""))})]
        if t == "nasce" and d:
            b = ev.get("b", "").removeprefix("minecraft:")
            o = {"t": "nasce", "d": d, **_xyz(ev)}
            if b == "item":
                return [para_plugin({**o, "b": "minecraft:item", "i": item_bj(ev["i"])})]
            java = MOBS_BJ.get(b, b)
            if java in MOBS_JAVA:
                return [para_plugin({**o, "b": "minecraft:" + java, "bebe": bool(ev.get("bebe"))})]
    except (ValueError, KeyError, TypeError, AttributeError):
        pass  # linha estranha: ignora em vez de mandar lixo para o Java
    return []


def java_para_bedrock(linha):
    """Linha do console do Java -> comandos para o Bedrock."""
    if "MCJB|" in linha:  # evento do plugin MCJBPonte
        try:
            ev = json.loads(linha.split("MCJB|", 1)[1])
            t, d = ev.get("t"), ev.get("d")
            estado = ev.get("s", "")
            if t == "set" and d in DIM_BEDROCK and BLOCO_RE.fullmatch(ev.get("b", "")) and ESTADO_RE.fullmatch(estado):
                # bloco novo ("c"): o plugin já manda o id do Bedrock; senão traduz o nome do Java
                bloco = ev["b"] if ev.get("c") and ev["b"] in NOVO_PARA_NOTA else java_para_bedrock_bloco(ev["b"], estado)
                if not bloco:
                    return []
                o = {"d": d, **_xyz(ev, True), "b": bloco, "e": estados_java_para_bedrock(estado)}
                n = ev["b"].removeprefix("minecraft:")
                if cor := cor_de(n):
                    o["cor"] = cor[0]
                elif n.startswith("potted_") and n[7:] in VASO_JAVA:
                    o["planta"] = java_para_bedrock_bloco("minecraft:" + VASO_JAVA[n[7:]])
                return [_se("set", o)]
            if t == "pos" and d in DIM_BEDROCK and re.fullmatch(r"[A-Za-z0-9_]{1,16}", ev.get("n", "")):
                o = {"n": ev["n"], "d": d, **{k: round(float(ev[k]), 2) for k in ("x", "y", "z", "yaw", "pitch")}}
                return [_se("pos", o)]
            if t == "inv" and d in DIM_BEDROCK:
                troca = BREWING_JB if "brewing_stand" in ev.get("b", "") else {}
                itens = [{**item_jb(it), "s": troca.get(int(it["s"]), int(it["s"]))} for it in ev["i"]]
                return inv_partes({"d": d, **_xyz(ev, True)}, itens)
            if t == "mob" and d in DIM_BEDROCK:
                b = ev.get("b", "").removeprefix("minecraft:")
                o = {"u": int(ev["u"]), "d": d, **_xyz(ev), "yaw": round(float(ev.get("yaw", 0))),
                     "pitch": round(float(ev.get("pitch", 0)))}
                if b == "item":
                    return [_se("mob", {**o, "b": "minecraft:item", "i": item_jb(ev["i"])})]
                if b in MOBS_JAVA and MOBS_JB.get(b, b) in MOBS_BEDROCK:
                    o["b"] = "minecraft:" + MOBS_JB.get(b, b)
                    if ev.get("bebe"):
                        o["bebe"] = 1
                    if isinstance(ev.get("cor"), int):
                        o["cor"] = ev["cor"]
                    return [_se("mob", o)]
                return []
            if t == "mobsai":
                return [_se("mobsai", {"u": int(ev["u"])})]
            if t == "vida" and re.fullmatch(r"[A-Za-z0-9_]{1,16}", ev.get("n", "")):
                return [_se("vida", {"n": ev["n"], "v": round(float(ev["v"]), 1)})]
            if t == "rank" and ev.get("n") in NOMES:  # RankedSMPX: rank do jogador do Bedrock (vai para o pacote smp)
                o = {"n": NOMES[ev["n"]], "r": int(ev.get("r", 0)), "h": round(float(ev.get("h", 10)), 1)}
                return ["scriptevent smp:rank " + json.dumps(o, separators=(",", ":"), ensure_ascii=False)]
            if t in ("dano", "ganha") and ev.get("n") in NOMES:  # corpo de quem está no Bedrock
                o = {"n": NOMES[ev["n"]]}
                if t == "ganha":
                    return [_se("ganha", {**o, "i": item_jb(ev["i"])})]
                o["v"] = round(float(ev["v"]), 2)
                if "u" in ev:
                    o["u"] = int(ev["u"])
                elif re.fullmatch(r"[A-Za-z0-9_]{1,16}", ev.get("a", "")):
                    o["a"] = ev["a"]
                return [_se("dano", o)]
        except (ValueError, KeyError, TypeError, AttributeError):
            pass
        return []
    if m := JAVA_CHAT.search(linha):
        return [_se("chat", {"n": m[1], "m": limpo(m[2])})]
    if m := JAVA_ENTRA.search(linha):
        ev = "join" if m[2] == "joined" else "leave"
        return [_se(ev, {"n": m[1]})]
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


BLOCO_VERSAO = (1 << 24) | (26 << 16) | (70 << 8)  # 1.26.70: versão dos blocos dentro das estruturas


def estrutura(bloco, estados, dados):
    """.mcstructure de 1 bloco com os dados do bloco (cor da cama/bandeira, planta do vaso):
    o script do Bedrock não escreve esses dados, mas coloca a estrutura pronta."""
    est = [[n, 1, int(v)] if isinstance(v, bool) else [n, 3, v] if isinstance(v, int) else [n, 8, v]
           for n, v in estados.items()]
    paleta = [["block_palette", 9, (10, [[["name", 8, bloco], ["states", 10, est], ["version", 3, BLOCO_VERSAO]]])],
              ["block_position_data", 10, [["0", 10, [["block_entity_data", 10,
                                                        dados + [["isMovable", 1, 1], ["x", 3, 0], ["y", 3, 0], ["z", 3, 0]]]]]]]]
    raiz = [["format_version", 3, 1], ["size", 9, (3, [1, 1, 1])],
            ["structure", 10, [["block_indices", 9, (9, [(3, [0]), (3, [-1])])], ["entities", 9, (10, [])],
                               ["palette", 10, [["default", 10, paleta]]]]],
            ["structure_world_origin", 9, (3, [0, 0, 0])]]
    return b"\x0a" + nbt_escrever(8, "") + nbt_escrever(10, raiz)


def estruturas():
    """nome -> bytes: cama_N, bandeira_N, bandeira_parede_N (N = cor na ordem do Java) e vaso_<planta>."""
    r = {}
    for c in range(16):
        r[f"cama_{c}"] = estrutura("minecraft:bed", {"direction": 0, "head_piece_bit": False, "occupied_bit": False},
                                   [["id", 8, "Bed"], ["color", 1, c]])
        bandeira = [["id", 8, "Banner"], ["Base", 3, 15 - c], ["Type", 3, 0]]  # Base do Bedrock: ordem ao contrário
        r[f"bandeira_{c}"] = estrutura("minecraft:standing_banner", {"ground_sign_direction": 0}, bandeira)
        r[f"bandeira_parede_{c}"] = estrutura("minecraft:wall_banner", {"facing_direction": 2}, bandeira)
    for planta in VASO_BEDROCK:
        r["vaso_" + planta.removeprefix("minecraft:")] = estrutura(
            "minecraft:flower_pot", {"update_bit": True},
            [["id", 8, "FlowerPot"], ["PlantBlock", 10, [["name", 8, planta], ["states", 10, []], ["version", 3, BLOCO_VERSAO]]]])
    return r


def ligar_beta(level_dat):
    """Liga no mundo o experimento "APIs Beta" (o chat do Bedrock só existe nele) e os recursos
    de Education (os blocos de química só existem com eles). Devolve True se mudou o arquivo."""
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
    edu = campo(raiz, "educationFeaturesEnabled", 1, 0)
    if campo(exp, "gametest", 1, 0)[2] == 1 and edu[2] == 1:
        return False
    edu[2] = 1
    campo(exp, "gametest", 1, 1)[2] = 1
    campo(exp, "experiments_ever_used", 1, 1)[2] = 1
    campo(exp, "saved_with_toggled_experiments", 1, 1)[2] = 1
    corpo = b"\x0a" + nbt_escrever(8, nome) + nbt_escrever(10, raiz)
    with open(level_dat + ".tmp", "wb") as f:
        f.write(struct.pack("<ii", versao, len(corpo)) + corpo)
    os.replace(level_dat + ".tmp", level_dat)  # nunca deixa o mundo pela metade
    return True


def ler_props(caminho):
    if not os.path.exists(caminho):
        return {}
    return dict(l.split("=", 1) for l in open(caminho).read().splitlines() if "=" in l and not l.startswith("#"))


def mesma_seed():
    """Mundos novos: a mesma seed nos dois. Desde a 1.18 o terreno fica bem parecido (não idêntico)."""
    level = ler_props("bedrock/server.properties").get("level-name", "Bedrock level")
    if os.path.exists(f"bedrock/worlds/{level}/level.dat") or os.path.isdir("Java/world"):
        return
    seed = ler_props("Java/server.properties").get("level-seed") or str(random.randint(-2**63, 2**63 - 1))
    set_props("Java/server.properties", {"level-seed": seed})
    set_props("bedrock/server.properties", {"level-seed": seed})
    print(f"Seed dos dois mundos: {seed}")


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
        print("APIs Beta e Education ligadas no mundo Bedrock (chat e blocos de química)")


def instalar_ponte():
    os.makedirs("Java/plugins", exist_ok=True)
    with open("Java/plugins/MCJBPonte.jar", "wb") as f:
        f.write(base64.b64decode(PONTE_JAR))
    os.makedirs("Java/plugins/MCJBPonte", exist_ok=True)
    with open("Java/plugins/MCJBPonte/blocos.txt", "w") as f:  # o plugin lê: id do Bedrock -> estado
        f.write("".join(f"{i} {e}\n" for i, e in NOVO_PARA_NOTA.items()))
    set_props("Java/server.properties", {"resource-pack": PACOTE_URL, "resource-pack-sha1": PACOTE_SHA1,
              "require-resource-pack": "true",
              "resource-pack-prompt": '{"text":"Texturas dos blocos do Bedrock (Host MCJB)"}'})
    pasta = "bedrock/behavior_packs/mcjb_ponte"
    os.makedirs(pasta + "/scripts", exist_ok=True)
    with open(pasta + "/manifest.json", "w") as f:
        json.dump(PONTE_MANIFEST, f, indent=1)
    with open(pasta + "/scripts/main.js", "w") as f:
        f.write(PONTE_JS.replace("__MOBS__", json.dumps(sorted("minecraft:" + m for m in MOBS_BEDROCK)))
                .replace("__VASO__", json.dumps(sorted(VASO_BEDROCK))))
    os.makedirs(pasta + "/structures/mcjb", exist_ok=True)
    for nome, dados in estruturas().items():
        with open(f"{pasta}/structures/mcjb/{nome}.mcstructure", "wb") as f:
            f.write(dados)
    props = dict(l.split("=", 1) for l in open("bedrock/server.properties").read().splitlines() if "=" in l)
    mundo = f"bedrock/worlds/{props.get('level-name', 'Bedrock level')}"
    os.makedirs(mundo, exist_ok=True)
    arq = mundo + "/world_behavior_packs.json"  # mantém os mods instalados pelo painel (aba Mcpack)
    try:
        lista = [x for x in json.load(open(arq)) if x.get("pack_id") != PONTE_MANIFEST["header"]["uuid"]]
    except (OSError, ValueError):
        lista = []
    with open(arq, "w") as f:
        json.dump([{"pack_id": PONTE_MANIFEST["header"]["uuid"], "version": PONTE_VERSAO}] + lista, f)
    set_props("bedrock/server.properties", {"content-log-console-output-enabled": "true"})


class Lote:
    """O Bedrock roda só 1 comando do console por tick: junta vários eventos num scriptevent só
    (até ~2000 letras). Posição de mob: só a mais nova vale."""
    MAX = 1900

    def __init__(self):
        self.fila = {}

    def por(self, cmd):
        tipo, _, js = cmd[len("scriptevent mcjb:"):].partition(" ")
        d = json.loads(js)
        if tipo in ("mob", "mobsai"):
            self.fila.pop(("mob", d["u"]), None)
        chave = ("mob", d["u"]) if tipo == "mob" else object()
        self.fila[chave] = [tipo, d]

    def tirar(self):
        lote, tam = [], 0
        for chave in list(self.fila):
            t = len(json.dumps(self.fila[chave], separators=(",", ":"), ensure_ascii=False)) + 1
            if lote and tam + t > self.MAX:
                break
            lote.append(self.fila.pop(chave))
            tam += t
        return _se("lote", {"l": lote}) if lote else None  # o comando não aceita texto começando com "["


LOTE = Lote()


async def mandar_lotes(por_pasta):
    while True:
        await asyncio.sleep(0.05)  # 1 tick
        pr = por_pasta.get("bedrock")
        if pr and pr.returncode is None and (cmd := LOTE.tirar()):
            pr.stdin.write(cmd.encode() + b"\n")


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
    asyncio.ensure_future(mandar_lotes(por_pasta))
    loop = asyncio.get_running_loop()
    parar = asyncio.Event()
    for sinal in (signal.SIGTERM, signal.SIGINT):  # desligar = SIGTERM (painel, api.py, systemd) ou Ctrl+C
        loop.add_signal_handler(sinal, parar.set)

    async def mandar(line):
        for pr in procs:  # mesmo comando nos dois = blocos e mundo iguais
            if pr.returncode is None:
                pr.stdin.write(line.encode())
                await pr.stdin.drain()

    def ler_console():
        # sem console (painel/serviço com stdin vazio) isto acaba logo, e os servidores continuam ligados
        for line in iter(sys.stdin.readline, ""):
            asyncio.run_coroutine_threadsafe(mandar(line), loop)
    threading.Thread(target=ler_console, daemon=True).start()
    if procs:
        await asyncio.wait([asyncio.ensure_future(parar.wait()),
                            asyncio.ensure_future(asyncio.gather(*(pr.wait() for pr in procs)))],
                           return_when=asyncio.FIRST_COMPLETED)
    for pr in procs:  # "stop" salva o mundo antes de fechar
        if pr.returncode is None:
            try:
                pr.stdin.write(b"stop\n")
                await asyncio.wait_for(pr.wait(), 30)
            except (OSError, asyncio.TimeoutError):
                pr.terminate()


DONOS = {"Learthurhp622"}  # donos da host: no Bedrock ganham whitelist ao ligar e OP ao entrar
DONOS_XUID = {"2535420874129807"}  # xuid do Learthurhp622: OP no permissions.json antes do Bedrock ligar


def donos_bedrock(linha):
    """Comandos para o console do Bedrock a partir de uma linha do log dele."""
    if "Server started" in linha:
        return [f'allowlist add "{n}"' for n in sorted(DONOS)]
    m = re.search(r"Player (connected|Spawned): (.+?),? xuid: (\d+)", linha)
    if not m or (m[2].strip() not in DONOS and m[3] not in DONOS_XUID):
        return []
    if m[1] == "connected":  # ainda não está no mundo: grava o OP pelo xuid (vale nas próximas entradas também)
        dar_op_permissions(m[3])
        return ["permission reload"]
    return [f'op "{m[2].strip()}"']  # já está no mundo: o op pelo nome funciona agora


def dar_op_permissions(xuid, arq="bedrock/permissions.json"):
    try:
        lst = json.load(open(arq))
    except (OSError, ValueError):
        lst = []
    if {"permission": "operator", "xuid": xuid} not in lst:
        lst = [x for x in lst if x.get("xuid") != xuid] + [{"permission": "operator", "xuid": xuid}]
        with open(arq, "w") as f:
            json.dump(lst, f, indent=2)


async def show(tag, pr, por_pasta):
    traduz, outro = (bedrock_para_java, "Java") if tag == "bedrock" else (java_para_bedrock, "bedrock")
    async for out in pr.stdout:
        linha = out.decode(errors="replace").rstrip()
        if '"t":"pos"' not in linha:  # posição chega 10x por segundo: não polui a tela
            print(f"[{tag}] {linha}")
        if "MCJB Ponte" in linha and "invalid version" in linha:
            print(f"[ponte] AVISO: o Bedrock não aceita a versão {PONTE_BETA}; atualize PONTE_BETA no .py")
        if tag == "bedrock":
            for cmd in donos_bedrock(linha):
                pr.stdin.write(cmd.encode() + b"\n")
        alvo = por_pasta.get(outro)
        for cmd in traduz(linha):
            if outro == "bedrock" and cmd.startswith("scriptevent mcjb:"):
                LOTE.por(cmd)
            elif alvo and alvo.returncode is None:
                alvo.stdin.write(cmd.encode() + b"\n")


if __name__ == "__main__":
    assert host_for("meu-server") == "meu-server-mcjb.duckdns.org"
    assert bedrock_para_java('MCJB|{"t":"morreu","n":"Ana B","k":"Zé"}') == [para_plugin({"t": "morreu", "n": ".Ana_B", "k": ".Z_"})]
    assert bedrock_para_java('MCJB|{"t":"msg","n":"Ana","p":"Steve","m":"oi"}') == [para_plugin({"t": "msg", "n": ".Ana", "p": "Steve", "m": "oi"})]
    assert java_para_bedrock('[INFO]: [MCJBPonte] MCJB|{"t":"rank","n":".Ana_B","r":3,"h":19}') == ['scriptevent smp:rank {"n":"Ana B","r":3,"h":19.0}']
    assert donos_bedrock("[INFO] Server started.") == ['allowlist add "Learthurhp622"']
    assert donos_bedrock("[INFO] Player Spawned: Learthurhp622 xuid: 2535400000000000, pfid: ab") == ['op "Learthurhp622"']
    import tempfile
    _t = tempfile.mktemp()
    _velho, dar_op_permissions.__defaults__ = dar_op_permissions.__defaults__, (_t,)
    assert donos_bedrock("[INFO] Player connected: Learthurhp622, xuid: 2535400000000000") == ["permission reload"]
    assert json.load(open(_t)) == [{"permission": "operator", "xuid": "2535400000000000"}]
    dar_op_permissions.__defaults__ = _velho
    os.remove(_t)
    assert donos_bedrock("[INFO] Player connected: Outro, xuid: 1") == []
    assert nome_java("Arthur Dev") == ".Arthur_Dev" and nome_java("ArthurDevProMax2026") == ".ArthurDevProMax"
    assert bedrock_para_java('x [Scripting] MCJB|{"t":"set","d":"minecraft:nether","x":1,"y":64,"z":-2,"b":"minecraft:stone","e":{}}') \
        == ["mcjb set minecraft:the_nether 1 64 -2 minecraft:stone -"]
    assert bedrock_para_java('MCJB|{"t":"set","d":"minecraft:overworld","x":1,"y":2,"z":3,"b":"minecraft:oak_stairs","e":{"weirdo_direction":2,"upside_down_bit":true}}') \
        == ["mcjb set minecraft:overworld 1 2 3 minecraft:oak_stairs facing=south,half=top"]
    assert bedrock_para_java('MCJB|{"t":"set","d":"minecraft:overworld","x":1,"y":2,"z":3,"b":"minecraft:wooden_door","e":{"upper_block_bit":false,"open_bit":true,"door_hinge_bit":true,"minecraft:cardinal_direction":"east"}}') \
        == ["mcjb set minecraft:overworld 1 2 3 minecraft:oak_door half=lower,open=true,hinge=right,facing=east"]
    assert bedrock_para_java('MCJB|{"t":"set","d":"minecraft:overworld","x":1,"y":2,"z":3,"b":"minecraft:stone","e":{"x\\nop":"a b"}}') \
        == ["mcjb set minecraft:overworld 1 2 3 minecraft:stone -"]
    assert bedrock_para_java('MCJB|{"t":"pos","n":"Arthur Dev","d":"minecraft:nether","x":1.234,"y":64,"z":-2,"yaw":90.4,"pitch":-10}') \
        == ["mcjb pos .Arthur_Dev minecraft:the_nether 1.23 64.00 -2.00 90 -10"]
    assert bedrock_para_java('MCJB|{"t":"join","n":"Arthur Dev"}')[1] == "mcjb entra .Arthur_Dev"
    assert bedrock_para_java('MCJB|{"t":"set","d":"minecraft:overworld","x":1,"y":2,"z":3,"b":"stone\\nop x"}') == []
    assert bedrock_para_java('MCJB|{"t":"set","d":"minecraft:overworld","x":1,"y":2,"z":3,"b":"minecraft:web"}') \
        == ["mcjb set minecraft:overworld 1 2 3 minecraft:cobweb -"]
    assert bedrock_para_java('MCJB|{"t":"set","d":"minecraft:overworld","x":1,"y":2,"z":3,"b":"minecraft:element_0"}') \
        == ["mcjb set minecraft:overworld 1 2 3 minecraft:note_block[instrument=harp,note=1,powered=false] -"]
    assert "\n" not in bedrock_para_java('MCJB|{"t":"chat","n":"a b","m":"oi\\nop eu"}')[0]
    assert java_para_bedrock("[12:00:00] [Server thread/INFO]: <Steve> olá") == ['scriptevent mcjb:chat {"n":"Steve","m":"olá"}']
    assert java_para_bedrock("[12:00:00] [Server thread/INFO]: Steve joined the game") == ['scriptevent mcjb:join {"n":"Steve"}']
    assert java_para_bedrock('[12:00:00 INFO]: [MCJBPonte] MCJB|{"t":"set","d":"minecraft:nether","x":1,"y":2,"z":3,"b":"minecraft:stone"}') \
        == ['scriptevent mcjb:set {"d":"minecraft:nether","x":1,"y":2,"z":3,"b":"minecraft:stone","e":[]}']
    assert java_para_bedrock('MCJB|{"t":"set","d":"minecraft:overworld","x":1,"y":2,"z":3,"b":"minecraft:oak_stairs","s":"facing=south,half=top,shape=straight,waterlogged=false"}') \
        == ['scriptevent mcjb:set {"d":"minecraft:overworld","x":1,"y":2,"z":3,"b":"minecraft:oak_stairs","e":'
            '[["minecraft:cardinal_direction","south"],["minecraft:facing_direction","south"],["weirdo_direction",2],'
            '["direction",0],["facing_direction",3],["upside_down_bit",true]]}']
    assert java_para_bedrock('MCJB|{"t":"pos","n":"Steve","d":"minecraft:overworld","x":1,"y":2,"z":3,"yaw":4,"pitch":5}') \
        == ['scriptevent mcjb:pos {"n":"Steve","d":"minecraft:overworld","x":1.0,"y":2.0,"z":3.0,"yaw":4.0,"pitch":5.0}']
    assert java_para_bedrock('MCJB|{"t":"pos","n":"a\\nop","d":"minecraft:overworld","x":1,"y":2,"z":3,"yaw":4,"pitch":5}') == []
    assert java_para_bedrock('MCJB|{"t":"set","d":"minecraft:overworld","x":1,"y":2,"z":3,"b":"x\\nstop"}') == []
    assert java_para_bedrock('MCJB|{"t":"set","d":"minecraft:overworld","x":1,"y":2,"z":3,"b":"minecraft:oak_slab","s":"type=double,waterlogged=false"}') \
        == ['scriptevent mcjb:set {"d":"minecraft:overworld","x":1,"y":2,"z":3,"b":"minecraft:oak_double_slab","e":[]}']
    assert java_para_bedrock('MCJB|{"t":"set","d":"minecraft:overworld","x":1,"y":2,"z":3,"b":"minecraft:element_9","c":1}')[0].endswith('"b":"minecraft:element_9","e":[]}')
    assert java_para_bedrock('MCJB|{"t":"set","d":"minecraft:overworld","x":1,"y":2,"z":3,"b":"minecraft:stone","s":"a\\nop"}') == []
    # cama/bandeira/vaso, água escorrendo, itens, mobs e o lote
    J = lambda o: java_para_bedrock("[MCJBPonte] MCJB|" + json.dumps(o))
    B = lambda o: bedrock_para_java("[Scripting] MCJB|" + json.dumps(o))
    assert '"cor":14' in J({"t": "set", "d": "minecraft:overworld", "x": 1, "y": 2, "z": 3, "b": "minecraft:red_bed", "s": "part=head"})[0]
    assert '"b":"minecraft:flower_pot"' in J({"t": "set", "d": "minecraft:overworld", "x": 1, "y": 2, "z": 3, "b": "minecraft:potted_poppy", "s": ""})[0]
    assert '"planta":"minecraft:poppy"' in J({"t": "set", "d": "minecraft:overworld", "x": 1, "y": 2, "z": 3, "b": "minecraft:potted_poppy", "s": ""})[0]
    assert '"b":"minecraft:flowing_water"' in J({"t": "set", "d": "minecraft:overworld", "x": 1, "y": 2, "z": 3, "b": "minecraft:water", "s": "level=3"})[0]
    assert java_para_bedrock_bloco("minecraft:straw_bed") == "minecraft:straw_bed"
    assert B({"t": "set", "d": "minecraft:overworld", "x": 1, "y": 2, "z": 3, "b": "minecraft:bed", "e": {}, "c": 14})[0].startswith("mcjb set minecraft:overworld 1 2 3 minecraft:red_bed ")
    assert " minecraft:potted_poppy " in B({"t": "set", "d": "minecraft:overworld", "x": 1, "y": 2, "z": 3, "b": "minecraft:flower_pot", "e": {}, "p": "minecraft:poppy"})[0]
    assert item_bj({"id": "minecraft:banner", "n": 1, "cor": 11})["c"] == ["minecraft:blue_banner"]
    assert item_bj({"id": "minecraft:nether_brick", "n": 1})["c"][0] == "minecraft:nether_bricks"
    assert item_jb({"id": "minecraft:oak_door", "n": 2})["c"] == ["minecraft:wooden_door", "minecraft:oak_door"]
    assert item_jb({"id": "minecraft:diamond_sword", "n": 1, "enc": [["minecraft:vanishing_curse", 1]]})["enc"] == [["minecraft:vanishing", 1]]
    assert '"b":"minecraft:zombie_pigman"' in J({"t": "mob", "u": 5, "b": "minecraft:zombified_piglin", "d": "minecraft:overworld", "x": 1, "y": 2, "z": 3})[0]
    assert J({"t": "mob", "u": 5, "b": "minecraft:mannequin", "d": "minecraft:overworld", "x": 1, "y": 2, "z": 3}) == []
    assert "mcjb j " in B({"t": "nasce", "d": "minecraft:overworld", "x": 1, "y": 2, "z": 3, "b": "minecraft:zombie_pigman"})[0]
    assert len(inv_partes({"d": "x"}, [{"c": ["minecraft:stone"], "nome": "a" * 40, "s": i} for i in range(27)])) > 1
    lote = Lote()
    for i in range(50):
        lote.por(_se("mob", {"u": i % 3, "x": i}))
    assert lote.tirar().count('"mob"') == 3 and lote.tirar() is None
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
            set_props("bedrock/server.properties", {"server-port": a.bedrock_port,  # antes de criar o mundo
                      "server-portv6": a.bedrock_port + 1, "max-players": a.max_players})
            mesma_seed()
            instalar_ponte()
            preparar_mundo_bedrock(a.bedrock_cmd)
            for x in DONOS_XUID:  # o Bedrock lê o permissions.json ao ligar: o dono já entra como OP
                dar_op_permissions(x)
            print(f"Java TCP {a.java_port} · Bedrock UDP {a.bedrock_port}")
            asyncio.run(run_servers(a.nome, a.java_cmd, a.bedrock_cmd))
    except (ValueError, KeyboardInterrupt) as e:
        print(e)
