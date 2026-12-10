# 请求字段和参照关系

- `consignment-depot` 读取 branch, street_km, gate_cm，关联 无外部记录。示例请求 `{"ref": "depot-river", "branch": "石湾仓", "street_km": 12, "gate_cm": 210}`。
- `consign-agreement` 读取 client, minimum_price, sale_allowed，关联 depots。示例请求 `{"ref": "permit-oak", "client": "石桥旧屋", "minimum_price": 120, "sale_allowed": true, "depots": "depot-river"}`。
- `furniture-lot` 读取 category, material, length_cm, depth_cm, ask，关联 agreements。示例请求 `{"ref": "oak-desk", "category": "desk", "material": "oak", "length_cm": 116, "depth_cm": 58, "ask": 150, "agreements": "permit-oak"}`。
- `pickup-slot` 读取 weekday, opening, finish, slots，关联 depots。示例请求 `{"ref": "r-thurs", "weekday": 4, "opening": 600, "finish": 840, "slots": 2, "depots": "depot-river"}`。
- `lift-check` 读取 team, safe_cm, max_weight_kg，关联 lots, calendar_slots。示例请求 `{"ref": "lift-oak", "team": "石湾两人组", "safe_cm": 95, "max_weight_kg": 80, "lots": "oak-desk", "calendar_slots": "r-thurs"}`。

## 榆木询价场景（迁移 `060_inquiry.sql`，模块 `domain/inquiry.py`）

- `inquiry-item`（别名 `register-inquiry-item`、`add-inquiry-item`、`register-pickup-item`、中文 `登记货号`）读取 ref(货号), material(榆木/松木/elm/pine), category(默认 desk，接受「桌」), depot_ref/depot, depot_name, distance_km(亦接受 km/street_km), ask(亦接受 price/叫价), day 与/或 weekday(4/周四/thu)。示例 `{"ref": "elm-near-0450", "material": "榆木", "category": "desk", "depot_ref": "depot-near", "depot_name": "近仓", "distance_km": 4, "ask": 450, "day": "2026-12-10", "weekday": 4}`。
- `create-inquiry-sheet`（别名 `inquiry-sheet`、`create-inquiry`、中文 `创建询价单`）读取 buyer, query(或 material), category, day(默认当天), rank_by(distance/price/balanced)；返回 `ref`、`first_item_ref/first_ask`、`first`（第一次货号/叫价快照）与 `current`（实时推荐）。同买家同意图重试返回同一单。
- `recommend-inquiry`（别名 `inquiry-recommend`、`cross-warehouse-recommend`、`recommend-pickup`、中文 `取货推荐`）读取 query/material 或 sheet_ref，以及 day/category/rank_by；返回 `status`(available/out_of_stock/empty)、`recommended`、`item_ref`/`货号`、`ask`/`叫价`、`items`、`stopped_refs`、`catalog_total`。
- `record-sale-stop`（别名 `stop-item`、`record-item-stop`、中文 `登记停售记录`）读取 item/item_ref/lot/ref（货号）或 sheet_ref，reason, stop_ref；重复送达幂等。`withdraw-pickup-item` 仅 admin。
- `inspect-inquiry-sheet`（别名 `get-inquiry-sheet`、中文 `凭单查询`）按询价单号返回不可变 `first` 快照与实时 `current`；`list-inquiry-sheets`、`inspect-inquiry-item`、`list-inquiry-items`、`history-inquiry-sheet` 为对应读/历史入口。详见 [榆木询价场景](inquiry-scenario.md)。
