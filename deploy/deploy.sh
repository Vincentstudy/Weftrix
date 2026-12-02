#!/usr/bin/env bash
# LiAgent 一键部署脚本（Docker Compose）
#
# 用法（在代码根目录或任意位置执行均可，脚本会自动把代码同步到部署目录）：
#   sudo bash deploy/deploy.sh                       # 默认：本地运行时、Web 端口 8080
#   sudo bash deploy/deploy.sh --runtime sdk         # SDK 运行时（镜像内置 Node.js + dsh CLI）
#   sudo bash deploy/deploy.sh --dir /data/local/liagent --web-port 8081
#
# 选项：
#   --runtime local|sdk|auto   运行时模式，默认 local（镜像内置 Node.js 24 + dsh CLI，sdk 开箱可用）
#   --dir PATH                 部署目录，默认 /data/local/liagent
#   --web-port PORT            Web 对外端口，默认 8080（被占用时自动顺延）
#   --backend-port PORT        后端对外端口，默认 8000（被占用时自动顺延）
#   --admin-user NAME          初始管理员账号，默认 admin
#   --admin-password PASS      初始管理员密码，默认随机生成
#   --mysql                    使用 MySQL 替代内置 SQLite
#   --no-build                 不重新构建镜像（仅启动）
#   -h, --help                 帮助
#
# 重复执行是安全的：.env 中已生成的密钥/密码会被保留，数据卷不会丢。

set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
SRC_DIR=$(cd "$SCRIPT_DIR/.." && pwd)

RUNTIME_MODE="local"
RUNTIME_EXPLICIT=0
DEPLOY_DIR="/data/local/liagent"
WEB_PORT=""
BACKEND_PORT=""
ADMIN_USER="admin"
ADMIN_PASSWORD=""
USE_MYSQL=0
NO_BUILD=0

log()  { printf "\033[36m[deploy]\033[0m %s\n" "$*"; }
warn() { printf "\033[33m[deploy]\033[0m %s\n" "$*"; }
die()  { printf "\033[31m[deploy]\033[0m %s\n" "$*" >&2; exit 1; }

usage() {
  cat <<'TXT'
LiAgent 一键部署（Docker Compose）

用法：
  sudo bash deploy/deploy.sh [选项]

选项：
  --runtime local|sdk|auto   运行时模式，默认 local（镜像内置 Node.js 24 + dsh CLI，sdk 开箱可用）
  --dir PATH                 部署目录，默认 /data/local/liagent
  --web-port PORT            Web 对外端口，默认 8080（被占用时自动顺延）
  --backend-port PORT        后端对外端口，默认 8000（被占用时自动顺延）
  --admin-user NAME          初始管理员账号，默认 admin
  --admin-password PASS      初始管理员密码，默认随机生成
  --mysql                    使用 MySQL 替代内置 SQLite
  --no-build                 不重新构建镜像（仅启动）
  -h, --help                 帮助

重复执行是安全的：.env 中已生成的密钥/密码会被保留，数据卷不会丢。
TXT
}

while [ $# -gt 0 ]; do
  case "$1" in
    --runtime)        RUNTIME_MODE="${2:?--runtime 需要参数}"; RUNTIME_EXPLICIT=1; shift 2 ;;
    --dir)            DEPLOY_DIR="${2:?--dir 需要参数}"; shift 2 ;;
    --web-port)       WEB_PORT="${2:?--web-port 需要参数}"; shift 2 ;;
    --backend-port)   BACKEND_PORT="${2:?--backend-port 需要参数}"; shift 2 ;;
    --admin-user)     ADMIN_USER="${2:?--admin-user 需要参数}"; shift 2 ;;
    --admin-password) ADMIN_PASSWORD="${2:?--admin-password 需要参数}"; shift 2 ;;
    --mysql)          USE_MYSQL=1; shift ;;
    --no-build)       NO_BUILD=1; shift ;;
    -h|--help)        usage; exit 0 ;;
    *) die "未知参数: $1（--help 查看用法）" ;;
  esac
