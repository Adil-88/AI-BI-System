// Payment-method display/validation shared by every place a payment method
// and its structured reference get captured - sale creation, marking a
// sale paid, a sale return's refund, and marking a purchase order paid.
// One shared source so a rule (e.g. exactly 4 digits for a card) is
// defined once, not copied per page. Mirrors the backend's own per-method
// rule (routes/sales.py's validate_payment_reference) so a bad value is
// caught before it's ever submitted, not just after a 400 comes back.
export const PAYMENT_METHOD_LABELS = {
  cash: 'Cash',
  card: 'Card',
  cheque: 'Cheque',
  bank_transfer: 'Bank transfer',
}

export const PAYMENT_REFERENCE_CONFIG = {
  card: { label: 'Last 4 digits', placeholder: 'e.g. 4242', maxLength: 4 },
  cheque: { label: 'Cheque number', placeholder: 'e.g. 001234', maxLength: 30 },
  bank_transfer: { label: 'Transaction / reference number', placeholder: 'e.g. TXN-2026-0001', maxLength: 50 },
  cash: { label: 'Note (optional)', placeholder: 'Optional note', maxLength: 100 },
}

export function paymentReferenceIssue(paymentMethod, value) {
  if (!paymentMethod || paymentMethod === 'cash') return null
  const trimmed = (value || '').trim()
  if (paymentMethod === 'card') {
    return /^\d{4}$/.test(trimmed) ? null : 'Enter exactly 4 digits.'
  }
  if (!trimmed) {
    return paymentMethod === 'cheque' ? 'Cheque number is required.' : 'Reference number is required.'
  }
  return null
}
