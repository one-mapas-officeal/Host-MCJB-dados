import { world, system, ItemStack, Potions, CommandPermissionLevel, CustomCommandParamType, CustomCommandStatus, ItemLockMode } from "@minecraft/server";
import { ActionFormData, ModalFormData } from "@minecraft/server-ui";
// MCJB dominus-smp: o que os plugins do Java fazem, para quem joga no Bedrock (SlashString, InstaSmelt,
// InstantBrew, SMPCore: teleporte/mensagens/um dorme/admin, RankedSMPX junto com o Java pela ponte,
// Chunky e ClickHappyGhasts)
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
  string: ["Ganha 64 linhas (de 30 em 30 segundos, igual ao Java)", [], [], false, (p) => {
    const falta = (ESPERA.get(p.name) ?? 0) - Date.now();
    if (falta > 0) return p.sendMessage(`§cEspere ${Math.ceil(falta / 1000)} s para usar /string de novo`);
    ESPERA.set(p.name, Date.now() + 30000);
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
  chunky: ["Chunky: gera o mundo do Bedrock em volta de você (admin)", [["raio", "Integer"]], [], true, (p, raio) => chunky(p, raio)],
  chunkyparar: ["Chunky: para a geração (admin)", [], [], true, (p) => { pararChunky(); p.sendMessage("§eChunky parado"); }],
  ghastconfiar: ["ClickHappyGhasts: deixa alguém andar nos seus Happy Ghasts", [["jogador", "String"]], [], false, (p, nome) => {
    const l = ler(world, "ghast_conf_" + p.name, []);
    if (!l.includes(nome.toLowerCase())) l.push(nome.toLowerCase());
    gravar(world, "ghast_conf_" + p.name, l);
    p.sendMessage(`§a${nome} pode andar nos seus Happy Ghasts`);
  }],
  ghasttirar: ["ClickHappyGhasts: tira a confiança de alguém", [["jogador", "String"]], [], false, (p, nome) => {
    gravar(world, "ghast_conf_" + p.name, ler(world, "ghast_conf_" + p.name, []).filter((n) => n !== nome.toLowerCase()));
    p.sendMessage(`§e${nome} não pode mais andar nos seus Happy Ghasts`);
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
const ASSA = {"minecraft:iron_ore": ["minecraft:iron_ingot", "m"], "minecraft:deepslate_iron_ore": ["minecraft:iron_ingot", "m"], "minecraft:raw_iron": ["minecraft:iron_ingot", "m"], "minecraft:gold_ore": ["minecraft:gold_ingot", "m"], "minecraft:deepslate_gold_ore": ["minecraft:gold_ingot", "m"], "minecraft:nether_gold_ore": ["minecraft:gold_ingot", "m"], "minecraft:raw_gold": ["minecraft:gold_ingot", "m"], "minecraft:copper_ore": ["minecraft:copper_ingot", "m"], "minecraft:deepslate_copper_ore": ["minecraft:copper_ingot", "m"], "minecraft:raw_copper": ["minecraft:copper_ingot", "m"], "minecraft:coal_ore": ["minecraft:coal", "m"], "minecraft:deepslate_coal_ore": ["minecraft:coal", "m"], "minecraft:diamond_ore": ["minecraft:diamond", "m"], "minecraft:deepslate_diamond_ore": ["minecraft:diamond", "m"], "minecraft:emerald_ore": ["minecraft:emerald", "m"], "minecraft:deepslate_emerald_ore": ["minecraft:emerald", "m"], "minecraft:lapis_ore": ["minecraft:lapis_lazuli", "m"], "minecraft:deepslate_lapis_ore": ["minecraft:lapis_lazuli", "m"], "minecraft:redstone_ore": ["minecraft:redstone", "m"], "minecraft:deepslate_redstone_ore": ["minecraft:redstone", "m"], "minecraft:quartz_ore": ["minecraft:quartz", "m"], "minecraft:ancient_debris": ["minecraft:netherite_scrap", "m"], "minecraft:beef": ["minecraft:cooked_beef", "f"], "minecraft:porkchop": ["minecraft:cooked_porkchop", "f"], "minecraft:chicken": ["minecraft:cooked_chicken", "f"], "minecraft:mutton": ["minecraft:cooked_mutton", "f"], "minecraft:rabbit": ["minecraft:cooked_rabbit", "f"], "minecraft:cod": ["minecraft:cooked_cod", "f"], "minecraft:salmon": ["minecraft:cooked_salmon", "f"], "minecraft:potato": ["minecraft:baked_potato", "f"], "minecraft:kelp": ["minecraft:dried_kelp", "f"], "minecraft:sand": ["minecraft:glass", ""], "minecraft:red_sand": ["minecraft:glass", ""], "minecraft:cobblestone": ["minecraft:stone", ""], "minecraft:stone": ["minecraft:smooth_stone", ""], "minecraft:cobbled_deepslate": ["minecraft:deepslate", ""], "minecraft:clay_ball": ["minecraft:brick", ""], "minecraft:clay": ["minecraft:hardened_clay", ""], "minecraft:netherrack": ["minecraft:netherbrick", ""], "minecraft:cactus": ["minecraft:green_dye", ""], "minecraft:sea_pickle": ["minecraft:lime_dye", ""], "minecraft:wet_sponge": ["minecraft:sponge", ""], "minecraft:chorus_fruit": ["minecraft:popped_chorus_fruit", ""], "minecraft:sandstone": ["minecraft:smooth_sandstone", ""], "minecraft:red_sandstone": ["minecraft:smooth_red_sandstone", ""], "minecraft:quartz_block": ["minecraft:smooth_quartz", ""], "minecraft:basalt": ["minecraft:smooth_basalt", ""], "minecraft:stone_bricks": ["minecraft:cracked_stone_bricks", ""], "minecraft:nether_brick": ["minecraft:cracked_nether_bricks", ""], "minecraft:polished_blackstone_bricks": ["minecraft:cracked_polished_blackstone_bricks", ""], "minecraft:deepslate_bricks": ["minecraft:cracked_deepslate_bricks", ""], "minecraft:deepslate_tiles": ["minecraft:cracked_deepslate_tiles", ""], "minecraft:resin_clump": ["minecraft:resin_brick", ""], "minecraft:oak_log": ["minecraft:charcoal", ""], "minecraft:oak_wood": ["minecraft:charcoal", ""], "minecraft:stripped_oak_log": ["minecraft:charcoal", ""], "minecraft:stripped_oak_wood": ["minecraft:charcoal", ""], "minecraft:spruce_log": ["minecraft:charcoal", ""], "minecraft:spruce_wood": ["minecraft:charcoal", ""], "minecraft:stripped_spruce_log": ["minecraft:charcoal", ""], "minecraft:stripped_spruce_wood": ["minecraft:charcoal", ""], "minecraft:birch_log": ["minecraft:charcoal", ""], "minecraft:birch_wood": ["minecraft:charcoal", ""], "minecraft:stripped_birch_log": ["minecraft:charcoal", ""], "minecraft:stripped_birch_wood": ["minecraft:charcoal", ""], "minecraft:jungle_log": ["minecraft:charcoal", ""], "minecraft:jungle_wood": ["minecraft:charcoal", ""], "minecraft:stripped_jungle_log": ["minecraft:charcoal", ""], "minecraft:stripped_jungle_wood": ["minecraft:charcoal", ""], "minecraft:acacia_log": ["minecraft:charcoal", ""], "minecraft:acacia_wood": ["minecraft:charcoal", ""], "minecraft:stripped_acacia_log": ["minecraft:charcoal", ""], "minecraft:stripped_acacia_wood": ["minecraft:charcoal", ""], "minecraft:dark_oak_log": ["minecraft:charcoal", ""], "minecraft:dark_oak_wood": ["minecraft:charcoal", ""], "minecraft:stripped_dark_oak_log": ["minecraft:charcoal", ""], "minecraft:stripped_dark_oak_wood": ["minecraft:charcoal", ""], "minecraft:mangrove_log": ["minecraft:charcoal", ""], "minecraft:mangrove_wood": ["minecraft:charcoal", ""], "minecraft:stripped_mangrove_log": ["minecraft:charcoal", ""], "minecraft:stripped_mangrove_wood": ["minecraft:charcoal", ""], "minecraft:cherry_log": ["minecraft:charcoal", ""], "minecraft:cherry_wood": ["minecraft:charcoal", ""], "minecraft:stripped_cherry_log": ["minecraft:charcoal", ""], "minecraft:stripped_cherry_wood": ["minecraft:charcoal", ""], "minecraft:pale_oak_log": ["minecraft:charcoal", ""], "minecraft:pale_oak_wood": ["minecraft:charcoal", ""], "minecraft:stripped_pale_oak_log": ["minecraft:charcoal", ""], "minecraft:stripped_pale_oak_wood": ["minecraft:charcoal", ""]};          // entrada -> [saída, "f" comida / "m" minério / ""]
const QUEIMA = {"minecraft:coal": 8, "minecraft:charcoal": 8, "minecraft:coal_block": 80, "minecraft:lava_bucket": 100, "minecraft:blaze_rod": 12, "minecraft:dried_kelp_block": 20, "minecraft:stick": 0.5, "minecraft:bamboo": 0.25, "minecraft:oak_planks": 1.5, "minecraft:spruce_planks": 1.5, "minecraft:birch_planks": 1.5, "minecraft:jungle_planks": 1.5, "minecraft:acacia_planks": 1.5, "minecraft:dark_oak_planks": 1.5, "minecraft:mangrove_planks": 1.5, "minecraft:cherry_planks": 1.5, "minecraft:pale_oak_planks": 1.5, "minecraft:bamboo_planks": 1.5};      // combustível -> quantos itens assa numa fornalha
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

// ---------- Chunky: gera o mundo do Bedrock (área carregada de 4x4 chunks por vez) ----------
let chunkyId;
function pararChunky() {
  if (chunkyId !== undefined) system.clearRun(chunkyId);
  chunkyId = undefined;
  try { world.getDimension("minecraft:overworld").runCommand("tickingarea remove mcjb_chunky"); } catch { }
}
function chunky(p, raio) {
  pararChunky();
  const r = Math.ceil(Math.min(Math.max(raio, 16), 10000) / 16), dim = p.dimension;
  const cx = Math.floor(p.location.x / 16), cz = Math.floor(p.location.z / 16), lista = [];
  for (let x = -r; x <= r; x += 4) for (let z = -r; z <= r; z += 4) lista.push([(cx + x) * 16, (cz + z) * 16]);
  let i = 0, espera = 0;
  p.sendMessage(`§aChunky: gerando ${lista.length * 16} chunks em volta de você (raio ${r * 16})`);
  chunkyId = system.runInterval(() => {
    if (i >= lista.length) { pararChunky(); return world.sendMessage("§aChunky: pronto"); }
    const [x, z] = lista[i];
    if (espera++ === 0) {
      try { dim.runCommand("tickingarea remove mcjb_chunky"); } catch { }
      try { dim.runCommand(`tickingarea add ${x} 0 ${z} ${x + 63} 0 ${z + 63} mcjb_chunky`); } catch { }
    }
    let pronto = false;
    try { pronto = !!dim.getBlock({ x, y: 64, z }) && !!dim.getBlock({ x: x + 63, y: 64, z: z + 63 }); } catch { }
    if (pronto || espera > 150) {
      i++; espera = 0;
      if (i % 20 === 0) for (const q of world.getPlayers()) if (q.playerPermissionLevel === 2) q.onScreenDisplay.setActionBar(`Chunky ${Math.floor((i * 100) / lista.length)}%`);
    }
  }, 2);
}

// ---------- ClickHappyGhasts: dono, quem pode andar, pegar e soltar ----------
// agachado + pá: reivindica · agachado + mão vazia: pega (vira ovo) · ovo "Happy Ghast de ..." num bloco: solta
const GHAST = "minecraft:happy_ghast", OVO = "minecraft:happy_ghast_spawn_egg", MARCA = "§8mcjb:ghast";
const donoDe = (g) => g.getDynamicProperty("mcjb:dono");
const podeUsar = (p, g) => {
  const d = donoDe(g);
  return !d || d === p.name || ler(world, "ghast_conf_" + d, []).includes(p.name.toLowerCase());
};
function marcar(g, dono) { g.setDynamicProperty("mcjb:dono", dono); g.nameTag = `§dGhast de ${dono}`; }
world.beforeEvents.playerInteractWithEntity.subscribe((e) => {
  const p = e.player, g = e.target, it = e.itemStack;
  if (g.typeId !== GHAST) return;
  const d = donoDe(g);
  if (p.isSneaking && it?.typeId.endsWith("_shovel")) {
    e.cancel = true;
    system.run(() => {
      if (d && d !== p.name) return p.sendMessage(`§cEste Happy Ghast é de ${d}`);
      marcar(g, p.name);
      p.sendMessage("§aHappy Ghast reivindicado! Use /ghastconfiar <nome> para deixar alguém andar nele");
    });
  } else if (!podeUsar(p, g)) {
    e.cancel = true;
    system.run(() => p.sendMessage(`§cEste Happy Ghast é de ${d}`));
  } else if (p.isSneaking && !it && d === p.name) {
    e.cancel = true;
    system.run(() => {
      if (!g.isValid) return;
      const ovo = new ItemStack(OVO, 1);
      ovo.nameTag = `§dHappy Ghast de ${p.name}`;
      ovo.setLore([MARCA]);
      const sobra = p.getComponent("minecraft:inventory").container.addItem(ovo);
      if (sobra) return p.sendMessage("§cInventário cheio");
      g.remove();  // shortcut: o arreio não volta junto; tire o arreio antes de pegar
      p.sendMessage("§aVocê pegou seu Happy Ghast");
    });
  }
});
world.beforeEvents.playerInteractWithBlock.subscribe((e) => {
  const it = e.itemStack;
  if (it?.typeId !== OVO || !it.getLore().includes(MARCA)) return;
  e.cancel = true;
  if (!e.isFirstEvent) return;
  const p = e.player, b = e.block.location, slot = p.selectedSlotIndex;
  system.run(() => {
    const g = p.dimension.spawnEntity(GHAST, { x: b.x + 0.5, y: b.y + 1, z: b.z + 0.5 });
    marcar(g, it.nameTag.replace("§dHappy Ghast de ", ""));
    const inv = p.getComponent("minecraft:inventory").container, atual = inv.getItem(slot);
    if (atual && atual.amount > 1) { atual.amount--; inv.setItem(slot, atual); } else inv.setItem(slot);
  });
});
world.beforeEvents.entityHurt?.subscribe((e) => {  // quem não pode usar não machuca o Happy Ghast de outro
  const g = e.hurtEntity, a = e.damageSource?.damagingEntity;
  if (g.typeId === GHAST && a?.typeId === "minecraft:player" && donoDe(g) && !podeUsar(a, g)) e.cancel = true;
});

// ---------- Tool Dominus: só no Bedrock (no Java os plugins já têm os comandos); um menu com tudo dos mods ----------
const TOOL_D = "§6Tool Dominus", TOOL_D_ID = "minecraft:nether_star";
const ABAS = [  // [nome da aba, comandos (chaves de COMANDOS), texto]
  ["SlashString", ["string"], "Ganha linhas"],
  ["SMPCore: casas e teleporte", ["sethome", "home", "delhome", "tpa", "tpaccept", "tpdeny", "rtp", "back"], ""],
  ["SMPCore: mensagens", ["dm", "r"], "Mensagem privada para quem está no Bedrock ou no Java"],
  ["RankedSMPX", ["rank"], "O rank vem do Java pela ponte"],
  ["ClickHappyGhasts", ["ghastconfiar", "ghasttirar"], "Agachado + pá: reivindica · agachado + mão vazia: pega · ovo num bloco: solta"],
  ["InstaSmelt e InstantBrew", [], "Já funcionam sozinhos: a fornalha funde na hora e o suporte de poções fica pronto na hora"],
];
const ABA_OP = ["§cOP", ["heal", "feed", "invsee", "vanish", "chunky", "chunkyparar"], "Só operadores veem esta aba"];
const ehOpD = (p) => p.playerPermissionLevel === 2;
const ehToolD = (it) => it?.typeId === TOOL_D_ID && it.nameTag === TOOL_D;
function darToolD(p) {
  const inv = p.getComponent("minecraft:inventory")?.container;
  if (!inv) return;
  for (let i = 0; i < inv.size; i++) if (ehToolD(inv.getItem(i))) return;
  const it = new ItemStack(TOOL_D_ID, 1);
  it.nameTag = TOOL_D;
  it.setLore(["§7Comandos dos mods do Dominus SMP"]);
  it.lockMode = ItemLockMode.inventory;  // não larga nem põe em baú
  it.keepOnDeath = true;
  inv.addItem(it);
}
world.afterEvents.playerSpawn.subscribe((e) => system.runTimeout(() => { try { darToolD(e.player); } catch { } }, 30));
world.afterEvents.itemUse.subscribe((e) => {
  if (e.source?.typeId === "minecraft:player" && ehToolD(e.itemStack)) system.run(() => menuD(e.source));
});
async function mostrarD(p, f) { try { const r = await f.show(p); return r.canceled ? undefined : r; } catch { return undefined; } }
function nomesOnline() {  // Bedrock + quem está no Java (lista "No Java" da ponte)
  const n = world.getPlayers().map((q) => q.name);
  try { for (const x of world.scoreboard.getObjective("mcjb_java")?.getParticipants() ?? []) n.push(x.displayName); } catch { }
  return [...new Set(n)];
}
async function menuD(p) {
  const abas = ehOpD(p) ? [...ABAS, ABA_OP] : ABAS;
  const f = new ActionFormData().title("Tool Dominus").body("Comandos dos mods do Dominus SMP");
  abas.forEach(([nome]) => f.button(nome));
  const r = await mostrarD(p, f);
  if (r) abaD(p, abas[r.selection]);
}
async function abaD(p, [nome, cmds, texto]) {
  if (nome === ABA_OP[0] && !ehOpD(p)) return;
  const f = new ActionFormData().title(nome).body(texto || "");
  cmds.forEach((c) => f.button(`/${c}\n§7${COMANDOS[c][0]}`));
  f.button("Voltar");
  const r = await mostrarD(p, f);
  if (!r) return;
  if (r.selection === cmds.length) return menuD(p);
  rodarD(p, cmds[r.selection]);
}
async function rodarD(p, c) {
  const [desc, obrig, opc, admin, fn] = COMANDOS[c];
  if (admin && !ehOpD(p)) return p.sendMessage("§cSó operadores");
  const params = [...obrig.map((x) => [...x, true]), ...opc.map((x) => [...x, false])];
  if (!params.length) return fn(p);
  const nomes = nomesOnline(), f = new ModalFormData().title(`/${c}`);
  for (const [n, tipo, obr] of params) {
    if (n === "jogador") f.dropdown(n, obr ? nomes : ["(você mesmo)", ...nomes]);
    else f.textField(`${n}${obr ? "" : " (opcional)"}`, tipo === "Integer" ? "número" : "");
  }
  const r = await mostrarD(p, f);
  if (!r) return;
  const args = params.map(([n, tipo, obr], i) => {
    const v = r.formValues[i];
    if (n === "jogador") return obr ? nomes[v] : v === 0 ? undefined : nomes[v - 1];
    if (v === "" || v === undefined) return undefined;
    return tipo === "Integer" ? parseInt(v, 10) : String(v);
  });
  if (params.some(([, , obr], i) => obr && (args[i] === undefined || Number.isNaN(args[i])))) return p.sendMessage("§cFaltou preencher");
  fn(p, ...args);
}
