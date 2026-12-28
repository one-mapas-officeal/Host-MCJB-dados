package mcjb.ponte;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import io.papermc.paper.event.player.AsyncChatEvent;
import net.kyori.adventure.inventory.Book;
import net.kyori.adventure.text.Component;
import net.kyori.adventure.text.event.ClickEvent;
import net.kyori.adventure.text.format.NamedTextColor;
import net.kyori.adventure.text.format.TextDecoration;
import net.kyori.adventure.text.serializer.plain.PlainTextComponentSerializer;
import org.bukkit.Bukkit;
import org.bukkit.Location;
import org.bukkit.Material;
import org.bukkit.NamespacedKey;
import org.bukkit.World;
import org.bukkit.entity.Entity;
import org.bukkit.entity.Player;
import org.bukkit.event.EventHandler;
import org.bukkit.event.Listener;
import org.bukkit.event.entity.PlayerDeathEvent;
import org.bukkit.event.inventory.ClickType;
import org.bukkit.event.inventory.InventoryClickEvent;
import org.bukkit.event.inventory.InventoryDragEvent;
import org.bukkit.event.inventory.InventoryType;
import org.bukkit.event.player.PlayerDropItemEvent;
import org.bukkit.event.player.PlayerInteractEntityEvent;
import org.bukkit.event.player.PlayerInteractEvent;
import org.bukkit.event.player.PlayerCommandPreprocessEvent;
import org.bukkit.event.player.PlayerJoinEvent;
import org.bukkit.event.player.PlayerLoginEvent;
import org.bukkit.event.server.ServerCommandEvent;
import org.bukkit.command.CommandSender;
import io.papermc.paper.chat.ChatRenderer;
import org.bukkit.event.player.PlayerQuitEvent;
import org.bukkit.event.player.PlayerRespawnEvent;
import org.bukkit.inventory.Inventory;
import org.bukkit.inventory.InventoryHolder;
import org.bukkit.inventory.ItemStack;
import org.bukkit.inventory.meta.ItemMeta;
import org.bukkit.persistence.PersistentDataType;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ThreadLocalRandom;
import java.util.function.Consumer;

/** Tool MCJB: item de menu que todo mundo ganha (Discord, servidor da Host, casas, RTP, teleporte, warps, admin).
 *  Descrição, warps e ajustes do dono ficam aqui (tool.json) e vão para o Bedrock pela ponte. */
final class Tool implements Listener {
    static final String NOME = "Tool MCJB";
    static final int MAX_CASAS = 5;
    private final Ponte p;
    private final NamespacedKey chave, casasK;
    private final Path arq;
    private JsonObject cfg;
    private final Map<UUID, Location> volta = new HashMap<>();
    private final Map<String, Map<String, Pedido>> pedidos = new HashMap<>();  // alvo -> quem pediu -> pedido
    private final Map<UUID, Consumer<String>> esperando = new HashMap<>();   // próxima mensagem do chat vira texto
    static final String BETA = "beta-teste";
    private static final Pattern BAN = Pattern.compile("^/?(?:[\\w-]+:)?(?:ban|ban-ip|banip|ipban|tempban|tban)\\s+(\\S+)", Pattern.CASE_INSENSITIVE);
    private final Set<String> betas = new HashSet<>();  // nomes (minúsculo) vistos com a tag, para valer também offline
    private final Path betaArq, termosArq, termosVistoArq;
    private final Set<String> termosViram = new HashSet<>();  // UUIDs de quem já viu os termos de uso

    record Pedido(String modo, boolean bedrock, long quando) {
        boolean vale() { return System.currentTimeMillis() - quando < 120_000; }
    }

    Tool(Ponte p) {
        this.p = p;
        chave = new NamespacedKey(p, "tool");
        casasK = new NamespacedKey(p, "casas");
        arq = p.getDataFolder().toPath().resolve("tool.json");
        betaArq = p.getDataFolder().toPath().resolve("beta-teste.txt");
        termosArq = p.getDataFolder().toPath().resolve("termos.txt");          // escrito pelo bedrock on java.py
        termosVistoArq = p.getDataFolder().toPath().resolve("termos-viram.txt");
        try { Files.readAllLines(termosVistoArq).forEach(l -> { if (!l.isBlank()) termosViram.add(l.trim()); }); } catch (IOException ignored) { }
        try { Files.readAllLines(betaArq).forEach(l -> { if (!l.isBlank()) betas.add(l.trim().toLowerCase()); }); } catch (IOException ignored) { }
        try {
            cfg = JsonParser.parseString(Files.readString(arq)).getAsJsonObject();
        } catch (IOException | RuntimeException e) {
            cfg = new JsonObject();
        }
        if (!cfg.has("desc")) cfg.addProperty("desc", "");
        if (!cfg.has("discord")) cfg.addProperty("discord", "https://discord.gg/hyJArcw3uK");
        if (!cfg.has("host")) cfg.addProperty("host", "");
        if (!cfg.has("liberado")) cfg.addProperty("liberado", false);
        if (!cfg.has("warps")) cfg.add("warps", new JsonArray());
    }

