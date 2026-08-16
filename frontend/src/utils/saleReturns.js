// Whether every item on a sale has been returned in full - used to show
// an "All returned" indicator distinguishing this from a genuinely unpaid
// sale, even though both currently show payment_status "unpaid" and a
// net_total of 0.
//
// Deliberately checked per item (recursing into any attached services)
// rather than just `sale.net_total === 0`: a big enough discount can
// clamp net_total to 0 from a PARTIAL return alone (see serialize_sale's
// own clamping comment, backend/app/routes/sales.py), which would be a
// false positive here. A service attached to a product line can never be
// returned at all (see validate_return_payload on the backend), so a
// sale with one attached is never "fully" returned by this definition -
// its value would still be owed, matching what net_total would show.
export function isSaleFullyReturned(sale) {
  const items = sale.items
  if (!items || items.length === 0) return false

  const everyItemReturned = (list) =>
    list.every((item) => {
      if (item.quantity <= 0 || item.returned_quantity < item.quantity) return false
      return !item.services || item.services.length === 0 || everyItemReturned(item.services)
    })

  return everyItemReturned(items)
}
