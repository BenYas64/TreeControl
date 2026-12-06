#!/bin/bash
# Copies TreeControl to the Pi, installs/updates it, and (re)starts the service.
# Usage: ./deploy.sh
set -e
PI=benspi3@BensPi3.local

rsync -az --exclude venv --exclude .git --exclude .vscode --exclude __pycache__ ./ $PI:~/treecontrol/ \
  || { echo "Sync failed - is the Pi on?"; exit 1; }

ssh $PI 'bash -s' <<'REMOTE'
set -e
cd ~/treecontrol
if [ ! -d venv ]; then
  echo "Creating venv (first run only)..."
  python3 -m venv venv
fi
venv/bin/pip install -q -r requirements.txt -r requirements-pi.txt
sudo cp treecontrol.service /etc/systemd/system/treecontrol.service
sudo systemctl daemon-reload
sudo systemctl enable -q treecontrol
sudo systemctl restart treecontrol
sleep 3
systemctl --no-pager --lines=8 status treecontrol || true
echo
curl -s localhost:8077/api/state && echo
REMOTE

echo "Deployed. LAN: http://BensPi3.local:8077   Public: https://tree.dynastylr.site"