done

case "$RUNTIME_MODE" in
  local|sdk|auto) ;;
  *) die "--runtime 只能是 local / sdk / auto" ;;
esac

# ---------- 1. 环境检查 ----------
command -v docker >/dev/null 2>&1 || die "未安装 Docker，请先安装：
  curl -fsSL https://get.docker.com | sh && systemctl enable --now docker"
docker info >/dev/null 2>&1 || die "无法连接 Docker 守护进程：请确认 docker 已启动，或用 root / docker 组用户运行"
docker compose version >/dev/null 2>&1 || die "缺少 docker compose v2 插件（docker compose version 失败）"

if [ "$(id -u)" -ne 0 ]; then
  warn "当前不是 root，若后续构建/写目录出现权限问题，请改用 root 运行"
fi

# ---------- 2. 同步代码到部署目录 ----------
mkdir -p "$DEPLOY_DIR"
if [ "$(cd "$DEPLOY_DIR" && pwd)" != "$SRC_DIR" ]; then
  log "同步代码：$SRC_DIR -> $DEPLOY_DIR"
  tar -C "$SRC_DIR" -cf - \
      --exclude='./data' --exclude='./.git' --exclude='.git' \
      --exclude='node_modules' --exclude='__pycache__' --exclude='*.pyc' \
      --exclude='./frontend/dist' --exclude='.venv' --exclude='./.pytest_cache' \
      --exclude='./.ruff_cache' --exclude='./.env' \
      --exclude='./.agent-teams' --exclude='./.aiops-code-run' --exclude='./.screenshots' \
      --exclude='./.trae-html-share-packages' --exclude='./attachments' --exclude='./notes' \
      --exclude='./reports' --exclude='./tmp' --exclude='./2026-*' \
      --exclude='./spec.md' --exclude='./tasks.md' --exclude='./work.md' \
      --exclude='./releases' --exclude='./.mypy_cache' \
      --exclude='*.db' --exclude='*.db-*' --exclude='*.sqlite*' \
      --exclude='*.log' . \
    | tar -C "$DEPLOY_DIR" -xf -
fi
ENV_FILE="$DEPLOY_DIR/.env"

# ---------- 3. 端口选择（占用则自动顺延） ----------
port_busy() { ss -lnt 2>/dev/null | awk '{print $4}' | grep -qE "[:.]$1\$"; }
port_of_ours() {
  docker ps --format '{{.Names}}|{{.Ports}}' 2>/dev/null \
    | grep '^liagent-' | grep -q ":$1->"
}
pick_port() {
  local start="$1" p="$1" i=0
  while [ "$i" -lt 40 ]; do
    if ! port_busy "$p" || port_of_ours "$p"; then echo "$p"; return 0; fi
    p=$((p + 1)); i=$((i + 1))
  done
  die "端口 $start 起 40 个端口均被占用"
}

get_env() { [ -f "$ENV_FILE" ] && sed -n "s/^$1=//p" "$ENV_FILE" | tail -n 1 || true; }

[ -n "$WEB_PORT" ] || WEB_PORT=$(get_env WEB_PORT)
[ -n "$WEB_PORT" ] || WEB_PORT=8080
[ -n "$BACKEND_PORT" ] || BACKEND_PORT=$(get_env BACKEND_PORT)
[ -n "$BACKEND_PORT" ] || BACKEND_PORT=8000
W_H=$(get_env WEAVIATE_HTTP_PORT); [ -n "$W_H" ] || W_H=8086
W_G=$(get_env WEAVIATE_GRPC_PORT); [ -n "$W_G" ] || W_G=50051

WEB_PORT=$(pick_port "$WEB_PORT")
BACKEND_PORT=$(pick_port "$BACKEND_PORT")
WEAVIATE_HTTP_PORT=$(pick_port "$W_H")
WEAVIATE_GRPC_PORT=$(pick_port "$W_G")

