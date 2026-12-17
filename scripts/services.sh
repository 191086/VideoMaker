#!/usr/bin/env bash
# 本地基础设施管理。本机不使用 Docker，全部通过 Homebrew 安装与运行。
#
# 用法：
#   scripts/services.sh setup    安装缺失的 brew 依赖（postgresql@17 / redis / minio / ffmpeg / cairo / pango）
#   scripts/services.sh start    启动 postgresql@17、redis、minio（brew services），并确保数据库存在
#   scripts/services.sh stop     停止以上服务
#   scripts/services.sh status   查看服务与端口状态
#   scripts/services.sh reset    停止服务，并清空数据库与 MinIO 数据（谨慎）
set -euo pipefail

PG_FORMULA="postgresql@17"
PG_BIN="$(brew --prefix)/opt/${PG_FORMULA}/bin"
DB_NAME="${DB_NAME:-videomaker}"
DB_URL="${DATABASE_URL:-postgresql://@localhost:5432/${DB_NAME}}"

SERVICES=("${PG_FORMULA}" redis minio)
FORMULAE=("${PG_FORMULA}" redis minio ffmpeg cairo pango)

log() { printf '· %s\n' "$*"; }
fail() { printf '✗ %s\n' "$*" >&2; exit 1; }

is_started() {
  brew services list | awk -v f="$1" '$1 == f { print $2 }' | grep -q '^started$'
}

wait_for() {
  local desc="$1"; shift
  local i
  for i in $(seq 1 30); do
    if "$@" >/dev/null 2>&1; then log "${desc} 就绪"; return 0; fi
    sleep 1
  done
  fail "${desc} 未在 30s 内就绪"
}

ensure_started() {
  if is_started "$1"; then
    log "$1 已在运行"
  else
    brew services start "$1"
  fi
}

ensure_database() {
  if "$PG_BIN/psql" -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname = '${DB_NAME}'" | grep -q 1; then
    log "数据库 ${DB_NAME} 已存在"
  else
    "$PG_BIN/createdb" "$DB_NAME"
    log "已创建数据库 ${DB_NAME}"
  fi
}

cmd_setup() {
  local f
  for f in "${FORMULAE[@]}"; do
    if brew list --formula "$f" >/dev/null 2>&1; then
      log "$f 已安装"
    else
      log "安装 $f ..."
      brew install "$f"
    fi
  done
  log "Node: $(node -v 2>/dev/null || echo '未安装')  pnpm: $(pnpm -v 2>/dev/null || echo '未安装')  uv: $(uv --version 2>/dev/null | cut -d' ' -f2 || echo '未安装')"
}

cmd_start() {
  local s
  for s in "${SERVICES[@]}"; do
    ensure_started "$s"
  done
  wait_for "PostgreSQL" "$PG_BIN/pg_isready" -h localhost -p 5432
  wait_for "Redis" redis-cli ping
  wait_for "MinIO" curl -sf http://localhost:9000/minio/health/live
  ensure_database
  log "DATABASE_URL=${DB_URL}"
}

cmd_stop() {
  local s
  for s in "${SERVICES[@]}"; do
    if is_started "$s"; then
      brew services stop "$s"
    else
      log "$s 未在运行"
    fi
  done
}

cmd_status() {
  brew services list | awk 'NR == 1 || $1 ~ /postgresql|redis|minio/'
  printf '\n'
  "$PG_BIN/pg_isready" -h localhost -p 5432 || true
  redis-cli ping 2>/dev/null || log "Redis 不可达"
  curl -sf http://localhost:9000/minio/health/live >/dev/null && log "MinIO http://localhost:9000 可达（控制台 http://localhost:9001）" || log "MinIO 不可达"
}

cmd_reset() {
  cmd_stop
  "$PG_BIN/dropdb" --if-exists "$DB_NAME"
  rm -rf "$(brew --prefix)/var/minio"/*
  log "已清空数据库 ${DB_NAME} 与 MinIO 数据目录"
}

case "${1:-status}" in
  setup)  cmd_setup ;;
  start)  cmd_start ;;
  stop)   cmd_stop ;;
  status) cmd_status ;;
  reset)  cmd_reset ;;
  *) fail "未知命令: $1（可用: setup | start | stop | status | reset）" ;;
esac
