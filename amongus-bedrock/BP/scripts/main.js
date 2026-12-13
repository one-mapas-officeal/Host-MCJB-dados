import { world, system, CommandPermissionLevel, CustomCommandParamType, CustomCommandStatus } from "@minecraft/server";

const TASKS_PER = 3; // tarefas por tripulante
const KILL_CD = 20 * 20; // ticks entre abates do impostor
const MEET_TICKS = 45 * 20; // duracao da reuniao
const BODY_TAG = "among_body";

let g = null; // partida atual: { phase, players: Map(id -> estado), votes, deadline }

const bc = (m) => world.sendMessage("§e[Among] §r" + m);
const run = (p, c) => { try { p.runCommand(c); } catch {} };
const allP = () => world.getAllPlayers();
const byId = (id) => allP().find((p) => p.id === id);
const nameOf = (id) => byId(id)?.name ?? "?";
const living = () => [...g.players.entries()].filter(([, s]) => s.alive);
const isImp = (s) => s.role === "imp";

function bodies() {
  return world.getDimension("overworld").getEntities({ tags: [BODY_TAG] });
}

function required() {
  // tripulante morto so conta o que ja fez
  let t = 0, d = 0;
  for (const s of g.players.values()) {
    if (isImp(s)) continue;
    t += s.alive ? TASKS_PER : s.done.size;
    d += s.done.size;
  }
  return [d, t];
}

function start() {
  const ps = allP();
  if (ps.length < 3) return bc("§cPrecisa de pelo menos 3 jogadores.");
  const sh = [...ps].sort(() => Math.random() - 0.5);
  const nImp = ps.length >= 7 ? 2 : 1;
  g = { phase: "play", players: new Map(), votes: new Map(), deadline: 0 };
  sh.forEach((p, i) =>
    g.players.set(p.id, { role: i < nImp ? "imp" : "crew", alive: true, done: new Set(), buttons: 1, cd: system.currentTick + 10 * 20 })
  );
  const imps = sh.slice(0, nImp).map((p) => p.name).join(", ");
  for (const p of ps) {
    p.teleport({ x: 0.5, y: 0, z: 0.5 }, { dimension: world.getDimension("overworld") });
    run(p, "gamemode adventure @s");
    run(p, "effect @s resistance 99999 255 true"); // so o impostor mata
    run(p, "effect @s saturation 99999 0 true");
    const imp = isImp(g.players.get(p.id));
    p.onScreenDisplay.setTitle(imp ? "§cIMPOSTOR" : "§bTRIPULANTE", {
      subtitle: imp ? "Impostores: " + imps : `Faca ${TASKS_PER} tarefas (blocos de ouro)`,
      fadeInDuration: 10, stayDuration: 100, fadeOutDuration: 10,
    });
  }
  bc(`Partida iniciada com ${ps.length} jogadores e ${nImp} impostor(es)!`);
}

function endGame(msg) {
  const roles = [...g.players.entries()].map(([id, s]) => `${isImp(s) ? "§c" : "§b"}${nameOf(id)}`).join("§r, ");
  bc(msg);
  bc("Papeis: " + roles);
  for (const p of allP()) {
    p.onScreenDisplay.setTitle(msg, { fadeInDuration: 10, stayDuration: 100, fadeOutDuration: 10 });
    run(p, "gamemode survival @s");
    run(p, "effect @s clear");
  }
  bodies().forEach((e) => e.remove());
  g = null;
}

function checkWin() {
  if (!g) return true;
  const L = living();
  const I = L.filter(([, s]) => isImp(s)).length;
  const C = L.length - I;
  const [d, t] = required();
  if (I === 0) endGame("§bTRIPULANTES VENCERAM!");
  else if (I >= C) endGame("§cIMPOSTORES VENCERAM!");
  else if (d >= t) endGame("§bTRIPULANTES VENCERAM (tarefas completas)!");
  else return false;
  return true;
}

function kill(id) {
  const p = byId(id);
  g.players.get(id).alive = false;
  if (!p) return;
  const b = p.dimension.spawnEntity("minecraft:armor_stand", p.location);
  b.nameTag = "§cCorpo de " + p.name;
  b.addTag(BODY_TAG);
  run(p, "gamemode spectator @s");
  p.onScreenDisplay.setTitle("§cVoce morreu", { subtitle: "Continue como fantasma", stayDuration: 60 });
}

function meeting(callerId, why) {
  g.phase = "meeting";
  g.votes = new Map();
  g.deadline = system.currentTick + MEET_TICKS;
  const caller = byId(callerId);
  bodies().forEach((e) => e.remove());
  for (const [id] of living()) byId(id)?.teleport(caller.location, { dimension: caller.dimension });
  bc(`§c${why} por ${caller.name}!`);
  bc("Vivos: " + living().map(([id]) => nameOf(id)).join(", "));
  bc("Discutam no chat e votem: §a!among vote <nome>§r ou §a!among vote skip§r (45s)");
}

