import api from '../api/client'

export const listPriceTiers = (productId) =>
  api.get(`/products/${productId}/price-tiers`).then((res) => res.data)

export const createPriceTier = (productId, payload) =>
  api.post(`/products/${productId}/price-tiers`, payload).then((res) => res.data)

export const updatePriceTier = (tierId, payload) =>
  api.put(`/price-tiers/${tierId}`, payload).then((res) => res.data)

export const deletePriceTier = (tierId) =>
  api.delete(`/price-tiers/${tierId}`).then((res) => res.data)
