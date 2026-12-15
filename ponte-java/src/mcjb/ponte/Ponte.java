package mcjb.ponte;

import java.io.IOException;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.Collection;
import java.util.HashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import net.kyori.adventure.text.Component;
import net.kyori.adventure.text.format.NamedTextColor;
import org.bukkit.Bukkit;
import org.bukkit.GameMode;
import org.bukkit.Location;
import org.bukkit.Material;
import org.bukkit.NamespacedKey;
import org.bukkit.World;
import org.bukkit.block.Block;
import org.bukkit.block.BlockFace;
import org.bukkit.block.BlockState;
import org.bukkit.block.data.BlockData;
import org.bukkit.block.data.Bisected;
import org.bukkit.block.data.type.Bed;
import org.bukkit.command.Command;
import org.bukkit.command.CommandSender;
import org.bukkit.command.ConsoleCommandSender;
import org.bukkit.entity.Entity;
import org.bukkit.entity.Mannequin;
import org.bukkit.entity.Player;
import org.bukkit.event.Event;
import org.bukkit.event.EventHandler;
import org.bukkit.event.EventPriority;
import org.bukkit.event.Listener;
import org.bukkit.event.block.Action;
import org.bukkit.event.block.BlockBreakEvent;
import org.bukkit.event.block.BlockBurnEvent;
import org.bukkit.event.block.BlockExplodeEvent;
import org.bukkit.event.block.BlockFadeEvent;
import org.bukkit.event.block.BlockFormEvent;
import org.bukkit.event.block.BlockGrowEvent;
import org.bukkit.event.block.BlockPhysicsEvent;
import org.bukkit.event.block.BlockPistonExtendEvent;
import org.bukkit.event.block.BlockPistonRetractEvent;
import org.bukkit.event.block.BlockPlaceEvent;
import org.bukkit.event.block.BlockSpreadEvent;
import org.bukkit.event.block.LeavesDecayEvent;
import org.bukkit.event.block.NotePlayEvent;
import org.bukkit.event.entity.EntityChangeBlockEvent;
import org.bukkit.event.entity.EntityExplodeEvent;
import org.bukkit.event.player.PlayerInteractEvent;
import org.bukkit.event.player.PlayerJoinEvent;
import org.bukkit.event.player.PlayerQuitEvent;
import org.bukkit.event.world.EntitiesLoadEvent;
import org.bukkit.event.world.StructureGrowEvent;
import org.bukkit.inventory.ItemStack;
import org.bukkit.inventory.meta.ItemMeta;
import org.bukkit.persistence.PersistentDataType;
import org.bukkit.plugin.java.JavaPlugin;

/** Ponte Host MCJB (o "bedrock on java.py" lê e escreve no console deste servidor).
 *  Java -> .py: linhas "MCJB|{...}" com blocos (tipo + estado) e posição dos jogadores.
 *  .py -> Java: comando de console "mcjb set|pos|entra|sai ...".
 *  Blocos que só existem no Bedrock: estados do bloco de nota + pacote de texturas. */
public final class Ponte extends JavaPlugin implements Listener {
    private static final String NOTA = "minecraft:note_block[instrument=harp,note=0,powered=false]";
    private static final String TAG = "mcjb_corpo";
    private final Map<String, String> idPorEstado = new HashMap<>();
    private final Map<String, String> estadoPorId = new HashMap<>();
    private final Map<String, UUID> corpos = new HashMap<>();
    private final Map<String, String> ultimaPos = new HashMap<>();
    private final Set<String> noBedrock = new LinkedHashSet<>();
    private NamespacedKey chave;

