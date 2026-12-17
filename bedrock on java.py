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
import argparse, asyncio, base64, io, json, os, platform, random, re, shlex, signal, struct, subprocess, sys, threading, urllib.request, zipfile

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
PONTE_VERSAO = [1, 6, 0]  # mesma versão do plugin Java (ponte-java/plugin.yml)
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


# ---------- pacote MCJB-dominus-smp: os plugins do Java para quem joga no Bedrock ----------
SMP_MANIFEST = {
    "format_version": 2,
    "header": {"name": "MCJB dominus-smp", "description": "SlashString, InstaSmelt, InstantBrew, SMPCore e RankedSMPX no Bedrock",
               "uuid": "64882a88-4fb9-4fc2-a3bb-d5eea5e5d481", "version": PONTE_VERSAO, "min_engine_version": [1, 21, 0]},
    "modules": [{"type": "script", "language": "javascript", "entry": "scripts/main.js",
                 "uuid": "70b97a4b-21e1-4f08-9bcc-e4c5e79f5767", "version": PONTE_VERSAO}],
    "dependencies": [{"module_name": "@minecraft/server", "version": PONTE_BETA}],
}
_MADEIRAS = ["oak", "spruce", "birch", "jungle", "acacia", "dark_oak", "mangrove", "cherry", "pale_oak"]
SMP_ASSA = {  # InstaSmelt: entrada -> [saída, "m" (alto-forno) / "f" (defumador) / "" (só fornalha)]
    **{o: [i, "m"] for o, i in {"iron_ore": "iron_ingot", "deepslate_iron_ore": "iron_ingot", "raw_iron": "iron_ingot",
        "gold_ore": "gold_ingot", "deepslate_gold_ore": "gold_ingot", "nether_gold_ore": "gold_ingot", "raw_gold": "gold_ingot",
        "copper_ore": "copper_ingot", "deepslate_copper_ore": "copper_ingot", "raw_copper": "copper_ingot",
        "coal_ore": "coal", "deepslate_coal_ore": "coal", "diamond_ore": "diamond", "deepslate_diamond_ore": "diamond",
        "emerald_ore": "emerald", "deepslate_emerald_ore": "emerald", "lapis_ore": "lapis_lazuli",
        "deepslate_lapis_ore": "lapis_lazuli", "redstone_ore": "redstone", "deepslate_redstone_ore": "redstone",
        "quartz_ore": "quartz", "ancient_debris": "netherite_scrap"}.items()},
    **{c: [a, "f"] for c, a in {"beef": "cooked_beef", "porkchop": "cooked_porkchop", "chicken": "cooked_chicken",
        "mutton": "cooked_mutton", "rabbit": "cooked_rabbit", "cod": "cooked_cod", "salmon": "cooked_salmon",
        "potato": "baked_potato", "kelp": "dried_kelp"}.items()},
    **{e: [s, ""] for e, s in {"sand": "glass", "red_sand": "glass", "cobblestone": "stone", "stone": "smooth_stone",
        "cobbled_deepslate": "deepslate", "clay_ball": "brick", "clay": "hardened_clay", "netherrack": "netherbrick",
        "cactus": "green_dye", "sea_pickle": "lime_dye", "wet_sponge": "sponge", "chorus_fruit": "popped_chorus_fruit",
        "sandstone": "smooth_sandstone", "red_sandstone": "smooth_red_sandstone", "quartz_block": "smooth_quartz",
        "basalt": "smooth_basalt", "stone_bricks": "cracked_stone_bricks", "nether_brick": "cracked_nether_bricks",
        "polished_blackstone_bricks": "cracked_polished_blackstone_bricks", "deepslate_bricks": "cracked_deepslate_bricks",
        "deepslate_tiles": "cracked_deepslate_tiles", "resin_clump": "resin_brick",
        **{f"{p}{w}_{t}": "charcoal" for w in _MADEIRAS for p in ("", "stripped_") for t in ("log", "wood")}}.items()},
}
SMP_QUEIMA = {"coal": 8, "charcoal": 8, "coal_block": 80, "lava_bucket": 100, "blaze_rod": 12, "dried_kelp_block": 20,
              "stick": 0.5, "bamboo": 0.25, **{f"{w}_planks": 1.5 for w in _MADEIRAS + ["bamboo"]}}
