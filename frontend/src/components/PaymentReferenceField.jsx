import { PAYMENT_REFERENCE_CONFIG } from '../utils/payments'

const inputClasses =
  'block w-full rounded-lg border border-slate-300 px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-accent-500 focus:ring-2 focus:ring-accent-500/30 focus:outline-none'
const labelClasses = 'block text-sm font-medium text-slate-700'

// A labeled input that only appears once a payment method is chosen, so it
// reads as a natural extension of that choice rather than an always-visible
// field asking for information that isn't relevant yet (e.g. cash never
// needs one). Shared by every payment-method flow across the app: sale
// creation, mark sale paid, a sale return's refund, and mark purchase
// order paid.
export default function PaymentReferenceField({ id, paymentMethod, value, onChange, issue }) {
  if (!paymentMethod) return null
  const config = PAYMENT_REFERENCE_CONFIG[paymentMethod]
  return (
    <div>
      <label htmlFor={id} className={labelClasses}>
        {config.label}
      </label>
      <input
        id={id}
        type="text"
        value={value}
        maxLength={config.maxLength}
        placeholder={config.placeholder}
        onChange={(event) => onChange(event.target.value)}
        className={`mt-1.5 ${inputClasses} ${issue ? 'border-red-300' : ''}`}
      />
      {issue && <p className="mt-1 text-xs text-red-600">{issue}</p>}
    </div>
  )
}