# ---------- 4. 生成 / 复用 .env ----------
# 未显式指定 --runtime 时沿用上次部署的运行时模式，避免重复部署把 SDK 悄悄改回 local
if [ "$RUNTIME_EXPLICIT" -eq 0 ]; then
  PREV_RUNTIME=$(get_env AIOPS_DSH_RUNTIME_MODE)
  case "$PREV_RUNTIME" in local|sdk|auto) RUNTIME_MODE="$PREV_RUNTIME" ;; esac
fi

SECRET_KEY=$(get_env AIOPS_SECRET_KEY)
[ -n "$SECRET_KEY" ] || SECRET_KEY=$(openssl rand -hex 32 2>/dev/null || od -An -N32 -tx1 /dev/urandom | tr -d ' \n')

ENV_NEW=0
if [ ! -f "$ENV_FILE" ]; then
  ENV_NEW=1
  [ -n "$ADMIN_PASSWORD" ] || ADMIN_PASSWORD=$(openssl rand -hex 8 2>/dev/null || date +%s%N | tail -c 17)
else
  [ -n "$ADMIN_PASSWORD" ] || ADMIN_PASSWORD=$(get_env AIOPS_ADMIN_PASSWORD)
  [ -n "$ADMIN_PASSWORD" ] || ADMIN_PASSWORD=$(openssl rand -hex 8 2>/dev/null || date +%s%N | tail -c 17)
fi

umask 077
cat > "$ENV_FILE" <<EOF
# 由 deploy/deploy.sh 生成，重复部署会保留密钥与密码
COMPOSE_PROJECT_NAME=liagent
AIOPS_DSH_RUNTIME_MODE=$RUNTIME_MODE
AIOPS_SECRET_KEY=$SECRET_KEY
AIOPS_ADMIN_USER=$ADMIN_USER
AIOPS_ADMIN_PASSWORD=$ADMIN_PASSWORD
WEB_PORT=$WEB_PORT
BACKEND_PORT=$BACKEND_PORT
WEAVIATE_HTTP_PORT=$WEAVIATE_HTTP_PORT
WEAVIATE_GRPC_PORT=$WEAVIATE_GRPC_PORT
EOF
umask 022
log "配置写入 $ENV_FILE（运行时=$RUNTIME_MODE，Web=$WEB_PORT，后端=$BACKEND_PORT）"

# ---------- 5. 构建并启动 ----------
COMPOSE_FILES=(-f docker-compose.yml)
if [ "$USE_MYSQL" -eq 1 ]; then COMPOSE_FILES+=(-f docker-compose.mysql.yml); fi
cd "$DEPLOY_DIR"

if [ "$NO_BUILD" -eq 1 ]; then
  log "启动容器（跳过构建）"
  docker compose "${COMPOSE_FILES[@]}" up -d --remove-orphans
else
  log "构建镜像并启动（首次构建耗时较长，取决于网络）"
  docker compose "${COMPOSE_FILES[@]}" up -d --build --remove-orphans
fi

# ---------- 6. 等待健康检查 ----------
log "等待后端健康检查（最多 5 分钟）"
ok=0
for i in $(seq 1 60); do
  if curl -fsS --max-time 3 "http://127.0.0.1:${WEB_PORT}/api/health" >/tmp/liagent_health.$$ 2>/dev/null; then
    ok=1; break
  fi
  sleep 5
done
[ "$ok" -eq 1 ] || { docker compose "${COMPOSE_FILES[@]}" logs --tail 80 backend || true; rm -f /tmp/liagent_health.$$; die "健康检查失败，请查看上方日志"; }
HEALTH=$(cat /tmp/liagent_health.$$); rm -f /tmp/liagent_health.$$
log "健康检查通过：$HEALTH"

# ---------- 7. 功能自检（登录 + 运行时 + dsh） ----------
TOKEN=$(curl -fsS --max-time 10 -X POST "http://127.0.0.1:${WEB_PORT}/api/auth/login" \
  -H 'Content-Type: application/json' \
  -d "{\"username\":\"${ADMIN_USER}\",\"password\":\"${ADMIN_PASSWORD}\"}" 2>/dev/null \
  | sed -n 's/.*"token": *"\([^"]*\)".*/\1/p')