SMP_JS = r"""import { world, system, ItemStack, Potions, CommandPermissionLevel, CustomCommandParamType, CustomCommandStatus } from "@minecraft/server";
// MCJB dominus-smp: o que os plugins do Java fazem, para quem joga no Bedrock (SlashString, InstaSmelt,
// InstantBrew, SMPCore: teleporte/mensagens/um dorme/admin, RankedSMPX junto com o Java pela ponte)
const send = (o) => console.warn("MCJB|" + JSON.stringify(o));
const ler = (alvo, k, padrao) => { try { return JSON.parse(alvo.getDynamicProperty(k) ?? "null") ?? padrao; } catch { return padrao; } };
const gravar = (alvo, k, v) => alvo.setDynamicProperty(k, JSON.stringify(v));
const jogador = (nome) => world.getPlayers().find((p) => p.name.toLowerCase() === String(nome).toLowerCase());
const lugar = (p) => ({ d: p.dimension.id, x: p.location.x, y: p.location.y, z: p.location.z });
const ULTIMO = new Map(), TPA = new Map(), RESPONDER = new Map(), RANKS = new Map(), ESPERA = new Map();

function ir(p, l, aviso) {
  ULTIMO.set(p.name, lugar(p));  // para o /back
  p.teleport({ x: l.x, y: l.y, z: l.z }, { dimension: world.getDimension(l.d) });
  if (aviso) p.sendMessage(aviso);
}

// ---------- comandos (o jogador digita /string, /home...; o nome completo é /mcjb:string) ----------
const COMANDOS = {
  string: ["Ganha 64 linhas (de 5 em 5 minutos)", [], [], false, (p) => {
    const falta = (ESPERA.get(p.name) ?? 0) - Date.now();
    if (falta > 0) return p.sendMessage(`§cEspere ${Math.ceil(falta / 1000)} s para usar /string de novo`);
    ESPERA.set(p.name, Date.now() + 300000);
    const sobra = p.getComponent("minecraft:inventory").container.addItem(new ItemStack("minecraft:string", 64));
    if (sobra) p.dimension.spawnItem(sobra, p.location);  // inventário cheio: cai no chão
    p.sendMessage("§aVocê ganhou 64 linhas");
  }],
  sethome: ["Salva uma casa aqui", [], [["nome", "String"]], false, (p, nome = "casa") => {
    const casas = ler(p, "casas", {});
    if (!(nome in casas) && Object.keys(casas).length >= 3) return p.sendMessage("§cMáximo de 3 casas: use /delhome");
    casas[nome] = lugar(p);
    gravar(p, "casas", casas);
    p.sendMessage(`§aCasa "${nome}" salva`);
  }],
  home: ["Vai para uma casa", [], [["nome", "String"]], false, (p, nome = "casa") => {
    const c = ler(p, "casas", {})[nome];
    if (!c) return p.sendMessage(`§cCasa "${nome}" não existe. Suas casas: ${Object.keys(ler(p, "casas", {})).join(", ") || "nenhuma"}`);
    ir(p, c, `§aIndo para "${nome}"`);
  }],
  delhome: ["Apaga uma casa", [["nome", "String"]], [], false, (p, nome) => {
    const casas = ler(p, "casas", {});
    delete casas[nome];
    gravar(p, "casas", casas);
    p.sendMessage(`§aCasa "${nome}" apagada`);
  }],
  tpa: ["Pede para ir até outro jogador", [["jogador", "String"]], [], false, (p, nome) => {
    const alvo = jogador(nome);
    if (!alvo || alvo === p) return p.sendMessage("§cJogador não está no Bedrock");
    TPA.set(alvo.name, { de: p.name, ate: Date.now() + 60000 });
    alvo.sendMessage(`§e${p.name} quer ir até você: /tpaccept ou /tpdeny (60 s)`);
    p.sendMessage(`§aPedido enviado para ${alvo.name}`);
  }],
  tpaccept: ["Aceita o pedido de /tpa", [], [], false, (p) => {
    const t = TPA.get(p.name), de = t && t.ate > Date.now() ? jogador(t.de) : undefined;
    TPA.delete(p.name);
    if (!de) return p.sendMessage("§cNenhum pedido de /tpa");
    ir(de, lugar(p), `§a${p.name} aceitou`);
  }],
  tpdeny: ["Recusa o pedido de /tpa", [], [], false, (p) => {
    const t = TPA.get(p.name);
    TPA.delete(p.name);
    jogador(t?.de)?.sendMessage(`§c${p.name} recusou`);
  }],
  rtp: ["Teleporte aleatório (até 5000 blocos)", [], [], false, (p) => {
    if (p.dimension.id !== "minecraft:overworld") return p.sendMessage("§cSó no mundo normal");
    const a = Math.random() * 2 * Math.PI, r = 500 + Math.random() * 4500;
    const x = Math.round(Math.cos(a) * r), z = Math.round(Math.sin(a) * r);
    ULTIMO.set(p.name, lugar(p));
    p.teleport({ x: x + 0.5, y: 200, z: z + 0.5 });
    p.addEffect("slow_falling", 200, { showParticles: false });
    let tentativas = 0;
    const id = system.runInterval(() => {  // espera a área carregar para achar o chão
      const topo = p.isValid ? p.dimension.getTopmostBlock({ x, z }) : undefined;
      if (topo || ++tentativas > 20) {
        system.clearRun(id);
        if (topo) p.teleport({ x: x + 0.5, y: topo.location.y + 1, z: z + 0.5 });
        p.sendMessage(`§aVocê foi para ${x} ${z}`);
      }
    }, 10);
  }],
  back: ["Volta para onde estava (antes do teleporte ou da morte)", [], [], false, (p) => {
    const l = ULTIMO.get(p.name);
    if (!l) return p.sendMessage("§cNada para voltar");
    ir(p, l, "§aVoltando");
  }],
  dm: ["Mensagem privada (Bedrock ou Java): /dm jogador \"texto\"", [["jogador", "String"], ["texto", "String"]], [], false, (p, nome, texto) => msg(p, nome, texto)],
  r: ["Responde a última mensagem privada", [["texto", "String"]], [], false, (p, texto) => {
    const nome = RESPONDER.get(p.name);
    if (!nome) return p.sendMessage("§cNinguém para responder");
    msg(p, nome, texto);
  }],
  rank: ["Mostra seu rank (RankedSMPX)", [], [], false, (p) => {
    const r = RANKS.get(p.name);
    p.sendMessage(r?.r ? `§6Seu rank: #${r.r} (${r.h} corações)` : "§7Você está sem rank");
  }],
  heal: ["Cura (admin)", [], [["jogador", "String"]], true, (p, nome) => {
    const alvo = nome ? jogador(nome) : p;
    if (!alvo) return p.sendMessage("§cJogador não está no Bedrock");
    alvo.getComponent("minecraft:health").resetToMaxValue();
    alvo.extinguishFire();
    p.sendMessage(`§a${alvo.name} curado`);
  }],
  feed: ["Tira a fome (admin)", [], [["jogador", "String"]], true, (p, nome) => {
    const alvo = nome ? jogador(nome) : p;
    if (!alvo) return p.sendMessage("§cJogador não está no Bedrock");
    alvo.addEffect("saturation", 20, { amplifier: 20, showParticles: false });
    p.sendMessage(`§a${alvo.name} alimentado`);
  }],
  invsee: ["Mostra o inventário de alguém (admin)", [["jogador", "String"]], [], true, (p, nome) => {
    const alvo = jogador(nome);
    if (!alvo) return p.sendMessage("§cJogador não está no Bedrock");
    const inv = alvo.getComponent("minecraft:inventory").container, itens = [];
    for (let i = 0; i < inv.size; i++) {
      const it = inv.getItem(i);
      if (it) itens.push(`${i}: ${it.typeId.replace("minecraft:", "")} x${it.amount}`);
    }
    p.sendMessage(`§e${alvo.name}: §r${itens.join(", ") || "vazio"}`);
  }],
  vanish: ["Fica invisível (admin)", [], [], true, (p) => {
    const vai = !p.hasTag("mcjb_vanish");
    if (vai) {
      p.addTag("mcjb_vanish");
      p.addEffect("invisibility", 20000000, { showParticles: false });
    } else {
      p.removeTag("mcjb_vanish");
      p.removeEffect("invisibility");
    }
    nomeComRank(p);
    p.sendMessage(vai ? "§aVocê sumiu" : "§aVocê voltou a aparecer");
  }],
};

function msg(p, nome, texto) {
  texto = String(texto).slice(0, 256);
  const alvo = jogador(nome);
  if (alvo) {
    alvo.sendMessage(`§d${p.name} -> você: §r${texto}`);
    RESPONDER.set(alvo.name, p.name);
  } else {
    send({ t: "msg", n: p.name, p: nome, m: texto });  // não está no Bedrock: a ponte entrega no Java
  }
  RESPONDER.set(p.name, nome);
  p.sendMessage(`§dvocê -> ${nome}: §r${texto}`);
}

system.beforeEvents.startup.subscribe(({ customCommandRegistry }) => {
  for (const [nome, [description, obrig, opc, admin, fn]] of Object.entries(COMANDOS)) {
    const params = (l) => l.map(([name, type]) => ({ name, type: CustomCommandParamType[type] }));
    customCommandRegistry.registerCommand({
      name: "mcjb:" + nome, description, cheatsRequired: false,
      permissionLevel: admin ? CommandPermissionLevel.GameDirectors : CommandPermissionLevel.Any,
      mandatoryParameters: params(obrig), optionalParameters: params(opc),
    }, (origem, ...args) => {
      const p = origem.sourceEntity;
      if (p?.typeId !== "minecraft:player") return { status: CustomCommandStatus.Failure, message: "Só jogadores" };
      system.run(() => fn(p, ...args));  // o comando roda em modo só leitura: a ação vem no próximo tick
      return { status: CustomCommandStatus.Success };
    });
  }
});

// ---------- SMPCore: um jogador dormindo pula a noite ----------
world.afterEvents.worldLoad.subscribe(() => { world.gameRules.playersSleepingPercentage = 0; });

// ---------- RankedSMPX junto com o Java: o rank vem do Java pela ponte ----------
function nomeComRank(p) {
  const r = RANKS.get(p.name)?.r;
  p.nameTag = p.hasTag("mcjb_vanish") ? "" : r ? `§6#${r}§r ${p.name}` : p.name;
}
function vidaDoRank(p) {  // corações extras do rank = Vida Extra (cada nível dá 2 corações)
  const h = RANKS.get(p.name)?.h ?? 10, nivel = Math.round((h - 10) / 2);
  if (nivel > 0) p.addEffect("health_boost", 20000000, { amplifier: nivel - 1, showParticles: false });
  else p.removeEffect("health_boost");
}
system.afterEvents.scriptEventReceive.subscribe((e) => {
  if (e.id === "smp:vigiar") {  // admin (ou teste) liga o InstaSmelt/InstantBrew num bloco: {"d":..,"x":..,"y":..,"z":..}
    const d = JSON.parse(e.message), b = world.getDimension(d.d).getBlock(d);
    if (b) lembrar(b);
    return;
  }
  if (e.id !== "smp:rank") return;
  const d = JSON.parse(e.message), p = jogador(d.n), antes = RANKS.get(d.n);
  RANKS.set(d.n, { r: d.r, h: d.h });
  if (!p) return;
  nomeComRank(p);
  if (antes?.h !== d.h) vidaDoRank(p);
  if (antes && antes.r !== d.r) p.sendMessage(d.r ? `§6Seu rank agora é #${d.r}` : "§cVocê perdeu seu rank");
});
world.afterEvents.playerSpawn.subscribe(({ player }) => { nomeComRank(player); vidaDoRank(player); });
world.afterEvents.entityDie.subscribe(({ deadEntity: p, damageSource }) => {
  ULTIMO.set(p.name, lugar(p));
  const k = damageSource.damagingEntity;
  send({ t: "morreu", n: p.name, ...(k?.typeId === "minecraft:player" ? { k: k.name } : {}) });
}, { entityTypes: ["minecraft:player"] });

// ---------- InstaSmelt: fornalha, alto-forno e defumador assam na hora, gastando combustível como no vanilla ----------
const ASSA = __ASSA__;          // entrada -> [saída, "f" comida / "m" minério / ""]
const QUEIMA = __QUEIMA__;      // combustível -> quantos itens assa numa fornalha
const FORNOS = { "minecraft:furnace": 1, "minecraft:lit_furnace": 1, "minecraft:blast_furnace": 2,
  "minecraft:lit_blast_furnace": 2, "minecraft:smoker": 2, "minecraft:lit_smoker": 2 };  // 2 = gasta o dobro
const SUPORTES = ["minecraft:brewing_stand"];
const VIGIAR = new Set(ler(world, "smp:blocos", []));
const chave = (b) => `${b.dimension.id}|${b.x}|${b.y}|${b.z}`;
const lembrar = (b) => {
  if (!(b.typeId in FORNOS) && !SUPORTES.includes(b.typeId)) return;
  if (VIGIAR.size < 2000 && !VIGIAR.has(chave(b))) { VIGIAR.add(chave(b)); gravar(world, "smp:blocos", [...VIGIAR]); }
};
world.afterEvents.playerInteractWithBlock.subscribe(({ block }) => lembrar(block));
world.afterEvents.playerPlaceBlock.subscribe(({ block }) => lembrar(block));
const credito = (k) => world.getDynamicProperty("smp:c:" + k) ?? 0;
const gastar = (k, v) => world.setDynamicProperty("smp:c:" + k, v);

function assar(b, inv, k) {
  const ent = inv.getItem(0), receita = ent && ASSA[ent.typeId];
  if (!receita) return;
  const [saida, tipo] = receita, f = FORNOS[b.typeId];
  if ((b.typeId.includes("blast") && tipo !== "m") || (b.typeId.includes("smoker") && tipo !== "f")) return;
  const out = inv.getItem(2);
  if (out && (out.typeId !== saida || out.amount >= out.maxAmount)) return;
  const quer = Math.min(ent.amount, out ? out.maxAmount - out.amount : 64);
  let c = credito(k);
  // shortcut: a fornalha do jogo acende e puxa o 1º combustível antes do script; esse 1º assa no tempo normal. Para corrigir, ler o tempo de queima (não há API)
  while (c < quer) {  // queima combustível só até dar conta do que vai assar
    const comb = inv.getItem(1), v = comb && QUEIMA[comb.typeId];
    if (!v) break;
    c += v / f;
    if (comb.typeId === "minecraft:lava_bucket") inv.setItem(1, new ItemStack("minecraft:bucket"));
    else if (comb.amount > 1) { comb.amount--; inv.setItem(1, comb); } else inv.setItem(1);
  }
  const n = Math.min(quer, Math.floor(c));
  if (n <= 0) return gastar(k, c);
  gastar(k, c - n);
  if (ent.amount > n) { ent.amount -= n; inv.setItem(0, ent); } else inv.setItem(0);
  if (out) { out.amount += n; inv.setItem(2, out); } else inv.setItem(2, new ItemStack(saida, n));
}

// ---------- InstantBrew: o suporte de poções faz a poção na hora (o pó de blaze o próprio suporte consome) ----------
const BASE = { "minecraft:nether_wart": { water: "awkward" }, "minecraft:fermented_spider_eye": { water: "weakness",
  swiftness: "slowness", leaping: "slowness", long_swiftness: "long_slowness", long_leaping: "long_slowness",
  healing: "harming", poison: "harming", long_poison: "harming", strong_healing: "strong_harming",
  strong_poison: "strong_harming", nightvision: "invisibility", long_nightvision: "long_invisibility" } };
const DO_ESTRANHO = { "minecraft:sugar": "swiftness", "minecraft:rabbit_foot": "leaping", "minecraft:glistering_melon_slice": "healing",
  "minecraft:spider_eye": "poison", "minecraft:pufferfish": "water_breathing", "minecraft:magma_cream": "fire_resistance",
  "minecraft:golden_carrot": "nightvision", "minecraft:blaze_powder": "strength", "minecraft:ghast_tear": "regeneration",
  "minecraft:turtle_helmet": "turtle_master", "minecraft:phantom_membrane": "slow_falling", "minecraft:breeze_rod": "wind_charged",
  "minecraft:slime_block": "oozing", "minecraft:stone": "infested", "minecraft:cobweb": "weaving" };
const LONGOS = new Set(["fire_resistance", "invisibility", "leaping", "nightvision", "poison", "regeneration", "slow_falling",
  "slowness", "strength", "swiftness", "turtle_master", "water_breathing", "weakness"]);
const FORTES = new Set(["harming", "healing", "leaping", "poison", "regeneration", "slowness", "strength", "swiftness", "turtle_master"]);
function novaPocao(ing, efeito, entrega) {  // [efeito, entrega] depois do ingrediente, ou undefined
  if (ing === "minecraft:gunpowder" && entrega === "Consume") return [efeito, "ThrownSplash"];
  if (ing === "minecraft:dragon_breath" && entrega === "ThrownSplash") return [efeito, "ThrownLingering"];
  if (ing === "minecraft:redstone" && LONGOS.has(efeito)) return ["long_" + efeito, entrega];
  if (ing === "minecraft:glowstone_dust" && FORTES.has(efeito)) return ["strong_" + efeito, entrega];
  const e = BASE[ing]?.[efeito] ?? (efeito === "awkward" ? DO_ESTRANHO[ing] : undefined);
  return e && [e, entrega];
}
function preparar(inv, k) {
  const ing = inv.getItem(0);
  if (!ing) return;
  const novas = [];
  for (const s of [1, 2, 3]) {
    const it = inv.getItem(s), pc = it?.getComponent("minecraft:potion");  // guardar o item: sem ele o componente some
    const r = pc && novaPocao(ing.typeId, pc.potionEffectType.id.replace("minecraft:", ""), pc.potionDeliveryType.id);
    if (r) novas.push([s, r]);
  }
  if (!novas.length) return;
  // shortcut: o pó de blaze não é cobrado aqui (o suporte já puxa o pó do slot 4 sozinho na hora), cobrar exigiria ler o combustível interno do suporte
  for (const [s, [e, entrega]] of novas) inv.setItem(s, Potions.resolve("minecraft:" + e, entrega));
  if (ing.amount > 1) { ing.amount--; inv.setItem(0, ing); } else inv.setItem(0);
}

system.runInterval(() => {
  let mudou = false;
  for (const k of VIGIAR) {
    const [d, x, y, z] = k.split("|");
    let b;
    try { b = world.getDimension(d).getBlock({ x: +x, y: +y, z: +z }); } catch { continue; }  // área descarregada
    if (!b) continue;
    const inv = b.getComponent("minecraft:inventory")?.container;
    if (!inv) { VIGIAR.delete(k); world.setDynamicProperty("smp:c:" + k); mudou = true; continue; }  // quebraram
    if (b.typeId in FORNOS) assar(b, inv, k);
    else if (SUPORTES.includes(b.typeId)) preparar(inv, k);
  }
  if (mudou) gravar(world, "smp:blocos", [...VIGIAR]);
}, 4);
"""


