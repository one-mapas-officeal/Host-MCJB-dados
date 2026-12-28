#!/data/data/com.termux/files/usr/bin/bash
# Atualiza a Host MCJB na VPS a partir do Termux: git pull, site, cópia do .py em cada servidor e restart.
# Uso: bash atualizar_vps.sh   (a senha da VPS é pedida pelo próprio ssh e não fica salva em lugar nenhum)
set -e
VPS="root@51.161.105.250"

command -v ssh >/dev/null || pkg install -y openssh

ssh "$VPS" 'bash -s' <<'EOF'
set -e
cd /root/Host-MCJB-dados
echo "== git pull"
git pull
echo "== site"
cp index.html termos.html style.css /var/www/mcjb/
echo "== bedrock on java.py nos servidores"
for d in servidores/*/; do cp "bedrock on java.py" "$d" && echo "  $d"; done
echo "== reiniciando"
systemctl restart mcjb-api mcjb-site
sleep 3
systemctl is-active mcjb-api mcjb-site
echo "== versão: $(grep -o 'PONTE_VERSAO = \[[0-9, ]*\]' 'bedrock on java.py')"
echo "Pronto!"
EOF
