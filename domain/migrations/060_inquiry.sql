-- 跨仓取货推荐 · 询价单场景（榆木桌 / 松木桌）。
--
-- 推荐热路径只读本表：一张在售货号（家具）挂在一个交接仓上，记录距买家的
-- 公里数、叫价与「周四能装车」的取货日/星期约束；停售记录晚到时把货号置为
-- stopped。询价单只圈定一件货（材质 + 品类 + 取货日），并把第一次首推的
-- 货号与叫价快照在单上，重试同一询价不新增单。

CREATE TABLE inquiry_items (
    ref TEXT PRIMARY KEY CHECK(length(ref) BETWEEN 1 AND 80),          -- 货号
    revision INTEGER NOT NULL DEFAULT 1 CHECK(revision >= 1),
    category TEXT NOT NULL DEFAULT 'desk' CHECK(length(category) BETWEEN 1 AND 40),
    category_name TEXT NOT NULL DEFAULT '桌' CHECK(length(category_name) BETWEEN 1 AND 20),
    material TEXT NOT NULL CHECK(length(material) BETWEEN 1 AND 40),  -- 榆木 / 松木
    material_key TEXT NOT NULL CHECK(length(material_key) BETWEEN 1 AND 40),
    label TEXT NOT NULL CHECK(length(label) BETWEEN 1 AND 120),       -- 榆木桌
    depot_ref TEXT NOT NULL CHECK(length(depot_ref) BETWEEN 1 AND 80),
    depot_name TEXT NOT NULL CHECK(length(depot_name) BETWEEN 1 AND 80),
    distance_km INTEGER NOT NULL CHECK(distance_km BETWEEN 0 AND 100000), -- 距买家公里
    ask INTEGER NOT NULL CHECK(ask BETWEEN 1 AND 1000000),           -- 叫价（元）
    pickup_day TEXT CHECK(pickup_day IS NULL OR length(pickup_day)=10),   -- 固定可提日
    pickup_weekday INTEGER CHECK(pickup_weekday IS NULL OR pickup_weekday BETWEEN 1 AND 7), -- 周四=4
    status TEXT NOT NULL DEFAULT 'on_sale' CHECK(status IN ('on_sale','stopped')),
    stop_ref TEXT,
    stop_reason TEXT,
    stopped_at TEXT,
    source TEXT NOT NULL DEFAULT 'operator' CHECK(length(source) BETWEEN 1 AND 80),
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX inquiry_items_material_status ON inquiry_items(material_key, status);
CREATE INDEX inquiry_items_material ON inquiry_items(material_key);
CREATE INDEX inquiry_items_depot ON inquiry_items(depot_ref);
CREATE INDEX inquiry_items_weekday ON inquiry_items(pickup_weekday);
CREATE INDEX inquiry_items_day ON inquiry_items(pickup_day);

-- 晚到的停售记录：按记录引用留痕，同一条记录重复送达不重复落账。
CREATE TABLE inquiry_stop_records (
    ref TEXT PRIMARY KEY CHECK(length(ref) BETWEEN 1 AND 80),
    item_ref TEXT NOT NULL REFERENCES inquiry_items(ref),
    reason TEXT NOT NULL CHECK(length(reason) BETWEEN 1 AND 200),
    source TEXT NOT NULL DEFAULT 'operator' CHECK(length(source) BETWEEN 1 AND 80),
    arrived_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX inquiry_stop_records_item ON inquiry_stop_records(item_ref);

-- 询价单：买家只问一件货。natural_key 保证同一买家/同一意图/同一取货日的重试
-- 落到同一张单；first_* 是第一次收到的首推货号与叫价快照，永不被后续推荐覆盖。
CREATE TABLE inquiry_sheets (
    ref TEXT PRIMARY KEY CHECK(length(ref) BETWEEN 1 AND 80),         -- 询价单号
    natural_key TEXT NOT NULL UNIQUE CHECK(length(natural_key) BETWEEN 1 AND 120),
    buyer TEXT NOT NULL DEFAULT '' CHECK(length(buyer) BETWEEN 0 AND 80),
    query TEXT NOT NULL CHECK(length(query) BETWEEN 1 AND 200),
    material_key TEXT NOT NULL CHECK(length(material_key) BETWEEN 1 AND 40),
    category TEXT CHECK(category IS NULL OR length(category) BETWEEN 1 AND 40),
    day TEXT NOT NULL CHECK(length(day)=10),
    weekday INTEGER NOT NULL CHECK(weekday BETWEEN 1 AND 7),
    rank_by TEXT NOT NULL DEFAULT 'distance' CHECK(rank_by IN ('distance','price','balanced')),
    first_item_ref TEXT,
    first_ask INTEGER CHECK(first_ask IS NULL OR first_ask BETWEEN 1 AND 1000000),
    first_distance_km INTEGER CHECK(first_distance_km IS NULL OR first_distance_km BETWEEN 0 AND 100000),
    first_depot_ref TEXT,
    first_depot_name TEXT,
    first_label TEXT,
    first_reason_code TEXT,
    first_snapshot TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX inquiry_sheets_buyer ON inquiry_sheets(buyer);
CREATE INDEX inquiry_sheets_material_day ON inquiry_sheets(material_key, day);
