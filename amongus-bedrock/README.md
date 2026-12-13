# Among Us no Mine (Bedrock)

Addon de script (Script API). Instalar: abra `AmongUs.mcpack` e ative como **Behavior Pack** no mundo, com **Beta APIs desligadas** (usa @minecraft/server 2.0.0).

## Como jogar
1. Construa o mapa: blocos de **ouro** = tarefas, 1 bloco de **redstone** = reunião de emergência.
2. `/among start` — teleporta todos para 0 0 0 e começa; precisa de 3+ jogadores; 1 impostor (2 com 7+).
3. Tripulantes: clique em 3 blocos de ouro diferentes. Impostor: **bata** num tripulante para matar (recarga 20s) — vira corpo.
4. `/among report` perto de um corpo, ou clique no bloco de redstone (1x por pessoa) → reunião de 45s.
5. `/among vote <nome|skip>`. Mais votado é ejetado; empate/skip = ninguém.
6. Vence a tripulação (tarefas completas ou impostores fora) ou os impostores (iguais em número aos vivos).
`/among stop` cancela.

Ficou de fora: sabotagem, dutos, câmeras, cores/skins.
Não testado dentro do jogo (sem Minecraft aqui).
