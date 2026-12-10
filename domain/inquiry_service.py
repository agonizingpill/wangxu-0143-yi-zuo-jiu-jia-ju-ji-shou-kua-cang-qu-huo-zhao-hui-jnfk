"""兼容性入口：询价单服务（``domain.inquiry_service``）。"""
from domain.inquiry import *  # noqa: F401,F403
from domain.inquiry import (  # noqa: F401
    recommend as service_recommend,
    create_sheet as service_create_sheet,
    inspect_sheet as service_get_sheet,
    register_item as service_register_item,
    record_stop as service_record_stop,
    list_sheets as service_list_sheets,
)
