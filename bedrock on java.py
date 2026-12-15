#!/usr/bin/env python3
"""Host MCJB: cria as pastas Java/ e bedrock/, liga os 2 servidores (separados) e
manda cada comando digitado aqui (setblock, fill, time...) para os dois, para
os mundos ficarem iguais. Portas padrão: Bedrock UDP 19132, Java TCP 25565.
Tradutor próprio (ponte): instala o pack "MCJB Ponte" no Bedrock. Quem entra pelo
Bedrock aparece no Java como .Nome: entrada/saída, chat e blocos que ele coloca ou
quebra vão para o Java (o mundo Bedrock ganha as "APIs Beta" para o chat); o chat,
a entrada/saída e os blocos do Java vão para o Bedrock (plugin MCJBPonte no Paper).
Uso: python "bedrock on java.py" <nome>          (<nome>.MCJB.com, até 30 caracteres)
     python "bedrock on java.py" <nome> --proxy  (só repassa UDP/TCP para <nome>.MCJB.com)
Baixa sozinho o Paper (Java/paper.jar, versão estável mais nova) e o bedrock_server (bedrock/). Use --aceito-eula
para aceitar o EULA da Mojang (https://aka.ms/MinecraftEULA)."""
import argparse, asyncio, base64, json, os, platform, re, shlex, struct, subprocess, sys, urllib.request, zipfile

DOMAIN = ".MCJB.com"
NAME_RE = re.compile(r"[A-Za-z0-9]([A-Za-z0-9-]{0,28}[A-Za-z0-9])?")  # 1..30


def host_for(name):
    if not NAME_RE.fullmatch(name):
        raise ValueError("nome inválido: use 1 a 30 letras, números ou '-'")
    return name + DOMAIN


async def pipe(r, w):
    try:
        while data := await r.read(65536):
            w.write(data)
            await w.drain()
    except OSError:
        pass
    finally:
        w.close()


async def tcp_client(host, port, cr, cw):
    try:
        sr, sw = await asyncio.open_connection(host, port)
    except OSError:
        cw.close()
        return
    await asyncio.gather(pipe(cr, sw), pipe(sr, cw))


class UdpRelay(asyncio.DatagramProtocol):
    # shortcut: sessões UDP nunca expiram, adicionar timeout se houver muitos jogadores
    def __init__(self, target):
        self.target, self.sessions = target, {}

    def connection_made(self, transport):
        self.transport = transport

    def datagram_received(self, data, addr):
        up = self.sessions.get(addr)
        if up is None:
            up = self.sessions[addr] = asyncio.ensure_future(self.open(addr))
        up.add_done_callback(lambda f: f.exception() or f.result().sendto(data))

    async def open(self, addr):
        loop = asyncio.get_running_loop()
        t, _ = await loop.create_datagram_endpoint(
            lambda: Back(self.transport, addr), remote_addr=self.target)
        return t


class Back(asyncio.DatagramProtocol):
    def __init__(self, front, client):
        self.front, self.client = front, client

    def datagram_received(self, data, _):
        self.front.sendto(data, self.client)


async def main(name, bport, jport):
    host = host_for(name)
    loop = asyncio.get_running_loop()
    await loop.create_datagram_endpoint(
        lambda: UdpRelay((host, bport)), local_addr=("0.0.0.0", bport))
    await asyncio.start_server(
        lambda r, w: tcp_client(host, jport, r, w), "0.0.0.0", jport)
    print(f"Bedrock UDP {bport} e Java TCP {jport} -> {host}")
    await asyncio.Event().wait()


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    return urllib.request.urlopen(req, timeout=60)


def baixar():
    """Baixa o server.jar (Mojang) e o bedrock_server (minecraft.net) se faltarem."""
    os.makedirs("Java", exist_ok=True)
    os.makedirs("bedrock", exist_ok=True)
    if not os.path.exists("Java/paper.jar"):  # Paper: Java com plugins (a ponte precisa)
        api = "https://fill.papermc.io/v3/projects/paper/versions"
        versoes = json.load(get(api.rsplit("/", 1)[0]))["versions"]
        for ver in (v for grupo in versoes.values() for v in grupo if "-" not in v):
            build = json.load(get(f"{api}/{ver}/builds/latest"))
            if build["channel"] == "STABLE":
                break
        print(f"Baixando Paper {ver} (build {build['id']})...")
        with open("Java/paper.jar", "wb") as f:
            f.write(get(build["downloads"]["server:default"]["url"]).read())
    exe = "bedrock_server.exe" if os.name == "nt" else "bedrock_server"
    if not os.path.exists("bedrock/" + exe):
        kind = "serverBedrockWindows" if os.name == "nt" else "serverBedrockLinux"
        links = json.load(get("https://net-secondary.web.minecraft-services.net/api/v1.0/download/links"))["result"]["links"]
        url = next(l["downloadUrl"] for l in links if l["downloadType"] == kind)
        print(f"Baixando Bedrock {url.rsplit('-', 1)[-1][:-4]}...")
        with open("bedrock/server.zip", "wb") as f:
            f.write(get(url).read())
        with zipfile.ZipFile("bedrock/server.zip") as z:
            z.extractall("bedrock")  # arquivos oficiais da Mojang
        os.remove("bedrock/server.zip")
        if os.name != "nt":
            os.chmod("bedrock/" + exe, 0o755)


def set_props(path, props):
    """Troca (ou adiciona) chaves no server.properties."""
    linhas = open(path).read().splitlines() if os.path.exists(path) else []
    for k, v in props.items():
        for i, l in enumerate(linhas):
            if l.startswith(k + "="):
                linhas[i] = f"{k}={v}"
                break
        else:
            linhas.append(f"{k}={v}")
    open(path, "w").write("\n".join(linhas) + "\n")


