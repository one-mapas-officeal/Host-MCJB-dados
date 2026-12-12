#!/data/data/com.termux/files/usr/bin/sh
# Inicia o desktop + servidor. Depois abra o app Controle TV.
exec proot-distro login ubuntu --shared-tmp --bind "$(cd "$(dirname "$0")" && pwd)":/app -- python3 /app/system.py