    // ---------- configuração (vale nos dois: Java guarda, Bedrock recebe) ----------
    private void salvar() {
        try {
            Files.createDirectories(arq.getParent());
            Files.writeString(arq, cfg.toString(), StandardCharsets.UTF_8);
        } catch (IOException e) {
            p.getLogger().warning("tool.json: " + e.getMessage());
        }
        enviarCfg();
    }

    void enviarCfg() {
        JsonObject o = msg("cfg");
        o.add("cfg", cfg);
        p.log(o.toString());
    }

    private static JsonObject msg(String a) {
        JsonObject o = new JsonObject();
        o.addProperty("t", "tool");
        o.addProperty("a", a);
        return o;
    }

    private static String s(JsonObject o, String k) {
        return o.has(k) ? o.get(k).getAsString() : "";
    }

    /** Mudança vinda do Bedrock (o script já viu se é OP; o .py já viu se é o dono). */
    private void mudar(String campo, JsonObject o) {
        switch (campo) {
            case "desc" -> cfg.addProperty("desc", limite(s(o, "valor"), 300));
            case "discord" -> { if (s(o, "valor").matches("https://\\S{3,100}")) cfg.addProperty("discord", s(o, "valor")); }
            case "host" -> { if (s(o, "valor").matches("([A-Za-z0-9.-]{1,80}(:\\d{1,5})?)?")) cfg.addProperty("host", s(o, "valor")); }
            case "liberado" -> cfg.addProperty("liberado", o.has("valor") && o.get("valor").getAsBoolean());
            case "warp+" -> criarWarp(limite(s(o, "nome"), 24), s(o, "d"), o.get("x").getAsDouble(), o.get("y").getAsDouble(), o.get("z").getAsDouble());
            case "warp-" -> apagarWarp(s(o, "nome"));
            default -> { return; }
        }
        salvar();
    }

    private static String limite(String t, int n) {
        t = t.replace('\n', ' ').trim();
        return t.length() > n ? t.substring(0, n) : t;
    }

    private void criarWarp(String nome, String d, double x, double y, double z) {
        if (nome.isEmpty()) return;
        apagarWarp(nome);
        JsonArray ws = cfg.getAsJsonArray("warps");
        if (ws.size() >= 15) return;
        JsonObject w = new JsonObject();
        w.addProperty("nome", nome);
        w.addProperty("d", d);
        w.addProperty("x", Math.round(x * 10) / 10.0);
        w.addProperty("y", Math.round(y * 10) / 10.0);
        w.addProperty("z", Math.round(z * 10) / 10.0);
        ws.add(w);
    }

    private void apagarWarp(String nome) {
        JsonArray ws = cfg.getAsJsonArray("warps");
        for (int i = ws.size() - 1; i >= 0; i--) if (s(ws.get(i).getAsJsonObject(), "nome").equals(nome)) ws.remove(i);
    }

    private static Location lugar(JsonObject o) {
        World w = Ponte.mundo(s(o, "d").equals("minecraft:nether") ? "minecraft:the_nether" : s(o, "d"));
        return w == null ? null : new Location(w, o.get("x").getAsDouble(), o.get("y").getAsDouble(), o.get("z").getAsDouble());
    }

