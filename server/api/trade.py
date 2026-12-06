"""Quotation and shipment records: the two core objects of a freight-forwarding
customer relationship.

A 美线货代 sales person works the customer through a quote (报价) and then the
actual booking (订舱/出货).  Both live on the customer detail page, so they are
always scoped through the same owner-only rule as the customer itself.
"""
from __future__ import annotations

from ..config import now
from ..database import audit
from ..permissions import can_edit_customer, get_customer
from ..routing import route
from ..utils import (
    ApiError,
    carrier,
    currency,
    lane,
    number,
    parse_dt,
    quote_status,
    service_mode,
    shipment_status,
    text,
)

QUOTE_SELECT = """SELECT q.*, u.name AS creator_name FROM quotes q
                  LEFT JOIN users u ON u.id=q.created_by"""


def _require_editor(ctx, customer_id: int):
    customer = get_customer(ctx.conn, ctx.user, int(customer_id))
    if not can_edit_customer(ctx.user, customer):
        raise ApiError("当前业务账户未被授予“编辑客户”权限，无法维护报价/出货记录", 403, "permission_denied")
    return customer


def _quote_fields(d, *, existing=None):
    existing = existing or {}

    def get(key, default=""):
        return d[key] if key in d else existing.get(key, default)

    freight = number(get("ocean_freight", 0), "海运费/单价", maximum=10_000_000)
    transit = int(number(get("transit_days", 0), "航程天数", maximum=365))
    return {
        "lane": lane(get("lane", "")),
        "pol": text(get("pol", ""), "起运港", max_len=60),
        "pod": text(get("pod", ""), "目的港", max_len=60),
        "service_mode": service_mode(get("service_mode", "")),
        "container_type": text(get("container_type", ""), "箱型", max_len=30),
        "carrier": carrier(get("carrier", "")),
        "ocean_freight": freight,
        "currency": currency(get("currency", "USD")),
        "surcharge": text(get("surcharge", ""), "附加费说明", max_len=300),
        "transit_days": transit,
        "valid_from": _date_or_none(get("valid_from")),
        "valid_until": _date_or_none(get("valid_until")),
        "status": quote_status(get("status", "待回复")),
        "remark": text(get("remark", ""), "备注", max_len=2000),
    }


def _date_or_none(value):
    dt = parse_dt(value, "日期")
    return dt.strftime("%Y-%m-%d") if dt else None


def _shipment_fields(d, *, existing=None):
    existing = existing or {}

    def get(key, default=""):
        return d[key] if key in d else existing.get(key, default)

    return {
        "booking_no": text(get("booking_no", ""), "订舱号", max_len=40),
        "bl_no": text(get("bl_no", ""), "提单号", max_len=40),
        "carrier": carrier(get("carrier", "")),
        "vessel_voyage": text(get("vessel_voyage", ""), "船名航次", max_len=80),
        "pol": text(get("pol", ""), "起运港", max_len=60),
        "pod": text(get("pod", ""), "目的港", max_len=60),
        "service_mode": service_mode(get("service_mode", "")),
        "container_type": text(get("container_type", ""), "箱型", max_len=30),
        "container_qty": int(number(get("container_qty", 1), "箱量", default=1, minimum=1, maximum=10000)),
        "etd": _date_or_none(get("etd")),
        "eta": _date_or_none(get("eta")),
        "status": shipment_status(get("status", "已订舱")),
        "gp_amount": number(get("gp_amount", 0), "毛利", maximum=100_000_000),
        "currency": currency(get("currency", "USD")),
        "remark": text(get("remark", ""), "备注", max_len=2000),
    }


# --------------------------------------------------------------------------
# 报价
# --------------------------------------------------------------------------

