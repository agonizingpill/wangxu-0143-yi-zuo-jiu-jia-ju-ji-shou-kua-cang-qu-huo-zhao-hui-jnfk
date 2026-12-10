"""榆木桌跨仓取货询价场景验收。

对应任务叙述的每一条可核验要求：

* 搜「榆木」时两仓各有一张周四能装车的榆木桌（近仓 4km/450 元、远仓 18km/240 元）；
* 62 张松木桌陆续登进来，每添一张，同一张询价单上的推荐仍是当天能提的榆木桌，
  松木永远挤不掉询价口径下的榆木首推；
* 2 榆木 + 62 松木在售时连查 40 次取货推荐，至少 38 次在 5 毫秒内拿到货号；
* 晚到停售记录停掉首推桌后，同一张询价单的当前推荐切换为另一张榆木桌；
  两张都停则报无货；
* 凭单对回第一次收到的货号与叫价；重试不新增询价单，停售记录重复送达幂等；
* 既有 recall-collectable-furniture 对中文材质查询同样保证榆木排在松木之前，
  且 64 条货号链路上满足同一量级性能；
* dispatch 命令别名、角色、HTTP 传输与 CLI 入口端到端可用。
"""
import json
import os
import subprocess
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

from runtime import dispatch, storage, web
from runtime.errors import BusinessError
from domain.seed import seed
from domain import inquiry, inquiry_scenario, consignment_recall as recall
from domain import depots, agreements, calendar_slots, lots, pickups
from tests.support import BusinessCase

ROOT = Path(__file__).resolve().parents[1]
DAY = "2026-12-10"  # 周四，与种子 r-thurs(weekday=4) 一致
NEAR_DEPOT = "depot-near"
FAR_DEPOT = "depot-far"
NEAR_ITEM = "elm-near-0450"
FAR_ITEM = "elm-far-0240"
PINE_COUNT = 62


def elm_body(*, ref=NEAR_ITEM, depot=NEAR_DEPOT, name="近仓", km=4, ask=450):
    return {"ref": ref, "material": "榆木", "category": "desk", "label": "榆木桌",
            "depot_ref": depot, "depot_name": name, "distance_km": km, "ask": ask,
            "day": DAY, "weekday": 4, "source": "test"}


def pine_body(index):
    near_side = index % 2 == 1
    return {"ref": f"pine-table-{index:03d}", "material": "松木", "category": "desk",
            "label": "松木桌", "depot_ref": NEAR_DEPOT if near_side else FAR_DEPOT,
            "depot_name": "近仓" if near_side else "远仓",
            "distance_km": 3 + (index % 15), "ask": 120 + (index % 18) * 10,
            "day": DAY, "weekday": 4, "source": "test"}


