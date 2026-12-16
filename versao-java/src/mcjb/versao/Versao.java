// Compilar (JDK 25): javac -proc:none --release 25 -cp paper-api.jar -d out src/mcjb/versao/Versao.java && cp plugin.yml out/ && jar cf MCJBVersao.jar -C out .
package mcjb.versao;

import org.bukkit.Bukkit;
import org.bukkit.command.Command;
import org.bukkit.command.CommandSender;
import org.bukkit.event.EventHandler;
import org.bukkit.event.Listener;
import org.bukkit.event.server.PluginEnableEvent;
import org.bukkit.plugin.Plugin;
import org.bukkit.plugin.java.JavaPlugin;

public class Versao extends JavaPlugin implements Listener {
    static final String VERSAO_MC = "26.3";

    static String texto() {
        Plugin p = Bukkit.getPluginManager().getPlugin("MCJBPonte");
        if (p == null) return "MCJB Ponte não está instalada neste servidor.";
        String v = p.getPluginMeta().getVersion();
        // o pacote Bedrock usa sempre a mesma versão do plugin Java
        return "MCJB Ponte " + v + " (plugin Java " + v + ", pacote Bedrock " + v + ")" + (p.isEnabled() ? "" : " - DESLIGADA");
    }

    static boolean eh263(String api) {
        return api != null && (api.equals(VERSAO_MC) || api.startsWith(VERSAO_MC + "."));
    }

    // desliga o mod logo que ele liga se o api-version dele não for 26.3
    void checar(Plugin p) {
        String api = p.getPluginMeta().getAPIVersion();
        if (p == this || eh263(api)) return;
        getLogger().warning("Desligando " + p.getName() + " " + p.getPluginMeta().getVersion()
                + ": feito para " + (api == null ? "versão desconhecida" : api) + ", não para " + VERSAO_MC);
        try {  // anota em plugins/MCJBVersao/log-mods.log
            java.nio.file.Path log = getDataFolder().toPath().resolve("log-mods.log");
            java.nio.file.Files.createDirectories(log.getParent());
            java.nio.file.Files.writeString(log, java.time.LocalDateTime.now().withNano(0) + " " + p.getName() + " "
                    + p.getPluginMeta().getVersion() + " api-version=" + (api == null ? "nenhuma" : api) + "\n",
                    java.nio.file.StandardOpenOption.CREATE, java.nio.file.StandardOpenOption.APPEND);
        } catch (java.io.IOException e) {
            getLogger().warning("Não consegui escrever log-mods.log: " + e.getMessage());
        }
        Bukkit.getPluginManager().disablePlugin(p);
    }

    @EventHandler
    public void aoLigar(PluginEnableEvent e) {
        checar(e.getPlugin());
    }

    @Override
    public void onEnable() {
        assert eh263("26.3") && eh263("26.3.1") && !eh263("1.21") && !eh263(null) && !eh263("26.30");
        for (Plugin p : Bukkit.getPluginManager().getPlugins()) if (p.isEnabled()) checar(p);  // os que ligaram antes
        getServer().getPluginManager().registerEvents(this, this);
        getServer().getScheduler().runTask(this, () -> getLogger().info(texto()));  // depois de todos os plugins ligarem
    }

    @Override
    public boolean onCommand(CommandSender s, Command c, String l, String[] a) {
        s.sendMessage(texto());
        return true;
    }
}