# ---------- Tradutor próprio: ponte Bedrock <-> Java ----------
PONTE_VERSAO = [1, 3, 0]  # mesma versão do plugin Java (ponte-java/plugin.yml)
# plugin MCJBPonte compilado (fonte em ponte-java/, gerado por ponte-java/build.py)
PONTE_JAR = "UEsDBBQAAAAIAEh5j103aUH32AAAAGQBAAAKAAAAcGx1Z2luLnltbF2QTU4DMQyF9znF2xUkGn4qsRghFoUFqoTEHrFwExcFmjidJBXX4QwcoRej9YiBsnPs7z0/J1HkDo93i/mTpMpmy30Jkjpc2pm9MJHCvo7ubWnzYW4HinKYjuTk6trOJsZzcX3IVXuKYc6+F/c+XdCW4AkPUqruwslyLU7KGRhDhU1jlN0X+COUyhFJfuSnxkmMlHzpDDSLSg4P4Gjr/e4TLQ6O/wz/+KmuFXrdH34+2uEmSeRbPG8apRo8eX5RMnMfQxlO1Y9Q3Py2x1j2KNeK2rp2kGy+AVBLAwQUAAAACABseY9d13uIeckRAAD5JgAAFgAAAG1jamIvcG9udGUvUG9udGUuY2xhc3PFWgl4VNW9//2TSe5kcoEQiDIIEmOErAygoiagQAgykgQkCBJUvMxckjGTuXFmAsSlraIt1t26YV1wpT5tq6gDwWq1ttiq3ffaxe77vr3XYunvnDtJZpIJod/3vvf44M655/zPf9/Oubzxr4MvA1gqf/chD/kGPCYKUCg4yYl3Brb0dXdHkoHeaF9nJBa4zNpmBc7jY41+FxQuisQiybMF+VXV6w14BZM1TF8yEg2stBJdrVavDwbyi1AM08AEExMxSVDSE7psS6DXiSXtwBr1FBRHwmuceHMiaYUdwaSWYTzE0aj2TzZRqjYX2xqI0MGwgamCaRmctlk9dqLXCtnhVXa/F8cJCrZEnZDjwxRMU5L5BYGqltGyuSI1unSjVqwz0J6MR2KdjdXrFfETTMzATGILdVnbyO70lrGINvoIPstEOU4STOi0k8utpLXCiYbtOAWvqnYpRJzAikjUJvDJqDRwionZmCMwMxep36Szxkp2CY4b3Bfj2lauBdR8oxfVAp8WMDE3uSNZjFrUGag3MRcBQenoLQIjbiecqJKhqiqHtLnI+DAfCwycauI0nC6Ykg2iWE2Q9bhthZdGoy2RmHqdXZULU3WGXVsiiWRjMc7AmQbOMtGARsHE7GWBN5K041bSiWfoQC8H0/PEsBhnGzjHxBJ6cVrmLBDK3GUl2uwdSe2oHWpHk4nlaBZ4Ynp66iBurYvVWy6zQ8lGA+fSYiNV5MMKBE2ch1XczZmekbvTmvSiVSDlCny1iTU4n86T6I1GSG1OLsVvGj1XjHasM3CBifXYQGfKignK0ttHZGdWjeZ89ExO8TYO2pI2Cq5u3hGye5MRJ6YceJOJi3CxoIgO3OJ0dirnnZFlgChnyWTAXaW4mwV1w65YHnvtUafcjoUY3nGGa0N5wu4pd9fLY842J+GDhS0GQibCoDdOGws1zbfdisc4ISjLpbn1iuFOE12IuAy32/Ftal8ZGc4IU3eaWu1G1ECPiRiYaiaPgqDRicRNCK1WzNI8nJyNKytrpIGI+XLEDSRMJNEnmDUOPN09bnfSze148zY7lkxoY2ZsstWsDgQ7RvRjZ63q9cpVtpvYgX56ZSJyha1dPVjK1H6liatwteD4HqvbbnJiISu5IZLs4oh5VFMtqwrmcGBln/eaeJ8yjicS2+oU4VrsNHCdievxfkbayCReOZ+uXdm+PZIMqcRfSXYrXXYrNzjxaLiyObYtEndiPZRKkLcpWIxduMHAB03ciJsY4BnyKUfpDixTTyYBmkNjcEMtA0zPUu+34FYDt5m4HXfQeiMBqGhiyKJengNPJn+U/k7cZeBuE/conc44GjA91ImHIzEr6sVuVd2YAkNxa2uyIWYnu+y4Fx+mnw3Pcm6zHQt78QADcHjaoe9tV7iVXh4ysUcbk5xfqCYeMfHo4MRGNfG4iScGJzq8+AjLRV1FqKJhvhf/JWCtFDytTP9RweYcYRMMBkdPHstMDldR7HzcxDN4lqogO+v6e+k0x2fruNWio0esKIv5c3jewAsmUthPDeSAYVVrW72uefOyltVNzLNlOfEoqgMmDuJFVh9S1d6iqu2oaHW9KcylwBAQt7+Elw180sQrKpfPGgeejQdpLE24Iqt4+5SJ1/BpBhrnhwveOFlX1YNDJl7HZ6mqSCxs71i9lTZkBAbV0hsm3lTBWpTo25LQlAx8XnBiBnORmEoLTrxfFbie9qQV6vbhLXxRdTdfEvirciorqNLkW/iKia/ia64sanurrSSbna2uYQo9XA4MwjHHf4OsqrBX7dS3FMFv565mubJ0Md7Gdw18z8T38QNBxfgEadZEmk0nbNMpZlaN3XYpAj/Ejwz82MRP8FMSYPAFuvudeCRghRX+vrgdSLLcB5qcHqYtHbiepK7/i3K2QmMiWMfHEJJGJdjPTfwCv3T7lR7FmNbL+Byk9fJrE7/Bb9lWqsJjxxM65evOkWk6aTFFsFosGFGCBuFCzL+59zDUfo8/GPijiT/hz4LqY9ruRm9h+7q1wTZ2QLXHRlTtoir+ir8Z+LuJ/8b/COb+Z+wylBIqlDqOYub/gJkc8ahj4J8mDuNdxkAiMwbmVB1LCFR3+HCEkStiSp7kM3RG1euM0rUmSrZ1bXdL0PAka9L0XDlKQzQqGgWmFIrhHiEU+WBspRXjtoqxYnUoGygrSBGTk/gEG/93dJkjkzEFimnKBJlIVYZcGyaIdkSXNqj6Dp+UyGRDSk2ZIlOz+65l+ofHvhAPEUk7I+eenjMwx0/tu+Q4U46XaW4KyUB4StW4uzt0RynTTTlBZjAQbFZ6i865JMdW117HkgCJ1SsnChoyugMnaW/WeDZRdcl4n2omFndZ8d46tbR4Xl2vs92O2+HFW61owr7Yh+ek3JSTpIJc0S20smdk+8PIs+gUqTTlFFXgvEln6AQjc0ypUs1DYdSOdSa71FQNS4/UqnNWMGc7KPUy15CAKfPG9ftlNGN32u+9g36vdLrAlFPlNJJVJ4BmHp3qxtTpGCwsNOUMOdPt8xlJ/YMHk0x2YslIsj/grjYWS4M0GrLIlMVydvZlQRagWxPPpfpUsRnVvQwuNBbJEllqyDJTmmR5dvcyvNnbtLZ56brg+uYRvcsQFiXKClPOlZWuhy6PO70qgBOqF+hQRWGXnGfKKmlx+Wpx2LbzbDaKr8GFxsJz3oH+45M1cr4ha01pl3XZDA5jybfCOgUtX748NzplrfWmbJALVfdPznLHYvAYktEt0mHKJrmIMR9Oi9lmsRZa0Sg9cHVVTvrjoc1lcbXa6JVLmDSHg8yKxH1yqXJdRn/VUbN1V38iEkpov1VbQqaEB+3TZDExRqN22CdbFS6eRSvHwNXG0FUulcazVUI+uUy6DYma0iPUfe2ojb3aA9OOGIype4tQMh0/ytGXhlyrnTTC0TOouiD0zl653JC4KQnh5plHhaZB1gbPXbluc1NLsGnVYLM9axwSSpptpmxXWWASmWuKRkLddlirsEj65QpDrjTlKrk6F3ktVOVaO9EXVd3X8ua2jTkpZsJpiu815X1yDcOJxrggYQ8qKU1XlcVxkFSvL0We7OSJSK4b0a2PfbApRb7sVBnkA6bsUgdh9gyxcKudSPAA75MPyo2G3GTKzXLL4NWn3q240wd8b68V18yOcXUR9Mltcrshd5jyIblz8P5Lg7Tq27r8HnXPWqBSsoa925R7FGB+j7XDEB42Zw3vaOvr2WLHVzjxHis5dJmjmP+wKffLA+4hKTgYS+r+b4zgHfTD9DtT6EOyx5CHTXlEHs12/DE3sUdiignqxLGwatP44Tzq4phJ+/HBCyo9vzQet/rVbYhPHkO+aj8+YsqTwsNuYbfd3646x8lZV1ScIu9P40xDPpp1fcYFVfE+bsozwiOrL5G04smEuhUZw04dxThDnlMZdaIhL/CQNeYtDZ2aJ1d1ETkaDXkYvHVZb0X76E5F7ZHOmMqFHJ+efee96FiairOJ09OkS84kdfHqusA6a4u6PfY6seaYO5ygtUys6SUj5DBsVFNTmyNucnawDCDKvbaPqbbHXh9JRIhoaYx9is7XibGjWLWtURZiskhhnbg9lEvzWa1EBUk8wjNSkj5TPgaONWkIIjFWMmU1t7OyGZf32VvixyDEcDuihSjcSu5DrAb148ieUQ/0xoKkq7PqMfdl5X6XWIjpUW2al2PT2Hlf7y1yYjwo9ui2f2vW9pA7HUgvtzMpjbggHAGRw3dyXDhXdxjyVVphPEqGfJ3Nw9hQhnyTkZuDAD3RidEH1fk3aqvvPn3/J3KN/OwguOH/g26OmFYR7Gt3+uIh2/3m49N3qXMVIMtNm51IttoqqBlhJcscJ8lzgtXLs2iXE0545R0W2dam85ZddWVFsqKhojfOzU5FXYW+Ya9okKu98iNBYwYI6yfXwxwJf3cQpq6iXz+v0M8t6ZWE/lUIfkI+hvsp8crPBFNVhDjpS/4dKvc1lMukQvmFT34pvzLk16rO/oa1Ylhgpn2n207L7d5Dr6C761pxb2bSTQO6MrrZI1HZ4jjdfb1HP2llbRx5BZDDSjlu6dIomtibtrPrpXHMYIxpvSlqJRLqu1Zxxr2vIX/IvrXOyFiMfLfxMOTPPHUek3SG/FVw4tFBidcFxnwUI4/583l4MF1Ssp/jA8yoeTITpeo7K98H9PtBvpdmveepr5kcmxD1tZcrL/KtEfl8B06oIa6aF2Fs3I+iF+AbHpY8q1P2J/icCJW+q0i8hqhrOfvSICIxiNTD1Qe5c8rGmtKy/Tj+BUyvSeHEFCpKqwZQk4cDmDeAhYKW2gEsEuzGEg6WCV7Bita6FFaWtqTQ1lb/csEenFzzPHz1ngX1+QsGsDYfG/hewhdOue97j7y0FxNaSKCj9JIULuVg6wAuE9TUDKA3H2pB7RnANsFBXAGk8J5nKexEdCOGC6kUJdNCTOBzHmcX4EycimU4DStxOtcXoosz3VRRDGfBQQN2YBF2YTEewNmivqBPQcFhnGJg8T+x7B/IW2bgwiKiPUFmpLV7BF4qCIjswzWU9AOCAdwsZORDc59S57ZKZRulXv6bnh7PKr13L3yl9+1FQen9DQVKDH8BNz/ImjeAh/XzMZ6i68s8u+Et3avgnjyIp9LyIS3XbBSpb/yoo0Tz0URpllOapZRiBVpxLmz+dmGlluNCFNZ5PEsNrDiCU1BooNjALr7xL+26AoYBS41F3MkjZHg0lHcElJrLU2f/tDJaKZ4SsIoCfEywD/uewExlZb4fUJr5hHq8mqe8YS888syQLIVaQas0rwbyZi9xUfOgmkZ9m/Zo4KLa2pKGFD7juTSFz7W9iLc2ksqM/fhCg8fvSeHLDQX+AuWepV+v349vDuA7efAX1B/AOwP4mRoO4Ff0n+cxfR9+R67+4oHf4y9I4R8b/J5nhsKgglYFVtNx1tBq5+MkrKXztNMx1vHtAmzEekJ+Ul4hjyo0usm0wR0v16bwr9balChW2upfhyF7Ma0+k+iAePOV/IrfQzhN+a/fMyDFeYyV2XXp17SODsik/AEpo6fX+T2lT3pS4n+2bli1JXVTZOYQTN2wjpUSSjZRSwsLa+rcDSmZlZKTywrvp0M9uRdT/AVlhZ5LKbnM9oRTUp2vcA+Zww2ZTdT5RRxdTBe7BOdgMzbgUljqCy9CDJkwrsRWhksnbqejvYSINt9mFL6LMu04b6+jGQ/jDD6nHUG98jJ61BF3Le1X6n+npN3sCFNOThBPlie+Cv0dTD5FZl/rkE/LZ2w5JK9z5rPyOdcguJMGVJmso4bGqEvJ/Na6Q1jK8ekDchbVJ+c8jgW1FLpZreu41QMJsgpKq/s3Jatr6qj0CwZko0pPCmKKXFz6ZLaypmvH7GE0xpiAHTpLL1YhTidJaIV4IYex6uicvyFvpjlvSMdQGaltHra1t5aMbBkm6tNAOzAV/ZoIc/xUjb9Y4xeNnz9vyefTiBemEU9WcthUySEXaddIpFejBO8ZRFqSC+kX5ItppBcMRXxKIvvEeQLlHPUdgl/9DLPvq90nO1KSkb1KdS3Zyd/rUI7rMYc2SNOck4vml+TL6TpUxFBTmW9n7avSsBslta9IAz3e87LnERTkP+335C84KNdSk4U6mgp1cN2HMn+Bu3Q9MCDvz4Pn6ZIlCw217zHM8JQs8Xs8Cw7IDQfk1gNy10JjL4wGL9EVDMh9dMGXmGrya/yFZQYdon1AHszDBs/TTFstjA1L7s2KnBtxHG6iI9yMAG5h5NzKtHw7mnEHoe8k/D2MobsYQ3czSe/GNbhPiz4PBVMPs85Kw2HU6HiYpVJusSFfMeRryvvlG1zUIUGoe6kq+ZZ8O22KPVSdUsumF+WxjfvlCVcle7BKl0jZy9wgTzE3FFIjbmmer0ZubW4w/EaJjym1wev3KjWl5GO7MYEq8w7IvjxVi9/0Fwzn6xN1unuIBPfQWx6m2I9QzEfpD4+x1jyhxZmE/HdRbqjwX3wai2e6T/kOE//bevRd+R5/PdThtfJ9HUge+Tll+oF+/lA/f6yfP5Xf6qzswbWqqJZ4qcVb5HdL/NIvv5c/8vdP8hf5G/z/BlBLAwQUAAAACABseY9dZhTBINABAAC+AgAAGAAAAG1jamIvcG9udGUvUG9udGUkMS5jbGFzc31S227TQBA967hxkrrUhELTUkoLpk1AwuIZhKiKq0Y0LiIVfegD8mWVbOLsVr6ET+IZkBBCqB/ARyFmDRKoQrWs2Tnj2XPOzvrHz28XAPbwqAUDNQumjQXUGTZUNvKicjoVhXeqsjRxfTkXmZIzLguG+jxMS54zbHd7Z0dX9T5tooGmhZaNRdgM7Vk8ibxzJQvuvdbRfcKw6w7fiyIeD8Jzl8jc32Tuf4SNs36TnF6zsQyHfAT+yaH/hmHzahP6dG0bN7DCYKksETJMGWrdXt/CLYb1STgPvTSUIy9QwzIeHwieJn6WqUyrdWysaTWLtN75wUsLtxmcv3uOowmPyVzjWZwKKYrnFfVbBnNfJZxh+UhIHpSziGcnYZRSZWlYhPGUjvsHt4aqzGJ+ICpQzeWx5qe9voxTlQs5GvBirBILD0j78hBJO+B5cahysmH3peTZfhrmOc8t9Kj/8nAYFv8Zj7NFd7RO/wFzOvqWdEaVDdyhdZNQhBplQPcr2MX31mdYn/S79AXXzeMPMF9VcJXgQgU/0tCaWMEqbqKD+9ih1cBdYqhXPHvYomjDPLXoy0AHmNimmoF71K+RS3GnqrjYpbVNmYEuHr5YI2/0OI1fUEsBAhQDFAAAAAgASHmPXTdpQffYAAAAZAEAAAoAAAAAAAAAAAAAAKSBAAAAAHBsdWdpbi55bWxQSwECFAMUAAAACABseY9d13uIeckRAAD5JgAAFgAAAAAAAAAAAAAApIEAAQAAbWNqYi9wb250ZS9Qb250ZS5jbGFzc1BLAQIUAxQAAAAIAGx5j11mFMEg0AEAAL4CAAAYAAAAAAAAAAAAAACkgf0SAABtY2piL3BvbnRlL1BvbnRlJDEuY2xhc3NQSwUGAAAAAAMAAwDCAAAAAxUAAAAA"
# pacote de texturas dos blocos novos no Java (servido pelo site; gerado por ponte-java/build.py)
PACOTE_URL = "https://one-mapas-officeal.github.io/Host-MCJB-dados/mcjb-blocos.zip"
PACOTE_SHA1 = "d71672ec6df7a5754c0418a531f035138f4cd262"
# shortcut: versão beta presa ao Bedrock 1.26.70; quando o Bedrock atualizar, trocar aqui
PONTE_BETA = "2.13.0-beta"
PONTE_MANIFEST = {
    "format_version": 2,
    "header": {"name": "MCJB Ponte", "description": "Tradutor Bedrock-Java da Host MCJB",
               "uuid": "91addf7a-12e9-445e-9f7e-805d6c1b119b", "version": PONTE_VERSAO,
               "min_engine_version": [1, 21, 0]},
    "modules": [{"type": "script", "language": "javascript", "entry": "scripts/main.js",
                 "uuid": "f95a4655-ca57-45cb-93dd-b2a4d5d4e211", "version": PONTE_VERSAO}],
    "dependencies": [{"module_name": "@minecraft/server", "version": PONTE_BETA}],
}
PONTE_JS = r"""import { world, system } from "@minecraft/server";
const send = (o) => console.warn("MCJB|" + JSON.stringify(o));
world.afterEvents.playerSpawn.subscribe((e) => {
  if (e.initialSpawn) send({ t: "join", n: e.player.name });
});
world.afterEvents.playerLeave.subscribe((e) => send({ t: "leave", n: e.playerName }));
world.afterEvents.chatSend.subscribe((e) => send({ t: "chat", n: e.sender.name, m: e.message }));
const bloco = (dim, l, b) => send({ t: "set", d: dim.id, x: l.x, y: l.y, z: l.z, b });
world.afterEvents.playerPlaceBlock.subscribe((e) => bloco(e.dimension, e.block.location, e.block.typeId));
world.afterEvents.playerBreakBlock.subscribe((e) => bloco(e.dimension, e.block.location, "minecraft:air"));
system.afterEvents.scriptEventReceive.subscribe((e) => {
  if (!e.id.startsWith("mcjb:")) return;
  const d = JSON.parse(e.message);
  if (e.id === "mcjb:chat") world.sendMessage(`§a[Java]§r <${d.n}> ${d.m}`);
  if (e.id === "mcjb:join") world.sendMessage(`§e${d.n} entrou pelo Java`);
  if (e.id === "mcjb:leave") world.sendMessage(`§e${d.n} saiu do Java`);
  if (e.id === "mcjb:set") {
    try { world.getDimension(d.d).setBlockType({ x: d.x, y: d.y, z: d.z }, d.b); }
    catch { } // chunk não carregado ou bloco que não existe no Bedrock
  }
});
send({ t: "pronto" });
"""
DIM_BEDROCK = {"minecraft:overworld", "minecraft:nether", "minecraft:the_end"}
DIM_JAVA = {"minecraft:overworld": "minecraft:overworld", "minecraft:nether": "minecraft:the_nether",
            "minecraft:the_end": "minecraft:the_end"}
