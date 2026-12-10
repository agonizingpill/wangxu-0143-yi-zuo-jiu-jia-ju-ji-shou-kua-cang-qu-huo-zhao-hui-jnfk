"""榆木桌询价场景的端到端重放与验收报告（任务叙述 → 可执行检查）。

一条命令重放整段故事：

1. 两个交接仓（近仓 4 公里 / 远仓 18 公里）各登记一张周四能装车的榆木桌，
   叫价分别 450 / 240；
2. 开出一张只问「榆木」的询价单，第一次首推近仓榆木（距离优先），货号与
   叫价快照到单上；
3. 逐张登进 62 张松木桌，每添一张，凭同一张询价单的推荐仍是当天可提的榆木桌；
4. 2 榆木 + 62 松木在售时，同一常驻连接连查 40 次推荐，至少 38 次在 5ms 内拿到货号；
5. 晚到停售记录停掉首推那张，同一张询价单的当前推荐切换为另一张榆木桌；
6. 凭单对回第一次的货号与叫价；重试开单不新增询价单；停售记录重复送达幂等；
7. 两张榆木桌都停售后推荐报无货，单上第一次快照仍可对回。

``run(path)`` 默认使用临时数据库；传入路径则落到该 SQLite 文件。
"""
from __future__ import annotations

import json
import tempfile
import time
from pathlib import Path

from runtime import dispatch, storage
from domain.seed import seed
from domain import inquiry

DAY = "2026-12-10"  # 周四，与种子 r-thurs(weekday=4) 一致
NEAR_DEPOT = "depot-near"
FAR_DEPOT = "depot-far"
NEAR_ITEM = "elm-near-0450"   # 近仓 4km / 叫价 450
FAR_ITEM = "elm-far-0240"     # 远仓 18km / 叫价 240
PINE_COUNT = 62
CALL_COUNT = 40
FAST_REQUIRED = 38
LIMIT_MS = 5.0


class Report:
    def __init__(self):
        self.checks = []
        self.metrics = {}
        self.artifacts = {}

    def check(self, name, condition, detail=None):
        self.checks.append({"name": name, "passed": bool(condition), "detail": detail})
        return bool(condition)

    @property
    def passed(self):
        return all(item["passed"] for item in self.checks)


def _invoke(command, body, role, path):
    return dispatch.invoke(command, body, role, path)


def _register_pine(index):
    depot_ref = NEAR_DEPOT if index % 2 else FAR_DEPOT
    depot_name = "近仓" if depot_ref == NEAR_DEPOT else "远仓"
    return {
        "ref": f"pine-table-{index:03d}", "material": "松木", "category": "desk",
        "label": "松木桌", "depot_ref": depot_ref, "depot_name": depot_name,
        "distance_km": 3 + (index % 15), "ask": 120 + (index % 18) * 10,
        "day": DAY, "weekday": 4, "source": "场景批量登进",
    }


