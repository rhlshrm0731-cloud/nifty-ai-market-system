#!/usr/bin/env bash
set -euo pipefail

REPO_URL="${NMG_REPO_URL:-https://github.com/rhlshrm0731-cloud/nifty-ai-market-system.git}"
APP_DIR="/opt/nmg"

if [[ "${EUID}" -ne 0 ]]; then
  echo "Run with sudo: sudo bash deploy/oci/install-ubuntu.sh"
  exit 1
fi

apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y git python3 python3-venv python3-pip build-essential

if ! id nmg >/dev/null 2>&1; then
  useradd --system --create-home --home-dir /opt/nmg --shell /usr/sbin/nologin nmg
fi

if [[ ! -d "${APP_DIR}/.git" ]]; then
  git clone "${REPO_URL}" "${APP_DIR}"
else
  git -C "${APP_DIR}" pull --ff-only
fi

chown -R nmg:nmg "${APP_DIR}"
sudo -u nmg python3 -m venv "${APP_DIR}/venv"
sudo -u nmg "${APP_DIR}/venv/bin/pip" install --upgrade pip
sudo -u nmg "${APP_DIR}/venv/bin/pip" install -r "${APP_DIR}/requirements.txt"

install -d -m 0750 -o root -g nmg /etc/nmg
install -d -m 0700 -o nmg -g nmg "${APP_DIR}/.streamlit"
if [[ ! -f /etc/nmg/nmg.env ]]; then
  install -m 0640 -o root -g nmg /dev/null /etc/nmg/nmg.env
  cat <<'EOF'
Created /etc/nmg/nmg.env. Add GEMINI_API_KEY there (never commit it).
For Streamlit, create /opt/nmg/.streamlit/secrets.toml with the required
Supabase/FYERS secrets, owned by nmg:nmg and chmod 600.
EOF
fi

install -m 0644 "${APP_DIR}/deploy/oci/nmg-streamlit.service" /etc/systemd/system/
install -m 0644 "${APP_DIR}/deploy/oci/nmg-cloud-monitor.service" /etc/systemd/system/
install -m 0644 "${APP_DIR}/deploy/oci/nmg-cloud-monitor.timer" /etc/systemd/system/
systemctl daemon-reload
systemctl enable nmg-streamlit.service
systemctl enable nmg-cloud-monitor.timer

echo "NMG services installed."
echo "Next: configure /etc/nmg/nmg.env and /opt/nmg/.streamlit/secrets.toml, then start nmg-streamlit and nmg-cloud-monitor.timer."
echo "Open TCP 8501 only in the OCI VCN security list/NSG for initial testing; use HTTPS reverse proxy before public launch."
