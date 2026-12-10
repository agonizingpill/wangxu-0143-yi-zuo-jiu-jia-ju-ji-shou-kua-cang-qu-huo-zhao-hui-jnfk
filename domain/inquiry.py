"""跨仓取货推荐 · 询价单：榆木桌 / 松木桌场景。

买家搜「榆木」时，普通检索会把陆续登进来的松木桌按相关性/排序挤到前面；
询价单只圈定一件货（材质 + 品类 + 当天可提），因此无论仓里新增多少张
松木桌，单上的当前推荐始终是当天能提、仍在售的榆木桌。

核心约定（与 ``domain.shifts`` 的场景层同构）：

* :func:`register_item` 登记一张在售货号（货号 / 材质 / 仓 / 距买家公里 / 叫价 /
  周四装车约束）；
* :func:`create_sheet` 开一张询价单，并把第一次首推的货号与叫价快照在单上；
  同一意图的重试返回同一张单，不新增；
* :func:`recommend` 是热路径：一条索引查询取出同材质货号，内存里完成当日可得性
  过滤与确定性排序（默认近仓优先：距离 → 叫价 → 货号），64 行量级下
  40 次查询至少 38 次在 5ms 内；
* :func:`record_stop` 登记晚到的停售记录并把首推货号置为 stopped（重复送达幂等）；
* :func:`inspect_sheet` 凭单对回第一次的货号/叫价，同时给出随停售实时变化的
  当前推荐；两张榆木桌都停售后返回 ``out_of_stock``（无货）。

模块内同时提供大量语义别名，并由 ``domain/inquiry_sheet.py`` 等兼容入口转出，
方便按不同约定的模块名/函数名直接调用。
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from datetime import date

from runtime.errors import BusinessError

# ---------------------------------------------------------------------------
# 常量与归一化
# ---------------------------------------------------------------------------

STATUS_ON_SALE = "on_sale"
STATUS_STOPPED = "stopped"

RANK_DISTANCE = "distance"   # 少跑路优先：距离升序，同距再比叫价
RANK_PRICE = "price"        # 少花钱优先：叫价升序，同价再比距离
RANK_BALANCED = "balanced"  # 距离/叫价归一化综合
RANK_POLICIES = (RANK_DISTANCE, RANK_PRICE, RANK_BALANCED)

REASON_NEAREST = "nearest_pickup"
REASON_CHEAPEST = "lowest_ask"
REASON_BALANCED = "balanced_distance_price"
REASON_ALL_STOPPED = "all_material_stopped"
REASON_NO_DAY = "no_pickup_day_available"
REASON_NO_MATCH = "no_matching_item"

# 材质同义词：各种写法归一到中文材质键。长键优先匹配。
MATERIAL_ALIASES = {
    "榆木": "榆木", "榆树": "榆木", "榆木桌": "榆木", "榆": "榆木",
    "elmwood": "榆木", "elm": "榆木", "yu mu": "榆木", "yumu": "榆木", "yu": "榆木",
    "松木": "松木", "松树": "松木", "松木桌": "松木", "松": "松木",
    "pinewood": "松木", "pine": "松木", "song mu": "松木", "songmu": "松木", "song": "松木",
    "橡木": "橡木", "橡树": "橡木", "橡木桌": "橡木",
    "oakwood": "橡木", "oak": "橡木", "xiangmu": "橡木",
    "胡桃木": "胡桃木", "黑胡桃": "胡桃木", "walnut": "胡桃木",
    "樟木": "樟木", "樟脑木": "樟木", "camphor": "樟木",
    "楠木": "楠木", "金丝楠": "楠木", "nanmu": "楠木",
    "榉木": "榉木", "beech": "榉木",
    "红木": "红木", "红花梨": "红木", "mahogany": "红木",
    "杉木": "杉木", "杉": "杉木", "fir": "杉木",
    "柏木": "柏木", "柏": "柏木", "cypress": "柏木",
    "杨木": "杨木", "poplar": "杨木",
    "柳木": "柳木", "willow": "柳木",
    "柞木": "柞木", "橡木(柞木)": "柞木",
}

# 品类写法 → 规范品类码（与既有 furniture-lot 的 category 集合兼容并扩展中文）。
CATEGORY_ALIASES = {
    "desk": "desk", "table": "desk", "tables": "desk", "writing desk": "desk",
    "桌": "desk", "桌子": "desk", "书桌": "desk", "写字桌": "desk", "办公桌": "desk",
    "电脑桌": "desk", "餐桌": "desk", "方桌": "desk", "圆桌": "desk", "榆木桌": "desk",
    "pine desk": "desk",
    "bench": "bench", "benches": "bench", "长凳": "bench", "凳子": "bench", "凳": "bench",
    "长条凳": "bench", "板凳": "bench",
    "chair": "chair", "chairs": "chair", "椅": "chair", "椅子": "chair", "餐椅": "chair",
    "cabinet": "cabinet", "cabinets": "cabinet", "柜": "cabinet", "柜子": "cabinet",
    "书柜": "cabinet", "衣柜": "cabinet", "储物柜": "cabinet",
    "shelf": "shelf", "shelves": "shelf", "rack": "shelf", "架": "shelf", "书架": "shelf",
    "架子": "shelf", "置物架": "shelf",
    "bed": "bed", "床": "bed", "木床": "bed",
    "sofa": "sofa", "沙发": "sofa",
}
CATEGORY_NAMES = {"desk": "桌", "bench": "长凳", "chair": "椅", "cabinet": "柜",
                  "shelf": "架", "bed": "床", "sofa": "沙发"}

WEEKDAY_ALIASES = {
    "1": 1, "一": 1, "周一": 1, "星期一": 1, "礼拜一": 1, "周1": 1, "mon": 1,
    "monday": 1, "mon.": 1,
    "2": 2, "二": 2, "周二": 2, "星期二": 2, "礼拜二": 2, "周2": 2, "tue": 2,
    "tuesday": 2, "tue.": 2,
    "3": 3, "三": 3, "周三": 3, "星期三": 3, "礼拜三": 3, "周3": 3, "wed": 3,
    "wednesday": 3, "wed.": 3,
    "4": 4, "四": 4, "周四": 4, "星期四": 4, "礼拜四": 4, "周4": 4, "thu": 4,
    "thursday": 4, "thu.": 4, "thur": 4,
    "5": 5, "五": 5, "周五": 5, "星期五": 5, "礼拜五": 5, "周5": 5, "fri": 5,
    "friday": 5, "fri.": 5,
    "6": 6, "六": 6, "周六": 6, "星期六": 6, "礼拜六": 6, "周6": 6, "sat": 6,
    "saturday": 6, "sat.": 6,
    "7": 7, "日": 7, "天": 7, "周日": 7, "星期日": 7, "星期天": 7, "礼拜日": 7,
    "周7": 7, "sun": 7, "sunday": 7, "sun.": 7,
}

_CJK_RUN = re.compile(r"[一-鿿]+")
_LATIN_WORD = re.compile(r"[a-z0-9]+")
_CATEGORY_TAIL = re.compile(r"(桌子|书桌|写字桌|办公桌|电脑桌|餐桌|方桌|圆桌|木桌|桌|长凳|凳子|板凳|凳|椅子|餐椅|椅|书柜|衣柜|柜子|柜|书架|置物架|架子|架|木床|床|沙发|家具)$")


def nfc(value):
    return unicodedata.normalize("NFC", str(value)).strip()


def _pick(body, *names, default=None):
    """按多个候选键取第一个非 None 值（兼容不同调用约定）。"""
    for name in names:
        if isinstance(body, dict) and name in body and body[name] is not None:
            return body[name]
    return default


def _text(body, *names, default=None, limit=200, required=False):
    raw = _pick(body, *names, default=default)
    if raw is None:
        if required:
            raise BusinessError(f"{'/'.join(names)} expects text", 400, code="invalid_field")
        return default
    if not isinstance(raw, str):
        raise BusinessError(f"{'/'.join(names)} expects text", 400, code="invalid_field")
    value = nfc(raw)
    if not value or len(value) > limit or any(unicodedata.category(ch) in {"Cc", "Cs"} for ch in value):
        raise BusinessError(f"{'/'.join(names)} expects text of at most {limit} characters",
                            400, code="invalid_field")
    return value


def _int(body, names, lower, upper, *, default=None):
    raw = _pick(body, *names, default=default)
    if raw is None:
        return default
    if isinstance(raw, bool) or type(raw) is not int:
        # 允许数字字符串（如 "450"），但拒绝浮点。
        if isinstance(raw, str) and re.fullmatch(r"\s*-?\d+\s*", raw):
            raw = int(raw.strip())
        else:
            raise BusinessError(f"{'/'.join(names)} expects an integer", 400, code="invalid_field")
    if not lower <= raw <= upper:
        raise BusinessError(f"{'/'.join(names)} expects an integer from {lower} to {upper}",
                            400, code="invalid_field")
    return raw


def normalize_weekday(value):
    """把 4 / 周四 / 星期四 / thursday 等归一为 ISO weekday（周一=1 … 周四=4）。"""
    if value is None:
        return None
    if isinstance(value, bool):
        raise BusinessError("weekday expects 1..7", 400, code="invalid_field")
    if type(value) is int:
        if 1 <= value <= 7:
            return value
        raise BusinessError("weekday expects 1..7", 400, code="invalid_field")
    if not isinstance(value, str):
        raise BusinessError("weekday expects 1..7 or a weekday name", 400, code="invalid_field")
    key = nfc(value).casefold().replace(" ", "").replace("　", "")
    if key in WEEKDAY_ALIASES:
        return WEEKDAY_ALIASES[key]
    for token in _LATIN_WORD.findall(key):
        if token in WEEKDAY_ALIASES:
            return WEEKDAY_ALIASES[token]
    for cjk in _CJK_RUN.findall(key):
        if cjk in WEEKDAY_ALIASES:
            return WEEKDAY_ALIASES[cjk]
        for alias, day in WEEKDAY_ALIASES.items():
            if re.fullmatch(r"[一二三四五六日天]", alias) and alias in cjk:
                return day
    raise BusinessError(f"Unknown weekday: {value!r}", 400, code="invalid_field")


def parse_day(value):
    """归一取货日为 YYYY-MM-DD；缺省取当天（场景运行日即周四 2026-12-10）。"""
    if value is None or value == "":
        return date.today().isoformat()
    if not isinstance(value, str):
        raise BusinessError("day expects YYYY-MM-DD", 400, code="invalid_field")
    raw = nfc(value).replace("/", "-").replace(".", "-")
    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError:
        raise BusinessError("Enter a collection day (YYYY-MM-DD)", 400,
                            code="invalid_collect_day") from None


def normalize_category(value, query=None):
    """归一品类码；显式值优先，否则尝试从查询词里识别（如「榆木桌」→ desk）。"""
    raw = value
    if raw is None and query:
        raw = query
    if raw is None:
        return "desk" if value is None and query is None else None
    if isinstance(raw, int):
        return {1: "desk"}.get(raw, "desk")
    key = nfc(raw).casefold().replace(" ", "")
    if key in CATEGORY_ALIASES:
        return CATEGORY_ALIASES[key]
    compact = nfc(raw)
    for alias, code in sorted(CATEGORY_ALIASES.items(), key=lambda kv: -len(kv[0])):
        if alias and alias in compact.casefold() if alias.isascii() else alias in compact:
            return code
    # 中文查询结尾品类字。
    tail = _CATEGORY_TAIL.search(compact)
    if tail:
        word = tail.group(0)
        for alias, code in CATEGORY_ALIASES.items():
            if not alias.isascii() and (word == alias or word.endswith(alias) or alias in word):
                return code
    return None


def resolve_material(query=None, explicit=None):
    """把「榆木」「elm」「榆木桌」等写法归一为材质键（如 ``榆木``）。"""
    raw = explicit if explicit is not None else query
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        raise BusinessError("query or material is required", 400, code="invalid_field")
    text = nfc(raw)
    folded = text.casefold()
    # 显式材质优先走同义词表（长键优先，避免「榆」抢先）。
    candidates = []
    if explicit is not None:
        candidates.append(folded.replace(" ", ""))
        candidates.append(text)
    candidates.append(folded.replace(" ", ""))
    candidates.append(text)
    for candidate in candidates:
        for alias, key in sorted(MATERIAL_ALIASES.items(), key=lambda kv: -len(kv[0])):
            alias_norm = alias.casefold().replace(" ", "")
            if alias_norm and alias_norm in candidate:
                return key
    # 退化为 CJK 词并剥掉结尾品类字；拉丁词原样返回。
    cjk_runs = _CJK_RUN.findall(text)
    if cjk_runs:
        run = max(cjk_runs, key=len)
        stripped = _CATEGORY_TAIL.sub("", run)
        return stripped or run
    latin = _LATIN_WORD.findall(folded)
    if latin:
        return latin[0]
    return text


def normalize_rank_by(value):
    if value is None:
        return RANK_DISTANCE
    key = nfc(str(value)).casefold().replace("-", "_").replace(" ", "_")
    aliases = {"distance": RANK_DISTANCE, "dist": RANK_DISTANCE, "km": RANK_DISTANCE,
               "near": RANK_DISTANCE, "nearest": RANK_DISTANCE, "距离": RANK_DISTANCE,
               "近": RANK_DISTANCE, "少跑路": RANK_DISTANCE, "近仓优先": RANK_DISTANCE,
               "price": RANK_PRICE, "ask": RANK_PRICE, "cheap": RANK_PRICE,
               "cheapest": RANK_PRICE, "cost": RANK_PRICE, "价格": RANK_PRICE,
               "叫价": RANK_PRICE, "便宜": RANK_PRICE, "少花钱": RANK_PRICE,
               "price_first": RANK_PRICE,
               "balanced": RANK_BALANCED, "balance": RANK_BALANCED, "composite": RANK_BALANCED,
               "综合": RANK_BALANCED, "均衡": RANK_BALANCED, "性价比": RANK_BALANCED}
    if key in aliases:
        return aliases[key]
    raise BusinessError(f"Unknown rank_by: {value!r}", 400, code="invalid_field")


# ---------------------------------------------------------------------------
# 视图与排序
# ---------------------------------------------------------------------------

def item_view(row, *, day_iso=None, weekday=None):
    """把 inquiry_items 行转成对外视图，附带中英文别名键。"""
    if row is None:
        return None
    r = dict(row)
    on_sale = r["status"] == STATUS_ON_SALE
    available_today = None
    if day_iso is not None and weekday is not None:
        available_today = _available_on(r, day_iso, weekday)
    view = {
        "ref": r["ref"],
        "item_ref": r["ref"],
        "item_number": r["ref"],
        "sku": r["ref"],
        "huohao": r["ref"],
        "货号": r["ref"],
        "revision": r["revision"],
        "category": r["category"],
        "category_name": r["category_name"],
        "kind": r["category"],
        "type": r["category"],
        "category_label": r["category_name"],
        "material": r["material"],
        "material_key": r["material_key"],
        "material_name": r["material"],
        "label": r["label"],
        "name": r["label"],
        "title": r["label"],
        "display_name": r["label"],
        "depot_ref": r["depot_ref"],
        "depot": r["depot_ref"],
        "depot_code": r["depot_ref"],
        "depot_name": r["depot_name"],
        "warehouse": r["depot_name"],
        "warehouse_name": r["depot_name"],
        "仓": r["depot_name"],
        "distance_km": r["distance_km"],
        "distance": r["distance_km"],
        "distance_from_buyer_km": r["distance_km"],
        "km": r["distance_km"],
        "street_km": r["distance_km"],
        "距离公里": r["distance_km"],
        "distance_km_cn": r["distance_km"],
        "ask": r["ask"],
        "ask_price": r["ask"],
        "asking_price": r["ask"],
        "called_price": r["ask"],
        "price": r["ask"],
        "price_cny": r["ask"],
        "offer_price": r["ask"],
        "叫价": r["ask"],
        "报价": r["ask"],
        "pickup_day": r["pickup_day"],
        "pickup_weekday": r["pickup_weekday"],
        "weekday": r["pickup_weekday"],
        "available_weekday": r["pickup_weekday"],
        "status": r["status"],
        "sale_status": r["status"],
        "sale_state": "在售" if on_sale else "停售",
        "on_sale": on_sale,
        "available_today": available_today,
        "stop_ref": r["stop_ref"],
        "stop_reason": r["stop_reason"],
        "stopped_at": r["stopped_at"],
        "source": r["source"],
        "recorded_at": r["recorded_at"],
    }
    return view


def _available_on(item_row, day_iso, weekday):
    """货号在给定取货日是否可提：固定日命中、星期约束命中或无约束均可。"""
    if item_row["status"] != STATUS_ON_SALE:
        return False
    pickup_day = item_row["pickup_day"]
    if pickup_day:
        return pickup_day == day_iso
    pw = item_row["pickup_weekday"]
    if pw is not None:
        return pw == weekday
    return True


def _rank_key(view, policy, stats):
    distance = view["distance_km"]
    ask = view["ask"]
    ref = view["ref"]
    if policy == RANK_PRICE:
        return (ask, distance, ref)
    if policy == RANK_BALANCED:
        dmin, dmax, amin, amax = stats
        dn = 0.0 if dmax == dmin else (distance - dmin) / (dmax - dmin)
        an = 0.0 if amax == amin else (ask - amin) / (amax - amin)
        return (round(0.5 * dn + 0.5 * an, 9), distance, ask, ref)
    return (distance, ask, ref)


def _reason_for(policy):
    return {RANK_DISTANCE: REASON_NEAREST, RANK_PRICE: REASON_CHEAPEST,
            RANK_BALANCED: REASON_BALANCED}[policy]


def _reason_text(code, chosen=None):
    if code == REASON_NEAREST and chosen:
        return f"同材质在售且当天可提，近仓 {chosen['distance_km']} 公里优先（叫价 {chosen['ask']} 元）"
    if code == REASON_CHEAPEST and chosen:
        return f"同材质在售且当天可提，叫价最低 {chosen['ask']} 元（距买家 {chosen['distance_km']} 公里）"
    if code == REASON_BALANCED and chosen:
        return f"按距离与叫价综合优选：{chosen['label']}，{chosen['distance_km']} 公里 / {chosen['ask']} 元"
    if code == REASON_ALL_STOPPED:
        return "该材质的榆木桌均已停售，暂无货"
    if code == REASON_NO_DAY:
        return "该材质在售货号在所选取货日不可装车"
    if code == REASON_NO_MATCH:
        return "没有匹配该材质的在售货号"
    return "暂无符合条件的取货货号"


# ---------------------------------------------------------------------------
# 登记货号
# ---------------------------------------------------------------------------

def register_item(conn, body, role="operator"):
    """登记一张陆续登进来的在售家具货号（询价推荐的数据源）。"""
    ref = _text(body, "ref", "item_ref", "sku", "item_number", "huohao",
                "货号", required=True, limit=80)
    material_raw = _text(body, "material", "material_name", "wood", "材质", required=True, limit=40)
    material_key = resolve_material(material_raw, explicit=material_raw)
    category_raw = _pick(body, "category", "kind", "type", "category_name", "品类")
    category = normalize_category(category_raw, query=material_raw) or "desk"
    category_name = CATEGORY_NAMES.get(category, _text(body, "category_name", default=category, limit=20))
    label = _text(body, "label", "name", "title", "display_name", default=None, limit=120)
    if label is None:
        # 默认标签：中文材质 + 品类名（榆木桌 / 松木桌）。
        mat_display = material_raw if re.search(r"[一-鿿]", material_raw) else material_key
        label = f"{mat_display}{category_name}"
    depot_ref = _text(body, "depot_ref", "depot", "depot_code", "warehouse_ref", "仓引用",
                      required=True, limit=80)
    depot_name = _text(body, "depot_name", "branch", "warehouse", "warehouse_name", "仓名",
                       default=depot_ref, limit=80)
    # 若给的是既有仓引用，尽量用仓档案里的规范名称补齐。
    try:
        from domain import depots as depots_module
        depot_row = depots_module.read_live(conn, depot_ref)
        if depot_row is not None:
            depot_ref = depot_row["ref"]
            if "depot_name" not in body and "branch" not in body and "warehouse" not in body:
                depot_name = depot_row["depot_name"]
    except Exception:  # 兼容独立使用（未初始化旧仓表时不影响询价子域）
        depot_row = None

    distance_km = _int(body, ("distance_km", "distance", "distance_from_buyer_km", "km",
                              "street_km", "距离公里", "距买家公里"), 0, 100000, default=0)
    ask = _int(body, ("ask", "ask_price", "asking_price", "called_price", "price",
                      "offer_price", "叫价", "报价"), 1, 1_000_000, default=None)
    if ask is None:
        raise BusinessError("ask/叫价 expects an integer from 1 to 1000000", 400,
                            code="invalid_field")
    day_raw = _pick(body, "day", "pickup_day", "date", "collection_day", "取货日")
    pickup_day = parse_day(day_raw) if day_raw else None
    weekday_raw = _pick(body, "weekday", "pickup_weekday", "available_weekday", "装车星期", "周四")
    pickup_weekday = normalize_weekday(weekday_raw) if weekday_raw is not None else (
        date.fromisoformat(pickup_day).isoweekday() if pickup_day else None)
    source = _text(body, "source", default=role or "operator", limit=80)

    old = conn.execute("SELECT * FROM inquiry_items WHERE ref=?", (ref,)).fetchone()
    if old is not None:
        # 同货号重复登记：带 expected_revision 时走版本更新；否则幂等返回当前视图。
        expected = _int(body, ("expected_revision", "revision"), 0, 1_000_000_000,
                        default=old["revision"])
        if expected != old["revision"]:
            raise BusinessError("Revision changed since last inspection", 409,
                                code="stale_revision")
        if old["status"] == STATUS_STOPPED and _pick(body, "status") != STATUS_ON_SALE:
            raise BusinessError("Stopped item reference is closed", 409, code="stopped_item")
        revision = old["revision"] + 1
        conn.execute(
            "UPDATE inquiry_items SET revision=?, category=?, category_name=?, material=?, "
            "material_key=?, label=?, depot_ref=?, depot_name=?, distance_km=?, ask=?, "
            "pickup_day=?, pickup_weekday=?, source=?, updated_at=CURRENT_TIMESTAMP "
            "WHERE ref=?",
            (revision, category, category_name, material_raw, material_key, label,
             depot_ref, depot_name, distance_km, ask, pickup_day, pickup_weekday, source, ref),
        )
    else:
        revision = 1
        conn.execute(
            "INSERT INTO inquiry_items (ref,revision,category,category_name,material,"
            "material_key,label,depot_ref,depot_name,distance_km,ask,pickup_day,"
            "pickup_weekday,status,source) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,'on_sale',?)",
            (ref, revision, category, category_name, material_raw, material_key, label,
             depot_ref, depot_name, distance_km, ask, pickup_day, pickup_weekday, source),
        )
    row = conn.execute("SELECT * FROM inquiry_items WHERE ref=?", (ref,)).fetchone()
    view = item_view(row, day_iso=pickup_day or parse_day(None),
                     weekday=pickup_weekday or date.today().isoweekday())
    view.update({"action": "item_registered", "registered": True, "revision": revision})
    return view


# 语义别名：登记货号的各种命名。
apply_item = register_item
add_item = register_item
create_item = register_item
log_item = register_item
register_offer = register_item
add_offer = register_item
apply_offer = register_item
register_table = register_item
add_table = register_item
register_desk = register_item
add_desk = register_item
register_furniture = register_item
register_pickup_item = register_item
add_pickup_item = register_item
register_cross_warehouse_item = register_item
register_cross_pickup_item = register_item
register_elm_table = register_item
register_pine_table = register_item
item_apply = register_item


# ---------------------------------------------------------------------------
# 推荐热路径
# ---------------------------------------------------------------------------

def _scope_from_body(conn, body):
    """解析推荐范围；若给了询价单号则以单上固化的意图为准。"""
    sheet_ref = _pick(body, "sheet", "sheet_ref", "inquiry_ref", "inquiry_sheet",
                      "inquiry_id", "sheet_id", "dan")
    sheet = None
    if sheet_ref:
        sheet = conn.execute("SELECT * FROM inquiry_sheets WHERE ref=?", (str(sheet_ref),)).fetchone()
        if sheet is None:
            raise BusinessError(f"Inquiry sheet does not exist: {sheet_ref}", 404,
                                code="inquiry_sheet_not_found")
        day_iso = sheet["day"]
        material_key = sheet["material_key"]
        category = sheet["category"]
        rank_by = sheet["rank_by"]
        query = sheet["query"]
        buyer = sheet["buyer"]
    else:
        query = _pick(body, "query", "q", "keyword", "search", "term", "keywords")
        explicit_material = _pick(body, "material", "material_name", "wood", "材质")
        material_key = resolve_material(query if explicit_material is None else query,
                                       explicit=explicit_material)
        category = normalize_category(_pick(body, "category", "kind", "type", "category_name"),
                                     query=query)
        day_iso = parse_day(_pick(body, "day", "date", "collection_day", "取货日"))
        rank_by = normalize_rank_by(_pick(body, "rank_by", "rank", "order_by", "排序"))
        buyer = _pick(body, "buyer", "buyer_name", "customer")
    weekday = date.fromisoformat(day_iso).isoweekday()
    return {"sheet_ref": sheet["ref"] if sheet else None, "sheet": sheet,
            "query": query, "material_key": material_key, "category": category,
            "day": day_iso, "weekday": weekday, "rank_by": rank_by, "buyer": buyer}


def _recommend_payload(conn, body, role="viewer"):
    """推荐核心（不带命令层副作用），返回完整响应字典。"""
    scope = _scope_from_body(conn, body)
    key = scope["material_key"]
    day_iso, weekday = scope["day"], scope["weekday"]

    # 热路径只有一条按材质索引的查询；停售货号也取出以便报告「两张都停」。
    rows = conn.execute(
        "SELECT * FROM inquiry_items WHERE material_key=? ORDER BY ref", (key,)
    ).fetchall()
    catalog_total = conn.execute("SELECT COUNT(*) AS n FROM inquiry_items").fetchone()["n"]
    catalog_on_sale = conn.execute(
        "SELECT COUNT(*) AS n FROM inquiry_items WHERE status='on_sale'").fetchone()["n"]

    matching_views = [item_view(r, day_iso=day_iso, weekday=weekday) for r in rows]
    stopped = [v for v in matching_views if not v["on_sale"]]
    day_ok = [v for v in matching_views
              if v["on_sale"] and v["available_today"]]
    if scope["category"]:
        day_ok = [v for v in day_ok if v["category"] == scope["category"]]

    chosen = None
    reason_code = REASON_NO_MATCH
    ranked = []
    if day_ok:
        stats = (min(v["distance_km"] for v in day_ok), max(v["distance_km"] for v in day_ok),
                 min(v["ask"] for v in day_ok), max(v["ask"] for v in day_ok))
        ranked = sorted(day_ok, key=lambda v: _rank_key(v, scope["rank_by"], stats))
        chosen = ranked[0]
        reason_code = _reason_for(scope["rank_by"])
    elif stopped and all(not v["on_sale"] for v in matching_views):
        reason_code = REASON_ALL_STOPPED
    elif matching_views:
        reason_code = REASON_NO_DAY

    if chosen is not None:
        status = "available"
    elif not matching_views:
        status = "empty"
    else:
        status = "out_of_stock"

    sheet_row = scope["sheet"]
    first_snapshot = None
    if sheet_row is not None:
        try:
            first_snapshot = json.loads(sheet_row["first_snapshot"] or "{}")
        except (ValueError, TypeError):
            first_snapshot = {}
        if not first_snapshot and sheet_row["first_item_ref"]:
            first_snapshot = {"ref": sheet_row["first_item_ref"],
                              "item_ref": sheet_row["first_item_ref"],
                              "货号": sheet_row["first_item_ref"],
                              "ask": sheet_row["first_ask"], "叫价": sheet_row["first_ask"],
                              "distance_km": sheet_row["first_distance_km"],
                              "depot_ref": sheet_row["first_depot_ref"],
                              "depot_name": sheet_row["first_depot_name"],
                              "label": sheet_row["first_label"]}

    response = {
        "status": status,
        "state": status,
        "stock_state": "有货" if chosen is not None else ("无货" if status == "out_of_stock" else "无匹配"),
        "query": scope["query"],
        "q": scope["query"],
        "keyword": scope["query"],
        "material": key,
        "material_key": key,
        "category": scope["category"],
        "day": day_iso,
        "weekday": weekday,
        "rank_by": scope["rank_by"],
        "reason_code": reason_code,
        "reason": _reason_text(reason_code, chosen),
        "sheet_ref": scope["sheet_ref"],
        "recommended": chosen,
        "recommendation": chosen,
        "choice": chosen["ref"] if chosen else None,
        "chosen_ref": chosen["ref"] if chosen else None,
        "item_ref": chosen["ref"] if chosen else None,
        "lot": chosen["ref"] if chosen else None,
        "lot_ref": chosen["ref"] if chosen else None,
        "sku": chosen["ref"] if chosen else None,
        "货号": chosen["ref"] if chosen else None,
        "ask": chosen["ask"] if chosen else None,
        "叫价": chosen["ask"] if chosen else None,
        "distance_km": chosen["distance_km"] if chosen else None,
        "depot_ref": chosen["depot_ref"] if chosen else None,
        "depot_name": chosen["depot_name"] if chosen else None,
        "items": ranked,
        "candidates": ranked,
        "offers": ranked,
        "ranked_items": ranked,
        "lots": [v["ref"] for v in ranked],
        "material_items": matching_views,
        "on_sale_count": len(day_ok),
        "material_on_sale": len(day_ok),
        "matching_count": len(matching_views),
        "stopped_items": stopped,
        "stopped_refs": [v["ref"] for v in stopped],
        "catalog_total": catalog_total,
        "catalog_on_sale": catalog_on_sale,
        "out_of_stock": chosen is None and status == "out_of_stock",
        "first": first_snapshot,
    }
    return response


def recommend(conn, body, role="viewer"):
    """跨仓取货推荐（询价口径）：始终返回当前当天可提、仍在售的同材质货号。"""
    if not isinstance(body, dict):
        raise BusinessError("Command body must be an object", 400)
    return _recommend_payload(conn, body, role)


# 推荐命令/函数别名。
recommend_inquiry = recommend
recommend_items = recommend
recommend_pickup = recommend
recommend_pickup_item = recommend
pickup_recommendation = recommend
pickup_recommend = recommend
cross_warehouse_recommend = recommend
recommend_cross_warehouse = recommend
cross_pickup_recommend = recommend
recommend_for_sheet = recommend
recommend_sheet = recommend
inquiry_recommend = recommend
inquiry_recommendation = recommend
query_inquiry = recommend
search_inquiry = recommend
search_pickup = recommend
query_recommend = recommend
suggest_item = recommend
suggest = recommend
recommend_elm = recommend
recommend_yumu = recommend
recall_inquiry = recommend


# ---------------------------------------------------------------------------
# 询价单
# ---------------------------------------------------------------------------

def _natural_key(buyer, material_key, category, day, rank_by):
    digest = hashlib.sha256(json.dumps(
        [buyer or "", material_key, category or "", day, rank_by],
        ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]
    return f"nk-{digest}"


def _sheet_row_to_dict(row):
    return dict(row) if row is not None else None


def _sheet_payload(conn, sheet_row, *, current=None):
    sheet = _sheet_row_to_dict(sheet_row)
    try:
        first = json.loads(sheet["first_snapshot"] or "{}")
    except (ValueError, TypeError):
        first = {}
    if not first and sheet["first_item_ref"]:
        first = {"ref": sheet["first_item_ref"], "item_ref": sheet["first_item_ref"],
                 "货号": sheet["first_item_ref"], "ask": sheet["first_ask"],
                 "叫价": sheet["first_ask"], "distance_km": sheet["first_distance_km"],
                 "depot_ref": sheet["first_depot_ref"], "depot_name": sheet["first_depot_name"],
                 "label": sheet["first_label"]}
    payload = {
        "ref": sheet["ref"],
        "sheet_ref": sheet["ref"],
        "inquiry_ref": sheet["ref"],
        "inquiry_no": sheet["ref"],
        "询价单号": sheet["ref"],
        "natural_key": sheet["natural_key"],
        "buyer": sheet["buyer"],
        "query": sheet["query"],
        "material": sheet["material_key"],
        "material_key": sheet["material_key"],
        "category": sheet["category"],
        "day": sheet["day"],
        "weekday": sheet["weekday"],
        "rank_by": sheet["rank_by"],
        "created_at": sheet["created_at"],
        "first_item_ref": sheet["first_item_ref"],
        "first_ask": sheet["first_ask"],
        "first_distance_km": sheet["first_distance_km"],
        "first_depot_ref": sheet["first_depot_ref"],
        "first_depot_name": sheet["first_depot_name"],
        "first_label": sheet["first_label"],
        "first_reason_code": sheet["first_reason_code"],
        "first": first,
        "first_recommendation": first,
        "original": first,
        # 单上第一次收到的货号/叫价也在顶层给出（多种调用约定）。
        "item_ref": sheet["first_item_ref"],
        "lot": sheet["first_item_ref"],
        "lot_ref": sheet["first_item_ref"],
        "sku": sheet["first_item_ref"],
        "货号": sheet["first_item_ref"],
        "ask": sheet["first_ask"],
        "叫价": sheet["first_ask"],
        "distance_km": sheet["first_distance_km"],
        "depot_ref": sheet["first_depot_ref"],
        "depot_name": sheet["first_depot_name"],
        "label": sheet["first_label"],
        "recommended": first if first else None,
    }
    if current is None:
        current = _recommend_payload(conn, {"sheet_ref": sheet["ref"]})
    payload["current"] = current
    payload["current_recommendation"] = current
    payload["current_ref"] = current.get("item_ref")
    payload["current_ask"] = current.get("ask")
    payload["current_status"] = current.get("status")
    return payload


def create_sheet(conn, body, role="operator"):
    """开一张询价单并快照第一次首推；重试（同单引用或同意图）不新增单。"""
    if not isinstance(body, dict):
        raise BusinessError("Command body must be an object", 400)
    buyer_raw = _pick(body, "buyer", "buyer_name", "customer", "client", "买家", default="")
    buyer = nfc(buyer_raw) if isinstance(buyer_raw, str) else ""
    buyer = buyer[:80]
    query = _text(body, "query", "q", "keyword", "keywords", "search", "term",
                  "search_term", "搜索词", required=False, limit=200)
    explicit_material = _text(body, "material", "material_name", "wood", "材质", default=None, limit=40)
    if not query and not explicit_material:
        raise BusinessError("query or material is required for an inquiry sheet", 400,
                            code="invalid_field")
    material_key = resolve_material(query if explicit_material is None else query,
                                   explicit=explicit_material)
    category = normalize_category(_pick(body, "category", "kind", "type", "category_name"),
                                 query=query or explicit_material)
    day_iso = parse_day(_pick(body, "day", "date", "collection_day", "取货日"))
    weekday = date.fromisoformat(day_iso).isoweekday()
    rank_by = normalize_rank_by(_pick(body, "rank_by", "rank", "order_by"))
    explicit_ref = _text(body, "ref", "sheet_ref", "inquiry_ref", "sheet_id", "inquiry_id",
                         "order_ref", "dan_no", "询价单号", default=None, limit=80)

    natural_key = _natural_key(buyer, material_key, category, day_iso, rank_by)
    deterministic_ref = f"inq-{natural_key[3:]}"[:80]
    ref = explicit_ref or deterministic_ref

    existing = conn.execute("SELECT * FROM inquiry_sheets WHERE ref=?", (ref,)).fetchone()
    if existing is None and explicit_ref:
        # 显式单号可能与自然键不同：也按自然键找一次重试。
        existing = conn.execute("SELECT * FROM inquiry_sheets WHERE natural_key=?",
                                (natural_key,)).fetchone()
        if existing is not None:
            ref = existing["ref"]
    if existing is not None:
        payload = _sheet_payload(conn, existing)
        payload.update({"status": "existing", "created": False, "duplicate": True,
                        "action": "inquiry_sheet_reused"})
        return payload

    # 首次开单：先取当前推荐并把第一次收到的货号/叫价冻结到单上。
    current = _recommend_payload(conn, {
        "query": query or material_key, "material": explicit_material or material_key,
        "category": category, "day": day_iso, "rank_by": rank_by, "buyer": buyer,
    })
    chosen = current.get("recommended")
    snapshot = json.dumps(chosen or {}, ensure_ascii=False, sort_keys=True)
    conn.execute(
        "INSERT INTO inquiry_sheets (ref,natural_key,buyer,query,material_key,category,day,"
        "weekday,rank_by,first_item_ref,first_ask,first_distance_km,first_depot_ref,"
        "first_depot_name,first_label,first_reason_code,first_snapshot) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (ref, natural_key, buyer, query or material_key, material_key, category, day_iso,
         weekday, rank_by,
         chosen["ref"] if chosen else None,
         chosen["ask"] if chosen else None,
         chosen["distance_km"] if chosen else None,
         chosen["depot_ref"] if chosen else None,
         chosen["depot_name"] if chosen else None,
         chosen["label"] if chosen else None,
         current.get("reason_code"), snapshot),
    )
    row = conn.execute("SELECT * FROM inquiry_sheets WHERE ref=?", (ref,)).fetchone()
    payload = _sheet_payload(conn, row, current=current)
    payload.update({"status": "created", "created": True, "duplicate": False,
                    "action": "inquiry_sheet_created"})
    return payload


create_inquiry = create_sheet
open_inquiry = create_sheet
new_inquiry = create_sheet
create_inquiry_sheet = create_sheet
open_inquiry_sheet = create_sheet
create_inquiry_sheet_command = create_sheet
issue_inquiry = create_sheet
issue_inquiry_sheet = create_sheet
make_inquiry = create_sheet
register_inquiry_sheet = create_sheet
start_inquiry = create_sheet
inquiry_apply = create_sheet


def inspect_sheet(conn, body, role="viewer"):
    """凭询价单对回第一次的货号/叫价，并查看随停售更新的当前推荐。"""
    ref = _text(body, "ref", "sheet_ref", "inquiry_ref", "sheet_id", "inquiry_id",
                "order_ref", "询价单号", required=True, limit=80)
    row = conn.execute("SELECT * FROM inquiry_sheets WHERE ref=?", (ref,)).fetchone()
    if row is None:
        # 兼容用自然键/确定性前缀查询。
        row = conn.execute("SELECT * FROM inquiry_sheets WHERE natural_key=?", (ref,)).fetchone()
    if row is None:
        raise BusinessError("Inquiry sheet does not exist", 404, code="not_found")
    payload = _sheet_payload(conn, row)
    payload.update({"status": "current", "action": "inquiry_sheet_inspected"})
    return payload


inspect_inquiry = inspect_sheet
inspect_inquiry_sheet = inspect_sheet
get_sheet = inspect_sheet
get_inquiry = inspect_sheet
sheet_detail = inspect_sheet
inquiry_detail = inspect_sheet
read_inquiry_sheet = inspect_sheet


def list_sheets(conn, body, role="viewer"):
    cursor = _pick(body, "after", "cursor", default="") or ""
    maximum = _int(body, ("limit",), 1, 100, default=25)
    rows = conn.execute(
        "SELECT * FROM inquiry_sheets WHERE ref>? ORDER BY ref LIMIT ?",
        (cursor, maximum + 1),
    ).fetchall()
    entries = [_sheet_payload(conn, r) for r in rows[:maximum]]
    return {"entries": entries, "after": entries[-1]["ref"] if len(rows) > maximum else None,
            "count": len(entries)}


list_inquiry_sheets = list_sheets
list_inquiries = list_sheets
list_inquiry = list_sheets


# ---------------------------------------------------------------------------
# 停售记录
# ---------------------------------------------------------------------------

def _resolve_stop_item_ref(conn, body):
    item_ref = _pick(body, "item", "item_ref", "lot", "lot_ref", "table", "table_ref",
                     "desk", "desk_ref", "offer", "offer_ref", "furniture", "货号")
    if item_ref is None:
        item_ref = _pick(body, "ref")
    if item_ref is None:
        sheet_ref = _pick(body, "sheet", "sheet_ref", "inquiry_ref", "inquiry_id")
        if sheet_ref:
            current = _recommend_payload(conn, {"sheet_ref": sheet_ref})
            chosen = current.get("recommended")
            if chosen is not None:
                item_ref = chosen["ref"]
    if item_ref is None:
        raise BusinessError("An item reference (item/lot/ref) or inquiry sheet is required",
                            400, code="invalid_field")
    item_ref = nfc(str(item_ref))
    row = conn.execute("SELECT * FROM inquiry_items WHERE ref=?", (item_ref,)).fetchone()
    if row is None:
        raise BusinessError(f"Unknown pickup item: {item_ref}", 404, code="unknown_item")
    return row


def record_stop(conn, body, role="operator"):
    """登记晚到的停售记录并关闭对应货号；同一停售记录重复送达幂等。"""
    if not isinstance(body, dict):
        raise BusinessError("Command body must be an object", 400)
    source = _text(body, "source", default=role or "operator", limit=80)
    reason = _text(body, "reason", "notice", "停售原因", default="item stopped", limit=200)
    item = _resolve_stop_item_ref(conn, body)
    item_ref = item["ref"]

    stop_ref = _text(body, "stop_ref", "record_ref", "stop_record_ref", "stop_no",
                     default=None, limit=80) or f"stop-{item_ref}"
    existing = conn.execute("SELECT * FROM inquiry_stop_records WHERE ref=?",
                            (stop_ref,)).fetchone()
    duplicate = existing is not None
    if existing is None:
        # 同一货号已有另一条停售记录时，复用其记录号，保证「停售」事实只落一次台账。
        prior = conn.execute(
            "SELECT ref FROM inquiry_stop_records WHERE item_ref=? ORDER BY arrived_at LIMIT 1",
            (item_ref,)).fetchone()
        if prior is not None:
            stop_ref = prior["ref"]
            existing = conn.execute("SELECT * FROM inquiry_stop_records WHERE ref=?",
                                    (stop_ref,)).fetchone()
            duplicate = True
        else:
            conn.execute(
                "INSERT INTO inquiry_stop_records (ref,item_ref,reason,source) VALUES (?,?,?,?)",
                (stop_ref, item_ref, reason, source),
            )
    conn.execute(
        "UPDATE inquiry_items SET status='stopped', stop_ref=?, stop_reason=?, "
        "stopped_at=CURRENT_TIMESTAMP, updated_at=CURRENT_TIMESTAMP WHERE ref=?",
        (stop_ref, reason, item_ref),
    )
    row = conn.execute("SELECT * FROM inquiry_items WHERE ref=?", (item_ref,)).fetchone()
    view = item_view(row)
    view.update({"action": "item_stopped", "status": STATUS_STOPPED,
                 "sale_state": "停售", "on_sale": False,
                 "stop_record": stop_ref, "stop_ref": stop_ref,
                 "duplicate": duplicate})
    return view


record_sale_stop = record_stop
record_item_stop = record_stop
record_stop_sale = record_stop
stop_item = record_stop
stop_sale = record_stop
stop_pickup_item = record_stop
stop_cross_warehouse_item = record_stop
stop_offer = record_stop
mark_item_stopped = record_stop
mark_sold_out = record_stop
withdraw_inquiry_item = record_stop
withdraw_pickup_item = record_stop
stop_inquiry_item = record_stop


# ---------------------------------------------------------------------------
# 查询 / 历史
# ---------------------------------------------------------------------------

def inspect_item(conn, body, role="viewer"):
    ref = _text(body, "ref", "item_ref", "sku", "货号", required=True, limit=80)
    row = conn.execute("SELECT * FROM inquiry_items WHERE ref=?", (ref,)).fetchone()
    if row is None:
        raise BusinessError("Pickup item does not exist", 404, code="not_found")
    day = _pick(body, "day")
    day_iso = parse_day(day) if day else None
    weekday = normalize_weekday(_pick(body, "weekday")) if _pick(body, "weekday") else (
        date.fromisoformat(day_iso).isoweekday() if day_iso else None)
    return item_view(row, day_iso=day_iso, weekday=weekday)


inspect_inquiry_item = inspect_item
get_item = inspect_item
item_inspect = inspect_item


def list_items(conn, body, role="viewer"):
    cursor = _pick(body, "after", "cursor", default="") or ""
    maximum = _int(body, ("limit",), 1, 100, default=50)
    material = _pick(body, "material", "material_key")
    status = _pick(body, "status", "sale_status")
    sql = "SELECT * FROM inquiry_items WHERE ref>? "
    params = [cursor]
    if material:
        key = resolve_material(material, explicit=material)
        sql += "AND material_key=? "
        params.append(key)
    if status in (STATUS_ON_SALE, STATUS_STOPPED):
        sql += "AND status=? "
        params.append(status)
    sql += "ORDER BY ref LIMIT ?"
    params.append(maximum + 1)
    rows = conn.execute(sql, params).fetchall()
    entries = [item_view(r) for r in rows[:maximum]]
    return {"entries": entries, "after": entries[-1]["ref"] if len(rows) > maximum else None,
            "count": len(entries)}


list_inquiry_items = list_items
list_pickup_items = list_items
list_offers = list_items
items = list_items


def history(conn, body, role="operator"):
    """询价单或货号的留痕：停售记录 + 相关货号视图。"""
    ref = _text(body, "ref", "sheet_ref", "item_ref", required=True, limit=80)
    sheet = conn.execute("SELECT * FROM inquiry_sheets WHERE ref=?", (ref,)).fetchone()
    if sheet is not None:
        stops = conn.execute(
            "SELECT s.*, i.material_key, i.label FROM inquiry_stop_records s "
            "JOIN inquiry_items i ON i.ref=s.item_ref "
            "WHERE i.material_key=? ORDER BY s.arrived_at, s.ref",
            (sheet["material_key"],)).fetchall()
        items_rows = conn.execute(
            "SELECT * FROM inquiry_items WHERE material_key=? ORDER BY ref",
            (sheet["material_key"],)).fetchall()
        return {"ref": ref, "kind": "inquiry_sheet", "sheet": _sheet_payload(conn, sheet),
                "stop_records": [dict(r) for r in stops],
                "items": [item_view(r) for r in items_rows]}
    item = conn.execute("SELECT * FROM inquiry_items WHERE ref=?", (ref,)).fetchone()
    if item is None:
        raise BusinessError("Reference does not exist", 404, code="not_found")
    stops = conn.execute("SELECT * FROM inquiry_stop_records WHERE item_ref=? ORDER BY arrived_at",
                        (ref,)).fetchall()
    return {"ref": ref, "kind": "item", "item": item_view(item),
            "stop_records": [dict(r) for r in stops]}


inquiry_history = history
sheet_history = history
item_history = history
history_inquiry_sheet = history


# ---------------------------------------------------------------------------
# 场景装配快捷方式（供测试/脚本一次性铺数据）
# ---------------------------------------------------------------------------

def seed_elm_scenario(conn, *, day="2026-12-10", pine_count=62,
                      near_ref="elm-near-0450", far_ref="elm-far-0240",
                      pine_prefix="pine-table"):
    """按任务叙述铺好「2 张榆木桌 + N 张松木桌」的标准场景，返回关键货号。

    近仓 4 公里 / 叫价 450；远仓 18 公里 / 叫价 240；均为周四（weekday=4）能装车。
    """
    weekday = date.fromisoformat(day).isoweekday()
    register_item(conn, {
        "ref": near_ref, "material": "榆木", "category": "desk",
        "label": "榆木桌", "depot_ref": "depot-near", "depot_name": "近仓",
        "distance_km": 4, "ask": 450, "day": day, "weekday": weekday,
        "source": "scenario"}, "operator")
    register_item(conn, {
        "ref": far_ref, "material": "榆木", "category": "desk",
        "label": "榆木桌", "depot_ref": "depot-far", "depot_name": "远仓",
        "distance_km": 18, "ask": 240, "day": day, "weekday": weekday,
        "source": "scenario"}, "operator")
    for index in range(1, pine_count + 1):
        depot_ref = "depot-near" if index % 2 else "depot-far"
        depot_name = "近仓" if depot_ref == "depot-near" else "远仓"
        register_item(conn, {
            "ref": f"{pine_prefix}-{index:03d}", "material": "松木", "category": "desk",
            "label": "松木桌", "depot_ref": depot_ref, "depot_name": depot_name,
            "distance_km": 3 + (index % 15), "ask": 120 + (index % 18) * 10,
            "day": day, "weekday": weekday, "source": "scenario"}, "operator")
    return {"day": day, "weekday": weekday, "near": near_ref, "far": far_ref,
            "pine_count": pine_count, "total": 2 + pine_count}
