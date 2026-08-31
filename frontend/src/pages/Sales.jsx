import { useEffect, useMemo, useState } from 'react'
import {
  AlertCircle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Download,
  Eye,
  Inbox,
  Plus,
  Receipt,
  Search,
  ShoppingCart,
  SlidersHorizontal,
  Trash2,
  Undo2,
  X,
} from 'lucide-react'
import AppLayout from '../components/layout/AppLayout'
import SearchableSelect from '../components/SearchableSelect'
import PaymentReferenceField from '../components/PaymentReferenceField'
import PaymentStatusPill from '../components/PaymentStatusPill'
import FullyReturnedBadge from '../components/FullyReturnedBadge'
import { useAuth } from '../context/AuthContext'
import { useFormatCurrency } from '../context/BusinessSettingsContext'
import { createSale, createSaleReturn, getSale, listSales, markSalePaid } from '../services/sales'
import { listProducts } from '../services/products'
import { listServices } from '../services/services'
import { listCustomers } from '../services/customers'
import { listCategories } from '../services/categories'
import { listPriceTiers } from '../services/priceTiers'
import api from '../api/client'
import { formatDate } from '../utils/timestamp'
import { onDataChanged } from '../utils/dataChangeBus'
import { PAYMENT_METHOD_LABELS, PAYMENT_REFERENCE_CONFIG, paymentReferenceIssue } from '../utils/payments'
import { isSaleFullyReturned } from '../utils/saleReturns'

// The date filter inputs give a bare local calendar date (e.g.
// "2026-08-05"). Sending that straight through as date_from/date_to would
// have the backend compare it against raw UTC timestamps using UTC's day
// boundary, not the viewer's local one - same bug class as the display
// timezone bug, just on the filter/query side, and the same fix already
// applied in ActivityLog.jsx. `new Date(y, m, d, h, ...)` (component form,
// not a parsed string) always builds from local time components, so
// .toISOString() correctly yields the equivalent UTC instant.
function localDayStartToUtcIso(value) {
  if (!value) return undefined
  const [year, month, day] = value.split('-').map(Number)
  return new Date(year, month - 1, day, 0, 0, 0, 0).toISOString()
}

function localDayEndToUtcIso(value) {
  if (!value) return undefined
  const [year, month, day] = value.split('-').map(Number)
  return new Date(year, month - 1, day, 23, 59, 59, 999).toISOString()
}

function extractErrorMessage(err, fallback) {
  return err.response?.data?.error || fallback
}

// A sale's items are now nested (each product line's attached services
// carry their own subtotal, not counted as a separate top-level item) -
// this recurses into every line's services so the displayed Subtotal
// still adds up to the same figure the backend computed, rather than
// under-counting by however much was spent on attached services.
function sumSaleItemSubtotals(items) {
  return items.reduce((sum, item) => sum + Number(item.subtotal) + sumSaleItemSubtotals(item.services || []), 0)
}

const CHANNEL_LABELS = {
  in_store: 'In-store',
  online: 'Online',
}

const inputClasses =
  'block w-full rounded-lg border border-slate-300 px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-accent-500 focus:ring-2 focus:ring-accent-500/30 focus:outline-none'
const labelClasses = 'block text-sm font-medium text-slate-700'

const PER_PAGE = 25
// Search fires a server request per change - debounced so it doesn't send
// one per keystroke while the user is still typing.
const SEARCH_DEBOUNCE_MS = 350

let lineKeyCounter = 0
function makeEmptyLine() {
  lineKeyCounter += 1
  return { key: lineKeyCounter, productId: '', quantity: '1', categoryFilter: 'all', services: [] }
}

let serviceKeyCounter = 0
function makeEmptyService() {
  serviceKeyCounter += 1
  return { key: serviceKeyCounter, serviceId: '', quantity: '1' }
}

// Every line is a product now - services attach to a specific product
// line (see the "+ Add service" control per line below) rather than
// sitting in the same picker as products, so this only ever needs to
// build product options.
function buildProductOptions(products, categoryFilter) {
  return products
    .filter((product) => categoryFilter === 'all' || String(product.category_id) === categoryFilter)
    .map((product) => ({ value: String(product.id), label: product.name }))
}

// A line's already-selected product can stop matching its own category
// filter (narrowing the filter after picking a product from a now-
// excluded category). Previously the picker just went blank while the
// price/subtotal kept silently showing the old, now-hidden item's numbers
// underneath - visually inconsistent. Clearing the selection whenever it
// no longer matches keeps the picker and the price/subtotal in agreement.
function productMatchesFilter(line, products, categoryFilter) {
  if (!line.productId) return true
  if (categoryFilter === 'all') return true
  const product = products.find((p) => String(p.id) === line.productId)
  return Boolean(product) && String(product.category_id) === categoryFilter
}

// A quantity must be a positive whole number - the backend rejects
// anything else (400 "must be a whole number, not a fraction"). Shared by
// a line's own product quantity and every service quantity attached to
// it, since both are validated the same way.
function quantityIssue(rawQuantity) {
  if (rawQuantity === '' || rawQuantity == null) return 'Enter a quantity.'
  const num = Number(rawQuantity)
  if (!Number.isFinite(num) || num <= 0) return 'Quantity must be a positive whole number.'
  if (!Number.isInteger(num)) return 'Quantity must be a whole number, not a fraction.'
  return null
}

