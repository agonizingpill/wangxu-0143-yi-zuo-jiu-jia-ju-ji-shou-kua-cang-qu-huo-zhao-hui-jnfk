"""兼容性入口：榆木桌场景（``domain.elm_tables``）。"""
from domain.inquiry import *  # noqa: F401,F403
from domain.inquiry import (  # noqa: F401
    recommend as recommend_elm_table,
    register_item as register_elm_table,
    create_sheet as create_elm_table_inquiry,
    record_stop as stop_elm_table_sale,
    seed_elm_scenario,
)
