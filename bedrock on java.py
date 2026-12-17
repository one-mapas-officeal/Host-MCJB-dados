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
PONTE_VERSAO = [1, 6, 3]  # mesma versão do plugin Java (ponte-java/plugin.yml)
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
