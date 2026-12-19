package mcjb.ponte;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.Base64;
import java.util.HashSet;
import java.util.Iterator;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.Collection;
import java.util.HashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import net.kyori.adventure.text.Component;
import net.kyori.adventure.text.format.NamedTextColor;
import net.kyori.adventure.text.serializer.plain.PlainTextComponentSerializer;
import org.bukkit.Bukkit;
import org.bukkit.GameMode;
import org.bukkit.Location;
import org.bukkit.Material;
import org.bukkit.NamespacedKey;
import org.bukkit.Registry;
import org.bukkit.World;
import org.bukkit.attribute.Attribute;
import org.bukkit.attribute.AttributeModifier;
import org.bukkit.block.Block;
import org.bukkit.block.BlockFace;
import org.bukkit.block.BlockState;
import org.bukkit.block.Chest;
import org.bukkit.block.Container;
import org.bukkit.block.DoubleChest;
import org.bukkit.block.data.BlockData;
import org.bukkit.block.data.Bisected;
import org.bukkit.block.data.type.Bed;
import org.bukkit.command.Command;
import org.bukkit.command.CommandSender;
import org.bukkit.command.ConsoleCommandSender;
import org.bukkit.enchantments.Enchantment;
import org.bukkit.entity.Ageable;
import org.bukkit.entity.ArmorStand;
import org.bukkit.entity.Enderman;
import org.bukkit.entity.Enemy;
import org.bukkit.entity.Entity;
import org.bukkit.entity.EntityType;
import org.bukkit.entity.Item;
import org.bukkit.entity.LivingEntity;
import org.bukkit.entity.Mob;
import org.bukkit.entity.PigZombie;
import org.bukkit.entity.Projectile;
import org.bukkit.entity.Sheep;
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
import org.bukkit.event.block.BlockFromToEvent;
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
import org.bukkit.event.entity.EntityDamageByEntityEvent;
import org.bukkit.event.entity.EntityDamageEvent;
import org.bukkit.event.entity.EntityExplodeEvent;
import org.bukkit.event.inventory.InventoryCloseEvent;
import org.bukkit.event.inventory.InventoryMoveItemEvent;
import org.bukkit.event.player.PlayerBucketEmptyEvent;
import org.bukkit.event.player.PlayerBucketFillEvent;
import org.bukkit.event.player.PlayerInteractEvent;
import org.bukkit.event.player.PlayerJoinEvent;
import org.bukkit.event.player.PlayerQuitEvent;
import org.bukkit.event.world.EntitiesLoadEvent;
import org.bukkit.event.world.StructureGrowEvent;
import org.bukkit.inventory.EntityEquipment;
import org.bukkit.inventory.EquipmentSlot;
import org.bukkit.inventory.Inventory;
import org.bukkit.inventory.InventoryHolder;
import org.bukkit.inventory.ItemStack;
import org.bukkit.inventory.meta.ItemMeta;
import org.bukkit.persistence.PersistentDataType;
import org.bukkit.plugin.java.JavaPlugin;

/** Ponte Host MCJB (o "bedrock on java.py" lê e escreve no console deste servidor).
 *  Java -> .py: linhas "MCJB|{...}" com blocos (tipo + estado) e posição dos jogadores.
 *  .py -> Java: comando de console "mcjb set|pos|entra|sai ..." e "mcjb j <base64 do JSON>" (baú, mob, golpe...).
 *  Mobs e itens no chão: o Java manda; o Bedrock mostra uma cópia e manda para cá os golpes.
 *  Blocos que só existem no Bedrock: estados do bloco de nota + pacote de texturas. */