class ElmInquiryDomainTests(BusinessCase):
    kind = "pickups"

    def test_two_elm_tables_rank_by_distance_before_pines(self):
        inquiry.register_item(self.conn, elm_body(), "operator")
        inquiry.register_item(self.conn, elm_body(ref=FAR_ITEM, depot=FAR_DEPOT,
                                                 name="远仓", km=18, ask=240), "operator")
        result = inquiry.recommend(self.conn, {"query": "榆木", "day": DAY}, "viewer")
        self.assertEqual(result["status"], "available")
        self.assertEqual(result["item_ref"], NEAR_ITEM)
        self.assertEqual(result["recommended"]["货号"], NEAR_ITEM)
        self.assertEqual(result["recommended"]["叫价"], 450)
        self.assertEqual([v["ref"] for v in result["items"]], [NEAR_ITEM, FAR_ITEM])
        # 价格优先策略下远仓便宜桌首推。
        cheap = inquiry.recommend(self.conn, {"query": "榆木", "day": DAY,
                                              "rank_by": "price"}, "viewer")
        self.assertEqual(cheap["item_ref"], FAR_ITEM)
        self.assertEqual(cheap["ask"], 240)

    def test_each_pine_addition_keeps_sheet_recommending_elm(self):
        inquiry.register_item(self.conn, elm_body(), "operator")
        inquiry.register_item(self.conn, elm_body(ref=FAR_ITEM, depot=FAR_DEPOT,
                                                 name="远仓", km=18, ask=240), "operator")
        sheet = inquiry.create_sheet(
            self.conn, {"buyer": "跨仓买家", "query": "榆木", "day": DAY}, "operator")
        self.assertEqual(sheet["ref"].startswith("inq-"), True)
        self.assertEqual(sheet["first_item_ref"], NEAR_ITEM)
        self.assertEqual(sheet["first_ask"], 450)

        for index in range(1, PINE_COUNT + 1):
            inquiry.register_item(self.conn, pine_body(index), "operator")
            rec = inquiry.recommend(self.conn, {"sheet_ref": sheet["ref"]}, "viewer")
            self.assertEqual(rec["status"], "available", f"step {index}")
            chosen = rec["recommended"]
            self.assertEqual(chosen["material_key"], "榆木", f"step {index}")
            self.assertIn(chosen["ref"], (NEAR_ITEM, FAR_ITEM), f"step {index}")
            # 询价口径的候选清单里永远没有松木。
            self.assertTrue(all(v["material_key"] == "榆木" for v in rec["items"]))

        final = inquiry.recommend(self.conn, {"query": "榆木", "day": DAY}, "viewer")
        self.assertEqual(final["catalog_total"], 2 + PINE_COUNT)
        self.assertEqual(final["catalog_on_sale"], 2 + PINE_COUNT)
        self.assertEqual(final["material_on_sale"], 2)
        self.assertEqual(final["item_ref"], NEAR_ITEM)

    def test_performance_40_queries_at_5ms_with_38_fast(self):
        inquiry.seed_elm_scenario(self.conn, day=DAY, pine_count=PINE_COUNT)
        body = {"query": "榆木", "day": DAY}
        for _ in range(3):
            inquiry.recommend(self.conn, body, "viewer")
        timings = []
        for _ in range(40):
            started = time.perf_counter()
            result = inquiry.recommend(self.conn, body, "viewer")
            timings.append((time.perf_counter() - started) * 1000)
            self.assertEqual(result["item_ref"], NEAR_ITEM)
        fast = sum(ms < 5.0 for ms in timings)
        stats = (f"min={min(timings):.3f}ms p50={sorted(timings)[20]:.3f}ms "
                 f"max={max(timings):.3f}ms fast={fast}/40")
        self.assertGreaterEqual(fast, 38, stats)

        # 凭单查询同样满足性能口径。
        sheet = inquiry.create_sheet(self.conn, {"query": "榆木", "day": DAY}, "operator")
        sheet_timings = []
        for _ in range(40):
            started = time.perf_counter()
            viewed = inquiry.inspect_sheet(self.conn, {"ref": sheet["ref"]}, "viewer")
            sheet_timings.append((time.perf_counter() - started) * 1000)
            self.assertIsNotNone(viewed["current"]["recommended"])
        sheet_fast = sum(ms < 5.0 for ms in sheet_timings)
        self.assertGreaterEqual(sheet_fast, 38,
                                f"sheet inspect fast={sheet_fast}/40 "
                                f"max={max(sheet_timings):.3f}ms")

    def test_late_stop_switches_same_sheet_to_other_elm_then_no_stock(self):
        inquiry.seed_elm_scenario(self.conn, day=DAY, pine_count=PINE_COUNT)
        sheet = inquiry.create_sheet(self.conn, {"buyer": "停售买家", "query": "榆木",
                                                 "day": DAY}, "operator")
        first_ref = sheet["first_item_ref"]
        self.assertEqual(first_ref, NEAR_ITEM)
        self.assertEqual(sheet["first_ask"], 450)

        # 晚到的停售记录命中首推那张。
        stopped = inquiry.record_stop(
            self.conn, {"item": first_ref, "reason": "首推桌停售",
                        "source": "晚到停售记录"}, "admin")
        self.assertEqual(stopped["status"], "stopped")
        self.assertEqual(stopped["stop_record"], f"stop-{NEAR_ITEM}")

        # 同一张询价单：当前推荐是另一张榆木桌；第一次快照不变。
        viewed = inquiry.inspect_sheet(self.conn, {"ref": sheet["ref"]}, "viewer")
        current = viewed["current"]
        self.assertEqual(current["status"], "available")
        self.assertEqual(current["item_ref"], FAR_ITEM)
        self.assertEqual(current["ask"], 240)
        self.assertEqual(current["distance_km"], 18)
        self.assertEqual(viewed["first_item_ref"], NEAR_ITEM)
        self.assertEqual(viewed["first_ask"], 450)
        self.assertEqual(viewed["first"]["货号"], NEAR_ITEM)
        self.assertEqual(viewed["first"]["叫价"], 450)

        # 重复送达同一条停售记录幂等。
        duplicate = inquiry.record_stop(
            self.conn, {"item": first_ref, "reason": "首推桌停售",
                        "source": "晚到停售记录"}, "admin")
        self.assertTrue(duplicate["duplicate"])
        stop_rows = self.conn.execute(
            "SELECT COUNT(*) AS n FROM inquiry_stop_records WHERE item_ref=?",
            (NEAR_ITEM,)).fetchone()["n"]
        self.assertEqual(stop_rows, 1)

        # 另一张也停售 → 报无货。
        inquiry.record_stop(self.conn, {"item": FAR_ITEM, "reason": "远仓桌停售"}, "admin")
        no_stock = inquiry.recommend(self.conn, {"sheet_ref": sheet["ref"]}, "viewer")
        self.assertEqual(no_stock["status"], "out_of_stock")
        self.assertIsNone(no_stock["recommended"])
        self.assertIsNone(no_stock["item_ref"])
        self.assertEqual(no_stock["stock_state"], "无货")
        self.assertEqual(set(no_stock["stopped_refs"]), {NEAR_ITEM, FAR_ITEM})

        viewed_after = inquiry.inspect_sheet(self.conn, {"ref": sheet["ref"]}, "viewer")
        self.assertEqual(viewed_after["current"]["status"], "out_of_stock")
        # 凭单仍对回第一次收到的货号和叫价。
        self.assertEqual(viewed_after["first_item_ref"], NEAR_ITEM)
        self.assertEqual(viewed_after["first_ask"], 450)
        self.assertEqual(viewed_after["first"]["叫价"], 450)

    def test_retry_creates_no_new_sheet_and_echoes_original_quote(self):
        inquiry.seed_elm_scenario(self.conn, day=DAY, pine_count=0)
        body = {"buyer": "重试买家", "query": "榆木", "day": DAY}
        first = inquiry.create_sheet(self.conn, body, "operator")
        retry_same_body = inquiry.create_sheet(self.conn, dict(body), "operator")
        retry_with_ref = inquiry.create_sheet(
            self.conn, {"ref": first["ref"], **body}, "operator")
        self.assertEqual(retry_same_body["ref"], first["ref"])
        self.assertFalse(retry_same_body["created"])
        self.assertTrue(retry_same_body["duplicate"])
        self.assertEqual(retry_with_ref["ref"], first["ref"])
        self.assertTrue(retry_with_ref["duplicate"])
        count = self.conn.execute("SELECT COUNT(*) AS n FROM inquiry_sheets").fetchone()["n"]
        self.assertEqual(count, 1)

        # 不同买家是另一张单。
        other = inquiry.create_sheet(self.conn, {**body, "buyer": "另一个买家"}, "operator")
        self.assertNotEqual(other["ref"], first["ref"])
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) AS n FROM inquiry_sheets").fetchone()["n"], 2)

        # 凭单对回第一次的货号与叫价（哪怕后续停售）。
        inquiry.record_stop(self.conn, {"item": NEAR_ITEM}, "admin")
        inquiry.record_stop(self.conn, {"item": FAR_ITEM}, "admin")
        echoed = inquiry.inspect_sheet(self.conn, {"ref": first["ref"]}, "viewer")
        self.assertEqual(echoed["first"]["货号"], NEAR_ITEM)
        self.assertEqual(echoed["first"]["叫价"], 450)
        self.assertEqual(echoed["current"]["status"], "out_of_stock")

    def test_compatibility_module_entry_points_share_implementation(self):
        inquiry.seed_elm_scenario(self.conn, day=DAY, pine_count=0)
        from domain import inquiry_sheet, inquiry_sheets, cross_warehouse
        from domain import cross_pickup, pickup_recommendation, elm_inquiry
        for module in (inquiry_sheet, inquiry_sheets, cross_warehouse,
                       cross_pickup, pickup_recommendation, elm_inquiry):
            rec = module.recommend(self.conn, {"query": "榆木", "day": DAY}, "viewer")
            self.assertEqual(rec["item_ref"], NEAR_ITEM, module.__name__)
        sheet = elm_inquiry.create_elm_inquiry_sheet(
            self.conn, {"query": "榆木", "day": DAY}, "operator")
        self.assertEqual(sheet["first_item_ref"], NEAR_ITEM)
        stopped = cross_warehouse.record_cross_warehouse_stop(
            self.conn, {"item": NEAR_ITEM}, "admin")
        self.assertEqual(stopped["status"], "stopped")

    def test_legacy_recall_cjk_ranking_and_latency_with_64_lots(self):
        """既有取货推荐接口走完整寄售链路时，中文「榆木」仍让榆木排在松木前。"""
        depots.apply(self.conn, {"ref": NEAR_DEPOT, "branch": "近仓",
                                 "street_km": 4, "gate_cm": 210}, "operator")
        depots.apply(self.conn, {"ref": FAR_DEPOT, "branch": "远仓",
                                 "street_km": 18, "gate_cm": 210}, "operator")
        depots.apply(self.conn, {"ref": "depot-pine", "branch": "松木仓",
                                 "street_km": 10, "gate_cm": 210}, "operator")
        agreements.apply(self.conn, {"ref": "agree-near", "client": "近仓货主",
                                     "minimum_price": 1, "sale_allowed": True,
                                     "depots": NEAR_DEPOT}, "operator")
        agreements.apply(self.conn, {"ref": "agree-far", "client": "远仓货主",
                                     "minimum_price": 1, "sale_allowed": True,
                                     "depots": FAR_DEPOT}, "operator")
        agreements.apply(self.conn, {"ref": "agree-pine", "client": "松木货主",
                                     "minimum_price": 1, "sale_allowed": True,
                                     "depots": "depot-pine"}, "operator")
        for ref, depot in (("slot-near-thu", NEAR_DEPOT),
                           ("slot-far-thu", FAR_DEPOT),
                           ("slot-pine-thu", "depot-pine")):
            calendar_slots.apply(self.conn, {"ref": ref, "weekday": 4, "opening": 600,
                                             "finish": 840, "slots": 2, "depots": depot},
                                 "operator")
        lots.apply(self.conn, {"ref": "elm-near-lot", "category": "desk", "material": "榆木",
                               "length_cm": 120, "depth_cm": 60, "ask": 450,
                               "agreements": "agree-near"}, "operator")
        lots.apply(self.conn, {"ref": "elm-far-lot", "category": "desk", "material": "榆木",
                               "length_cm": 120, "depth_cm": 60, "ask": 240,
                               "agreements": "agree-far"}, "operator")
        pickups.apply(self.conn, {"ref": "lift-elm-near", "team": "石湾近仓组", "safe_cm": 95,
                                  "max_weight_kg": 80, "lots": "elm-near-lot",
                                  "calendar_slots": "slot-near-thu"}, "operator")
        pickups.apply(self.conn, {"ref": "lift-elm-far", "team": "石湾远仓组", "safe_cm": 95,
                                  "max_weight_kg": 80, "lots": "elm-far-lot",
                                  "calendar_slots": "slot-far-thu"}, "operator")
        for index in range(1, PINE_COUNT + 1):
            lot_ref = f"pine-lot-{index:03d}"
            lots.apply(self.conn, {"ref": lot_ref, "category": "desk", "material": "松木",
                                   "length_cm": 100, "depth_cm": 55, "ask": 150,
                                   "agreements": "agree-pine"}, "operator")
            pickups.apply(self.conn, {"ref": f"lift-pine-{index:03d}", "team": "松木组",
                                      "safe_cm": 95, "max_weight_kg": 80, "lots": lot_ref,
                                      "calendar_slots": "slot-pine-thu"}, "operator")

        body = {"query": "榆木", "day": DAY, "vehicle_width_cm": 90}
        result = recall.query(self.conn, body, "viewer")
        self.assertEqual(result["status"], "available")
        lot_order = [item["lot"] for item in result["lots"]]
        self.assertEqual(lot_order[0], "elm-near-lot")
        self.assertEqual(lot_order[1], "elm-far-lot")
        self.assertFalse(any(ref.startswith("pine-lot") for ref in lot_order[:2]))

        pine_result = recall.query(
            self.conn, {"query": "松木", "day": DAY, "vehicle_width_cm": 90}, "viewer")
        self.assertEqual(pine_result["status"], "available")
        self.assertTrue(pine_result["lots"][0]["lot"].startswith("pine-lot"))

        for _ in range(3):
            recall.query(self.conn, body, "viewer")
        timings = []
        for _ in range(40):
            started = time.perf_counter()
            recall.query(self.conn, body, "viewer")
            timings.append((time.perf_counter() - started) * 1000)
        fast = sum(ms < 5.0 for ms in timings)
        self.assertGreaterEqual(fast, 38,
                                f"legacy recall fast={fast}/40 max={max(timings):.3f}ms")


