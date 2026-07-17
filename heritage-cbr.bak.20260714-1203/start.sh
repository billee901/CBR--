#!/bin/bash
# HeritagePlan CBR 轻量 MVP 一键启动脚本
# 组件：普通 PostgreSQL(JSONB 几何) + FastAPI + Streamlit/Folium
# 已裁剪：PostGIS / pgvector / GeoServer / CBRkit / BGE 向量
# 用法：./start.sh [dev|docker]

set -e

MODE=${1:-dev}
PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"

echo "=== HeritagePlan CBR 轻量 MVP 启动 ==="
echo "模式: $MODE"
echo ""

if [ "$MODE" = "docker" ]; then
    # Docker 模式：一键启动全部服务
    echo "[1/3] 构建 Docker 镜像..."
    cd "$PROJECT_DIR/docker"
    docker-compose build

    echo "[2/3] 启动数据库..."
    docker-compose up -d db
    echo "  等待数据库就绪..."
    sleep 10

    echo "[3/3] 启动 API + Web..."
    docker-compose up -d api web

    echo ""
    echo "=== 启动完成 ==="
    echo "  Web UI:      http://localhost:8501"
    echo "  CBR API:     http://localhost:8000/docs"
    echo "  数据库:      localhost:5432 (cbr/cbr_dev_2026)"
    echo ""

else
    # 开发模式：手动启动各组件
    echo "[1/3] 启动数据库（Docker）..."
    cd "$PROJECT_DIR/docker"
    docker-compose up -d db
    echo "  等待数据库就绪..."
    sleep 10

    echo "[2/3] 启动 CBR API..."
    cd "$PROJECT_DIR/api"
    pip install -r requirements.txt 2>/dev/null
    uvicorn main:app --reload --port 8000 &
    API_PID=$!
    echo "  API PID: $API_PID"

    echo "[3/3] 启动 Web UI..."
    cd "$PROJECT_DIR/web"
    pip install -r requirements.txt 2>/dev/null
    streamlit run app.py --server.port 8501 &
    WEB_PID=$!
    echo "  Web PID: $WEB_PID"

    echo ""
    echo "=== 启动完成 ==="
    echo "  Web UI:      http://localhost:8501"
    echo "  CBR API:     http://localhost:8000/docs"
    echo "  数据库:      localhost:5432 (cbr/cbr_dev_2026)"
    echo ""
    echo "按 Ctrl+C 停止所有服务"

    trap "kill $API_PID $WEB_PID 2>/dev/null; exit" INT TERM
    wait
fi
