-- 第二层/第四层补强：审计日志表（Tier 2 - audit_logger）
-- 链式哈希 + append-only 设计，防止事后篡改
-- 表中 entry_hash = SHA256(上一行 entry_hash + 本行关键字段)

CREATE TABLE IF NOT EXISTS audit_logs (
    id              BIGSERIAL PRIMARY KEY,
    event_id        TEXT UNIQUE NOT NULL,
    timestamp       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    event_type      TEXT NOT NULL,                -- 枚举: cbr_retrieve / cbr_adopt / cbr_reject / cbr_adapt / cbr_revise / cold_start_check / admin_change / system_event
    user_id         TEXT NOT NULL DEFAULT 'anonymous',
    user_role       TEXT NOT NULL DEFAULT 'guest', -- 枚举: guest / planner / reviewer / admin
    ip_address      TEXT,
    session_id      TEXT,
    target_type     TEXT,                         -- case / weights / config / system
    target_id       TEXT,                         -- 案例 ID 等
    action_detail   JSONB,                        -- 检索参数、改编结果等
    before_state    JSONB,                        -- 权重修改前
    after_state     JSONB,                        -- 权重修改后
    result          TEXT NOT NULL DEFAULT 'success',  -- success / failure / warning
    error_message   TEXT,
    entry_hash      TEXT NOT NULL                 -- SHA-256 链式哈希
);

-- 时间倒序索引（最新事件优先）
CREATE INDEX IF NOT EXISTS idx_audit_logs_timestamp
    ON audit_logs (timestamp DESC);

-- 按事件类型查询
CREATE INDEX IF NOT EXISTS idx_audit_logs_event_type
    ON audit_logs (event_type, timestamp DESC);

-- 按目标对象查询（如某案例的访问历史）
CREATE INDEX IF NOT EXISTS idx_audit_logs_target
    ON audit_logs (target_type, target_id, timestamp DESC)
    WHERE target_id IS NOT NULL;

-- 按用户查询
CREATE INDEX IF NOT EXISTS idx_audit_logs_user
    ON audit_logs (user_id, timestamp DESC)
    WHERE user_id <> 'anonymous';

-- 注释
COMMENT ON TABLE  audit_logs IS 'CBR 平台审计日志（链式哈希防篡改）';
COMMENT ON COLUMN audit_logs.entry_hash IS 'SHA-256(上一行 entry_hash + 本行核心字段)';
COMMENT ON COLUMN audit_logs.user_role IS '权限角色: guest / planner / reviewer / admin';
