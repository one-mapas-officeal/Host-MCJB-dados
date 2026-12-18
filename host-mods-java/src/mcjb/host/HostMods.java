package mcjb.host;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import net.kyori.adventure.text.Component;
import net.kyori.adventure.text.format.NamedTextColor;
import net.kyori.adventure.text.format.TextDecoration;
import org.bukkit.Bukkit;
import org.bukkit.GameMode;
import org.bukkit.Location;
import org.bukkit.Material;
import org.bukkit.NamespacedKey;
import org.bukkit.World;
import org.bukkit.WorldCreator;
import org.bukkit.entity.Player;
import org.bukkit.event.EventHandler;
import org.bukkit.event.Listener;
import org.bukkit.event.block.Action;
import org.bukkit.event.entity.EntityDamageEvent;
import org.bukkit.event.entity.FoodLevelChangeEvent;
import org.bukkit.event.entity.PlayerDeathEvent;
import org.bukkit.event.inventory.InventoryClickEvent;
import org.bukkit.event.inventory.InventoryType;
import org.bukkit.event.player.PlayerChangedWorldEvent;
import org.bukkit.event.player.PlayerDropItemEvent;
import org.bukkit.event.player.PlayerInteractEvent;
import org.bukkit.event.player.PlayerJoinEvent;
import org.bukkit.event.player.PlayerRespawnEvent;
import org.bukkit.generator.ChunkGenerator;
import org.bukkit.inventory.Inventory;
import org.bukkit.inventory.InventoryHolder;
import org.bukkit.inventory.ItemStack;
import org.bukkit.inventory.meta.ItemMeta;
import org.bukkit.persistence.PersistentDataType;
import org.bukkit.plugin.java.JavaPlugin;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.function.Consumer;

/** host-mods (Java): mundo "mcjb_lobby" (vazio, com uma ilha), barra de netherita "Servidores"
 *  (Survival com a Tool MCJB, Lobby e os servidores da Host) e volta para o lobby ao morrer sem cama.
 *  A ponte (MCJBPonte) não espelha mundos extras no Bedrock, então o lobby fica só no Java. */
public final class HostMods extends JavaPlugin implements Listener {
    static final String VPS = "51.161.105.250";  // shortcut: todos os servidores da Host ficam nesta VPS; mude aqui se trocar de VPS
    static final String API = "http://127.0.0.1:8080/api/servers";
    static final int R = 10;  // raio da ilha
    private NamespacedKey chave;
    private World lobby;

    @Override
    public void onEnable() {
        chave = new NamespacedKey(this, "servidores");
        lobby = new WorldCreator("mcjb_lobby").generator(new ChunkGenerator() { }).createWorld();  // gerador vazio: só ar
        lobby.setSpawnLocation(0, 101, 0);
        lobby.setTime(6000);
        lobby.setStorm(false);
        lobby.setGameRule(org.bukkit.GameRules.ADVANCE_TIME, false);
        lobby.setGameRule(org.bukkit.GameRules.ADVANCE_WEATHER, false);
        lobby.setGameRule(org.bukkit.GameRules.SPAWN_MOBS, false);
        for (int x = -R - 1; x <= R + 1; x++) {
            for (int z = -R - 1; z <= R + 1; z++) {
                boolean borda = Math.abs(x) > R || Math.abs(z) > R;
                if (!borda) lobby.getBlockAt(x, 100, z).setType(Material.QUARTZ_BLOCK);
                else for (int y = 101; y <= 103; y++) lobby.getBlockAt(x, y, z).setType(Material.BARRIER);
            }
        }
        getServer().getPluginManager().registerEvents(this, this);
    }

    private Location spawn() { return new Location(lobby, 0.5, 101, 0.5); }

    private boolean noLobby(Player p) { return p.getWorld().equals(lobby); }

    void irLobby(Player p) { p.teleport(spawn()); }

    void irSurvival(Player p) {
        Location cama = p.getRespawnLocation();
        p.teleport(cama != null ? cama : Bukkit.getWorlds().get(0).getSpawnLocation());
    }

    // ---------- o item ----------
    private boolean ehItem(ItemStack it) {
        return it != null && it.hasItemMeta() && it.getItemMeta().getPersistentDataContainer().has(chave);
    }

    private void darItem(Player p) {
        for (ItemStack it : p.getInventory().getContents()) if (ehItem(it)) return;
        ItemStack it = new ItemStack(Material.NETHERITE_INGOT);
        ItemMeta m = it.getItemMeta();
        m.customName(Component.text("Servidores", NamedTextColor.DARK_PURPLE).decoration(TextDecoration.ITALIC, false));
        m.lore(List.of(Component.text("Clique com o botão direito para escolher um servidor", NamedTextColor.GRAY)));
        m.getPersistentDataContainer().set(chave, PersistentDataType.BYTE, (byte) 1);
        it.setItemMeta(m);
        p.getInventory().addItem(it);
    }

    // ---------- entrar, morrer, trocar de mundo ----------
    @EventHandler
    public void entrou(PlayerJoinEvent e) {
        Player p = e.getPlayer();
        darItem(p);
        Bukkit.getScheduler().runTask(this, () -> {
            irLobby(p);
            p.setGameMode(GameMode.ADVENTURE);  // se já estava no lobby, não troca de mundo
        });
    }

    @EventHandler
    public void renasce(PlayerRespawnEvent e) {
        if (!e.isBedSpawn() && !e.isAnchorSpawn()) e.setRespawnLocation(spawn());  // sem cama: lobby
        Bukkit.getScheduler().runTask(this, () -> darItem(e.getPlayer()));
    }

