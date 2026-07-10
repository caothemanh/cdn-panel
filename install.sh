#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# install.sh - Cai dat CDN Scanner Panel tren Ubuntu
#
# Su dung:
#   git clone <repo-url> cdn-panel
#   cd cdn-panel
#   sudo bash install.sh
#
# Script se:
#   1. Cai dat python3, venv, pip (neu chua co)
#   2. Tao virtualenv va cai cac thu vien trong requirements.txt
#   3. Tao thu muc domains/ va results/ (neu chua co)
#   4. Cai dat systemd service de panel tu chay khi khoi dong may
#   5. In ra dia chi truy cap panel
# ---------------------------------------------------------------------------
set -euo pipefail

INSTALL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SERVICE_NAME="cdn-panel"
RUN_USER="${SUDO_USER:-$(whoami)}"
PORT="${CDN_PANEL_PORT:-8088}"

echo "==> Thu muc cai dat: ${INSTALL_DIR}"
echo "==> User chay panel : ${RUN_USER}"
echo "==> Port             : ${PORT}"

if [[ "$EUID" -ne 0 ]]; then
  echo "Vui long chay script nay voi quyen root: sudo bash install.sh"
  exit 1
fi

echo "==> [1/5] Cai dat goi he thong can thiet..."
apt-get update -y
apt-get install -y python3 python3-venv python3-pip

echo "==> [2/5] Tao virtualenv va cai thu vien Python..."
cd "${INSTALL_DIR}"
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
deactivate

echo "==> [3/5] Tao thu muc du lieu..."
mkdir -p "${INSTALL_DIR}/domains" "${INSTALL_DIR}/results"
chown -R "${RUN_USER}:${RUN_USER}" "${INSTALL_DIR}"

echo "==> [4/5] Cai dat systemd service..."
SERVICE_FILE="/etc/systemd/system/${SERVICE_NAME}.service"
sed \
  -e "s|__INSTALL_DIR__|${INSTALL_DIR}|g" \
  -e "s|%i|${RUN_USER}|g" \
  -e "s|CDN_PANEL_PORT=8088|CDN_PANEL_PORT=${PORT}|g" \
  "${INSTALL_DIR}/cdn-panel.service" > "${SERVICE_FILE}"

systemctl daemon-reload
systemctl enable "${SERVICE_NAME}"
systemctl restart "${SERVICE_NAME}"

echo "==> [5/5] Kiem tra trang thai service..."
sleep 1
systemctl --no-pager status "${SERVICE_NAME}" || true

SERVER_IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
echo ""
echo "----------------------------------------------------------------"
echo " Cai dat hoan tat!"
echo " Truy cap panel tai: http://${SERVER_IP:-<server-ip>}:${PORT}"
echo ""
echo " Dat file domain (.txt) vao: ${INSTALL_DIR}/domains/"
echo " Ket qua quet luu tai      : ${INSTALL_DIR}/results/"
echo ""
echo " Quan ly service:"
echo "   sudo systemctl status  ${SERVICE_NAME}"
echo "   sudo systemctl restart ${SERVICE_NAME}"
echo "   sudo systemctl stop    ${SERVICE_NAME}"
echo "   journalctl -u ${SERVICE_NAME} -f     # xem log"
echo "----------------------------------------------------------------"
