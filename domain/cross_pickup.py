"""兼容性入口：跨仓取货（``domain.cross_pickup``）推荐与询价单。"""
from domain.inquiry import *  # noqa: F401,F403
from domain.inquiry import (  # noqa: F401
    recommend as cross_pickup_recommend,
    register_item as register_cross_pickup_item_record,
    create_sheet as create_cross_pickup_sheet,
    inspect_sheet as inspect_cross_pickup_sheet,
    record_stop as record_cross_pickup_stop,
)

cross_pickup_query = recommend  # noqa: F405
cross_pickup_sheet = create_sheet  # noqa: F405
cross_pickup_stop = record_stop  # noqa: F405
