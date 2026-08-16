import { useEffect, useState } from 'react'
import {
  AlertCircle,
  AlertTriangle,
  ChevronLeft,
  ChevronRight,
  Inbox,
  Pencil,
  Plus,
  Search,
  SlidersHorizontal,
  Trash2,
  Wrench,
  X,
} from 'lucide-react'
import AppLayout from '../components/layout/AppLayout'
import { useAuth } from '../context/AuthContext'
import { useFormatCurrency } from '../context/BusinessSettingsContext'
import { createService, deleteService, listServices, updateService } from '../services/services'
import { onDataChanged } from '../utils/dataChangeBus'

const EMPTY_FORM = {
  name: '',
  description: '',
  price: '',
}

function extractErrorMessage(err, fallback) {
  return err.response?.data?.error || fallback
}

function serviceToFormValues(service) {
  return {
    name: service.name ?? '',
    description: service.description ?? '',
    price: service.price != null ? String(service.price) : '',
  }
}

function buildPayload(values) {
  return {
    name: values.name.trim(),
    description: values.description.trim() || null,
    price: values.price === '' ? null : Number(values.price),
  }
}

const inputClasses =
  'block w-full rounded-lg border border-slate-300 px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-accent-500 focus:ring-2 focus:ring-accent-500/30 focus:outline-none'
const labelClasses = 'block text-sm font-medium text-slate-700'

const PER_PAGE = 25
// Search fires a server request per change - debounced so it doesn't send
// one per keystroke while the user is still typing.
const SEARCH_DEBOUNCE_MS = 350