    @Override
    public void onEnable() {
        chave = new NamespacedKey(this, "bloco");
        try {
            for (String linha : Files.readAllLines(getDataFolder().toPath().resolve("blocos.txt"))) {
                String[] p = linha.trim().split(" ");
                if (p.length == 2) {
                    idPorEstado.put(p[1], p[0]);
                    estadoPorId.put(p[0], p[1]);
                }
            }
        } catch (IOException e) {
            getLogger().warning("blocos.txt não encontrado: sem blocos novos");
        }
        getServer().getPluginManager().registerEvents(this, this);
        for (World w : getServer().getWorlds()) {
            for (Entity e : w.getEntities()) if (e.getScoreboardTags().contains(TAG)) e.remove();
        }
        getServer().getScheduler().runTaskTimer(this, this::enviarPosicoes, 2, 2);
        getLogger().info("MCJB|{\"t\":\"pronto\",\"novos\":" + estadoPorId.size() + "}");
    }

    @Override
    public void onDisable() {
        for (UUID id : corpos.values()) {
            Entity e = Bukkit.getEntity(id);
            if (e != null) e.remove();
        }
    }

    // ---------- envio para o .py ----------
    private static String dim(World w) {
        return switch (w.getEnvironment()) {
            case NETHER -> "minecraft:nether";
            case THE_END -> "minecraft:the_end";
            default -> "minecraft:overworld";
        };
    }

    private static World mundo(String d) {
        World.Environment env = switch (d) {
            case "minecraft:the_nether" -> World.Environment.NETHER;
            case "minecraft:the_end" -> World.Environment.THE_END;
            default -> World.Environment.NORMAL;
        };
        for (World w : Bukkit.getWorlds()) if (w.getEnvironment() == env) return w;
        return null;
    }

    private void log(String json) {
        getLogger().info("MCJB|" + json);
    }

    /** Manda o bloco como ele está agora (tipo + estado; bloco novo vai com o id do Bedrock). */
    private void enviar(Block b) {
        String id = novoEm(b), estado = "";
        boolean novo = id != null;
        if (!novo) {
            String s = b.getBlockData().getAsString();
            int i = s.indexOf('[');
            id = b.getType().getKey().toString();
            if (i >= 0) estado = s.substring(i + 1, s.length() - 1);
        }
        log("{\"t\":\"set\",\"d\":\"" + dim(b.getWorld()) + "\",\"x\":" + b.getX() + ",\"y\":" + b.getY()
                + ",\"z\":" + b.getZ() + ",\"b\":\"" + id + "\",\"s\":\"" + estado + "\"" + (novo ? ",\"c\":1" : "") + "}");
    }

    /** Porta, planta alta e cama ocupam 2 blocos: inclui o outro. */
    private static List<Block> comParceiro(Block b, BlockData data) {
        List<Block> r = new ArrayList<>(List.of(b));
        if (data instanceof Bed bed) {
            BlockFace f = bed.getFacing();
            r.add(bed.getPart() == Bed.Part.FOOT ? b.getRelative(f) : b.getRelative(f.getOppositeFace()));
        } else if (data instanceof Bisected bi) {
            r.add(b.getRelative(bi.getHalf() == Bisected.Half.BOTTOM ? BlockFace.UP : BlockFace.DOWN));
        }
        return r;
    }

    /** Manda os blocos daqui a alguns ticks, já no estado final. */
    private void depois(Collection<Block> blocos, long ticks) {
        List<Block> copia = new ArrayList<>(blocos);
        getServer().getScheduler().runTaskLater(this, () -> copia.forEach(this::enviar), ticks);
    }

    private void enviarPosicoes() {
        for (Player p : getServer().getOnlinePlayers()) {
            Location l = p.getLocation();
            String pos = String.format(java.util.Locale.ROOT, "\"x\":%.2f,\"y\":%.2f,\"z\":%.2f,\"yaw\":%.0f,\"pitch\":%.0f",
                    l.getX(), l.getY(), l.getZ(), l.getYaw(), l.getPitch());
            String json = "{\"t\":\"pos\",\"n\":\"" + p.getName() + "\",\"d\":\"" + dim(l.getWorld()) + "\"," + pos + "}";
            if (!json.equals(ultimaPos.put(p.getName(), json))) log(json);
        }
    }

