#!/usr/bin/env python3
"""Compila o plugin MCJBPonte e grava o .jar (base64) dentro do "bedrock on java.py".
Uso: python3 build.py <pasta bin do JDK 25> <pasta libraries/ do Paper>
(a pasta libraries/ aparece ao rodar: java -Dpaperclip.patchonly=true -jar paper.jar)"""
import base64, os, re, subprocess, sys, tempfile, zipfile

aqui = os.path.dirname(os.path.abspath(__file__))
jdk = sys.argv[1]
api = os.pathsep.join(os.path.join(r, a) for r, _, fs in os.walk(sys.argv[2]) for a in fs if a.endswith(".jar"))
with tempfile.TemporaryDirectory() as tmp:
    subprocess.run([os.path.join(jdk, "javac"), "--release", "21", "-cp", api, "-d", tmp,
                    os.path.join(aqui, "src/mcjb/ponte/Ponte.java")], check=True)
    jar = os.path.join(tmp, "MCJBPonte.jar")
    with zipfile.ZipFile(jar, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(os.path.join(aqui, "plugin.yml"), "plugin.yml")
        for raiz, _, arqs in os.walk(os.path.join(tmp, "mcjb")):
            for a in arqs:
                z.write(os.path.join(raiz, a), os.path.relpath(os.path.join(raiz, a), tmp))
    b64 = base64.b64encode(open(jar, "rb").read()).decode()
py = os.path.join(aqui, "..", "bedrock on java.py")
s = open(py).read()
s, n = re.subn(r'PONTE_JAR = "[A-Za-z0-9+/=]*"', f'PONTE_JAR = "{b64}"', s)
assert n == 1, "PONTE_JAR não encontrado no .py"
open(py, "w").write(s)
print(f"MCJBPonte.jar: {len(b64)} caracteres em base64")
