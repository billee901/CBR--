-- Tier 2 #2：子条目级检索
-- 解决"案例级别粒度过粗"问题：用户常问"哪条具体建议适用于我"，而不是"哪个案例最像"
--
-- 设计：
--   case_sub_items       — 子条目主表（review_item / lesson_learned / strategy_hint）
--   每个子条目归属于一个 case，可独立被检索 / 引用 / 审计
--   similarity_tags      — JSONB 标签数组，用于轻量级语义匹配（无 embedding 依赖）

CREATE TABLE IF NOT EXISTS case_sub_items (
    sub_item_id          TEXT PRIMARY KEY,
    case_id              TEXT NOT NULL REFERENCES cases(case_id) ON DELETE CASCADE,
    item_type            TEXT NOT NULL CHECK (item_type IN ('review_item', 'lesson_learned', 'strategy_hint', 'constraint', 'suggestion')),
    item_name            TEXT NOT NULL,
    content              TEXT NOT NULL,
    params               JSONB NOT NULL DEFAULT '{}'::jsonb,
    similarity_tags      JSONB NOT NULL DEFAULT '[]'::jsonb,
    -- 同一 case 内的顺序号（display 用）
    order_index          INT NOT NULL DEFAULT 0,
    -- 是否对最终用户可见
    is_active            BOOLEAN NOT NULL DEFAULT TRUE,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at           TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 常用查询索引
CREATE INDEX IF NOT EXISTS idx_sub_items_case_id
    ON case_sub_items (case_id) WHERE is_active = TRUE;
CREATE INDEX IF NOT EXISTS idx_sub_items_item_type
    ON case_sub_items (item_type) WHERE is_active = TRUE;
CREATE INDEX IF NOT EXISTS idx_sub_items_active
    ON case_sub_items (is_active);

-- 更新时间触发器复用 cases 的 update_updated_at 函数
DROP TRIGGER IF EXISTS case_sub_items_updated_at ON case_sub_items;
CREATE TRIGGER case_sub_items_updated_at
    BEFORE UPDATE ON case_sub_items
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at();

-- ─────────────────────────────────────────────
-- 种子数据：为 5 个种子案例各添加 2-4 条子条目
-- 涵盖 review_item / lesson_learned / strategy_hint / constraint 四种类型
-- ─────────────────────────────────────────────

INSERT INTO case_sub_items (sub_item_id, case_id, item_type, item_name, content, params, similarity_tags, order_index) VALUES
-- BJ_798_2022 北京798
('BJ798-RI-01', 'BJ_798_2022', 'review_item', '厂房结构加固审批', '原始工业厂房混凝土框架需做结构鉴定，荷载不满足现行规范时需加固或减载', '{"load_capacity_kpa": 5.0, "current_code": "GB 50009-2012"}'::jsonb, '["结构加固","荷载","工业建筑"]'::jsonb, 1),
('BJ798-LL-01', 'BJ_798_2022', 'lesson_learned', '文创租户筛选机制', '艺术机构入驻后租金支付能力弱，需设置 6 个月孵化期 + 阶梯租金', '{"incubation_months": 6, "rent_step": "30%/60%/100%"}'::jsonb, '["文创","租金","孵化"]'::jsonb, 2),
('BJ798-SH-01', 'BJ_798_2022', 'strategy_hint', '公共空间占比下限', '改造后公共空间（走廊、展厅、休闲区）占比不应低于 25%', '{"min_public_ratio": 0.25}'::jsonb, '["公共空间","活化","微更新"]'::jsonb, 3),

-- FZ_3F7X_2019 福州三坊七巷
('FZ3F7-RI-01', 'FZ_3F7X_2019', 'review_item', '木结构防火改造', '历史街区木结构需做阻燃处理 + 自动喷淋，关键节点（梁柱接头）必须现场打样', '{"fire_rating_hours": 2.0, "sprinkler_required": true}'::jsonb, '["木结构","防火","历史街区"]'::jsonb, 1),
('FZ3F7-RI-02', 'FZ_3F7X_2019', 'review_item', '居民外迁补偿标准', '原住民外迁补偿需按"同区域同档次商品房评估价 × 1.3"执行', '{"compensation_multiplier": 1.3, "benchmark": "周边商品房均价"}'::jsonb, '["居民","外迁","补偿"]'::jsonb, 2),
('FZ3F7-CT-01', 'FZ_3F7X_2019', 'constraint', '街区天际线保护', '新建/改建建筑檐口高度不得超过 9m（街区原始平均高度 6.5m + 1.5 倍允许上浮）', '{"max_eave_height_m": 9.0, "reference_height_m": 6.5}'::jsonb, '["天际线","高度","历史风貌"]'::jsonb, 3),
('FZ3F7-LL-01', 'FZ_3F7X_2019', 'lesson_learned', '社区参与工作坊机制', '改造方案须经 3 轮居民工作坊确认，每轮至少覆盖 30% 常住户', '{"workshop_rounds": 3, "min_coverage": 0.3}'::jsonb, '["社区参与","工作坊","共治"]'::jsonb, 4),

-- CD_KUANZHAI_2020 成都宽窄巷子
('CDKZ-RI-01', 'CD_KUANZHAI_2020', 'review_item', '川西民居灰瓦替换审批', '灰瓦替换需使用同批次烧制瓦片，单片色差 ΔE<3', '{"color_tolerance_de": 3.0, "material": "青灰瓦"}'::jsonb, '["民居","材料","风貌"]'::jsonb, 1),
('CDKZ-SH-01', 'CD_KUANZHAI_2020', 'strategy_hint', '夜间经济准入清单', '酒吧/夜间餐饮需距居民楼 ≥30m，营业时间不超过 23:00', '{"min_distance_to_residential_m": 30, "close_hour": 23}'::jsonb, '["夜间经济","噪音","准入"]'::jsonb, 2),
('CDKZ-LL-01', 'CD_KUANZHAI_2020', 'lesson_learned', '原住民回迁率低于预期', '改造后回迁率仅 12%（目标 25%），主因租金跳涨，建议回迁户租金锁定 5 年', '{"actual_return_rate": 0.12, "target_return_rate": 0.25, "lock_years": 5}'::jsonb, '["原住民","回迁","租金锁定"]'::jsonb, 3),

-- SH_XINTIANDI_2018 上海新天地
('SHXT-RI-01', 'SH_XINTIANDI_2018', 'review_item', '石库门里弄结构托换', '石库门砖木结构整体托换需分 4 个阶段，每阶段沉降观测 ≥30 天', '{"phases": 4, "settlement_obs_days": 30}'::jsonb, '["石库门","托换","沉降"]'::jsonb, 1),
('SHXT-CT-01', 'SH_XINTIANDI_2018', 'constraint', '地块容积率上限', '保留地块容积率 ≤ 1.0（原始 0.8，+0.2 奖励）', '{"max_far": 1.0, "original_far": 0.8}'::jsonb, '["容积率","地块","石库门"]'::jsonb, 2),
('SHXT-SH-01', 'SH_XINTIANDI_2018', 'strategy_hint', '商业去化策略', '餐饮占比控制在 40% 以内，引入 2-3 家"文化地标"主力店', '{"max_food_ratio": 0.4, "anchor_stores": 3}'::jsonb, '["商业","去化","地标"]'::jsonb, 3),

-- HZ_XIXI_2021 杭州西溪湿地
('HZXX-CT-01', 'HZ_XIXI_2021', 'constraint', '湿地缓冲区退让', '所有新建建筑距湿地核心区边界 ≥200m，距缓冲区边界 ≥50m', '{"core_buffer_m": 200, "outer_buffer_m": 50}'::jsonb, '["湿地","退让","缓冲"]'::jsonb, 1),
('HZXX-LL-01', 'HZ_XIXI_2021', 'lesson_learned', '生态修复周期偏长', '水体生态修复实际耗时 18 个月（计划 12 个月），需预留 50% 工期缓冲', '{"planned_months": 12, "actual_months": 18, "buffer_ratio": 0.5}'::jsonb, '["生态修复","工期","缓冲"]'::jsonb, 2),
('HZXX-RI-01', 'HZ_XIXI_2021', 'review_item', '水文影响评价审批', '改造前需做水文影响评价，重点论证对西溪湿地水量、水质、水生生物的影响', '{"eval_scope": ["水量","水质","水生生物"]}'::jsonb, '["水文","评价","湿地"]'::jsonb, 3)
ON CONFLICT (sub_item_id) DO NOTHING;
