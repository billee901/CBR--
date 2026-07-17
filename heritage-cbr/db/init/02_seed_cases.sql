-- 种子案例数据（无 PostGIS 版本，用 JSONB 存 GeoJSON）
INSERT INTO cases (case_id, case_name, heritage_type, protection_level,
                   main_challenges, core_strategies, case_json,
                   center_lon, center_lat, protection_boundary, buffer_zone_m)
VALUES
('BJ_798_2022', '北京798艺术区活化项目', '工业遗产', '国家级',
 '["功能衰退","商业化风险"]'::jsonb,
 '["微更新","文创植入","数字地租"]'::jsonb,
 '{"area_m2": 60000, "community_return_ratio": 0.18, "data_vitality": 0.72, "completion_year": 2022}'::jsonb,
 116.4956, 39.9847,
 '{"type":"Polygon","coordinates":[[[116.49,39.98],[116.50,39.98],[116.50,39.99],[116.49,39.99],[116.49,39.98]]]}'::jsonb,
 200),

('FZ_3F7X_2019', '福州三坊七巷保护项目', '历史街区', '国家级',
 '["建筑老化","居民外迁","商业化风险"]'::jsonb,
 '["微更新","社区参与","功能植入"]'::jsonb,
 '{"area_m2": 40000, "community_return_ratio": 0.15, "data_vitality": 0.55, "completion_year": 2019}'::jsonb,
 119.2965, 26.0795,
 '{"type":"Polygon","coordinates":[[[119.29,26.07],[119.30,26.07],[119.30,26.08],[119.29,26.08],[119.29,26.07]]]}'::jsonb,
 150),

('CD_KUANZHAI_2020', '成都宽窄巷子更新项目', '历史街区', '省级',
 '["建筑老化","商业化风险","资金不足"]'::jsonb,
 '["微更新","文旅融合","数字地租"]'::jsonb,
 '{"area_m2": 30000, "community_return_ratio": 0.12, "data_vitality": 0.50, "completion_year": 2020}'::jsonb,
 104.0594, 30.6697,
 '{"type":"Polygon","coordinates":[[[104.05,30.66],[104.06,30.66],[104.06,30.67],[104.05,30.67],[104.05,30.66]]]}'::jsonb,
 100),

('SH_XINTIANDI_2018', '上海新天地更新项目', '历史街区', '省级',
 '["建筑老化","商业化风险"]'::jsonb,
 '["微更新","文旅融合","数字地租"]'::jsonb,
 '{"area_m2": 30000, "community_return_ratio": 0.20, "data_vitality": 0.60, "completion_year": 2018}'::jsonb,
 121.4737, 31.2304,
 '{"type":"Polygon","coordinates":[[[121.47,31.22],[121.48,31.22],[121.48,31.23],[121.47,31.23],[121.47,31.22]]]}'::jsonb,
 120),

('HZ_XIXI_2021', '杭州西溪湿地周边保护项目', '历史街区', '省级',
 '["建筑老化","功能衰退","资金不足"]'::jsonb,
 '["微更新","生态修复","社区参与"]'::jsonb,
 '{"area_m2": 50000, "community_return_ratio": 0.10, "data_vitality": 0.45, "completion_year": 2021}'::jsonb,
 120.0861, 30.2741,
 '{"type":"Polygon","coordinates":[[[120.08,30.27],[120.09,30.27],[120.09,30.28],[120.08,30.28],[120.08,30.27]]]}'::jsonb,
 250)
ON CONFLICT (case_id) DO NOTHING;
