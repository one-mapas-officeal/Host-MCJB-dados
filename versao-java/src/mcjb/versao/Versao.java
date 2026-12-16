// Compilar: javac --release 25 -cp paper-api.jar -d out src/mcjb/versao/Versao.java && cp plugin.yml out/ && jar cf MCJBVersao.jar -C out .
package mcjb.versao;

import org.bukkit.Bukkit;
import org.bukkit.command.Command;
import org.bukkit.command.CommandSender;
import org.bukkit.plugin.Plugin;
import org.bukkit.plugin.java.JavaPlugin;

public class Versao extends JavaPlugin {
    static String texto() {
        Plugin p = Bukkit.getPluginManager().getPlugin("MCJBPonte");
        if (p == null) return "MCJB Ponte não está instalada neste servidor.";
        String v = p.getPluginMeta().getVersion();
        // o pacote Bedrock usa sempre a mesma versão do plugin Java
        return "MCJB Ponte " + v + " (plugin Java " + v + ", pacote Bedrock " + v + ")" + (p.isEnabled() ? "" : " - DESLIGADA");
    }

    @Override
    public void onEnable() {
        getServer().getScheduler().runTask(this, () -> getLogger().info(texto()));  // depois de todos os plugins ligarem
    }

    @Override
    public boolean onCommand(CommandSender s, Command c, String l, String[] a) {
        s.sendMessage(texto());
        return true;
    }
}