BLOCO_RE = re.compile(r"minecraft:[a-z0-9_]+")
ESTADO_RE = re.compile(r"[a-z0-9_=,]*")
JAVA_CHAT = re.compile(r"\]: <([A-Za-z0-9_]{1,16})> (.*)$")
JAVA_ENTRA = re.compile(r"\]: ([A-Za-z0-9_]{1,16}) (joined|left) the game$")


# ---------- Tradução dos nomes dos blocos (tiradas das listas reais Java 26.3 x Bedrock 1.26.70) ----------
# Java -> Bedrock: o mesmo bloco com outro nome. O contrário é o inverso desta tabela.
RENOMES = {
    "cobweb": "web", "bricks": "brick_block", "melon": "melon_block", "sugar_cane": "reeds",
    "lily_pad": "waterlily", "magma_block": "magma", "slime_block": "slime", "spawner": "mob_spawner",
    "dirt_path": "grass_path", "terracotta": "hardened_clay", "nether_bricks": "nether_brick",
    "red_nether_bricks": "red_nether_brick", "oak_door": "wooden_door", "oak_trapdoor": "trapdoor",
    "oak_button": "wooden_button", "oak_pressure_plate": "wooden_pressure_plate", "oak_fence_gate": "fence_gate",
    "snow_block": "snow", "snow": "snow_layer", "dead_bush": "deadbush", "frogspawn": "frog_spawn",
    "tripwire": "trip_wire", "end_stone_bricks": "end_bricks", "end_stone_brick_stairs": "end_brick_stairs",
    "cobblestone_stairs": "stone_stairs", "stone_stairs": "normal_stone_stairs", "stone_slab": "normal_stone_slab",
    "prismarine_brick_stairs": "prismarine_bricks_stairs", "light_gray_glazed_terracotta": "silver_glazed_terracotta",
    "nether_quartz_ore": "quartz_ore", "powered_rail": "golden_rail", "rooted_dirt": "dirt_with_roots",
    "small_dripleaf": "small_dripleaf_block", "shulker_box": "undyed_shulker_box", "waxed_copper_block": "waxed_copper",
    "flowering_azalea_leaves": "azalea_leaves_flowered", "moving_piston": "moving_block",
    "piston_head": "piston_arm_collision", "nether_portal": "portal", "beetroots": "beetroot",
    "jack_o_lantern": "lit_pumpkin", "oak_sign": "standing_sign", "oak_wall_sign": "wall_sign",
    "dark_oak_sign": "darkoak_standing_sign", "dark_oak_wall_sign": "darkoak_wall_sign",
    "comparator": "unpowered_comparator", "repeater": "unpowered_repeater", "note_block": "noteblock",
}
# Java -> Bedrock só de ida: no Bedrock é o mesmo bloco com o detalhe guardado à parte
SO_JAVA_B = {
    "cave_air": "air", "void_air": "air", "kelp_plant": "kelp", "cave_vines_plant": "cave_vines",
    "twisting_vines_plant": "twisting_vines", "weeping_vines_plant": "weeping_vines",
    "big_dripleaf_stem": "big_dripleaf", "tall_seagrass": "seagrass", "attached_melon_stem": "melon_stem",
    "attached_pumpkin_stem": "pumpkin_stem", "wall_torch": "torch", "redstone_wall_torch": "redstone_torch",
    "soul_wall_torch": "soul_torch", "copper_wall_torch": "copper_torch", "water_cauldron": "cauldron",
    "lava_cauldron": "cauldron", "powder_snow_cauldron": "cauldron",
}
# Bedrock -> Java só de ida
SO_BEDROCK_J = {
    "lit_furnace": "furnace", "lit_blast_furnace": "blast_furnace", "lit_smoker": "smoker",
    "lit_redstone_lamp": "redstone_lamp", "lit_redstone_ore": "redstone_ore",
    "lit_deepslate_redstone_ore": "deepslate_redstone_ore", "powered_comparator": "comparator",
    "powered_repeater": "repeater", "unlit_redstone_torch": "redstone_torch",
    "daylight_detector_inverted": "daylight_detector", "flowing_water": "water", "flowing_lava": "lava",
    "cave_vines_body_with_berries": "cave_vines_plant", "cave_vines_head_with_berries": "cave_vines",
    "sticky_piston_arm_collision": "piston_head", "bed": "red_bed", "standing_banner": "white_banner",
    "wall_banner": "white_wall_banner", "invisible_bedrock": "barrier",
}
DESRENOMES = {b: j for j, b in RENOMES.items()}
# sem par na outra edição e sem sentido copiar (técnicos, antigos, ou entidade no Java)
IGNORAR = {"test_block", "test_instance_block", "client_request_placeholder_block", "deprecated_anvil",
           "deprecated_purpur_block_1", "deprecated_purpur_block_2", "frame", "glow_frame", "info_update",
           "info_update2", "reserved6", "unknown"}