def smp_js():
    mc = lambda d: {"minecraft:" + k: ["minecraft:" + v[0], v[1]] if isinstance(v, list) else v for k, v in d.items()}
    return SMP_JS.replace("__ASSA__", json.dumps(mc(SMP_ASSA))).replace("__QUEIMA__", json.dumps(mc(SMP_QUEIMA)))


def smp_mcpack():
    """O pacote MCJB-dominus-smp.mcpack (zip) para instalar à mão, se quiser."""
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(SMP_MANIFEST, indent=1))
        z.writestr("scripts/main.js", smp_js())
    return b.getvalue()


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
    smp = "bedrock/behavior_packs/mcjb_smp"
    os.makedirs(smp + "/scripts", exist_ok=True)
    with open(smp + "/manifest.json", "w") as f:
        json.dump(SMP_MANIFEST, f, indent=1)
    with open(smp + "/scripts/main.js", "w") as f:
        f.write(smp_js())
    with open(mundo + "/world_behavior_packs.json", "w") as f:
        json.dump([{"pack_id": m["header"]["uuid"], "version": PONTE_VERSAO} for m in (PONTE_MANIFEST, SMP_MANIFEST)], f)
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
    assert '"minecraft:raw_iron": ["minecraft:iron_ingot", "m"]' in smp_js() and "__" not in smp_js()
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
