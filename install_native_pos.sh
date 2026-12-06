#!/usr/bin/env bash
set -e

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ICON_PATH="$APP_DIR/paradise_icon.png"

echo "=== Installation du Terminal Natif PySide6 — Paradise Restaurant POS ==="
echo "1) Installation de la dépendance système Qt6 XCB (libxcb-cursor0)..."
sudo apt update
sudo apt install -y libxcb-cursor0 python3-pip

echo "2) Installation de PySide6 (Qt 6)..."
if ! python3 -c "import PySide6" 2>/dev/null; then
    pip install --break-system-packages PySide6
else
    echo "   PySide6 est déjà installé !"
fi

DESKTOP_ENTRY="[Desktop Entry]
Version=1.0
Type=Application
Name=Paradise Caisse POS
Comment=Terminal Natif Caisse & Gestion Restaurant Paradise
Exec=python3 $APP_DIR/cashier_pos_qt.py
Path=$APP_DIR
Icon=$ICON_PATH
Terminal=false
Categories=Office;Finance;
StartupNotify=true
"

echo "3) Création des raccourcis Bureau et Menu Applications..."
mkdir -p "$HOME/.local/share/applications"
printf "%s" "$DESKTOP_ENTRY" > "$HOME/.local/share/applications/paradise-pos-native.desktop"
chmod +x "$HOME/.local/share/applications/paradise-pos-native.desktop"

DESKTOP_DIR="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"
if [ -d "$DESKTOP_DIR" ]; then
    printf "%s" "$DESKTOP_ENTRY" > "$DESKTOP_DIR/Paradise-Caisse-POS.desktop"
    chmod +x "$DESKTOP_DIR/Paradise-Caisse-POS.desktop"
    gio set "$DESKTOP_DIR/Paradise-Caisse-POS.desktop" metadata::trusted true 2>/dev/null || true
fi

echo ""
echo "✅ Installation terminée !"
echo "   Lancez l'application depuis l'icône Bureau ou : python3 $APP_DIR/cashier_pos_qt.py"