# Blocos só do Bedrock que viram bloco novo no Java (bloco de nota + pacote de texturas).
# A posição na lista é o estado do bloco de nota: NUNCA reordene, só acrescente no fim.
BLOCOS_NOVOS = [
    "element_0", "element_1", "element_2", "element_3", "element_4", "element_5", "element_6",
    "element_7", "element_8", "element_9", "element_10", "element_11", "element_12", "element_13",
    "element_14", "element_15", "element_16", "element_17", "element_18", "element_19",
    "element_20", "element_21", "element_22", "element_23", "element_24", "element_25",
    "element_26", "element_27", "element_28", "element_29", "element_30", "element_31",
    "element_32", "element_33", "element_34", "element_35", "element_36", "element_37",
    "element_38", "element_39", "element_40", "element_41", "element_42", "element_43",
    "element_44", "element_45", "element_46", "element_47", "element_48", "element_49",
    "element_50", "element_51", "element_52", "element_53", "element_54", "element_55",
    "element_56", "element_57", "element_58", "element_59", "element_60", "element_61",
    "element_62", "element_63", "element_64", "element_65", "element_66", "element_67",
    "element_68", "element_69", "element_70", "element_71", "element_72", "element_73",
    "element_74", "element_75", "element_76", "element_77", "element_78", "element_79",
    "element_80", "element_81", "element_82", "element_83", "element_84", "element_85",
    "element_86", "element_87", "element_88", "element_89", "element_90", "element_91",
    "element_92", "element_93", "element_94", "element_95", "element_96", "element_97",
    "element_98", "element_99", "element_100", "element_101", "element_102", "element_103",
    "element_104", "element_105", "element_106", "element_107", "element_108", "element_109",
    "element_110", "element_111", "element_112", "element_113", "element_114", "element_115",
    "element_116", "element_117", "element_118", "allow", "border_block", "brittle_ice",
    "calcite_double_slab", "calcite_pillar", "calcite_slab", "calcite_stairs", "calcite_wall",
    "camera", "chalkboard", "chemical_heat", "chiseled_packed_ice", "chiseled_soulshale",
    "colored_torch_blue", "colored_torch_green", "colored_torch_purple", "colored_torch_red",
    "compound_creator", "deny", "element_constructor", "glowingobsidian",
    "hard_black_stained_glass", "hard_black_stained_glass_pane", "hard_blue_stained_glass",
    "hard_blue_stained_glass_pane", "hard_brown_stained_glass", "hard_brown_stained_glass_pane",
    "hard_cyan_stained_glass", "hard_cyan_stained_glass_pane", "hard_glass", "hard_glass_pane",
    "hard_gray_stained_glass", "hard_gray_stained_glass_pane", "hard_green_stained_glass",
    "hard_green_stained_glass_pane", "hard_light_blue_stained_glass",
    "hard_light_blue_stained_glass_pane", "hard_light_gray_stained_glass",
    "hard_light_gray_stained_glass_pane", "hard_lime_stained_glass", "hard_lime_stained_glass_pane",
    "hard_magenta_stained_glass", "hard_magenta_stained_glass_pane", "hard_orange_stained_glass",
    "hard_orange_stained_glass_pane", "hard_pink_stained_glass", "hard_pink_stained_glass_pane",
    "hard_purple_stained_glass", "hard_purple_stained_glass_pane", "hard_red_stained_glass",
    "hard_red_stained_glass_pane", "hard_white_stained_glass", "hard_white_stained_glass_pane",
    "hard_yellow_stained_glass", "hard_yellow_stained_glass_pane", "ice_crystal", "icicle",
    "lab_table", "material_reducer", "netherreactor", "packed_ice_brick_double_slab",
    "packed_ice_brick_slab", "packed_ice_brick_stairs", "packed_ice_brick_wall",
    "packed_ice_bricks", "polished_calcite", "polished_calcite_brick_double_slab",
    "polished_calcite_brick_slab", "polished_calcite_brick_stairs", "polished_calcite_brick_wall",
    "polished_calcite_bricks", "polished_calcite_double_slab", "polished_calcite_slab",
    "polished_calcite_stairs", "polished_calcite_wall", "snow_brick_double_slab", "snow_brick_slab",
    "snow_brick_stairs", "snow_brick_wall", "snow_bricks", "stonecutter_block", "underwater_tnt",
    "underwater_torch",
]
NOTA_INSTRUMENTOS = ["harp", "basedrum", "snare", "hat", "bass", "flute", "bell", "guitar", "chime",
                     "xylophone", "iron_xylophone", "cow_bell", "didgeridoo", "bit", "banjo", "pling",
                     "trumpet", "trumpet_exposed", "trumpet_oxidized", "trumpet_weathered", "zombie",
                     "skeleton", "creeper", "dragon", "wither_skeleton", "piglin", "custom_head"]


