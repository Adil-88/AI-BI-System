const PAYMENT_PILL_CLASSES = {
  paid: 'bg-emerald-50 text-emerald-700 ring-1 ring-inset ring-emerald-600/20',
  unpaid: 'bg-amber-50 text-amber-700 ring-1 ring-inset ring-amber-600/20',
}

const PAYMENT_DOT_CLASSES = {
  paid: 'bg-emerald-500',
  unpaid: 'bg-amber-500',
}

// Shared paid/unpaid pill - same dot + soft-tint pattern used everywhere
// else a status reads at a glance (StatusPill on PurchaseOrders.jsx,
// low-stock pill on Products.jsx). Used for both a Sale's payment_status
// and a PurchaseOrder's payment_status, since the two mean exactly the
// same thing (paid or unpaid) even though they gate different actions.
export default function PaymentStatusPill({ status }) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium ${
        PAYMENT_PILL_CLASSES[status] || 'bg-slate-100 text-slate-700 ring-1 ring-inset ring-slate-300'
      }`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${PAYMENT_DOT_CLASSES[status] || 'bg-slate-400'}`} />
      {status === 'paid' ? 'Paid' : 'Unpaid'}
    </span>
  )
}
