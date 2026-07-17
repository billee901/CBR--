-- 第三层补强 #2：cases 表新增 composite_quality_score 列
-- 存放 §13.3 quality_score 的 0-1 综合分（与原有 1-5 quality_score 列互不干扰：
-- 原 quality_score 供 strategy.case_freshness 的 quality_boost 使用）。
-- 该列可由 /quality/score 计算后写入，或由 /quality/recompute-all 批量回填；
-- /retrieve 在 ENABLE_QUALITY_DOWNWEIGHT=True 时据此施加 §13.3.4 的检索降权。

ALTER TABLE cases
    ADD COLUMN IF NOT EXISTS composite_quality_score NUMERIC(4, 3)
        CHECK (composite_quality_score IS NULL
               OR (composite_quality_score >= 0.0 AND composite_quality_score <= 1.0));

COMMENT ON COLUMN cases.composite_quality_score IS
    '§13.3 综合质量评分 0-1（数据完整性/评审/效果/时效加权）；NULL 表示尚未评估';
