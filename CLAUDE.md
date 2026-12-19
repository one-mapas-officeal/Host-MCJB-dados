# Host MCJB

Hospedagem de servidores Minecraft em que Java e Bedrock jogam juntos. O dono é o **arthurdevpromax**.
Ele escreve em português, pelo celular (Termux), e aplica as configurações pelo painel web. Responda sempre em português.

## Regras do dono
- **Nunca colocar GeyserMC.** A ponte Bedrock ↔ Java é própria: `bedrock on java.py` + plugin `ponte-java` + pack `mcjb_ponte`.
  Mudar a ponte só com o dono pedindo.
- **Nunca pedir, salvar nem repetir segredos** no chat ou no git: senha da VPS, token da DuckDNS, `MCJB_TOKEN`, senhas do painel e do ADM,
  token do bot, webhooks. Para digitar um segredo, o dono usa `read -rsp` ou `getpass` no terminal.
- E-mails das pessoas ficam fora do git (`servidores.json`, `adm.json` e `correio.json` estão no `.gitignore`).
- Arquivo de configuração para o dono: mande o arquivo **inteiro, sem comentários**.
- Versão nova de mod ou pack: suba a versão de **todos** os pacotes juntos:
  - `PONTE_VERSAO` em `bedrock on java.py`;
  - `ponte-java/plugin.yml`;
  - `mcpack/MCJB-dominus-smp/manifest.json`;
  - `host-mods-java/plugin.yml` e `mcpack/host-mods/manifest.json`.

  Depois escreva a seção da versão no topo de `novidades.md` (o bot anuncia em #anuncios) e rode `python3 ponte-java/build.py <bin do JDK 25> <libraries/ do Paper>`.
- PR e merge só quando o dono pedir ("faz o pull e o merge").

## VPS (51.161.105.250, Ubuntu; IPv6 2607:5300:401:7600::2824)
- Repositório em `/root/Host-MCJB-dados`. Cada servidor fica em `servidores/<nome>/` e roda a **própria cópia** do `bedrock on java.py`.
  Depois de mudar o `.py`: `for d in servidores/*/; do cp "bedrock on java.py" "$d"; done`.
- Serviços (systemd):
  - `mcjb-api` (`api.py`, porta 8080): cria, liga, para e apaga servidores. Lê o `MCJB_TOKEN` do ambiente.
  - `mcjb-painel` (`painel.py`, porta 8081): painel de cada servidor.
  - `mcjb-site` (porta 80): roda o `adm.py` pelo drop-in `/etc/systemd/system/mcjb-site.service.d/adm.conf`.
    Serve o site, o ADM em `/adm/`, o e-mail em `/email/`, o `/painel.html` (proxy para a 8081) e o SMTP na porta 25 (`correio.py`).
- Bedrock 1.26.71 escuta em **TCP** na porta do jogo: abra a porta no ufw em tcp e udp.
- Servidores: Java 25565+ e Bedrock 19132+ (de 2 em 2). Ver a lista em `servidores.json` ou em `/api/servers`.
- ADM: `python3 adm.py --usuario NOME` cria o usuário ou troca a senha, `--dono NOME` dá dono e `--bot` guarda o token do bot.
- E-mail: `nome.onemapasoficeal@host-mcjb.duckdns.org`. Envio só por IPv4 (o IPv6 não tem PTR) e SPF no TXT da DuckDNS.

## Ponte (como fala)
- Bedrock → py: `console.warn("MCJB|json")`.
- py → Java: comando de console `mcjb ...`.
- Java → py: linhas de log `MCJB|json`.
- py → Bedrock: `scriptevent mcjb:<t>`, em lotes (`Lote`).

Os mobs nascem no Java; o Bedrock só mostra cópias (tag `mcjb_mob`) e tem `doMobSpawning=false`.

## Antes de dar por pronto
- Rode `python3 -c "import ast; ast.parse(open('ARQUIVO').read())"` nos `.py` que mudou.
- O `bedrock on java.py` tem asserts no `__main__`.
- Teste com mocks ou num Paper/BDS local; nunca rode arquivo baixado sem ler.
