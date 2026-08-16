import { useEffect, useState } from 'react'
import {
  AlertCircle,
  AlertTriangle,
  ChevronLeft,
  ChevronRight,
  Eye,
  Inbox,
  Pencil,
  Plus,
  Search,
  SlidersHorizontal,
  Trash2,
  Users,
  X,
} from 'lucide-react'
import AppLayout from '../components/layout/AppLayout'
import EntitySummaryModal from '../components/EntitySummaryModal'
import { useAuth } from '../context/AuthContext'
import {
  createCustomer,
  deleteCustomer,
  getCustomerSummary,
  listCustomers,
  updateCustomer,
} from '../services/customers'
import { onDataChanged } from '../utils/dataChangeBus'

// Reshapes GET /customers/:id/summary into the generic shape
// EntitySummaryModal expects - kept here (not in services/customers.js)
// since every other service function in this codebase is a thin,
// unshaped HTTP wrapper; the adaptation belongs with the component that
// actually needs the generic shape.
function fetchCustomerSummary(id) {
  return getCustomerSummary(id).then((data) => ({
    total: data.total_revenue,
    paid: data.paid,
    outstanding: data.outstanding,
    count: data.sale_count,
    returnsCount: data.returns_count,
    returnsValue: data.returns_value,
    records: data.sales.map((sale) => ({ date: sale.sale_date, amount: sale.net_total })),
  }))
}

// 'walk_in' is a legacy type no longer offered at creation - a real
// walk-in sale never creates a customer record at all, so every customer
// created through this form is 'corporate'. The type field itself isn't
// shown here (see CustomerModal) since there's nothing left to choose.
const EMPTY_FORM = {
  name: '',
  type: 'corporate',
  contact_person: '',
  email: '',
  phone: '',
  address: '',
}

const TYPE_LABELS = {
  walk_in: 'Walk-in',
  corporate: 'Corporate',
}

// Dot + soft-tint pill, matching the tone pattern established for
// PaymentStatusPill (Sales.jsx) and the low-stock pill (Products.jsx).
const TYPE_PILL_CLASSES = {
  walk_in: 'bg-slate-100 text-slate-600 ring-1 ring-inset ring-slate-300',
  corporate: 'bg-brand-50 text-brand-700 ring-1 ring-inset ring-brand-600/20',
}

const TYPE_DOT_CLASSES = {
  walk_in: 'bg-slate-400',
  corporate: 'bg-brand-500',
}

function CustomerTypePill({ type }) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium ${
        TYPE_PILL_CLASSES[type] || 'bg-slate-100 text-slate-600 ring-1 ring-inset ring-slate-300'
      }`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${TYPE_DOT_CLASSES[type] || 'bg-slate-400'}`} />
      {TYPE_LABELS[type] || type}
    </span>
  )
}

function extractErrorMessage(err, fallback) {
  return err.response?.data?.error || fallback
}

function customerToFormValues(customer) {
  return {
    name: customer.name ?? '',
    // Preserved as-is, not editable through this form (see CustomerModal) -
    // a legacy 'walk_in' record stays 'walk_in' unless the edit payload
    // explicitly changes it, which the UI no longer offers a way to do.
    type: customer.type ?? 'corporate',
    contact_person: customer.contact_person ?? '',
    email: customer.email ?? '',
    phone: customer.phone ?? '',
    address: customer.address ?? '',
  }
}

function buildPayload(values) {
  return {
    name: values.name.trim(),
    type: values.type,
    contact_person: values.contact_person.trim() || null,
    email: values.email.trim() || null,
    phone: values.phone.trim() || null,
    address: values.address.trim() || null,
  }
}

const inputClasses =
  'block w-full rounded-lg border border-slate-300 px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-accent-500 focus:ring-2 focus:ring-accent-500/30 focus:outline-none'
const labelClasses = 'block text-sm font-medium text-slate-700'

const PER_PAGE = 25
// Search fires a server request per change - debounced so it doesn't send
// one per keystroke while the user is still typing.
const SEARCH_DEBOUNCE_MS = 350

