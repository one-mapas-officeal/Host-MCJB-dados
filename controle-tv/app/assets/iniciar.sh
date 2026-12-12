#!/data/data/com.termux/files/usr/bin/sh
# Inicia o desktop + servidor. Se faltar mss/xdotool/etc no Ubuntu, instala antes (so na 1a vez). Depois abra o app Controle TV.
D="$(cd "$(dirname "$0")" && pwd)"
exec proot-distro login ubuntu --shared-tmp --bind "$D":/app -- sh -c '
python3 -c "import mss, PIL" 2>/dev/null && command -v xdotool >/dev/null && command -v Xvfb >/dev/null ||
 (apt update && DEBIAN_FRONTEND=noninteractive apt install -y python3-pip python3-pil xvfb xdotool dbus-x11 cinnamon-desktop-environment && pip install --break-system-packages mss)
exec python3 /app/system.py'