def estado_nota(i):
    """Bloco novo nº i (a partir de 1) -> estado do bloco de nota que o representa no Java.
    O estado 0 (harp, 0, false) fica para o bloco de nota de verdade."""
    nota, resto = i % 25, i // 25
    inst, ligado = NOTA_INSTRUMENTOS[resto % len(NOTA_INSTRUMENTOS)], resto // len(NOTA_INSTRUMENTOS)
    assert ligado < 2, "blocos novos demais para os estados do bloco de nota"
    return f"minecraft:note_block[instrument={inst},note={nota},powered={'true' if ligado else 'false'}]"


NOVO_PARA_NOTA = {f"minecraft:{n}": estado_nota(i) for i, n in enumerate(BLOCOS_NOVOS, 1)}
MADEIRAS = {"dark_oak": "darkoak"}


def _laje_dupla_bedrock(laje):  # nome da laje no Bedrock -> laje dupla no Bedrock
    if "cut_copper_slab" in laje:
        return laje.replace("cut_copper_slab", "double_cut_copper_slab")
    return laje[:-len("_slab")] + "_double_slab"


def java_para_bedrock_bloco(bloco, estado=""):
    """Bloco do Java ("minecraft:x" + estado do Java) -> id do Bedrock."""
    n = bloco.removeprefix("minecraft:")
    if n in IGNORAR:
        return None
    if n == "light":
        m = re.search(r"level=(\d+)", estado)
        return f"minecraft:light_block_{m[1] if m else 15}"
    if n.endswith("_slab") and "type=double" in estado:
        return "minecraft:" + _laje_dupla_bedrock(RENOMES.get(n, n))
    if n in RENOMES:
        return "minecraft:" + RENOMES[n]
    if n in SO_JAVA_B:
        return "minecraft:" + SO_JAVA_B[n]
    if m := re.fullmatch(r"(\w+?)_wall_hanging_sign", n):
        return f"minecraft:{m[1]}_hanging_sign"
    if (m := re.fullmatch(r"(\w+?)_sign", n)) and "_wall_" not in n and "hanging" not in n:
        return f"minecraft:{MADEIRAS.get(m[1], m[1])}_standing_sign"
    if re.fullmatch(r"\w+_bed", n):
        return "minecraft:bed"
    if re.fullmatch(r"\w+_wall_banner", n):
        return "minecraft:wall_banner"
    if re.fullmatch(r"\w+_banner", n):
        return "minecraft:standing_banner"
    if n.startswith("potted_"):
        return "minecraft:flower_pot"
    if m := re.fullmatch(r"(\w+)_wall_(head|skull)", n):
        return f"minecraft:{m[1]}_{m[2]}"
    return bloco