    // ---------- blocos novos ----------
    private String novoEm(Block b) {
        return b.getType() == Material.NOTE_BLOCK ? idPorEstado.get(b.getBlockData().getAsString()) : null;
    }

    private ItemStack item(String id, int qtd) {
        String nome = id.substring(id.indexOf(':') + 1);
        ItemStack it = new ItemStack(Material.NOTE_BLOCK, qtd);
        ItemMeta m = it.getItemMeta();
        m.setItemModel(new NamespacedKey("mcjb", nome));
        m.itemName(Component.text(nome));
        m.getPersistentDataContainer().set(chave, PersistentDataType.STRING, id);
        it.setItemMeta(m);
        return it;
    }

    // ---------- eventos de jogador ----------
    @EventHandler(ignoreCancelled = true, priority = EventPriority.HIGHEST)
    public void colocar(BlockPlaceEvent e) {
        Block b = e.getBlockPlaced();
        ItemMeta m = e.getItemInHand().getItemMeta();
        String id = m == null ? null : m.getPersistentDataContainer().get(chave, PersistentDataType.STRING);
        if (id != null && estadoPorId.containsKey(id)) {
            b.setBlockData(Bukkit.createBlockData(estadoPorId.get(id)), false);
        } else if (b.getType() == Material.NOTE_BLOCK) {  // bloco de nota de verdade fica no estado 0
            b.setBlockData(Bukkit.createBlockData(NOTA), false);
        }
        depois(comParceiro(b, b.getBlockData()), 1);
    }

    @EventHandler(ignoreCancelled = true, priority = EventPriority.HIGHEST)
    public void quebrar(BlockBreakEvent e) {
        Block b = e.getBlock();
        String id = novoEm(b);
        if (id != null && e.getPlayer().getGameMode() != GameMode.CREATIVE) {
            e.setDropItems(false);
            b.getWorld().dropItemNaturally(b.getLocation().add(0.5, 0.5, 0.5), item(id, 1));
        }
        depois(comParceiro(b, b.getBlockData()), 1);
    }

    @EventHandler(ignoreCancelled = true)
    public void clicar(PlayerInteractEvent e) {
        if (e.getAction() != Action.RIGHT_CLICK_BLOCK || e.getClickedBlock() == null) return;
        Block b = e.getClickedBlock();
        if (b.getType() == Material.NOTE_BLOCK) {  // afinar mudaria o estado: viraria outro bloco
            e.setUseInteractedBlock(Event.Result.DENY);
            return;
        }
        List<Block> ls = comParceiro(b, b.getBlockData());
        depois(ls, 1);   // porta, alçapão, alavanca, repetidor...
        depois(ls, 32);  // o botão volta sozinho
    }

    // ---------- blocos que mudam sem jogador ----------
    @EventHandler(ignoreCancelled = true, priority = EventPriority.MONITOR)
    public void explodir(EntityExplodeEvent e) { depois(e.blockList(), 1); }

    @EventHandler(ignoreCancelled = true, priority = EventPriority.MONITOR)
    public void explodirBloco(BlockExplodeEvent e) { depois(e.blockList(), 1); }

    @EventHandler(ignoreCancelled = true, priority = EventPriority.MONITOR)
    public void queimar(BlockBurnEvent e) { depois(List.of(e.getBlock()), 1); }

    @EventHandler(ignoreCancelled = true, priority = EventPriority.MONITOR)
    public void sumir(BlockFadeEvent e) { depois(List.of(e.getBlock()), 1); }

    @EventHandler(ignoreCancelled = true, priority = EventPriority.MONITOR)
    public void folhas(LeavesDecayEvent e) { depois(List.of(e.getBlock()), 1); }

