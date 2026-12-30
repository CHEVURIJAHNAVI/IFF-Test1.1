import React, { useEffect, useState } from 'react';
import { AlertTriangle, CheckCircle2, Truck } from 'lucide-react';
import { v1Api } from '../../../services/v1Api';
import { Drawer, Fields, money, type Row } from '../shared';

export function GitShipmentDrawer({
  shipmentId,
  period,
  currency,
  onClose,
}: {
  shipmentId: string;
  period: string;
  currency: string;
  onClose: () => void;
}) {
  const [data, setData] = useState<Row | null>(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    setLoading(true);
    setErr(null);
    v1Api
      .invGitDetails(shipmentId, { period, currency })
      .then((res) => setData(res))
      .catch((e) => setErr(e?.message || 'Unable to load GIT shipment investigation'))
      .finally(() => setLoading(false));
  }, [shipmentId, period, currency]);

  const ship = data?.shipment;

  return (
    <Drawer title={`GIT Shipment Investigation · ${shipmentId}`} close={onClose}>
      {loading && <p className="text-xs text-muted">Verifying Incoterm ownership, shipment events, and SOH cutoff checks…</p>}
      {err && <p className="text-xs font-medium text-wine">{err}</p>}
      {ship && (
        <div className="space-y-4 text-xs">
          <section className="rounded-lg border border-line bg-subtle p-4 space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 font-semibold text-sm text-ink">
                <Truck size={16} className="text-wine" />
                {ship.shipment_id} · {ship.ipc} ({ship.material_name})
              </div>
              <span className={`inline-flex items-center gap-1 rounded px-2 py-0.5 font-medium ${ship.cutoff_flags?.length ? 'bg-amber-100 text-amber-900' : 'bg-white border border-line text-ok'}`}>
                {ship.cutoff_flags?.length ? <AlertTriangle size={12} /> : <CheckCircle2 size={12} />}
                {ship.recognition_status}
              </span>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 pt-1">
              <div className="rounded border border-line bg-white p-2">
                <div className="text-muted">Shipped / Received</div>
                <div className="font-semibold tabular-nums">{ship.shipped_qty} / {ship.received_qty} {ship.uom}</div>
              </div>
              <div className="rounded border border-line bg-white p-2">
                <div className="text-muted">Unreceived GIT Qty</div>
                <div className="font-semibold tabular-nums">{ship.unreceived_git_qty} {ship.uom}</div>
              </div>
              <div className="rounded border border-line bg-white p-2">
                <div className="text-muted">Unreceived GIT Value</div>
                <div className="font-semibold tabular-nums">{money(ship.git_value)}</div>
              </div>
              <div className="rounded border border-line bg-white p-2">
                <div className="text-muted">GIT TP Reserve</div>
                <div className="font-semibold tabular-nums text-wine">{money(ship.tp_premium_amount)}</div>
              </div>
            </div>
          </section>

          <section className="rounded-lg border border-line bg-white p-4 space-y-2">
            <h3 className="text-sm font-medium text-ink">Ownership Terms & Cutoff Verification</h3>
            <p className="text-muted">{data.ownership_guidance}</p>
            <Fields
              values={{
                Origin_Plant: ship.from_plant,
                Destination_Plant: ship.to_plant,
                Ownership_Entity: ship.ownership_entity,
                Incoterm: ship.incoterm,
                Ownership_Confirmed: ship.ownership_confirmed ? 'Confirmed' : 'Requires Verification',
                Ship_Date: ship.ship_date,
                Expected_Receipt: ship.expected_receipt,
                Actual_Receipt: ship.actual_receipt || 'Open / Unreceived at Period Cutoff',
                Duplicate_SOH_GIT_Risk: ship.duplicate_soh_risk ? 'FLAGGED — Check SOH Batch Overlap' : 'None detected',
                Markup_Version: ship.markup_version_id || 'BASE',
              }}
            />
          </section>

          {(data.events || []).length > 0 && (
            <section className="rounded-lg border border-line bg-white p-4 space-y-2">
              <h3 className="text-sm font-medium text-ink">Physical & Accounting Event Timeline</h3>
              <div className="divide-y divide-line">
                {data.events.map((ev: Row) => (
                  <div key={ev.event_id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                    <div>
                      <span className="font-medium text-ink">{ev.event_type}</span> · {ev.event_date}
                    </div>
                    <div className="text-muted">
                      {ev.qty} {ev.uom} · Billing: {ev.billing_id || '—'} · Receipt: {ev.receipt_id || '—'}
                    </div>
                  </div>
                ))}
              </div>
            </section>
          )}
        </div>
      )}
    </Drawer>
  );
}
