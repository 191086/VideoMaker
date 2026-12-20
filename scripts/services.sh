#!/usr/bin/env bash
# 本地开发环境管理。全部服务与工具链都跑在 Docker 里，不依赖宿主机包管理器。
#
# 多 worktree / 多套环境并行：compose 项目名默认取仓库目录名，宿主机端口可用
# 环境变量覆盖（API_PORT / WEB_PORT / POSTGRES_PORT / REDIS_PORT / MINIO_PORT /
# MINIO_CONSOLE_PORT / STUDIO_PORT，或写在项目根目录 .env 里）。脚本里的健康
# 检查通过 `docker compose port` 解析实际端口，互不串扰。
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
#   scripts/services.sh reset [--yes]  停止并删除本项目容器与数据卷（默认需确认）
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

# 服务在宿主机上的实际端口（跟随端口覆盖），服务未启动时输出为空
service_port() {
  compose port "$1" "$2" 2>/dev/null | awk -F: '{print $NF}' | tail -n 1 || true
}

api_health_url() {
  local p; p=$(service_port api 8000)
  [ -n "$p" ] && printf 'http://localhost:%s/api/health' "$p" || true
}

web_url() {
  local p; p=$(service_port web 3000)
  [ -n "$p" ] && printf 'http://localhost:%s' "$p" || true
}

# /api/health 返回 {"status":"ok"|"degraded",...}：只认 ok，degraded 视为未就绪
api_ready() {
  local url; url=$(api_health_url)
  [ -n "$url" ] && curl -sf --max-time 5 "$url" 2>/dev/null | grep -q '"status":"ok"'
}

cmd_setup() {
  need_docker
  ensure_env
  log "构建开发镜像（Node 22 + Python 3.12 + FFmpeg + Cairo/Pango）..."
  compose build
  log "安装 Node / Python 依赖到命名卷..."
  compose run --rm deps-node
  compose run --rm deps-python
  log "预下载 Remotion Chrome Headless Shell（失败不阻塞启动）..."
  if ! compose run --rm deps-browser; then
    log "Chrome 下载失败（remotion.media 偶发不可达，已自动重试 3 次）。"
    log "  导出 / Remotion Studio / AI 优化需要它；网络恢复后执行：docker compose run --rm deps-browser"
  fi
  log "setup 完成，执行 scripts/services.sh start 启动"
}

cmd_start() {
  need_docker
  ensure_env
  log "启动 PostgreSQL / Redis / MinIO / API / Web / Worker..."
  compose up -d
  log "等待 API 就绪（status=ok）..."
  local i
  for i in $(seq 1 60); do
    if api_ready; then
      log "Web  $(web_url)"
      log "API  $(api_health_url | sed 's|/api/health||')（Swagger /docs）"
      log "MinIO 控制台 http://localhost:$(service_port minio 9001)（minioadmin / minioadmin）"
      return 0
    fi
    sleep 2
  done
  fail "API 未在 120 秒内就绪（或 /api/health 非 ok），查看日志：scripts/services.sh logs api"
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
  compose ps -a
  printf '\n'
  local api_url; api_url=$(api_health_url)
  local web; web=$(web_url)
  if api_ready; then
    log "API ${api_url%/api/health} 健康"
  elif [ -n "$api_url" ]; then
    log "API ${api_url%/api/health} 可达但 /api/health 非 ok（degraded 或依赖异常）"
  else
    log "API 不可达"
  fi
  if [ -n "$web" ] && curl -sf --max-time 5 "$web" >/dev/null 2>&1; then
    log "Web $web 可达"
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

# Compose 实际解析出的项目名（优先级：环境变量 > 根目录 .env > 目录名）。
# reset 的确认提示必须用它，否则 .env 设了 COMPOSE_PROJECT_NAME 时会提示
# 一个名字、删的却是另一个项目。
compose_project() {
  local name
  name=$(compose config --format json 2>/dev/null | grep -o '"name": *"[^"]*"' | head -n 1 | sed 's/.*: *"//; s/"$//')
  printf '%s' "${name:-${COMPOSE_PROJECT_NAME:-$(basename "$ROOT")}}"
}

cmd_reset() {
  need_docker
  local project; project=$(compose_project)
  if [ "${1:-}" != "--yes" ]; then
    log "Compose 项目：${project}"
    log "将删除该项目的容器与数据卷（数据库、MinIO、node_modules、.venv、.next）。"
    log "只影响当前项目，不触碰其他 worktree / 其他项目名的数据。"
    printf '确认删除？输入 y 继续：'
    local reply
    read -r reply || fail "未确认（非交互环境请显式使用 reset --yes）"
    [ "$reply" = "y" ] || fail "已取消"
  fi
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
  reset)   shift; cmd_reset "$@" ;;
  *) fail "未知命令: $1（可用: setup | start | stop | restart | status | logs | shell | exec | migrate | reset）" ;;
esac