@route("POST", r"/api/customers/(?P<customer_id>\d+)/quotes", description="新增报价记录")
def create_quote(ctx, customer_id):
    customer = _require_editor(ctx, customer_id)
    d = ctx.json_body()
    fields = _quote_fields(d)
    ts = now().strftime("%Y-%m-%d %H:%M:%S")
    qid = ctx.conn.execute(
        """INSERT INTO quotes(customer_id,quote_no,lane,pol,pod,service_mode,container_type,carrier,
                   ocean_freight,currency,surcharge,transit_days,valid_from,valid_until,status,remark,
                   created_by,created_at,updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            customer["id"], "", fields["lane"], fields["pol"], fields["pod"], fields["service_mode"],
            fields["container_type"], fields["carrier"], fields["ocean_freight"], fields["currency"],
            fields["surcharge"], fields["transit_days"], fields["valid_from"], fields["valid_until"],
            fields["status"], fields["remark"], ctx.user.id, ts, ts,
        ),
    ).lastrowid
    quote_no = f"Q{now().year}-{qid:04d}"
    ctx.conn.execute("UPDATE quotes SET quote_no=? WHERE id=?", (quote_no, qid))
    audit(ctx.conn, ctx.user.id, "create_quote", "customer", customer["id"],
          {"quote_no": quote_no, "lane": fields["lane"], "container": fields["container_type"],
           "freight": fields["ocean_freight"], "status": fields["status"]}, ctx.ip)
    return {"ok": True, "id": qid, "quote_no": quote_no, "message": f"报价 {quote_no} 已保存"}


@route("PUT", r"/api/quotes/(?P<quote_id>\d+)", description="编辑报价记录")
def update_quote(ctx, quote_id):
    row = ctx.conn.execute("SELECT * FROM quotes WHERE id=? AND deleted_at IS NULL", (int(quote_id),)).fetchone()
    if not row:
        raise ApiError("报价记录不存在", 404)
    customer = _require_editor(ctx, row["customer_id"])
    d = ctx.json_body()
    fields = _quote_fields(d, existing=dict(row))
    ctx.conn.execute(
        """UPDATE quotes SET lane=?, pol=?, pod=?, service_mode=?, container_type=?, carrier=?,
                  ocean_freight=?, currency=?, surcharge=?, transit_days=?, valid_from=?, valid_until=?,
                  status=?, remark=?, updated_at=? WHERE id=?""",
        (
            fields["lane"], fields["pol"], fields["pod"], fields["service_mode"], fields["container_type"],
            fields["carrier"], fields["ocean_freight"], fields["currency"], fields["surcharge"],
            fields["transit_days"], fields["valid_from"], fields["valid_until"], fields["status"],
            fields["remark"], now().strftime("%Y-%m-%d %H:%M:%S"), row["id"],
        ),
    )
    audit(ctx.conn, ctx.user.id, "update_quote", "customer", customer["id"],
          {"quote_no": row["quote_no"], "status": {"from": row["status"], "to": fields["status"]}}, ctx.ip)
    return {"ok": True, "message": f"报价 {row['quote_no']} 已更新", "status": fields["status"]}


@route("DELETE", r"/api/quotes/(?P<quote_id>\d+)", description="删除报价记录")
def delete_quote(ctx, quote_id):
    row = ctx.conn.execute("SELECT * FROM quotes WHERE id=? AND deleted_at IS NULL", (int(quote_id),)).fetchone()
    if not row:
        raise ApiError("报价记录不存在", 404)
    customer = _require_editor(ctx, row["customer_id"])
    ctx.conn.execute(
        "UPDATE quotes SET deleted_at=?, updated_at=? WHERE id=?",
        (now().strftime("%Y-%m-%d %H:%M:%S"), now().strftime("%Y-%m-%d %H:%M:%S"), row["id"]),
    )
    audit(ctx.conn, ctx.user.id, "delete_quote", "customer", customer["id"],
          {"quote_no": row["quote_no"], "freight": row["ocean_freight"]}, ctx.ip)
    return {"ok": True, "message": "报价记录已删除"}


# --------------------------------------------------------------------------
# 出货
# --------------------------------------------------------------------------

@route("POST", r"/api/customers/(?P<customer_id>\d+)/shipments", description="新增出货记录")
def create_shipment(ctx, customer_id):
    customer = _require_editor(ctx, customer_id)
    d = ctx.json_body()
    fields = _shipment_fields(d)
    ts = now().strftime("%Y-%m-%d %H:%M:%S")
    sid = ctx.conn.execute(
        """INSERT INTO shipments(customer_id,booking_no,bl_no,carrier,vessel_voyage,pol,pod,service_mode,
                   container_type,container_qty,etd,eta,status,gp_amount,currency,remark,
                   created_by,created_at,updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            customer["id"], fields["booking_no"], fields["bl_no"], fields["carrier"], fields["vessel_voyage"],
            fields["pol"], fields["pod"], fields["service_mode"], fields["container_type"],
            fields["container_qty"], fields["etd"], fields["eta"], fields["status"], fields["gp_amount"],
            fields["currency"], fields["remark"], ctx.user.id, ts, ts,
        ),
    ).lastrowid
    booking_no = fields["booking_no"] or f"BK{now().year}-{sid:05d}"
    ctx.conn.execute("UPDATE shipments SET booking_no=? WHERE id=?", (booking_no, sid))
    audit(ctx.conn, ctx.user.id, "create_shipment", "customer", customer["id"],
          {"booking_no": booking_no, "container": fields["container_type"], "qty": fields["container_qty"],
           "status": fields["status"]}, ctx.ip)
    return {"ok": True, "id": sid, "booking_no": booking_no, "message": f"出货记录 {booking_no} 已保存"}


