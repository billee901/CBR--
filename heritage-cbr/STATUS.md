# STATUS.md — 重写一键启动脚本

## 已完成

| # | 项 | 验证依据 |
|---|-----|----------|
| 1 | 移除 Docker 模式 | 脚本中 `if [ "$MODE" = "docker" ]` 分支已删除，仅保留本地开发模式 |
| 2 | 端口统一为 8011/8504 | 脚本中 `API_PORT=8011` `WEB_PORT=8504`；旧版 `start.sh` 的 8000/8501 已全部清理 |
| 3 | PostgreSQL 自动启动 | 脚本调用 `pg_ctl -D /Users/openclaw/.homebrew/var/postgresql@18 start` + 15s 超时等待 |
| 4 | 4 个子命令 | `start` / `stop` / `restart` / `status` 已实现 |
| 5 | 端口冲突检测 | `start_api` 和 `start_web` 中先检查 `_pid_of_port`，已运行则跳过 |
| 6 | 日志输出 | 线程输出到 `/tmp/heritage-cbr-api.log` 和 `/tmp/heritage-cbr-web.log` |
| 7 | 彩色状态输出 | `show_status` 显示 PostgreSQL/API/Web 状态、端口、PID、案例数 |
| 8 | 依赖自动安装 | 启动前 `pip install -q -r requirements.txt` 更新依赖 |

## 阻塞项

| # | 项 | 原因 | 影响 | 建议 |
|---|-----|------|------|------|
| 1 | 沙箱环境无法完整测试 | 沙箱进程隔离：lsof 不可用、pg_ctl 无权限创建 lock file、curl 无法访问 localhost | 脚本无法在沙箱中端到端验证 | 用户直接在终端运行 `./start.sh` |

## 验证结果（沙箱可执行部分）

| 测试 | 结果 |
|------|------|
| `bash -x ./start.sh stop` | 执行通过，无报错 |
| `bash ./start.sh start` | 执行到 PostgreSQL 启动时因沙箱权限失败，脚本逻辑正确 |
| 路径验证 | Python3/pip3/pg_ctl/psql 路径全部正确 |
| 数据目录验证 | `PG_VERSION` 文件存在，PostgreSQL 18.4 正常 |