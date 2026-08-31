// A sale where every item has been returned in full - net_total is 0
// purely because of returns, not an unpaid balance. Shown IN PLACE OF the
// payment status pill (Sales.jsx renders one or the other, never both) -
// once every item is returned the original Paid/Unpaid status is no
// longer meaningful to the transaction, so showing it alongside "All
// returned" was just confusing; payment_status itself is untouched in
// the data, this only changes what's displayed. Neutral slate tone (same
// dot + soft-tint pill shape as PaymentStatusPill/StatusPill), since this
// is a closed/void state rather than a success or a warning.
export default function FullyReturnedBadge() {
  return (
    <span
      className="inline-flex items-center gap-1.5 rounded-full bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-500 ring-1 ring-inset ring-slate-300"
      title="Every item on this sale has been returned"
    >
      <span className="h-1.5 w-1.5 rounded-full bg-slate-400" />
      All returned
    </span>
  )
}
