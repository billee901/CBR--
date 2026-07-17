-- 种子案例的质量字段（retrieval_count / adoption_rate / verified / quality_score）
-- 5 个案例设置不同值，演示 freshness 三因子的差异：
--   国家级 + 多年验证 + 高质量 = 高 boost
--   省级 + 少被检索 + 低质量 = 低 weight
--   工业遗产 + 高采用率 = adoption_factor 高

UPDATE cases SET
    retrieval_count = 25, adoption_rate = 0.62, verified = TRUE,  quality_score = 4.5
WHERE case_id = 'BJ_798_2022';

UPDATE cases SET
    retrieval_count = 42, adoption_rate = 0.78, verified = TRUE,  quality_score = 4.8
WHERE case_id = 'FZ_3F7X_2019';

UPDATE cases SET
    retrieval_count = 18, adoption_rate = 0.45, verified = TRUE,  quality_score = 4.0
WHERE case_id = 'CD_KUANZHAI_2020';

UPDATE cases SET
    retrieval_count = 55, adoption_rate = 0.85, verified = TRUE,  quality_score = 4.2
WHERE case_id = 'SH_XINTIANDI_2018';

UPDATE cases SET
    retrieval_count = 8,  adoption_rate = 0.25, verified = FALSE, quality_score = 3.2
WHERE case_id = 'HZ_XIXI_2021';
