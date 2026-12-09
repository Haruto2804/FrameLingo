#!/bin/bash
# Shared by start.sh/update.sh. Keep live data outside Git's update/stash scope.
RUNTIME_SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

runtime_python() {
    "${AUTOMATIONBOT_MAINTENANCE_PYTHON:-python3}" "$@"
}

restore_runtime_snapshot() {
    [ -n "${RUNTIME_SNAPSHOT:-}" ] || return 0
    runtime_python "$RUNTIME_SCRIPT_DIR/runtime_ops.py" verify "$RUNTIME_SNAPSHOT" >/dev/null || return 1
    local relative
    for relative in "${RUNTIME_SAVED_FILES[@]}"; do
        mkdir -p -- "$(dirname "$relative")"
        cp -p -- "$RUNTIME_SNAPSHOT/$relative" "$relative" || return 1
    done
    RUNTIME_RESTORED=1
}

runtime_update_exit() {
    local result=$?
    trap - EXIT
    if [ "${RUNTIME_UPDATE_DONE:-0}" != 1 ]; then
        if [ -n "${RUNTIME_STARTED_MANAGER:-}" ]; then
            # A new worker might have committed jobs. Keep those changes for review.
            case "$RUNTIME_STARTED_MANAGER" in
                pm2) pm2 stop automationbot || true ;;
                docker) docker stop --time 60 automation_bot || true ;;
                direct) [ -z "${RUNTIME_STARTED_PID:-}" ] || kill -TERM "$RUNTIME_STARTED_PID" || true ;;
            esac
            echo "Khoi dong that bai. Kiem tra log va RUNBOOK.md. Ban sao truoc cap nhat: $RUNTIME_SNAPSHOT" >&2
            exit "$result"
        fi
        if [ "${RUNTIME_PULL_ATTEMPTED:-0}" = 1 ] && [ "${RUNTIME_RESTORED:-0}" != 1 ]; then
            restore_runtime_snapshot || {
                echo "Khong the phuc hoi du lieu. Giu bot dung; backup: $RUNTIME_SNAPSHOT" >&2
                exit 1
            }
        fi
        if [ "${RUNTIME_CODE_UPDATED:-0}" = 1 ]; then
            echo "Cap nhat dung truoc khi khoi dong. Xem RUNBOOK.md; backup: $RUNTIME_SNAPSHOT" >&2
            exit "$result"
        fi
        [ "${RUNTIME_PM2_ACTIVE:-0}" != 1 ] || pm2 restart automationbot --update-env || true
        [ "${RUNTIME_DOCKER_ACTIVE:-0}" != 1 ] || docker start automation_bot || true
    fi
    exit "$result"
}

remember_runtime_file() {
    local candidate="$1"
    if [ -f "$candidate" ]; then
        RUNTIME_SAVED_FILES+=("$candidate")
    fi
}

