-- Tier 2 #3：人工采纳追踪
-- 解决"adoption_rate 是人工写死的"问题：用户对检索结果的实际采纳/拒绝行为是 adoption_rate 的真实信号源
--
-- 设计：
--   adoption_events      — 采纳事件表（每次用户对某 case 的具体动作）
--   action 取值：
--     ADOPT     — 用户明确表示"采用此案例的建议"
--     REJECT    — 用户明确表示"此案例不适用"
--     VIEW      — 用户查看了案例详情（弱信号）
--     ADAPT     — 用户基于此案例做了改编（强正向信号，比 ADOPT 更专业）
--   source 区分来源：web / qgis / api / 移动端
--
--   通过触发器自动更新 cases.adoption_rate（指数加权移动平均 EWMA）：
--     new_rate = α × event_value + (1 - α) × old_rate
--     event_value: ADOPT/ADAPT = 1.0, VIEW = old_rate（不更新）, REJECT = 0.0
--     α = 0.15（更新权重，保留历史趋势）
--
--   不直接修改 retrieval_count（已由 /retrieve 端点累加）

CREATE TABLE IF NOT EXISTS adoption_events (
    event_id         TEXT PRIMARY KEY,
    case_id          TEXT NOT NULL REFERENCES cases(case_id) ON DELETE CASCADE,
    user_id          TEXT NOT NULL DEFAULT 'anonymous',
    action           TEXT NOT NULL CHECK (action IN ('ADOPT', 'REJECT', 'VIEW', 'ADAPT')),
    source           TEXT NOT NULL DEFAULT 'web' CHECK (source IN ('web', 'qgis', 'api', 'mobile', 'other')),
    session_id       TEXT,
    context_query    JSONB,                       -- 调用时的查询参数快照
    result_rank      INT,                          -- 该 case 在返回列表中的排名（1-based）
    result_score     NUMERIC(5, 4),                -- 该 case 的相似度分
    note             TEXT,                         -- 用户备注（可选）
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 常用查询索引
CREATE INDEX IF NOT EXISTS idx_adoption_case_id
    ON adoption_events (case_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_adoption_user
    ON adoption_events (user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_adoption_action
    ON adoption_events (action, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_adoption_recent
    ON adoption_events (created_at DESC);

-- ─────────────────────────────────────────────
-- 触发器：插入 ADOPT/REJECT/ADAPT 事件后，自动更新 cases.adoption_rate（EWMA）
-- ─────────────────────────────────────────────

CREATE OR REPLACE FUNCTION update_case_adoption_rate()
RETURNS TRIGGER AS $$
DECLARE
    event_value  NUMERIC(3, 2);
    old_rate     NUMERIC(3, 2);
    alpha        CONSTANT NUMERIC(3, 2) := 0.15;
    new_rate     NUMERIC(3, 2);
BEGIN
    -- VIEW 不更新 adoption_rate（弱信号，不污染均值）
    IF NEW.action = 'VIEW' THEN
        RETURN NEW;
    END IF;

    -- 事件值映射
    IF NEW.action IN ('ADOPT', 'ADAPT') THEN
        event_value := 1.00;
    ELSIF NEW.action = 'REJECT' THEN
        event_value := 0.00;
    ELSE
        RETURN NEW;
    END IF;

    -- 读取当前 rate
    SELECT adoption_rate INTO old_rate FROM cases WHERE case_id = NEW.case_id;
    IF NOT FOUND THEN
        RETURN NEW;
    END IF;

    -- EWMA: new = α × event + (1 - α) × old
    new_rate := alpha * event_value + (1 - alpha) * old_rate;

    -- 边界裁剪
    new_rate := GREATEST(0.0, LEAST(1.0, new_rate));

    UPDATE cases SET adoption_rate = new_rate WHERE case_id = NEW.case_id;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS adoption_events_update_rate ON adoption_events;
CREATE TRIGGER adoption_events_update_rate
    AFTER INSERT ON adoption_events
    FOR EACH ROW
    EXECUTE FUNCTION update_case_adoption_rate();