function ServiceModal({ title, initialValues, submitting, error, onSubmit, onClose }) {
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
              <Wrench size={18} />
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
              placeholder="Gift Wrapping"
            />
          </div>

          <div>
            <label htmlFor="description" className={labelClasses}>
              Description
            </label>
            <textarea
              id="description"
              rows={2}
              value={values.description}
              onChange={handleChange('description')}
              className={`mt-1.5 ${inputClasses}`}
              placeholder="Optional"
            />
          </div>

          <div>
            <label htmlFor="price" className={labelClasses}>
              Price
            </label>
            <input
              id="price"
              type="number"
              step="0.01"
              min="0"
              required
              value={values.price}
              onChange={handleChange('price')}
              className={`mt-1.5 ${inputClasses}`}
              placeholder="0.00"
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
              disabled={submitting || !values.name.trim()}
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

function ConfirmDeleteDialog({ service, submitting, onConfirm, onCancel }) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 px-4">
      <div className="w-full max-w-sm rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-red-50 text-red-600">
            <AlertTriangle size={18} />
          </div>
          <h2 className="text-lg font-semibold text-slate-900">Delete service</h2>
        </div>
        <p className="mt-4 text-sm text-slate-600">
          Are you sure you want to delete <span className="font-medium text-slate-900">{service.name}</span>?
          This can&rsquo;t be undone.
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

export default function Services() {
  const { user } = useAuth()
  // Mirrors the backend's MUTATE_ROLES for services - sales_manager and
  // financial_analyst are view-only here.
  const canMutate = user?.role === 'business_owner' || user?.role === 'inventory_manager'
  const formatCurrency = useFormatCurrency()
  const [services, setServices] = useState([])
  const [total, setTotal] = useState(0)
  const [totalPages, setTotalPages] = useState(1)
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')

  const [modalMode, setModalMode] = useState(null) // null | 'create' | 'edit'
  const [editingService, setEditingService] = useState(null)
  const [formError, setFormError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const [deleteTarget, setDeleteTarget] = useState(null)
  const [deleting, setDeleting] = useState(false)

  const [searchInput, setSearchInput] = useState('')
  const [searchQuery, setSearchQuery] = useState('')

  useEffect(() => {
    const id = setTimeout(() => setSearchQuery(searchInput.trim()), SEARCH_DEBOUNCE_MS)
    return () => clearTimeout(id)
  }, [searchInput])

  // A search change resets back to page 1 - staying on, say, page 3 of a
  // result set a new search just shrank would otherwise show an empty page.
  useEffect(() => {
    setPage(1)
  }, [searchQuery])

  async function loadAll() {
    setLoading(true)
    setLoadError('')
    try {
      const params = { page, per_page: PER_PAGE }
      if (searchQuery) params.search = searchQuery
      const data = await listServices(params)
      // Deleting the last item on a page (other than page 1) leaves that
      // page empty even though earlier pages still have results - step
      // back a page rather than show a spuriously "empty" list.
      if (data.items.length === 0 && data.page > 1 && data.total > 0) {
        setPage(data.page - 1)
        return
      }
      setServices(data.items)
      setTotal(data.total)
      setTotalPages(data.total_pages)
    } catch (err) {
      setLoadError(extractErrorMessage(err, 'Failed to load services. Please try again.'))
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
    return onDataChanged('service', loadAll)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [page, searchQuery])

  function openCreateModal() {
    setEditingService(null)
    setFormError('')
    setModalMode('create')
  }

  function openEditModal(service) {
    setEditingService(service)
    setFormError('')
    setModalMode('edit')
  }

  function closeModal() {
    setModalMode(null)
    setEditingService(null)
    setFormError('')
  }

  async function handleSubmit(values) {
    setSubmitting(true)
    setFormError('')
    try {
      const payload = buildPayload(values)
      if (modalMode === 'edit') {
        const updated = await updateService(editingService.id, payload)
        setServices((prev) => prev.map((s) => (s.id === updated.id ? updated : s)))
      } else {
        await createService(payload)
        // A new service may or may not land on the currently viewed page -
        // refetch rather than guess by splicing local state.
        await loadAll()
      }
      closeModal()
    } catch (err) {
      setFormError(extractErrorMessage(err, 'Failed to save service. Please check the form and try again.'))
    } finally {
      setSubmitting(false)
    }
  }

  async function handleDeleteConfirm() {
    setDeleting(true)
    try {
      await deleteService(deleteTarget.id)
      // Deleting changes the page's composition and total count - refetch
      // rather than splice local state, so pagination stays accurate.
      await loadAll()
      setDeleteTarget(null)
    } catch (err) {
      setLoadError(extractErrorMessage(err, 'Failed to delete service. Please try again.'))
      setDeleteTarget(null)
    } finally {
      setDeleting(false)
    }
  }

  return (
    <AppLayout title="Services" subtitle="Offerings">
      <div className="space-y-6">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <p className="text-sm text-slate-500">
              {loading ? 'Loading…' : `${total} service${total === 1 ? '' : 's'}`}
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
              className="flex items-center gap-2 rounded-lg bg-accent-600 px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-accent-700"
            >
              <Plus size={18} />
              New Service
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
                  placeholder="Search by name or description…"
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
                  <th className="px-4 py-3">Description</th>
                  <th className="px-4 py-3 text-right">Price</th>
                  {canMutate && <th className="px-4 py-3 text-right">Actions</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {loading &&
                  Array.from({ length: 8 }).map((_, index) => (
                    <tr key={index} className="animate-pulse">
                      <td className="px-4 py-3.5">
                        <div className="h-3.5 w-32 rounded-full bg-slate-200" />
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="h-3.5 w-40 rounded-full bg-slate-200" />
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="ml-auto h-3.5 w-14 rounded-full bg-slate-200" />
                      </td>
                      {canMutate && (
                        <td className="px-4 py-3.5">
                          <div className="ml-auto h-3.5 w-16 rounded-full bg-slate-200" />
                        </td>
                      )}
                    </tr>
                  ))}

                {!loading && total === 0 && !loadError && (
                  <tr>
                    <td colSpan={canMutate ? 4 : 3} className="px-4 py-12 text-center text-slate-400">
                      <div className="flex flex-col items-center gap-2">
                        <Inbox size={22} className="text-slate-300" />
                        {searchQuery
                          ? 'No services match your search.'
                          : 'No services yet. Click “New Service” to add one.'}
                      </div>
                    </td>
                  </tr>
                )}

                {!loading &&
                  services.map((service) => (
                    <tr key={service.id} className="transition-colors hover:bg-slate-50">
                      <td className="px-4 py-3.5 font-medium text-slate-900">{service.name}</td>
                      <td className="px-4 py-3.5 text-slate-600">{service.description || '-'}</td>
                      <td className="px-4 py-3.5 text-right text-slate-600 tabular-nums">
                        {formatCurrency(service.price)}
                      </td>
                      {canMutate && (
                        <td className="px-4 py-3.5">
                          <div className="flex items-center justify-end gap-1">
                            <button
                              type="button"
                              onClick={() => openEditModal(service)}
                              aria-label={`Edit ${service.name}`}
                              className="rounded-lg p-2 text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-700"
                            >
                              <Pencil size={16} />
                            </button>
                            <button
                              type="button"
                              onClick={() => setDeleteTarget(service)}
                              aria-label={`Delete ${service.name}`}
                              className="rounded-lg p-2 text-slate-500 transition-colors hover:bg-red-50 hover:text-red-600"
                            >
                              <Trash2 size={16} />
                            </button>
                          </div>
                        </td>
                      )}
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
        <ServiceModal
          title={modalMode === 'edit' ? 'Edit service' : 'New service'}
          initialValues={modalMode === 'edit' ? serviceToFormValues(editingService) : EMPTY_FORM}
          submitting={submitting}
          error={formError}
          onSubmit={handleSubmit}
          onClose={closeModal}
        />
      )}

      {deleteTarget && (
        <ConfirmDeleteDialog
          service={deleteTarget}
          submitting={deleting}
          onConfirm={handleDeleteConfirm}
          onCancel={() => setDeleteTarget(null)}
        />
      )}
    </AppLayout>
  )
}
