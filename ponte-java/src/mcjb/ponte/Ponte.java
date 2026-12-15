package mcjb.ponte;

import org.bukkit.block.Block;
import org.bukkit.event.EventHandler;
import org.bukkit.event.EventPriority;
import org.bukkit.event.Listener;
import org.bukkit.event.block.BlockBreakEvent;
import org.bukkit.event.block.BlockPlaceEvent;
import org.bukkit.plugin.java.JavaPlugin;

/** Ponte Host MCJB: avisa no console cada bloco que um jogador Java coloca ou quebra.
 *  O "bedrock on java.py" lê a linha "MCJB|{...}" e copia o bloco no Bedrock. */
public final class Ponte extends JavaPlugin implements Listener {
    @Override
    public void onEnable() {
        getServer().getPluginManager().registerEvents(this, this);
        getLogger().info("MCJB|{\"t\":\"pronto\"}");
    }

    private void enviar(Block b, String tipo) {
        String d = switch (b.getWorld().getEnvironment()) {
            case NETHER -> "minecraft:nether";
            case THE_END -> "minecraft:the_end";
            default -> "minecraft:overworld";
        };
        getLogger().info("MCJB|{\"t\":\"set\",\"d\":\"" + d + "\",\"x\":" + b.getX() + ",\"y\":" + b.getY()
                + ",\"z\":" + b.getZ() + ",\"b\":\"" + tipo + "\"}");
    }

    @EventHandler(ignoreCancelled = true, priority = EventPriority.MONITOR)
    public void colocar(BlockPlaceEvent e) {
        enviar(e.getBlockPlaced(), e.getBlockPlaced().getType().getKey().toString());
    }

    @EventHandler(ignoreCancelled = true, priority = EventPriority.MONITOR)
    public void quebrar(BlockBreakEvent e) {
        enviar(e.getBlock(), "minecraft:air");
    }
}