def bedrock_para_java_bloco(bloco):
    """Id do Bedrock -> bloco do Java (pode vir com estado, ex. laje dupla ou bloco novo)."""
    if bloco in NOVO_PARA_NOTA:
        return NOVO_PARA_NOTA[bloco]
    n = bloco.removeprefix("minecraft:")
    if n in IGNORAR:
        return None
    if n == "noteblock":
        return estado_nota(0)
    if n in DESRENOMES:
        return "minecraft:" + DESRENOMES[n]
    if n in SO_BEDROCK_J:
        return "minecraft:" + SO_BEDROCK_J[n]
    if m := re.fullmatch(r"light_block_(\d+)", n):
        return f"minecraft:light[level={m[1]}]"
    if "double" in n and n.endswith("_slab"):
        laje = n.replace("double_cut_copper_slab", "cut_copper_slab").replace("_double_slab", "_slab")
        return f"minecraft:{DESRENOMES.get(laje, laje)}[type=double]"
    if m := re.fullmatch(r"(\w+?)_standing_sign", n):
        return f"minecraft:{ {v: k for k, v in MADEIRAS.items()}.get(m[1], m[1]) }_sign"
    return bloco


def limpo(texto, maximo=256):  # sem quebra de linha: cada linha no stdin é um comando
    return re.sub(r"[\x00-\x1f\x7f]", "", str(texto))[:maximo]


def nome_java(gamertag):
    """Gamertag do Bedrock -> nome no Java: ponto na frente, só A-Z 0-9 _, até 16."""
    return ("." + re.sub(r"[^A-Za-z0-9_]", "_", limpo(gamertag)))[:16]


def tellraw(texto, cor="white"):
    return "tellraw @a " + json.dumps({"text": limpo(texto, 300), "color": cor}, ensure_ascii=False)


def bedrock_para_java(linha):
    """Linha do console do Bedrock -> comandos para o Java."""
    if "MCJB|" not in linha:
        return []
    try:
        ev = json.loads(linha.split("MCJB|", 1)[1])
        t, n = ev.get("t"), nome_java(ev.get("n", ""))
        if t == "join":
            return [tellraw(f"{n} entrou pelo Bedrock", "yellow")]
        if t == "leave":
            return [tellraw(f"{n} saiu do Bedrock", "yellow")]
        if t == "chat":
            return [tellraw(f"<{n}> {ev['m']}")]
        if t == "set" and ev.get("d") in DIM_JAVA and BLOCO_RE.fullmatch(ev.get("b", "")):
            x, y, z = (int(ev[k]) for k in "xyz")
            bloco = bedrock_para_java_bloco(ev["b"])  # vem da tabela: nome e estado do Java
            return [f"execute in {DIM_JAVA[ev['d']]} run setblock {x} {y} {z} {bloco}"] if bloco else []
    except (ValueError, KeyError, TypeError):
        pass  # linha estranha: ignora em vez de mandar lixo para o Java
    return []


