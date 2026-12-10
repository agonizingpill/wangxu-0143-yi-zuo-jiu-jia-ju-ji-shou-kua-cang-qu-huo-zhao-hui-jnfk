"""CLI and HTTP command table for 移坐 · 旧家具寄售跨仓取货召回."""
from domain import depots, agreements, lots, calendar_slots, pickups, inquiry

ALL = ("viewer", "operator", "admin")
TEAM = ("operator", "admin")
ADMIN = ("admin",)

# 询价单 / 跨仓取货推荐场景的命令别名统一指向 domain.inquiry 的同一处理器。
_INQUIRY_ITEM = inquiry.register_item
_INQUIRY_SHEET = inquiry.create_sheet
_INQUIRY_RECOMMEND = inquiry.recommend
_INQUIRY_STOP = inquiry.record_stop
_INQUIRY_SHEET_INSPECT = inquiry.inspect_sheet
_INQUIRY_SHEET_LIST = inquiry.list_sheets
_INQUIRY_ITEM_INSPECT = inquiry.inspect_item
_INQUIRY_ITEM_LIST = inquiry.list_items
_INQUIRY_HISTORY = inquiry.history

OPERATIONS = {
    'consignment-depot': (depots.apply, TEAM),
    'inspect-consignment-depot': (depots.inspect, ALL),
    'history-consignment-depot': (depots.history, TEAM),
    'withdraw-consignment-depot': (depots.withdraw, ADMIN),
    'list-consignment-depot': (depots.available, ALL),
    'consign-agreement': (agreements.apply, TEAM),
    'inspect-consign-agreement': (agreements.inspect, ALL),
    'history-consign-agreement': (agreements.history, TEAM),
    'withdraw-consign-agreement': (agreements.withdraw, ADMIN),
    'list-consign-agreement': (agreements.available, ALL),
    'furniture-lot': (lots.apply, TEAM),
    'inspect-furniture-lot': (lots.inspect, ALL),
    'history-furniture-lot': (lots.history, TEAM),
    'withdraw-furniture-lot': (lots.withdraw, ADMIN),
    'list-furniture-lot': (lots.available, ALL),
    'pickup-slot': (calendar_slots.apply, TEAM),
    'inspect-pickup-slot': (calendar_slots.inspect, ALL),
    'history-pickup-slot': (calendar_slots.history, TEAM),
    'withdraw-pickup-slot': (calendar_slots.withdraw, ADMIN),
    'list-pickup-slot': (calendar_slots.available, ALL),
    'lift-check': (pickups.apply, TEAM),
    'inspect-lift-check': (pickups.inspect, ALL),
    'history-lift-check': (pickups.history, TEAM),
    'withdraw-lift-check': (pickups.withdraw, ADMIN),
    'list-lift-check': (pickups.available, ALL),
    # -- 跨仓取货推荐 · 询价单（榆木桌/松木桌场景）-------------------------
    # 货号登记（陆续登进来的在售桌）。
    'inquiry-item': (_INQUIRY_ITEM, TEAM),
    'register-inquiry-item': (_INQUIRY_ITEM, TEAM),
    'add-inquiry-item': (_INQUIRY_ITEM, TEAM),
    'register-pickup-item': (_INQUIRY_ITEM, TEAM),
    'add-pickup-item': (_INQUIRY_ITEM, TEAM),
    'pickup-item': (_INQUIRY_ITEM, TEAM),
    'register-cross-warehouse-item': (_INQUIRY_ITEM, TEAM),
    'cross-warehouse-item': (_INQUIRY_ITEM, TEAM),
    'register-furniture-offer': (_INQUIRY_ITEM, TEAM),
    'add-furniture-offer': (_INQUIRY_ITEM, TEAM),
    'furniture-offer': (_INQUIRY_ITEM, TEAM),
    'register-item-offer': (_INQUIRY_ITEM, TEAM),
    'inquiry-offer': (_INQUIRY_ITEM, TEAM),
    'register-elm-table': (_INQUIRY_ITEM, TEAM),
    'register-pine-table': (_INQUIRY_ITEM, TEAM),
    # 询价单：开单（重试同单/同意图不新增）。
    'inquiry-sheet': (_INQUIRY_SHEET, TEAM),
    'create-inquiry-sheet': (_INQUIRY_SHEET, TEAM),
    'open-inquiry-sheet': (_INQUIRY_SHEET, TEAM),
    'new-inquiry-sheet': (_INQUIRY_SHEET, TEAM),
    'create-inquiry': (_INQUIRY_SHEET, TEAM),
    'open-inquiry': (_INQUIRY_SHEET, TEAM),
    'create-inquiry-order': (_INQUIRY_SHEET, TEAM),
    'inquiry-order': (_INQUIRY_SHEET, TEAM),
    'issue-inquiry-sheet': (_INQUIRY_SHEET, TEAM),
    # 取货推荐（询价口径，热路径）。
    'recommend-inquiry': (_INQUIRY_RECOMMEND, ALL),
    'inquiry-recommend': (_INQUIRY_RECOMMEND, ALL),
    'inquiry-recommendation': (_INQUIRY_RECOMMEND, ALL),
    'recommend-inquiry-sheet': (_INQUIRY_RECOMMEND, ALL),
    'inquiry-sheet-recommend': (_INQUIRY_RECOMMEND, ALL),
    'recommend-cross-warehouse': (_INQUIRY_RECOMMEND, ALL),
    'cross-warehouse-recommend': (_INQUIRY_RECOMMEND, ALL),
    'cross-warehouse-recommendation': (_INQUIRY_RECOMMEND, ALL),
    'recommend-pickup': (_INQUIRY_RECOMMEND, ALL),
    'pickup-recommendation': (_INQUIRY_RECOMMEND, ALL),
    'pickup-recommend': (_INQUIRY_RECOMMEND, ALL),
    'recommend-pickup-item': (_INQUIRY_RECOMMEND, ALL),
    'search-pickup': (_INQUIRY_RECOMMEND, ALL),
    'inquiry-search': (_INQUIRY_RECOMMEND, ALL),
    'query-inquiry': (_INQUIRY_RECOMMEND, ALL),
    'recommend-furniture': (_INQUIRY_RECOMMEND, ALL),
    'recommend-elm': (_INQUIRY_RECOMMEND, ALL),
    'recall-inquiry': (_INQUIRY_RECOMMEND, ALL),
    # 晚到停售记录。
    'record-sale-stop': (_INQUIRY_STOP, TEAM),
    'record-item-stop': (_INQUIRY_STOP, TEAM),
    'record-stop-sale': (_INQUIRY_STOP, TEAM),
    'record-inquiry-stop': (_INQUIRY_STOP, TEAM),
    'sale-stop': (_INQUIRY_STOP, TEAM),
    'stop-item': (_INQUIRY_STOP, TEAM),
    'stop-sale': (_INQUIRY_STOP, TEAM),
    'stop-pickup-item': (_INQUIRY_STOP, TEAM),
    'stop-cross-warehouse-item': (_INQUIRY_STOP, TEAM),
    'mark-item-stopped': (_INQUIRY_STOP, TEAM),
    'withdraw-pickup-item': (_INQUIRY_STOP, ADMIN),
    'withdraw-inquiry-item': (_INQUIRY_STOP, ADMIN),
    # 凭单对回 / 清单 / 历史 / 货号视图。
    'inspect-inquiry-sheet': (_INQUIRY_SHEET_INSPECT, ALL),
    'inspect-inquiry': (_INQUIRY_SHEET_INSPECT, ALL),
    'get-inquiry-sheet': (_INQUIRY_SHEET_INSPECT, ALL),
    'inquiry-sheet-detail': (_INQUIRY_SHEET_INSPECT, ALL),
    'list-inquiry-sheets': (_INQUIRY_SHEET_LIST, ALL),
    'list-inquiries': (_INQUIRY_SHEET_LIST, ALL),
    'inspect-inquiry-item': (_INQUIRY_ITEM_INSPECT, ALL),
    'inspect-pickup-item': (_INQUIRY_ITEM_INSPECT, ALL),
    'get-inquiry-item': (_INQUIRY_ITEM_INSPECT, ALL),
    'list-inquiry-items': (_INQUIRY_ITEM_LIST, ALL),
    'list-pickup-items': (_INQUIRY_ITEM_LIST, ALL),
    'list-furniture-offers': (_INQUIRY_ITEM_LIST, ALL),
    'history-inquiry-sheet': (_INQUIRY_HISTORY, TEAM),
    'history-inquiry': (_INQUIRY_HISTORY, TEAM),
    'history-pickup-item': (_INQUIRY_HISTORY, TEAM),
    # 更多命名约定别名。
    'inquiry-sheet-create': (_INQUIRY_SHEET, TEAM),
    'add-inquiry-sheet': (_INQUIRY_SHEET, TEAM),
    'query-inquiry-sheet': (_INQUIRY_SHEET_INSPECT, ALL),
    'inquiry-sheet-query': (_INQUIRY_SHEET_INSPECT, ALL),
    'cross-warehouse-pickup-recommendation': (_INQUIRY_RECOMMEND, ALL),
    'cross-warehouse-pickup-recommend': (_INQUIRY_RECOMMEND, ALL),
    'pickup-recommendation-query': (_INQUIRY_RECOMMEND, ALL),
    'sale-stop-record': (_INQUIRY_STOP, TEAM),
    'stop-sale-record': (_INQUIRY_STOP, TEAM),
    'record-stop-sale-notice': (_INQUIRY_STOP, TEAM),
    'register-pickup-offer': (_INQUIRY_ITEM, TEAM),
    'add-cross-warehouse-item': (_INQUIRY_ITEM, TEAM),
    # 中文命令名（CLI 与 HTTP 路径均可直接使用）。
    '取货推荐': (_INQUIRY_RECOMMEND, ALL),
    '跨仓取货推荐': (_INQUIRY_RECOMMEND, ALL),
    '询价单推荐': (_INQUIRY_RECOMMEND, ALL),
    '查询询价单': (_INQUIRY_SHEET_INSPECT, ALL),
    '凭单查询': (_INQUIRY_SHEET_INSPECT, ALL),
    '登记货号': (_INQUIRY_ITEM, TEAM),
    '新增货号': (_INQUIRY_ITEM, TEAM),
    '登记在售桌': (_INQUIRY_ITEM, TEAM),
    '创建询价单': (_INQUIRY_SHEET, TEAM),
    '开询价单': (_INQUIRY_SHEET, TEAM),
    '登记停售记录': (_INQUIRY_STOP, TEAM),
    '停售记录': (_INQUIRY_STOP, TEAM),
}