function SaleModal({ products, services, customers, categories, submitting, error, onSubmit, onClose }) {
  const formatCurrency = useFormatCurrency()
  const [customerId, setCustomerId] = useState('')
  const [channel, setChannel] = useState('in_store')
  const [paymentStatus, setPaymentStatus] = useState('paid')
  const [paymentMethod, setPaymentMethod] = useState('')
  const [paymentReference, setPaymentReference] = useState('')
  const [dueDate, setDueDate] = useState('')
  const [discountPercentInput, setDiscountPercentInput] = useState('')
  const [items, setItems] = useState([makeEmptyLine()])
  const [tiersByProductId, setTiersByProductId] = useState({})

  const productMap = useMemo(() => Object.fromEntries(products.map((p) => [String(p.id), p])), [products])
  const serviceMap = useMemo(() => Object.fromEntries(services.map((s) => [String(s.id), s])), [services])
  const customerOptions = useMemo(
    () => [
      { value: '', label: 'Walk-in' },
      ...customers.map((customer) => ({ value: String(customer.id), label: customer.name })),
    ],
    [customers]
  )

  async function ensureTiersLoaded(productId) {
    if (tiersByProductId[productId] !== undefined) return
    try {
      const tiers = await listPriceTiers(productId)
      setTiersByProductId((prev) => ({ ...prev, [productId]: tiers }))
    } catch {
      setTiersByProductId((prev) => ({ ...prev, [productId]: [] }))
    }
  }

  function handlePaymentStatusChange(event) {
    const value = event.target.value
    setPaymentStatus(value)
    if (value === 'paid') {
      setDueDate('')
    }
  }

  function updateLine(key, changes) {
    setItems((prev) => prev.map((line) => (line.key === key ? { ...line, ...changes } : line)))
  }

  function handleLineSelect(key) {
    return (productId) => {
      updateLine(key, { productId })
      if (productId) ensureTiersLoaded(productId)
    }
  }

  function addLine() {
    setItems((prev) => [...prev, makeEmptyLine()])
  }

  function removeLine(key) {
    setItems((prev) => prev.filter((line) => line.key !== key))
  }

  function addServiceToLine(lineKey) {
    setItems((prev) =>
      prev.map((line) => (line.key === lineKey ? { ...line, services: [...line.services, makeEmptyService()] } : line))
    )
  }

  function updateService(lineKey, serviceKey, changes) {
    setItems((prev) =>
      prev.map((line) =>
        line.key === lineKey
          ? { ...line, services: line.services.map((s) => (s.key === serviceKey ? { ...s, ...changes } : s)) }
          : line
      )
    )
  }

  function removeService(lineKey, serviceKey) {
    setItems((prev) =>
      prev.map((line) =>
        line.key === lineKey ? { ...line, services: line.services.filter((s) => s.key !== serviceKey) } : line
      )
    )
  }

  function productUnitPriceFor(line) {
    const product = productMap[line.productId]
    if (!product) return undefined

    const quantity = Number(line.quantity)
    const tiers = tiersByProductId[line.productId]
    if (Number.isFinite(quantity) && quantity > 0 && tiers && tiers.length > 0) {
      const applicableTier = tiers
        .filter((tier) => quantity >= tier.min_quantity)
        .sort((a, b) => b.min_quantity - a.min_quantity)[0]
      if (applicableTier) return applicableTier.unit_price
    }
    return product.selling_price
  }

  function productSubtotalFor(line) {
    const unitPrice = productUnitPriceFor(line)
    const quantity = Number(line.quantity)
    if (unitPrice == null || !Number.isFinite(quantity) || quantity <= 0) return null
    return unitPrice * quantity
  }

  function serviceUnitPriceFor(serviceRow) {
    return serviceMap[serviceRow.serviceId]?.price
  }

  function serviceSubtotalFor(serviceRow) {
    const unitPrice = serviceUnitPriceFor(serviceRow)
    const quantity = Number(serviceRow.quantity)
    if (unitPrice == null || !Number.isFinite(quantity) || quantity <= 0) return null
    return unitPrice * quantity
  }

  // Services with an incomplete/invalid quantity are dropped from the
  // submitted payload rather than blocking the whole line - same
  // "quietly excluded, not a hard stop" precedent the line-level
  // quantityIssue check already follows below.
  function validServicesFor(line) {
    return line.services.filter((s) => s.serviceId && !quantityIssue(s.quantity))
  }

  // A line's total is its own product subtotal plus every attached
  // service's subtotal - shown as the one "Line total" figure per line,
  // and summed across lines for the form's overall Subtotal.
  function lineTotalFor(line) {
    const productSubtotal = productSubtotalFor(line)
    if (productSubtotal == null) return null
    const servicesTotal = validServicesFor(line).reduce((sum, s) => sum + (serviceSubtotalFor(s) || 0), 0)
    return productSubtotal + servicesTotal
  }

  const validLines = items.filter((line) => line.productId && !quantityIssue(line.quantity))
  const subtotal = validLines.reduce((sum, line) => sum + (lineTotalFor(line) || 0), 0)
  // Clamped to [0, 100] on input (see the field's onChange below), but
  // clamped again here defensively since discountPercentInput could in
  // principle still hold a stray out-of-range value (e.g. programmatic
  // state changes) - this is what stops a >100% discount from ever driving
  // grandTotal negative on screen, which is the actual bug: noValidate
  // meant the input's own min/max attributes never enforced this at all.
  const discountPercent = Math.min(100, Math.max(0, Number(discountPercentInput) || 0))
  // discount_amount sent to the API is always a computed dollar figure - the
  // backend only ever accepts/stores a dollar amount, never a percentage.
  const discountValue = Math.round(subtotal * (discountPercent / 100) * 100) / 100
  const grandTotal = subtotal - discountValue
  const dueDateMissing = paymentStatus === 'unpaid' && !dueDate
  const paymentRefIssue = paymentReferenceIssue(paymentMethod, paymentReference)
  const canSubmitSale = validLines.length > 0 && !dueDateMissing && !paymentRefIssue

  function handleSubmit(event) {
    event.preventDefault()
    if (!canSubmitSale) return

    const payload = {
      channel,
      payment_status: paymentStatus,
      items: validLines.map((line) => {
        const attachedServices = validServicesFor(line)
        return {
          product_id: Number(line.productId),
          quantity: Number(line.quantity),
          ...(attachedServices.length > 0
            ? {
                services: attachedServices.map((s) => ({
                  service_id: Number(s.serviceId),
                  quantity: Number(s.quantity),
                })),
              }
            : {}),
        }
      }),
    }
    if (customerId) payload.customer_id = Number(customerId)
    if (paymentStatus === 'unpaid' && dueDate) payload.due_date = dueDate
    if (paymentMethod) payload.payment_method = paymentMethod
    if (paymentMethod && paymentReference.trim()) payload.payment_reference = paymentReference.trim()
    if (discountPercentInput) payload.discount_amount = discountValue

    onSubmit(payload)
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 px-4">
      <div className="max-h-[90vh] w-full max-w-3xl overflow-y-auto rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl sm:p-8">
        <div className="mb-6 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-accent-50 text-accent-600">
              <ShoppingCart size={18} />
            </div>
            <div>
              <h2 className="text-lg font-semibold text-slate-900">New sale</h2>
              <p className="text-xs text-slate-500">Record a transaction</p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="rounded-lg p-1.5 text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-600"
          >
            <X size={20} />
          </button>
        </div>

        {error && (
          <div
            role="alert"
            className="mb-5 flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3.5 py-3 text-sm text-red-700"
          >
            <AlertCircle size={16} className="mt-0.5 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        <form className="space-y-6" onSubmit={handleSubmit} noValidate>
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label htmlFor="customer_id" className={labelClasses}>
                Customer
              </label>
              <div className="mt-1.5">
                <SearchableSelect
                  id="customer_id"
                  ariaLabel="Customer"
                  value={customerId}
                  onChange={setCustomerId}
                  options={customerOptions}
                  placeholder="Search customers…"
                />
              </div>
            </div>

            <div>
              <label htmlFor="channel" className={labelClasses}>
                Channel
              </label>
              <select
                id="channel"
                value={channel}
                onChange={(event) => setChannel(event.target.value)}
                className={`mt-1.5 ${inputClasses}`}
              >
                <option value="in_store">In-store</option>
                <option value="online">Online</option>
              </select>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-4">
            <div>
              <label htmlFor="payment_status" className={labelClasses}>
                Payment status
              </label>
              <select
                id="payment_status"
                value={paymentStatus}
                onChange={handlePaymentStatusChange}
                className={`mt-1.5 ${inputClasses}`}
              >
                <option value="paid">Paid</option>
                <option value="unpaid">Unpaid</option>
              </select>
            </div>

            {paymentStatus === 'unpaid' && (
              <div>
                <label htmlFor="due_date" className={labelClasses}>
                  Due date
                </label>
                <input
                  id="due_date"
                  type="date"
                  required
                  value={dueDate}
                  onChange={(event) => setDueDate(event.target.value)}
                  className={`mt-1.5 ${inputClasses} ${dueDateMissing ? 'border-red-300' : ''}`}
                />
                {dueDateMissing && <p className="mt-1 text-xs text-red-600">Due date is required for an unpaid sale.</p>}
              </div>
            )}
          </div>

          <div className="grid grid-cols-2 gap-4">
            <div>
              <label htmlFor="payment_method" className={labelClasses}>
                Payment method
              </label>
              <select
                id="payment_method"
                value={paymentMethod}
                onChange={(event) => {
                  setPaymentMethod(event.target.value)
                  // Cleared rather than carried over - a value typed for one
                  // method's shape (e.g. 4 digits for card) would otherwise
                  // sit silently in a field that now expects something else
                  // (e.g. a cheque number) after switching.
                  setPaymentReference('')
                }}
                className={`mt-1.5 ${inputClasses}`}
              >
                <option value="">Not recorded</option>
                {Object.entries(PAYMENT_METHOD_LABELS).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </div>

            <PaymentReferenceField
              id="payment_reference"
              paymentMethod={paymentMethod}
              value={paymentReference}
              onChange={setPaymentReference}
              issue={paymentRefIssue}
            />
          </div>

          <div className="grid grid-cols-2 gap-4">
            <div>
              <label htmlFor="discount_percent" className={labelClasses}>
                Discount %
              </label>
              <input
                id="discount_percent"
                type="number"
                min="0"
                max="100"
                step="0.01"
                placeholder="0"
                value={discountPercentInput}
                onChange={(event) => {
                  const raw = event.target.value
                  // Clamped here rather than relying on the input's own
                  // min/max attributes, which do nothing on a `noValidate`
                  // form - without this, a value over 100 used to drive the
                  // displayed grand total negative before the backend's own
                  // 400 ever had a chance to reject it.
                  if (raw === '') {
                    setDiscountPercentInput('')
                    return
                  }
                  const num = Number(raw)
                  setDiscountPercentInput(Number.isFinite(num) ? String(Math.min(100, Math.max(0, num))) : raw)
                }}
                className={`mt-1.5 ${inputClasses}`}
              />
            </div>
          </div>

          <div>
            <div className="mb-3 flex items-center justify-between">
              <span className={labelClasses}>Line items</span>
              <button
                type="button"
                onClick={addLine}
                className="flex items-center gap-1.5 text-sm font-medium text-accent-600 transition-colors hover:text-accent-700"
              >
                <Plus size={16} />
                Add line
              </button>
            </div>

            {items.length === 0 && (
              <p className="rounded-xl border border-dashed border-slate-300 px-3.5 py-4 text-center text-sm text-slate-400">
                No line items yet. Click &ldquo;Add line&rdquo; to add one.
              </p>
            )}

            <div className="space-y-3">
              {items.map((line, index) => {
                const unitPrice = productUnitPriceFor(line)
                const lineTotal = lineTotalFor(line)
                const baseSellingPrice = productMap[line.productId]?.selling_price
                const bulkPriceActive =
                  unitPrice != null && baseSellingPrice != null && Number(unitPrice) < Number(baseSellingPrice)
                const productOptions = buildProductOptions(products, line.categoryFilter)
                const qtyIssue = line.productId ? quantityIssue(line.quantity) : null
                // Services already on this line are excluded from every
                // other row's own dropdown (each service line's own
                // current selection stays in its own list) - picking the
                // same service twice on one line would just be two rows
                // silently competing to represent the same attachment.
                return (
                  <div key={line.key} className="rounded-xl border border-slate-200 bg-slate-50/70 p-3.5">
                    <div className="mb-2.5 flex items-center justify-between">
                      <span className="text-xs font-semibold tracking-wide text-slate-400 uppercase">
                        Line {index + 1}
                      </span>
                      <button
                        type="button"
                        onClick={() => removeLine(line.key)}
                        aria-label="Remove line"
                        className="rounded-lg p-1.5 text-slate-400 transition-colors hover:bg-red-50 hover:text-red-600"
                      >
                        <Trash2 size={15} />
                      </button>
                    </div>

                    <div className="flex flex-col gap-2.5 sm:flex-row">
                      <div className="w-full sm:w-32 sm:shrink-0">
                        <select
                          aria-label="Filter by category"
                          value={line.categoryFilter}
                          onChange={(event) => {
                            const nextFilter = event.target.value
                            // Clear the selection if it no longer matches
                            // the new filter, instead of leaving the picker
                            // blank while the price/subtotal on this same
                            // line keep silently showing the now-hidden
                            // product's numbers underneath.
                            const stillMatches = productMatchesFilter(line, products, nextFilter)
                            updateLine(line.key, {
                              categoryFilter: nextFilter,
                              ...(stillMatches ? {} : { productId: '' }),
                            })
                          }}
                          className={`${inputClasses} bg-white text-xs`}
                        >
                          <option value="all">All</option>
                          {categories.map((category) => (
                            <option key={category.id} value={String(category.id)}>
                              {category.name}
                            </option>
                          ))}
                        </select>
                      </div>

                      <div className="min-w-0 flex-1">
                        <SearchableSelect
                          ariaLabel="Product"
                          value={line.productId}
                          onChange={handleLineSelect(line.key)}
                          options={productOptions}
                          placeholder="Select a product…"
                        />
                      </div>
                    </div>

                    <div className="mt-3 flex flex-wrap items-center gap-x-6 gap-y-2 border-t border-slate-200 pt-3">
                      <div className="flex items-center gap-2">
                        <label className="text-xs font-medium text-slate-500">Qty</label>
                        <input
                          type="number"
                          min="1"
                          step="1"
                          aria-label="Quantity"
                          value={line.quantity}
                          onChange={(event) => updateLine(line.key, { quantity: event.target.value })}
                          className={`${inputClasses} w-16 bg-white ${qtyIssue ? 'border-red-300' : ''}`}
                        />
                      </div>

                      <div className="flex items-center gap-1.5 text-sm text-slate-600">
                        <span>{unitPrice != null ? formatCurrency(unitPrice) : '-'}</span>
                        {bulkPriceActive && (
                          <span className="inline-flex shrink-0 items-center rounded-full bg-accent-100 px-1.5 py-0.5 text-[10px] font-medium text-accent-700">
                            Bulk price
                          </span>
                        )}
                      </div>

                      <div className="ml-auto text-right">
                        <p className="text-[11px] font-medium text-slate-400">Line total</p>
                        <p className="text-base font-semibold text-slate-900 tabular-nums">
                          {lineTotal != null ? formatCurrency(lineTotal) : '-'}
                        </p>
                      </div>
                    </div>
                    {qtyIssue && <p className="mt-2 text-xs text-red-600">{qtyIssue}</p>}

                    {/* Services attached to this product line - a clean
                        line with none shows nothing here at all besides
                        the "+ Add service" control below. */}
                    {line.services.length > 0 && (
                      <div className="mt-3 space-y-2 border-t border-slate-200 pt-3">
                        {line.services.map((serviceRow) => {
                          const rowUnitPrice = serviceUnitPriceFor(serviceRow)
                          const rowSubtotal = serviceSubtotalFor(serviceRow)
                          const rowQtyIssue = serviceRow.serviceId ? quantityIssue(serviceRow.quantity) : null
                          const usedElsewhereOnLine = line.services
                            .filter((s) => s.key !== serviceRow.key)
                            .map((s) => s.serviceId)
                          return (
                            <div key={serviceRow.key} className="flex flex-wrap items-center gap-2 pl-2">
                              <span className="text-xs text-slate-300">+</span>
                              <select
                                aria-label="Service"
                                value={serviceRow.serviceId}
                                onChange={(event) =>
                                  updateService(line.key, serviceRow.key, { serviceId: event.target.value })
                                }
                                className={`${inputClasses} min-w-0 flex-1 bg-white py-2 text-xs`}
                              >
                                <option value="">Select a service…</option>
                                {services
                                  .filter((service) => !usedElsewhereOnLine.includes(String(service.id)))
                                  .map((service) => (
                                    <option key={service.id} value={String(service.id)}>
                                      {service.name}
                                    </option>
                                  ))}
                              </select>
                              <input
                                type="number"
                                min="1"
                                step="1"
                                aria-label="Service quantity"
                                value={serviceRow.quantity}
                                onChange={(event) =>
                                  updateService(line.key, serviceRow.key, { quantity: event.target.value })
                                }
                                className={`${inputClasses} w-14 shrink-0 bg-white py-2 text-xs ${rowQtyIssue ? 'border-red-300' : ''}`}
                              />
                              <span className="w-16 shrink-0 text-right text-xs text-slate-500 tabular-nums">
                                {rowUnitPrice != null ? formatCurrency(rowUnitPrice) : '-'}
                              </span>
                              <span className="w-16 shrink-0 text-right text-xs font-medium text-slate-600 tabular-nums">
                                {rowSubtotal != null ? formatCurrency(rowSubtotal) : '-'}
                              </span>
                              <button
                                type="button"
                                onClick={() => removeService(line.key, serviceRow.key)}
                                aria-label="Remove service"
                                className="shrink-0 rounded p-1 text-slate-400 transition-colors hover:bg-red-50 hover:text-red-600"
                              >
                                <X size={13} />
                              </button>
                              {rowQtyIssue && <p className="w-full pl-5 text-xs text-red-600">{rowQtyIssue}</p>}
                            </div>
                          )
                        })}
                      </div>
                    )}
                    <button
                      type="button"
                      onClick={() => addServiceToLine(line.key)}
                      className="mt-2.5 flex items-center gap-1 text-xs font-medium text-accent-600 transition-colors hover:text-accent-700"
                    >
                      <Plus size={12} />
                      Add service
                    </button>
                  </div>
                )
              })}
            </div>

            <div className="mt-4 space-y-2 rounded-xl border border-slate-200 bg-slate-50 p-4">
              <div className="flex items-center justify-between text-sm">
                <span className="text-slate-500">Subtotal</span>
                <span className="font-medium text-slate-700 tabular-nums">{formatCurrency(subtotal)}</span>
              </div>
              <div className="flex items-center justify-between text-sm">
                <span className="text-slate-500">
                  Discount{discountPercent > 0 ? ` (${discountPercent}%)` : ''}
                </span>
                <span className="font-medium text-slate-700 tabular-nums">
                  {discountValue > 0 ? `-${formatCurrency(discountValue)}` : formatCurrency(0)}
                </span>
              </div>
              <div className="flex items-center justify-between border-t border-slate-200 pt-2.5">
                <span className="text-sm font-semibold text-slate-900">Total</span>
                <span className="text-xl font-semibold text-slate-900 tabular-nums">
                  {formatCurrency(grandTotal)}
                </span>
              </div>
            </div>
          </div>

          <div className="flex items-center justify-end gap-3 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg px-4 py-2.5 text-sm font-semibold text-slate-600 transition-colors hover:bg-slate-100"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting || !canSubmitSale}
              className="rounded-lg bg-accent-600 px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-accent-700 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {submitting ? 'Saving…' : 'Save'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

function ConfirmMarkPaidDialog({ sale, submitting, error, onConfirm, onCancel }) {
  // Same structured proof/traceability create_sale already requires for a
  // sale recorded already-paid - marking an existing sale paid is the same
  // real-world event (money actually changed hands) and previously left
  // payment_method/payment_reference silently unset, showing "Not
  // recorded" forever afterward. Reuses the exact same fields/validation
  // (PAYMENT_METHOD_LABELS/PaymentReferenceField/paymentReferenceIssue)
  // rather than a separate implementation.
  const [paymentMethod, setPaymentMethod] = useState('')
  const [paymentReference, setPaymentReference] = useState('')
  const refIssue = paymentReferenceIssue(paymentMethod, paymentReference)
  const canConfirm = Boolean(paymentMethod) && !refIssue

  function handleConfirm() {
    if (!canConfirm) return
    const payload = { payment_method: paymentMethod }
    if (paymentReference.trim()) payload.payment_reference = paymentReference.trim()
    onConfirm(payload)
  }

  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-slate-900/50 px-4">
      <div className="w-full max-w-sm rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-emerald-50 text-emerald-600">
            <CheckCircle2 size={18} />
          </div>
          <h2 className="text-lg font-semibold text-slate-900">Mark as paid</h2>
        </div>
        <p className="mt-4 text-sm text-slate-600">
          Mark sale <span className="font-medium text-slate-900">#{sale.id}</span> as paid? This
          clears its due date.
        </p>

        <div className="mt-4 space-y-4">
          <div>
            <label htmlFor="mark_paid_method" className={labelClasses}>
              Payment method
            </label>
            <select
              id="mark_paid_method"
              value={paymentMethod}
              onChange={(event) => {
                setPaymentMethod(event.target.value)
                setPaymentReference('')
              }}
              className={`mt-1.5 ${inputClasses}`}
            >
              <option value="">Select a method…</option>
              {Object.entries(PAYMENT_METHOD_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </div>

          <PaymentReferenceField
            id="mark_paid_reference"
            paymentMethod={paymentMethod}
            value={paymentReference}
            onChange={setPaymentReference}
            issue={refIssue}
          />
        </div>

        {error && (
          <div
            role="alert"
            className="mt-4 flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3.5 py-3 text-sm text-red-700"
          >
            <AlertCircle size={16} className="mt-0.5 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        <div className="mt-6 flex items-center justify-end gap-3">
          <button
            type="button"
            onClick={onCancel}
            className="rounded-lg px-4 py-2.5 text-sm font-semibold text-slate-600 transition-colors hover:bg-slate-100"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={handleConfirm}
            disabled={submitting || !canConfirm}
            className="rounded-lg bg-emerald-600 px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-emerald-700 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {submitting ? 'Marking…' : 'Mark as Paid'}
          </button>
        </div>
      </div>
    </div>
  )
}

// A single past return, nested under the line item it was returned from -
// same visual language as an attached service's own sub-row (muted,
// indented), but tinted red/negative since it subtracts from what the line
// still represents rather than adding to it. `indent` pushes it one level
// further when the parent row is itself already an indented attached
// service, so the nesting stays visually legible three levels deep.
function ReturnRecordRow({ ret, indent, formatCurrency }) {
  return (
    <tr className="bg-red-50/40 text-xs">
      <td className={`py-1.5 pr-4 ${indent ? 'pl-14' : 'pl-9'} text-red-700`} colSpan={3}>
        <Undo2 size={11} className="mr-1.5 inline-block text-red-300" />
        Returned {ret.quantity} on {formatDate(ret.returned_at)} - {ret.reason}
      </td>
      <td className="py-1.5 pr-4 text-right font-medium text-red-700 tabular-nums">
        -{formatCurrency(ret.amount)}
      </td>
      <td className="py-1.5 pr-4 text-right text-red-500">
        {ret.refund_method ? (
          <>
            via {PAYMENT_METHOD_LABELS[ret.refund_method] || ret.refund_method}
            {ret.refund_reference ? ` (${ret.refund_reference})` : ''}
          </>
        ) : (
          'No refund (unpaid sale)'
        )}
      </td>
    </tr>
  )
}

function ReturnItemModal({ sale, item, submitting, error, onSubmit, onClose }) {
  const formatCurrency = useFormatCurrency()
  const remaining = item.quantity - item.returned_quantity
  // An unpaid sale never had money change hands - there's nothing to
  // refund, so the whole refund method/reference step is skipped entirely
  // and the return just reduces what's still owed on the sale.
  const isUnpaid = sale.payment_status === 'unpaid'

  const [quantity, setQuantity] = useState(String(remaining))
  const [reason, setReason] = useState('')
  const [refundMethod, setRefundMethod] = useState('')
  const [refundReference, setRefundReference] = useState('')

  const qtyIssue = (() => {
    if (quantity === '') return 'Enter a quantity.'
    const num = Number(quantity)
    if (!Number.isFinite(num) || num <= 0) return 'Quantity must be a positive whole number.'
    if (!Number.isInteger(num)) return 'Quantity must be a whole number, not a fraction.'
    if (num > remaining) return `Only ${remaining} remain returnable on this line.`
    return null
  })()
  const refundRefIssue = isUnpaid ? null : paymentReferenceIssue(refundMethod, refundReference)
  const canSubmit = !qtyIssue && reason.trim().length > 0 && (isUnpaid || refundMethod) && !refundRefIssue

  function handleSubmit(event) {
    event.preventDefault()
    if (!canSubmit) return
    const payload = {
      sale_item_id: item.id,
      quantity: Number(quantity),
      reason: reason.trim(),
    }
    if (!isUnpaid) {
      payload.refund_method = refundMethod
      if (refundReference.trim()) payload.refund_reference = refundReference.trim()
    }
    onSubmit(payload)
  }

  const itemName = item.product_name || item.service_name

  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-slate-900/50 px-4">
      <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-red-50 text-red-600">
            <Undo2 size={18} />
          </div>
          <div>
            <h2 className="text-lg font-semibold text-slate-900">Return item</h2>
            <p className="text-xs text-slate-500">
              {itemName} · Sale #{sale.id}
            </p>
          </div>
        </div>

        {error && (
          <div
            role="alert"
            className="mt-4 flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3.5 py-3 text-sm text-red-700"
          >
            <AlertCircle size={16} className="mt-0.5 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        <form className="mt-5 space-y-4" onSubmit={handleSubmit} noValidate>
          <div>
            <label htmlFor="return_quantity" className={labelClasses}>
              Quantity to return
            </label>
            <input
              id="return_quantity"
              type="number"
              min="1"
              max={remaining}
              step="1"
              value={quantity}
              onChange={(event) => setQuantity(event.target.value)}
              className={`mt-1.5 ${inputClasses} ${qtyIssue ? 'border-red-300' : ''}`}
            />
            <p className="mt-1 text-xs text-slate-400">
              {remaining} of {item.quantity} still returnable
              {item.returned_quantity > 0 ? ` (${item.returned_quantity} already returned)` : ''} · unit price{' '}
              {formatCurrency(item.unit_price)}
            </p>
            {!qtyIssue && quantity && (
              <p className="mt-1 text-xs font-medium text-slate-600">
                {isUnpaid ? 'Amount deducted from balance owed' : 'Refund amount'}:{' '}
                {formatCurrency(Number(quantity) * item.unit_price)}
              </p>
            )}
            {qtyIssue && <p className="mt-1 text-xs text-red-600">{qtyIssue}</p>}
          </div>

          <div>
            <label htmlFor="return_reason" className={labelClasses}>
              Reason
            </label>
            <textarea
              id="return_reason"
              rows={2}
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              placeholder="e.g. Damaged on arrival"
              className={`mt-1.5 ${inputClasses}`}
            />
          </div>

          {isUnpaid ? (
            <p className="rounded-lg bg-amber-50 px-3.5 py-2.5 text-xs text-amber-700">
              This sale is unpaid - there's nothing to refund. This return will simply reduce the amount still owed.
            </p>
          ) : (
            <>
              <div>
                <label htmlFor="refund_method" className={labelClasses}>
                  Refund method
                </label>
                <select
                  id="refund_method"
                  value={refundMethod}
                  onChange={(event) => {
                    setRefundMethod(event.target.value)
                    setRefundReference('')
                  }}
                  className={`mt-1.5 ${inputClasses}`}
                >
                  <option value="">Select a method…</option>
                  {Object.entries(PAYMENT_METHOD_LABELS).map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </select>
              </div>

              <PaymentReferenceField
                id="refund_reference"
                paymentMethod={refundMethod}
                value={refundReference}
                onChange={setRefundReference}
                issue={refundRefIssue}
              />
            </>
          )}

          <p className="rounded-lg bg-slate-50 px-3.5 py-2.5 text-xs text-slate-500">
            Returned stock is not added back to inventory - this only records the return
            {isUnpaid ? '' : ' and its refund'}.
          </p>

          <div className="flex items-center justify-end gap-3 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg px-4 py-2.5 text-sm font-semibold text-slate-600 transition-colors hover:bg-slate-100"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting || !canSubmit}
              className="rounded-lg bg-red-600 px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-red-700 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {submitting ? 'Processing…' : 'Confirm Return'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

function SaleDetailModal({ sale, products, canMutate, canMarkPaid, onClose, onUpdated }) {
  const formatCurrency = useFormatCurrency()
  const productMap = useMemo(() => Object.fromEntries(products.map((p) => [p.id, p])), [products])

  const [downloadingInvoice, setDownloadingInvoice] = useState(false)
  const [downloadError, setDownloadError] = useState('')

  const [confirmingMarkPaid, setConfirmingMarkPaid] = useState(false)
  const [markingPaid, setMarkingPaid] = useState(false)
  const [markPaidError, setMarkPaidError] = useState('')

  const [returningItem, setReturningItem] = useState(null)
  const [submittingReturn, setSubmittingReturn] = useState(false)
  const [returnError, setReturnError] = useState('')

  async function handleReturnSubmit(payload) {
    setSubmittingReturn(true)
    setReturnError('')
    try {
      await createSaleReturn(sale.id, payload)
      // The return changes nested items[].returns/returned_quantity, not
      // any top-level Sale field the create response itself would carry -
      // refetching the whole sale is the simplest way to get every
      // affected line back in sync, same as how the rest of this modal
      // already treats "one authoritative GET" as the source of truth.
      const refreshed = await getSale(sale.id)
      onUpdated(refreshed)
      setReturningItem(null)
    } catch (err) {
      setReturnError(extractErrorMessage(err, 'Failed to record return.'))
    } finally {
      setSubmittingReturn(false)
    }
  }

  async function handleMarkPaidConfirm(payload) {
    setMarkingPaid(true)
    setMarkPaidError('')
    try {
      const updated = await markSalePaid(sale.id, payload)
      onUpdated(updated)
      setConfirmingMarkPaid(false)
    } catch (err) {
      setMarkPaidError(extractErrorMessage(err, 'Failed to mark sale as paid.'))
    } finally {
      setMarkingPaid(false)
    }
  }

  async function handleDownloadInvoice() {
    setDownloadingInvoice(true)
    setDownloadError('')
    try {
      const response = await api.get(`/sales/${sale.id}/invoice`, { responseType: 'blob' })
      const url = window.URL.createObjectURL(new Blob([response.data], { type: 'application/pdf' }))
      const link = document.createElement('a')
      link.href = url
      link.download = `invoice-${sale.id}.pdf`
      document.body.appendChild(link)
      link.click()
      link.remove()
      window.URL.revokeObjectURL(url)
    } catch (err) {
      setDownloadError(extractErrorMessage(err, 'Failed to download invoice.'))
    } finally {
      setDownloadingInvoice(false)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 px-4">
      <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl sm:p-8">
        <div className="mb-6 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-accent-50 text-accent-600">
              <Receipt size={18} />
            </div>
            <div className="flex items-center gap-2.5">
              <h2 className="text-lg font-semibold text-slate-900">Sale #{sale.id}</h2>
              {isSaleFullyReturned(sale) ? (
                <FullyReturnedBadge />
              ) : (
                <PaymentStatusPill status={sale.payment_status} />
              )}
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="rounded-lg p-1.5 text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-600"
          >
            <X size={20} />
          </button>
        </div>

        <dl className="grid grid-cols-2 gap-x-6 gap-y-4 rounded-xl border border-slate-200 bg-slate-50 p-4 text-sm sm:p-5">
          <div>
            <dt className="text-xs font-medium tracking-wide text-slate-400 uppercase">Customer</dt>
            <dd className="mt-0.5 font-medium text-slate-900">{sale.customer_name || 'Walk-in'}</dd>
          </div>
          <div>
            <dt className="text-xs font-medium tracking-wide text-slate-400 uppercase">Recorded by</dt>
            <dd className="mt-0.5 font-medium text-slate-900">{sale.user_name || `User #${sale.user_id}`}</dd>
          </div>
          <div>
            <dt className="text-xs font-medium tracking-wide text-slate-400 uppercase">Date</dt>
            <dd className="mt-0.5 font-medium text-slate-900">{formatDate(sale.sale_date)}</dd>
          </div>
          <div>
            <dt className="text-xs font-medium tracking-wide text-slate-400 uppercase">Channel</dt>
            <dd className="mt-0.5 font-medium text-slate-900">{CHANNEL_LABELS[sale.channel] || sale.channel}</dd>
          </div>
          {sale.payment_status === 'unpaid' && (
            <div>
              <dt className="text-xs font-medium tracking-wide text-slate-400 uppercase">Due date</dt>
              <dd className="mt-0.5 font-medium text-slate-900">{formatDate(sale.due_date)}</dd>
            </div>
          )}
          <div>
            <dt className="text-xs font-medium tracking-wide text-slate-400 uppercase">Payment method</dt>
            <dd className="mt-0.5 font-medium text-slate-900">
              {PAYMENT_METHOD_LABELS[sale.payment_method] || 'Not recorded'}
            </dd>
          </div>
          {sale.payment_reference && (
            <div>
              <dt className="text-xs font-medium tracking-wide text-slate-400 uppercase">
                {PAYMENT_REFERENCE_CONFIG[sale.payment_method]?.label || 'Reference'}
              </dt>
              <dd className="mt-0.5 font-medium text-slate-900">{sale.payment_reference}</dd>
            </div>
          )}
        </dl>

        <div className="mt-6 overflow-hidden rounded-xl border border-slate-200">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 bg-slate-50 text-xs font-medium tracking-wide text-slate-500 uppercase">
              <tr>
                <th className="px-4 py-2.5">Item</th>
                <th className="px-4 py-2.5 text-right">Qty</th>
                <th className="px-4 py-2.5 text-right">Unit price</th>
                <th className="px-4 py-2.5 text-right">Subtotal</th>
                <th className="px-4 py-2.5 text-right">Returns</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {sale.items.flatMap((item) => {
                // Best-effort only: sale_items doesn't record which tier (if any)
                // applied at sale time, so this compares the snapshotted unit_price
                // against the product's *current* selling_price. A price edit made
                // after this sale would make this comparison wrong either way.
                const currentSellingPrice =
                  item.product_id != null ? productMap[item.product_id]?.selling_price : undefined
                const bulkPriceApplied =
                  currentSellingPrice != null && Number(item.unit_price) < Number(currentSellingPrice)
                const remaining = item.quantity - item.returned_quantity
                const rows = [
                  <tr key={item.id}>
                    <td className="px-4 py-2.5 text-slate-900">
                      {item.product_name || item.service_name}
                      {item.service_id != null && (
                        <span className="ml-2 text-xs text-slate-400">(service)</span>
                      )}
                    </td>
                    <td className="px-4 py-2.5 text-right text-slate-600 tabular-nums">{item.quantity}</td>
                    <td className="px-4 py-2.5 text-right text-slate-600 tabular-nums">
                      {formatCurrency(item.unit_price)}
                      {bulkPriceApplied && (
                        <span className="ml-2 inline-flex items-center rounded-full bg-accent-100 px-1.5 py-0.5 text-[10px] font-medium text-accent-700">
                          Bulk price
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-2.5 text-right font-medium text-slate-900 tabular-nums">
                      {formatCurrency(item.subtotal)}
                    </td>
                    <td className="px-4 py-2.5 text-right">
                      {canMutate && remaining > 0 && (
                        <button
                          type="button"
                          onClick={() => setReturningItem(item)}
                          className="text-xs font-medium text-red-600 transition-colors hover:text-red-700 hover:underline"
                        >
                          Return
                        </button>
                      )}
                    </td>
                  </tr>,
                ]
                for (const ret of item.returns) {
                  rows.push(<ReturnRecordRow key={`return-${ret.id}`} ret={ret} formatCurrency={formatCurrency} />)
                }
                // Services attached to this product line - indented and
                // muted underneath it rather than a separate flat row, so
                // it reads as "part of this line" not its own item.
                for (const service of item.services) {
                  // Services are never returnable, unlike the product line
                  // they're attached to above - no Return button here at
                  // all (see propose_return_sale_item's/create_sale_return's
                  // own rejection of a service line item on the backend).
                  rows.push(
                    <tr key={service.id} className="bg-slate-50/60">
                      <td className="py-2 pr-4 pl-9 text-slate-600">
                        <span className="mr-1.5 text-slate-300">+</span>
                        {service.service_name}
                      </td>
                      <td className="py-2 pr-4 text-right text-slate-500 tabular-nums">{service.quantity}</td>
                      <td className="py-2 pr-4 text-right text-slate-500 tabular-nums">
                        {formatCurrency(service.unit_price)}
                      </td>
                      <td className="py-2 pr-4 text-right text-slate-600 tabular-nums">
                        {formatCurrency(service.subtotal)}
                      </td>
                      <td className="py-2 pr-4 text-right" />
                    </tr>
                  )
                  for (const ret of service.returns) {
                    rows.push(<ReturnRecordRow key={`return-${ret.id}`} ret={ret} indent formatCurrency={formatCurrency} />)
                  }
                }
                return rows
              })}
            </tbody>
          </table>
        </div>

        <div className="mt-4 space-y-2 rounded-xl border border-slate-200 bg-slate-50 p-4">
          <div className="flex items-center justify-between text-sm">
            <span className="text-slate-500">Subtotal</span>
            <span className="font-medium text-slate-700 tabular-nums">
              {formatCurrency(sumSaleItemSubtotals(sale.items))}
            </span>
          </div>
          <div className="flex items-center justify-between text-sm">
            <span className="text-slate-500">Discount</span>
            <span className="font-medium text-slate-700 tabular-nums">
              {Number(sale.discount_amount) > 0
                ? `-${formatCurrency(sale.discount_amount)}`
                : formatCurrency(0)}
            </span>
          </div>
          {Number(sale.total_returned_amount) > 0 && (
            <div className="flex items-center justify-between text-sm">
              <span className="text-red-600">Returned</span>
              <span className="font-medium text-red-600 tabular-nums">
                -{formatCurrency(sale.total_returned_amount)}
              </span>
            </div>
          )}
          <div className="flex items-center justify-between border-t border-slate-200 pt-2.5">
            <span className="text-sm font-semibold text-slate-900">Total</span>
            <span className="text-xl font-semibold text-slate-900 tabular-nums">
              {formatCurrency(sale.net_total ?? sale.total_amount)}
            </span>
          </div>
        </div>

        {downloadError && (
          <div
            role="alert"
            className="mt-4 flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3.5 py-3 text-sm text-red-700"
          >
            <AlertCircle size={16} className="mt-0.5 shrink-0" />
            <span>{downloadError}</span>
          </div>
        )}

        <div className="mt-6 flex items-center justify-end gap-3">
          {canMarkPaid && sale.payment_status === 'unpaid' && (
            <button
              type="button"
              onClick={() => setConfirmingMarkPaid(true)}
              className="flex items-center gap-2 rounded-lg bg-emerald-600 px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-emerald-700"
            >
              <CheckCircle2 size={16} />
              Mark as Paid
            </button>
          )}
          <button
            type="button"
            onClick={handleDownloadInvoice}
            disabled={downloadingInvoice}
            className="flex items-center gap-2 rounded-lg border border-slate-300 px-4 py-2.5 text-sm font-semibold text-slate-700 transition-colors hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-60"
          >
            <Download size={16} />
            {downloadingInvoice ? 'Downloading…' : 'Download Invoice'}
          </button>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg px-4 py-2.5 text-sm font-semibold text-slate-600 transition-colors hover:bg-slate-100"
          >
            Close
          </button>
        </div>
      </div>

      {confirmingMarkPaid && (
        <ConfirmMarkPaidDialog
          sale={sale}
          submitting={markingPaid}
          error={markPaidError}
          onConfirm={handleMarkPaidConfirm}
          onCancel={() => {
            setConfirmingMarkPaid(false)
            setMarkPaidError('')
          }}
        />
      )}

      {returningItem && (
        <ReturnItemModal
          sale={sale}
          item={returningItem}
          submitting={submittingReturn}
          error={returnError}
          onSubmit={handleReturnSubmit}
          onClose={() => {
            setReturningItem(null)
            setReturnError('')
          }}
        />
      )}
    </div>
  )
}

export default function Sales() {
  const { user } = useAuth()
  // Mirrors the backend's CREATE_ROLES for sales - creating a sale or
  // processing a return requires sales_manager/business_owner; inventory_manager
  // has no access at all here, financial_analyst has mark-paid only (see
  // canMarkPaid below).
  const canMutate = user?.role === 'business_owner' || user?.role === 'sales_manager'
  // Mirrors the backend's MARK_PAID_ROLES - a narrower permission than
  // canMutate above: Finance Manager (financial_analyst) can mark an
  // existing sale as paid without being able to create one or process a
  // return, since recording that a payment came in is a finance task.
  const canMarkPaid = canMutate || user?.role === 'financial_analyst'
  const formatCurrency = useFormatCurrency()

  const [sales, setSales] = useState([])
  const [total, setTotal] = useState(0)
  const [totalPages, setTotalPages] = useState(1)
  const [page, setPage] = useState(1)
  const [products, setProducts] = useState([])
  const [services, setServices] = useState([])
  const [customers, setCustomers] = useState([])
  const [categories, setCategories] = useState([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')

  const [modalOpen, setModalOpen] = useState(false)
  const [formError, setFormError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const [viewingSale, setViewingSale] = useState(null)

  const [statusFilter, setStatusFilter] = useState('all')
  const [channelFilter, setChannelFilter] = useState('all')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')
  const [searchInput, setSearchInput] = useState('')
  const [searchQuery, setSearchQuery] = useState('')

  useEffect(() => {
    const id = setTimeout(() => setSearchQuery(searchInput.trim()), SEARCH_DEBOUNCE_MS)
    return () => clearTimeout(id)
  }, [searchInput])

  useEffect(() => {
    setPage(1)
  }, [statusFilter, channelFilter, dateFrom, dateTo, searchQuery])

  // Products/services/customers/categories are lookup lists for the New
  // Sale modal's line-item and customer pickers - fetched once,
  // unpaginated, separately from the paginated sales list itself.
  async function loadLookups() {
    // Promise.allSettled + one error slot per resource, not Promise.all -
    // one lookup failing (e.g. a transient network blip on just the
    // categories call) used to reject the whole group and leave every one
    // of the New Sale modal's pickers empty, even though the other three
    // calls had actually succeeded. Each resource's own fallback message
    // also used to be a copy-paste of the unrelated sales-list loader's
    // text ("Failed to load sales"), which was misleading for a failure
    // that had nothing to do with the sales list itself.
    const [productsResult, servicesResult, customersResult, categoriesResult] = await Promise.allSettled([
      listProducts(),
      listServices(),
      listCustomers(),
      listCategories(),
    ])

    if (productsResult.status === 'fulfilled') {
      setProducts(productsResult.value)
    } else {
      setLoadError((prev) => prev || extractErrorMessage(productsResult.reason, 'Failed to load products.'))
    }
    if (servicesResult.status === 'fulfilled') {
      setServices(servicesResult.value)
    } else {
      setLoadError((prev) => prev || extractErrorMessage(servicesResult.reason, 'Failed to load services.'))
    }
    if (customersResult.status === 'fulfilled') {
      setCustomers(customersResult.value)
    } else {
      setLoadError((prev) => prev || extractErrorMessage(customersResult.reason, 'Failed to load customers.'))
    }
    if (categoriesResult.status === 'fulfilled') {
      setCategories(categoriesResult.value)
    } else {
      setLoadError((prev) => prev || extractErrorMessage(categoriesResult.reason, 'Failed to load categories.'))
    }
  }

  async function loadSales() {
    setLoading(true)
    setLoadError('')
    try {
      const params = { page, per_page: PER_PAGE }
      if (statusFilter !== 'all') params.payment_status = statusFilter
      if (channelFilter !== 'all') params.channel = channelFilter
      if (dateFrom) params.date_from = localDayStartToUtcIso(dateFrom)
      if (dateTo) params.date_to = localDayEndToUtcIso(dateTo)
      if (searchQuery) params.search = searchQuery
      const data = await listSales(params)
      if (data.items.length === 0 && data.page > 1 && data.total > 0) {
        // Deliberately does NOT clear `loading` here - the setPage call
        // below triggers another loadSales() run for the corrected page,
        // and clearing loading now (the old behavior, via a shared
        // `finally`) let the previous page's now-stale rows flash back on
        // screen for a moment before that follow-up fetch resolved.
        // Leaving loading=true keeps the skeleton up continuously across
        // both fetches instead.
        setPage(data.page - 1)
        return
      }
      setSales(data.items)
      setTotal(data.total)
      setTotalPages(data.total_pages)
      setLoading(false)
    } catch (err) {
      setLoadError(extractErrorMessage(err, 'Failed to load sales. Please try again.'))
      setLoading(false)
    }
  }

  useEffect(() => {
    loadLookups()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    loadSales()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [page, statusFilter, channelFilter, dateFrom, dateTo, searchQuery])

  // Re-subscribed whenever loadSales's own inputs change, so the handler
  // always refetches the page/filters actually being viewed rather than a
  // stale snapshot from whenever this effect first ran - see dataChangeBus.js.
  useEffect(() => {
    return onDataChanged('sale', loadSales)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [page, statusFilter, channelFilter, dateFrom, dateTo, searchQuery])

  function openCreateModal() {
    setFormError('')
    setModalOpen(true)
  }

  function closeModal() {
    setModalOpen(false)
    setFormError('')
  }

  async function handleSubmit(payload) {
    setSubmitting(true)
    setFormError('')
    try {
      // user_id is deliberately not sent - the backend always attributes a
      // sale to the authenticated caller from the JWT and never reads a
      // client-supplied user_id, so including it here was dead payload
      // noise that could misleadingly suggest the client controls
      // attribution.
      await createSale(payload)
      // A new sale may or may not land on the currently viewed page -
      // refetch rather than guess by splicing local state.
      await loadSales()
      closeModal()
    } catch (err) {
      setFormError(extractErrorMessage(err, 'Failed to record sale. Please check the form and try again.'))
    } finally {
      setSubmitting(false)
    }
  }

  // Shared by any in-place sale mutation (currently just mark-as-paid) so
  // both the list row and the open detail modal reflect the change
  // immediately, without refetching the whole page.
  function handleSaleUpdated(updated) {
    setSales((prev) => prev.map((s) => (s.id === updated.id ? updated : s)))
    setViewingSale(updated)
  }

  return (
    <AppLayout title="Sales" subtitle="Transactions">
      <div className="space-y-6">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <p className="text-sm text-slate-500">
              {loading ? 'Loading…' : `${total} sale${total === 1 ? '' : 's'}`}
            </p>
            {!canMutate && (
              <span className="inline-flex items-center gap-1.5 rounded-full bg-amber-50 px-2.5 py-1 text-xs font-medium text-amber-700 ring-1 ring-inset ring-amber-600/20">
                <span className="h-1.5 w-1.5 rounded-full bg-amber-500" />
                {/* canMarkPaid without canMutate means Finance Manager - they
                    can mark a sale paid but can't create one or process a
                    return, so "View only" would be misleading. */}
                {canMarkPaid ? 'Payments only' : 'View only'}
              </span>
            )}
          </div>
          {canMutate && (
            <button
              type="button"
              onClick={openCreateModal}
              disabled={loading}
              className="flex items-center gap-2 rounded-lg bg-accent-600 px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-accent-700 disabled:cursor-not-allowed disabled:opacity-60"
            >
              <Plus size={18} />
              New Sale
            </button>
          )}
        </div>

        {loadError && (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3.5 py-3 text-sm text-red-700"
          >
            <AlertCircle size={16} className="mt-0.5 shrink-0" />
            <span>{loadError}</span>
          </div>
        )}

        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="mb-4 flex items-center gap-2.5">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-500">
              <SlidersHorizontal size={15} />
            </div>
            <h2 className="text-sm font-semibold text-slate-900">Filters</h2>
          </div>

          <div className="grid grid-cols-2 gap-4 sm:grid-cols-4 lg:grid-cols-5">
            <div className="col-span-2 sm:col-span-4 lg:col-span-1">
              <label htmlFor="filter_search" className={labelClasses}>
                Search
              </label>
              <div className="relative mt-1.5">
                <Search
                  size={16}
                  className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-slate-400"
                />
                <input
                  id="filter_search"
                  type="text"
                  value={searchInput}
                  onChange={(event) => setSearchInput(event.target.value)}
                  placeholder="Search customer…"
                  className={`${inputClasses} pl-9`}
                />
              </div>
            </div>

            <div>
              <label htmlFor="filter_status" className={labelClasses}>
                Payment status
              </label>
              <select
                id="filter_status"
                value={statusFilter}
                onChange={(event) => setStatusFilter(event.target.value)}
                className={`mt-1.5 ${inputClasses}`}
              >
                <option value="all">All</option>
                <option value="paid">Paid</option>
                <option value="unpaid">Unpaid</option>
              </select>
            </div>

            <div>
              <label htmlFor="filter_channel" className={labelClasses}>
                Channel
              </label>
              <select
                id="filter_channel"
                value={channelFilter}
                onChange={(event) => setChannelFilter(event.target.value)}
                className={`mt-1.5 ${inputClasses}`}
              >
                <option value="all">All</option>
                <option value="in_store">In-store</option>
                <option value="online">Online</option>
              </select>
            </div>

            <div>
              <label htmlFor="filter_date_from" className={labelClasses}>
                From
              </label>
              <input
                id="filter_date_from"
                type="date"
                value={dateFrom}
                onChange={(event) => setDateFrom(event.target.value)}
                className={`mt-1.5 ${inputClasses}`}
              />
            </div>

            <div>
              <label htmlFor="filter_date_to" className={labelClasses}>
                To
              </label>
              <input
                id="filter_date_to"
                type="date"
                value={dateTo}
                onChange={(event) => setDateTo(event.target.value)}
                className={`mt-1.5 ${inputClasses}`}
              />
            </div>
          </div>
        </div>

        <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 bg-slate-50 text-xs font-medium tracking-wide text-slate-500 uppercase">
                <tr>
                  <th className="px-4 py-3">ID</th>
                  <th className="px-4 py-3">Date</th>
                  <th className="px-4 py-3">Customer</th>
                  <th className="px-4 py-3 text-right">Total</th>
                  <th className="px-4 py-3">Payment status</th>
                  <th className="px-4 py-3">Channel</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {loading &&
                  Array.from({ length: 8 }).map((_, index) => (
                    <tr key={index} className="animate-pulse">
                      <td className="px-4 py-3.5">
                        <div className="h-3.5 w-8 rounded-full bg-slate-200" />
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="h-3.5 w-20 rounded-full bg-slate-200" />
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="h-3.5 w-28 rounded-full bg-slate-200" />
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="ml-auto h-3.5 w-16 rounded-full bg-slate-200" />
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="h-5 w-14 rounded-full bg-slate-200" />
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="h-3.5 w-16 rounded-full bg-slate-200" />
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="ml-auto h-3.5 w-12 rounded-full bg-slate-200" />
                      </td>
                    </tr>
                  ))}

                {!loading && total === 0 && !loadError && (
                  <tr>
                    <td colSpan={7} className="px-4 py-12 text-center text-slate-400">
                      <div className="flex flex-col items-center gap-2">
                        <Inbox size={22} className="text-slate-300" />
                        {statusFilter !== 'all' || channelFilter !== 'all' || dateFrom || dateTo || searchQuery
                          ? 'No sales match the selected filters.'
                          : 'No sales yet. Click “New Sale” to record one.'}
                      </div>
                    </td>
                  </tr>
                )}

                {!loading &&
                  sales.map((sale) => (
                    <tr
                      key={sale.id}
                      onClick={() => setViewingSale(sale)}
                      className="cursor-pointer transition-colors hover:bg-slate-50"
                    >
                      <td className="px-4 py-3.5 text-slate-500 tabular-nums">#{sale.id}</td>
                      <td className="px-4 py-3.5 text-slate-600">{formatDate(sale.sale_date)}</td>
                      <td className="px-4 py-3.5 font-medium text-slate-900">
                        {sale.customer_name || 'Walk-in'}
                      </td>
                      <td className="px-4 py-3.5 text-right font-semibold text-slate-900 tabular-nums">
                        {formatCurrency(sale.net_total ?? sale.total_amount)}
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="flex flex-wrap items-center gap-1.5">
                          {isSaleFullyReturned(sale) ? (
                            <FullyReturnedBadge />
                          ) : (
                            <PaymentStatusPill status={sale.payment_status} />
                          )}
                        </div>
                      </td>
                      <td className="px-4 py-3.5 text-slate-600">
                        {CHANNEL_LABELS[sale.channel] || sale.channel}
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="flex items-center justify-end">
                          <button
                            type="button"
                            onClick={(event) => {
                              event.stopPropagation()
                              setViewingSale(sale)
                            }}
                            className="flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-sm font-medium text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-700"
                          >
                            <Eye size={16} />
                            View
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
        </div>

        {totalPages > 1 && (
          <div className="flex items-center justify-center gap-4">
            <button
              type="button"
              onClick={() => setPage((prev) => Math.max(1, prev - 1))}
              disabled={loading || page <= 1}
              className="flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-600 transition-colors hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-50"
            >
              <ChevronLeft size={14} />
              Previous
            </button>
            <p className="text-sm text-slate-500 tabular-nums">
              Page {page} of {totalPages}
            </p>
            <button
              type="button"
              onClick={() => setPage((prev) => Math.min(totalPages, prev + 1))}
              disabled={loading || page >= totalPages}
              className="flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-600 transition-colors hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-50"
            >
              Next
              <ChevronRight size={14} />
            </button>
          </div>
        )}
      </div>

      {modalOpen && (
        <SaleModal
          products={products}
          services={services}
          customers={customers}
          categories={categories}
          submitting={submitting}
          error={formError}
          onSubmit={handleSubmit}
          onClose={closeModal}
        />
      )}

      {viewingSale && (
        <SaleDetailModal
          sale={viewingSale}
          products={products}
          canMutate={canMutate}
          canMarkPaid={canMarkPaid}
          onClose={() => setViewingSale(null)}
          onUpdated={handleSaleUpdated}
        />
      )}
    </AppLayout>
  )
}
