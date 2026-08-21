# TASK.md — 重写一键启动脚本

## 目标

重写 `start.sh`，使其成为重启系统后拉起全部应用的可靠脚本，支持 start/stop/restart/status 四个子命令，以后日常使用只需 `./start.sh`。

## 范围

- 统一端口：API → 8011，Web UI → 8504（与当前运行状态一致）
- 支持 PostgreSQL 自动启动（`pg_ctl -D` 方式，非 Homebrew Service）
- 子命令：`start`（默认）、`stop`、`restart`、`status`
- 日志输出到 `/tmp/heritage-cbr-api.log` 和 `/tmp/heritage-cbr-web.log`
- 彩色状态输出，含案例数统计
- 端口冲突检测（已运行则跳过）
- 超时等待（PostgreSQL 15s，API/Web 30s）

## 不包含

- Docker 模式（已移除，当前只用本地开发模式）
- 系统级守护进程/launchd 自启动（仅手动脚本）
- 环境初始化（首次安装依赖仍由脚本自动完成）

## 验收标准

1. `./start.sh status` 能显示三个服务的运行状态
2. `./start.sh stop` 能停止 API 和 Web UI（不停止 PostgreSQL）
3. `./start.sh start` 能启动 PostgreSQL → API → Web UI
4. `./start.sh restart` 能完整走一遍停止→启动流程
5. 端口统一为 8011/8504，无 8000/8501 残留

## 实际产物

| 产物 | 路径 |
|------|------|
| 启动脚本 | `heritage-cbr/start.sh` |