    @EventHandler(ignoreCancelled = true, priority = EventPriority.MONITOR)
    public void crescer(BlockGrowEvent e) { depois(List.of(e.getBlock()), 1); }

    @EventHandler(ignoreCancelled = true, priority = EventPriority.MONITOR)
    public void formar(BlockFormEvent e) { depois(List.of(e.getBlock()), 1); }

    @EventHandler(ignoreCancelled = true, priority = EventPriority.MONITOR)
    public void espalhar(BlockSpreadEvent e) { depois(List.of(e.getBlock()), 1); }

    @EventHandler(ignoreCancelled = true, priority = EventPriority.MONITOR)
    public void arvore(StructureGrowEvent e) {
        List<Block> ls = new ArrayList<>();
        for (BlockState s : e.getBlocks()) ls.add(s.getBlock());
        depois(ls, 1);
    }

    @EventHandler(ignoreCancelled = true, priority = EventPriority.MONITOR)
    public void entidade(EntityChangeBlockEvent e) { depois(List.of(e.getBlock()), 1); }  // enderman, areia, ovelha

    @EventHandler(ignoreCancelled = true, priority = EventPriority.MONITOR)
    public void pistaoEstica(BlockPistonExtendEvent e) { pistao(e.getBlock(), e.getBlocks(), e.getDirection()); }

    @EventHandler(ignoreCancelled = true, priority = EventPriority.MONITOR)
    public void pistaoRecolhe(BlockPistonRetractEvent e) { pistao(e.getBlock(), e.getBlocks(), e.getDirection()); }

    private void pistao(Block p, List<Block> movidos, BlockFace dir) {
        Set<Block> ls = new LinkedHashSet<>(List.of(p, p.getRelative(dir), p.getRelative(dir.getOppositeFace())));
        for (Block b : movidos) {
            ls.add(b);
            ls.add(b.getRelative(dir));
        }
        depois(ls, 3);
    }

    // o bloco de nota muda de estado sozinho (vizinho, redstone): isso trocaria o bloco novo
    @EventHandler(ignoreCancelled = true)
    public void fisica(BlockPhysicsEvent e) {
        if (e.getBlock().getType() == Material.NOTE_BLOCK) e.setCancelled(true);
    }

    @EventHandler(ignoreCancelled = true)
    public void tocar(NotePlayEvent e) {
        if (novoEm(e.getBlock()) != null) e.setCancelled(true);
    }

    // ---------- lista e corpos ----------
    private void atualizarLista() {
        Component rodape = noBedrock.isEmpty() ? Component.empty()
                : Component.text("No Bedrock: " + String.join(", ", noBedrock), NamedTextColor.GREEN);
        for (Player p : getServer().getOnlinePlayers()) p.sendPlayerListFooter(rodape);
    }

    @EventHandler
    public void entrou(PlayerJoinEvent e) { atualizarLista(); }

    @EventHandler
    public void saiu(PlayerQuitEvent e) { ultimaPos.remove(e.getPlayer().getName()); }

    @EventHandler
    public void carregou(EntitiesLoadEvent e) {  // corpo velho de antes de reiniciar
        for (Entity en : e.getEntities()) {
            if (en.getScoreboardTags().contains(TAG) && !corpos.containsValue(en.getUniqueId())) en.remove();
        }
    }

    private void corpo(String nome, Location l) {
        Entity e = corpos.containsKey(nome) ? Bukkit.getEntity(corpos.get(nome)) : null;
        if (e == null || !e.isValid()) {
            Mannequin m = l.getWorld().spawn(l, Mannequin.class, x -> {
                x.customName(Component.text(nome));
                x.setCustomNameVisible(true);
                x.setDescription(Component.text("Bedrock", NamedTextColor.GREEN));
                x.setInvulnerable(true);
                x.setImmovable(true);
                x.setGravity(false);
                x.setPersistent(false);
                x.addScoreboardTag(TAG);
            });
            corpos.put(nome, m.getUniqueId());
            return;
        }
        e.teleport(l);
    }