prepare_runtime_update() {
    RUNTIME_PM2_ACTIVE=0
    RUNTIME_DOCKER_ACTIVE=0
    RUNTIME_SAVED_FILES=()
    local runtime_files
    runtime_files=$(runtime_python "$RUNTIME_SCRIPT_DIR/runtime_ops.py" list-runtime-files)
    mapfile -t RUNTIME_FILES <<< "${runtime_files//$'\r'/}"
    if [ -z "${AUTOMATIONBOT_DB_PATH:-}" ] && [ -f .env ] &&
        grep -Eq '^[[:space:]]*(export[[:space:]]+)?AUTOMATIONBOT_DB_PATH[[:space:]]*=[[:space:]]*[^[:space:]]' .env; then
        echo "Can export AUTOMATIONBOT_DB_PATH truoc khi cap nhat de sao luu dung database." >&2
        return 1
    fi
    if command -v pm2 >/dev/null 2>&1 && pm2 pid automationbot 2>/dev/null | grep -Eq '^[1-9][0-9]*$'; then
        RUNTIME_PM2_ACTIVE=1
    fi
    if command -v docker >/dev/null 2>&1 && [ "$(docker inspect -f '{{.State.Running}}' automation_bot 2>/dev/null)" = true ]; then
        RUNTIME_DOCKER_ACTIVE=1
    fi
    if [ "$RUNTIME_PM2_ACTIVE" = 1 ] && [ "$RUNTIME_DOCKER_ACTIVE" = 1 ]; then
        echo "Bot dang chay ca PM2 va Docker. Dung mot ban truoc khi cap nhat de tranh ghi de queue." >&2
        return 1
    fi
    if [ "${1:-}" = pm2-only ] && [ "$RUNTIME_DOCKER_ACTIVE" = 1 ]; then
        echo "Bot dang chay bang Docker. Dung bash update.sh de giu nguyen cach chay." >&2
        return 1
    fi
    # Stop the writer before taking a snapshot, so restoring cannot erase newer jobs.
    trap runtime_update_exit EXIT
    [ "$RUNTIME_PM2_ACTIVE" != 1 ] || pm2 stop automationbot
    [ "$RUNTIME_DOCKER_ACTIVE" != 1 ] || docker stop --time 60 automation_bot
    if command -v pgrep >/dev/null 2>&1 && pgrep -f 'python[^ ]* .*bot\.py' >/dev/null; then
        echo "Con tien trinh bot.py chay truc tiep. Hay dung tien trinh nay truoc khi cap nhat." >&2
        return 1
    fi

    local backup_root="${AUTOMATIONBOT_BACKUP_DIR:-$HOME/.vps_backup/AutomationBot}"
    export AUTOMATIONBOT_BACKUP_DIR="$backup_root"
    (umask 077; mkdir -p -- "$backup_root")
    RUNTIME_SNAPSHOT=$(mktemp -d "$backup_root/update.XXXXXXXX")
    RUNTIME_PREVIOUS_REVISION=$(git rev-parse --verify HEAD 2>/dev/null || true)
    local relative candidate
    for relative in "${RUNTIME_FILES[@]}"; do
        for candidate in "$relative" "$relative.bak"; do
            remember_runtime_file "$candidate"
        done
    done
    for candidate in .haru_jobs/*.json; do
        remember_runtime_file "$candidate"
    done
    runtime_python "$RUNTIME_SCRIPT_DIR/runtime_ops.py" --project "$PWD" capture "$RUNTIME_SNAPSHOT" \
        --revision "${RUNTIME_PREVIOUS_REVISION:-unknown}"
    echo "Da sao luu du lieu: $RUNTIME_SNAPSHOT"
}

pull_code_preserving_runtime() {
    local relative
    local stash_paths=(.)
    RUNTIME_PULL_ATTEMPTED=1
    for relative in "${RUNTIME_FILES[@]}"; do
        stash_paths+=(":(exclude)$relative" ":(exclude)$relative.bak")
        # Handle tracked files individually: an untracked path must not cancel the rest.
        if git ls-files --error-unmatch -- "$relative" >/dev/null 2>&1; then
            git update-index --skip-worktree -- "$relative"
        fi
    done
    git stash push -m 'AutomationBot code before update' -- "${stash_paths[@]}"
    git pull --ff-only origin main
    RUNTIME_CODE_UPDATED=1
    restore_runtime_snapshot
}

begin_runtime_start() {
    mkdir -p .runtime
    RUNTIME_STARTED_MANAGER="$1"
    RUNTIME_START_EPOCH=$(runtime_python -c 'import time; print(time.time())')
    RUNTIME_START_EPOCH="${RUNTIME_START_EPOCH//$'\r'/}"
}

runtime_manager_running() {
    case "$RUNTIME_STARTED_MANAGER" in
        pm2) pm2 pid automationbot 2>/dev/null | grep -Eq '^[1-9][0-9]*$' ;;
        docker) [ "$(docker inspect -f '{{.State.Running}}' automation_bot 2>/dev/null)" = true ] ;;
        direct) kill -0 "$RUNTIME_STARTED_PID" 2>/dev/null ;;
    esac
}

wait_for_runtime_health() {
    local timeout="${AUTOMATIONBOT_HEALTH_TIMEOUT:-90}"
    case "$timeout" in
        *[!0-9]*) echo "AUTOMATIONBOT_HEALTH_TIMEOUT phai la so giay." >&2; return 1 ;;
    esac
    local stop_at=$((SECONDS + 10#$timeout))
    local revision
    revision=$(git rev-parse --verify HEAD)
    while [ "$SECONDS" -le "$stop_at" ]; do
        if runtime_manager_running &&
            runtime_python "$RUNTIME_SCRIPT_DIR/runtime_ops.py" --project "$PWD" \
                record-release "$revision" "$RUNTIME_STARTED_MANAGER" --after "$RUNTIME_START_EPOCH"; then
            RUNTIME_UPDATE_DONE=1
            return 0
        fi
        sleep 2
    done
    echo "Khong nhan duoc tin hieu san sang tu bot sau ${timeout}s." >&2
    return 1
}
