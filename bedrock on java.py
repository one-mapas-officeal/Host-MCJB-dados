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
PONTE_VERSAO = [1, 5, 0]  # mesma versão do plugin Java (ponte-java/plugin.yml)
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
    with open(mundo + "/world_behavior_packs.json", "w") as f:
        json.dump([{"pack_id": PONTE_MANIFEST["header"]["uuid"], "version": PONTE_VERSAO}], f)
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
