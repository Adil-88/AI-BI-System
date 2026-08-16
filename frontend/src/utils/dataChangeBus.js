// Tiny pub/sub so a list page (Customers.jsx, Suppliers.jsx, the
// categories panel in Products.jsx, ...) can refresh itself the moment the
// AI assistant writes to its resource, even though it was mounted before
// that write happened and has no other way to know its local state just
// went stale. ChatContext calls notifyDataChanged() once per resource named
// in a chat turn's "changed_resources" (see backend/app/routes/chatbot.py);
// any mounted page for that resource calls onDataChanged() to react to it.
//
// A plain `window` CustomEvent rather than React context/state - this needs
// to reach components that may not be nested under a shared provider
// (ChatContext lives above the router, list pages live under it, and any
// future subscriber shouldn't have to thread through a new context just for
// this), and there's no state to read back, only a one-shot "something
// changed" signal.
const EVENT_NAME = 'pulse:data-changed'

export function notifyDataChanged(resource) {
  window.dispatchEvent(new CustomEvent(EVENT_NAME, { detail: { resource } }))
}

// Calls `handler` (typically a page's own loadAll/reload function) whenever
// `resource` changes. Returns an unsubscribe function - call it from a
// useEffect cleanup so a page that's since navigated away doesn't keep
// refetching in the background.
export function onDataChanged(resource, handler) {
  function listener(event) {
    if (event.detail?.resource === resource) handler()
  }
  window.addEventListener(EVENT_NAME, listener)
  return () => window.removeEventListener(EVENT_NAME, listener)
}
