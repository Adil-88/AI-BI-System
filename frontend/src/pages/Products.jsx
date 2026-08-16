import { useEffect, useMemo, useRef, useState } from 'react'
import {
  AlertCircle,
  AlertTriangle,
  Check,
  ChevronLeft,
  ChevronRight,
  Eye,
  Inbox,
  Package,
  Pencil,
  Plus,
  Search,
  SlidersHorizontal,
  Tag,
  Tags,
  Trash2,
  Truck,
  X,
} from 'lucide-react'
import AppLayout from '../components/layout/AppLayout'
import { useAuth } from '../context/AuthContext'
import { useFormatCurrency } from '../context/BusinessSettingsContext'
import { useProducts } from '../context/ProductsContext'
import { createProduct, deleteProduct, listProducts, updateProduct } from '../services/products'
import { createCategory, deleteCategory, listCategories, updateCategory } from '../services/categories'
import { listSuppliers } from '../services/suppliers'
import { onDataChanged } from '../utils/dataChangeBus'
import {
  createPriceTier,
  deletePriceTier,
  listPriceTiers,
  updatePriceTier,
} from '../services/priceTiers'
import {
  linkSupplier,
  listProductSuppliers,
  unlinkSupplier,
  updateSupplierCost,
} from '../services/productSuppliers'

const EMPTY_FORM = {
  name: '',
  description: '',
  category_id: '',
  selling_price: '',
  stock_quantity: '0',
  reorder_level: '0',
}

// Products are created with a placeholder cost_price of 0 - the form no
// longer collects it since cost is now sourced solely from per-supplier
// pricing (added afterward via the Suppliers panel). The backend still
// requires cost_price on creation, so this satisfies that without
// resurrecting the field in the UI.
const PLACEHOLDER_COST_PRICE = 0

function extractErrorMessage(err, fallback) {
  return err.response?.data?.error || fallback
}

function productToFormValues(product) {
  return {
    name: product.name ?? '',
    description: product.description ?? '',
    category_id: product.category_id != null ? String(product.category_id) : '',
    selling_price: product.selling_price != null ? String(product.selling_price) : '',
    stock_quantity: product.stock_quantity != null ? String(product.stock_quantity) : '0',
    reorder_level: product.reorder_level != null ? String(product.reorder_level) : '0',
  }
}

function buildPayload(values) {
  return {
    name: values.name.trim(),
    description: values.description.trim() || null,
    category_id: values.category_id ? Number(values.category_id) : null,
    selling_price: values.selling_price === '' ? null : Number(values.selling_price),
    stock_quantity: values.stock_quantity === '' ? 0 : Number(values.stock_quantity),
    reorder_level: values.reorder_level === '' ? 0 : Number(values.reorder_level),
  }
}

const inputClasses =
  'block w-full rounded-lg border border-slate-300 px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-accent-500 focus:ring-2 focus:ring-accent-500/30 focus:outline-none'
const labelClasses = 'block text-sm font-medium text-slate-700'

const PER_PAGE = 25
// Search fires a server request per change - debounced so it doesn't send
// one per keystroke while the user is still typing.
const SEARCH_DEBOUNCE_MS = 350

