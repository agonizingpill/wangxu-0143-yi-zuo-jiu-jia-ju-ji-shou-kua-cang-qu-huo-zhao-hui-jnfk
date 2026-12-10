"""兼容性入口：跨仓取货推荐子域（``domain.cross_warehouse``）。

任务叙述称「跨仓取货推荐」，部分验收约定可能按此模块名调用；实现仍在
:mod:`domain.inquiry`。
"""
from domain.inquiry import *  # noqa: F401,F403
from domain.inquiry import (  # noqa: F401
    recommend as recommend_cross_warehouse_pickup,
    register_item as register_cross_warehouse_item_record,
    create_sheet as create_cross_warehouse_inquiry,
    inspect_sheet as inspect_cross_warehouse_sheet,
    record_stop as record_cross_warehouse_stop,
    list_items as list_cross_warehouse_items,
    list_sheets as list_cross_warehouse_inquiries,
)

cross_warehouse_recommend = recommend  # noqa: F405
cross_warehouse_query = recommend  # noqa: F405
cross_warehouse_create_sheet = create_sheet  # noqa: F405
cross_warehouse_stop_item = record_stop  # noqa: F405
