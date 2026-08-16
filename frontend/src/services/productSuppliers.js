import api from '../api/client'

export const listProductSuppliers = (productId) =>
  api.get(`/products/${productId}/suppliers`).then((res) => res.data)

export const linkSupplier = (productId, payload) =>
  api.post(`/products/${productId}/suppliers`, payload).then((res) => res.data)

export const updateSupplierCost = (linkId, payload) =>
  api.put(`/product-suppliers/${linkId}`, payload).then((res) => res.data)

export const unlinkSupplier = (linkId) =>
  api.delete(`/product-suppliers/${linkId}`).then((res) => res.data)

export const listSupplierProducts = (supplierId) =>
  api.get(`/suppliers/${supplierId}/products`).then((res) => res.data)
