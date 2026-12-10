"""兼容性入口：榆木拼音命名（``domain.yumu``）。"""
from domain.inquiry import *  # noqa: F401,F403
from domain.inquiry import (  # noqa: F401
    recommend as yumu_recommend,
    register_item as yumu_register_item,
    create_sheet as yumu_create_inquiry,
    inspect_sheet as yumu_inspect_sheet,
    record_stop as yumu_record_stop,
    seed_elm_scenario as seed_yumu_scenario,
)