function CustomerModal({ title, initialValues, submitting, error, onSubmit, onClose }) {
  const [values, setValues] = useState(initialValues)

  function handleChange(field) {
    return (event) => setValues((prev) => ({ ...prev, [field]: event.target.value }))
  }

  function handleSubmit(event) {
    event.preventDefault()
    onSubmit(values)
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 px-4">
      <div className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl sm:p-8">
        <div className="mb-6 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-accent-50 text-accent-600">
              <Users size={18} />
            </div>
            <h2 className="text-lg font-semibold text-slate-900">{title}</h2>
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

        <form className="space-y-5" onSubmit={handleSubmit} noValidate>
          <div>
            <label htmlFor="name" className={labelClasses}>
              Name
            </label>
            <input
              id="name"
              required
              maxLength={150}
              value={values.name}
              onChange={handleChange('name')}
              className={`mt-1.5 ${inputClasses}`}
              placeholder="Jane Doe"
            />
          </div>

          <div>
            <label htmlFor="contact_person" className={labelClasses}>
              Contact Person
            </label>
            <input
              id="contact_person"
              maxLength={150}
              value={values.contact_person}
              onChange={handleChange('contact_person')}
              className={`mt-1.5 ${inputClasses}`}
              placeholder="Optional"
            />
          </div>

          <div className="grid grid-cols-2 gap-4">
            <div>
              <label htmlFor="email" className={labelClasses}>
                Email
              </label>
              <input
                id="email"
                type="email"
                required
                maxLength={120}
                value={values.email}
                onChange={handleChange('email')}
                className={`mt-1.5 ${inputClasses}`}
              />
            </div>

            <div>
              <label htmlFor="phone" className={labelClasses}>
                Phone
              </label>
              <input
                id="phone"
                required
                maxLength={30}
                value={values.phone}
                onChange={handleChange('phone')}
                className={`mt-1.5 ${inputClasses}`}
              />
            </div>
          </div>

          <div>
            <label htmlFor="address" className={labelClasses}>
              Address
            </label>
            <textarea
              id="address"
              rows={2}
              maxLength={255}
              value={values.address}
              onChange={handleChange('address')}
              className={`mt-1.5 ${inputClasses}`}
              placeholder="Optional"
            />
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
              disabled={submitting}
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

function ConfirmDeleteDialog({ customer, submitting, onConfirm, onCancel }) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 px-4">
      <div className="w-full max-w-sm rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-red-50 text-red-600">
            <AlertTriangle size={18} />
          </div>
          <h2 className="text-lg font-semibold text-slate-900">Delete customer</h2>
        </div>
        <p className="mt-4 text-sm text-slate-600">
          Are you sure you want to delete{' '}
          <span className="font-medium text-slate-900">{customer.name}</span>? This can&rsquo;t be
          undone.
        </p>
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
            onClick={onConfirm}
            disabled={submitting}
            className="rounded-lg bg-red-600 px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-red-700 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {submitting ? 'Deleting…' : 'Delete'}
          </button>
        </div>
      </div>
    </div>
  )
}

