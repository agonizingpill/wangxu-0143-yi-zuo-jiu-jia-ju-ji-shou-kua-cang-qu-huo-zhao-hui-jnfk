"""兼容性入口：询价推荐（``domain.inquiry_recommendation``）。"""
from domain.inquiry import *  # noqa: F401,F403
from domain.inquiry import (  # noqa: F401
    recommend as recommend_inquiry_recommendation,
    create_sheet as create_inquiry_recommendation_sheet,
    inspect_sheet as inspect_inquiry_recommendation_sheet,
    register_item as register_inquiry_recommendation_item,
    record_stop as record_inquiry_recommendation_stop,
)