public final class Ponte extends JavaPlugin implements Listener {
    private Tool tool;
    private static final String NOTA = "minecraft:note_block[instrument=harp,note=0,powered=false]";
    private static final String TAG = "mcjb_corpo";
    private final Map<String, String> idPorEstado = new HashMap<>();
    private final Map<String, String> estadoPorId = new HashMap<>();
    private final Map<String, UUID> corpos = new HashMap<>();
    private final Map<String, String> ultimaPos = new HashMap<>();
    private final java.util.Set<String> fora = new java.util.HashSet<>();  // no lobby (mundo extra)
    final Set<String> noBedrock = new LinkedHashSet<>();
    private final Set<Block> pendentes = new LinkedHashSet<>();     // blocos a mandar (sem repetir)
    private final Set<Block> invPendentes = new LinkedHashSet<>();  // baús a mandar
    private final Map<Integer, Entity> vistos = new HashMap<>();     // mobs/itens perto de quem está no Bedrock
    private final Map<Integer, String> vistosJson = new HashMap<>();
    private final Map<String, String> ultimaVida = new HashMap<>();
    private final Set<String> tickets = new HashSet<>();            // áreas mantidas carregadas perto dos corpos
    private NamespacedKey chave;
    // RankedSMPX junto com o Java: último golpe entre as edições (quem matou, se morrer em até 15 s)
    private record Golpe(UUID id, String nome, long quando) {
        boolean recente() { return System.currentTimeMillis() - quando < 15000; }
    }
    private final Map<UUID, Golpe> golpeDoBedrock = new HashMap<>();  // jogador do Java -> quem do Bedrock bateu
    private final Map<String, Golpe> golpeDoJava = new HashMap<>();   // corpo do Bedrock -> quem do Java bateu
    private final Map<String, String> ultimoRank = new HashMap<>();
    private int segundos;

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
        getServer().getScheduler().runTaskTimer(this, this::enviarMobs, 2, 2);
        getServer().getScheduler().runTaskTimer(this, this::cadaSegundo, 20, 20);
        getServer().getScheduler().runTaskTimer(this, this::comandosDoPainel, 10, 10);
        tool = new Tool(this);
        getServer().getPluginManager().registerEvents(tool, this);
        tool.enviarCfg();
        getServer().getScheduler().runTaskTimer(this, () -> {
            List<Block> l = new ArrayList<>(pendentes);
            pendentes.clear();
            l.forEach(this::enviar);
            List<Block> i = new ArrayList<>(invPendentes);
            invPendentes.clear();
            i.forEach(this::enviarInv);
        }, 1, 1);
        log("{\"t\":\"mobsai\",\"u\":-1}");  // reiniciou: as cópias antigas no Bedrock saem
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
    /** null = mundo extra (ex.: o lobby do host-mods): não é espelhado no Bedrock. */
    static String dim(World w) {
        for (World x : Bukkit.getWorlds()) {
            if (x.getEnvironment() != w.getEnvironment()) continue;
            if (x != w) return null;  // só o primeiro mundo de cada tipo é o "de verdade"
            break;
        }
        return switch (w.getEnvironment()) {
            case NETHER -> "minecraft:nether";
            case THE_END -> "minecraft:the_end";
            default -> "minecraft:overworld";
        };
    }

    static World mundo(String d) {
        World.Environment env = switch (d) {
            case "minecraft:the_nether" -> World.Environment.NETHER;
            case "minecraft:the_end" -> World.Environment.THE_END;
            default -> World.Environment.NORMAL;
        };
        for (World w : Bukkit.getWorlds()) if (w.getEnvironment() == env) return w;
        return null;
    }

    void log(String json) {
        getLogger().info("MCJB|" + json);
    }

