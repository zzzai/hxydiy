#!/bin/sh
set -eu
case "${1-}" in KH-001|KH-002) ;; *) exit 1 ;; esac
cd /opt/hxy-diy-purchase/current
(cd /opt/hxydhjxc && sha256sum --status -c /opt/hxy-diy-purchase/current/original.sha256)
export DATABASE_URL=file:/opt/hxydhjxc/prisma/dev.db
exec /usr/bin/env node --env-file=/opt/hxydhjxc/.env --import tsx ./source-cli.ts "$1"