    // ---------- eventos que chegam do Bedrock ----------
    void evento(JsonObject o) {
        String n = s(o, "n");
        switch (s(o, "a")) {
            case "quero" -> enviarCfg();
            case "muda" -> mudar(s(o, "campo"), o);
            case "tpa" -> {  // quem está no Bedrock (n) pede RTP para quem está no Java (alvo)
                Player alvo = Bukkit.getPlayerExact(s(o, "alvo"));
                if (alvo != null) guardar(alvo, n, s(o, "modo"), true);
            }
            case "tpaok" -> {  // quem está no Bedrock aceitou: o do Java (n) vai até lá
                Player pl = Bukkit.getPlayerExact(n);
                Location l = lugar(o);
                if (pl != null && l != null) tp(pl, l, "RTP aceito!");
            }
            case "tpano" -> {
                Player pl = Bukkit.getPlayerExact(n);
                if (pl != null) pl.sendMessage(Component.text(s(o, "alvo") + " recusou seu RTP", NamedTextColor.RED));
            }
            case "anuncio" -> anunciar(s(o, "texto"), false);
            case "mundo" -> mundo(s(o, "cmd"), false);
            default -> { }
        }
    }

    // ---------- o item ----------
    private boolean ehTool(ItemStack it) {
        return it != null && it.hasItemMeta() && it.getItemMeta().getPersistentDataContainer().has(chave);
    }

    private void darTool(Player pl) {
        for (ItemStack it : pl.getInventory().getContents()) if (ehTool(it)) return;
        ItemStack it = new ItemStack(Material.NETHER_STAR);
        ItemMeta m = it.getItemMeta();
        m.customName(Component.text(NOME, NamedTextColor.AQUA).decoration(TextDecoration.ITALIC, false));
        m.lore(List.of(Component.text("Clique com o botão direito para abrir", NamedTextColor.GRAY)));
        m.getPersistentDataContainer().set(chave, PersistentDataType.BYTE, (byte) 1);
        it.setItemMeta(m);
        pl.getInventory().addItem(it);
    }

    @EventHandler
    public void entrou(PlayerJoinEvent e) {
        darTool(e.getPlayer());
        ehBeta(e.getPlayer().getName());
        Player pl = e.getPlayer();
        if (termosViram.contains(pl.getUniqueId().toString())) return;
        Bukkit.getScheduler().runTaskLater(p, () -> {  // termos de uso: uma vez só por jogador
            if (!pl.isOnline() || !termosViram.add(pl.getUniqueId().toString())) return;
            try {
                List<Component> pags = new ArrayList<>();
                for (String t : Files.readString(termosArq, StandardCharsets.UTF_8).split("\f")) pags.add(Component.text(t));
                pl.openBook(Book.book(Component.text("Termos de uso"), Component.text("Host MCJB"), pags));
                Files.write(termosVistoArq, termosViram);
            } catch (IOException ignored) { }
        }, 40);
    }

    // ---------- Tag beta-teste: não pode ser banido e fala com §4[beta tester] ----------
    boolean ehBeta(String nome) {
        Player q = Bukkit.getPlayerExact(nome);
        String k = nome.toLowerCase();
        if (q != null) {
            boolean tem = q.getScoreboardTags().contains(BETA);
            if (tem ? betas.add(k) : betas.remove(k)) {
                try { Files.write(betaArq, betas); } catch (IOException ignored) { }
            }
            return tem;
        }
        return betas.contains(k);
    }

    /** true = é um /ban (ou parecido) contra um beta tester: o comando não roda. */
    boolean barraBan(String comando, CommandSender s) {
        Matcher m = BAN.matcher(comando.trim());
        if (!m.find() || !ehBeta(m.group(1))) return false;
        s.sendMessage(Component.text(m.group(1) + " é beta tester e não pode ser banido", NamedTextColor.RED));
        return true;
    }

    @EventHandler
    public void comandoJogador(PlayerCommandPreprocessEvent e) { if (barraBan(e.getMessage(), e.getPlayer())) e.setCancelled(true); }

    @EventHandler
    public void comandoConsole(ServerCommandEvent e) { if (barraBan(e.getCommand(), e.getSender())) e.setCancelled(true); }

    @EventHandler
    @SuppressWarnings("deprecation")
    public void login(PlayerLoginEvent e) {  // pega ban feito por qualquer outro caminho
        if (e.getResult() != PlayerLoginEvent.Result.KICK_BANNED || !betas.contains(e.getPlayer().getName().toLowerCase())) return;
        Bukkit.dispatchCommand(Bukkit.getConsoleSender(), "pardon " + e.getPlayer().getName());
        e.allow();
    }

    @EventHandler(ignoreCancelled = true)
    public void chatBeta(AsyncChatEvent e) {
        if (!e.getPlayer().getScoreboardTags().contains(BETA)) return;
        ChatRenderer r = e.renderer();
        e.renderer((src, nome, msg, quem) -> (quem instanceof org.bukkit.command.ConsoleCommandSender ? Component.text("[beta tester] ") : Component.text("[beta tester] ", NamedTextColor.DARK_RED)).append(r.render(src, nome, msg, quem)));
    }

