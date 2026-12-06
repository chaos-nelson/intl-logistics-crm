#!/usr/bin/env python3
"""为存量演示客户补全“货代业务画像”数据（一次性、可重复执行）。

背景：v2.0.0 把 customers 表从通用销售模型升级为美线货代模型，旧库里的
lane / pol / pod / 箱型 / 船司 / 月均货量 / 月均毛利等字段迁移后为空。
本脚本只针对**演示数据**做补齐，便于在既有演示库上直接查看新版页面效果：

* 只填充空值（lane IS NULL 或 lane=''），已有业务数据永远不会被覆盖；
* 报价 / 出货记录只在该客户尚无任何记录时生成；
* 可重复执行，第二次执行不会产生任何变更。

用法：
    python3 scripts/backfill_freight_demo.py [--db data/crm.db] [--dry-run]
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from datetime import date, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# 城市 → 航线 / 目的港（美线实操口径：美西、美东、美中内陆点、加墨）
CITY_ROUTE = {
    "Los Angeles": ("美西", "上海", "Los Angeles"),
    "Long Beach": ("美西", "宁波", "Long Beach"),
    "San Francisco": ("美西", "上海", "Oakland"),
    "Oakland": ("美西", "盐田", "Oakland"),
    "Seattle": ("美西", "宁波", "Seattle"),
    "Portland": ("美西", "上海", "Seattle"),
    "Tacoma": ("美西", "盐田", "Tacoma"),
    "Ontario, CA": ("美西", "深圳", "Long Beach"),
    "El Monte": ("美西", "深圳", "Los Angeles"),
    "San Jose": ("美西", "上海", "Oakland"),
    "Irvine": ("美西", "宁波", "Los Angeles"),
    "Riverside": ("美西", "深圳", "Long Beach"),
    "Las Vegas": ("美西", "上海", "Long Beach"),
    "Phoenix": ("美西", "宁波", "Los Angeles"),
    "Denver": ("美中", "上海", "Long Beach"),
    "Newark": ("美东", "上海", "New York"),
    "New York": ("美东", "深圳", "New York"),
    "Brooklyn": ("美东", "宁波", "New York"),
    "Boston": ("美东", "上海", "Boston"),
    "Miami": ("美东", "深圳", "Miami"),
    "Charlotte": ("美东", "宁波", "Savannah"),
    "Chicago": ("美中", "上海", "Chicago"),
    "Dallas": ("美中", "盐田", "Dallas"),
    "Columbus": ("美中", "宁波", "Chicago"),
    "Cleveland": ("美中", "上海", "Chicago"),
    "Toronto": ("加拿大", "上海", "Vancouver"),
    "Laredo": ("墨西哥", "深圳", "Manzanillo"),
}

# 客户性质 → 服务方式 / 箱型 / 增值服务 / 付款方式 / 账期
TYPE_PROFILE = {
    "直客": (["整柜 FCL", "拼箱 LCL"], ["40HQ", "45HQ"], ["报关", "拖车", "保险", "派送"], ["月结", "预付"], [30, 45]),
    "同行": (["整柜 FCL"], ["40HQ", "20GP"], ["目的港清关", "仓储", "贴标换标"], ["票结", "周结"], [0, 15]),
    "海外代理": (["整柜 FCL", "目的港代理"], ["40HQ", "20GP"], ["目的港清关", "派送"], ["票结"], [15]),
    "报关行": (["整柜 FCL"], ["20GP"], ["报关"], ["预付"], [0]),
    "拖车行": (["整柜 FCL"], ["40HQ"], ["拖车", "仓储"], ["周结"], [7]),
    "仓储": (["拼箱 LCL", "海外仓"], ["散货 CBM"], ["仓储", "贴标换标"], ["月结"], [30]),
}

# 航线 → 常用船司
LANE_CARRIERS = {
    "美西": ["MATSON", "ONE", "EVERGREEN"],
    "美东": ["CMA CGM", "COSCO", "OOCL"],
    "美中": ["COSCO", "OOCL", "HAPAG-LLOYD"],
    "加拿大": ["ONE", "CMA CGM"],
    "墨西哥": ["COSCO", "ZIM"],
    "其他": ["MSC", "MAERSK"],
}

QUOTE_STATUS_BY_STAGE = {
    "已报价": "待回复",
    "需求确认": "待回复",
    "稳定合作": "已接受",
    "暂停合作": "已过期",
}


def lane_route(city: str) -> tuple[str, str, str]:
    return CITY_ROUTE.get((city or "").strip(), ("美西", "上海", "Los Angeles"))


def profile_for(customer: sqlite3.Row) -> dict:
    ctype = customer["customer_type"] or "直客"
    modes, boxes, services, terms, credit = TYPE_PROFILE.get(ctype, TYPE_PROFILE["直客"])
    lane, pol, pod = lane_route(customer["city"])
    carriers = LANE_CARRIERS.get(lane, LANE_CARRIERS["美西"])
    big = ctype == "同行"
    volume = (60 if big else 12) + (customer["id"] * 7) % 45
    unit = "TEU"
    rate = 320 if big else 460  # 单 TEU 毛利（USD）
    gp = round(volume * rate, 2)
    incoterms = "FOB" if ctype == "直客" else ("CIF" if lane == "美东" else "EXW")
    return {
        "lane": lane,
        "pol": pol,
        "pod": pod,
        "service_mode": modes[0] if big else modes[customer["id"] % len(modes)],
        "container_types": ",".join(boxes),
        "carriers": ",".join(carriers[: 2 + customer["id"] % 2]),
        "monthly_volume": volume,
        "volume_unit": unit,
        "monthly_gp": gp,
        "currency": "USD",
        "incoterms": incoterms,
        "payment_term": terms[customer["id"] % len(terms)],
        "credit_days": credit[customer["id"] % len(credit)],
        "value_services": ",".join(services[: 2 + customer["id"] % 3]),
    }


def fill_customers(conn: sqlite3.Connection, dry: bool) -> list[int]:
    rows = conn.execute(
        "SELECT * FROM customers WHERE deleted_at IS NULL AND (lane IS NULL OR lane='')"
    ).fetchall()
    for row in rows:
        p = profile_for(row)
        if not dry:
            conn.execute(
                """UPDATE customers SET lane=?, pol=?, pod=?, service_mode=?, container_types=?,
                       carriers=?, monthly_volume=?, volume_unit=?, monthly_gp=?, currency=?,
                       incoterms=?, payment_term=?, credit_days=?, value_services=?,
                       updated_at=datetime('now','localtime')
                   WHERE id=?""",
                (
                    p["lane"], p["pol"], p["pod"], p["service_mode"], p["container_types"],
                    p["carriers"], p["monthly_volume"], p["volume_unit"], p["monthly_gp"],
                    p["currency"], p["incoterms"], p["payment_term"], p["credit_days"],
                    p["value_services"], row["id"],
                ),
            )
    return [r["id"] for r in rows]


def _trade_numbers(conn: sqlite3.Connection) -> tuple[int, int]:
    q = conn.execute("SELECT COALESCE(MAX(id),0) FROM quotes").fetchone()[0]
    s = conn.execute("SELECT COALESCE(MAX(id),0) FROM shipments").fetchone()[0]
    return q, s


def seed_trades(conn: sqlite3.Connection, dry: bool) -> tuple[int, int]:
    rows = conn.execute(
        """SELECT c.* FROM customers c
           WHERE c.deleted_at IS NULL AND c.stage IN ('已报价','稳定合作','试单中','暂停合作')
             AND NOT EXISTS (SELECT 1 FROM quotes q WHERE q.customer_id=c.id)
             AND NOT EXISTS (SELECT 1 FROM shipments s WHERE s.customer_id=c.id)
           ORDER BY c.id"""
    ).fetchall()
    qid, sid = _trade_numbers(conn)
    quotes = shipments = 0
    today = date.today()
    for row in rows:
        status = QUOTE_STATUS_BY_STAGE.get(row["stage"], "待回复")
        base = 2400 if row["customer_type"] == "同行" else 3200
        step = 12 + row["id"] % 9
        qty = 2 + row["id"] % 4
        qid += 1
        quotes += 1
        if not dry:
            conn.execute(
                """INSERT INTO quotes (customer_id, quote_no, lane, pol, pod, service_mode,
                       container_type, carrier, ocean_freight, currency, surcharge, transit_days,
                       valid_from, valid_until, status, remark, created_by, created_at, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,datetime('now','localtime'),datetime('now','localtime'))""",
                (
                    row["id"], "Q%s-%04d" % (today.year, qid), row["lane"] or "美西", row["pol"] or "上海",
                    row["pod"] or "Los Angeles", row["service_mode"] or "整柜 FCL",
                    (row["container_types"] or "40HQ").split(",")[0],
                    (row["carriers"] or "MATSON").split(",")[0],
                    round((base + step * qty) * qty, 2), "USD", "THC/文件费 120", 14 + row["id"] % 12,
                    today.isoformat(), (today + timedelta(days=7 + row["id"] % 10)).isoformat(), status,
                    "%s 柜海运报价，含报关与拖车" % qty, row["owner_id"],
                ),
            )
        if row["stage"] in ("稳定合作", "试单中"):
            sid += 1
            shipments += 1
            etd = today - timedelta(days=9 + row["id"] % 14)
            if not dry:
                conn.execute(
                    """INSERT INTO shipments (customer_id, booking_no, bl_no, vessel_voyage, pol, pod,
                       service_mode, container_type, container_qty, carrier, etd, eta,
                       status, gp_amount, currency, remark, created_by, created_at, updated_at)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,datetime('now','localtime'),datetime('now','localtime'))""",
                    (
                        row["id"], "BK%s-%05d" % (today.year, sid), "MSCU%08d" % (sid * 137 + 4021),
                        "%s %03dE" % (["MATSON KAIMANA", "ONE OLYMPUS", "COSCO SHIPPING ROSE", "OOCL TOKYO"][sid % 4], 12 + sid % 9),
                        row["pol"] or "上海", row["pod"] or "Los Angeles",
                        row["service_mode"] or "整柜 FCL", (row["container_types"] or "40HQ").split(",")[0],
                        qty, (row["carriers"] or "MATSON").split(",")[0],
                        etd.isoformat(), (etd + timedelta(days=16 + row["id"] % 8)).isoformat(),
                        "已签收" if row["stage"] == "稳定合作" else "已开船",
                        round(180 * qty + step * 4, 2), "USD", "按票结算，尾款已核销", row["owner_id"],
                    ),
                )
    return quotes, shipments


CLOSED_STAGES = ("稳定合作", "已流失")


def refresh_follow_dates(conn: sqlite3.Connection, dry: bool) -> int:
    """把演示客户的“下次跟进时间”重新铺到今天的窗口内，让待跟进/逾期统计可读。"""
    rows = conn.execute(
        "SELECT id, stage, next_follow_at FROM customers WHERE deleted_at IS NULL"
    ).fetchall()
    today = date.today()
    changed = 0
    for row in rows:
        if row["stage"] in CLOSED_STAGES:
            target = None
        elif row["id"] % 7 == 0:
            target = (today - timedelta(days=2 + row["id"] % 4)).isoformat() + " 10:00:00"
        else:
            target = (today + timedelta(days=row["id"] % 11)).isoformat() + " 10:00:00"
        if (row["next_follow_at"] or None) == target:
            continue
        changed += 1
        if not dry:
            conn.execute("UPDATE customers SET next_follow_at=? WHERE id=?", (target, row["id"]))
    return changed


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=os.path.join(ROOT, "data", "crm.db"))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--refresh-follow", action="store_true", help="同时把演示客户的下次跟进时间铺到今天的窗口内")
    args = ap.parse_args()
    if not os.path.exists(args.db):
        print("数据库不存在: %s" % args.db)
        return 1
    conn = sqlite3.connect(args.db)
    conn.row_factory = sqlite3.Row
    try:
        ids = fill_customers(conn, args.dry_run)
        quotes, shipments = seed_trades(conn, args.dry_run)
        follow = refresh_follow_dates(conn, args.dry_run) if args.refresh_follow else 0
        if not args.dry_run:
            conn.commit()
        print("补齐货代画像客户：%d 家 %s" % (len(ids), "(dry-run 未写库)" if args.dry_run else ""))
        print("新增演示报价：%d 条，出货：%d 条 %s" % (quotes, shipments, "(dry-run 未写库)" if args.dry_run else ""))
        if args.refresh_follow:
            print("调整下次跟进时间：%d 家 %s" % (follow, "(dry-run 未写库)" if args.dry_run else ""))
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
