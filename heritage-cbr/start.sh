#!/bin/bash
# =============================================================================
# 基于GIS+CBR的历史文化遗产保护平台 — 一键启动/停止/重启脚本
# 组件：PostgreSQL 18 + FastAPI (8011) + Streamlit/Folium (8504)
# 用法：
#   ./start.sh            启动全部服务
#   ./start.sh stop       停止全部服务
#   ./start.sh restart    重新启动全部服务
#   ./start.sh status     查看各服务状态
# =============================================================================

set -e

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
API_PORT=8011
WEB_PORT=8504
DB_NAME="heritage_cbr"
DB_USER="cbr"
DB_PASSWORD="cbr_dev_2026"

# 关键路径（根据实际 Homebrew 安装位置调整）
HOMEBREW_PREFIX="/Users/openclaw/.homebrew"
PGDATA="$HOMEBREW_PREFIX/var/postgresql@18"
PG_CTL="$HOMEBREW_PREFIX/bin/pg_ctl"
PSQL="$HOMEBREW_PREFIX/bin/psql"
PIP="$HOMEBREW_PREFIX/bin/pip3"
PYTHON="$HOMEBREW_PREFIX/bin/python3"

# 日志文件
API_LOG="/tmp/heritage-cbr-api.log"
WEB_LOG="/tmp/heritage-cbr-web.log"

# ─────────────────────────────────────────────────────────────────────────────
# 颜色输出
# ─────────────────────────────────────────────────────────────────────────────
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

info()  { echo -e "${CYAN}[INFO]${NC}  $1"; }
ok()    { echo -e "${GREEN}[OK]${NC}    $1"; }
warn()  { echo -e "${YELLOW}[WARN]${NC}  $1"; }
err()   { echo -e "${RED}[ERROR]${NC} $1"; }

# ─────────────────────────────────────────────────────────────────────────────
# 辅助函数
# ─────────────────────────────────────────────────────────────────────────────

_pid_of_port() {
    lsof -ti :"$1" 2>/dev/null
}

_wait_for_port() {
    local port=$1 label=$2 timeout=${3:-30}
    for i in $(seq 1 "$timeout"); do
        if _pid_of_port "$port" > /dev/null; then
            return 0
        fi
        sleep 1
    done
    return 1
}

_db_ready() {
    # 优先尝试 Docker PostgreSQL（TCP 连接），再尝试 Homebrew（Unix socket）
    PGPASSWORD="$DB_PASSWORD" "$PSQL" -h localhost -d "$DB_NAME" -U "$DB_USER" -c "SELECT 1" 2>/dev/null >/dev/null ||
    "$PSQL" -d "$DB_NAME" -U "$DB_USER" -c "SELECT 1" 2>/dev/null >/dev/null
}

# ─────────────────────────────────────────────────────────────────────────────
# 服务管理
# ─────────────────────────────────────────────────────────────────────────────

stop_services() {
    info "停止所有服务..."

    local web_pid; web_pid=$(_pid_of_port "$WEB_PORT")
    if [ -n "$web_pid" ]; then
        kill "$web_pid" 2>/dev/null && ok "Web UI (PID $web_pid) 已停止" || warn "Web UI 停止失败"
    else
        info "Web UI 未运行"
    fi

    local api_pid; api_pid=$(_pid_of_port "$API_PORT")
    if [ -n "$api_pid" ]; then
        kill "$api_pid" 2>/dev/null && ok "CBR API (PID $api_pid) 已停止" || warn "CBR API 停止失败"
    else
        info "CBR API 未运行"
    fi

    # 不主动停止 PostgreSQL（可能被其他应用使用），仅提示
    if ! _db_ready; then
        info "PostgreSQL 未运行（稍后由本脚本启动）"
    fi
    sleep 1
}

start_db() {
    info "检查 PostgreSQL..."
    if _db_ready; then
        ok "PostgreSQL 已就绪"
        return 0
    fi

    info "启动 PostgreSQL (数据目录: $PGDATA)..."
    "$PG_CTL" -D "$PGDATA" start 2>/dev/null || {
        err "PostgreSQL 启动失败，请手动执行:"
        err "  $PG_CTL -D $PGDATA start"
        return 1
    }

    for i in $(seq 1 15); do
        if _db_ready; then
            ok "PostgreSQL 已就绪"
            return 0
        fi
        sleep 1
    done

    err "PostgreSQL 启动超时"
    return 1
}

