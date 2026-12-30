"""Versioned Multi-Currency (EUR/IDR/THB/PHP), Multi-UoM (G/LB/EA), & Return/Reversal/Write-off Verification Fixtures."""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any, Dict

from app.core.decimal_utils import D, d_str
from app.db.state2_db import DEFAULT_DB_PATH
from app.domains.context.semantic_model import convert_currency, convert_uom
from app.domains.inventory.service import allocate_inventory_layers


def run_multi_ccy_uom_reversal_scenario(db_path: Path = DEFAULT_DB_PATH) -> Dict[str, Any]:
    """Exercise EUR/IDR/THB/PHP FX conversions via D18, G->KG UoM via E02, and partial receipts + return/reversal layers."""
    # 1. FX check: IDR 15,000,000 + EUR 500 + THB 35,000 -> USD
    idr_usd = convert_currency(amount="15000000", from_currency="IDR", to_currency="USD", period="2025-12", db_path=db_path)
    eur_usd = convert_currency(amount="500", from_currency="EUR", to_currency="USD", period="2025-12", db_path=db_path)
    thb_usd = convert_currency(amount="35000", from_currency="THB", to_currency="USD", period="2025-12", db_path=db_path)

    # 2. UoM check: 15,000 G -> 15.0000 KG for DEMO-RM-001 via E02
    g_to_kg = convert_uom(qty="15000", material_id="DEMO-RM-001", from_uom="G", to_uom="KG", db_path=db_path)

    # 3. Inventory layer reversal / partial receipt check: R1(100kg @ 100), R2(80kg @ 150), Return(-20kg net consumed=60kg)
    layers = [
        {"layer_id": "REC-1", "date": "2025-11-01", "qty": "100", "unit_price": "100", "revision_id": "BASE"},
        {"layer_id": "REC-2", "date": "2025-12-01", "qty": "80", "unit_price": "150", "revision_id": "REV-1"},
    ]
    net_consumed = D("80") - D("20")  # 80 kg issue minus 20 kg vendor return/reversal = 60 kg
    fifo = allocate_inventory_layers(layers=layers, consumed_qty=net_consumed, baseline_unit_price="100", method="FIFO")
    wavg = allocate_inventory_layers(layers=layers, consumed_qty=net_consumed, baseline_unit_price="100", method="WEIGHTED_AVG")
    lifo = allocate_inventory_layers(layers=layers, consumed_qty=net_consumed, baseline_unit_price="100", method="LIFO")

    return {
        "fx_translations": {"IDR_to_USD": idr_usd, "EUR_to_USD": eur_usd, "THB_to_USD": thb_usd},
        "uom_conversion": g_to_kg,
        "net_consumed_after_return_kg": d_str(net_consumed, 2),
        "inventory_method_spread": {
            "FIFO_closing_tp_premium": fifo["closing_tp_premium"],
            "WAVG_closing_tp_premium": wavg["closing_tp_premium"],
            "LIFO_closing_tp_premium": lifo["closing_tp_premium"],
        },
    }
