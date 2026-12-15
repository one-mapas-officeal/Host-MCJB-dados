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
import argparse, asyncio, base64, json, os, platform, random, re, shlex, struct, subprocess, sys, urllib.request, zipfile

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
PONTE_VERSAO = [1, 4, 0]  # mesma versão do plugin Java (ponte-java/plugin.yml)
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
PONTE_JS = r"""import { world, system, BlockPermutation, DisplaySlotId } from "@minecraft/server";
const send = (o) => console.warn("MCJB|" + JSON.stringify(o));
const k = (l) => ({ x: Math.floor(l.x), y: Math.floor(l.y), z: Math.floor(l.z) });

// ---- blocos: manda o bloco como está (tipo + estados) ----
function enviar(dim, l) {
  let b;
  try { b = dim.getBlock(l); } catch { return; }
  if (!b) return;
  send({ t: "set", d: dim.id, ...k(l), b: b.typeId, e: b.permutation.getAllStates() });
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
world.afterEvents.playerPlaceBlock.subscribe((e) =>
  depois(e.dimension, parceiros(e.block.location, e.block.permutation.getAllStates())));
world.afterEvents.playerBreakBlock.subscribe((e) => {
  send({ t: "set", d: e.dimension.id, ...k(e.block.location), b: "minecraft:air", e: {} });
  depois(e.dimension, parceiros(e.block.location, e.brokenBlockPermutation.getAllStates()));
});
world.afterEvents.playerInteractWithBlock.subscribe((e) => {  // porta, alavanca, botão, repetidor...
  const ls = parceiros(e.block.location, e.block.permutation.getAllStates());
  depois(e.block.dimension, ls, 1);
  depois(e.block.dimension, ls, 32);  // o botão volta sozinho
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

// ---- blocos vindos do Java; área não carregada fica na fila ----
const fila = [];
function colocar(d) {
  const dim = world.getDimension(d.d);
  let b;
  try { b = dim.getBlock(d); } catch { }
  if (!b) { if (fila.length < 20000) fila.push(d); return; }
  let perm;
  try { perm = BlockPermutation.resolve(d.b); } catch { return; }  // bloco que não existe aqui
  for (const [n, v] of d.e || []) {
    try { perm = perm.withState(n, v); } catch { }  // estado que este bloco não tem
  }
  try { b.setPermutation(perm); } catch { }
}
system.runInterval(() => fila.splice(0, fila.length).forEach(colocar), 40);

// ---- jogadores: corpo, posição, lista ----
const ultimo = new Map(), corpos = new Map();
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
function corpo(d) {  // jogador do Java aparece no Bedrock como NPC com o nome dele
  const dim = world.getDimension(d.d);
  let c = corpos.get(d.n);
  if (c && (!c.isValid || c.dimension.id !== dim.id)) { try { c.remove(); } catch { } c = undefined; }
  if (!c) {
    try { c = dim.spawnEntity("minecraft:npc", d); } catch { return; }
    c.nameTag = d.n;
    c.addTag("mcjb_corpo");
    corpos.set(d.n, c);
  }
  try { c.teleport(d, { rotation: { x: d.pitch, y: d.yaw } }); } catch { }
}
function tirarCorpo(n) { try { corpos.get(n)?.remove(); } catch { } corpos.delete(n); }
world.afterEvents.entityLoad.subscribe((e) => {  // corpo velho de antes de reiniciar
  if (e.entity.hasTag("mcjb_corpo") && ![...corpos.values()].includes(e.entity)) e.entity.remove();
});
let lista; // scoreboard não pode ser lido na execução inicial
world.afterEvents.worldLoad.subscribe(() => {
  lista = world.scoreboard.getObjective("mcjb_java") ?? world.scoreboard.addObjective("mcjb_java", "§aNo Java");
  lista.getParticipants().forEach((p) => lista.removeParticipant(p));
  world.scoreboard.setObjectiveAtDisplaySlot(DisplaySlotId.Sidebar, { objective: lista });
});

world.afterEvents.playerSpawn.subscribe((e) => {
  if (e.initialSpawn) send({ t: "join", n: e.player.name });
});
world.afterEvents.playerLeave.subscribe((e) => { ultimo.delete(e.playerName); send({ t: "leave", n: e.playerName }); });
world.afterEvents.chatSend.subscribe((e) => send({ t: "chat", n: e.sender.name, m: e.message }));

system.afterEvents.scriptEventReceive.subscribe((e) => {
  if (!e.id.startsWith("mcjb:")) return;
  const d = JSON.parse(e.message);
  if (e.id === "mcjb:chat") world.sendMessage(`§a[Java]§r <${d.n}> ${d.m}`);
  if (e.id === "mcjb:join") { world.sendMessage(`§e${d.n} entrou pelo Java`); lista?.setScore(d.n, 0); }
  if (e.id === "mcjb:leave") { world.sendMessage(`§e${d.n} saiu do Java`); lista?.removeParticipant(d.n); tirarCorpo(d.n); }
  if (e.id === "mcjb:set") colocar(d);
  if (e.id === "mcjb:pos") corpo(d);
});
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
    if re.fullmatch(r"\w+_bed", n):
        return "minecraft:bed"
    if re.fullmatch(r"\w+_wall_banner", n):
        return "minecraft:wall_banner"
    if re.fullmatch(r"\w+_banner", n):
        return "minecraft:standing_banner"
    if n.startswith("potted_"):
        return "minecraft:flower_pot"
    if m := re.fullmatch(r"(\w+)_wall_(head|skull)", n):
        return f"minecraft:{m[1]}_{m[2]}"
    return bloco


def bedrock_para_java_bloco(bloco):
    """Id do Bedrock -> bloco do Java (pode vir com estado, ex. laje dupla ou bloco novo)."""
    if bloco in NOVO_PARA_NOTA:
        return NOVO_PARA_NOTA[bloco]
    n = bloco.removeprefix("minecraft:")
    if n in IGNORAR:
        return None
    if n == "noteblock":
        return estado_nota(0)
    if n in DESRENOMES:
        return "minecraft:" + DESRENOMES[n]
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
            return [tellraw(f"{n} entrou pelo Bedrock", "yellow"), f"mcjb entra {n}"]
        if t == "leave":
            return [tellraw(f"{n} saiu do Bedrock", "yellow"), f"mcjb sai {n}"]
        if t == "pos" and ev.get("d") in DIM_JAVA:
            x, y, z, yaw, pitch = (float(ev[k]) for k in ("x", "y", "z", "yaw", "pitch"))
            return [f"mcjb pos {n} {DIM_JAVA[ev['d']]} {x:.2f} {y:.2f} {z:.2f} {yaw:.0f} {pitch:.0f}"]
        if t == "chat":
            return [tellraw(f"<{n}> {ev['m']}")]
        if t == "set" and ev.get("d") in DIM_JAVA and BLOCO_RE.fullmatch(ev.get("b", "")):
            x, y, z = (int(ev[k]) for k in "xyz")
            bloco = bedrock_para_java_bloco(ev["b"])  # vem da tabela: nome e estado do Java
            if not bloco:
                return []
            extra = ",".join(estados_bedrock_para_java(ev.get("e"))) or "-"
            return [f"mcjb set {DIM_JAVA[ev['d']]} {x} {y} {z} {bloco} {extra}"]
    except (ValueError, KeyError, TypeError):
        pass  # linha estranha: ignora em vez de mandar lixo para o Java
    return []


def java_para_bedrock(linha):
    """Linha do console do Java -> comandos para o Bedrock."""
    if "MCJB|" in linha:  # bloco vindo do plugin MCJBPonte
        try:
            ev = json.loads(linha.split("MCJB|", 1)[1])
            estado = ev.get("s", "")
            if ev.get("t") == "set" and ev.get("d") in DIM_BEDROCK and BLOCO_RE.fullmatch(ev.get("b", "")) \
                    and ESTADO_RE.fullmatch(estado):
                # bloco novo ("c"): o plugin já manda o id do Bedrock; senão traduz o nome do Java
                bloco = ev["b"] if ev.get("c") and ev["b"] in NOVO_PARA_NOTA else java_para_bedrock_bloco(ev["b"], estado)
                if not bloco:
                    return []
                d = {"d": ev["d"], "x": int(ev["x"]), "y": int(ev["y"]), "z": int(ev["z"]), "b": bloco,
                     "e": estados_java_para_bedrock(estado)}
                return ["scriptevent mcjb:set " + json.dumps(d, separators=(",", ":"))]
            if ev.get("t") == "pos" and ev.get("d") in DIM_BEDROCK and re.fullmatch(r"[A-Za-z0-9_]{1,16}", ev.get("n", "")):
                d = {"n": ev["n"], "d": ev["d"], **{k: round(float(ev[k]), 2) for k in ("x", "y", "z", "yaw", "pitch")}}
                return ["scriptevent mcjb:pos " + json.dumps(d, separators=(",", ":"))]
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
        if '"t":"pos"' not in linha:  # posição chega 10x por segundo: não polui a tela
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
    assert java_para_bedrock("[12:00:00] [Server thread/INFO]: <Steve> olá") == ['scriptevent mcjb:chat {"n": "Steve", "m": "olá"}']
    assert java_para_bedrock("[12:00:00] [Server thread/INFO]: Steve joined the game") == ['scriptevent mcjb:join {"n": "Steve"}']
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
            print(f"Java TCP {a.java_port} · Bedrock UDP {a.bedrock_port}")
            asyncio.run(run_servers(a.nome, a.java_cmd, a.bedrock_cmd))
    except (ValueError, KeyboardInterrupt) as e:
        print(e)
