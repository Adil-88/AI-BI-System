import api from '../api/client'

export const listPurchaseOrders = (params) =>
  api.get('/purchase-orders', { params }).then((res) => res.data)

export const getPurchaseOrder = (id) => api.get(`/purchase-orders/${id}`).then((res) => res.data)

export const createPurchaseOrder = (payload) =>
  api.post('/purchase-orders', payload).then((res) => res.data)

export const receivePurchaseOrder = (id, payload) =>
  api.put(`/purchase-orders/${id}/receive`, payload).then((res) => res.data)

export const cancelPurchaseOrder = (id) =>
  api.put(`/purchase-orders/${id}/cancel`, {}).then((res) => res.data)

export const markPurchaseOrderPaid = (id, payload) =>
  api.put(`/purchase-orders/${id}/mark-paid`, payload).then((res) => res.data)
