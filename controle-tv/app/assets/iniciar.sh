#!/data/data/com.termux/files/usr/bin/sh
# Inicia o desktop + servidor. Se faltar algo no Ubuntu (mss, libxcb, xdotool, Xvfb, Cinnamon), instala antes. Depois abra o app Controle TV.
D="$(cd "$(dirname "$0")" && pwd)"
exec proot-distro login ubuntu --shared-tmp --bind "$D":/app -- sh -c '
python3 -c "import mss, PIL" 2>/dev/null && command -v xdotool >/dev/null && command -v Xvfb >/dev/null &&
 command -v cinnamon-session >/dev/null && ldconfig -p | grep -q libxcb-render.so ||
 (apt update && DEBIAN_FRONTEND=noninteractive apt install -y python3-pip python3-pil xvfb xdotool dbus-x11 libxcb-render0 libxcb-shm0 libxcb-randr0 libxcb-xfixes0 cinnamon-desktop-environment && pip install --break-system-packages mss) || exit 1
exec python3 /app/system.py'
