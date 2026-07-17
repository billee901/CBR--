-- 第二层补强：cases 表新增 4 个质量字段（用于 freshness 三因子全生效）
-- 字段名与 core.adaptation_mapper / strategy.case_freshness 保持一致
-- 默认值保证向后兼容：老案例默认未验证、未被采用

ALTER TABLE cases
    ADD COLUMN IF NOT EXISTS retrieval_count  INT             NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS adoption_rate    NUMERIC(3, 2)   NOT NULL DEFAULT 0.00
        CHECK (adoption_rate >= 0 AND adoption_rate <= 1),
    ADD COLUMN IF NOT EXISTS verified         BOOLEAN         NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS quality_score    NUMERIC(3, 1)   NOT NULL DEFAULT 3.0
        CHECK (quality_score >= 1.0 AND quality_score <= 5.0);

-- 注释
COMMENT ON COLUMN cases.retrieval_count IS '该案例被 /retrieve 检索到的累计次数（由审计端点自增）';
COMMENT ON COLUMN cases.adoption_rate   IS '该案例被采纳/复用的比例（0.0-1.0）';
COMMENT ON COLUMN cases.verified        IS '该案例已经过专家审核（True 后 freshness 启用 quality_score 提升）';
COMMENT ON COLUMN cases.quality_score   IS '质量评分 1-5（仅 verified=True 时生效）';

-- 部分索引：已审核案例的质量评分查询
CREATE INDEX IF NOT EXISTS idx_cases_verified_quality
    ON cases (quality_score DESC)
    WHERE verified = TRUE;