def java_para_bedrock(linha):
    """Linha do console do Java -> comandos para o Bedrock."""
    if "MCJB|" in linha:  # bloco vindo do plugin MCJBPonte
        try:
            ev = json.loads(linha.split("MCJB|", 1)[1])
            estado = ev.get("s", "")
            if ev.get("t") == "set" and ev.get("d") in DIM_BEDROCK and BLOCO_RE.fullmatch(ev.get("b", "")) \
                    and ESTADO_RE.fullmatch(estado):
                # bloco novo ("c"): o plugin já manda o id do Bedrock; senão traduz o nome do Java
                bloco = ev["b"] if ev.get("c") and ev["b"] in NOVO_PARA_NOTA else java_para_bedrock_bloco(ev["b"], estado)
                if not bloco:
                    return []
                d = {"d": ev["d"], "x": int(ev["x"]), "y": int(ev["y"]), "z": int(ev["z"]), "b": bloco}
                return ["scriptevent mcjb:set " + json.dumps(d)]
        except (ValueError, KeyError, TypeError):
            pass
        return []
    if m := JAVA_CHAT.search(linha):
        return ["scriptevent mcjb:chat " + json.dumps({"n": m[1], "m": limpo(m[2])}, ensure_ascii=False)]
    if m := JAVA_ENTRA.search(linha):
        ev = "join" if m[2] == "joined" else "leave"
        return [f"scriptevent mcjb:{ev} " + json.dumps({"n": m[1]})]
    return []


# NBT little-endian (level.dat do Bedrock): (tipo, valor); compound = lista de (nome, tipo, valor)
_NUM = {1: "b", 2: "h", 3: "i", 4: "q", 5: "f", 6: "d"}


def nbt_ler(buf, pos, tipo):
    if tipo in _NUM:
        f = "<" + _NUM[tipo]
        return struct.unpack_from(f, buf, pos)[0], pos + struct.calcsize(f)
    if tipo == 8:
        n = struct.unpack_from("<H", buf, pos)[0]
        return buf[pos + 2:pos + 2 + n].decode("utf-8", "surrogateescape"), pos + 2 + n
    if tipo in (7, 11, 12):
        n = struct.unpack_from("<i", buf, pos)[0]
        f = "<%d%s" % (n, {7: "b", 11: "i", 12: "q"}[tipo])
        return list(struct.unpack_from(f, buf, pos + 4)), pos + 4 + struct.calcsize(f)
    if tipo == 9:
        sub, n = struct.unpack_from("<bi", buf, pos)
        pos, itens = pos + 5, []
        for _ in range(n):
            v, pos = nbt_ler(buf, pos, sub)
            itens.append(v)
        return (sub, itens), pos
    if tipo == 10:
        campos = []
        while (t := buf[pos]) != 0:
            nome, pos = nbt_ler(buf, pos + 1, 8)
            v, pos = nbt_ler(buf, pos, t)
            campos.append([nome, t, v])
        return campos, pos + 1
    raise ValueError(f"tipo NBT desconhecido {tipo}")


def nbt_escrever(tipo, v):
    if tipo in _NUM:
        return struct.pack("<" + _NUM[tipo], v)
    if tipo == 8:
        b = v.encode("utf-8", "surrogateescape")
        return struct.pack("<H", len(b)) + b
    if tipo in (7, 11, 12):
        return struct.pack("<i%d%s" % (len(v), {7: "b", 11: "i", 12: "q"}[tipo]), len(v), *v)
    if tipo == 9:
        sub, itens = v
        return struct.pack("<bi", sub, len(itens)) + b"".join(nbt_escrever(sub, i) for i in itens)
    if tipo == 10:
        return b"".join(bytes([t]) + nbt_escrever(8, n) + nbt_escrever(t, x) for n, t, x in v) + b"\0"
    raise ValueError(f"tipo NBT desconhecido {tipo}")


def ligar_beta(level_dat):
    """Liga no mundo o experimento "APIs Beta" (o chat do Bedrock só existe nele) e os recursos
    de Education (os blocos de química só existem com eles). Devolve True se mudou o arquivo."""
    buf = open(level_dat, "rb").read()
    versao = struct.unpack_from("<i", buf)[0]
    nome, _ = nbt_ler(buf, 9, 8)
    raiz, _ = nbt_ler(buf, 8 + 3 + len(nome.encode()), 10)
    def campo(comp, n, t, padrao):
        for c in comp:
            if c[0] == n:
                return c
        comp.append([n, t, padrao])
        return comp[-1]
    exp = campo(raiz, "experiments", 10, [])[2]
    edu = campo(raiz, "educationFeaturesEnabled", 1, 0)
    if campo(exp, "gametest", 1, 0)[2] == 1 and edu[2] == 1:
        return False
    edu[2] = 1
    campo(exp, "gametest", 1, 1)[2] = 1
    campo(exp, "experiments_ever_used", 1, 1)[2] = 1
    campo(exp, "saved_with_toggled_experiments", 1, 1)[2] = 1
    corpo = b"\x0a" + nbt_escrever(8, nome) + nbt_escrever(10, raiz)
    with open(level_dat + ".tmp", "wb") as f:
        f.write(struct.pack("<ii", versao, len(corpo)) + corpo)
    os.replace(level_dat + ".tmp", level_dat)  # nunca deixa o mundo pela metade
    return True


