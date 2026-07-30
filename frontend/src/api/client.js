import axios from 'axios'

const api = axios.create({
  baseURL: import.meta.env.VITE_API_URL || 'http://localhost:5000/api',
})

export const checkHealth = () => api.get('/health/')

export const sendChatMessage = (message) => api.post('/chatbot/message', { message })

export default api
