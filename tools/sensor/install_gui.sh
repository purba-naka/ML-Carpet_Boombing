set -euo pipefail
cd "$(dirname "$0")"
fail() { printf '%s\n' "$1" >&2; exit 1; }
[[ $EUID == 0 && $# == 1 ]] || fail 'Gunakan: sudo bash install_gui.sh IP_MANAGEMENT'
ip=$1
sha256sum -c SHA256SUMS
for c in python3 openssl ss; do command -v "$c" >/dev/null || fail "Program tidak ditemukan: $c"; done
id carpet-eve >/dev/null 2>&1 && [[ -d /var/lib/carpet-eve ]] || fail 'Pasang carpet-eve terlebih dahulu.'
ip -4 -o addr show | awk '{sub("/.*","",$4); print $4}' | grep -Fxq "$ip" || fail "IP $ip tidak ada di VM ini. Lihat: ip -br -4 addr"
if ! systemctl is-active --quiet carpet-gui; then
    [[ -z $(ss -Hltn 'sport = :443') ]] || fail 'Port 443 sudah dipakai program lain. Lihat: sudo ss -ltnp'
fi
install -d -m 0755 /opt/carpet-gui
install -m 0644 sensor_gui.py sensor_gui.html /opt/carpet-gui/
install -d -m 0750 -g carpet-eve /etc/carpet-gui
umask 077
printf 'GUI_IP=%s\n' "$ip" > /etc/carpet-gui/env
[[ -s /etc/carpet-gui/password ]] || openssl rand -hex 8 > /etc/carpet-gui/password
if ! openssl x509 -in /etc/carpet-gui/cert.pem -noout -checkip "$ip" 2>/dev/null | grep -q 'does match'; then
    openssl req -x509 -newkey rsa:2048 -nodes -days 365 -subj "/CN=$ip" -addext "subjectAltName=IP:$ip" \
        -keyout /etc/carpet-gui/key.pem -out /etc/carpet-gui/cert.pem 2>/dev/null
fi
chgrp carpet-eve /etc/carpet-gui/{password,key.pem,cert.pem}
chmod 0640 /etc/carpet-gui/{password,key.pem,cert.pem}
install -m 0644 carpet-gui.service /etc/systemd/system/carpet-gui.service
systemctl daemon-reload
systemctl enable --quiet carpet-gui
systemctl restart carpet-gui
sleep 2
systemctl is-active --quiet carpet-gui || fail 'GUI gagal berjalan. Lihat: sudo journalctl -u carpet-gui -n 30 --no-pager'
printf 'GUI aktif: https://%s\nUsername: admin\nPassword: %s\n' "$ip" "$(cat /etc/carpet-gui/password)"
