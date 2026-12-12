#!/data/data/com.termux/files/usr/bin/sh
# Roda UMA vez no Termux: instala Ubuntu (base do Mint) + Cinnamon + dependencias. ~2 GB.
set -e
pkg install -y proot-distro
proot-distro install ubuntu
proot-distro login ubuntu -- sh -c 'apt update && DEBIAN_FRONTEND=noninteractive apt install -y xvfb xdotool dbus-x11 python3-pip python3-pil cinnamon-desktop-environment && pip install --break-system-packages mss'