function ProductModal({ title, isEditing, categories, initialValues, submitting, error, onSubmit, onClose }) {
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
              <Package size={18} />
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
              placeholder="Wireless Mouse"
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
            <label htmlFor="category_id" className={labelClasses}>
              Category
            </label>
            <select
              id="category_id"
              required
              value={values.category_id}
              onChange={handleChange('category_id')}
              className={`mt-1.5 ${inputClasses}`}
            >
              {/* Kept as a real option (not just a disabled placeholder) so an
                  existing product that predates this becoming required still
                  displays correctly when edited, rather than silently
                  snapping to whatever category happens to be first in the
                  list - required is enforced server-side (see products.py's
                  REQUIRED_FIELDS), same as every other required field here. */}
              <option value="">None</option>
              {categories.map((category) => (
                <option key={category.id} value={category.id}>
                  {category.name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="selling_price" className={labelClasses}>
              Selling price
            </label>
            <input
              id="selling_price"
              type="number"
              step="0.01"
              min="0"
              required
              value={values.selling_price}
              onChange={handleChange('selling_price')}
              className={`mt-1.5 ${inputClasses}`}
              placeholder="0.00"
            />
          </div>

          <div className="grid grid-cols-2 gap-4">
            <div>
              <label htmlFor="stock_quantity" className={labelClasses}>
                Stock quantity
              </label>
              {isEditing ? (
                <>
                  <input
                    id="stock_quantity"
                    type="text"
                    aria-label="Stock quantity"
                    value={values.stock_quantity}
                    disabled
                    readOnly
                    className={`mt-1.5 ${inputClasses} disabled:cursor-not-allowed disabled:bg-slate-50 disabled:text-slate-500`}
                  />
                  <p className="mt-1 text-xs text-slate-400">
                    Stock only changes via Purchase Orders (receiving) or sales.
                  </p>
                </>
              ) : (
                <input
                  id="stock_quantity"
                  type="number"
                  step="1"
                  min="0"
                  value={values.stock_quantity}
                  onChange={handleChange('stock_quantity')}
                  className={`mt-1.5 ${inputClasses}`}
                />
              )}
            </div>

            <div>
              <label htmlFor="reorder_level" className={labelClasses}>
                Reorder level
              </label>
              <input
                id="reorder_level"
                type="number"
                step="1"
                min="0"
                value={values.reorder_level}
                onChange={handleChange('reorder_level')}
                className={`mt-1.5 ${inputClasses}`}
              />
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

// Generic confirm-delete dialog - used for products, categories, price
// tiers, and supplier links alike, so every destructive action in this file
// goes through the same explicit-confirmation step instead of firing
// immediately on click (category delete used to skip this entirely, which
// let a single misclick silently clear the category off every product that
// referenced it).
function ConfirmDeleteDialog({ title, message, confirmLabel = 'Delete', submitting, onConfirm, onCancel }) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 px-4">
      <div className="w-full max-w-sm rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-red-50 text-red-600">
            <AlertTriangle size={18} />
          </div>
          <h2 className="text-lg font-semibold text-slate-900">{title}</h2>
        </div>
        <p className="mt-4 text-sm text-slate-600">{message}</p>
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
            {submitting ? 'Deleting…' : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  )
}

function PriceTiersModal({ product, canMutate, onClose }) {
  const formatCurrency = useFormatCurrency()
  const [tiers, setTiers] = useState([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')

  const [newMinQty, setNewMinQty] = useState('')
  const [newUnitPrice, setNewUnitPrice] = useState('')
  const [addError, setAddError] = useState('')
  const [adding, setAdding] = useState(false)

  const [editingId, setEditingId] = useState(null)
  const [editMinQty, setEditMinQty] = useState('')
  const [editUnitPrice, setEditUnitPrice] = useState('')
  const [editError, setEditError] = useState('')
  const [savingEdit, setSavingEdit] = useState(false)

  const [deleteTarget, setDeleteTarget] = useState(null)
  const [deletingId, setDeletingId] = useState(null)

  function sortTiers(list) {
    return [...list].sort((a, b) => a.min_quantity - b.min_quantity)
  }

  async function loadTiers() {
    setLoading(true)
    setLoadError('')
    try {
      setTiers(sortTiers(await listPriceTiers(product.id)))
    } catch (err) {
      setLoadError(extractErrorMessage(err, 'Failed to load price tiers.'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadTiers()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // loadTiers always refetches this modal's own product (product.id is
  // fixed for the modal's lifetime), so a single subscription is safe - a
  // tier change on a different product just causes one harmless redundant
  // refetch here, not a staleness bug - see dataChangeBus.js.
  useEffect(() => onDataChanged('price_tier', loadTiers), [])

  async function handleAdd(event) {
    event.preventDefault()
    setAddError('')
    setAdding(true)
    try {
      const created = await createPriceTier(product.id, {
        min_quantity: Number(newMinQty),
        unit_price: Number(newUnitPrice),
      })
      setTiers((prev) => sortTiers([...prev, created]))
      setNewMinQty('')
      setNewUnitPrice('')
    } catch (err) {
      setAddError(extractErrorMessage(err, 'Failed to add tier.'))
    } finally {
      setAdding(false)
    }
  }

  function startEdit(tier) {
    setEditingId(tier.id)
    setEditMinQty(String(tier.min_quantity))
    setEditUnitPrice(String(tier.unit_price))
    setEditError('')
  }

  function cancelEdit() {
    setEditingId(null)
    setEditError('')
  }

  async function saveEdit(tierId) {
    setSavingEdit(true)
    setEditError('')
    try {
      const updated = await updatePriceTier(tierId, {
        min_quantity: Number(editMinQty),
        unit_price: Number(editUnitPrice),
      })
      setTiers((prev) => sortTiers(prev.map((t) => (t.id === tierId ? updated : t))))
      setEditingId(null)
    } catch (err) {
      setEditError(extractErrorMessage(err, 'Failed to update tier.'))
    } finally {
      setSavingEdit(false)
    }
  }

  async function handleDeleteConfirm() {
    const tierId = deleteTarget.id
    setDeletingId(tierId)
    try {
      await deletePriceTier(tierId)
      setTiers((prev) => prev.filter((t) => t.id !== tierId))
      setDeleteTarget(null)
    } catch (err) {
      setLoadError(extractErrorMessage(err, 'Failed to delete tier.'))
      setDeleteTarget(null)
    } finally {
      setDeletingId(null)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 px-4">
      <div className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl sm:p-8">
        <div className="mb-6 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-accent-50 text-accent-600">
              <Tag size={18} />
            </div>
            <div>
              <h2 className="text-lg font-semibold text-slate-900">Price tiers</h2>
              <p className="text-xs text-slate-500">{product.name}</p>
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
          <>
            <div className="overflow-hidden rounded-xl border border-slate-200">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-200 bg-slate-50 text-xs font-medium tracking-wide text-slate-500 uppercase">
                  <tr>
                    <th className="px-4 py-2.5">Min quantity</th>
                    <th className="px-4 py-2.5 text-right">Unit price</th>
                    {canMutate && <th className="px-4 py-2.5 text-right">Actions</th>}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {tiers.length === 0 && (
                    <tr>
                      <td colSpan={canMutate ? 3 : 2} className="px-4 py-8 text-center text-slate-400">
                        <div className="flex flex-col items-center gap-2">
                          <Inbox size={20} className="text-slate-300" />
                          No tiers yet - base selling price applies at any quantity.
                        </div>
                      </td>
                    </tr>
                  )}
                  {tiers.map((tier) =>
                    canMutate && editingId === tier.id ? (
                      <tr key={tier.id} className="bg-accent-50/40">
                        <td className="px-4 py-2">
                          <input
                            type="number"
                            min="1"
                            step="1"
                            aria-label="Min quantity"
                            value={editMinQty}
                            onChange={(event) => setEditMinQty(event.target.value)}
                            className={`${inputClasses} bg-white`}
                          />
                        </td>
                        <td className="px-4 py-2">
                          <input
                            type="number"
                            min="0.01"
                            step="0.01"
                            aria-label="Unit price"
                            value={editUnitPrice}
                            onChange={(event) => setEditUnitPrice(event.target.value)}
                            className={`${inputClasses} bg-white`}
                          />
                        </td>
                        <td className="px-4 py-2">
                          <div className="flex items-center justify-end gap-1">
                            <button
                              type="button"
                              onClick={() => saveEdit(tier.id)}
                              disabled={savingEdit}
                              aria-label="Save tier"
                              className="rounded-lg p-2 text-emerald-600 transition-colors hover:bg-emerald-50 disabled:cursor-not-allowed disabled:opacity-60"
                            >
                              <Check size={16} />
                            </button>
                            <button
                              type="button"
                              onClick={cancelEdit}
                              aria-label="Cancel edit"
                              className="rounded-lg p-2 text-slate-500 transition-colors hover:bg-slate-100"
                            >
                              <X size={16} />
                            </button>
                          </div>
                        </td>
                      </tr>
                    ) : (
                      <tr key={tier.id} className="transition-colors hover:bg-slate-50">
                        <td className="px-4 py-2.5 text-slate-900">{tier.min_quantity}+</td>
                        <td className="px-4 py-2.5 text-right text-slate-600 tabular-nums">
                          {formatCurrency(tier.unit_price)}
                        </td>
                        {canMutate && (
                          <td className="px-4 py-2.5">
                            <div className="flex items-center justify-end gap-1">
                              <button
                                type="button"
                                onClick={() => startEdit(tier)}
                                aria-label={`Edit tier ${tier.min_quantity}+`}
                                className="rounded-lg p-2 text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-700"
                              >
                                <Pencil size={14} />
                              </button>
                              <button
                                type="button"
                                onClick={() => setDeleteTarget(tier)}
                                disabled={deletingId === tier.id}
                                aria-label={`Delete tier ${tier.min_quantity}+`}
                                className="rounded-lg p-2 text-slate-500 transition-colors hover:bg-red-50 hover:text-red-600 disabled:cursor-not-allowed disabled:opacity-60"
                              >
                                <Trash2 size={14} />
                              </button>
                            </div>
                          </td>
                        )}
                      </tr>
                    )
                  )}
                </tbody>
              </table>
            </div>
            {editError && <p className="mt-2 text-sm text-red-600">{editError}</p>}

            {canMutate && (
              <form
                onSubmit={handleAdd}
                className="mt-4 flex flex-wrap items-end gap-3 rounded-xl border border-dashed border-slate-300 bg-slate-50/60 p-3.5"
              >
                <div className="min-w-[8rem] flex-1">
                  <label htmlFor="new_min_quantity" className={labelClasses}>
                    Min quantity
                  </label>
                  <input
                    id="new_min_quantity"
                    type="number"
                    min="1"
                    step="1"
                    required
                    value={newMinQty}
                    onChange={(event) => setNewMinQty(event.target.value)}
                    className={`mt-1.5 ${inputClasses} bg-white`}
                    placeholder="e.g. 10"
                  />
                </div>
                <div className="min-w-[8rem] flex-1">
                  <label htmlFor="new_unit_price" className={labelClasses}>
                    Unit price
                  </label>
                  <input
                    id="new_unit_price"
                    type="number"
                    min="0.01"
                    step="0.01"
                    required
                    value={newUnitPrice}
                    onChange={(event) => setNewUnitPrice(event.target.value)}
                    className={`mt-1.5 ${inputClasses} bg-white`}
                    placeholder="0.00"
                  />
                </div>
                <button
                  type="submit"
                  disabled={adding}
                  className="flex items-center gap-1.5 rounded-lg bg-accent-600 px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-accent-700 disabled:cursor-not-allowed disabled:opacity-60"
                >
                  <Plus size={16} />
                  Add
                </button>
              </form>
            )}
            {addError && <p className="mt-2 text-sm text-red-600">{addError}</p>}
          </>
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

      {deleteTarget && (
        <ConfirmDeleteDialog
          title="Delete price tier"
          message={`Delete the ${deleteTarget.min_quantity}+ tier? Sales at that quantity will fall back to the base selling price. This can't be undone.`}
          submitting={deletingId === deleteTarget.id}
          onConfirm={handleDeleteConfirm}
          onCancel={() => setDeleteTarget(null)}
        />
      )}
    </div>
  )
}

function ProductSuppliersModal({ product, suppliers, canMutate, onClose, onChanged }) {
  const formatCurrency = useFormatCurrency()
  const [links, setLinks] = useState([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')

  const [newSupplierId, setNewSupplierId] = useState('')
  const [newCostPrice, setNewCostPrice] = useState('')
  const [addError, setAddError] = useState('')
  const [adding, setAdding] = useState(false)

  const [editingId, setEditingId] = useState(null)
  const [editCostPrice, setEditCostPrice] = useState('')
  const [editError, setEditError] = useState('')
  const [savingEdit, setSavingEdit] = useState(false)

  const [deleteTarget, setDeleteTarget] = useState(null)
  const [deletingId, setDeletingId] = useState(null)

  async function loadLinks() {
    setLoading(true)
    setLoadError('')
    try {
      setLinks(await listProductSuppliers(product.id))
    } catch (err) {
      setLoadError(extractErrorMessage(err, 'Failed to load suppliers.'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadLinks()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // A supplier link can also be created/updated by the AI as part of
  // create_product/edit_product (see chatbot_tools.py's supplier_link/
  // supplier_change handling) - that write only notifies the 'product'
  // resource (there's no separate propose_link_supplier tool), so this
  // modal, which otherwise only refetches in response to its own local
  // add/edit/remove actions, needs to listen for that too or it's stuck
  // showing whatever it first loaded.
  useEffect(() => onDataChanged('product', loadLinks), [])

  const linkedSupplierIds = useMemo(() => new Set(links.map((link) => link.supplier_id)), [links])
  const availableSuppliers = suppliers.filter((supplier) => !linkedSupplierIds.has(supplier.id))

  async function handleAdd(event) {
    event.preventDefault()
    setAddError('')
    setAdding(true)
    try {
      const created = await linkSupplier(product.id, {
        supplier_id: Number(newSupplierId),
        cost_price: Number(newCostPrice),
      })
      setLinks((prev) => [...prev, created])
      setNewSupplierId('')
      setNewCostPrice('')
      onChanged()
    } catch (err) {
      setAddError(extractErrorMessage(err, 'Failed to link supplier.'))
    } finally {
      setAdding(false)
    }
  }

  function startEdit(link) {
    setEditingId(link.id)
    setEditCostPrice(String(link.cost_price))
    setEditError('')
  }

  function cancelEdit() {
    setEditingId(null)
    setEditError('')
  }

  async function saveEdit(linkId) {
    setSavingEdit(true)
    setEditError('')
    try {
      const updated = await updateSupplierCost(linkId, { cost_price: Number(editCostPrice) })
      setLinks((prev) => prev.map((link) => (link.id === linkId ? updated : link)))
      setEditingId(null)
      onChanged()
    } catch (err) {
      setEditError(extractErrorMessage(err, 'Failed to update cost price.'))
    } finally {
      setSavingEdit(false)
    }
  }

  async function handleRemoveConfirm() {
    const linkId = deleteTarget.id
    setDeletingId(linkId)
    try {
      await unlinkSupplier(linkId)
      setLinks((prev) => prev.filter((link) => link.id !== linkId))
      setDeleteTarget(null)
      onChanged()
    } catch (err) {
      setLoadError(extractErrorMessage(err, 'Failed to remove supplier.'))
      setDeleteTarget(null)
    } finally {
      setDeletingId(null)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 px-4">
      <div className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl sm:p-8">
        <div className="mb-6 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-accent-50 text-accent-600">
              <Truck size={18} />
            </div>
            <div>
              <h2 className="text-lg font-semibold text-slate-900">Suppliers</h2>
              <p className="text-xs text-slate-500">{product.name}</p>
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
          <>
            <div className="overflow-hidden rounded-xl border border-slate-200">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-200 bg-slate-50 text-xs font-medium tracking-wide text-slate-500 uppercase">
                  <tr>
                    <th className="px-4 py-2.5">Supplier</th>
                    <th className="px-4 py-2.5 text-right">Cost price</th>
                    {canMutate && <th className="px-4 py-2.5 text-right">Actions</th>}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {links.length === 0 && (
                    <tr>
                      <td colSpan={canMutate ? 3 : 2} className="px-4 py-8 text-center text-slate-400">
                        <div className="flex flex-col items-center gap-2">
                          <Inbox size={20} className="text-slate-300" />
                          Not linked to any supplier yet.
                        </div>
                      </td>
                    </tr>
                  )}
                  {links.map((link) =>
                    canMutate && editingId === link.id ? (
                      <tr key={link.id} className="bg-accent-50/40">
                        <td className="px-4 py-2.5 text-slate-900">{link.supplier_name}</td>
                        <td className="px-4 py-2">
                          <input
                            type="number"
                            min="0.01"
                            step="0.01"
                            aria-label="Cost price"
                            value={editCostPrice}
                            onChange={(event) => setEditCostPrice(event.target.value)}
                            className={`${inputClasses} bg-white`}
                          />
                        </td>
                        <td className="px-4 py-2">
                          <div className="flex items-center justify-end gap-1">
                            <button
                              type="button"
                              onClick={() => saveEdit(link.id)}
                              disabled={savingEdit}
                              aria-label="Save cost price"
                              className="rounded-lg p-2 text-emerald-600 transition-colors hover:bg-emerald-50 disabled:cursor-not-allowed disabled:opacity-60"
                            >
                              <Check size={16} />
                            </button>
                            <button
                              type="button"
                              onClick={cancelEdit}
                              aria-label="Cancel edit"
                              className="rounded-lg p-2 text-slate-500 transition-colors hover:bg-slate-100"
                            >
                              <X size={16} />
                            </button>
                          </div>
                        </td>
                      </tr>
                    ) : (
                      <tr key={link.id} className="transition-colors hover:bg-slate-50">
                        <td className="px-4 py-2.5 text-slate-900">{link.supplier_name}</td>
                        <td className="px-4 py-2.5 text-right text-slate-600 tabular-nums">
                          {formatCurrency(link.cost_price)}
                        </td>
                        {canMutate && (
                          <td className="px-4 py-2.5">
                            <div className="flex items-center justify-end gap-1">
                              <button
                                type="button"
                                onClick={() => startEdit(link)}
                                aria-label={`Edit cost price for ${link.supplier_name}`}
                                className="rounded-lg p-2 text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-700"
                              >
                                <Pencil size={14} />
                              </button>
                              <button
                                type="button"
                                onClick={() => setDeleteTarget(link)}
                                disabled={deletingId === link.id}
                                aria-label={`Remove ${link.supplier_name}`}
                                className="rounded-lg p-2 text-slate-500 transition-colors hover:bg-red-50 hover:text-red-600 disabled:cursor-not-allowed disabled:opacity-60"
                              >
                                <Trash2 size={14} />
                              </button>
                            </div>
                          </td>
                        )}
                      </tr>
                    )
                  )}
                </tbody>
              </table>
            </div>
            {editError && <p className="mt-2 text-sm text-red-600">{editError}</p>}

            {canMutate && availableSuppliers.length > 0 ? (
              <form
                onSubmit={handleAdd}
                className="mt-4 flex flex-wrap items-end gap-3 rounded-xl border border-dashed border-slate-300 bg-slate-50/60 p-3.5"
              >
                <div className="min-w-[10rem] flex-1">
                  <label htmlFor="new_supplier_id" className={labelClasses}>
                    Supplier
                  </label>
                  <select
                    id="new_supplier_id"
                    required
                    value={newSupplierId}
                    onChange={(event) => setNewSupplierId(event.target.value)}
                    className={`mt-1.5 ${inputClasses} bg-white`}
                  >
                    <option value="">Select a supplier…</option>
                    {availableSuppliers.map((supplier) => (
                      <option key={supplier.id} value={supplier.id}>
                        {supplier.name}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="w-32">
                  <label htmlFor="new_cost_price" className={labelClasses}>
                    Cost price
                  </label>
                  <input
                    id="new_cost_price"
                    type="number"
                    min="0.01"
                    step="0.01"
                    required
                    value={newCostPrice}
                    onChange={(event) => setNewCostPrice(event.target.value)}
                    className={`mt-1.5 ${inputClasses} bg-white`}
                    placeholder="0.00"
                  />
                </div>
                <button
                  type="submit"
                  disabled={adding}
                  className="flex items-center gap-1.5 rounded-lg bg-accent-600 px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-accent-700 disabled:cursor-not-allowed disabled:opacity-60"
                >
                  <Plus size={16} />
                  Add
                </button>
              </form>
            ) : (
              canMutate &&
              suppliers.length > 0 && (
                <p className="mt-4 text-xs text-slate-400">
                  All suppliers are already linked to this product.
                </p>
              )
            )}
            {addError && <p className="mt-2 text-sm text-red-600">{addError}</p>}
          </>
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

      {deleteTarget && (
        <ConfirmDeleteDialog
          title="Remove supplier"
          message={`Remove ${deleteTarget.supplier_name} as a supplier for ${product.name}? This only removes the link and its cost price - it won't affect past purchase orders.`}
          confirmLabel="Remove"
          submitting={deletingId === deleteTarget.id}
          onConfirm={handleRemoveConfirm}
          onCancel={() => setDeleteTarget(null)}
        />
      )}
    </div>
  )
}

// Read-only "full product info" popup - everything the table itself
// shows, plus the price tiers and supplier parts that otherwise only live
// behind their own separate action buttons/modals (PriceTiersModal/
// ProductSuppliersModal above). Editing still only happens through those
// existing modals or the Edit button - this one is display-only, matching
// the "View" naming used for its trigger button.
function ProductDetailModal({ product, categoryName, onClose }) {
  const formatCurrency = useFormatCurrency()
  const [tiers, setTiers] = useState([])
  const [links, setLinks] = useState([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setLoadError('')
    Promise.all([listPriceTiers(product.id), listProductSuppliers(product.id)])
      .then(([tiersData, linksData]) => {
        if (cancelled) return
        setTiers([...tiersData].sort((a, b) => a.min_quantity - b.min_quantity))
        setLinks(linksData)
      })
      .catch((err) => {
        if (!cancelled) setLoadError(extractErrorMessage(err, 'Failed to load product details.'))
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [product.id])

  const lowStock = product.stock_quantity <= product.reorder_level

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 px-4">
      <div className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl sm:p-8">
        <div className="mb-6 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-accent-50 text-accent-600">
              <Package size={18} />
            </div>
            <div>
              <h2 className="flex items-center gap-2 text-lg font-semibold text-slate-900">
                {product.name}
                {lowStock && (
                  <span className="inline-flex items-center gap-1 rounded-full bg-red-50 px-2 py-0.5 text-xs leading-none font-medium text-red-700 ring-1 ring-inset ring-red-600/20">
                    <AlertTriangle size={11} className="shrink-0" />
                    Low stock
                  </span>
                )}
              </h2>
              <p className="text-xs text-slate-500">#{product.id}</p>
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

        {product.description && <p className="mb-5 text-sm text-slate-600">{product.description}</p>}

        <dl className="grid grid-cols-2 gap-x-4 gap-y-3 text-sm">
          <div>
            <dt className="text-xs font-medium text-slate-500">Category</dt>
            <dd className="mt-0.5 text-slate-900">{categoryName || 'None'}</dd>
          </div>
          <div>
            <dt className="text-xs font-medium text-slate-500">Selling price</dt>
            <dd className="mt-0.5 text-slate-900">{formatCurrency(product.selling_price)}</dd>
          </div>
          <div>
            <dt className="text-xs font-medium text-slate-500">Stock</dt>
            <dd className={`mt-0.5 font-semibold ${lowStock ? 'text-red-700' : 'text-slate-900'}`}>
              {product.stock_quantity}
            </dd>
          </div>
          <div>
            <dt className="text-xs font-medium text-slate-500">Reorder level</dt>
            <dd className="mt-0.5 text-slate-900">{product.reorder_level}</dd>
          </div>
        </dl>

        {loadError && (
          <div
            role="alert"
            className="mt-5 flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3.5 py-3 text-sm text-red-700"
          >
            <AlertCircle size={16} className="mt-0.5 shrink-0" />
            <span>{loadError}</span>
          </div>
        )}

        <div className="mt-6">
          <h3 className="mb-2 flex items-center gap-1.5 text-sm font-semibold text-slate-900">
            <Tag size={14} className="text-slate-400" />
            Price tiers
          </h3>
          {loading ? (
            <p className="py-4 text-center text-sm text-slate-400">Loading…</p>
          ) : tiers.length === 0 ? (
            <p className="rounded-xl border border-dashed border-slate-200 px-4 py-4 text-center text-xs text-slate-400">
              No tiers yet - base selling price applies at any quantity.
            </p>
          ) : (
            <div className="overflow-hidden rounded-xl border border-slate-200">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-200 bg-slate-50 text-xs font-medium tracking-wide text-slate-500 uppercase">
                  <tr>
                    <th className="px-4 py-2">Min quantity</th>
                    <th className="px-4 py-2 text-right">Unit price</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {tiers.map((tier) => (
                    <tr key={tier.id}>
                      <td className="px-4 py-2 text-slate-900">{tier.min_quantity}+</td>
                      <td className="px-4 py-2 text-right text-slate-600 tabular-nums">
                        {formatCurrency(tier.unit_price)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="mt-6">
          <h3 className="mb-2 flex items-center gap-1.5 text-sm font-semibold text-slate-900">
            <Truck size={14} className="text-slate-400" />
            Suppliers
          </h3>
          {loading ? (
            <p className="py-4 text-center text-sm text-slate-400">Loading…</p>
          ) : links.length === 0 ? (
            <p className="rounded-xl border border-dashed border-slate-200 px-4 py-4 text-center text-xs text-slate-400">
              Not linked to any supplier yet.
            </p>
          ) : (
            <div className="overflow-hidden rounded-xl border border-slate-200">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-200 bg-slate-50 text-xs font-medium tracking-wide text-slate-500 uppercase">
                  <tr>
                    <th className="px-4 py-2">Supplier</th>
                    <th className="px-4 py-2 text-right">Cost price</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {links.map((link) => (
                    <tr key={link.id}>
                      <td className="px-4 py-2 text-slate-900">{link.supplier_name}</td>
                      <td className="px-4 py-2 text-right text-slate-600 tabular-nums">
                        {formatCurrency(link.cost_price)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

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

function CategoriesModal({ canMutate, onClose, onChanged }) {
  const { user } = useAuth()
  const [categories, setCategories] = useState([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')

  const [newName, setNewName] = useState('')
  const [newDescription, setNewDescription] = useState('')
  const [addError, setAddError] = useState('')
  const [adding, setAdding] = useState(false)

  const [editingId, setEditingId] = useState(null)
  const [editName, setEditName] = useState('')
  const [editDescription, setEditDescription] = useState('')
  const [editError, setEditError] = useState('')
  const [savingEdit, setSavingEdit] = useState(false)

  const [deleteTarget, setDeleteTarget] = useState(null)
  const [deletingId, setDeletingId] = useState(null)

  async function loadCategories() {
    setLoading(true)
    setLoadError('')
    try {
      setCategories(await listCategories())
    } catch (err) {
      setLoadError(extractErrorMessage(err, 'Failed to load categories.'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadCategories()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // loadCategories has no page/filter state to go stale over (it always
  // fetches the full unpaginated list), so a single subscription for the
  // life of this modal is safe - see dataChangeBus.js.
  useEffect(() => onDataChanged('category', loadCategories), [])

  async function handleAdd(event) {
    event.preventDefault()
    setAddError('')
    setAdding(true)
    try {
      const created = await createCategory({
        name: newName.trim(),
        description: newDescription.trim() || null,
        user_id: user.id,
      })
      setCategories((prev) => [...prev, created])
      setNewName('')
      setNewDescription('')
      onChanged()
    } catch (err) {
      setAddError(extractErrorMessage(err, 'Failed to add category.'))
    } finally {
      setAdding(false)
    }
  }

  function startEdit(category) {
    setEditingId(category.id)
    setEditName(category.name)
    setEditDescription(category.description ?? '')
    setEditError('')
  }

  function cancelEdit() {
    setEditingId(null)
    setEditError('')
  }

  async function saveEdit(categoryId) {
    setSavingEdit(true)
    setEditError('')
    try {
      const updated = await updateCategory(categoryId, {
        name: editName.trim(),
        description: editDescription.trim() || null,
        user_id: user.id,
      })
      setCategories((prev) => prev.map((c) => (c.id === categoryId ? updated : c)))
      setEditingId(null)
      onChanged()
    } catch (err) {
      setEditError(extractErrorMessage(err, 'Failed to update category.'))
    } finally {
      setSavingEdit(false)
    }
  }

  async function handleDeleteConfirm() {
    const categoryId = deleteTarget.id
    setDeletingId(categoryId)
    try {
      // The backend blocks this outright (409) if any product still
      // references the category - see check_category_deletable in
      // routes/categories.py - so a failed delete here just means that,
      // surfaced via the catch block below (see the dialog's message for
      // what the user is told to do about it).
      await deleteCategory(categoryId)
      setCategories((prev) => prev.filter((c) => c.id !== categoryId))
      setDeleteTarget(null)
      onChanged()
    } catch (err) {
      setLoadError(extractErrorMessage(err, 'Failed to delete category. Please try again.'))
      setDeleteTarget(null)
    } finally {
      setDeletingId(null)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 px-4">
      <div className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl sm:p-8">
        <div className="mb-6 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-accent-50 text-accent-600">
              <Tags size={18} />
            </div>
            <h2 className="text-lg font-semibold text-slate-900">Manage categories</h2>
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
          <>
            <div className="overflow-hidden rounded-xl border border-slate-200">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-200 bg-slate-50 text-xs font-medium tracking-wide text-slate-500 uppercase">
                  <tr>
                    <th className="px-4 py-2.5">Name</th>
                    <th className="px-4 py-2.5">Description</th>
                    {canMutate && <th className="px-4 py-2.5 text-right">Actions</th>}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {categories.length === 0 && (
                    <tr>
                      <td colSpan={canMutate ? 3 : 2} className="px-4 py-8 text-center text-slate-400">
                        <div className="flex flex-col items-center gap-2">
                          <Inbox size={20} className="text-slate-300" />
                          No categories yet.
                        </div>
                      </td>
                    </tr>
                  )}
                  {categories.map((category) =>
                    canMutate && editingId === category.id ? (
                      <tr key={category.id} className="bg-accent-50/40">
                        <td className="px-4 py-2">
                          <input
                            aria-label="Name"
                            maxLength={150}
                            value={editName}
                            onChange={(event) => setEditName(event.target.value)}
                            className={`${inputClasses} bg-white`}
                          />
                        </td>
                        <td className="px-4 py-2">
                          <input
                            aria-label="Description"
                            value={editDescription}
                            onChange={(event) => setEditDescription(event.target.value)}
                            className={`${inputClasses} bg-white`}
                          />
                        </td>
                        <td className="px-4 py-2">
                          <div className="flex items-center justify-end gap-1">
                            <button
                              type="button"
                              onClick={() => saveEdit(category.id)}
                              disabled={savingEdit || !editName.trim()}
                              aria-label="Save category"
                              className="rounded-lg p-2 text-emerald-600 transition-colors hover:bg-emerald-50 disabled:cursor-not-allowed disabled:opacity-60"
                            >
                              <Check size={16} />
                            </button>
                            <button
                              type="button"
                              onClick={cancelEdit}
                              aria-label="Cancel edit"
                              className="rounded-lg p-2 text-slate-500 transition-colors hover:bg-slate-100"
                            >
                              <X size={16} />
                            </button>
                          </div>
                        </td>
                      </tr>
                    ) : (
                      <tr key={category.id} className="transition-colors hover:bg-slate-50">
                        <td className="px-4 py-2.5 text-slate-900">{category.name}</td>
                        <td className="px-4 py-2.5 text-slate-600">{category.description || '-'}</td>
                        {canMutate && (
                          <td className="px-4 py-2.5">
                            <div className="flex items-center justify-end gap-1">
                              <button
                                type="button"
                                onClick={() => startEdit(category)}
                                aria-label={`Edit ${category.name}`}
                                className="rounded-lg p-2 text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-700"
                              >
                                <Pencil size={14} />
                              </button>
                              <button
                                type="button"
                                onClick={() => setDeleteTarget(category)}
                                disabled={deletingId === category.id}
                                aria-label={`Delete ${category.name}`}
                                className="rounded-lg p-2 text-slate-500 transition-colors hover:bg-red-50 hover:text-red-600 disabled:cursor-not-allowed disabled:opacity-60"
                              >
                                <Trash2 size={14} />
                              </button>
                            </div>
                          </td>
                        )}
                      </tr>
                    )
                  )}
                </tbody>
              </table>
            </div>
            {editError && <p className="mt-2 text-sm text-red-600">{editError}</p>}

            {canMutate && (
              <form
                onSubmit={handleAdd}
                className="mt-4 flex flex-wrap items-end gap-3 rounded-xl border border-dashed border-slate-300 bg-slate-50/60 p-3.5"
              >
                <div className="min-w-[10rem] flex-1">
                  <label htmlFor="new_category_name" className={labelClasses}>
                    Name
                  </label>
                  <input
                    id="new_category_name"
                    required
                    maxLength={150}
                    value={newName}
                    onChange={(event) => setNewName(event.target.value)}
                    className={`mt-1.5 ${inputClasses} bg-white`}
                    placeholder="e.g. Electronics"
                  />
                </div>
                <div className="min-w-[10rem] flex-1">
                  <label htmlFor="new_category_description" className={labelClasses}>
                    Description
                  </label>
                  <input
                    id="new_category_description"
                    value={newDescription}
                    onChange={(event) => setNewDescription(event.target.value)}
                    className={`mt-1.5 ${inputClasses} bg-white`}
                    placeholder="Optional"
                  />
                </div>
                <button
                  type="submit"
                  disabled={adding || !newName.trim()}
                  className="flex items-center gap-1.5 rounded-lg bg-accent-600 px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-accent-700 disabled:cursor-not-allowed disabled:opacity-60"
                >
                  <Plus size={16} />
                  Add
                </button>
              </form>
            )}
            {addError && <p className="mt-2 text-sm text-red-600">{addError}</p>}
          </>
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

      {deleteTarget && (
        <ConfirmDeleteDialog
          title="Delete category"
          message={`Delete "${deleteTarget.name}"? This can't be undone. If any products still use this category, deletion will be blocked - reassign or remove those products first.`}
          submitting={deletingId === deleteTarget.id}
          onConfirm={handleDeleteConfirm}
          onCancel={() => setDeleteTarget(null)}
        />
      )}
    </div>
  )
}

export default function Products() {
  const { user } = useAuth()
  // Mirrors the backend's MUTATE_ROLES for products/categories/suppliers -
  // sales_manager and financial_analyst are view-only here.
  const canMutate = user?.role === 'business_owner' || user?.role === 'inventory_manager'
  const formatCurrency = useFormatCurrency()
  // ProductsContext is the shared, app-wide product list (Dashboard's
  // low-stock tile reads from it) - this page keeps its own separate,
  // paginated copy for its own table, but calls refetch() after any
  // mutation here so the shared copy doesn't go stale for the rest of the
  // session (e.g. Dashboard still showing a just-deleted product, or a
  // stale low-stock count after an edit changes reorder_level).
  const { refetch: refetchSharedProducts } = useProducts()
  const [products, setProducts] = useState([])
  const [total, setTotal] = useState(0)
  const [totalPages, setTotalPages] = useState(1)
  const [page, setPage] = useState(1)
  const [categories, setCategories] = useState([])
  const [suppliers, setSuppliers] = useState([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')

  const [modalMode, setModalMode] = useState(null) // null | 'create' | 'edit'
  const [editingProduct, setEditingProduct] = useState(null)
  const [formError, setFormError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const [deleteTarget, setDeleteTarget] = useState(null)
  const [deleting, setDeleting] = useState(false)

  const [pricingProduct, setPricingProduct] = useState(null)
  const [supplierProduct, setSupplierProduct] = useState(null)
  const [viewingProduct, setViewingProduct] = useState(null)
  const [supplierLinksByProductId, setSupplierLinksByProductId] = useState({})
  const [categoriesModalOpen, setCategoriesModalOpen] = useState(false)

  const [categoryFilter, setCategoryFilter] = useState('all')
  const [lowStockOnly, setLowStockOnly] = useState(false)
  const [searchInput, setSearchInput] = useState('')
  const [searchQuery, setSearchQuery] = useState('')

  useEffect(() => {
    const id = setTimeout(() => setSearchQuery(searchInput.trim()), SEARCH_DEBOUNCE_MS)
    return () => clearTimeout(id)
  }, [searchInput])

  useEffect(() => {
    setPage(1)
  }, [categoryFilter, lowStockOnly, searchQuery])

  // Categories/suppliers are small lookup lists used across this whole page
  // (filters, the New/Edit form, the supplier-link modal) - fetched once,
  // unpaginated, separately from the paginated products list itself.
  async function loadLookups() {
    try {
      const [categoriesData, suppliersData] = await Promise.all([listCategories(), listSuppliers()])
      setCategories(categoriesData)
      setSuppliers(suppliersData)
    } catch (err) {
      setLoadError(extractErrorMessage(err, 'Failed to load products. Please try again.'))
    }
  }

  // Guards against an out-of-order response overwriting a newer one when
  // filter/page changes fire overlapping requests (e.g. rapid filter
  // toggling) - each call gets an id, and only the most recent id's result
  // is ever applied to state.
  const loadProductsRequestId = useRef(0)

  async function loadProducts() {
    const requestId = ++loadProductsRequestId.current
    setLoading(true)
    setLoadError('')
    try {
      const params = { page, per_page: PER_PAGE }
      if (categoryFilter !== 'all') params.category_id = categoryFilter
      if (lowStockOnly) params.low_stock_only = true
      if (searchQuery) params.search = searchQuery
      const data = await listProducts(params)
      if (requestId !== loadProductsRequestId.current) return
      if (data.items.length === 0 && data.page > 1 && data.total > 0) {
        setPage(data.page - 1)
        return
      }
      setProducts(data.items)
      setTotal(data.total)
      setTotalPages(data.total_pages)
    } catch (err) {
      if (requestId !== loadProductsRequestId.current) return
      setLoadError(extractErrorMessage(err, 'Failed to load products. Please try again.'))
    } finally {
      if (requestId === loadProductsRequestId.current) setLoading(false)
    }
  }

  useEffect(() => {
    loadLookups()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // loadLookups has no page/filter state to go stale over (it always
  // fetches both full unpaginated lists), so a single subscription for the
  // life of this page is safe - see dataChangeBus.js. Covers both an
  // AI-created category (used by the filter/product-form dropdown here)
  // and an AI-created supplier (used by the product-form/supplier-links
  // dropdown).
  useEffect(() => {
    const unsubCategory = onDataChanged('category', loadLookups)
    const unsubSupplier = onDataChanged('supplier', loadLookups)
    return () => {
      unsubCategory()
      unsubSupplier()
    }
  }, [])

  useEffect(() => {
    loadProducts()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [page, categoryFilter, lowStockOnly, searchQuery])

  // Re-subscribed whenever loadProducts's own inputs change, so the handler
  // always refetches the page/filters actually being viewed rather than a
  // stale snapshot from whenever this effect first ran - see dataChangeBus.js.
  useEffect(() => {
    return onDataChanged('product', loadProducts)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [page, categoryFilter, lowStockOnly, searchQuery])

  useEffect(() => {
    // Only fetch for products whose links aren't already cached - a
    // product's own entry is kept fresh separately by refreshSupplierLinks
    // (called after every add/edit/remove in ProductSuppliersModal), so
    // re-fetching every visible product's links on every filter/page change
    // was pure redundant N+1 traffic for rows we'd already loaded once.
    const missing = products.filter((product) => !(product.id in supplierLinksByProductId))
    if (missing.length === 0) return
    let cancelled = false
    Promise.all(
      missing.map((product) =>
        listProductSuppliers(product.id)
          .then((links) => [product.id, links])
          .catch(() => [product.id, []])
      )
    ).then((results) => {
      if (!cancelled) {
        setSupplierLinksByProductId((prev) => ({ ...prev, ...Object.fromEntries(results) }))
      }
    })
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [products])

  async function refreshSupplierLinks(productId) {
    try {
      const links = await listProductSuppliers(productId)
      setSupplierLinksByProductId((prev) => ({ ...prev, [productId]: links }))
    } catch {
      // best-effort refresh - the modal itself already reflects the latest state
    }
  }

  async function refreshCategories() {
    try {
      setCategories(await listCategories())
    } catch {
      // best-effort refresh - the modal itself already reflects the latest state
    }
  }

  const categoryMap = useMemo(
    () => Object.fromEntries(categories.map((category) => [category.id, category.name])),
    [categories]
  )

  function openCreateModal() {
    setEditingProduct(null)
    setFormError('')
    setModalMode('create')
  }

  function openEditModal(product) {
    setEditingProduct(product)
    setFormError('')
    setModalMode('edit')
  }

  function closeModal() {
    setModalMode(null)
    setEditingProduct(null)
    setFormError('')
  }

  async function handleSubmit(values) {
    setSubmitting(true)
    setFormError('')
    try {
      const payload = buildPayload(values)
      if (modalMode === 'edit') {
        // cost_price and stock_quantity are intentionally omitted here - the
        // backend leaves fields absent from the payload untouched on partial
        // update. cost_price is preserved rather than overwritten (it's not
        // collected by this form at all); stock_quantity is locked in the UI
        // and the backend now rejects PUT requests that include it, since
        // stock should only ever move via Purchase Orders or the sales flow.
        const { stock_quantity: _stockQuantity, ...editPayload } = payload
        const updated = await updateProduct(editingProduct.id, editPayload)
        setProducts((prev) => prev.map((p) => (p.id === updated.id ? updated : p)))
      } else {
        await createProduct({
          ...payload,
          cost_price: PLACEHOLDER_COST_PRICE,
        })
        // A new product may or may not land on the currently viewed page -
        // refetch rather than guess by splicing local state.
        await loadProducts()
      }
      // Keeps the shared app-wide product list (Dashboard's low-stock tile)
      // in sync with what this page just changed - see the comment on
      // refetchSharedProducts above.
      refetchSharedProducts()
      closeModal()
    } catch (err) {
      setFormError(extractErrorMessage(err, 'Failed to save product. Please check the form and try again.'))
    } finally {
      setSubmitting(false)
    }
  }

  async function handleDeleteConfirm() {
    setDeleting(true)
    try {
      await deleteProduct(deleteTarget.id)
      // Deleting changes the page's composition and total count - refetch
      // rather than splice local state, so pagination stays accurate.
      await loadProducts()
      refetchSharedProducts()
      setDeleteTarget(null)
    } catch (err) {
      setLoadError(extractErrorMessage(err, 'Failed to delete product. Please try again.'))
      setDeleteTarget(null)
    } finally {
      setDeleting(false)
    }
  }

  return (
    <AppLayout title="Products" subtitle="Inventory">
      <div className="space-y-6">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <p className="text-sm text-slate-500">
              {loading ? 'Loading…' : `${total} product${total === 1 ? '' : 's'}`}
            </p>
            {!canMutate && (
              <span className="inline-flex items-center gap-1.5 rounded-full bg-amber-50 px-2.5 py-1 text-xs font-medium text-amber-700 ring-1 ring-inset ring-amber-600/20">
                <span className="h-1.5 w-1.5 rounded-full bg-amber-500" />
                View only
              </span>
            )}
          </div>
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setCategoriesModalOpen(true)}
              className="flex items-center gap-2 rounded-lg border border-slate-300 px-4 py-2.5 text-sm font-semibold text-slate-700 transition-colors hover:bg-slate-100"
            >
              <Tags size={18} />
              {canMutate ? 'Manage categories' : 'View categories'}
            </button>
            {canMutate && (
              <button
                type="button"
                onClick={openCreateModal}
                className="flex items-center gap-2 rounded-lg bg-accent-600 px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-accent-700"
              >
                <Plus size={18} />
                New Product
              </button>
            )}
          </div>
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

            <div className="min-w-[200px]">
              <label htmlFor="filter_category" className={labelClasses}>
                Category
              </label>
              <select
                id="filter_category"
                value={categoryFilter}
                onChange={(event) => setCategoryFilter(event.target.value)}
                className={`mt-1.5 ${inputClasses}`}
              >
                <option value="all">All categories</option>
                {categories.map((category) => (
                  <option key={category.id} value={String(category.id)}>
                    {category.name}
                  </option>
                ))}
              </select>
            </div>

            <label className="flex items-center gap-2 pb-2.5 text-sm font-medium text-slate-700">
              <input
                type="checkbox"
                checked={lowStockOnly}
                onChange={(event) => setLowStockOnly(event.target.checked)}
                className="h-4 w-4 rounded border-slate-300 text-accent-600 focus:ring-2 focus:ring-accent-500/30"
              />
              Low stock only
            </label>
          </div>
        </div>

        <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 bg-slate-50 text-xs font-medium tracking-wide text-slate-500 uppercase">
                <tr>
                  <th className="px-4 py-3">ID</th>
                  <th className="px-4 py-3">Name</th>
                  <th className="px-4 py-3 text-right">Cost</th>
                  <th className="px-4 py-3 text-right">Selling price</th>
                  <th className="px-4 py-3 text-right">Stock</th>
                  <th className="px-4 py-3 text-right">Reorder level</th>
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
                        <div className="h-3.5 w-32 rounded-full bg-slate-200" />
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="ml-auto h-3.5 w-14 rounded-full bg-slate-200" />
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="ml-auto h-3.5 w-14 rounded-full bg-slate-200" />
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="ml-auto h-3.5 w-10 rounded-full bg-slate-200" />
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="ml-auto h-3.5 w-10 rounded-full bg-slate-200" />
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="ml-auto h-3.5 w-20 rounded-full bg-slate-200" />
                      </td>
                    </tr>
                  ))}

                {!loading && total === 0 && !loadError && (
                  <tr>
                    <td colSpan={7} className="px-4 py-12 text-center text-slate-400">
                      <div className="flex flex-col items-center gap-2">
                        <Inbox size={22} className="text-slate-300" />
                        {categoryFilter !== 'all' || lowStockOnly || searchQuery
                          ? 'No products match the selected filters.'
                          : 'No products yet. Click “New Product” to add one.'}
                      </div>
                    </td>
                  </tr>
                )}

                {!loading &&
                  products.map((product) => {
                    const lowStock = product.stock_quantity <= product.reorder_level
                    const supplierLinks = supplierLinksByProductId[product.id]
                    return (
                      <tr
                        key={product.id}
                        className={`transition-colors ${
                          lowStock ? 'bg-red-50/50 hover:bg-red-50' : 'hover:bg-slate-50'
                        }`}
                      >
                        <td className="px-4 py-3.5 text-slate-500 tabular-nums">#{product.id}</td>
                        <td className="px-4 py-3.5 font-medium text-slate-900">
                          <div className="flex items-center gap-2">
                            {product.name}
                            {lowStock && (
                              <span className="inline-flex items-center gap-1 rounded-full bg-red-50 px-2 py-0.5 text-xs leading-none font-medium text-red-700 ring-1 ring-inset ring-red-600/20">
                                <AlertTriangle size={12} className="shrink-0" />
                                Low stock
                              </span>
                            )}
                          </div>
                        </td>
                        <td className="px-4 py-3.5 text-right text-slate-600 tabular-nums">
                          {!supplierLinks ? (
                            '…'
                          ) : supplierLinks.length === 0 ? (
                            <span className="inline-block text-left text-xs text-slate-400">
                              No suppliers linked - add one to set cost
                            </span>
                          ) : (
                            formatCurrency(Math.min(...supplierLinks.map((link) => Number(link.cost_price))))
                          )}
                        </td>
                        <td className="px-4 py-3.5 text-right text-slate-600 tabular-nums">
                          {formatCurrency(product.selling_price)}
                        </td>
                        <td
                          className={`px-4 py-3.5 text-right font-semibold tabular-nums ${
                            lowStock ? 'text-red-700' : 'text-slate-900'
                          }`}
                        >
                          {product.stock_quantity}
                        </td>
                        <td className="px-4 py-3.5 text-right text-slate-600 tabular-nums">
                          {product.reorder_level}
                        </td>
                        <td className="px-4 py-3.5">
                          <div className="flex items-center justify-end gap-1">
                            <button
                              type="button"
                              onClick={() => setViewingProduct(product)}
                              aria-label={`View ${product.name}`}
                              className="flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-sm font-medium text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-700"
                            >
                              <Eye size={16} />
                              View
                            </button>
                            {/* Price tiers and supplier links are viewable by all 4
                                roles per the backend - only mutating them is
                                restricted, so these two buttons stay visible for
                                everyone (the modals themselves go read-only when
                                canMutate is false), matching the "View categories"
                                pattern used above rather than hiding the data
                                entirely from roles allowed to see it. */}
                            <button
                              type="button"
                              onClick={() => setSupplierProduct(product)}
                              aria-label={`${canMutate ? 'Manage' : 'View'} suppliers for ${product.name}`}
                              className="rounded-lg p-2 text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-700"
                            >
                              <Truck size={16} />
                            </button>
                            <button
                              type="button"
                              onClick={() => setPricingProduct(product)}
                              aria-label={`${canMutate ? 'Manage' : 'View'} price tiers for ${product.name}`}
                              className="rounded-lg p-2 text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-700"
                            >
                              <Tag size={16} />
                            </button>
                            {canMutate && (
                              <>
                                <button
                                  type="button"
                                  onClick={() => openEditModal(product)}
                                  aria-label={`Edit ${product.name}`}
                                  className="rounded-lg p-2 text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-700"
                                >
                                  <Pencil size={16} />
                                </button>
                                <button
                                  type="button"
                                  onClick={() => setDeleteTarget(product)}
                                  aria-label={`Delete ${product.name}`}
                                  className="rounded-lg p-2 text-slate-500 transition-colors hover:bg-red-50 hover:text-red-600"
                                >
                                  <Trash2 size={16} />
                                </button>
                              </>
                            )}
                          </div>
                        </td>
                      </tr>
                    )
                  })}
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
        <ProductModal
          title={modalMode === 'edit' ? 'Edit product' : 'New product'}
          isEditing={modalMode === 'edit'}
          categories={categories}
          initialValues={modalMode === 'edit' ? productToFormValues(editingProduct) : EMPTY_FORM}
          submitting={submitting}
          error={formError}
          onSubmit={handleSubmit}
          onClose={closeModal}
        />
      )}

      {deleteTarget && (
        <ConfirmDeleteDialog
          title="Delete product"
          message={
            <>
              Are you sure you want to delete{' '}
              <span className="font-medium text-slate-900">{deleteTarget.name}</span>? This can&rsquo;t
              be undone.
            </>
          }
          submitting={deleting}
          onConfirm={handleDeleteConfirm}
          onCancel={() => setDeleteTarget(null)}
        />
      )}

      {pricingProduct && (
        <PriceTiersModal product={pricingProduct} canMutate={canMutate} onClose={() => setPricingProduct(null)} />
      )}

      {supplierProduct && (
        <ProductSuppliersModal
          product={supplierProduct}
          suppliers={suppliers}
          canMutate={canMutate}
          onChanged={() => refreshSupplierLinks(supplierProduct.id)}
          onClose={() => setSupplierProduct(null)}
        />
      )}

      {categoriesModalOpen && (
        <CategoriesModal
          canMutate={canMutate}
          onChanged={refreshCategories}
          onClose={() => setCategoriesModalOpen(false)}
        />
      )}

      {viewingProduct && (
        <ProductDetailModal
          product={viewingProduct}
          categoryName={categoryMap[viewingProduct.category_id]}
          onClose={() => setViewingProduct(null)}
        />
      )}
    </AppLayout>
  )
}