    @EventHandler
    public void renasceu(PlayerRespawnEvent e) { Bukkit.getScheduler().runTask(p, () -> darTool(e.getPlayer())); }

    @EventHandler
    public void saiu(PlayerQuitEvent e) {
        esperando.remove(e.getPlayer().getUniqueId());
        volta.remove(e.getPlayer().getUniqueId());
    }

    @EventHandler
    public void morreu(PlayerDeathEvent e) {  // a Tool não cai: volta ao renascer
        e.getDrops().removeIf(this::ehTool);
        volta.put(e.getEntity().getUniqueId(), e.getEntity().getLocation());
    }

    @EventHandler
    public void largar(PlayerDropItemEvent e) {
        if (ehTool(e.getItemDrop().getItemStack())) e.setCancelled(true);
    }

    @EventHandler
    public void moldura(PlayerInteractEntityEvent e) {
        if (ehTool(e.getPlayer().getInventory().getItem(e.getHand()))) e.setCancelled(true);
    }

    @EventHandler
    public void usar(PlayerInteractEvent e) {
        if (e.getAction().isRightClick() && ehTool(e.getItem())) {
            e.setCancelled(true);
            abrir(e.getPlayer());
        }
    }

    @EventHandler
    public void clicar(InventoryClickEvent e) {
        if (e.getView().getTopInventory().getHolder() instanceof Menu m) {
            e.setCancelled(true);
            if (e.getClickedInventory() == m.getInventory() && m.acoes.containsKey(e.getSlot())) {
                Consumer<ClickType> a = m.acoes.get(e.getSlot());
                Bukkit.getScheduler().runTask(p, () -> a.accept(e.getClick()));
            }
            return;
        }
        if (e.getView().getTopInventory().getType() == InventoryType.CRAFTING) return;  // só o inventário do jogador aberto
        ItemStack tecla = e.getClick() == ClickType.NUMBER_KEY ? e.getWhoClicked().getInventory().getItem(e.getHotbarButton()) : null;
        if (ehTool(e.getCurrentItem()) || ehTool(e.getCursor()) || ehTool(tecla)) e.setCancelled(true);  // não vai para baú
    }

    @EventHandler
    public void arrastar(InventoryDragEvent e) {
        if (e.getView().getTopInventory().getHolder() instanceof Menu
                || (e.getView().getTopInventory().getType() != InventoryType.CRAFTING && ehTool(e.getOldCursor()))) e.setCancelled(true);
    }

    @EventHandler
    public void chat(AsyncChatEvent e) {
        Consumer<String> c = esperando.remove(e.getPlayer().getUniqueId());
        if (c == null) return;
        e.setCancelled(true);
        String t = PlainTextComponentSerializer.plainText().serialize(e.message()).trim();
        Bukkit.getScheduler().runTask(p, () -> {
            if (t.equalsIgnoreCase("cancelar")) e.getPlayer().sendMessage(Component.text("Cancelado", NamedTextColor.GRAY));
            else c.accept(t);
        });
    }

    private void perguntar(Player pl, String pergunta, Consumer<String> c) {
        pl.closeInventory();
        esperando.put(pl.getUniqueId(), c);
        pl.sendMessage(Component.text(pergunta + " (escreva no chat, ou \"cancelar\")", NamedTextColor.YELLOW));
    }

    // ---------- menus ----------
    static final class Menu implements InventoryHolder {
        private final Inventory inv;
        final Map<Integer, Consumer<ClickType>> acoes = new HashMap<>();

        Menu(String titulo, int linhas) { inv = Bukkit.createInventory(this, linhas * 9, Component.text(titulo)); }

        Menu botao(int slot, Material mat, String nome, Consumer<ClickType> acao, String... lore) {
            ItemStack it = new ItemStack(mat);
            ItemMeta m = it.getItemMeta();
            m.customName(Component.text(nome, NamedTextColor.YELLOW).decoration(TextDecoration.ITALIC, false));
            List<Component> l = new ArrayList<>();
            for (String x : lore) l.add(Component.text(x, NamedTextColor.GRAY).decoration(TextDecoration.ITALIC, false));
            m.lore(l);
            it.setItemMeta(m);
            inv.setItem(slot, it);
            acoes.put(slot, acao);
            return this;
        }

