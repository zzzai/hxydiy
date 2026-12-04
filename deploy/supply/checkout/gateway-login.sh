#!/bin/sh
set -eu
case "${1-}" in KH-001|KH-002) ;; *) exit 1 ;; esac
test "${SSH_ORIGINAL_COMMAND-}" = "hxy-diy-purchase-v1"
/usr/bin/sudo -n -u ubuntu -- /usr/local/libexec/hxy-diy-purchase-source "$1"
