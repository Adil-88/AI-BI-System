import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { useAuth } from './AuthContext'
import { listProducts } from '../services/products'
import { onDataChanged } from '../utils/dataChangeBus'

const ProductsContext = createContext(null)

function extractErrorMessage(err, fallback) {
  return err.response?.data?.error || fallback
}

export function ProductsProvider({ children }) {
  const { isAuthenticated } = useAuth()
  const [products, setProducts] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  // Guards against a slow, superseded request overwriting a newer one -
  // also what lets refetch() below be called both automatically (on login)
  // and imperatively (e.g. after receiving a purchase order, or after a
  // product create/edit/delete on the Products page) through the same code
  // path instead of two divergent copies.
  const requestId = useRef(0)

  const refetch = useCallback(async () => {
    const id = ++requestId.current
    if (!isAuthenticated) {
      setProducts([])
      setError('')
      setLoading(false)
      return
    }
    setLoading(true)
    setError('')
    try {
      const data = await listProducts()
      if (id !== requestId.current) return
      setProducts(data)
    } catch (err) {
      if (id !== requestId.current) return
      // Surfaced rather than silently swallowed: a consumer (Dashboard's
      // low-stock tile, Products.jsx) can now show "couldn't load" instead
      // of a misleadingly-healthy 0 on a real backend failure. The
      // previously-loaded product list is left in place rather than reset
      // to [], so a transient refetch failure doesn't erase data that was
      // showing correctly a moment ago.
      setError(extractErrorMessage(err, 'Failed to load products.'))
    } finally {
      if (id === requestId.current) setLoading(false)
    }
  }, [isAuthenticated])

  useEffect(() => {
    refetch()
  }, [refetch])

  // This context is the app-wide shared product list (Dashboard's
  // low-stock tile reads from it) - refetch it too when the AI creates/
  // edits/deletes a product, same as Products.jsx's own page-local refetch,
  // so Dashboard doesn't keep showing stale data after an AI-driven change.
  useEffect(() => onDataChanged('product', refetch), [refetch])

  return (
    <ProductsContext.Provider value={{ products, loading, error, refetch }}>
      {children}
    </ProductsContext.Provider>
  )
}

export function useProducts() {
  const ctx = useContext(ProductsContext)
  if (!ctx) {
    throw new Error('useProducts must be used within a ProductsProvider')
  }
  return ctx
}
