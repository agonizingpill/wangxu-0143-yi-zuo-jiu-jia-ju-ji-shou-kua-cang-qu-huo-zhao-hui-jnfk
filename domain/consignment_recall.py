"""Recall furniture across depots and reserve one currently fulfilable pickup."""
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
import re

from domain import agreements, calendar_slots, depots, lots, pickups
from domain.contract import require_int, require_text
from runtime.errors import BusinessError


@dataclass(frozen=True)
class Candidate:
    lot: dict
    agreement: dict
    depot: dict
    slot: dict
    checkout: dict


def eligibility(conn, ref, day):
    station = pickups.read_live(conn,ref)
    if station is None or not station['in_door']:
        return None
    lot = lots.read_live(conn,station['lots_ref'])
    contract = agreements.read_live(conn,lot['agreements_ref'])
    depot = depots.read_live(conn,contract['depots_ref'])
    slot = calendar_slots.read_live(conn,station['calendar_slots_ref'])
    if slot['depots_ref'] != depot['ref'] or slot['weekday'] != day.isoweekday() or not contract['sale_allowed']:
        return None
    if conn.execute('SELECT 1 FROM blocked_furniture WHERE lot=?',(lot['ref'],)).fetchone():
        return None
    return Candidate(lot,contract,depot,slot,station)


def active_reservation(conn, lot):
    return conn.execute('SELECT * FROM collection_permits WHERE lot=? AND canceled=0',(lot,)).fetchone()


_CJK_RUN = re.compile(r'[一-鿿]+')
_CATEGORY_TAIL = re.compile(r'(桌子|书桌|写字桌|办公桌|电脑桌|餐桌|方桌|圆桌|木桌|桌|长凳|凳子|板凳|凳|椅子|餐椅|椅|书柜|衣柜|柜子|柜|书架|置物架|架子|架|木床|床|沙发|家具)$')


def cjk_query_terms(term):
    """提取中文查询词中的材质片段，并剥掉结尾品类字（「榆木桌」→「榆木」）。"""
    runs = _CJK_RUN.findall(term or '')
    cores = []
    for run in runs:
        core = _CATEGORY_TAIL.sub('', run) or run
        if core and core not in cores:
            cores.append(core)
        if run and run not in cores:
            cores.append(run)
    return cores


