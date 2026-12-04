#!/usr/bin/env bash
# Install a verified release of the standalone cashier. Opening balances are loaded separately.
set -euo pipefail
[[ $(id -u) == 0 && $# == 3 ]]
src=$(realpath -- "$1")
wheels=$(realpath -- "$2")
revision=$3
[[ $revision =~ ^[0-9a-f]{40}$ && -f $src/schema.sql && -f $src/ops/hxy-card-cashier.service && -d $wheels ]]
base=/opt/hxy-card-cashier
release="$base/releases/$revision"
state=/var/lib/hxy-card-cashier
gateway=$(docker network inspect hetang-yuese-investment_hetang-network --format '{{(index .IPAM.Config 0).Gateway}}')
python3 -c 'import ipaddress,sys; a=ipaddress.IPv4Address(sys.argv[1]); assert a.is_private and not a.is_loopback' "$gateway"
[[ ! -e $release ]]
if ! id hxy-card >/dev/null 2>&1; then
    useradd --system --user-group --home-dir "$state" --no-create-home --shell /usr/sbin/nologin hxy-card
fi
install -d -m 0755 "$base/releases" "$release"
cp -R -- "$src/." "$release/"
python3 -m pip -q --disable-pip-version-check install --no-index --find-links "$wheels" --target "$release/deps" -r "$release/requirements.txt"
(
    cd "$release"
    PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$release/deps" python3 -m unittest discover -q
)
install -d -m 0700 -o hxy-card -g hxy-card "$state" /var/backups/hxy-card-cashier
runuser -u hxy-card -- env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$release/deps" python3 "$release/manage.py" --state "$state" init
ln -s "$release" "$base/current-$revision"
mv -Tf "$base/current-$revision" "$base/current"
printf 'CARD_LISTEN=%s:18436\n' "$gateway" > /etc/hxy-card-cashier.conf
for unit in hxy-card-cashier.service hxy-card-cashier-backup.service hxy-card-cashier-backup.timer; do
    install -m 0644 "$release/ops/$unit" "/etc/systemd/system/$unit"
done
systemctl daemon-reload
systemctl enable hxy-card-cashier.service hxy-card-cashier-backup.timer
systemctl restart hxy-card-cashier.service
systemctl start hxy-card-cashier-backup.timer
for i in {1..12}; do
    if curl --max-time 3 --silent --fail "http://$gateway:18436/card/health"; then exit 0; fi
    sleep 1
done
systemctl status --no-pager hxy-card-cashier.service
exit 1
