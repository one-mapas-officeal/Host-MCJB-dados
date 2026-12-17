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

    // plugins/MCJBVersao/liberados.txt: um nome de mod por linha (# = comentário); esses nunca são desligados
    boolean liberado(String nome) {
        java.nio.file.Path f = getDataFolder().toPath().resolve("liberados.txt");
        try {
            if (!java.nio.file.Files.exists(f)) {
                java.nio.file.Files.createDirectories(f.getParent());
                java.nio.file.Files.writeString(f, "# Mods liberados: um nome por linha (igual aparece no /plugins)\n");
            }
            for (String l : java.nio.file.Files.readAllLines(f))
                if (l.strip().equalsIgnoreCase(nome)) return true;
        } catch (java.io.IOException e) {
            getLogger().warning("Não consegui ler liberados.txt: " + e.getMessage());
        }
        return false;
    }

    // desliga o mod logo que ele liga se o api-version dele não for 26.3
    void checar(Plugin p) {
        String api = p.getPluginMeta().getAPIVersion();
        if (p == this || eh263(api) || liberado(p.getName())) return;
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

    static boolean ehStop(String cmd) {
        String c = cmd.strip().split(" ")[0].toLowerCase();
        if (c.startsWith("/")) c = c.substring(1);
        return c.equals("stop") || c.equals("minecraft:stop") || c.equals("bukkit:stop");
    }

    // "/stop" digitado (console com barra ou jogador) é bloqueado; "stop" sem barra no console
    // continua valendo porque o bedrock on java.py e o api.py usam ele para salvar e fechar
    @EventHandler
    public void noConsole(org.bukkit.event.server.ServerCommandEvent e) {
        if (e.getCommand().strip().startsWith("/") && ehStop(e.getCommand())) bloquear(e.getSender(), e);
    }

    @EventHandler
    public void noJogo(org.bukkit.event.player.PlayerCommandPreprocessEvent e) {
        if (ehStop(e.getMessage())) bloquear(e.getPlayer(), e);
    }

    void bloquear(CommandSender s, org.bukkit.event.Cancellable e) {
        e.setCancelled(true);
        s.sendMessage("/stop está bloqueado: o servidor continua ligado.");
        getLogger().warning(s.getName() + " tentou usar /stop (bloqueado)");
    }

    @EventHandler
    public void aoLigar(PluginEnableEvent e) {
        checar(e.getPlugin());
    }

    @Override
    public void onEnable() {
        assert eh263("26.3") && eh263("26.3.1") && !eh263("1.21") && !eh263(null) && !eh263("26.30");
        assert ehStop("/stop") && ehStop("/minecraft:stop now") && !ehStop("/stopsound") && !ehStop("say stop");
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