@route("PUT", r"/api/shipments/(?P<shipment_id>\d+)", description="编辑出货记录")
def update_shipment(ctx, shipment_id):
    row = ctx.conn.execute("SELECT * FROM shipments WHERE id=? AND deleted_at IS NULL", (int(shipment_id),)).fetchone()
    if not row:
        raise ApiError("出货记录不存在", 404)
    customer = _require_editor(ctx, row["customer_id"])
    d = ctx.json_body()
    fields = _shipment_fields(d, existing=dict(row))
    ctx.conn.execute(
        """UPDATE shipments SET booking_no=?, bl_no=?, carrier=?, vessel_voyage=?, pol=?, pod=?,
                  service_mode=?, container_type=?, container_qty=?, etd=?, eta=?, status=?, gp_amount=?,
                  currency=?, remark=?, updated_at=? WHERE id=?""",
        (
            fields["booking_no"] or row["booking_no"], fields["bl_no"], fields["carrier"],
            fields["vessel_voyage"], fields["pol"], fields["pod"], fields["service_mode"],
            fields["container_type"], fields["container_qty"], fields["etd"], fields["eta"],
            fields["status"], fields["gp_amount"], fields["currency"], fields["remark"],
            now().strftime("%Y-%m-%d %H:%M:%S"), row["id"],
        ),
    )
    audit(ctx.conn, ctx.user.id, "update_shipment", "customer", customer["id"],
          {"booking_no": row["booking_no"], "status": {"from": row["status"], "to": fields["status"]}}, ctx.ip)
    return {"ok": True, "message": f"出货记录 {row['booking_no']} 已更新", "status": fields["status"]}


@route("DELETE", r"/api/shipments/(?P<shipment_id>\d+)", description="删除出货记录")
def delete_shipment(ctx, shipment_id):
    row = ctx.conn.execute("SELECT * FROM shipments WHERE id=? AND deleted_at IS NULL", (int(shipment_id),)).fetchone()
    if not row:
        raise ApiError("出货记录不存在", 404)
    customer = _require_editor(ctx, row["customer_id"])
    ts = now().strftime("%Y-%m-%d %H:%M:%S")
    ctx.conn.execute("UPDATE shipments SET deleted_at=?, updated_at=? WHERE id=?", (ts, ts, row["id"]))
    audit(ctx.conn, ctx.user.id, "delete_shipment", "customer", customer["id"],
          {"booking_no": row["booking_no"], "bl_no": row["bl_no"]}, ctx.ip)
    return {"ok": True, "message": "出货记录已删除"}
