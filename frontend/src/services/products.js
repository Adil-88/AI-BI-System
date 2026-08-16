import api from '../api/client'

export const listProducts = (params) => api.get('/products', { params }).then((res) => res.data)

export const getProduct = (id) => api.get(`/products/${id}`).then((res) => res.data)

export const createProduct = (payload) => api.post('/products', payload).then((res) => res.data)

export const updateProduct = (id, payload) =>
  api.put(`/products/${id}`, payload).then((res) => res.data)

export const deleteProduct = (id) => api.delete(`/products/${id}`).then((res) => res.data)