        @Override
        public Inventory getInventory() { return inv; }
    }

    private void abrir(Player pl) {
        String desc = s(cfg, "desc");
        int pend = pendentes(pl.getName()).size();
        Menu m = new Menu(NOME, 3)
                .botao(10, Material.BOOK, "Discord", c -> discord(pl), "Link do nosso Discord")
                .botao(11, Material.ENDER_PEARL, "Servidor da Host", c -> host(pl), "Ir para o servidor da Host")
                .botao(12, Material.PAPER, "Descrição do servidor", c -> descricao(pl, c),
                        desc.isEmpty() ? "(sem descrição)" : desc, pl.isOp() ? "Botão direito: editar (OP)" : "")
                .botao(13, Material.RED_BED, "Casas", c -> casas(pl), "Suas bases (até " + MAX_CASAS + ")")
                .botao(14, Material.ENDER_EYE, "RTP" + (pend > 0 ? " (" + pend + " pedido" + (pend > 1 ? "s" : "") + ")" : ""),
                        c -> rtp(pl), "Ir até um jogador ou trazer ele")
                .botao(15, Material.COMPASS, "Teleporte", c -> teleporte(pl), "Spawn, voltar e aleatório")
                .botao(16, Material.LODESTONE, "Warps", c -> warps(pl), "Lugares do servidor");
        if (pl.isOp()) m.botao(22, Material.COMMAND_BLOCK, "Admin (OP)", c -> admin(pl), "Jogadores, tempo, clima, anúncio");
        pl.openInventory(m.getInventory());
    }

    private void discord(Player pl) {
        pl.closeInventory();
        String url = s(cfg, "discord");
        pl.sendMessage(Component.text("Discord da Host MCJB: ", NamedTextColor.BLUE)
                .append(Component.text(url, NamedTextColor.AQUA, TextDecoration.UNDERLINED).clickEvent(ClickEvent.openUrl(url))));
    }

    private void host(Player pl) {
        pl.closeInventory();
        String h = s(cfg, "host");
        if (!cfg.get("liberado").getAsBoolean() || h.isEmpty()) {
            pl.sendMessage(Component.text("Em breve: o servidor da Host está em desenvolvimento", NamedTextColor.YELLOW));
            return;
        }
        String[] hp = h.split(":");
        pl.transfer(hp[0], hp.length > 1 ? Integer.parseInt(hp[1]) : 25565);
    }

    private void descricao(Player pl, ClickType c) {
        if (c.isRightClick() && pl.isOp()) {
            perguntar(pl, "Escreva a nova descrição do servidor", t -> {
                cfg.addProperty("desc", limite(t, 300));
                salvar();
                pl.sendMessage(Component.text("Descrição salva (Java e Bedrock)", NamedTextColor.GREEN));
            });
            return;
        }
        pl.closeInventory();
        String d = s(cfg, "desc");
        pl.sendMessage(Component.text(d.isEmpty() ? "O servidor ainda não tem descrição" : d, NamedTextColor.GOLD));
    }

    private void tp(Player pl, Location l, String aviso) {
        volta.put(pl.getUniqueId(), pl.getLocation());
        pl.teleport(l);
        if (aviso != null) pl.sendMessage(Component.text(aviso, NamedTextColor.GREEN));
    }

    // ---------- casas ----------
    private Map<String, JsonObject> lerCasas(Player pl) {
        Map<String, JsonObject> r = new LinkedHashMap<>();
        String j = pl.getPersistentDataContainer().get(casasK, PersistentDataType.STRING);
        if (j != null) JsonParser.parseString(j).getAsJsonObject().entrySet().forEach(e -> r.put(e.getKey(), e.getValue().getAsJsonObject()));
        return r;
    }

    private void gravarCasas(Player pl, Map<String, JsonObject> c) {
        JsonObject o = new JsonObject();
        c.forEach(o::add);
        pl.getPersistentDataContainer().set(casasK, PersistentDataType.STRING, o.toString());
    }

    private static boolean noLobby(Player pl) {
        if (Ponte.dim(pl.getWorld()) != null) return false;
        pl.sendMessage(Component.text("Isso não dá para fazer no lobby", NamedTextColor.RED));
        return true;
    }

