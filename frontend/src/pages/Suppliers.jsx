import { useEffect, useState } from 'react'
import {
  AlertCircle,
  AlertTriangle,
  ChevronLeft,
  ChevronRight,
  Eye,
  Inbox,
  Package,
  Pencil,
  Plus,
  Search,
  SlidersHorizontal,
  Trash2,
  Truck,
  X,
} from 'lucide-react'
import AppLayout from '../components/layout/AppLayout'
import EntitySummaryModal from '../components/EntitySummaryModal'
import api from '../api/client'
import { useAuth } from '../context/AuthContext'
import { useFormatCurrency } from '../context/BusinessSettingsContext'
import { createSupplier, getSupplierSummary, listSuppliers, updateSupplier } from '../services/suppliers'
import { listSupplierProducts } from '../services/productSuppliers'
import { onDataChanged } from '../utils/dataChangeBus'

// Reshapes GET /suppliers/:id/summary into the generic shape
// EntitySummaryModal expects - kept here (not in services/suppliers.js)
// since every other service function in this codebase is a thin,
// unshaped HTTP wrapper; the adaptation belongs with the component that
// actually needs the generic shape.
function fetchSupplierSummary(id) {
  return getSupplierSummary(id).then((data) => ({
    total: data.total_spend,
    paid: data.paid,
    outstanding: data.outstanding,
    count: data.po_count,
    records: data.purchase_orders.map((po) => ({ date: po.order_date, amount: po.amount })),
  }))
}

const EMPTY_FORM = {
  name: '',
  contact_person: '',
  email: '',
  phone: '',
  address: '',
}

function extractErrorMessage(err, fallback) {
  return err.response?.data?.error || fallback
}

function supplierToFormValues(supplier) {
  return {
    name: supplier.name ?? '',
    contact_person: supplier.contact_person ?? '',
    email: supplier.email ?? '',
    phone: supplier.phone ?? '',
    address: supplier.address ?? '',
  }
}

