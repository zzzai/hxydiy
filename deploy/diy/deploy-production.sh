#!/usr/bin/env bash
# Deploy a release already built and checked by CI. Database schema migrations
# are deliberately blocked here: they require a separately reviewed runbook.
set -Eeuo pipefail

release_id=${1:-}
workspace_root=${2:-}
case "$release_id" in
  ''|*[!A-Za-z0-9._-]*)
    echo "usage: $0 <release-id> <workspace-root>" >&2
    exit 2
    ;;
esac
if [[ -z "$workspace_root" || ! -d "$workspace_root" ]]; then
  echo "workspace root does not exist" >&2
  exit 2
fi

release_root=${HXY_DIY_RELEASE_ROOT:-/root/hxy-diy-20260811}
deploy_lock=${HXY_DIY_DEPLOY_LOCK:-"$release_root/.deploy.lock"}
workspace_root=$(cd "$workspace_root" && pwd -P)
case "$workspace_root" in
  "$release_root"/workspaces/*) ;;
  *)
    echo "workspace must be under $release_root/workspaces" >&2
    exit 2
    ;;
esac

mkdir -p "$release_root"
exec 9>"$deploy_lock"
if ! flock -n 9; then
  echo "another production deployment is already running" >&2
  exit 75
fi

# Validate the coordinator's observed release while holding the same deployment
# lock used by every activation. No backup, migration or activation has run yet.
if [[ -n "${HXY_DIY_EXPECTED_PREVIOUS:-}" ]]; then
  expected_previous="$release_root/releases/$HXY_DIY_EXPECTED_PREVIOUS"
  if [[ "$HXY_DIY_EXPECTED_PREVIOUS" == *[!A-Za-z0-9._-]* ]] ||      [[ "$(readlink -f "$release_root/current")" != "$expected_previous" ]]; then
    echo "unexpected current release; refusing deployment" >&2
    exit 1
  fi
fi

bash "$workspace_root/deploy/diy/check-capacity.sh" "$release_root" "${DIY_MIN_FREE_KB:-3145728}"

current="$release_root/current"
backups_dir="$release_root/backups"
stable_deploy_dir="$release_root/deploy/diy"
env_file="$stable_deploy_dir/.env"
compose_file="$stable_deploy_dir/docker-compose.hxy.yml"
db_container=${DIY_DB_CONTAINER:-hxy-diy-db}
db_user=${DIY_POSTGRES_USER:-hxy_diy}
db_name=${DIY_POSTGRES_DB:-hxy_diy}
api_health_url=${DIY_API_HEALTH_URL:-https://diy.hexiaoyue.com/api/v1/health}
admin_url=${DIY_ADMIN_URL:-https://diy.hexiaoyue.com/admin/}
customer_url=${DIY_CUSTOMER_URL:-https://diy.hexiaoyue.com/}
previous_release=''
backup_file=''
backup_checksum=''
rehearsal_db=''
compose_backup=''
activated=false
migration_required=false

for required in \
  "$workspace_root/hxy-server/requirements.txt" \
  "$workspace_root/diy-web/dist/index.html" \
  "$workspace_root/admin-react/dist/index.html" \
  "$workspace_root/deploy/diy/create-release.sh" \
  "$workspace_root/deploy/diy/activate-release.sh" \
  "$workspace_root/deploy/diy/docker-compose.hxy.yml" \
  "$env_file"; do
  if [[ ! -f "$required" ]]; then
    echo "missing deployment input: $required" >&2
    exit 1
  fi
done

if [[ -L "$current" || -d "$current" ]]; then
  previous_release=$(readlink -f "$current")
fi
if [[ -z "$previous_release" || ! -d "$previous_release" ]]; then
  echo "current release cannot be resolved" >&2
  exit 1
fi

wait_for_url() {
  local url=$1
  local attempts=${2:-20}
  local delay=${3:-3}
  local attempt
  for ((attempt = 1; attempt <= attempts; attempt++)); do
    if curl -fsS --max-time 10 "$url" >/dev/null; then
      return 0
    fi
    sleep "$delay"
  done
  echo "health check failed: $url" >&2
  return 1
}

verify_public_customer_bundle() {
  local expected_bundle public_html
  expected_bundle=$(sed -nE 's@.*src="/assets/(index-[^"]+\.js)".*@\1@p' "$current/diy-web/dist/index.html" | head -n 1)
  if [[ -z "$expected_bundle" ]]; then
    echo "current release does not declare a customer JavaScript bundle" >&2
    return 1
  fi
  public_html=$(curl -fsS --max-time 10 "$customer_url")
  if [[ "$public_html" != *"/assets/$expected_bundle"* ]]; then
    echo "public customer page does not reference current release bundle: $expected_bundle" >&2
    return 1
  fi
}

drop_rehearsal_database() {
  if [[ -n "$rehearsal_db" ]]; then
    docker exec "$db_container" psql -v ON_ERROR_STOP=1 -U "$db_user" -d postgres \
      -c "DROP DATABASE IF EXISTS \"$rehearsal_db\" WITH (FORCE)" >/dev/null || true
    rehearsal_db=''
  fi
}

rollback() {
  local status=$?
  trap - ERR
  set +e
  echo "deployment failed; rolling back release and API container" >&2
  drop_rehearsal_database
  if [[ "$activated" == true && -d "$previous_release" ]]; then
    local rollback_link="$release_root/.current.rollback.$$"
    ln -s "$previous_release" "$rollback_link" && mv -Tf "$rollback_link" "$current"
  fi
  if [[ -n "$compose_backup" && -f "$compose_backup" ]]; then
    cp "$compose_backup" "$compose_file"
  fi
  if [[ "$activated" == true ]]; then
    HXY_DIY_CURRENT="$current" docker compose --env-file "$env_file" -f "$compose_file" up -d --build api
    wait_for_url "$api_health_url" 10 3 || true
  fi
  rm -f -- "$compose_backup"
  exit "$status"
}
trap rollback ERR

mkdir -p "$backups_dir" "$stable_deploy_dir"
backup_file="$backups_dir/pre-${release_id}-$(date -u +%Y%m%dT%H%M%SZ).dump"
backup_checksum="$backup_file.sha256"
docker exec "$db_container" pg_dump -U "$db_user" -Fc "$db_name" > "$backup_file"
sha256sum "$backup_file" > "$backup_checksum"
sha256sum -c "$backup_checksum"

# A real restore rehearsal proves that this backup can be read before release.
rehearsal_suffix=$(printf '%s' "$release_id" | tr -cd 'A-Za-z0-9' | cut -c1-36)
rehearsal_db="hxy_diy_rehearsal_${rehearsal_suffix}"
docker exec "$db_container" psql -v ON_ERROR_STOP=1 -U "$db_user" -d postgres \
  -c "CREATE DATABASE \"$rehearsal_db\"" >/dev/null
docker exec -i "$db_container" pg_restore --exit-on-error -U "$db_user" -d "$rehearsal_db" < "$backup_file"
docker exec "$db_container" psql -v ON_ERROR_STOP=1 -U "$db_user" -d "$rehearsal_db" -c 'SELECT 1' >/dev/null

# Only explicitly reviewed additive migrations are permitted. Any removed or
# unknown revision remains blocked. This permits a release that starts either
# before or after an earlier approved migration without opening the gate to an
# arbitrary new Alembic revision.
approved_migrations=(
  '20260905_customer_single_session.py'
  '20260905_membership_verification.py'
  '20260905_technician_service_history_v3.py'
  '20260906_wellness_profile_current.py'
  '20260910_membership_closure.py'
  '20260921_product_catalog_management.py'
  '20260921_visit_feedback.py'
  '20260921_staff_scope_assignments.py'
  '20260923_service_position_qr_short_code.py'
  '20260924_aux_menu_visibility.py'
  '20260928_membership_cards.py'
  '20261017_wecom_technician.py'
  '20261018_wecom_store_manager.py'
  '20261023_page_content_versions.py'
  '20261023_operational_exceptions.py'
  '20261024_technician_shifts.py'
  '20261025_exception_owner.py'
  '20261023_store_feedback.py'
  '20261026_coupon_budget.py'
  '20261027_staff_learning.py'
  '20261109_daily_manager_ops.py'
  '20261112_coupon_poster_links.py'
  '20261114_member_consumption.py'
  '20261122_daily_photo_slots.py'
  '20261122_inspection_ai.py'
  '20261126_inspection_areas.py'
  '20261126_inspection_workflow.py'
  '20261127_visit_callback_phone.py'
  '20261201_personal_training.py'
  '20261201_service_feedback.py'
  '20261201_member_followups.py'
  '20261201_learning_cycle.py'
  '20261204_meeting_sessions.py'
  '20261204_branch_inventory.py'
  '20261204_store_returns.py'
)
if ! diff -q \
  <(find "$previous_release/hxy-server/alembic/versions" -maxdepth 1 -type f -printf '%f\n' | sort) \
  <(find "$workspace_root/hxy-server/alembic/versions" -maxdepth 1 -type f -printf '%f\n' | sort) >/dev/null; then
  mapfile -t added_migrations < <(comm -13 \
    <(find "$previous_release/hxy-server/alembic/versions" -maxdepth 1 -type f -printf '%f\n' | sort) \
    <(find "$workspace_root/hxy-server/alembic/versions" -maxdepth 1 -type f -printf '%f\n' | sort))
  mapfile -t removed_migrations < <(comm -23 \
    <(find "$previous_release/hxy-server/alembic/versions" -maxdepth 1 -type f -printf '%f\n' | sort) \
    <(find "$workspace_root/hxy-server/alembic/versions" -maxdepth 1 -type f -printf '%f\n' | sort))
  if [[ "${#added_migrations[@]}" -eq 0 || "${#removed_migrations[@]}" -ne 0 ]]; then
    echo "Unapproved Alembic migration change detected." >&2
    exit 1
  fi
  for migration in "${added_migrations[@]}"; do
    approved=false
    for allowed_migration in "${approved_migrations[@]}"; do
      if [[ "$migration" == "$allowed_migration" ]]; then
        approved=true
        break
      fi
    done
    if [[ "$approved" != true ]]; then
      echo "Unapproved Alembic migration change detected." >&2
      exit 1
    fi
  done
  migration_required=true
fi

compose_backup=$(mktemp "$release_root/.docker-compose.hxy.yml.XXXXXX")
if [[ -f "$compose_file" ]]; then
  cp "$compose_file" "$compose_backup"
fi
install -m 0644 "$workspace_root/deploy/diy/docker-compose.hxy.yml" "$compose_file"

if [[ "$migration_required" == true ]]; then
  HXY_DIY_CURRENT="$workspace_root" docker compose --env-file "$env_file" -f "$compose_file" build api
  HXY_DIY_CURRENT="$workspace_root" docker compose --env-file "$env_file" -f "$compose_file" run --rm --no-deps \
    api sh -c 'export DATABASE_URL="${DATABASE_URL%/*}/'"$rehearsal_db"'"; alembic upgrade head'
  drop_rehearsal_database
  HXY_DIY_CURRENT="$workspace_root" docker compose --env-file "$env_file" -f "$compose_file" run --rm --no-deps \
    api alembic upgrade head
else
  drop_rehearsal_database
fi

HXY_DIY_RELEASE_ROOT="$release_root" "$workspace_root/deploy/diy/create-release.sh" "$release_id" "$workspace_root"
HXY_DIY_RELEASE_ROOT="$release_root" "$workspace_root/deploy/diy/activate-release.sh" "$release_id"
activated=true

HXY_DIY_CURRENT="$current" docker compose --env-file "$env_file" -f "$compose_file" up -d --build api
wait_for_url "$api_health_url"
wait_for_url "$admin_url"
wait_for_url "$customer_url"
verify_public_customer_bundle

rm -f -- "$compose_backup"
compose_backup=''
trap - ERR
printf 'deployed release=%s previous=%s backup=%s\n' "$release_id" "$previous_release" "$backup_file"
