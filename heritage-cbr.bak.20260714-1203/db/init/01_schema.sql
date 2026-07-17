-- 第一层：数据层 DDL（轻量 MVP 版，无 PostGIS / pgvector）
-- 用 JSONB 存储几何数据（GeoJSON 格式），空间运算在 Python 层用 Shapely/geopy 完成

-- 案例主表
CREATE TABLE IF NOT EXISTS cases (
    case_id              TEXT PRIMARY KEY,
    case_name            TEXT NOT NULL,
    heritage_type        TEXT NOT NULL,
    protection_level     TEXT NOT NULL,
    main_challenges      JSONB NOT NULL DEFAULT '[]',
    core_strategies      JSONB NOT NULL DEFAULT '[]',
    case_json            JSONB NOT NULL,
    -- GIS 字段（JSONB 存储 GeoJSON 格式）
    center_lon           DOUBLE PRECISION NOT NULL,
    center_lat           DOUBLE PRECISION NOT NULL,
    protection_boundary  JSONB,
    buffer_zone_m        INTEGER DEFAULT 200,
    -- 元数据
    is_active            BOOLEAN DEFAULT TRUE,
    created_at           TIMESTAMPTZ DEFAULT NOW(),
    updated_at           TIMESTAMPTZ DEFAULT NOW()
);

-- 属性索引
CREATE INDEX IF NOT EXISTS idx_cases_heritage_type
    ON cases (heritage_type);
CREATE INDEX IF NOT EXISTS idx_cases_protection_level
    ON cases (protection_level);
CREATE INDEX IF NOT EXISTS idx_cases_active
    ON cases (is_active) WHERE is_active = TRUE;

-- 更新时间触发器
CREATE OR REPLACE FUNCTION update_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER cases_updated_at
    BEFORE UPDATE ON cases
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at();