function endMeeting() {
  const tally = new Map();
  for (const v of g.votes.values()) tally.set(v, (tally.get(v) ?? 0) + 1);
  const top = [...tally.entries()].sort((a, b) => b[1] - a[1]);
  const out = top.length && top[0][0] !== "skip" && !(top[1] && top[1][1] === top[0][1]) ? top[0][0] : null;
  if (!out) bc("Ninguem foi ejetado (empate ou skip).");
  else {
    const s = g.players.get(out);
    s.alive = false;
    run(byId(out), "gamemode spectator @s");
    bc(`§e${nameOf(out)} foi ejetado. ${isImp(s) ? "§cEra um IMPOSTOR." : "§bNao era impostor."}`);
  }
  g.phase = "play";
  for (const s of g.players.values()) s.cd = system.currentTick + 10 * 20;
  checkWin();
}

function vote(p, target) {
  const s = g?.players.get(p.id);
  if (!g || g.phase !== "meeting" || !s?.alive) return p.sendMessage("§cSem votacao agora.");
  const t = target.toLowerCase();
  let id = "skip";
  if (t !== "skip") {
    const hit = living().find(([i]) => nameOf(i).toLowerCase() === t);
    if (!hit) return p.sendMessage("§cJogador vivo nao encontrado.");
    id = hit[0];
  }
  g.votes.set(p.id, id);
  bc(`${p.name} votou.`);
  if (g.votes.size >= living().length) endMeeting();
}

function handle(p, args) {
  const [c, a] = args;
  if (c === "start") return g ? p.sendMessage("§cJa tem partida.") : start();
  if (c === "stop") return g && endGame("§7Partida cancelada.");
  if (c === "vote") return vote(p, a ?? "skip");
  if (c === "report") {
    const s = g?.players.get(p.id);
    if (!g || g.phase !== "play" || !s?.alive) return p.sendMessage("§cNao pode agora.");
    const near = p.dimension.getEntities({ tags: [BODY_TAG], location: p.location, maxDistance: 6 });
    return near.length ? meeting(p.id, "CORPO REPORTADO") : p.sendMessage("§cNenhum corpo por perto.");
  }
  p.sendMessage("§e/among start | stop | report | vote <nome|skip>");
}

system.beforeEvents.startup.subscribe(({ customCommandRegistry: r }) => {
  r.registerEnum("among:acao", ["start", "stop", "report", "vote"]);
  r.registerCommand(
    {
      name: "among:among",
      description: "Among Us: start | stop | report | vote <nome|skip>",
      permissionLevel: CommandPermissionLevel.Any,
      cheatsRequired: false,
      mandatoryParameters: [{ name: "among:acao", type: CustomCommandParamType.Enum }],
      optionalParameters: [{ name: "nome", type: CustomCommandParamType.String }],
    },
    (origin, acao, nome) => {
      const p = origin.sourceEntity;
      if (p?.typeId !== "minecraft:player") return { status: CustomCommandStatus.Failure, message: "So jogadores." };
      system.run(() => handle(p, [acao, nome]));
      return { status: CustomCommandStatus.Success };
    }
  );
});

// impostor mata batendo
world.afterEvents.entityHitEntity.subscribe(({ damagingEntity: a, hitEntity: v }) => {
  if (!g || g.phase !== "play") return;
  const sa = g.players.get(a.id), sv = g.players.get(v.id);
  if (!sa || !sv || !sa.alive || !sv.alive || !isImp(sa) || isImp(sv)) return;
  if (system.currentTick < sa.cd) return;
  sa.cd = system.currentTick + KILL_CD;
  kill(v.id);
  checkWin();
});

// tarefas (ouro) e botao de emergencia (redstone)
world.afterEvents.playerInteractWithBlock.subscribe(({ player: p, block: b }) => {
  const s = g?.players.get(p.id);
  if (!s || !s.alive || g.phase !== "play") return;
  if (b.typeId === "minecraft:redstone_block" && s.buttons > 0) {
    s.buttons--;
    return meeting(p.id, "REUNIAO DE EMERGENCIA");
  }
  if (b.typeId !== "minecraft:gold_block") return;
  if (isImp(s)) return p.onScreenDisplay.setActionBar("§7(fingindo fazer tarefa...)");
  const key = `${b.location.x},${b.location.y},${b.location.z}`;
  if (s.done.has(key) || s.done.size >= TASKS_PER) return;
  s.done.add(key);
  p.sendMessage(`§aTarefa feita (${s.done.size}/${TASKS_PER})`);
  checkWin();
});

// saiu da partida = morre
world.afterEvents.playerLeave.subscribe(({ playerId }) => {
  const s = g?.players.get(playerId);
  if (s?.alive) { s.alive = false; checkWin(); }
});

system.runInterval(() => {
  if (!g) return;
  if (g.phase === "meeting") {
    if (system.currentTick >= g.deadline) endMeeting();
    return;
  }
  const [d, t] = required();
  for (const [id, s] of living()) {
    const left = Math.max(0, Math.ceil((s.cd - system.currentTick) / 20));
    byId(id)?.onScreenDisplay.setActionBar(
      isImp(s) ? `§cAbate em: ${left ? left + "s" : "PRONTO"} §7| Tarefas ${d}/${t}` : `§bTarefas da equipe: ${d}/${t}`
    );
  }
}, 20);