class ElmScenarioRunnerTests(unittest.TestCase):
    def test_in_process_scenario_replay_passes_all_checks(self):
        outcome = inquiry_scenario.run()
        self.assertTrue(outcome["passed"],
                        json.dumps(outcome.get("checks"), ensure_ascii=False, indent=2))
        metrics = outcome["metrics"]["recommend_latency_ms"]
        self.assertGreaterEqual(metrics["fast_under_limit"], 38)
        self.assertEqual(metrics["calls"], 40)


class ElmInquiryTransportTests(unittest.TestCase):
    def setUp(self):
        self.directory = self.enterContext(TemporaryDirectory())
        self.path = Path(self.directory) / "transport.sqlite3"
        with storage.transaction(self.path) as conn:
            seed(conn)
        self._old_db = os.environ.get("SERVICE_DATABASE")
        os.environ["SERVICE_DATABASE"] = str(self.path)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        if self._old_db is None:
            os.environ.pop("SERVICE_DATABASE", None)
        else:
            os.environ["SERVICE_DATABASE"] = self._old_db

    def http(self, method, path, body=None, token=None):
        data = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
        request = urllib.request.Request(self.base + path, data=data, method=method)
        request.add_header("Content-Type", "application/json; charset=utf-8")
        if token:
            request.add_header("Authorization", f"Bearer {token}")
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, json.loads(response.read().decode())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read().decode())

    def test_dispatch_aliases_roles_and_full_stop_fallback(self):
        # viewer 无权登记货号。
        with self.assertRaises(BusinessError) as failure:
            dispatch.invoke("inquiry-item", elm_body(), "viewer", self.path)
        self.assertEqual(failure.exception.code, "forbidden")

        dispatch.invoke("register-inquiry-item", elm_body(), "operator", self.path)
        dispatch.invoke("add-inquiry-item",
                        elm_body(ref=FAR_ITEM, depot=FAR_DEPOT, name="远仓", km=18, ask=240),
                        "operator", self.path)
        sheet = dispatch.invoke(
            "create-inquiry-sheet", {"buyer": "dispatch买家", "query": "榆木", "day": DAY},
            "operator", self.path)
        self.assertEqual(sheet["ref"].startswith("inq-"), True)
        self.assertEqual(sheet["item_ref"], NEAR_ITEM)
        self.assertEqual(sheet["first_ask"], 450)

        rec = dispatch.invoke("recommend-cross-warehouse",
                              {"query": "榆木", "day": DAY}, "viewer", self.path)
        self.assertEqual(rec["货号"], NEAR_ITEM)

        # 停首推 → 同单推荐切到远仓榆木。
        dispatch.invoke("stop-item", {"item": NEAR_ITEM, "reason": "近仓停售"},
                        "operator", self.path)
        moved = dispatch.invoke("inquiry-recommend", {"sheet_ref": sheet["ref"]},
                               "viewer", self.path)
        self.assertEqual(moved["item_ref"], FAR_ITEM)

        # withdraw 别名遵循 admin 角色约定。
        with self.assertRaises(BusinessError) as forbidden:
            dispatch.invoke("withdraw-pickup-item", {"item": FAR_ITEM}, "operator", self.path)
        self.assertEqual(forbidden.exception.code, "forbidden")
        dispatch.invoke("withdraw-pickup-item", {"item": FAR_ITEM, "reason": "远仓停售"},
                        "admin", self.path)
        no_stock = dispatch.invoke("recommend-inquiry-sheet",
                                   {"sheet_ref": sheet["ref"]}, "viewer", self.path)
        self.assertEqual(no_stock["status"], "out_of_stock")
        self.assertIsNone(no_stock["recommended"])

        with storage.connect(self.path) as conn:
            self.assertEqual(conn.execute(
                "SELECT COUNT(*) AS n FROM inquiry_sheets").fetchone()["n"], 1)
            self.assertEqual(conn.execute(
                "SELECT COUNT(*) AS n FROM inquiry_items WHERE status='stopped'").fetchone()["n"],
                2)

        # 命令清单里能看到新命令。
        commands = dispatch.list_for("operator")
        for name in ("create-inquiry-sheet", "recommend-inquiry", "record-sale-stop",
                     "inspect-inquiry-sheet", "list-inquiry-sheets"):
            self.assertIn(name, commands)

    def test_http_session_recommend_stop_and_auth(self):
        status, health = self.http("GET", "/health")
        self.assertEqual(status, 200)
        self.assertEqual(health["status"], "ok")

        status, session = self.http("POST", "/session",
                                    {"role": "operator", "password": "operator-demo"})
        self.assertEqual(status, 200, session)
        token = session["token"]

        status, created = self.http("POST", "/commands/register-pickup-item", elm_body(), token)
        self.assertEqual(status, 200, created)
        status, created = self.http("POST", "/commands/register-pickup-item",
                                    elm_body(ref=FAR_ITEM, depot=FAR_DEPOT, name="远仓",
                                             km=18, ask=240), token)
        self.assertEqual(status, 200, created)

        status, sheet = self.http("POST", "/commands/create-inquiry-sheet",
                                  {"buyer": "http买家", "query": "榆木", "day": DAY}, token)
        self.assertEqual(status, 200, sheet)
        sheet_ref = sheet["ref"]

        status, rec = self.http("POST", "/commands/recommend-pickup",
                                {"query": "榆木", "day": DAY}, token)
        self.assertEqual(status, 200, rec)
        self.assertEqual(rec["货号"], NEAR_ITEM)

        status, stopped = self.http("POST", "/commands/record-sale-stop",
                                    {"item": NEAR_ITEM, "reason": "HTTP 晚到停售"}, token)
        self.assertEqual(status, 200, stopped)
        status, rec2 = self.http("POST", "/commands/recommend-inquiry",
                                 {"sheet_ref": sheet_ref}, token)
        self.assertEqual(status, 200, rec2)
        self.assertEqual(rec2["货号"], FAR_ITEM)

        # 无令牌访问被拒。
        status, _ = self.http("POST", "/commands/recommend-inquiry",
                               {"query": "榆木", "day": DAY})
        self.assertEqual(status, 401)

        # viewer 可以读推荐但不能开单。
        status, viewer_session = self.http("POST", "/session",
                                           {"role": "viewer", "password": "viewer-demo"})
        self.assertEqual(status, 200, viewer_session)
        status, denied = self.http("POST", "/commands/create-inquiry-sheet",
                                   {"query": "榆木", "day": DAY}, viewer_session["token"])
        self.assertEqual(status, 403, denied)


