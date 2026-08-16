import api from '../api/client'

export const listSales = (params) => api.get('/sales', { params }).then((res) => res.data)

export const getSale = (id) => api.get(`/sales/${id}`).then((res) => res.data)

export const createSale = (payload) => api.post('/sales', payload).then((res) => res.data)

export const markSalePaid = (id, payload) => api.put(`/sales/${id}/mark-paid`, payload).then((res) => res.data)

export const createSaleReturn = (saleId, payload) =>
  api.post(`/sales/${saleId}/returns`, payload).then((res) => res.data)

export const listSaleReturns = (saleId) => api.get(`/sales/${saleId}/returns`).then((res) => res.data)

export const listAllReturns = (params) => api.get('/sales/returns', { params }).then((res) => res.data)
