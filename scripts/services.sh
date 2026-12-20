#!/usr/bin/env bash
# 本地开发环境管理。全部服务与工具链都跑在 Docker 里，不依赖宿主机包管理器。
#
# 用法：
#   scripts/services.sh setup          构建镜像、初始化 apps/api/.env、把依赖装进命名卷
#   scripts/services.sh start          启动 PostgreSQL / Redis / MinIO / API / Web / Worker
#   scripts/services.sh stop           停止全部容器（保留数据卷）
#   scripts/services.sh restart        重启应用容器（api / web / worker / dev）
#   scripts/services.sh status         查看容器与端口健康状态
#   scripts/services.sh logs [服务]    跟踪日志
#   scripts/services.sh shell          进入 dev 容器（工作目录 /app）
#   scripts/services.sh exec <命令...> 在 dev 容器内执行命令
#   scripts/services.sh migrate        执行 Alembic 迁移
#   scripts/services.sh reset          停止并删除容器与数据卷（谨慎，会清空数据库和 MinIO）
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

log() { printf '· %s\n' "$*"; }
fail() { printf '✗ %s\n' "$*" >&2; exit 1; }

compose() { docker compose "$@"; }

need_docker() {
  command -v docker >/dev/null 2>&1 || fail "未安装 Docker，请先安装 Docker Desktop / Docker Engine"
  docker info >/dev/null 2>&1 || fail "Docker 未启动，或当前用户无权访问 Docker"
  docker compose version >/dev/null 2>&1 || fail "缺少 Docker Compose v2（docker compose）"
}

ensure_env() {
  if [ ! -f apps/api/.env ]; then
    cp apps/api/.env.example apps/api/.env
    log "已从 .env.example 创建 apps/api/.env，按需填写 LLM_API_KEY"
  fi
}

cmd_setup() {
  need_docker
  ensure_env
  log "构建开发镜像（Node 22 + Python 3.12 + FFmpeg + Cairo/Pango）..."
  compose build
  log "安装 Node / Python 依赖到命名卷..."
  compose run --rm deps
  log "setup 完成，执行 scripts/services.sh start 启动"
}

cmd_start() {
  need_docker
  ensure_env
  log "启动 PostgreSQL / Redis / MinIO / API / Web / Worker..."
  compose up -d
  log "等待 API 就绪..."
  local i
  for i in $(seq 1 60); do
    if curl -sf http://localhost:8000/api/health >/dev/null 2>&1; then
      log "Web  http://localhost:3000"
      log "API  http://localhost:8000（Swagger /docs）"
      log "MinIO 控制台 http://localhost:9001（minioadmin / minioadmin）"
      return 0
    fi
    sleep 2
  done
  fail "API 未在 120 秒内就绪，查看日志：scripts/services.sh logs api"
}

cmd_stop() {
  need_docker
  compose stop
  log "容器已停止（数据卷保留）"
}

cmd_restart() {
  need_docker
  compose restart api web worker dev
  log "应用容器已重启"
}

cmd_status() {
  need_docker
  compose ps
  printf '\n'
  if curl -sf http://localhost:8000/api/health >/dev/null 2>&1; then
    log "API http://localhost:8000 可达"
  else
    log "API 不可达"
  fi
  if curl -sf http://localhost:3000 >/dev/null 2>&1; then
    log "Web http://localhost:3000 可达"
  else
    log "Web 不可达"
  fi
}

cmd_logs() {
  need_docker
  compose logs -f --tail=100 "$@"
}

cmd_shell() {
  need_docker
  compose up -d dev >/dev/null
  compose exec dev bash
}

cmd_exec() {
  need_docker
  if [ "$#" -eq 0 ]; then
    fail "exec 需要命令，例如：scripts/services.sh exec pnpm test"
  fi
  compose up -d dev >/dev/null
  compose exec dev "$@"
}

cmd_migrate() {
  need_docker
  compose exec api uv run alembic upgrade head
}

cmd_reset() {
  need_docker
  log "即将删除容器与数据卷（数据库、MinIO、node_modules、.venv）..."
  compose down -v --remove-orphans
  log "已清空；重新开始请执行 scripts/services.sh setup"
}

case "${1:-status}" in
  setup)   cmd_setup ;;
  start)   cmd_start ;;
  stop)    cmd_stop ;;
  restart) cmd_restart ;;
  status)  cmd_status ;;
  logs)    shift; cmd_logs "$@" ;;
  shell)   cmd_shell ;;
  exec)    shift; cmd_exec "$@" ;;
  migrate) cmd_migrate ;;
  reset)   cmd_reset ;;
  *) fail "未知命令: $1（可用: setup | start | stop | restart | status | logs | shell | exec | migrate | reset）" ;;
esac