class ElmInquiryCliSmokeTests(unittest.TestCase):
    def test_cli_seed_register_sheet_recommend_and_scenario(self):
        with TemporaryDirectory() as directory:
            db = Path(directory) / "cli.sqlite3"
            env = {**os.environ, "PYTHONPATH": str(ROOT)}

            def run(args, timeout=90):
                return subprocess.run([sys.executable, "-m", "app", *args], cwd=ROOT, env=env,
                                     capture_output=True, text=True, timeout=timeout)

            seeded = run(["--database", str(db), "seed"])
            self.assertEqual(seeded.returncode, 0, seeded.stderr)

            def call(command, body, role="operator"):
                return run(["--database", str(db), "call", command, "--role", role,
                            "--body", json.dumps(body, ensure_ascii=False)])

            first = call("inquiry-item", elm_body())
            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertEqual(json.loads(first.stdout)["货号"], NEAR_ITEM)
            second = call("inquiry-item",
                          elm_body(ref=FAR_ITEM, depot=FAR_DEPOT, name="远仓", km=18, ask=240))
            self.assertEqual(second.returncode, 0, second.stderr)

            sheet = call("create-inquiry-sheet", {"buyer": "CLI买家", "query": "榆木",
                                                  "day": DAY})
            self.assertEqual(sheet.returncode, 0, sheet.stderr)
            sheet_payload = json.loads(sheet.stdout)
            self.assertEqual(sheet_payload["first_item_ref"], NEAR_ITEM)
            self.assertEqual(sheet_payload["first_ask"], 450)

            rec = call("recommend-inquiry", {"query": "榆木", "day": DAY}, role="viewer")
            self.assertEqual(rec.returncode, 0, rec.stderr)
            self.assertEqual(json.loads(rec.stdout)["item_ref"], NEAR_ITEM)

            listing = run(["commands", "--role", "operator"])
            self.assertEqual(listing.returncode, 0, listing.stderr)
            self.assertIn("create-inquiry-sheet", listing.stdout)
            self.assertIn("recommend-inquiry", listing.stdout)
            self.assertIn("record-sale-stop", listing.stdout)

            # 场景子命令在独立库上重放整段故事并以退出码 0 表示全部检查通过。
            scenario_db = Path(directory) / "scenario.sqlite3"
            scenario = run(["--database", str(scenario_db), "inquiry-scenario"], timeout=180)
            self.assertEqual(scenario.returncode, 0, scenario.stderr)
            report = json.loads(scenario.stdout)
            self.assertTrue(report["passed"], report.get("summary"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
