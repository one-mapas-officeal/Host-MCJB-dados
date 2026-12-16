#!/usr/bin/env python3
"""Cria (ou atualiza) na Cloudflare os registros DNS dos servidores da Host MCJB.

Cada servidor ganha:
    A    <nome>.mcjb.com                -> IP da VPS (sem a nuvem laranja: Minecraft não passa pelo proxy)
    SRV  _minecraft._tcp.<nome>.mcjb.com -> porta do Java (o Java acha a porta sozinho)
O Bedrock não usa SRV: entra por <nome>.mcjb.com na porta 19132.

Uso:
    CF_API_TOKEN=... python3 dns.py           cria/atualiza tudo da lista SERVIDORES
    python3 dns.py --mostrar                  só mostra os registros, sem mexer na Cloudflare
Token: Cloudflare > My Profile > API Tokens > Create Token > "Edit zone DNS", zona mcjb.com.
"""
import json, os, sys, urllib.request

ZONA = os.environ.get("CF_ZONE", "mcjb.com")
API = "https://api.cloudflare.com/client/v4"
# servidor -> (IP, porta do Java)
SERVIDORES = {
    "dominus-smp": ("51.161.105.250", 25565),
}


def registros(nome, ip, porta):
    host = f"{nome}.{ZONA}"
    return [
        {"type": "A", "name": host, "content": ip, "ttl": 1, "proxied": False},
        {"type": "SRV", "name": f"_minecraft._tcp.{host}", "ttl": 1,
         "data": {"priority": 0, "weight": 5, "port": porta, "target": host}},
    ]


def cf(metodo, caminho, corpo=None):
    req = urllib.request.Request(API + caminho, method=metodo,
                                 data=json.dumps(corpo).encode() if corpo else None,
                                 headers={"Authorization": "Bearer " + os.environ["CF_API_TOKEN"],
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)["result"]
    except urllib.error.HTTPError as e:
        raise SystemExit(f"Cloudflare recusou ({e.code}): {e.read().decode(errors='replace')}")


def aplicar(zona_id, reg):
    """Cria o registro; se já existe um do mesmo tipo e nome, atualiza (rodar de novo não duplica)."""
    achados = cf("GET", f"/zones/{zona_id}/dns_records?type={reg['type']}&name={reg['name']}")
    if achados:
        cf("PUT", f"/zones/{zona_id}/dns_records/{achados[0]['id']}", reg)
        print(f"atualizado {reg['type']} {reg['name']}")
    else:
        cf("POST", f"/zones/{zona_id}/dns_records", reg)
        print(f"criado     {reg['type']} {reg['name']}")


def main():
    todos = [r for nome, (ip, porta) in SERVIDORES.items() for r in registros(nome, ip, porta)]
    if "--mostrar" in sys.argv:
        for r in todos:
            alvo = r.get("content") or f"{r['data']['target']}:{r['data']['port']}"
            print(f"{r['type']:4} {r['name']} -> {alvo}")
        return
    if not os.environ.get("CF_API_TOKEN"):
        raise SystemExit("Falta o token: CF_API_TOKEN=... python3 dns.py")
    zonas = cf("GET", f"/zones?name={ZONA}")
    if not zonas:
        raise SystemExit(f"A zona {ZONA} não está nesta conta da Cloudflare")
    for r in todos:
        aplicar(zonas[0]["id"], r)


if __name__ == "__main__":
    a, srv = registros("dominus-smp", "51.161.105.250", 25565)
    assert a["name"] == "dominus-smp.mcjb.com" and a["proxied"] is False
    assert srv["name"] == "_minecraft._tcp.dominus-smp.mcjb.com" and srv["data"]["port"] == 25565
    main()