def run(path=None):
    own_directory = None
    if path is None:
        own_directory = tempfile.TemporaryDirectory(prefix="elm-inquiry-")
        path = str(Path(own_directory.name) / "scenario.sqlite3")
    report = Report()
    try:
        with storage.transaction(path) as conn:
            seed(conn)

        # 1) 两个交接仓（距离是买家到仓的公里数，记在货号报价上）。
        _invoke("consignment-depot", {"ref": NEAR_DEPOT, "branch": "近仓",
                                      "street_km": 4, "gate_cm": 210}, "operator", path)
        _invoke("consignment-depot", {"ref": FAR_DEPOT, "branch": "远仓",
                                      "street_km": 18, "gate_cm": 210}, "operator", path)

        # 2) 两仓各一张周四能装车的榆木桌。
        near = _invoke("inquiry-item", {
            "ref": NEAR_ITEM, "material": "榆木", "category": "desk", "label": "榆木桌",
            "depot_ref": NEAR_DEPOT, "depot_name": "近仓", "distance_km": 4, "ask": 450,
            "day": DAY, "weekday": 4, "source": "场景"}, "operator", path)
        far = _invoke("inquiry-item", {
            "ref": FAR_ITEM, "material": "榆木", "category": "desk", "label": "榆木桌",
            "depot_ref": FAR_DEPOT, "depot_name": "远仓", "distance_km": 18, "ask": 240,
            "day": DAY, "weekday": 4, "source": "场景"}, "operator", path)
        report.check("两张榆木桌登记成功", near["ref"] == NEAR_ITEM and far["ref"] == FAR_ITEM,
                     {"near": near.get("ref"), "far": far.get("ref")})

        # 3) 买家拿一张只问「榆木」的询价单；默认距离优先，首推近仓 450 元。
        sheet_body = {"buyer": "跨仓买家", "query": "榆木", "day": DAY}
        sheet = _invoke("create-inquiry-sheet", sheet_body, "operator", path)
        sheet_ref = sheet["ref"]
        first_ref = sheet["first_item_ref"]
        first_ask = sheet["first_ask"]
        report.check("询价单首推近仓榆木（4km/450元）并快照货号叫价",
                     sheet.get("created") is True and first_ref == NEAR_ITEM
                     and first_ask == 450
                     and sheet["first"]["货号"] == NEAR_ITEM
                     and sheet["first"]["叫价"] == 450,
                     {"sheet_ref": sheet_ref, "first_item_ref": first_ref,
                      "first_ask": first_ask, "first": sheet.get("first")})

        # 4) 62 张松木桌陆续登进来：每添一张，同一张单的推荐仍是榆木桌。
        every_step_elm = True
        step_choices = []
        for index in range(1, PINE_COUNT + 1):
            _invoke("inquiry-item", _register_pine(index), "operator", path)
            rec = _invoke("recommend-inquiry", {"sheet_ref": sheet_ref}, "viewer", path)
            chosen = rec.get("recommended")
            ok = (rec.get("status") == "available" and chosen is not None
                  and chosen.get("material_key") == "榆木"
                  and chosen.get("ref") in (NEAR_ITEM, FAR_ITEM))
            every_step_elm = every_step_elm and ok
            step_choices.append(chosen["ref"] if chosen else None)
            if not ok:
                report.check("每添一张松木桌单上仍推荐当天可提榆木桌", False,
                             {"step": index, "recommendation": rec})
                break
        final_rec = _invoke("recommend-inquiry", {"query": "榆木", "day": DAY}, "viewer", path)
        report.check(f"62 张松木桌登完，每一步推荐都仍是榆木桌（{PINE_COUNT} 步）",
                     every_step_elm,
                     {"first_choice": step_choices[0] if step_choices else None,
                      "last_choice": step_choices[-1] if step_choices else None})
        report.check("在售 catalog 为 2 榆木 + 62 松木 = 64，榆木首推不变",
                     final_rec.get("catalog_total") == 64
                     and final_rec.get("catalog_on_sale") == 64
                     and final_rec.get("recommended", {}).get("ref") == NEAR_ITEM
                     and final_rec.get("material_on_sale") == 2
                     and final_rec.get("on_sale_count") == 2,
                     {"catalog_total": final_rec.get("catalog_total"),
                      "recommended": final_rec.get("item_ref"),
                      "material_on_sale": final_rec.get("material_on_sale")})

        # 5) 性能门：同一常驻连接连查 40 次，至少 38 次 < 5ms 拿到货号。
        conn = storage.connect(path)
        try:
            perf_body = {"query": "榆木", "day": DAY}
            for _ in range(3):
                inquiry.recommend(conn, perf_body, "viewer")
            timings_ms = []
            got_refs = []
            for _ in range(CALL_COUNT):
                started = time.perf_counter()
                got = inquiry.recommend(conn, perf_body, "viewer")
                timings_ms.append((time.perf_counter() - started) * 1000)
                got_refs.append(got.get("item_ref"))
            fast = sum(ms < LIMIT_MS for ms in timings_ms)
            ordered = sorted(timings_ms)
            metrics = {
                "calls": CALL_COUNT, "limit_ms": LIMIT_MS, "fast_under_limit": fast,
                "required_fast": FAST_REQUIRED,
                "min": round(ordered[0], 4), "p50": round(ordered[CALL_COUNT // 2], 4),
                "p90": round(ordered[int(CALL_COUNT * 0.9)], 4), "max": round(ordered[-1], 4),
                "all_returned_near": all(ref == NEAR_ITEM for ref in got_refs),
            }
            report.metrics["recommend_latency_ms"] = metrics
            report.check(f"40 次推荐至少 38 次在 5ms 内拿到货号（实际 {fast}）",
                          fast >= FAST_REQUIRED and all(ref == NEAR_ITEM for ref in got_refs),
                          metrics)
        finally:
            conn.close()

        # 6) 晚到的停售记录：首推那张（近仓 450）停售。
        stop_first = _invoke("record-sale-stop", {
            "item": first_ref, "reason": "首推榆木桌晚到停售",
            "source": "晚到停售记录"}, "admin", path)
        report.check("首推桌停售记录落账",
                     stop_first.get("status") == "stopped"
                     and stop_first.get("stop_record") == f"stop-{NEAR_ITEM}",
                     {"stop": stop_first})

        # 7) 再看同一张询价单：当前推荐切换为另一张榆木桌（远仓 18km/240）；
        #    凭单仍对回第一次的货号与叫价（近仓 / 450）。
        viewed = _invoke("inspect-inquiry-sheet", {"ref": sheet_ref}, "viewer", path)
        current = viewed.get("current") or {}
        cur_chosen = current.get("recommended") or {}
        report.check("同一张单当前推荐切换为另一张榆木桌（远仓240元）",
                     cur_chosen.get("ref") == FAR_ITEM and cur_chosen.get("ask") == 240
                     and cur_chosen.get("distance_km") == 18
                     and current.get("status") == "available",
                     {"current_ref": current.get("item_ref"), "current_ask": current.get("ask"),
                      "current_distance": cur_chosen.get("distance_km"),
                      "stopped_refs": current.get("stopped_refs")})
        report.check("凭单对回第一次收到的货号和叫价（近仓 elm-near-0450 / 450）",
                     viewed.get("first_item_ref") == NEAR_ITEM
                     and viewed.get("first_ask") == 450
                     and viewed.get("first", {}).get("货号") == NEAR_ITEM
                     and viewed.get("first", {}).get("叫价") == 450,
                     {"first_item_ref": viewed.get("first_item_ref"),
                      "first_ask": viewed.get("first_ask"), "first": viewed.get("first")})

        # 8) 重试开单：同一询价意图返回同一张单，不新增询价单。
        retry = _invoke("create-inquiry-sheet", dict(sheet_body), "operator", path)
        explicit_retry = _invoke("create-inquiry-sheet",
                                 {"ref": sheet_ref, **sheet_body}, "operator", path)
        with storage.connect(path) as count_conn:
            sheet_count = count_conn.execute(
                "SELECT COUNT(*) AS n FROM inquiry_sheets").fetchone()["n"]
            stop_count_first = count_conn.execute(
                "SELECT COUNT(*) AS n FROM inquiry_stop_records WHERE item_ref=?",
                (NEAR_ITEM,)).fetchone()["n"]
        report.check("重试不新增询价单（两次重试都回到原单，表内仅 1 行）",
                     retry.get("ref") == sheet_ref and retry.get("created") is False
                     and explicit_retry.get("ref") == sheet_ref
                     and explicit_retry.get("duplicate") is True and sheet_count == 1,
                     {"retry_ref": retry.get("ref"), "retry_created": retry.get("created"),
                      "explicit_ref": explicit_retry.get("ref"), "sheet_count": sheet_count})

        # 9) 同一条停售记录重复送达幂等。
        stop_dup = _invoke("record-sale-stop", {
            "item": first_ref, "reason": "首推榆木桌晚到停售",
            "source": "晚到停售记录"}, "admin", path)
        report.check("重复停售记录幂等（台账仍 1 条，duplicate=true）",
                     stop_dup.get("duplicate") is True and stop_count_first == 1,
                     {"duplicate": stop_dup.get("duplicate"), "stop_rows": stop_count_first})

        # 10) 两张榆木桌都停售 → 推荐报无货；单上第一次快照不变。
        stop_far = _invoke("record-sale-stop", {
            "item": FAR_ITEM, "reason": "远仓榆木桌也停售", "source": "晚到停售记录"},
            "admin", path)
        report.check("第二张榆木桌停售落账", stop_far.get("status") == "stopped", stop_far)
        no_stock = _invoke("recommend-inquiry", {"sheet_ref": sheet_ref}, "viewer", path)
        viewed_after = _invoke("inspect-inquiry-sheet", {"ref": sheet_ref}, "viewer", path)
        report.check("两张榆木桌都停售后推荐报无货（recommended=null）",
                     no_stock.get("status") == "out_of_stock"
                     and no_stock.get("recommended") is None
                     and set(no_stock.get("stopped_refs") or []) == {NEAR_ITEM, FAR_ITEM}
                     and no_stock.get("stock_state") == "无货",
                     {"status": no_stock.get("status"),
                      "stopped_refs": no_stock.get("stopped_refs"),
                      "stock_state": no_stock.get("stock_state")})
        report.check("无货后凭单仍能对回第一次货号与叫价",
                     viewed_after.get("first_item_ref") == NEAR_ITEM
                     and viewed_after.get("first_ask") == 450
                     and (viewed_after.get("current") or {}).get("status") == "out_of_stock",
                     {"first": viewed_after.get("first"),
                      "current_status": (viewed_after.get("current") or {}).get("status")})

        report.artifacts = {"database": path, "sheet_ref": sheet_ref,
                           "near_item": NEAR_ITEM, "far_item": FAR_ITEM,
                           "first_item": first_ref, "first_ask": first_ask}
        return {
            "scenario": "跨仓取货推荐 · 榆木询价单：松木干扰、5ms 性能、停售切换与凭单对回",
            "passed": report.passed,
            "summary": f"{sum(c['passed'] for c in report.checks)}/{len(report.checks)} checks passed",
            "metrics": report.metrics,
            "artifacts": report.artifacts,
            "checks": report.checks,
        }
    finally:
        if own_directory is not None:
            own_directory.cleanup()


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description="Run the elm inquiry narrative acceptance replay")
    parser.add_argument("--database", default=None)
    args = parser.parse_args(argv)
    outcome = run(args.database)
    print(json.dumps(outcome, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if outcome["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