def bulk_eligibility(conn, day):
    """Set-based equivalent of :func:`eligibility` for the recommendation hot path.

    One join walks the pinned revision chain
    (station -> lot -> agreement -> depot -> weekday window) so that dozens of
    registered lots do not turn the 40-call latency gate into N+1 reads.
    Returns ``Candidate`` objects ordered by station reference (same first-wins
    semantics as looping ``pickups_current ORDER BY ref``).
    """
    rows = conn.execute(
        """
        SELECT r.ref AS station_ref, r.revision AS station_revision, r.team,
               r.safe_cm, r.max_weight_kg, r.handling, r.in_door,
               r.lots_ref AS lot_ref, r.lots_revision AS lot_pin,
               r.calendar_slots_ref AS slot_ref, r.calendar_slots_revision AS slot_pin,
               l.revision AS lot_revision, l.category, l.material, l.length_cm,
               l.depth_cm, l.ask, l.transfer_width, l.label,
               l.agreements_ref AS agreement_ref, l.agreements_revision AS agreement_pin,
               a.revision AS agreement_revision, a.client, a.minimum_price,
               a.sale_allowed, a.agreement_state, a.venue,
               a.depots_ref AS depot_ref, a.depots_revision AS depot_pin,
               d.revision AS depot_revision, d.branch, d.street_km, d.gate_cm,
               d.vehicle_class, d.depot_name,
               s.revision AS slot_revision, s.weekday, s.opening, s.finish,
               s.slots AS slot_slots, s.window_size, s.booking_kind,
               s.depots_ref AS slot_depot_ref, s.depots_revision AS slot_depot_pin
        FROM pickups_current r
        JOIN lots_current l
          ON l.ref = r.lots_ref AND l.revision = r.lots_revision AND l.withdrawn = 0
        JOIN agreements_current a
          ON a.ref = l.agreements_ref AND a.revision = l.agreements_revision
         AND a.withdrawn = 0 AND a.sale_allowed = 1
        JOIN depots_current d
          ON d.ref = a.depots_ref AND d.revision = a.depots_revision AND d.withdrawn = 0
        JOIN calendar_slots_current s
          ON s.ref = r.calendar_slots_ref AND s.revision = r.calendar_slots_revision
         AND s.withdrawn = 0 AND s.depots_ref = d.ref
         AND s.depots_revision = d.revision
        WHERE r.withdrawn = 0 AND r.in_door = 1 AND s.weekday = ?
          AND NOT EXISTS (SELECT 1 FROM blocked_furniture b WHERE b.lot = l.ref)
        ORDER BY r.ref
        """,
        (day.isoweekday(),),
    ).fetchall()
    candidates = []
    for row in rows:
        lot = {"ref": row["lot_ref"], "revision": row["lot_revision"],
               "category": row["category"], "material": row["material"],
               "length_cm": row["length_cm"], "depth_cm": row["depth_cm"],
               "ask": row["ask"], "transfer_width": row["transfer_width"],
               "label": row["label"], "agreements_ref": row["agreement_ref"],
               "agreements_revision": row["agreement_pin"]}
        contract = {"ref": row["agreement_ref"], "revision": row["agreement_revision"],
                    "client": row["client"], "minimum_price": row["minimum_price"],
                    "sale_allowed": row["sale_allowed"], "agreement_state": row["agreement_state"],
                    "venue": row["venue"], "depots_ref": row["depot_ref"],
                    "depots_revision": row["depot_pin"]}
        depot = {"ref": row["depot_ref"], "revision": row["depot_revision"],
                 "branch": row["branch"], "street_km": row["street_km"],
                 "gate_cm": row["gate_cm"], "vehicle_class": row["vehicle_class"],
                 "depot_name": row["depot_name"]}
        slot = {"ref": row["slot_ref"], "revision": row["slot_revision"],
                "weekday": row["weekday"], "opening": row["opening"],
                "finish": row["finish"], "slots": row["slot_slots"],
                "window_size": row["window_size"], "booking_kind": row["booking_kind"],
                "depots_ref": row["slot_depot_ref"], "depots_revision": row["slot_depot_pin"]}
        checkout = {"ref": row["station_ref"], "revision": row["station_revision"],
                    "team": row["team"], "safe_cm": row["safe_cm"],
                    "max_weight_kg": row["max_weight_kg"], "handling": row["handling"],
                    "in_door": row["in_door"], "lots_ref": row["lot_ref"],
                    "lots_revision": row["lot_pin"], "calendar_slots_ref": row["slot_ref"],
                    "calendar_slots_revision": row["slot_pin"]}
        candidates.append(Candidate(lot, contract, depot, slot, checkout))
    return candidates


def weights(options, tag, width, radius):
    profile = []
    capacity = []
    for item in options:
        terms = set(re.findall('[a-z0-9]+',item.lot['label'].casefold()))
        hit = len(terms & tag)
        size = item.lot['transfer_width']
        if hit:
            profile.append((hit,item.lot['ref']))
        if size <= width:
            capacity.append((size,item.lot['ref']))
    total = {}
    for route, matches in [('category',profile),('fit',capacity)]:
        for rank, (_, identity) in enumerate(sorted(matches,key=lambda row:(-row[0],row[1])),start=1):
            score, evidence = total.get(identity,(0,[]))
            total[identity] = (score+1/(15+rank),evidence+[route])
    return total


def cjk_relevance(options, cjk_terms):
    """中文材质查询的命中数：「榆木」必须命中材质/标签里的榆木，松木不得顶替。"""
    if not cjk_terms:
        return {}
    result = {}
    for item in options:
        haystack = f"{item.lot.get('material','')} {item.lot.get('category','')} {item.lot['label']}".casefold()
        result[item.lot['ref']] = sum(1 for core in cjk_terms if core and core in haystack)
    return result


