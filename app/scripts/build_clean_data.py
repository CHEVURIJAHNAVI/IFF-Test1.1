"""Generate cleaned, reconciled synthetic datasets in data/processed/{demo,extended}
without modifying the original datasets in uc02-data-foundation/data.

Resolutions applied:
1. P07 (MY) plant_type aligned to 'manufacturing' (matching process orders & material_plant_master).
2. Unused master rows removed from processed entities/plants/materials so all master rows participate in flows.
3. RM006 -> FG003 BOM & planned consumption aligned to 110 kg (eliminating BOM vs actual usage variance).
4. IM001 intermediate transfer prices (E03->E04, E03->E05) vary across periods (108.00 / 114.00 / 111.00 USD/kg)
   with full downstream cost, inventory, and financial ledger reconciliation.
"""

from __future__ import annotations

import calendar
import csv
import json
import random
from collections import defaultdict
from decimal import Decimal as D
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
FOUNDATION_ROOT = PROJECT_ROOT.parent / "uc02-data-foundation"
OUT_ROOT = PROJECT_ROOT / "data" / "processed"


def generate_clean(mode: str) -> dict[str, int]:
    cfg = json.loads((FOUNDATION_ROOT / "config" / f"{mode}_config.json").read_text(encoding="utf-8"))
    random.Random(cfg["seed"])
    out = OUT_ROOT / mode
    out.mkdir(parents=True, exist_ok=True)

    t: dict[str, list[dict]] = defaultdict(list)
    seq: dict[str, int] = defaultdict(int)

    def add(table: str, **row) -> dict:
        t[table].append(row)
        return row

    def ident(k: str) -> str:
        seq[k] += 1
        return f"{k}{seq[k]:06}"

    def money(x) -> D:
        return D(x).quantize(D(".01"))

    countries = ["US", "NL", "ID", "SG", "TH", "PH", "MY"]
    names = ["USA", "Netherlands", "Indonesia", "Singapore", "Thailand", "Philippines", "Malaysia"]
    currencies = ["USD", "EUR", "IDR", "SGD", "THB", "PHP", "MYR"]
    rates = [".25", ".24", ".22", ".17", ".20", ".25", ".24"]
    for c, n, cur, rate in zip(countries, names, currencies, rates):
        add("countries", country_id=c, country_name=n, country_code=c, local_currency=cur,
            region="Americas" if c == "US" else "Europe" if c == "NL" else "Asia")
        add("tax_assumptions", tax_assumption_id="T" + c, country_id=c, illustrative_tax_rate=rate,
            valid_from="2026-01-01", valid_to="2026-12-31", assumption_notes="Synthetic, not statutory")

    # Active entities & plants only (E01..E05, E07 and P01..P05, P07 — resolving unused master warnings)
    active_entity_specs = [
        ("E01", "US", "USD"),
        ("E02", "NL", "EUR"),
        ("E03", "ID", "IDR"),
        ("E04", "SG", "SGD"),
        ("E05", "TH", "THB"),
        ("E07", "MY", "MYR"),
    ]
    for eid, cid, cur in active_entity_specs:
        add("entities", entity_id=eid, entity_name=f"Fictional Flavor {eid}", country_id=cid,
            entity_type="manufacturing", local_currency=cur, active_from="2026-01-01", active_to="2026-12-31")

    # P07 plant_type set to 'manufacturing' (resolving distribution vs manufacturing mismatch)
    active_plant_specs = [
        ("P01", "Fictional Site 1", "E01", "US"),
        ("P02", "Fictional Site 2", "E02", "NL"),
        ("P03", "Fictional Site 3", "E03", "ID"),
        ("P04", "Fictional Site 4", "E04", "SG"),
        ("P05", "Fictional Site 5", "E05", "TH"),
        ("P07", "Fictional Site 7", "E07", "MY"),
    ]
    for pid, pname, eid, cid in active_plant_specs:
        add("plants", plant_id=pid, plant_name=pname, entity_id=eid, plant_type="manufacturing",
            location=cid, active_status=True)

    plants = {r["plant_id"]: r for r in t["plants"]}
    entities = {r["entity_id"]: r for r in t["entities"]}
    tax = dict(zip(countries, map(D, rates)))

    def ent(p: str) -> str:
        return plants[p]["entity_id"]

    def country(e: str) -> str:
        return entities[e]["country_id"]

    # Active materials only (RM001..RM006, IM001..IM002, FG001..FG003)
    active_materials = [
        ("RM001", "Citrus Oil 1", "raw material"),
        ("RM002", "Vanilla Extract 2", "raw material"),
        ("RM003", "Natural Flavor Base 3", "raw material"),
        ("RM004", "Maltodextrin 4", "raw material"),
        ("RM005", "Fruit Concentrate 5", "raw material"),
        ("RM006", "Aroma Compound 6", "raw material"),
        ("IM001", "Citrus Flavor Concentrate 1", "intermediate product"),
        ("IM002", "Encapsulated Flavor Powder 2", "intermediate product"),
        ("FG001", "Orange Beverage Flavor 1", "finished product"),
        ("FG002", "Tropical Beverage Flavor 2", "finished product"),
        ("FG003", "Vanilla Dairy Flavor 3", "finished product"),
    ]
    for mid, mname, mtype in active_materials:
        add("materials", material_id=mid, material_name=mname, material_type=mtype,
            material_group="Flavor", base_uom="kg", active_status=True)

    assigned = set()
    bommap = {}
    price_map = {}
    stock = {}
    ledger = defaultdict(lambda: defaultdict(D))
    costs = []

    def assign(m, p, make=False):
        if (m, p) not in assigned:
            assigned.add((m, p))
            add("material_plant_master", material_plant_id=ident("MP"), material_id=m, plant_id=p,
                procurement_type="make" if make else "buy", manufacturing_enabled=make,
                active_from="2026-01-01", active_to="2026-12-31")

    def movement(date, m, p, b, q, c, g, kind, ref, refid):
        assign(m, p, kind == "production output")
        key = (p, b)
        old = stock.get(key, (m, D(0), c, g))
        assert old[0] == m and old[1] + q >= 0
        stock[key] = (m, old[1] + q, c, g)
        add("inventory_movements", movement_id=ident("MV"), movement_date=date, material_id=m, plant_id=p,
            inventory_batch_id=b, movement_type=kind, signed_quantity=q, uom="kg", unit_cost=c,
            group_unit_cost=g, currency="USD", reference_document_type=ref, reference_document_id=refid)

    def book(date, p, field, value):
        ledger[(date[:7], ent(p))][field] += value

    def purchase(date, m, p, q, c):
        b = ident("B")
        movement(date, m, p, b, q, c, c, "external receipt", "external_purchase", b)
        return b

    def transfer(date, m, p, d, b, q, base, marks):
        key = (m, p, d)
        assign(m, d)
        if key not in price_map:
            rows = []
            for j, (start, end) in enumerate([("2026-01-01", "2026-03-31"), ("2026-04-01", "2026-06-30"), ("2026-07-01", "2026-12-31")]):
                mark = D(str(marks[j]))
                rows.append(
                    add("transfer_price_history", transfer_price_id=ident("TP"), material_id=m,
                        seller_entity_id=ent(p), buyer_entity_id=ent(d), pricing_group="SYN",
                        base_cost=base, markup_percentage=mark, unit_transfer_price=money(base * (1 + mark / 100)),
                        currency="USD", valid_from=start, valid_to=end, price_change_reason="Synthetic markup revision")
                )
            price_map[key] = rows
        r = next(r for r in price_map[key] if r["valid_from"] <= date <= r["valid_to"])
        c = r["unit_transfer_price"]
        _, _, old, g = stock[p, b]
        tr = ident("IC")
        dest = ident("B")
        movement(date, m, p, b, -q, old, g, "intercompany shipment", "transaction", tr)
        movement(date, m, d, dest, q, c, g, "intercompany receipt", "transaction", tr)
        add("intercompany_transactions", transaction_id=tr, transaction_date=date, shipment_date=date,
            receipt_date=date, seller_entity_id=ent(p), buyer_entity_id=ent(d), source_plant_id=p,
            destination_plant_id=d, material_id=m, quantity=q, uom="kg", transfer_price_id=r["transfer_price_id"],
            unit_transfer_price=c, transaction_currency="USD", transaction_amount=q * c,
            transaction_status="completed", source_batch_id=b, destination_batch_id=dest)
        book(date, p, "intercompany_revenue", q * c)
        book(date, p, "intercompany_cogs", q * old)
        add("logistics_customs_costs", cost_id=ident("LC"), transaction_id=tr, responsible_entity_id=ent(d),
            transportation_cost=q, handling_cost=0, customs_value=q * c, customs_duty_rate=0,
            customs_duty_amount=0, other_external_cost=0, currency="USD")
        book(date, d, "logistics_expense", q)
        return dest

    def manufacture(date, p, m, inputs, qty, planned, baseline):
        key = (p, m)
        assign(m, p, True)
        if key not in bommap:
            bom = ident("BOM")
            bommap[key] = bom
            add("bom_headers", bom_id=bom, parent_material_id=m, plant_id=p, bom_version=1,
                base_output_quantity=qty, output_uom="kg", valid_from="2026-01-01", valid_to="2026-12-31", active_status=True)
            for (im, _b, _q), pq in zip(inputs, planned):
                add("bom_components", bom_component_id=ident("BC"), bom_id=bom, component_material_id=im,
                    required_quantity=pq, component_uom="kg", expected_scrap_percentage=0)
        bom = bommap[key]
        order = ident("PO")
        add("process_orders", process_order_id=order, plant_id=p, entity_id=ent(p), output_material_id=m,
            bom_id=bom, planned_output_quantity=qty, planned_start_date=date, actual_start_date=date,
            completion_date=date, order_status="completed")
        ac = gc = sc = tpv = uv = D(0)
        for (im, b, q), pq, bc in zip(inputs, planned, baseline):
            _, _, c, g = stock[p, b]
            movement(date, im, p, b, -q, c, g, "production consumption", "process_order", order)
            add("material_consumption", consumption_id=ident("MC"), process_order_id=order, input_material_id=im,
                plant_id=p, consumption_date=date, planned_quantity=pq, actual_quantity=q, uom="kg",
                inventory_batch_id=b, actual_unit_cost=c, cost_currency="USD", actual_consumption_cost=q * c,
                baseline_unit_cost=bc)
            ac += q * c
            gc += q * g
            sc += pq * bc
            tpv += q * (c - bc)
            uv += (q - pq) * bc
        labor = qty * 2
        overhead = qty
        total = ac + labor + overhead
        group = gc + labor + overhead
        unit = total / qty
        gu = group / qty
        b = ident("B")
        movement(date, m, p, b, qty, unit, gu, "production output", "process_order", order)
        add("production_output", production_output_id=ident("OUT"), process_order_id=order, material_id=m,
            plant_id=p, production_date=date, output_batch_id=b, actual_output_quantity=qty, uom="kg",
            yield_percentage=100)
        add("actual_manufacturing_costs", manufacturing_cost_id=ident("AC"), process_order_id=order,
            actual_material_cost=ac, actual_labor_cost=labor, actual_overhead_cost=overhead,
            actual_total_manufacturing_cost=total, actual_output_quantity=qty, actual_cost_per_unit=unit, currency="USD")
        add("standard_costs", standard_cost_id=ident("SC"), material_id=m, plant_id=p, valid_from=date,
            valid_to=date, standard_material_cost_per_unit=sc / qty, standard_labor_cost_per_unit=2,
            standard_overhead_cost_per_unit=1, standard_total_cost_per_unit=sc / qty + 3, currency="USD", process_order_id=order)
        costs.append(dict(order=order, actual_cost=str(total), standard_cost=str(sc + labor + overhead),
                          input_price_variance=str(tpv), usage_variance=str(uv)))
        return b

    def sell(date, p, m, b, q, price):
        _, _, c, g = stock[p, b]
        s = ident("SALE")
        movement(date, m, p, b, -q, c, g, "external sale", "sale", s)
        add("external_sales", sales_id=s, sales_date=date, selling_entity_id=ent(p), selling_plant_id=p,
            customer_country_id="MY", material_id=m, inventory_batch_id=b, quantity=q, uom="kg",
            unit_selling_price=price, sales_currency="USD", total_revenue=q * price)
        book(date, p, "external_revenue", q * price)
        book(date, p, "external_cogs", q * c)
        book(date, p, "group_cogs", q * g)

    for month in range(1, cfg["months"] + 1):
        for j in range(cfg["cycles"]):
            date = f"2026-{month:02}-{1 + j % 20:02}"
            a = "RM001"
            z = "RM002"
            q = D(100)
            b = purchase(date, a, "P01", q, D(80))
            b = transfer(date, a, "P01", "P03", b, q, D(80), [25, 50, 37.5])
            c = purchase(date, z, "P02", q, D(40))
            c = transfer(date, z, "P02", "P03", c, q, D(40), [25, 10, 20])
            x = manufacture(date, "P03", "IM001", [(a, b, q), (z, c, q)], D(200), [q, q], [D(100), D(50)])
            # IM001 transfer prices now reflect periodic revisions (108.00 / 114.00 / 111.00 USD/kg)
            y = transfer(date, "IM001", "P03", "P04", x, D(100), D(90), [20, 26.67, 23.33])
            w = transfer(date, "IM001", "P03", "P05", x, D(100), D(90), [20, 26.67, 23.33])
            r = purchase(date, "RM003", "P04", D(100), D(20))
            v = manufacture(date, "P04", "IM002", [("IM001", y, D(100)), ("RM003", r, D(100))], D(200), [D(100), D(100)], [D(108), D(20)])
            k = purchase(date, "RM004", "P04", D(100), D(10))
            f = manufacture(date, "P04", "FG001", [("IM002", v, D(200)), ("RM004", k, D(100))], D(300), [D(200), D(100)], [D(67), D(10)])
            sell(date, "P04", "FG001", f, D(300), D(150))
            r = purchase(date, "RM005", "P05", D(100), D(15))
            f = manufacture(date, "P05", "FG002", [("IM001", w, D(100)), ("RM005", r, D(100))], D(200), [D(100), D(100)], [D(108), D(15)])
            sell(date, "P05", "FG002", f, D(200), D(140))
            # RM006 -> FG003 BOM & planned consumption aligned at 110 kg (zero BOM/usage variance)
            u = purchase(date, "RM006", "P07", D(110), D(10))
            f = manufacture(date, "P07", "FG003", [("RM006", u, D(110))], D(100), [D(110)], [D(10)])
            sell(date, "P07", "FG003", f, D(100), D(40))

        period = f"2026-{month:02}"
        end = f"{period}-{calendar.monthrange(2026, month)[1]}"
        month_movements = defaultdict(list)
        for rr in t["inventory_movements"]:
            if rr["movement_date"][:7] == period:
                month_movements[(rr["plant_id"], rr["inventory_batch_id"])].append(rr)
        for (p, b), (m, q, c, g) in stock.items():
            if q == 0 and (p, b) not in month_movements:
                continue
            mv = month_movements[(p, b)]
            opening = q - sum((r["signed_quantity"] for r in mv), D(0))
            receipts = sum((r["signed_quantity"] for r in mv if r["signed_quantity"] > 0), D(0))
            cons = -sum((r["signed_quantity"] for r in mv if r["movement_type"] == "production consumption"), D(0))
            ship = opening + receipts - cons - q
            add("inventory_snapshots", inventory_snapshot_id=ident("IS"), snapshot_date=end, material_id=m,
                plant_id=p, inventory_batch_id=b, opening_quantity=opening, receipt_quantity=receipts,
                consumption_quantity=cons, shipment_quantity=ship, closing_quantity=q, unit_inventory_cost=c,
                inventory_value=q * c, currency="USD")

    for (month, e), v in sorted(ledger.items()):
        profit = v["external_revenue"] + v["intercompany_revenue"] - v["external_cogs"] - v["intercompany_cogs"] - v["logistics_expense"]
        tx = max(profit, D(0)) * tax[country(e)]
        add("financial_reference", financial_reference_id=ident("FR"), reporting_month=month, entity_id=e,
            country_id=country(e), scenario_id="historical", external_revenue=v["external_revenue"],
            intercompany_revenue=v["intercompany_revenue"], external_cogs=v["external_cogs"],
            intercompany_cogs=v["intercompany_cogs"], manufacturing_cost_in_cogs=0,
            logistics_expense=v["logistics_expense"], customs_expense=0, pre_tax_profit=profit,
            illustrative_tax_expense=tx, after_tax_profit=profit - tx, reporting_currency="USD")

    for month in sorted({k[0] for k in ledger}):
        vs = [v for (m, _e), v in ledger.items() if m == month]
        rows = [r for r in t["financial_reference"] if r["reporting_month"] == month]
        rev = sum(v["external_revenue"] for v in vs)
        gc = sum(v["group_cogs"] for v in vs)
        log = sum(v["logistics_expense"] for v in vs)
        profit = rev - gc - log
        local = sum(r["pre_tax_profit"] for r in rows)
        assert abs(local - profit) < D(".000001")
        tx = sum(r["illustrative_tax_expense"] for r in rows)
        add("consolidated_financial_reference", reporting_month=month, external_revenue=rev, group_cogs=gc,
            logistics_expense=log, pre_tax_profit=profit, illustrative_tax_expense=tx, after_tax_profit=profit - tx)
        add("intercompany_elimination_reference", reporting_month=month,
            internal_revenue_eliminated=sum(v["intercompany_revenue"] for v in vs),
            unrealized_inventory_profit=0, local_profit=local, group_profit=profit)

    for month in range(1, cfg["months"] + 1):
        add("exchange_rates", exchange_rate_id=ident("FX"), rate_date=f"2026-{month:02}-01",
            source_currency="USD", target_currency="USD", exchange_rate=1)

    for name, rows in t.items():
        with (out / f"{name}.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)

    for name, obj in [
        ("expected_trace_results", [{"start": ["RM001", "E01", "P01"], "finished": ["FG001", "FG002"], "unaffected": ["FG003"]}]),
        ("expected_cost_attribution_results", costs),
        ("expected_financial_results", [{"transfer_price": 100, "seller_profit": 20, "buyer_profit": 50, "group_profit": 70},
                                        {"transfer_price": 120, "seller_profit": 40, "buyer_profit": 30, "group_profit": 70}]),
        ("scenario_catalog", {
            "implemented": ["cross-country", "three manufacturing levels", "branching", "merging",
                            "price increase/decrease", "multiple price periods", "periodic IM TP pass-through", "unaffected product"],
            "limitations": ["same-day transfers and sales", "no mixed inventory or GIT", "USD only", "no full counterfactual replay"],
        }),
    ]:
        (out / f"{name}.json").write_text(json.dumps(obj, indent=2), encoding="utf-8")

    return {k: len(v) for k, v in t.items()}


if __name__ == "__main__":
    for m in ("demo", "extended"):
        print(m, generate_clean(m))
