#!/usr/bin/env python3
"""Aponta os endereços dos servidores da Host MCJB na DuckDNS (grátis).

Cada servidor vira <nome>-mcjb.duckdns.org -> IP da VPS (registro A).
A DuckDNS não tem SRV: o Java entra pela porta padrão 25565 e o Bedrock pela 19132.

Antes: entre em https://www.duckdns.org, faça login e adicione cada nome
em "add domain" com "-mcjb" no fim (ex.: dominus-smp-mcjb; a conta grátis tem até 5). Copie o "token" que aparece no topo da página.
Uso:
    DUCKDNS_TOKEN=... python3 dns.py     aponta todos da lista SERVIDORES
    python3 dns.py --mostrar             só mostra, sem mexer na DuckDNS
"""
import os, sys, urllib.parse, urllib.request

SUFIXO = "-mcjb"  # dominus-smp -> dominus-smp-mcjb.duckdns.org
# servidor -> IP
SERVIDORES = {
    "dominus-smp": "51.161.105.250",
    "strengthsmp": "51.161.105.250",
}


def url(nome, ip, token):
    q = urllib.parse.urlencode({"domains": nome + SUFIXO, "token": token, "ip": ip})
    return "https://www.duckdns.org/update?" + q


def main():
    if "--mostrar" in sys.argv:
        for nome, ip in SERVIDORES.items():
            print(f"A {nome}{SUFIXO}.duckdns.org -> {ip}")
        return
    token = os.environ.get("DUCKDNS_TOKEN")
    if not token:
        raise SystemExit("Falta o token: DUCKDNS_TOKEN=... python3 dns.py")
    erro = False
    for nome, ip in SERVIDORES.items():
        with urllib.request.urlopen(url(nome, ip, token), timeout=30) as r:
            ok = r.read().decode().strip() == "OK"
        print(f"{'ok  ' if ok else 'ERRO'} {nome}{SUFIXO}.duckdns.org -> {ip}")
        erro |= not ok
    if erro:  # a DuckDNS só responde "KO": nome não adicionado na conta ou token errado
        raise SystemExit("A DuckDNS recusou: confira se o nome foi adicionado no site e se o token está certo")


if __name__ == "__main__":
    u = url("dominus-smp", "51.161.105.250", "abc")
    assert u == "https://www.duckdns.org/update?domains=dominus-smp-mcjb&token=abc&ip=51.161.105.250"
    main()
