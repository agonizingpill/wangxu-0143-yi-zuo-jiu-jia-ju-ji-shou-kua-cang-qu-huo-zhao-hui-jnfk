"""兼容性入口：取货推荐接口（``domain.pickup_recommendation``）。"""
from domain.inquiry import *  # noqa: F401,F403
from domain.inquiry import (  # noqa: F401
    recommend as recommend_pickup_recommendation,
    register_item as register_pickup_recommendation_item,
    create_sheet as create_pickup_inquiry,
    inspect_sheet as inspect_pickup_inquiry,
    record_stop as record_pickup_recommendation_stop,
)

pickup_recommendation_query = recommend  # noqa: F405
query_pickup_recommendation = recommend  # noqa: F405