    private static JsonObject ponto(Location l) {
        JsonObject o = new JsonObject();
        o.addProperty("d", Ponte.dim(l.getWorld()));
        o.addProperty("x", Math.round(l.getX() * 10) / 10.0);
        o.addProperty("y", Math.round(l.getY() * 10) / 10.0);
        o.addProperty("z", Math.round(l.getZ() * 10) / 10.0);
        return o;
    }

    private void casas(Player pl) {
        Map<String, JsonObject> c = lerCasas(pl);
        Menu m = new Menu("Casas (" + c.size() + "/" + MAX_CASAS + ")", 2);
        int i = 0;
        for (Map.Entry<String, JsonObject> e : c.entrySet()) {
            JsonObject l = e.getValue();
            m.botao(i++, Material.RED_BED, e.getKey(), k -> {
                if (k.isShiftClick()) {
                    c.remove(e.getKey());
                    gravarCasas(pl, c);
                    pl.sendMessage(Component.text("Casa \"" + e.getKey() + "\" apagada", NamedTextColor.YELLOW));
                    casas(pl);
                } else {
                    Location loc = lugar(l);
                    if (loc != null) tp(pl, loc, "Indo para \"" + e.getKey() + "\"");
                }
            }, Math.round(l.get("x").getAsDouble()) + " " + Math.round(l.get("y").getAsDouble()) + " " + Math.round(l.get("z").getAsDouble()),
                    "Clique: ir", "Shift + clique: apagar");
        }
        if (c.size() < MAX_CASAS) m.botao(13, Material.LIME_DYE, "+ Nova casa aqui", k -> perguntar(pl, "Nome da casa", t -> {
            Map<String, JsonObject> c2 = lerCasas(pl);
            String nome = limite(t, 24);
            if (nome.isEmpty() || (!c2.containsKey(nome) && c2.size() >= MAX_CASAS)) return;
            if (noLobby(pl)) return;
            c2.put(nome, ponto(pl.getLocation()));
            gravarCasas(pl, c2);
            pl.sendMessage(Component.text("Casa \"" + nome + "\" salva", NamedTextColor.GREEN));
        }));
        m.botao(17, Material.ARROW, "Voltar", k -> abrir(pl));
        pl.openInventory(m.getInventory());
    }

    // ---------- RTP: pedido para ir até alguém ou trazer alguém (Java e Bedrock) ----------
    private Map<String, Pedido> pendentes(String alvo) {
        Map<String, Pedido> m = pedidos.computeIfAbsent(alvo, k -> new LinkedHashMap<>());
        m.values().removeIf(x -> !x.vale());
        return m;
    }

    private void guardar(Player alvo, String de, String modo, boolean bedrock) {
        if (!modo.equals("ir") && !modo.equals("trazer")) return;
        pendentes(alvo.getName()).put(de, new Pedido(modo, bedrock, System.currentTimeMillis()));
        alvo.sendMessage(Component.text(de + " quer te dar um RTP (" + (modo.equals("ir") ? "ele quer ir até você" : "ele quer que você vá lá")
                + "). Para aceitar, vá na sua Tool MCJB na aba RTP e aceite", NamedTextColor.LIGHT_PURPLE));
    }

    private void rtp(Player pl) {
        Menu m = new Menu("RTP", 6);
        int i = 0;
        for (Map.Entry<String, Pedido> e : new ArrayList<>(pendentes(pl.getName()).entrySet())) {
            if (i >= 9) break;
            String de = e.getKey();
            m.botao(i++, Material.PAPER, "Pedido de " + de, k -> {
                if (k.isRightClick()) recusar(pl, de); else aceitar(pl, de);
                pl.closeInventory();
            }, e.getValue().modo().equals("ir") ? "Quer ir até você" : "Quer que você vá lá", "Clique: aceitar", "Botão direito: recusar");
        }
        i = 9;
        List<String[]> todos = new ArrayList<>();
        for (Player q : Bukkit.getOnlinePlayers()) if (!q.equals(pl)) todos.add(new String[]{q.getName(), ""});
        for (String n : p.noBedrock) todos.add(new String[]{n, "b"});
        for (String[] t : todos) {
            if (i >= 53) break;
            m.botao(i++, Material.PLAYER_HEAD, t[0] + (t[1].isEmpty() ? "" : " (Bedrock)"), k -> {
                pedir(pl, t[0], !t[1].isEmpty(), k.isRightClick() ? "trazer" : "ir");
                pl.closeInventory();
            }, "Clique: ir até ele", "Botão direito: trazer ele até você");
        }
        m.botao(53, Material.ARROW, "Voltar", k -> abrir(pl));
        pl.openInventory(m.getInventory());
    }