    private void tirarCorpo(String nome) {
        UUID id = corpos.remove(nome);
        Entity e = id == null ? null : Bukkit.getEntity(id);
        if (e != null) e.remove();
    }

    // ---------- comandos ----------
    @Override
    public boolean onCommand(CommandSender s, Command c, String l, String[] a) {
        if (c.getName().equals("mcjb")) {
            if (s instanceof ConsoleCommandSender) consoleMcjb(a);
            return true;
        }
        if (!(s instanceof Player p) || a.length < 1) return false;
        String id = "minecraft:" + a[0];
        if (!estadoPorId.containsKey(id)) {
            p.sendMessage("Bloco não existe: " + a[0]);
            return true;
        }
        int qtd = 64;
        if (a.length > 1) {
            try {
                qtd = Math.max(1, Math.min(64, Integer.parseInt(a[1])));
            } catch (NumberFormatException ex) {
                return false;
            }
        }
        p.getInventory().addItem(item(id, qtd));
        return true;
    }

    /** Comandos que o .py manda pelo console. */
    private void consoleMcjb(String[] a) {
        try {
            switch (a[0]) {
                case "entra" -> { noBedrock.add(a[1]); atualizarLista(); }
                case "sai" -> { noBedrock.remove(a[1]); tirarCorpo(a[1]); atualizarLista(); }
                case "pos" -> {
                    World w = mundo(a[2]);
                    if (w == null) return;
                    corpo(a[1], new Location(w, Double.parseDouble(a[3]), Double.parseDouble(a[4]), Double.parseDouble(a[5]),
                            Float.parseFloat(a[6]), Float.parseFloat(a[7])));
                }
                case "set" -> {
                    World w = mundo(a[1]);
                    if (w == null) return;
                    BlockData data = montar(a[5], a.length > 6 ? a[6] : "-");
                    // getBlockAt carrega a área se ninguém estiver perto
                    if (data != null) w.getBlockAt(Integer.parseInt(a[2]), Integer.parseInt(a[3]), Integer.parseInt(a[4])).setBlockData(data, false);
                }
                default -> { }
            }
        } catch (RuntimeException ex) {
            getLogger().fine("mcjb: comando ignorado: " + ex);
        }
    }

    /** "minecraft:oak_stairs" + "facing=south,half=top": usa cada estado que o bloco aceitar. */
    private static BlockData montar(String bloco, String extras) {
        String base = bloco;
        List<String> ok = new ArrayList<>();
        int i = bloco.indexOf('[');
        if (i >= 0) {
            base = bloco.substring(0, i);
            ok.addAll(List.of(bloco.substring(i + 1, bloco.length() - 1).split(",")));
        }
        BlockData data;
        try {
            data = Bukkit.createBlockData(ok.isEmpty() ? base : base + "[" + String.join(",", ok) + "]");
        } catch (IllegalArgumentException e) {
            return null;  // bloco que não existe aqui
        }
        if (extras.equals("-")) return data;
        for (String p : extras.split(",")) {
            String k = p.split("=")[0];
            if (ok.stream().anyMatch(o -> o.startsWith(k + "="))) continue;
            List<String> t = new ArrayList<>(ok);
            t.add(p);
            try {
                data = Bukkit.createBlockData(base + "[" + String.join(",", t) + "]");
                ok = t;
            } catch (IllegalArgumentException e) {
                // estado que este bloco não tem
            }
        }
        return data;
    }

    @Override
    public List<String> onTabComplete(CommandSender s, Command c, String l, String[] a) {
        List<String> r = new ArrayList<>();
        if (c.getName().equals("mcjbbloco") && a.length == 1) {
            for (String id : estadoPorId.keySet()) {
                String n = id.substring(10);
                if (n.startsWith(a[0])) r.add(n);
            }
        }
        return r;
    }
}