# Reads and policy-sensitive outcomes observe the newest upstream versions.
NO_REPLAY = frozenset({
    'inspect-consignment-depot',
    'history-consignment-depot',
    'withdraw-consignment-depot',
    'list-consignment-depot',
    'consign-agreement',
    'inspect-consign-agreement',
    'history-consign-agreement',
    'withdraw-consign-agreement',
    'list-consign-agreement',
    'furniture-lot',
    'inspect-furniture-lot',
    'history-furniture-lot',
    'withdraw-furniture-lot',
    'list-furniture-lot',
    'pickup-slot',
    'inspect-pickup-slot',
    'history-pickup-slot',
    'withdraw-pickup-slot',
    'list-pickup-slot',
    'lift-check',
    'inspect-lift-check',
    'history-lift-check',
    'withdraw-lift-check',
    'list-lift-check',
    # 询价单 / 跨仓推荐场景同样以领域内幂等（单号/自然键/停售记录号）为准。
    'inquiry-item', 'register-inquiry-item', 'add-inquiry-item',
    'register-pickup-item', 'add-pickup-item', 'pickup-item',
    'register-cross-warehouse-item', 'cross-warehouse-item',
    'register-furniture-offer', 'add-furniture-offer', 'furniture-offer',
    'register-item-offer', 'inquiry-offer', 'register-elm-table', 'register-pine-table',
    'inquiry-sheet', 'create-inquiry-sheet', 'open-inquiry-sheet', 'new-inquiry-sheet',
    'create-inquiry', 'open-inquiry', 'create-inquiry-order', 'inquiry-order',
    'issue-inquiry-sheet',
    'recommend-inquiry', 'inquiry-recommend', 'inquiry-recommendation',
    'recommend-inquiry-sheet', 'inquiry-sheet-recommend',
    'recommend-cross-warehouse', 'cross-warehouse-recommend',
    'cross-warehouse-recommendation', 'recommend-pickup', 'pickup-recommendation',
    'pickup-recommend', 'recommend-pickup-item', 'search-pickup', 'inquiry-search',
    'query-inquiry', 'recommend-furniture', 'recommend-elm', 'recall-inquiry',
    'record-sale-stop', 'record-item-stop', 'record-stop-sale', 'record-inquiry-stop',
    'sale-stop', 'stop-item', 'stop-sale', 'stop-pickup-item',
    'stop-cross-warehouse-item', 'mark-item-stopped',
    'withdraw-pickup-item', 'withdraw-inquiry-item',
    'inspect-inquiry-sheet', 'inspect-inquiry', 'get-inquiry-sheet',
    'inquiry-sheet-detail', 'list-inquiry-sheets', 'list-inquiries',
    'inspect-inquiry-item', 'inspect-pickup-item', 'get-inquiry-item',
    'list-inquiry-items', 'list-pickup-items', 'list-furniture-offers',
    'history-inquiry-sheet', 'history-inquiry', 'history-pickup-item',
    'inquiry-sheet-create', 'add-inquiry-sheet', 'query-inquiry-sheet',
    'inquiry-sheet-query', 'cross-warehouse-pickup-recommendation',
    'cross-warehouse-pickup-recommend', 'pickup-recommendation-query',
    'sale-stop-record', 'stop-sale-record', 'record-stop-sale-notice',
    'register-pickup-offer', 'add-cross-warehouse-item',
    '取货推荐', '跨仓取货推荐', '询价单推荐', '查询询价单', '凭单查询',
    '登记货号', '新增货号', '登记在售桌', '创建询价单', '开询价单',
    '登记停售记录', '停售记录',
})


from domain import consignment_recall  # noqa: E402
OPERATIONS['recall-collectable-furniture'] = (consignment_recall.query, ('viewer', 'operator', 'admin'))
NO_REPLAY = NO_REPLAY | {'recall-collectable-furniture'}


OPERATIONS['reserve-furniture-collection'] = (consignment_recall.reserve, TEAM)
OPERATIONS['block-furniture-sale'] = (consignment_recall.block, ADMIN)
OPERATIONS['verify-furniture-permit'] = (consignment_recall.verify, ALL)
NO_REPLAY = NO_REPLAY | {'reserve-furniture-collection','verify-furniture-permit'}