    /** Manda o bloco como ele está agora (tipo + estado; bloco novo vai com o id do Bedrock). */
    private void enviar(Block b) {
        if (dim(b.getWorld()) == null) return;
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

    /** Manda os blocos daqui a alguns ticks, já no estado final (o mesmo bloco só uma vez por tick). */
    private void depois(Collection<Block> blocos, long ticks) {
        List<Block> copia = new ArrayList<>(blocos);
        getServer().getScheduler().runTaskLater(this, () -> pendentes.addAll(copia), ticks);
    }

    private void enviarPosicoes() {
        for (Player p : getServer().getOnlinePlayers()) {
            Location l = p.getLocation();
            if (dim(l.getWorld()) == null) {  // foi para um mundo extra: some do Bedrock até voltar
                if (fora.add(p.getName())) { ultimaPos.remove(p.getName()); log("{\"t\":\"fora\",\"n\":\"" + p.getName() + "\",\"v\":1}"); }
                continue;
            }
            if (fora.remove(p.getName())) log("{\"t\":\"fora\",\"n\":\"" + p.getName() + "\",\"v\":0}");
            String pos = String.format(java.util.Locale.ROOT, "\"x\":%.2f,\"y\":%.2f,\"z\":%.2f,\"yaw\":%.0f,\"pitch\":%.0f",
                    l.getX(), l.getY(), l.getZ(), l.getYaw(), l.getPitch());
            String json = "{\"t\":\"pos\",\"n\":\"" + p.getName() + "\",\"d\":\"" + dim(l.getWorld()) + "\"," + pos + "}";
            if (!json.equals(ultimaPos.put(p.getName(), json))) log(json);
            String vida = "{\"t\":\"vida\",\"n\":\"" + p.getName() + "\",\"v\":" + Math.round(p.getHealth() * 10) / 10.0 + "}";
            if (!vida.equals(ultimaVida.put(p.getName(), vida))) log(vida);
        }
    }

    private static double r2(double v) { return Math.round(v * 100) / 100.0; }

    private List<Entity> corposVivos() {
        List<Entity> r = new ArrayList<>();
        for (UUID id : corpos.values()) {
            Entity e = Bukkit.getEntity(id);
            if (e != null && e.isValid()) r.add(e);
        }
        return r;
    }

    Entity corpoDe(String nome) {
        UUID id = corpos.get(nome);
        return id == null ? null : Bukkit.getEntity(id);
    }

    private String donoDoCorpo(UUID id) {
        for (Map.Entry<String, UUID> e : corpos.entrySet()) if (e.getValue().equals(id)) return e.getKey();
        return null;
    }

    // ---------- mobs e itens no chão perto de quem está no Bedrock ----------
    private void enviarMobs() {
        Map<Integer, Entity> agora = new HashMap<>();
        for (Entity c : corposVivos()) {
            for (Entity e : c.getNearbyEntities(48, 48, 48)) {
                if (e instanceof Player || e instanceof ArmorStand || e.getScoreboardTags().contains(TAG)) continue;
                if (dim(e.getWorld()) == null) continue;
                if (e instanceof LivingEntity || e instanceof Item) agora.put(e.getEntityId(), e);
            }
        }
        for (Entity e : agora.values()) {
            String j = mobJson(e);
            if (!j.equals(vistosJson.put(e.getEntityId(), j))) log(j);
        }
        for (Iterator<Integer> it = vistosJson.keySet().iterator(); it.hasNext(); ) {
            int id = it.next();
            if (!agora.containsKey(id)) {
                it.remove();
                log("{\"t\":\"mobsai\",\"u\":" + id + "}");
            }
        }
        vistos.clear();
        vistos.putAll(agora);
    }

    private String mobJson(Entity e) {
        Location l = e.getLocation();
        JsonObject o = new JsonObject();
        o.addProperty("t", "mob");
        o.addProperty("u", e.getEntityId());
        o.addProperty("b", e.getType().getKey().toString());
        o.addProperty("d", dim(l.getWorld()));
        o.addProperty("x", r2(l.getX()));
        o.addProperty("y", r2(l.getY()));
        o.addProperty("z", r2(l.getZ()));
        o.addProperty("yaw", Math.round(l.getYaw()));
        o.addProperty("pitch", Math.round(l.getPitch()));
        if (e instanceof Ageable a && !a.isAdult()) o.addProperty("bebe", 1);
        if (e instanceof Sheep s && s.getColor() != null) o.addProperty("cor", s.getColor().ordinal());
        if (e instanceof Item i) o.add("i", itemJson(i.getItemStack()));
        return o.toString();
    }

    /** A cada segundo: mantém a área dos corpos carregada (mobs vivos ali) e os monstros atacam o corpo. */
    private void cadaSegundo() {
        if (++segundos % 5 == 0) {
            try {
                enviarRanks();
            } catch (RuntimeException e) {
                getLogger().warning("RankedSMPX: " + e.getMessage());
            }
        }
        Set<String> quer = new HashSet<>();
        for (Entity c : corposVivos()) {
            Location l = c.getLocation();
            for (int dx = -2; dx <= 2; dx++) {
                for (int dz = -2; dz <= 2; dz++) {
                    quer.add(l.getWorld().getName() + ":" + ((l.getBlockX() >> 4) + dx) + ":" + ((l.getBlockZ() >> 4) + dz));
                }
            }
            if (!(c instanceof LivingEntity alvo)) continue;
            for (Entity e : c.getNearbyEntities(16, 8, 16)) {
                if (e instanceof Mob m && e instanceof Enemy && !(e instanceof Enderman) && !(e instanceof PigZombie)
                        && (m.getTarget() == null || !m.getTarget().isValid()) && m.hasLineOfSight(c)) {
                    m.setTarget(alvo);
                }
            }
        }
        for (String t : quer) if (tickets.add(t)) ticket(t, true);
        for (Iterator<String> it = tickets.iterator(); it.hasNext(); ) {
            String t = it.next();
            if (!quer.contains(t)) {
                ticket(t, false);
                it.remove();
            }
        }
    }

    private void ticket(String t, boolean poe) {
        String[] p = t.split(":");
        World w = Bukkit.getWorld(p[0]);
        if (w == null) return;
        int x = Integer.parseInt(p[1]), z = Integer.parseInt(p[2]);
        if (poe) w.addPluginChunkTicket(x, z, this);
        else w.removePluginChunkTicket(x, z, this);
    }

    // ---------- itens ----------
    private JsonObject itemJson(ItemStack it) {
        JsonObject j = new JsonObject();
        ItemMeta m = it.getItemMeta();
        String novo = m == null ? null : m.getPersistentDataContainer().get(chave, PersistentDataType.STRING);
        j.addProperty("id", novo != null ? novo : it.getType().getKey().toString());
        if (novo != null) j.addProperty("novo", 1);
        j.addProperty("n", it.getAmount());
        if (m instanceof org.bukkit.inventory.meta.Damageable d && d.hasDamage()) j.addProperty("dano", d.getDamage());
        if (m != null && !m.getEnchants().isEmpty()) {
            JsonArray e = new JsonArray();
            m.getEnchants().forEach((en, lv) -> {
                JsonArray par = new JsonArray();
                par.add(en.getKey().toString());
                par.add(lv);
                e.add(par);
            });
            j.add("enc", e);
        }
        if (m != null && m.hasCustomName()) j.addProperty("nome", PlainTextComponentSerializer.plainText().serialize(m.customName()));
        if (m instanceof org.bukkit.inventory.meta.BlockStateMeta bm && bm.getBlockState() instanceof org.bukkit.block.ShulkerBox sb) {
            JsonArray d = new JsonArray();  // shulker: o que tem dentro vai junto
            ItemStack[] cs = sb.getInventory().getContents();
            for (int s = 0; s < cs.length; s++) {
                if (cs[s] == null || cs[s].getType().isAir()) continue;
                JsonObject x = itemJson(cs[s]);
                x.addProperty("s", s);
                d.add(x);
            }
            if (!d.isEmpty()) j.add("dentro", d);
        }
        return j;
    }

    /** Item vindo do Bedrock: "c" é a lista de ids possíveis, usa o 1º que existe aqui. */
    private ItemStack itemDe(JsonElement el) {
        if (el == null || !el.isJsonObject()) return null;
        JsonObject o = el.getAsJsonObject();
        int n = o.has("n") ? o.get("n").getAsInt() : 1;
        ItemStack it = null;
        for (JsonElement c : o.getAsJsonArray("c")) {
            String id = c.getAsString();
            if (estadoPorId.containsKey(id)) {
                it = item(id, n);
                break;
            }
            Material mat = Material.matchMaterial(id);
            if (mat != null && mat.isItem() && !mat.isAir()) {
                it = new ItemStack(mat, n);
                break;
            }
        }
        if (it == null) return null;
        ItemMeta m = it.getItemMeta();
        if (m != null) {
            if (o.has("dano") && m instanceof org.bukkit.inventory.meta.Damageable d) d.setDamage(o.get("dano").getAsInt());
            if (o.has("enc")) {
                for (JsonElement e : o.getAsJsonArray("enc")) {
                    JsonArray par = e.getAsJsonArray();
                    NamespacedKey k = NamespacedKey.fromString(par.get(0).getAsString());
                    Enchantment en = k == null ? null : Registry.ENCHANTMENT.get(k);
                    if (en != null) m.addEnchant(en, par.get(1).getAsInt(), true);
                }
            }
            if (o.has("nome")) m.customName(Component.text(o.get("nome").getAsString()));
            if (o.has("dentro") && m instanceof org.bukkit.inventory.meta.BlockStateMeta bm
                    && bm.getBlockState() instanceof org.bukkit.block.ShulkerBox sb) {
                for (JsonElement e : o.getAsJsonArray("dentro")) {
                    int s = e.getAsJsonObject().get("s").getAsInt();
                    if (s >= 0 && s < sb.getInventory().getSize()) sb.getInventory().setItem(s, itemDe(e));
                }
                bm.setBlockState(sb);
            }
            it.setItemMeta(m);
        }
        return it;
    }

    /** Dano do golpe com o item na mão (o attack() do Mannequin não fere): 1 + dano do item + afiação. */
    private static double danoDaMao(Entity c) {
        double dano = 1;
        if (!(c instanceof LivingEntity le) || le.getEquipment() == null) return dano;
        ItemStack mao = le.getEquipment().getItemInMainHand();
        for (AttributeModifier m : mao.getType().getDefaultAttributeModifiers(EquipmentSlot.HAND).get(Attribute.ATTACK_DAMAGE)) {
            dano += m.getAmount();
        }
        int afiado = mao.getEnchantmentLevel(Enchantment.SHARPNESS);
        return afiado > 0 ? dano + 0.5 * afiado + 0.5 : dano;
    }

    // ---------- baús, fornalhas, barris... ----------
    private static Inventory inventario(Block b) {
        if (!(b.getState(false) instanceof Container c)) return null;
        return c instanceof Chest ch ? ch.getBlockInventory() : c.getInventory();  // baú duplo: só a metade deste bloco
    }

    private void enviarInv(Block b) {
        Inventory inv = inventario(b);
        if (inv == null || dim(b.getWorld()) == null) return;
        JsonObject o = new JsonObject();
        o.addProperty("t", "inv");
        o.addProperty("d", dim(b.getWorld()));
        o.addProperty("x", b.getX());
        o.addProperty("y", b.getY());
        o.addProperty("z", b.getZ());
        o.addProperty("b", b.getType().getKey().toString());
        JsonArray i = new JsonArray();
        for (int s = 0; s < inv.getSize(); s++) {
            ItemStack it = inv.getItem(s);
            if (it == null || it.getType().isAir()) continue;
            JsonObject j = itemJson(it);
            j.addProperty("s", s);
            i.add(j);
        }
        o.add("i", i);
        log(o.toString());
    }

    private void invDepois(InventoryHolder h) {
        if (h instanceof DoubleChest dc) {
            if (dc.getLeftSide() instanceof Chest a) invPendentes.add(a.getBlock());
            if (dc.getRightSide() instanceof Chest b) invPendentes.add(b.getBlock());
        } else if (h instanceof Container c) {
            invPendentes.add(c.getBlock());
        }
    }

    @EventHandler(priority = EventPriority.MONITOR)
    public void fechar(InventoryCloseEvent e) { invDepois(e.getInventory().getHolder(false)); }

    @EventHandler(ignoreCancelled = true, priority = EventPriority.MONITOR)
    public void funil(InventoryMoveItemEvent e) {
        invDepois(e.getSource().getHolder(false));
        invDepois(e.getDestination().getHolder(false));
    }

    // ---------- dano no corpo de quem está no Bedrock: vai para o jogador de verdade ----------
    @EventHandler(priority = EventPriority.HIGHEST)
    public void danoCorpo(EntityDamageEvent e) {
        if (!e.getEntity().getScoreboardTags().contains(TAG)) return;
        e.setCancelled(true);
        if (!(e instanceof EntityDamageByEntityEvent ev)) return;  // queda, fogo...: o Bedrock calcula sozinho
        Entity atk = ev.getDamager();
        if (atk instanceof Projectile p && p.getShooter() instanceof Entity s) atk = s;
        if (atk.getScoreboardTags().contains(TAG)) return;
        String nome = donoDoCorpo(e.getEntity().getUniqueId());
        if (nome == null) return;
        JsonObject o = new JsonObject();
        o.addProperty("t", "dano");
        o.addProperty("n", nome);
        o.addProperty("v", r2(e.getDamage()));
        if (atk instanceof Player p) {
            o.addProperty("a", p.getName());
            golpeDoJava.put(nome, new Golpe(p.getUniqueId(), p.getName(), System.currentTimeMillis()));
        } else o.addProperty("u", atk.getEntityId());
        log(o.toString());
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
    public void escorrer(BlockFromToEvent e) { depois(List.of(e.getToBlock()), 1); }  // água e lava

    @EventHandler(ignoreCancelled = true, priority = EventPriority.MONITOR)
    public void baldeVazio(PlayerBucketEmptyEvent e) { depois(List.of(e.getBlock()), 1); }

    @EventHandler(ignoreCancelled = true, priority = EventPriority.MONITOR)
    public void baldeCheio(PlayerBucketFillEvent e) { depois(List.of(e.getBlock()), 1); }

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
    public void saiu(PlayerQuitEvent e) {
        ultimaPos.remove(e.getPlayer().getName());
        fora.remove(e.getPlayer().getName());
        ultimaVida.remove(e.getPlayer().getName());
    }

    @EventHandler
    public void carregou(EntitiesLoadEvent e) {  // corpo velho de antes de reiniciar
        for (Entity en : e.getEntities()) {
            if (en.getScoreboardTags().contains(TAG) && !corpos.containsValue(en.getUniqueId())) en.remove();
        }
    }

    /** Carrega o chunk antes de pôr algo ali: no Paper 26 só perto de quem joga no Java fica carregado. */
    private void carregar(Location l) {
        String t = l.getWorld().getName() + ":" + (l.getBlockX() >> 4) + ":" + (l.getBlockZ() >> 4);
        if (tickets.add(t)) ticket(t, true);  // cadaSegundo tira quando não tiver mais corpo perto
    }

    private void corpo(String nome, Location l) {
        carregar(l);
        Entity e = corpos.containsKey(nome) ? Bukkit.getEntity(corpos.get(nome)) : null;
        if (e == null || !e.isValid()) {
            Mannequin m = l.getWorld().spawn(l, Mannequin.class, x -> {
                x.customName(Component.text(nome));
                x.setCustomNameVisible(true);
                x.setDescription(Component.text("Bedrock", NamedTextColor.GREEN));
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
                case "sai" -> { noBedrock.remove(a[1]); ultimoRank.remove(a[1]); tirarCorpo(a[1]); atualizarLista(); }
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
                case "j" -> evento(JsonParser.parseString(new String(Base64.getDecoder().decode(a[1]), StandardCharsets.UTF_8))
                        .getAsJsonObject());
                default -> { }
            }
        } catch (RuntimeException ex) {
            getLogger().fine("mcjb: comando ignorado: " + ex);
        }
    }

    private static Location lugar(JsonObject o) {
        World w = mundo(o.get("d").getAsString());
        return w == null ? null : new Location(w, o.get("x").getAsDouble(), o.get("y").getAsDouble(), o.get("z").getAsDouble());
    }

    /** Eventos que o .py manda em JSON (vindos do Bedrock). */
    private void evento(JsonObject o) {
        String n = o.has("n") ? o.get("n").getAsString() : "";
        switch (o.get("t").getAsString()) {
            case "tool" -> tool.evento(o);
            case "inv" -> {
                Location l = lugar(o);
                Inventory inv = l == null ? null : inventario(l.getBlock());
                if (inv == null) return;
                inv.clear();
                for (JsonElement e : o.getAsJsonArray("i")) {
                    int s = e.getAsJsonObject().get("s").getAsInt();
                    if (s >= 0 && s < inv.getSize()) inv.setItem(s, itemDe(e));
                }
            }
            case "equip" -> {  // o corpo segura e veste o mesmo que o jogador no Bedrock
                if (!(corpoDe(n) instanceof LivingEntity c) || c.getEquipment() == null) return;
                EntityEquipment eq = c.getEquipment();
                JsonArray i = o.getAsJsonArray("i");
                eq.setItemInMainHand(itemDe(i.get(0)));
                eq.setItemInOffHand(itemDe(i.get(1)));
                eq.setHelmet(itemDe(i.get(2)));
                eq.setChestplate(itemDe(i.get(3)));
                eq.setLeggings(itemDe(i.get(4)));
                eq.setBoots(itemDe(i.get(5)));
            }
            case "vida" -> {
                if (corpoDe(n) instanceof Mannequin m) {
                    m.setDescription(Component.text("Bedrock ❤ " + o.get("v").getAsString(), NamedTextColor.GREEN));
                }
            }
            case "bate" -> {  // quem está no Bedrock bateu: o corpo dele bate aqui
                Entity c = corpoDe(n);
                Entity alvo = o.has("u") ? vistos.get(o.get("u").getAsInt()) : Bukkit.getPlayerExact(o.get("a").getAsString());
                if (c == null || alvo == null || !alvo.isValid() || !(alvo instanceof org.bukkit.entity.Damageable d)) return;
                if (alvo instanceof Player pl) golpeDoBedrock.put(pl.getUniqueId(), new Golpe(Rank.id(n), n, System.currentTimeMillis()));
                if (o.has("dano")) {
                    d.damage(o.get("dano").getAsDouble(), c);  // flecha: o Bedrock já calculou
                } else {
                    d.damage(danoDaMao(c), c);  // soco/espada: calcula com o item que o corpo segura
                }
            }
            case "pega" -> {  // pegou do chão no Bedrock: sai daqui e vai para o inventário de lá
                Entity e = vistos.get(o.get("u").getAsInt());
                if (!(e instanceof Item item) || !item.isValid()) return;
                JsonObject g = new JsonObject();
                g.addProperty("t", "ganha");
                g.addProperty("n", n);
                g.add("i", itemJson(item.getItemStack()));
                item.remove();
                log(g.toString());
            }
            case "nasce" -> {  // mob ou item que nasceu no Bedrock passa a ser daqui
                Location l = lugar(o);
                if (l == null) return;
                carregar(l);
                String b = o.get("b").getAsString();
                if (b.equals("minecraft:item")) {
                    ItemStack it = itemDe(o.get("i"));
                    if (it != null) l.getWorld().dropItem(l, it);
                    return;
                }
                NamespacedKey k = NamespacedKey.fromString(b);
                EntityType t = k == null ? null : Registry.ENTITY_TYPE.get(k);
                if (t == null || !t.isSpawnable() || !t.isAlive()) return;
                Entity e = l.getWorld().spawnEntity(l, t, false);  // false: sem jóquei aleatório (strider com piglin, galinha com zumbi)
                if (o.has("bebe") && o.get("bebe").getAsBoolean() && e instanceof Ageable ag) ag.setBaby();
            }
            case "morreu" -> {  // morreu no Bedrock: quem matou ganha o rank (RankedSMPX)
                Rank r = Rank.achar();
                if (r == null) return;
                if (o.has("k")) {
                    String k = o.get("k").getAsString();
                    r.matou(Rank.id(k), k, Rank.id(n), n);
                } else if (golpeDoJava.get(n) instanceof Golpe g && g.recente()) {
                    r.matou(g.id(), g.nome(), Rank.id(n), n);
                }
                golpeDoJava.remove(n);
            }
            case "msg" -> {  // /dm de quem está no Bedrock para quem está no Java
                Player alvo = Bukkit.getPlayerExact(o.get("p").getAsString());
                if (alvo != null) alvo.sendMessage(Component.text(n + " (Bedrock) -> você: " + o.get("m").getAsString(), NamedTextColor.LIGHT_PURPLE));
            }
            default -> { }
        }
    }

    // ---------- quem está no Bedrock conta como online no Java (lista de servidores e /list) ----------
    @EventHandler
    public void contarNoPing(com.destroystokyo.paper.event.server.PaperServerListPingEvent e) {
        e.setNumPlayers(e.getNumPlayers() + noBedrock.size());
        for (String n : noBedrock) e.getListedPlayers().add(new com.destroystokyo.paper.event.server.PaperServerListPingEvent.ListedPlayerInfo(n, Rank.id(n)));
    }

    private static boolean ehList(String c) {
        c = c.trim().toLowerCase(Locale.ROOT);
        if (c.startsWith("/")) c = c.substring(1);
        return c.equals("list") || c.equals("minecraft:list");
    }

    private void lista(CommandSender s) {
        List<String> nomes = new ArrayList<>();
        for (Player p : Bukkit.getOnlinePlayers()) nomes.add(p.getName());
        nomes.addAll(noBedrock);
        s.sendMessage("There are " + nomes.size() + " of a max of " + Bukkit.getMaxPlayers() + " players online: " + String.join(", ", nomes));
    }

    /** O painel (porta 8081) não usa mais RCON: grava plugins/MCJBPonte/cmd/<id>.cmd e lê <id>.out com a resposta. */
    private void comandosDoPainel() {
        java.nio.file.Path d = getDataFolder().toPath().resolve("cmd");
        if (!Files.isDirectory(d)) return;
        try (var fs = Files.newDirectoryStream(d, "*.cmd")) {
            for (java.nio.file.Path f : fs) {
                String c = Files.readString(f).trim().replaceFirst("^/", "");
                Files.deleteIfExists(f);
                StringBuilder saida = new StringBuilder();
                CommandSender s = Bukkit.createCommandSender(m -> saida.append(PlainTextComponentSerializer.plainText().serialize(m)).append('\n'));
                try {
                    if (ehList(c)) lista(s);
                    else if (tool.barraBan(c, s)) { }
                    else if (!Bukkit.dispatchCommand(s, c)) saida.append("Comando desconhecido\n");
                } catch (RuntimeException e) {
                    saida.append("Erro: ").append(e.getMessage()).append('\n');
                }
                String n = f.getFileName().toString().replace(".cmd", "");
                java.nio.file.Path tmp = d.resolve(n + ".tmp");
                Files.writeString(tmp, saida.toString());
                Files.move(tmp, d.resolve(n + ".out"), java.nio.file.StandardCopyOption.ATOMIC_MOVE);
            }
        } catch (IOException e) {
            getLogger().warning("cmd do painel: " + e.getMessage());
        }
    }

    @EventHandler
    public void listConsole(org.bukkit.event.server.ServerCommandEvent e) {  // console e RCON (aba Jogadores do painel)
        if (ehList(e.getCommand())) { e.setCancelled(true); lista(e.getSender()); }
    }

    @EventHandler
    public void listJogador(org.bukkit.event.player.PlayerCommandPreprocessEvent e) {
        if (ehList(e.getMessage())) { e.setCancelled(true); lista(e.getPlayer()); }
    }

    /** Jogador do Java morto por quem está no Bedrock: o RankedSMPX não vê o assassino (é um corpo), então a ponte faz a troca. */
    @EventHandler
    public void mortoPeloBedrock(org.bukkit.event.entity.PlayerDeathEvent e) {
        Golpe g = golpeDoBedrock.remove(e.getEntity().getUniqueId());
        Rank r = e.getEntity().getKiller() == null && g != null && g.recente() ? Rank.achar() : null;
        if (r != null) r.matou(g.id(), g.nome(), e.getEntity().getUniqueId(), e.getEntity().getName());
    }

    /** A cada 5 s: rank e corações de quem está no Bedrock vão para lá (e quem entrou na temporada ganha rank). */
    private void enviarRanks() {
        Rank r = Rank.achar();
        if (r == null) return;
        for (String n : noBedrock) {
            UUID u = Rank.id(n);
            r.entrou(u);
            Integer rk = r.rank(u);
            String j = "{\"t\":\"rank\",\"n\":\"" + n + "\",\"r\":" + (rk == null ? 0 : rk) + ",\"h\":" + r2(r.coracoes(u)) + "}";
            if (!j.equals(ultimoRank.put(n, j))) log(j);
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