def query(conn, body, role):
    term = require_text(body,'query').casefold()
    tokens = set(re.findall('[a-z0-9]+',term))
    cjk_terms = cjk_query_terms(term)
    width = require_int(body,'vehicle_width_cm',1,800)
    radius = require_int(body,'radius_km',1,2000,default=30)
    raw_day = require_text(body,'day',limit=10)
    try:
        day = date.fromisoformat(raw_day)
    except ValueError:
        return {'status':'needs_review','reason':'invalid_collection_day','lots':[]}
    reserved = {row['lot'] for row in conn.execute(
        'SELECT lot FROM collection_permits WHERE canceled=0').fetchall()}
    matches = {}
    for item in bulk_eligibility(conn, day):
        if item.depot['street_km']>radius or item.lot['transfer_width']>width:
            continue
        if item.lot['ref'] in reserved:
            continue
        matches.setdefault(item.lot['ref'],item)
    scores = weights(matches.values(),tokens,width,radius)
    relevance = cjk_relevance(matches.values(), cjk_terms)
    if cjk_terms:
        # 中文材质检索：同材质候选永远排在干扰材质之前；材质内按仓距、融合分、货号。
        order = sorted(scores, key=lambda key: (
            -relevance.get(key, 0), matches[key].depot['street_km'],
            -scores[key][0], key))
    else:
        order = sorted(scores,key=lambda key:(-scores[key][0],matches[key].depot['street_km'],key))
    return {'status':'available' if order else 'empty','lots':[
        {'lot': key,'handoff': matches[key].checkout['ref'],'depot':matches[key].depot['depot_name'],
         'required_width':matches[key].lot['transfer_width'],'routes':scores[key][1],
         'revisions':[matches[key].agreement['revision'],matches[key].lot['revision'],matches[key].slot['revision']]}
        for key in order[:20]]}


def reserve(conn,body,role):
    checkout = require_text(body,'handoff',limit=80)
    buyer = require_text(body,'buyer',limit=80)
    seen = require_int(body,'lot_revision',1,1_000_000_000)
    width = require_int(body,'vehicle_width_cm',1,800)
    try:
        day = date.fromisoformat(require_text(body,'day',limit=10))
    except ValueError:
        raise BusinessError('Enter a collection calendar day',400,code='invalid_collect_day') from None
    found = eligibility(conn,checkout,day)
    if found is None or found.lot['revision'] != seen or found.lot['transfer_width'] > width:
        raise BusinessError('Recall view no longer satisfies pickup requirements',code='stale_fulfillment')
    lot = found.lot['ref']
    prior = active_reservation(conn,lot)
    if prior:
        if (prior['holder'],prior['day'],prior['handoff'],prior['lot_revision']) != (buyer,day.isoformat(),checkout,seen):
            raise BusinessError('Another buyer has reserved this pickup',code='reserved')
        return {'status':'reserved','permit':prior['permit'],'lot':lot}
    count = conn.execute('SELECT count(*) FROM collection_permits WHERE day=? AND calendar=? AND canceled=0',
                         (day.isoformat(),found.slot['ref'])).fetchone()[0]
    if count >= found.slot['slots']:
        raise BusinessError('No staffed collection slot remains',code='pickup_capacity')
    begin = sha256(f'{checkout}\0{buyer}\0{seen}\0{day}'.encode()).hexdigest()[:24]
    conn.execute('INSERT INTO collection_permits VALUES(?,?,?,?,?,?,?,0)',
                 (begin,lot,buyer,day.isoformat(),checkout,seen,found.slot['ref']))
    return {'status':'reserved','permit':begin,'lot':lot}


def block(conn,body,role):
    lot = require_text(body,'lot',limit=80)
    notice = require_text(body,'notice',limit=80)
    if lots.read_live(conn,lot) is None:
        raise BusinessError('No current lot for blocked notice',code='unknown_lot')
    conn.execute('INSERT OR IGNORE INTO blocked_furniture VALUES(?,?)',(lot,notice))
    canceled = conn.execute('UPDATE collection_permits SET canceled=1 WHERE lot=? AND canceled=0',(lot,)).rowcount
    return {'status':'sale_blocked','lot':lot,'revoked_permits':canceled}


def verify(conn,body,role):
    ref = require_text(body,'permit',limit=24)
    prior = conn.execute('SELECT * FROM collection_permits WHERE permit=?',(ref,)).fetchone()
    if prior is None or prior['canceled']:
        return {'status':'invalid','reason':'permit_missing_or_revoked'}
    item = eligibility(conn,prior['handoff'],date.fromisoformat(prior['day']))
    if item is None or item.lot['revision'] != prior['lot_revision']:
        return {'status':'invalid','reason':'source_revised'}
    return {'status':'collectable','depot':item.depot['depot_name'],'day':prior['day'],'door_width':item.checkout['safe_cm']}