    private void pedir(Player pl, String alvo, boolean bedrock, String modo) {
        if (bedrock) {
            JsonObject o = msg("tpa");
            o.addProperty("n", pl.getName());
            o.addProperty("alvo", alvo);
            o.addProperty("modo", modo);
            p.log(o.toString());
        } else {
            Player q = Bukkit.getPlayerExact(alvo);
            if (q == null) return;
            guardar(q, pl.getName(), modo, false);
        }
        pl.sendMessage(Component.text("Pedido de RTP enviado para " + alvo, NamedTextColor.GREEN));
    }

    private void aceitar(Player pl, String de) {
        Pedido x = pendentes(pl.getName()).remove(de);
        if (x == null) return;
        if (!x.bedrock()) {
            Player q = Bukkit.getPlayerExact(de);
            if (q == null) {
                pl.sendMessage(Component.text(de + " não está mais online", NamedTextColor.RED));
            } else if (x.modo().equals("ir")) {
                tp(q, pl.getLocation(), "RTP aceito por " + pl.getName());
            } else {
                tp(pl, q.getLocation(), "Indo até " + de);
            }
        } else if (x.modo().equals("ir")) {  // quem está no Bedrock vem até aqui
            if (noLobby(pl)) return;
            JsonObject o = ponto(pl.getLocation());
            o.addProperty("t", "tool");
            o.addProperty("a", "tpaok");
            o.addProperty("n", de);
            p.log(o.toString());
            pl.sendMessage(Component.text("RTP aceito: " + de + " está vindo", NamedTextColor.GREEN));
        } else {  // vai até o corpo de quem está no Bedrock
            Entity c = p.corpoDe(de);
            if (c == null || !c.isValid()) pl.sendMessage(Component.text(de + " não está mais online", NamedTextColor.RED));
            else tp(pl, c.getLocation(), "Indo até " + de);
        }
    }

    private void recusar(Player pl, String de) {
        Pedido x = pendentes(pl.getName()).remove(de);
        if (x == null) return;
        if (x.bedrock()) {
            JsonObject o = msg("tpano");
            o.addProperty("n", de);
            o.addProperty("alvo", pl.getName());
            p.log(o.toString());
        } else {
            Player q = Bukkit.getPlayerExact(de);
            if (q != null) q.sendMessage(Component.text(pl.getName() + " recusou seu RTP", NamedTextColor.RED));
        }
    }

    // ---------- teleporte ----------
    private void teleporte(Player pl) {
        Menu m = new Menu("Teleporte", 1);
        m.botao(2, Material.GRASS_BLOCK, "Spawn", k -> tp(pl, Bukkit.getWorlds().get(0).getSpawnLocation(), "Indo para o spawn"))
                .botao(4, Material.CLOCK, "Voltar", k -> {
                    Location l = volta.get(pl.getUniqueId());
                    if (l == null) pl.sendMessage(Component.text("Nenhum lugar para voltar", NamedTextColor.RED));
                    else tp(pl, l, "Voltando");
                }, "Último lugar antes de teleportar ou morrer")
                .botao(6, Material.ENDER_PEARL, "Aleatório", k -> aleatorio(pl), "Lugar aleatório no mundo normal")
                .botao(8, Material.ARROW, "Voltar ao menu", k -> abrir(pl));
        pl.openInventory(m.getInventory());
    }

    private void aleatorio(Player pl) {
        World w = Bukkit.getWorlds().get(0);
        ThreadLocalRandom r = ThreadLocalRandom.current();
        int x = (r.nextBoolean() ? 1 : -1) * r.nextInt(500, 5000), z = (r.nextBoolean() ? 1 : -1) * r.nextInt(500, 5000);
        tp(pl, w.getHighestBlockAt(x, z).getLocation().add(0.5, 1, 0.5), "Teleportado para " + x + " " + z);
    }