if [ -z "$TOKEN" ]; then
  warn "自动登录失败（可能是已存在旧数据且密码不同），请用浏览器登录后到「设置 → 运行时」确认"
else
  # 数据库里的运行时设置优先于 .env 默认值：显式指定 --runtime 时同步写库，
  # 保证重复部署也能真正切换到目标运行时（否则旧库里的设置会一直生效）；
  # 未显式指定时不动数据库，避免覆盖用户在设置页里的选择。
  if [ "$RUNTIME_EXPLICIT" -eq 1 ] && [ "$RUNTIME_MODE" != "auto" ]; then
    curl -fsS --max-time 10 -X PUT "http://127.0.0.1:${WEB_PORT}/api/runtime/settings" \
      -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
      -d "{\"mode\":\"${RUNTIME_MODE}\"}" >/dev/null 2>&1 \
      || warn "运行时模式写库失败，将沿用已有设置"
  fi
  RUNTIME_JSON=$(curl -fsS --max-time 10 -H "Authorization: Bearer $TOKEN" \
    "http://127.0.0.1:${WEB_PORT}/api/runtime/settings" 2>/dev/null || true)
  log "运行时自检：$RUNTIME_JSON"
  EFFECTIVE_MODE=$(printf '%s' "$RUNTIME_JSON" | sed -n 's/.*"mode": *"\([^"]*\)".*/\1/p')
  if [ "$RUNTIME_MODE" = "sdk" ]; then
    printf '%s' "$RUNTIME_JSON" | grep -q '"sdk_usable": *true' \
      || die "SDK 运行时不可用（镜像内缺少 deepseek-harness-sdk 或 dsh 运行时），请检查后端构建日志"
  fi
fi

DSH_VERSIONS=$(docker compose "${COMPOSE_FILES[@]}" exec -T backend python -c \
  "from app.core import dsh_capabilities as c; print(c.capabilities()['versions'])" 2>/dev/null || true)
if [ -n "$DSH_VERSIONS" ]; then
  log "dsh 组件版本：$DSH_VERSIONS"
  if [ "$RUNTIME_MODE" = "sdk" ] && printf '%s' "$DSH_VERSIONS" | grep -q "'cli': None"; then
    die "SDK 运行时缺少可执行的 dsh CLI，请检查后端镜像（去掉 --no-build 重新构建）"
  fi
fi

# SDK 运行时依赖系统 Node.js（镜像已预装）；--no-build 沿用旧镜像时这里能提前发现
if [ "$RUNTIME_MODE" = "sdk" ]; then
  NODE_VER=$(docker compose "${COMPOSE_FILES[@]}" exec -T backend node --version 2>/dev/null | tr -d '\r' || true)
  [ -n "$NODE_VER" ] || die "镜像内未检测到 Node.js，SDK 运行时不可用；请使用最新代码重新构建镜像（不要加 --no-build）"
  log "Node.js：$NODE_VER"
fi

# ---------- 8. 完成 ----------
cat <<EOF

============================================================
 LiAgent 部署完成
------------------------------------------------------------
 访问地址 : http://<服务器IP>:${WEB_PORT}
 部署目录 : ${DEPLOY_DIR}
 管理员   : ${ADMIN_USER} / ${ADMIN_PASSWORD}$([ "$ENV_NEW" -eq 1 ] && echo "（首次初始化密码）" || echo "（沿用上次配置）")
 运行时   : ${EFFECTIVE_MODE:-$RUNTIME_MODE}
 数据卷   : liagent_aiops-data（docker volume ls 查看）
------------------------------------------------------------
 常用命令（在 ${DEPLOY_DIR} 下执行）：
   docker compose ps                       # 查看状态
   docker compose logs -f backend          # 后端日志
   docker compose restart backend          # 重启后端
   docker compose down                     # 停止（保留数据）
   bash deploy/deploy.sh --runtime sdk     # 切换默认运行时并重新部署
============================================================
EOF
