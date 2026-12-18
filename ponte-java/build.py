#!/usr/bin/env python3
"""Compila o plugin MCJBPonte, gera o pacote de texturas mcjb-blocos.zip e o MCJB-dominus-smp.mcpack (de mcpack/, na raiz do site) e grava
no "bedrock on java.py" o .jar (base64) e o SHA1 do pacote.
Uso: python3 build.py <pasta bin do JDK 25> <pasta libraries/ do Paper>
(a pasta libraries/ aparece ao rodar: java -Dpaperclip.patchonly=true -jar paper.jar)"""
import base64, colorsys, hashlib, importlib.util, io, json, os, re, struct, subprocess, sys, tempfile, zipfile, zlib

aqui = os.path.dirname(os.path.abspath(__file__))
raiz = os.path.join(aqui, "..")
py = os.path.join(raiz, "bedrock on java.py")
_spec = importlib.util.spec_from_file_location("boj", py)
boj = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(boj)

# ---------- texturas 16x16 ----------
DIGITOS = ["111101101101111", "010110010010111", "111001111100111", "111001111001111", "101101111001001",
           "111100111001111", "111100111101111", "111001001001001", "111101111101111", "111101111001111"]
CORES = {"white": (233, 236, 236), "orange": (240, 118, 19), "magenta": (189, 68, 179), "light_blue": (58, 175, 217),
         "yellow": (248, 197, 39), "lime": (112, 185, 25), "pink": (237, 141, 172), "gray": (62, 68, 71),
         "light_gray": (142, 142, 134), "cyan": (21, 137, 145), "purple": (121, 42, 172), "blue": (53, 57, 157),
         "brown": (114, 71, 40), "green": (84, 109, 27), "red": (160, 39, 34), "black": (20, 21, 25)}
BASE = [("calcite", (223, 224, 220)), ("packed_ice", (141, 180, 250)), ("snow_brick", (240, 250, 250)),
        ("ice", (180, 220, 250)), ("icicle", (180, 220, 250)), ("soulshale", (90, 70, 55)),
        ("allow", (70, 170, 70)), ("deny", (170, 50, 50)), ("border", (120, 20, 20)), ("camera", (90, 90, 95)),
        ("chalkboard", (40, 70, 45)), ("glowingobsidian", (130, 40, 90)), ("netherreactor", (110, 120, 140)),
        ("stonecutter", (125, 125, 125)), ("tnt", (200, 60, 40)), ("heat", (90, 90, 100)),
        ("compound", (70, 110, 160)), ("constructor", (160, 120, 60)), ("lab_table", (150, 150, 160)),
        ("reducer", (110, 160, 110)), ("glass", (200, 220, 230))]


def png(px):
    linhas = b"".join(b"\0" + bytes(c for p in linha for c in p) for linha in px)
    pedaco = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return (b"\x89PNG\r\n\x1a\n" + pedaco(b"IHDR", struct.pack(">IIBBBBB", 16, 16, 8, 2, 0, 0, 0))
            + pedaco(b"IDAT", zlib.compress(linhas, 9)) + pedaco(b"IEND", b""))


def mudar(c, f):
    return tuple(max(0, min(255, int(v * f))) for v in c)


