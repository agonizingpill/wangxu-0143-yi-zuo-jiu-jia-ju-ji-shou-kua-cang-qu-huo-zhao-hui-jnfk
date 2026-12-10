"""兼容性入口：榆木桌询价场景（``domain.elm_inquiry``）。

场景本身是通用的材质询价推荐；这里以任务主角「榆木」命名，方便按
``elm_inquiry.recommend_elm(...)`` / ``elm_inquiry.create_sheet(...)`` 调用。
"""
from domain.inquiry import *  # noqa: F401,F403
from domain.inquiry import (  # noqa: F401
    recommend as recommend_elm_tables,
    register_item as register_elm_table_offer,
    create_sheet as create_elm_inquiry_sheet,
    inspect_sheet as inspect_elm_inquiry_sheet,
    record_stop as stop_elm_table,
    seed_elm_scenario as seed_elm,
)

recommend_elm = recommend  # noqa: F405
recommend_yumu = recommend  # noqa: F405
yumu_recommend = recommend  # noqa: F405
elm_inquiry_recommend = recommend  # noqa: F405
