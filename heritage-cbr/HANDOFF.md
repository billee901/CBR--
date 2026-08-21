# HANDOFF.md — 重写一键启动脚本

## 遗留问题

| # | 问题 | 状态 | 建议 |
|---|------|------|------|
| 1 | 沙箱无法完整测试 start.sh | 脚本已在沙箱中验证路径/逻辑/语法，但 `pg_ctl start` 被沙箱权限拦截 | 用户在终端直接运行 `./start.sh` 即可验证 |

## 使用方式

```bash
cd /Users/openclaw/Documents/trae_projects/CBR系统/heritage-cbr

# 启动全部服务（重启机器后执行）
./start.sh

# 查看状态
./start.sh status

# 停止服务
./start.sh stop

# 重新启动
./start.sh restart
```

## 下一位 Agent 启动提示词

```
你接手 heritage-cbr 项目。一键启动脚本 start.sh 已重写完成。

当前运行状态：
- PostgreSQL 18 运行在 localhost:5432，数据库 heritage_cbr，用户 cbr
- API 运行在 http://localhost:8011
- Web UI 运行在 http://localhost:8504

启动脚本位置：
/Users/openclaw/Documents/trae_projects/CBR系统/heritage-cbr/start.sh
支持子命令：start（默认）、stop、restart、status
日志位置：/tmp/heritage-cbr-api.log、/tmp/heritage-cbr-web.log

关键路径（Homebrew 安装）：
- PostgreSQL 数据目录：/Users/openclaw/.homebrew/var/postgresql@18
- pg_ctl：/Users/openclaw/.homebrew/bin/pg_ctl
- python3/pip3：/Users/openclaw/.homebrew/bin/

如果脚本中 PostgreSQL 路径与你的环境不一致，修改 start.sh 顶部的 HOMEBREW_PREFIX 变量即可。
```

## 后续建议

| 优先级 | 建议 |
|--------|------|
| P2 | 将 start.sh 注册为 macOS launchd 服务，实现开机自启动 |
| P3 | 添加健康检查 Web 端点，供 status 命令做 HTTP 级验证而非仅检查端口 |