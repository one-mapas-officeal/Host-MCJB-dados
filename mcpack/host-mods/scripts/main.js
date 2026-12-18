// host-mods (Bedrock): lobby, barra de netherita "Servidores" e volta para o lobby ao morrer sem cama.
// O Bedrock não cria dimensão nova: o lobby é uma ilha no céu, longe de tudo, no mundo normal.
// Quem está no lobby ganha a tag mcjb_fora e a ponte (bedrock on java.py) não mostra ele no Java.
import { world, system, ItemStack, ItemLockMode } from "@minecraft/server";
import { ActionFormData } from "@minecraft/server-ui";
import { transferPlayer } from "@minecraft/server-admin";
import { http } from "@minecraft/server-net";

const ITEM = "minecraft:netherite_ingot", NOME = "§5Servidores";
const VPS = "51.161.105.250";  // shortcut: todos os servidores da Host ficam nesta VPS; mude aqui se trocar de VPS
const API = "http://127.0.0.1:8080/api/servers";
const L = { x: 100000, y: 200, z: 100000 }, R = 10;  // centro e raio da ilha do lobby
const FORA = "mcjb_fora";
const mundo = () => world.getDimension("overworld");
const cmd = (c) => { try { return mundo().runCommand(c).successCount > 0; } catch { return false; } };

// ---------- ilha do lobby ----------
system.runTimeout(() => cmd(`tickingarea add circle ${L.x} ${L.y} ${L.z} 1 mcjb_lobby true`), 20);
const construir = system.runInterval(() => {
  if (world.getDynamicProperty("hm_lobby")) return system.clearRun(construir);
  try { if (!mundo().getBlock(L)) return; } catch { return; }  // chunk ainda não carregou
  const a = L.x - R, b = L.x + R, c = L.z - R, d = L.z + R, y = L.y;
  cmd(`fill ${a} ${y} ${c} ${b} ${y} ${d} quartz_block`);
  cmd(`fill ${a - 1} ${y + 1} ${c - 1} ${b + 1} ${y + 3} ${c - 1} barrier`);
  cmd(`fill ${a - 1} ${y + 1} ${d + 1} ${b + 1} ${y + 3} ${d + 1} barrier`);
  cmd(`fill ${a - 1} ${y + 1} ${c} ${a - 1} ${y + 3} ${d} barrier`);
  cmd(`fill ${b + 1} ${y + 1} ${c} ${b + 1} ${y + 3} ${d} barrier`);
  world.setDynamicProperty("hm_lobby", true);
}, 40);

function irLobby(p) {
  p.addTag(FORA);
  p.teleport({ x: L.x + 0.5, y: L.y + 1, z: L.z + 0.5 }, { dimension: mundo() });
  try { p.runCommand("gamemode adventure @s"); } catch { }
}

function irSurvival(p) {
  p.removeTag(FORA);
  try { p.runCommand("gamemode survival @s"); } catch { }
  const cama = p.getSpawnPoint();
  if (cama) return p.teleport(cama, { dimension: cama.dimension });
  const s = world.getDefaultSpawnLocation();
  p.teleport({ x: s.x + 0.5, y: 200, z: s.z + 0.5 }, { dimension: mundo() });
  system.runTimeout(() => {  // depois que o chunk carregar, desce até o chão
    try {
      const chao = mundo().getTopmostBlock({ x: s.x, z: s.z });
      if (chao) p.teleport({ x: s.x + 0.5, y: chao.location.y + 1, z: s.z + 0.5 }, { dimension: mundo() });
    } catch { }
  }, 10);
}

// ---------- o item ----------
const ehItem = (it) => it?.typeId === ITEM && it.nameTag === NOME;
function darItem(p) {
  const inv = p.getComponent("minecraft:inventory").container;
  for (let i = 0; i < inv.size; i++) if (ehItem(inv.getItem(i))) return;
  const it = new ItemStack(ITEM, 1);
  it.nameTag = NOME;
  it.setLore(["§7Use para escolher um servidor"]);
  it.lockMode = ItemLockMode.inventory;  // não larga nem põe em baú
  it.keepOnDeath = true;
  inv.addItem(it);
}

world.afterEvents.playerSpawn.subscribe((e) => {
  const p = e.player;
  system.runTimeout(() => {
    try {
      darItem(p);
      if (e.initialSpawn || !p.getSpawnPoint()) irLobby(p);  // morreu sem cama: volta para o lobby
    } catch { }
  }, 10);
});

world.beforeEvents.entityHurt.subscribe((e) => {  // no lobby ninguém se machuca
  if (e.hurtEntity.typeId === "minecraft:player" && e.hurtEntity.hasTag(FORA)) e.cancel = true;
});

world.afterEvents.itemUse.subscribe((e) => {
  if (e.source?.typeId === "minecraft:player" && ehItem(e.itemStack)) system.run(() => menu(e.source));
});

async function servidores() {
  try {
    const r = await http.get(API);
    return r.status === 200 ? JSON.parse(r.body).servidores ?? [] : [];
  } catch { return []; }
}

async function menu(p) {
  const lista = await servidores();
  const f = new ActionFormData().title("Servidores").body("Escolha onde jogar")
    .button("§2Survival\n§8com a Tool MCJB").button("§5Lobby");
  lista.forEach((s) => f.button(`${s.online ? "§a●" : "§c●"} §r${s.name}\n§8${s.max_players} jogadores`));
  let r;
  try { r = await f.show(p); } catch { return; }
  if (r.canceled) return;
  if (r.selection === 0) return irSurvival(p);
  if (r.selection === 1) return irLobby(p);
  const s = lista[r.selection - 2];
  if (!s) return;
  p.sendMessage(`§eIndo para ${s.name}...`);
  try { transferPlayer(p, { hostname: VPS, port: s.bedrock_port }); }
  catch { p.sendMessage(`§cNão deu para ir para ${s.name}. Entre por ${s.endereco} porta ${s.bedrock_port}`); }
}
