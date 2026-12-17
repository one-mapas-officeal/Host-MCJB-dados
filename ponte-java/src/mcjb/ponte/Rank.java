package mcjb.ponte;

import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.util.HashSet;
import java.util.Map;
import java.util.OptionalInt;
import java.util.Set;
import java.util.UUID;
import org.bukkit.Bukkit;
import org.bukkit.plugin.RegisteredServiceProvider;

/** RankedSMPX junto com o Java: quem joga no Bedrock entra no mesmo ranking, pela API pública do RankedSMPX
 *  (por reflexão: sem o plugin instalado, nada acontece). No ranking, o jogador do Bedrock é um UUID fixo. */
final class Rank {
    private final Object api;
    private final Class<?> tipo;

    private Rank(Class<?> tipo, Object api) {
        this.tipo = tipo;
        this.api = api;
    }

    static Rank achar() {
        for (Class<?> k : Bukkit.getServicesManager().getKnownServices()) {
            if (!k.getName().equals("dev.mukulx.rankedsmpx.api.RankedSMPApi")) continue;
            RegisteredServiceProvider<?> r = Bukkit.getServicesManager().getRegistration(k);
            if (r != null) return new Rank(k, r.getProvider());
        }
        return null;
    }

    /** ".Nome" (corpo no Java) -> UUID fixo no ranking. */
    static UUID id(String nomeJava) {
        return UUID.nameUUIDFromBytes(("MCJB-bedrock:" + nomeJava).getBytes(StandardCharsets.UTF_8));
    }

    private Object chamar(String metodo, Class<?>[] tipos, Object... args) {
        try {
            Method m = tipo.getMethod(metodo, tipos);
            return m.invoke(api, args);
        } catch (ReflectiveOperationException e) {
            throw new IllegalStateException("RankedSMPX: " + metodo, e);
        }
    }

    Integer rank(UUID u) {
        OptionalInt o = (OptionalInt) chamar("getRank", new Class<?>[] {UUID.class}, u);
        return o.isPresent() ? o.getAsInt() : null;
    }

    double coracoes(UUID u) {
        Object s = chamar("getRankSettings", new Class<?>[] {UUID.class}, u);
        try {
            return ((Number) s.getClass().getMethod("hearts").invoke(s)).doubleValue();
        } catch (ReflectiveOperationException e) {
            return 10;
        }
    }

    private boolean temporada() {
        return (Boolean) chamar("isSeasonActive", new Class<?>[0]);
    }

    private boolean bloqueado(UUID u) {
        return (Boolean) chamar("isBlacklisted", new Class<?>[] {UUID.class}, u);
    }

    /** Igual ao RankedSMPX quando alguém entra na temporada: ganha o melhor rank livre. */
    void entrou(UUID u) {
        if (!temporada() || rank(u) != null || bloqueado(u)) return;
        int total = (Integer) chamar("getTotalRanks", new Class<?>[0]);
        @SuppressWarnings("unchecked")
        Set<Integer> usados = new HashSet<>(((Map<UUID, Integer>) chamar("getRanks", new Class<?>[0])).values());
        for (int r = 1; r <= total; r++) {
            if (!usados.contains(r)) {
                chamar("setRank", new Class<?>[] {UUID.class, int.class, String.class}, u, r, "Entrou pelo Bedrock");
                return;
            }
        }
    }

    /** Regra do RankedSMPX ao matar: sem rank, pega o do morto; com rank, troca se o do morto for melhor.
     *  shortcut: não lê rank-drop nem diferença máxima do config do RankedSMPX; se usar essas opções, ler aqui. */
    void matou(UUID killer, String nomeKiller, UUID vitima, String nomeVitima) {
        if (!temporada() || bloqueado(killer)) return;
        Integer rv = rank(vitima), rk = rank(killer);
        if (rv == null || rv <= 0) return;
        if (rk == null) {
            chamar("setRank", new Class<?>[] {UUID.class, int.class, String.class}, killer, rv, "Matou " + nomeVitima);
            chamar("removeRank", new Class<?>[] {UUID.class, String.class}, vitima, "Morto por " + nomeKiller);
        } else if (rv < rk) {
            chamar("swapRanks", new Class<?>[] {UUID.class, UUID.class, String.class}, killer, vitima,
                    nomeKiller + " matou " + nomeVitima);
        }
    }
}
