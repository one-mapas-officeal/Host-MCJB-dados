# Among Us no Mine (Bedrock)

Addon de script (Script API). Instalar: abra `AmongUs.mcpack` e ative como **Behavior Pack** no mundo, com **Beta APIs desligadas** (usa @minecraft/server 2.0.0).

## Como jogar
1. Construa o mapa: blocos de **ouro** = tarefas, 1 bloco de **redstone** = reunião de emergência.
2. `/among start` — teleporta todos para 0 0 0 e começa; precisa de 3+ jogadores; 1 impostor (2 com 7+).
3. Tripulantes: clique em 3 blocos de ouro diferentes. Impostor: **bata** num tripulante para matar (recarga 20s) — vira corpo.
4. O corpo fica com **cabeça de zumbi**. Quem chegar a 3 blocos dele (após 5s) reporta sozinho e recebe as coordenadas. Também vale `/among report` ou clicar no bloco de redstone (1x por pessoa) → reunião de 45s.
5. Na reunião, **fale no chat só o nome** de quem você vota (ou `skip`). `/among vote` explica isso; `/among vote <nome>` também vota. Mais votado é ejetado; empate/skip = ninguém.
6. Vence a tripulação (tarefas completas ou impostores fora) ou os impostores (iguais em número aos vivos).
`/among stop` cancela.

Ficou de fora: sabotagem, dutos, câmeras, cores/skins.
Não testado dentro do jogo (sem Minecraft aqui).

## Papéis (tripulantes especiais, 1 de cada, conforme o nº de jogadores)
- **Detetive:** `/among habilidade <nome>` revela se o jogador é impostor (2 usos).
- **Juiz:** seu voto vale 2.
- **Teletransportador:** `/among habilidade` leva você até onde um impostor está (2 usos).
- **Fantasma:** vivo que fala com os mortos. Mensagens começando com `@` vão só para os mortos; os mortos só falam entre si.

**Atenção:** ouvir o chat (votar falando, chat dos fantasmas) usa um evento que o Minecraft só libera nas Beta APIs. No módulo estável 2.0.0 ele não existe: o addon continua funcionando e o voto cai para `/among vote <nome>`, mas o chat dos fantasmas não funciona. Para ter o chat, ative Beta APIs e troque a dependência do manifest para a versão `-beta` do seu Minecraft.
