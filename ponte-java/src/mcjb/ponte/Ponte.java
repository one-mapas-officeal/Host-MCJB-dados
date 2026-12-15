package mcjb.ponte;

import java.io.IOException;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import net.kyori.adventure.text.Component;
import org.bukkit.Bukkit;
import org.bukkit.GameMode;
import org.bukkit.Material;
import org.bukkit.NamespacedKey;
import org.bukkit.block.Block;
import org.bukkit.block.data.BlockData;
import org.bukkit.command.Command;
import org.bukkit.command.CommandSender;
import org.bukkit.entity.Player;
import org.bukkit.event.Event;
import org.bukkit.event.EventHandler;
import org.bukkit.event.EventPriority;
import org.bukkit.event.Listener;
import org.bukkit.event.block.Action;
import org.bukkit.event.block.BlockBreakEvent;
import org.bukkit.event.block.BlockPhysicsEvent;
import org.bukkit.event.block.BlockPlaceEvent;
import org.bukkit.event.block.NotePlayEvent;
import org.bukkit.event.player.PlayerInteractEvent;
import org.bukkit.inventory.ItemStack;
import org.bukkit.inventory.meta.ItemMeta;
import org.bukkit.persistence.PersistentDataType;
import org.bukkit.plugin.java.JavaPlugin;

/** Ponte Host MCJB.
 *  - Avisa no console ("MCJB|{...}") cada bloco que um jogador Java coloca ou quebra;
 *    o "bedrock on java.py" lê e copia o bloco no Bedrock.
 *  - Blocos que só existem no Bedrock viram blocos novos no Java: cada um é um estado do
 *    bloco de nota (lista em plugins/MCJBPonte/blocos.txt, escrita pelo .py) com textura
 *    própria no pacote de texturas. /mcjbbloco <nome> dá o bloco. */
public final class Ponte extends JavaPlugin implements Listener {
    private static final String NOTA = "minecraft:note_block[instrument=harp,note=0,powered=false]";
    private final Map<String, String> idPorEstado = new HashMap<>();
    private final Map<String, String> estadoPorId = new HashMap<>();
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
        getLogger().info("MCJB|{\"t\":\"pronto\",\"novos\":" + estadoPorId.size() + "}");
    }

    private void enviar(Block b, String id, String estado, boolean novo) {
        String d = switch (b.getWorld().getEnvironment()) {
            case NETHER -> "minecraft:nether";
            case THE_END -> "minecraft:the_end";
            default -> "minecraft:overworld";
        };
        getLogger().info("MCJB|{\"t\":\"set\",\"d\":\"" + d + "\",\"x\":" + b.getX() + ",\"y\":" + b.getY()
                + ",\"z\":" + b.getZ() + ",\"b\":\"" + id + "\",\"s\":\"" + estado + "\"" + (novo ? ",\"c\":1" : "") + "}");
    }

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

    @EventHandler(ignoreCancelled = true, priority = EventPriority.HIGHEST)
    public void colocar(BlockPlaceEvent e) {
        Block b = e.getBlockPlaced();
        ItemMeta m = e.getItemInHand().getItemMeta();
        String id = m == null ? null : m.getPersistentDataContainer().get(chave, PersistentDataType.STRING);
        if (id != null && estadoPorId.containsKey(id)) {
            b.setBlockData(Bukkit.createBlockData(estadoPorId.get(id)), false);
            enviar(b, id, "", true);
            return;
        }
        if (b.getType() == Material.NOTE_BLOCK) {  // bloco de nota de verdade fica no estado 0
            b.setBlockData(Bukkit.createBlockData(NOTA), false);
        }
        String s = b.getBlockData().getAsString();
        int i = s.indexOf('[');
        enviar(b, b.getType().getKey().toString(), i < 0 ? "" : s.substring(i + 1, s.length() - 1), false);
    }

    @EventHandler(ignoreCancelled = true, priority = EventPriority.HIGHEST)
    public void quebrar(BlockBreakEvent e) {
        String id = novoEm(e.getBlock());
        if (id != null && e.getPlayer().getGameMode() != GameMode.CREATIVE) {
            e.setDropItems(false);
            e.getBlock().getWorld().dropItemNaturally(e.getBlock().getLocation().add(0.5, 0.5, 0.5), item(id, 1));
        }
        enviar(e.getBlock(), "minecraft:air", "", false);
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

    // clicar afina o bloco de nota (muda o estado): bloqueia para não virar outro bloco
    @EventHandler(ignoreCancelled = true)
    public void clicar(PlayerInteractEvent e) {
        if (e.getAction() == Action.RIGHT_CLICK_BLOCK && e.getClickedBlock() != null
                && e.getClickedBlock().getType() == Material.NOTE_BLOCK) {
            e.setUseInteractedBlock(Event.Result.DENY);
        }
    }

    @Override
    public boolean onCommand(CommandSender s, Command c, String l, String[] a) {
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

    @Override
    public List<String> onTabComplete(CommandSender s, Command c, String l, String[] a) {
        List<String> r = new ArrayList<>();
        if (a.length == 1) {
            for (String id : estadoPorId.keySet()) {
                String n = id.substring(10);
                if (n.startsWith(a[0])) r.add(n);
            }
        }
        return r;
    }
}