function buildPayload(values) {
  return {
    name: values.name.trim(),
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

function SupplierModal({ title, initialValues, submitting, error, onSubmit, onClose }) {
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
              <Truck size={18} />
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
              placeholder="Acme Wholesale"
            />
          </div>

          <div>
            <label htmlFor="contact_person" className={labelClasses}>
              Contact Supplier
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

function ConfirmDeleteDialog({ supplier, submitting, onConfirm, onCancel }) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 px-4">
      <div className="w-full max-w-sm rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-red-50 text-red-600">
            <AlertTriangle size={18} />
          </div>
          <h2 className="text-lg font-semibold text-slate-900">Delete supplier</h2>
        </div>
        <p className="mt-4 text-sm text-slate-600">
          Are you sure you want to delete{' '}
          <span className="font-medium text-slate-900">{supplier.name}</span>? This can&rsquo;t be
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

function SupplierProductsModal({ supplier, onClose }) {
  const formatCurrency = useFormatCurrency()
  const [products, setProducts] = useState([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setLoadError('')
    listSupplierProducts(supplier.id)
      .then((data) => {
        if (!cancelled) setProducts(data)
      })
      .catch((err) => {
        if (!cancelled) setLoadError(extractErrorMessage(err, 'Failed to load products.'))
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [supplier.id])

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 px-4">
      <div className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl sm:p-8">
        <div className="mb-6 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-accent-50 text-accent-600">
              <Package size={18} />
            </div>
            <div>
              <h2 className="text-lg font-semibold text-slate-900">Products</h2>
              <p className="text-xs text-slate-500">{supplier.name}</p>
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

        {loadError && (
          <div
            role="alert"
            className="mb-5 flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3.5 py-3 text-sm text-red-700"
          >
            <AlertCircle size={16} className="mt-0.5 shrink-0" />
            <span>{loadError}</span>
          </div>
        )}

        {loading ? (
          <p className="py-8 text-center text-sm text-slate-400">Loading…</p>
        ) : (
          <div className="overflow-hidden rounded-xl border border-slate-200">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 bg-slate-50 text-xs font-medium tracking-wide text-slate-500 uppercase">
                <tr>
                  <th className="px-4 py-2.5">Product</th>
                  <th className="px-4 py-2.5 text-right">Cost price</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {products.length === 0 && (
                  <tr>
                    <td colSpan={2} className="px-4 py-8 text-center text-slate-400">
                      <div className="flex flex-col items-center gap-2">
                        <Inbox size={20} className="text-slate-300" />
                        No products linked yet - manage links from the Products page.
                      </div>
                    </td>
                  </tr>
                )}
                {products.map((link) => (
                  <tr key={link.id} className="transition-colors hover:bg-slate-50">
                    <td className="px-4 py-2.5 text-slate-900">{link.product_name}</td>
                    <td className="px-4 py-2.5 text-right text-slate-600 tabular-nums">
                      {formatCurrency(link.cost_price)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <div className="mt-6 flex items-center justify-end">
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg px-4 py-2.5 text-sm font-semibold text-slate-600 transition-colors hover:bg-slate-100"
          >
            Close
          </button>
        </div>
      </div>
    </div>
  )
}

export default function Suppliers() {
  const { user } = useAuth()
  // Mirrors the backend's MUTATE_ROLES for suppliers - sales_manager and
  // financial_analyst are view-only here.
  const canMutate = user?.role === 'business_owner' || user?.role === 'inventory_manager'
  const [suppliers, setSuppliers] = useState([])
  const [total, setTotal] = useState(0)
  const [totalPages, setTotalPages] = useState(1)
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')

  const [modalMode, setModalMode] = useState(null) // null | 'create' | 'edit'
  const [editingSupplier, setEditingSupplier] = useState(null)
  const [formError, setFormError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const [deleteTarget, setDeleteTarget] = useState(null)
  const [deleting, setDeleting] = useState(false)

  const [productsSupplier, setProductsSupplier] = useState(null)
  const [summaryTarget, setSummaryTarget] = useState(null)

  const [searchInput, setSearchInput] = useState('')
  const [searchQuery, setSearchQuery] = useState('')

  useEffect(() => {
    const id = setTimeout(() => setSearchQuery(searchInput.trim()), SEARCH_DEBOUNCE_MS)
    return () => clearTimeout(id)
  }, [searchInput])

  useEffect(() => {
    setPage(1)
  }, [searchQuery])

  async function loadAll() {
    setLoading(true)
    setLoadError('')
    try {
      const params = { page, per_page: PER_PAGE }
      if (searchQuery) params.search = searchQuery
      const data = await listSuppliers(params)
      if (data.items.length === 0 && data.page > 1 && data.total > 0) {
        setPage(data.page - 1)
        return
      }
      setSuppliers(data.items)
      setTotal(data.total)
      setTotalPages(data.total_pages)
    } catch (err) {
      setLoadError(extractErrorMessage(err, 'Failed to load suppliers. Please try again.'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadAll()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [page, searchQuery])

  // Re-subscribed whenever loadAll's own inputs change, so the handler
  // always refetches the page/filters actually being viewed rather than a
  // stale snapshot from whenever this effect first ran - see dataChangeBus.js.
  useEffect(() => {
    return onDataChanged('supplier', loadAll)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [page, searchQuery])

  function openCreateModal() {
    setEditingSupplier(null)
    setFormError('')
    setModalMode('create')
  }

  function openEditModal(supplier) {
    setEditingSupplier(supplier)
    setFormError('')
    setModalMode('edit')
  }

  function closeModal() {
    setModalMode(null)
    setEditingSupplier(null)
    setFormError('')
  }

  async function handleSubmit(values) {
    setSubmitting(true)
    setFormError('')
    try {
      const payload = { ...buildPayload(values), user_id: user.id }
      if (modalMode === 'edit') {
        const updated = await updateSupplier(editingSupplier.id, payload)
        setSuppliers((prev) => prev.map((s) => (s.id === updated.id ? updated : s)))
      } else {
        await createSupplier(payload)
        // A new supplier may or may not land on the currently viewed page -
        // refetch rather than guess by splicing local state.
        await loadAll()
      }
      closeModal()
    } catch (err) {
      setFormError(
        extractErrorMessage(err, 'Failed to save supplier. Please check the form and try again.')
      )
    } finally {
      setSubmitting(false)
    }
  }

  async function handleDeleteConfirm() {
    setDeleting(true)
    try {
      // Goes through the shared axios instance directly rather than a
      // deleteSupplier(id) wrapper - DELETE requests need a JSON body here
      // to carry user_id for activity-log attribution, which the existing
      // wrapper (delete-by-id only, no body) doesn't support.
      await api.delete(`/suppliers/${deleteTarget.id}`, { data: { user_id: user.id } })
      // Deleting changes the page's composition and total count - refetch
      // rather than splice local state, so pagination stays accurate.
      await loadAll()
      setDeleteTarget(null)
    } catch (err) {
      setLoadError(extractErrorMessage(err, 'Failed to delete supplier. Please try again.'))
      setDeleteTarget(null)
    } finally {
      setDeleting(false)
    }
  }

  return (
    <AppLayout title="Suppliers" subtitle="Vendors">
      <div className="space-y-6">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <p className="text-sm text-slate-500">
              {loading ? 'Loading…' : `${total} supplier${total === 1 ? '' : 's'}`}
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
              New Supplier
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
          </div>
        </div>

        <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 bg-slate-50 text-xs font-medium tracking-wide text-slate-500 uppercase">
                <tr>
                  <th className="px-4 py-3">Name</th>
                  <th className="px-4 py-3">Contact Supplier</th>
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
                        <div className="ml-auto h-3.5 w-20 rounded-full bg-slate-200" />
                      </td>
                    </tr>
                  ))}

                {!loading && total === 0 && !loadError && (
                  <tr>
                    <td colSpan={6} className="px-4 py-12 text-center text-slate-400">
                      <div className="flex flex-col items-center gap-2">
                        <Inbox size={22} className="text-slate-300" />
                        {searchQuery
                          ? 'No suppliers match your search.'
                          : 'No suppliers yet. Click “New Supplier” to add one.'}
                      </div>
                    </td>
                  </tr>
                )}

                {!loading &&
                  suppliers.map((supplier) => (
                    <tr
                      key={supplier.id}
                      onClick={() => setSummaryTarget(supplier)}
                      className="cursor-pointer transition-colors hover:bg-slate-50"
                    >
                      <td className="px-4 py-3.5 font-medium text-slate-900">{supplier.name}</td>
                      <td className="px-4 py-3.5 text-slate-600">{supplier.contact_person || '-'}</td>
                      <td className="px-4 py-3.5 text-slate-600">{supplier.email || '-'}</td>
                      <td className="px-4 py-3.5 text-slate-600">{supplier.phone || '-'}</td>
                      <td className="px-4 py-3.5 text-slate-600">{supplier.address || '-'}</td>
                      <td className="px-4 py-3.5">
                        <div className="flex items-center justify-end gap-1">
                          <button
                            type="button"
                            onClick={(event) => {
                              event.stopPropagation()
                              setSummaryTarget(supplier)
                            }}
                            aria-label={`View ${supplier.name}`}
                            className="flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-sm font-medium text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-700"
                          >
                            <Eye size={16} />
                            View
                          </button>
                          <button
                            type="button"
                            onClick={(event) => {
                              event.stopPropagation()
                              setProductsSupplier(supplier)
                            }}
                            aria-label={`View products for ${supplier.name}`}
                            className="rounded-lg p-2 text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-700"
                          >
                            <Package size={16} />
                          </button>
                          {canMutate && (
                            <>
                              <button
                                type="button"
                                onClick={(event) => {
                                  event.stopPropagation()
                                  openEditModal(supplier)
                                }}
                                aria-label={`Edit ${supplier.name}`}
                                className="rounded-lg p-2 text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-700"
                              >
                                <Pencil size={16} />
                              </button>
                              <button
                                type="button"
                                onClick={(event) => {
                                  event.stopPropagation()
                                  setDeleteTarget(supplier)
                                }}
                                aria-label={`Delete ${supplier.name}`}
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
        <SupplierModal
          title={modalMode === 'edit' ? 'Edit supplier' : 'New supplier'}
          initialValues={modalMode === 'edit' ? supplierToFormValues(editingSupplier) : EMPTY_FORM}
          submitting={submitting}
          error={formError}
          onSubmit={handleSubmit}
          onClose={closeModal}
        />
      )}

      {deleteTarget && (
        <ConfirmDeleteDialog
          supplier={deleteTarget}
          submitting={deleting}
          onConfirm={handleDeleteConfirm}
          onCancel={() => setDeleteTarget(null)}
        />
      )}

      {productsSupplier && (
        <SupplierProductsModal supplier={productsSupplier} onClose={() => setProductsSupplier(null)} />
      )}

      {summaryTarget && (
        <EntitySummaryModal
          entity={summaryTarget}
          icon={<Truck size={18} />}
          iconClassName="bg-accent-50 text-accent-600"
          subtitle="Supplier summary"
          infoFields={[
            { label: 'Contact person', value: summaryTarget.contact_person || '-' },
            { label: 'Email', value: summaryTarget.email || '-' },
            { label: 'Phone', value: summaryTarget.phone || '-' },
            { label: 'Address', value: summaryTarget.address || '-' },
          ]}
          fetchSummary={fetchSupplierSummary}
          totalLabel="Total spend"
          countLabel="Orders on record"
          onClose={() => setSummaryTarget(null)}
        />
      )}
    </AppLayout>
  )
}
