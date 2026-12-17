// Compilar (JDK 25): javac -proc:none --release 25 -cp paper-api.jar -d out src/mcjb/swap/Swap.java && cp plugin.yml out/ && jar cf MCJBAttributeSwap.jar -C out .
package mcjb.swap;

import java.nio.file.Files;
import java.nio.file.Path;
import org.bukkit.plugin.java.JavaPlugin;

// O Paper atualiza os atributos da mão na hora em que o jogador troca de slot, o que desliga o
// attribute swapping do vanilla (lança/maça/machado). A opção unsupported-settings.update-equipment-on-player-actions
// do paper-global.yml controla isso: aqui ela fica false.
public class Swap extends JavaPlugin {
    static final String OPCAO = "update-equipment-on-player-actions: ";

    static String desligar(String yml) {
        return yml.replace(OPCAO + "true", OPCAO + "false");
    }

    @Override
    public void onEnable() {
        assert desligar("  " + OPCAO + "true\n").equals("  " + OPCAO + "false\n");
        // 1) já vale agora, sem reiniciar
        try {
            Object g = Class.forName("io.papermc.paper.configuration.GlobalConfiguration").getMethod("get").invoke(null);
            Object u = g.getClass().getField("unsupportedSettings").get(g);
            u.getClass().getField("updateEquipmentOnPlayerActions").setBoolean(u, false);
            getLogger().info("Attribute swapping liberado");
        } catch (ReflectiveOperationException e) {
            getLogger().warning("Não consegui mudar a opção agora (" + e + "); ela vale depois de reiniciar");
        }
        // 2) fica salvo para as próximas vezes (e se alguém der /paper reload)
        Path f = Path.of("config", "paper-global.yml");
        try {
            String yml = Files.readString(f);
            if (!yml.contains(OPCAO)) getLogger().warning(f + " não tem " + OPCAO.trim());
            else if (!yml.equals(desligar(yml))) {
                Files.writeString(f, desligar(yml));
                getLogger().info("Salvo em " + f + ": " + OPCAO + "false");
            }
        } catch (java.io.IOException e) {
            getLogger().warning("Não consegui ler/gravar " + f + ": " + e.getMessage());
        }
    }
}