export default function Customers() {
  const { user } = useAuth()
  // Mirrors the backend's MUTATE_ROLES for customers - inventory_manager and
  // financial_analyst are view-only here.
  const canMutate = user?.role === 'business_owner' || user?.role === 'sales_manager'
  const [customers, setCustomers] = useState([])
  const [total, setTotal] = useState(0)
  const [totalPages, setTotalPages] = useState(1)
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')

  const [modalMode, setModalMode] = useState(null) // null | 'create' | 'edit'
  const [editingCustomer, setEditingCustomer] = useState(null)
  const [formError, setFormError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const [deleteTarget, setDeleteTarget] = useState(null)
  const [deleting, setDeleting] = useState(false)

  const [summaryTarget, setSummaryTarget] = useState(null)

  const [typeFilter, setTypeFilter] = useState('all')
  const [searchInput, setSearchInput] = useState('')
  const [searchQuery, setSearchQuery] = useState('')

  useEffect(() => {
    const id = setTimeout(() => setSearchQuery(searchInput.trim()), SEARCH_DEBOUNCE_MS)
    return () => clearTimeout(id)
  }, [searchInput])

  useEffect(() => {
    setPage(1)
  }, [typeFilter, searchQuery])

  async function loadAll() {
    setLoading(true)
    setLoadError('')
    try {
      const params = { page, per_page: PER_PAGE }
      if (typeFilter !== 'all') params.type = typeFilter
      if (searchQuery) params.search = searchQuery
      const data = await listCustomers(params)
      if (data.items.length === 0 && data.page > 1 && data.total > 0) {
        setPage(data.page - 1)
        return
      }
      setCustomers(data.items)
      setTotal(data.total)
      setTotalPages(data.total_pages)
    } catch (err) {
      setLoadError(extractErrorMessage(err, 'Failed to load customers. Please try again.'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadAll()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [page, typeFilter, searchQuery])

  // Re-subscribed whenever loadAll's own inputs change, so the handler
  // always refetches the page/filters actually being viewed rather than a
  // stale snapshot from whenever this effect first ran - see dataChangeBus.js.
  useEffect(() => {
    return onDataChanged('customer', loadAll)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [page, typeFilter, searchQuery])

  function openCreateModal() {
    setEditingCustomer(null)
    setFormError('')
    setModalMode('create')
  }

  function openEditModal(customer) {
    setEditingCustomer(customer)
    setFormError('')
    setModalMode('edit')
  }

  function closeModal() {
    setModalMode(null)
    setEditingCustomer(null)
    setFormError('')
  }

  async function handleSubmit(values) {
    setSubmitting(true)
    setFormError('')
    try {
      const payload = buildPayload(values)
      if (modalMode === 'edit') {
        const updated = await updateCustomer(editingCustomer.id, payload)
        setCustomers((prev) => prev.map((c) => (c.id === updated.id ? updated : c)))
      } else {
        await createCustomer(payload)
        // A new customer may or may not land on the currently viewed page -
        // refetch rather than guess by splicing local state.
        await loadAll()
      }
      closeModal()
    } catch (err) {
      setFormError(
        extractErrorMessage(err, 'Failed to save customer. Please check the form and try again.')
      )
    } finally {
      setSubmitting(false)
    }
  }

  async function handleDeleteConfirm() {
    setDeleting(true)
    try {
      await deleteCustomer(deleteTarget.id)
      // Deleting changes the page's composition and total count - refetch
      // rather than splice local state, so pagination stays accurate.
      await loadAll()
      setDeleteTarget(null)
    } catch (err) {
      setLoadError(extractErrorMessage(err, 'Failed to delete customer. Please try again.'))
      setDeleteTarget(null)
    } finally {
      setDeleting(false)
    }
  }

  return (
    <AppLayout title="Customers" subtitle="Accounts">
      <div className="space-y-6">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <p className="text-sm text-slate-500">
              {loading ? 'Loading…' : `${total} customer${total === 1 ? '' : 's'}`}
            </p>
            {!canMutate && (
              <span className="inline-flex items-center gap-1.5 rounded-full bg-amber-50 px-2.5 py-1 text-xs font-medium text-amber-700 ring-1 ring-inset ring-amber-600/20">
                <span className="h-1.5 w-1.5 rounded-full bg-amber-500" />
                View only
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
              New Customer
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

          <div className="flex flex-wrap items-end gap-4">
            <div className="min-w-[220px] flex-1">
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
                  placeholder="Search by name, contact, or email…"
                  className={`${inputClasses} pl-9`}
                />
              </div>
            </div>

            <div className="min-w-[200px]">
              <label htmlFor="filter_type" className={labelClasses}>
                Type
              </label>
              <select
                id="filter_type"
                value={typeFilter}
                onChange={(event) => setTypeFilter(event.target.value)}
                className={`mt-1.5 ${inputClasses}`}
              >
                <option value="all">All</option>
                <option value="walk_in">Walk-in</option>
                <option value="corporate">Corporate</option>
              </select>
            </div>
          </div>
        </div>

        <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 bg-slate-50 text-xs font-medium tracking-wide text-slate-500 uppercase">
                <tr>
                  <th className="px-4 py-3">Name</th>
                  <th className="px-4 py-3">Type</th>
                  <th className="px-4 py-3">Contact Person</th>
                  <th className="px-4 py-3">Email</th>
                  <th className="px-4 py-3">Phone</th>
                  <th className="px-4 py-3">Address</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {loading &&
                  Array.from({ length: 8 }).map((_, index) => (
                    <tr key={index} className="animate-pulse">
                      <td className="px-4 py-3.5">
                        <div className="h-3.5 w-28 rounded-full bg-slate-200" />
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="h-5 w-16 rounded-full bg-slate-200" />
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="h-3.5 w-24 rounded-full bg-slate-200" />
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="h-3.5 w-32 rounded-full bg-slate-200" />
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="h-3.5 w-24 rounded-full bg-slate-200" />
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="h-3.5 w-32 rounded-full bg-slate-200" />
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="ml-auto h-3.5 w-16 rounded-full bg-slate-200" />
                      </td>
                    </tr>
                  ))}

                {!loading && total === 0 && !loadError && (
                  <tr>
                    <td colSpan={7} className="px-4 py-12 text-center text-slate-400">
                      <div className="flex flex-col items-center gap-2">
                        <Inbox size={22} className="text-slate-300" />
                        {searchQuery || typeFilter !== 'all'
                          ? 'No customers match your search or filters.'
                          : 'No customers yet. Click “New Customer” to add one.'}
                      </div>
                    </td>
                  </tr>
                )}

                {!loading &&
                  customers.map((customer) => (
                    <tr
                      key={customer.id}
                      onClick={() => setSummaryTarget(customer)}
                      className="cursor-pointer transition-colors hover:bg-slate-50"
                    >
                      <td className="px-4 py-3.5 font-medium text-slate-900">{customer.name}</td>
                      <td className="px-4 py-3.5">
                        <CustomerTypePill type={customer.type} />
                      </td>
                      <td className="px-4 py-3.5 text-slate-600">{customer.contact_person || '-'}</td>
                      <td className="px-4 py-3.5 text-slate-600">{customer.email || '-'}</td>
                      <td className="px-4 py-3.5 text-slate-600">{customer.phone || '-'}</td>
                      <td className="px-4 py-3.5 text-slate-600">{customer.address || '-'}</td>
                      <td className="px-4 py-3.5">
                        <div className="flex items-center justify-end gap-1">
                          <button
                            type="button"
                            onClick={(event) => {
                              event.stopPropagation()
                              setSummaryTarget(customer)
                            }}
                            aria-label={`View ${customer.name}`}
                            className="flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-sm font-medium text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-700"
                          >
                            <Eye size={16} />
                            View
                          </button>
                          {canMutate && (
                            <>
                              <button
                                type="button"
                                onClick={(event) => {
                                  event.stopPropagation()
                                  openEditModal(customer)
                                }}
                                aria-label={`Edit ${customer.name}`}
                                className="rounded-lg p-2 text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-700"
                              >
                                <Pencil size={16} />
                              </button>
                              <button
                                type="button"
                                onClick={(event) => {
                                  event.stopPropagation()
                                  setDeleteTarget(customer)
                                }}
                                aria-label={`Delete ${customer.name}`}
                                className="rounded-lg p-2 text-slate-500 transition-colors hover:bg-red-50 hover:text-red-600"
                              >
                                <Trash2 size={16} />
                              </button>
                            </>
                          )}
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

      {modalMode && (
        <CustomerModal
          title={modalMode === 'edit' ? 'Edit customer' : 'New customer'}
          initialValues={modalMode === 'edit' ? customerToFormValues(editingCustomer) : EMPTY_FORM}
          submitting={submitting}
          error={formError}
          onSubmit={handleSubmit}
          onClose={closeModal}
        />
      )}

      {deleteTarget && (
        <ConfirmDeleteDialog
          customer={deleteTarget}
          submitting={deleting}
          onConfirm={handleDeleteConfirm}
          onCancel={() => setDeleteTarget(null)}
        />
      )}

      {summaryTarget && (
        <EntitySummaryModal
          entity={summaryTarget}
          icon={<Users size={18} />}
          iconClassName="bg-accent-50 text-accent-600"
          subtitle="Customer summary"
          infoFields={[
            { label: 'Type', value: TYPE_LABELS[summaryTarget.type] || summaryTarget.type },
            { label: 'Contact person', value: summaryTarget.contact_person || '-' },
            { label: 'Email', value: summaryTarget.email || '-' },
            { label: 'Phone', value: summaryTarget.phone || '-' },
            { label: 'Address', value: summaryTarget.address || '-' },
          ]}
          fetchSummary={fetchCustomerSummary}
          totalLabel="Total revenue"
          countLabel="Sales on record"
          onClose={() => setSummaryTarget(null)}
        />
      )}
    </AppLayout>
  )
}