start_api() {
    local existing; existing=$(_pid_of_port "$API_PORT")
    if [ -n "$existing" ]; then
        warn "CBR API 已在运行 (PID $existing)，跳过"
        return 0
    fi

    info "启动 CBR API (端口 $API_PORT)..."
    cd "$PROJECT_DIR/api"

    # 安装/更新依赖（静默，仅当依赖变化时）
    "$PIP" install -q -r requirements.txt 2>/dev/null || true

    nohup "$PYTHON" -m uvicorn main:app \
        --host 0.0.0.0 --port "$API_PORT" \
        > "$API_LOG" 2>&1 &

    local pid=$!
    if _wait_for_port "$API_PORT" "CBR API" 30; then
        ok "CBR API 已启动 (PID $(_pid_of_port $API_PORT))"
        ok "  API 文档: http://localhost:$API_PORT/docs"
        return 0
    else
        err "CBR API 启动失败，查看日志: tail -50 $API_LOG"
        return 1
    fi
}

start_web() {
    local existing; existing=$(_pid_of_port "$WEB_PORT")
    if [ -n "$existing" ]; then
        warn "Web UI 已在运行 (PID $existing)，跳过"
        return 0
    fi

    info "启动 Web UI (端口 $WEB_PORT)..."
    cd "$PROJECT_DIR/web"

    # 安装/更新依赖
    "$PIP" install -q -r requirements.txt 2>/dev/null || true

    CBR_API_URL="http://localhost:$API_PORT" \
    nohup "$PYTHON" -m streamlit run app.py \
        --server.port "$WEB_PORT" \
        --server.address 0.0.0.0 \
        --server.headless true \
        > "$WEB_LOG" 2>&1 &

    if _wait_for_port "$WEB_PORT" "Web UI" 30; then
        ok "Web UI 已启动 (PID $(_pid_of_port $WEB_PORT))"
        ok "  Web UI:   http://localhost:$WEB_PORT"
        return 0
    else
        err "Web UI 启动失败，查看日志: tail -50 $WEB_LOG"
        return 1
    fi
}

show_status() {
    echo ""
    echo "========== 服务状态 =========="

    # PostgreSQL
    if _db_ready; then
        local case_count; case_count=$(PGPASSWORD="$DB_PASSWORD" "$PSQL" -h localhost -d "$DB_NAME" -U "$DB_USER" -tA -c "SELECT count(*) FROM cases;" 2>/dev/null || echo "?")
        ok "PostgreSQL   运行中  | 数据库: $DB_NAME | 案例数: $case_count"
    else
        err "PostgreSQL   未运行"
    fi

    # API
    local api_pid; api_pid=$(_pid_of_port "$API_PORT")
    if [ -n "$api_pid" ]; then
        ok "CBR API     运行中  | 端口: $API_PORT | PID: $api_pid"
    else
        err "CBR API     未运行"
    fi

    # Web UI
    local web_pid; web_pid=$(_pid_of_port "$WEB_PORT")
    if [ -n "$web_pid" ]; then
        ok "Web UI      运行中  | 端口: $WEB_PORT | PID: $web_pid"
    else
        err "Web UI      未运行"
    fi

    echo "================================"
    echo ""
    info "访问地址:"
    echo "  Web UI:   http://localhost:$WEB_PORT"
    echo "  API 文档: http://localhost:$API_PORT/docs"
    echo "  数据库:   localhost:5432 ($DB_USER / $DB_NAME)"
    echo ""
    info "日志文件:"
    echo "  API:  $API_LOG"
    echo "  Web:  $WEB_LOG"
    echo ""
}

# ─────────────────────────────────────────────────────────────────────────────
# 主入口
# ─────────────────────────────────────────────────────────────────────────────

case "${1:-start}" in
    start)
        echo ""
        echo "=== 基于GIS+CBR的历史文化遗产保护平台 ==="
        echo ""
        start_db
        start_api
        start_web
        show_status
        ;;
    stop)
        stop_services
        ok "所有服务已停止"
        ;;
    restart)
        stop_services
        sleep 2
        echo ""
        echo "=== 重新启动 ==="
        echo ""
        start_db
        start_api
        start_web
        show_status
        ;;
    status)
        show_status
        ;;
    *)
        echo "用法: $0 {start|stop|restart|status}"
        echo ""
        echo "  start     启动全部服务（默认）"
        echo "  stop      停止全部服务"
        echo "  restart   重新启动全部服务"
        echo "  status    查看各服务状态"
        exit 1
        ;;
esac