    // ---------- warps ----------
    private void warps(Player pl) {
        Menu m = new Menu("Warps", 2);
        int i = 0;
        for (JsonElement el : cfg.getAsJsonArray("warps")) {
            JsonObject w = el.getAsJsonObject();
            String nome = s(w, "nome");
            m.botao(i++, Material.LODESTONE, nome, k -> {
                if (k.isShiftClick() && pl.isOp()) {
                    apagarWarp(nome);
                    salvar();
                    warps(pl);
                } else {
                    Location l = lugar(w);
                    if (l != null) tp(pl, l, "Indo para o warp " + nome);
                }
            }, "Clique: ir", pl.isOp() ? "Shift + clique: apagar (OP)" : "");
        }
        if (pl.isOp()) m.botao(16, Material.LIME_DYE, "+ Criar warp aqui (OP)", k -> perguntar(pl, "Nome do warp", t -> {
            if (noLobby(pl)) return;
            Location l = pl.getLocation();
            criarWarp(limite(t, 24), Ponte.dim(l.getWorld()), l.getX(), l.getY(), l.getZ());
            salvar();
            pl.sendMessage(Component.text("Warp salvo (Java e Bedrock)", NamedTextColor.GREEN));
        }));
        m.botao(17, Material.ARROW, "Voltar", k -> abrir(pl));
        pl.openInventory(m.getInventory());
    }

    // ---------- admin (OP) ----------
    private void admin(Player pl) {
        if (!pl.isOp()) return;
        Menu m = new Menu("Admin", 3);
        int i = 0;
        for (Player q : Bukkit.getOnlinePlayers()) {
            if (i >= 18) break;
            m.botao(i++, Material.PLAYER_HEAD, q.getName(), k -> jogadorAdmin(pl, q), "Curar, alimentar, inventário, expulsar, banir");
        }
        m.botao(19, Material.SUNFLOWER, "Dia", k -> mundo("time set day", true))
                .botao(20, Material.BLACK_DYE, "Noite", k -> mundo("time set night", true))
                .botao(21, Material.LIGHT_BLUE_DYE, "Sol", k -> mundo("weather clear", true))
                .botao(22, Material.WATER_BUCKET, "Chuva", k -> mundo("weather rain", true))
                .botao(24, Material.BELL, "Anúncio", k -> perguntar(pl, "Escreva o anúncio", t -> anunciar(limite(t, 200), true)), "Aparece no Java e no Bedrock")
                .botao(26, Material.ARROW, "Voltar", k -> abrir(pl));
        pl.openInventory(m.getInventory());
    }

    private void jogadorAdmin(Player pl, Player q) {
        Menu m = new Menu("Admin: " + q.getName(), 1);
        m.botao(0, Material.GOLDEN_APPLE, "Curar", k -> { q.setHealth(q.getAttribute(org.bukkit.attribute.Attribute.MAX_HEALTH).getValue()); pl.sendMessage(Component.text(q.getName() + " curado", NamedTextColor.GREEN)); })
                .botao(1, Material.COOKED_BEEF, "Alimentar", k -> { q.setFoodLevel(20); q.setSaturation(20); pl.sendMessage(Component.text(q.getName() + " alimentado", NamedTextColor.GREEN)); })
                .botao(2, Material.CHEST, "Ver inventário", k -> pl.openInventory(q.getInventory()))
                .botao(4, Material.IRON_DOOR, "Expulsar", k -> q.kick(Component.text("Expulso por " + pl.getName())))
                .botao(5, Material.BARRIER, "Banir", k -> { if (!barraBan("ban " + q.getName(), pl)) Bukkit.dispatchCommand(Bukkit.getConsoleSender(), "ban " + q.getName() + " Banido pela Tool MCJB"); })
                .botao(8, Material.ARROW, "Voltar", k -> admin(pl));
        pl.openInventory(m.getInventory());
    }

    private static final List<String> MUNDO_OK = List.of("time set day", "time set night", "weather clear", "weather rain");

    private void mundo(String cmd, boolean mandar) {
        if (!MUNDO_OK.contains(cmd)) return;
        World w = Bukkit.getWorlds().get(0);
        switch (cmd) {
            case "time set day" -> w.setTime(1000);
            case "time set night" -> w.setTime(13000);
            case "weather clear" -> w.setStorm(false);
            default -> w.setStorm(true);
        }
        if (mandar) {
            JsonObject o = msg("mundo");
            o.addProperty("cmd", cmd);
            p.log(o.toString());
        }
    }

    private void anunciar(String texto, boolean mandar) {
        if (texto.isEmpty()) return;
        Bukkit.broadcast(Component.text("[Anúncio] ", NamedTextColor.GOLD).append(Component.text(texto, NamedTextColor.WHITE)));
        if (mandar) {
            JsonObject o = msg("anuncio");
            o.addProperty("texto", texto);
            p.log(o.toString());
        }
    }
}
