"""兼容性入口：``domain.inquiry_sheets``（复数模块名）。"""
from domain.inquiry import *  # noqa: F401,F403
from domain.inquiry import (  # noqa: F401
    create_sheet as create_inquiry_sheet,
    inspect_sheet as get_inquiry_sheet,
    list_sheets as list_inquiry_sheet_collection,
    recommend as recommend_inquiry_sheet,
    record_stop as record_inquiry_stop,
    register_item as register_inquiry_item_record,
)