    @EventHandler
    public void morreu(PlayerDeathEvent e) { e.getDrops().removeIf(this::ehItem); }

    @EventHandler
    public void trocouMundo(PlayerChangedWorldEvent e) {
        Player p = e.getPlayer();
        if (noLobby(p)) p.setGameMode(GameMode.ADVENTURE);
        else if (e.getFrom().equals(lobby)) p.setGameMode(GameMode.SURVIVAL);
    }

    @EventHandler
    public void dano(EntityDamageEvent e) { if (e.getEntity() instanceof Player p && noLobby(p)) e.setCancelled(true); }

    @EventHandler
    public void fome(FoodLevelChangeEvent e) { if (e.getEntity() instanceof Player p && noLobby(p)) e.setCancelled(true); }

    // ---------- o item não sai do inventário ----------
    @EventHandler
    public void largar(PlayerDropItemEvent e) { if (ehItem(e.getItemDrop().getItemStack())) e.setCancelled(true); }

    @EventHandler
    public void clicar(InventoryClickEvent e) {
        if (e.getView().getTopInventory().getHolder() instanceof Menu m) {
            e.setCancelled(true);
            if (e.getClickedInventory() == e.getView().getTopInventory() && e.getWhoClicked() instanceof Player p) {
                Consumer<Player> a = m.acoes.get(e.getSlot());
                if (a != null) { p.closeInventory(); a.accept(p); }
            }
            return;
        }
        boolean outro = e.getView().getTopInventory().getType() != InventoryType.CRAFTING;
        if (outro && (ehItem(e.getCurrentItem()) || ehItem(e.getCursor())
                || (e.getHotbarButton() >= 0 && ehItem(e.getWhoClicked().getInventory().getItem(e.getHotbarButton())))))
            e.setCancelled(true);
    }

    @EventHandler
    public void usar(PlayerInteractEvent e) {
        if ((e.getAction() == Action.RIGHT_CLICK_AIR || e.getAction() == Action.RIGHT_CLICK_BLOCK) && ehItem(e.getItem())) {
            e.setCancelled(true);
            menu(e.getPlayer());
        }
    }

    // ---------- menu ----------
    static final class Menu implements InventoryHolder {
        final Inventory inv;
        final java.util.Map<Integer, Consumer<Player>> acoes = new java.util.HashMap<>();
        Menu(int linhas) { inv = Bukkit.createInventory(this, linhas * 9, Component.text("Servidores")); }
        @Override public Inventory getInventory() { return inv; }
        void botao(int slot, Material m, Component nome, List<Component> lore, Consumer<Player> a) {
            ItemStack it = new ItemStack(m);
            ItemMeta im = it.getItemMeta();
            im.customName(nome.decoration(TextDecoration.ITALIC, false));
            im.lore(lore);
            it.setItemMeta(im);
            inv.setItem(slot, it);
            acoes.put(slot, a);
        }
    }

    private void menu(Player p) {
        Bukkit.getScheduler().runTaskAsynchronously(this, () -> {
            List<JsonObject> lista = servidores();
            Bukkit.getScheduler().runTask(this, () -> abrir(p, lista));
        });
    }

    private void abrir(Player p, List<JsonObject> lista) {
        List<JsonObject> outros = lista.stream().filter(s -> s.get("java_port").getAsInt() != Bukkit.getPort()).limit(45).toList();
        Menu m = new Menu(1 + (outros.size() + 8) / 9);
        m.botao(0, Material.GRASS_BLOCK, Component.text("Survival", NamedTextColor.GREEN),
                List.of(Component.text("Com a Tool MCJB", NamedTextColor.GRAY)), this::irSurvival);
        m.botao(1, Material.ENDER_PEARL, Component.text("Lobby", NamedTextColor.DARK_PURPLE), List.of(), this::irLobby);
        int i = 9;
        for (JsonObject s : outros) {
            String nome = s.get("name").getAsString();
            int porta = s.get("java_port").getAsInt();
            boolean on = s.has("online") && s.get("online").getAsBoolean();
            m.botao(i++, on ? Material.LIME_CONCRETE : Material.RED_CONCRETE, Component.text(nome, NamedTextColor.WHITE),
                    List.of(Component.text(on ? "Online" : "Offline", on ? NamedTextColor.GREEN : NamedTextColor.RED),
                            Component.text(s.get("max_players").getAsInt() + " jogadores", NamedTextColor.GRAY)),
                    q -> {
                        q.sendMessage(Component.text("Indo para " + nome + "...", NamedTextColor.YELLOW));
                        q.transfer(VPS, porta);
                    });
        }
        p.openInventory(m.getInventory());
    }

    private List<JsonObject> servidores() {
        List<JsonObject> r = new ArrayList<>();
        try (HttpClient c = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(3)).build()) {
            HttpResponse<String> res = c.send(HttpRequest.newBuilder(URI.create(API)).timeout(Duration.ofSeconds(5)).build(),
                    HttpResponse.BodyHandlers.ofString());
            for (JsonElement e : JsonParser.parseString(res.body()).getAsJsonObject().getAsJsonArray("servidores"))
                r.add(e.getAsJsonObject());
        } catch (Exception e) {  // API fora do ar: o menu abre só com Survival e Lobby
            getLogger().warning("Lista de servidores: " + e.getMessage());
        }
        return r;
    }
}