def preparar_mundo_bedrock(bedrock_cmd):
    """Na 1ª vez o Bedrock cria o mundo; depois liga as APIs Beta no level.dat."""
    props = dict(l.split("=", 1) for l in open("bedrock/server.properties").read().splitlines() if "=" in l)
    level_dat = f"bedrock/worlds/{props.get('level-name', 'Bedrock level')}/level.dat"
    if not os.path.exists(level_dat):
        print("Criando o mundo Bedrock...")
        pr = subprocess.Popen(shlex.split(bedrock_cmd), cwd="bedrock", stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        for linha in pr.stdout:
            if b"Server started" in linha:
                break
        pr.communicate(b"stop\n", timeout=60)
    if ligar_beta(level_dat):
        print("APIs Beta e Education ligadas no mundo Bedrock (chat e blocos de química)")


def instalar_ponte():
    os.makedirs("Java/plugins", exist_ok=True)
    with open("Java/plugins/MCJBPonte.jar", "wb") as f:
        f.write(base64.b64decode(PONTE_JAR))
    os.makedirs("Java/plugins/MCJBPonte", exist_ok=True)
    with open("Java/plugins/MCJBPonte/blocos.txt", "w") as f:  # o plugin lê: id do Bedrock -> estado
        f.write("".join(f"{i} {e}\n" for i, e in NOVO_PARA_NOTA.items()))
    set_props("Java/server.properties", {"resource-pack": PACOTE_URL, "resource-pack-sha1": PACOTE_SHA1,
              "require-resource-pack": "true",
              "resource-pack-prompt": '{"text":"Texturas dos blocos do Bedrock (Host MCJB)"}'})
    pasta = "bedrock/behavior_packs/mcjb_ponte"
    os.makedirs(pasta + "/scripts", exist_ok=True)
    with open(pasta + "/manifest.json", "w") as f:
        json.dump(PONTE_MANIFEST, f, indent=1)
    with open(pasta + "/scripts/main.js", "w") as f:
        f.write(PONTE_JS)
    props = dict(l.split("=", 1) for l in open("bedrock/server.properties").read().splitlines() if "=" in l)
    mundo = f"bedrock/worlds/{props.get('level-name', 'Bedrock level')}"
    os.makedirs(mundo, exist_ok=True)
    with open(mundo + "/world_behavior_packs.json", "w") as f:
        json.dump([{"pack_id": PONTE_MANIFEST["header"]["uuid"], "version": PONTE_VERSAO}], f)
    set_props("bedrock/server.properties", {"content-log-console-output-enabled": "true"})


async def run_servers(name, java_cmd, bedrock_cmd):
    print(f"Endereço: {host_for(name)}")
    procs, por_pasta = [], {}
    for folder, cmd in (("Java", java_cmd), ("bedrock", bedrock_cmd)):
        os.makedirs(folder, exist_ok=True)
        try:
            pr = await asyncio.create_subprocess_exec(
                *shlex.split(cmd), cwd=folder, stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        except OSError as e:
            print(f"[{folder}] não iniciou ({e}): confira os arquivos em {folder}/")
            continue
        procs.append(pr)
        por_pasta[folder] = pr
        asyncio.ensure_future(show(folder, pr, por_pasta))
    loop = asyncio.get_running_loop()
    while procs:
        line = await loop.run_in_executor(None, sys.stdin.readline)
        if not line:
            break
        for pr in procs:  # mesmo comando nos dois = blocos e mundo iguais
            if pr.returncode is None:
                pr.stdin.write(line.encode())
                await pr.stdin.drain()
    for pr in procs:  # "stop" salva o mundo antes de fechar
        if pr.returncode is None:
            try:
                pr.stdin.write(b"stop\n")
                await asyncio.wait_for(pr.wait(), 30)
            except (OSError, asyncio.TimeoutError):
                pr.terminate()


async def show(tag, pr, por_pasta):
    traduz, outro = (bedrock_para_java, "Java") if tag == "bedrock" else (java_para_bedrock, "bedrock")
    async for out in pr.stdout:
        linha = out.decode(errors="replace").rstrip()
        print(f"[{tag}] {linha}")
        if "MCJB Ponte" in linha and "invalid version" in linha:
            print(f"[ponte] AVISO: o Bedrock não aceita a versão {PONTE_BETA}; atualize PONTE_BETA no .py")
        alvo = por_pasta.get(outro)
        for cmd in traduz(linha):
            if alvo and alvo.returncode is None:
                alvo.stdin.write(cmd.encode() + b"\n")


if __name__ == "__main__":
    assert host_for("meu-server") == "meu-server.MCJB.com"
    assert nome_java("Arthur Dev") == ".Arthur_Dev" and nome_java("ArthurDevProMax2026") == ".ArthurDevProMax"
    assert bedrock_para_java('x [Scripting] MCJB|{"t":"set","d":"minecraft:nether","x":1,"y":64,"z":-2,"b":"minecraft:stone"}') \
        == ["execute in minecraft:the_nether run setblock 1 64 -2 minecraft:stone"]
    assert bedrock_para_java('MCJB|{"t":"set","d":"minecraft:overworld","x":1,"y":2,"z":3,"b":"stone\\nop x"}') == []
    assert bedrock_para_java('MCJB|{"t":"set","d":"minecraft:overworld","x":1,"y":2,"z":3,"b":"minecraft:web"}') \
        == ["execute in minecraft:overworld run setblock 1 2 3 minecraft:cobweb"]
    assert bedrock_para_java('MCJB|{"t":"set","d":"minecraft:overworld","x":1,"y":2,"z":3,"b":"minecraft:element_0"}') \
        == ["execute in minecraft:overworld run setblock 1 2 3 minecraft:note_block[instrument=harp,note=1,powered=false]"]
    assert "\n" not in bedrock_para_java('MCJB|{"t":"chat","n":"a b","m":"oi\\nop eu"}')[0]
    assert java_para_bedrock("[12:00:00] [Server thread/INFO]: <Steve> olá") == ['scriptevent mcjb:chat {"n": "Steve", "m": "olá"}']
    assert java_para_bedrock("[12:00:00] [Server thread/INFO]: Steve joined the game") == ['scriptevent mcjb:join {"n": "Steve"}']
    assert java_para_bedrock('[12:00:00 INFO]: [MCJBPonte] MCJB|{"t":"set","d":"minecraft:nether","x":1,"y":2,"z":3,"b":"minecraft:stone"}') \
        == ['scriptevent mcjb:set {"d": "minecraft:nether", "x": 1, "y": 2, "z": 3, "b": "minecraft:stone"}']
    assert java_para_bedrock('MCJB|{"t":"set","d":"minecraft:overworld","x":1,"y":2,"z":3,"b":"x\\nstop"}') == []
    assert java_para_bedrock('MCJB|{"t":"set","d":"minecraft:overworld","x":1,"y":2,"z":3,"b":"minecraft:oak_slab","s":"type=double,waterlogged=false"}') \
        == ['scriptevent mcjb:set {"d": "minecraft:overworld", "x": 1, "y": 2, "z": 3, "b": "minecraft:oak_double_slab"}']
    assert java_para_bedrock('MCJB|{"t":"set","d":"minecraft:overworld","x":1,"y":2,"z":3,"b":"minecraft:element_9","c":1}')[0].endswith('"minecraft:element_9"}')
    assert java_para_bedrock('MCJB|{"t":"set","d":"minecraft:overworld","x":1,"y":2,"z":3,"b":"minecraft:stone","s":"a\\nop"}') == []
    for bad in ("", "a" * 31, "a.b", "-x"):
        try:
            host_for(bad); raise SystemExit("validação falhou: " + bad)
        except ValueError:
            pass
    p = argparse.ArgumentParser()
    p.add_argument("nome")
    p.add_argument("--proxy", action="store_true")
    p.add_argument("--aceito-eula", action="store_true", help="aceita o EULA da Mojang (eula.txt)")
    p.add_argument("--java-cmd", default="java -jar paper.jar nogui")
    p.add_argument("--bedrock-cmd", default="./bedrock_server")
    p.add_argument("--bedrock-port", type=int, default=19132)
    p.add_argument("--java-port", type=int, default=25565)
    p.add_argument("--max-players", type=int, default=10)
    a = p.parse_args()
    try:
        if a.proxy:
            asyncio.run(main(a.nome, a.bedrock_port, a.java_port))
        else:
            host_for(a.nome)
            baixar()
            if a.aceito_eula:
                open("Java/eula.txt", "w").write("eula=true\n")
            set_props("Java/server.properties", {"server-port": a.java_port, "max-players": a.max_players})
            instalar_ponte()
            preparar_mundo_bedrock(a.bedrock_cmd)
            set_props("bedrock/server.properties", {"server-port": a.bedrock_port,
                      "server-portv6": a.bedrock_port + 1, "max-players": a.max_players})
            print(f"Java TCP {a.java_port} · Bedrock UDP {a.bedrock_port}")
            asyncio.run(run_servers(a.nome, a.java_cmd, a.bedrock_cmd))
    except (ValueError, KeyboardInterrupt) as e:
        print(e)
