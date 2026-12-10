"""兼容性入口：询价单子域的另一种模块名（``domain.inquiry_sheet``）。

实现集中在 :mod:`domain.inquiry`，这里原样转出常用函数与处理器，方便按
``inquiry_sheet.create_sheet(...)`` / ``inquiry_sheet.recommend(...)`` 等约定调用。
"""
from domain.inquiry import (  # noqa: F401
    STATUS_ON_SALE, STATUS_STOPPED, RANK_DISTANCE, RANK_PRICE, RANK_BALANCED,
    REASON_NEAREST, REASON_CHEAPEST, REASON_BALANCED, REASON_ALL_STOPPED,
    normalize_weekday, parse_day, normalize_category, resolve_material,
    normalize_rank_by, item_view,
    register_item, apply_item, add_item, create_item, register_offer, add_offer,
    register_table, register_desk, register_furniture, register_pickup_item,
    register_cross_warehouse_item, register_elm_table, register_pine_table,
    recommend, recommend_inquiry, recommend_items, recommend_pickup,
    pickup_recommendation, pickup_recommend, cross_warehouse_recommend,
    recommend_cross_warehouse, recommend_for_sheet, recommend_sheet,
    inquiry_recommend, inquiry_recommendation, query_inquiry, search_pickup,
    recall_inquiry,
    create_sheet, create_inquiry, open_inquiry, create_inquiry_sheet,
    open_inquiry_sheet, issue_inquiry_sheet, register_inquiry_sheet,
    inspect_sheet, inspect_inquiry, inspect_inquiry_sheet, get_sheet, get_inquiry,
    list_sheets, list_inquiry_sheets, list_inquiries,
    record_stop, record_sale_stop, record_item_stop, stop_item, stop_sale,
    stop_pickup_item, withdraw_pickup_item,
    inspect_item, inspect_inquiry_item, get_item,
    list_items, list_inquiry_items, list_pickup_items, list_offers,
    history, inquiry_history, sheet_history,
    seed_elm_scenario,
)

# 该模块名下的惯用别名。
create_inquiry_sheet_command = create_sheet
recommend_inquiry_sheet = recommend
record_sale_stop_command = record_stop
get_inquiry_sheet = inspect_sheet
list_inquiry_sheet = list_sheets