def textura(nome):
    h = int(hashlib.md5(nome.encode()).hexdigest(), 16)
    if m := re.fullmatch(r"element_(\d+)", nome):
        n = int(m[1])
        cor = tuple(int(v * 255) for v in colorsys.hsv_to_rgb((n * 0.61) % 1, 0.55, 0.75))
        px = [[mudar(cor, 0.6) if x in (0, 15) or y in (0, 15) else cor for x in range(16)] for y in range(16)]
        txt = str(n)
        x0 = (16 - (len(txt) * 4 - 1)) // 2
        for i, d in enumerate(txt):
            for k, bit in enumerate(DIGITOS[int(d)]):
                if bit == "1":
                    px[5 + k // 3][x0 + i * 4 + k % 3] = (255, 255, 255)
        return png(px)
    cor = next((c for nome_cor, c in sorted(CORES.items(), key=lambda kv: -len(kv[0])) if f"_{nome_cor}_" in f"_{nome}_"), None)
    cor = cor or next((c for k, c in BASE if k in nome), tuple(60 + (h >> s) % 160 for s in (0, 8, 16)))
    px = []
    for y in range(16):
        linha = []
        for x in range(16):
            r = (h >> ((x * 7 + y * 13) % 120)) & 7
            c = mudar(cor, 0.92 + r * 0.025)
            if "glass" in nome:
                c = mudar(cor, 0.7) if x in (0, 15) or y in (0, 15) else mudar(cor, 1.15)
            elif "brick" in nome and (y % 4 == 3 or x == (0 if (y // 4) % 2 else 8)):
                c = mudar(cor, 0.75)
            elif "pillar" in nome and x in (0, 1, 14, 15):
                c = mudar(cor, 0.8)
            elif "chiseled" in nome and (x in (3, 12) or y in (3, 12)) and 3 <= x <= 12 and 3 <= y <= 12:
                c = mudar(cor, 0.7)
            elif "torch" in nome:
                c = (40, 40, 40)
                if 7 <= x <= 8 and 4 <= y <= 15:
                    c = (110, 80, 50)
                if 7 <= x <= 8 and 2 <= y <= 4:
                    c = cor if "colored" in nome else (240, 200, 80)
            elif "polished" in nome or "smooth" in nome:
                c = mudar(cor, 0.8) if x in (0, 15) or y in (0, 15) else mudar(cor, 1.05)
            linha.append(c)
        px.append(linha)
    return png(px)


def pacote():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        def add(caminho, dado):
            info = zipfile.ZipInfo(caminho, (2020, 1, 1, 0, 0, 0))  # data fixa: mesmo SHA1 a cada build
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, dado if isinstance(dado, bytes) else json.dumps(dado, separators=(",", ":")))
        add("pack.mcmeta", {"pack": {"description": "Host MCJB: blocos do Bedrock",
                                     "min_format": [97, 0], "max_format": [97, 1]}})
        variantes, novos = {}, {boj.estado_nota(i): n for i, n in enumerate(boj.BLOCOS_NOVOS, 1)}
        for inst in boj.NOTA_INSTRUMENTOS:
            for nota in range(25):
                for lig in ("true", "false"):
                    chave = f"instrument={inst},note={nota},powered={lig}"
                    n = novos.get(f"minecraft:note_block[{chave}]")
                    variantes[chave] = {"model": f"mcjb:block/{n}" if n else "minecraft:block/note_block"}
        add("assets/minecraft/blockstates/note_block.json", {"variants": variantes})
        for n in boj.BLOCOS_NOVOS:
            add(f"assets/mcjb/models/block/{n}.json",
                {"parent": "minecraft:block/cube_all", "textures": {"all": f"mcjb:block/{n}"}})
            add(f"assets/mcjb/items/{n}.json", {"model": {"type": "minecraft:model", "model": f"mcjb:block/{n}"}})
            add(f"assets/mcjb/textures/block/{n}.png", textura(n))
    return buf.getvalue()


jdk = sys.argv[1]
api = os.pathsep.join(os.path.join(r, a) for r, _, fs in os.walk(sys.argv[2]) for a in fs if a.endswith(".jar"))
with tempfile.TemporaryDirectory() as tmp:
    subprocess.run([os.path.join(jdk, "javac"), "--release", "21", "-cp", api, "-d", tmp,
                    os.path.join(aqui, "src/mcjb/ponte/Ponte.java"), os.path.join(aqui, "src/mcjb/ponte/Rank.java"),
                    os.path.join(aqui, "src/mcjb/ponte/Tool.java")], check=True)
    jar = os.path.join(tmp, "MCJBPonte.jar")
    with zipfile.ZipFile(jar, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(os.path.join(aqui, "plugin.yml"), "plugin.yml")
        for r, _, arqs in os.walk(os.path.join(tmp, "mcjb")):
            for a in arqs:
                z.write(os.path.join(r, a), os.path.relpath(os.path.join(r, a), tmp))
    b64 = base64.b64encode(open(jar, "rb").read()).decode()
zipdata = pacote()
open(os.path.join(raiz, "mcjb-blocos.zip"), "wb").write(zipdata)
sha1 = hashlib.sha1(zipdata).hexdigest()
s = open(py).read()
s, n1 = re.subn(r'PONTE_JAR = "[A-Za-z0-9+/=]*"', f'PONTE_JAR = "{b64}"', s)
s, n2 = re.subn(r'PACOTE_SHA1 = "[0-9a-f]*"', f'PACOTE_SHA1 = "{sha1}"', s)
assert n1 == n2 == 1, "PONTE_JAR ou PACOTE_SHA1 não encontrado no .py"
open(py, "w").write(s)
src = os.path.join(raiz, "mcpack", "MCJB-dominus-smp")  # instale pela aba Mcpack do painel
with zipfile.ZipFile(os.path.join(raiz, "MCJB-dominus-smp.mcpack"), "w", zipfile.ZIP_DEFLATED) as z:
    for pasta, _, arqs in os.walk(src):
        for a in arqs:
            z.write(os.path.join(pasta, a), os.path.relpath(os.path.join(pasta, a), src))
# host-mods: plugin HostMods.jar e host-mods.mcpack (na raiz, para instalar pelo painel)
hm = os.path.join(raiz, "host-mods-java")
with tempfile.TemporaryDirectory() as tmp:
    subprocess.run([os.path.join(jdk, "javac"), "--release", "21", "-cp", api, "-d", tmp,
                    os.path.join(hm, "src/mcjb/host/HostMods.java")], check=True)
    with zipfile.ZipFile(os.path.join(raiz, "HostMods.jar"), "w", zipfile.ZIP_DEFLATED) as z:
        z.write(os.path.join(hm, "plugin.yml"), "plugin.yml")
        for r, _, arqs in os.walk(os.path.join(tmp, "mcjb")):
            for a in arqs:
                z.write(os.path.join(r, a), os.path.relpath(os.path.join(r, a), tmp))
src = os.path.join(raiz, "mcpack", "host-mods")
with zipfile.ZipFile(os.path.join(raiz, "host-mods.mcpack"), "w", zipfile.ZIP_DEFLATED) as z:
    for pasta, _, arqs in os.walk(src):
        for a in arqs:
            z.write(os.path.join(pasta, a), os.path.relpath(os.path.join(pasta, a), src))
print(f"MCJBPonte.jar: {len(b64)} caracteres em base64 · mcjb-blocos.zip: {len(zipdata)} bytes, SHA1 {sha1}")
