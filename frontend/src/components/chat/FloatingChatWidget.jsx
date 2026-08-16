import { useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { Maximize2, Sparkles, X } from 'lucide-react'
import ChatPanel from './ChatPanel'
import { useAuth } from '../../context/AuthContext'

// Rendered once, above the router's <Routes> (see App.jsx), so it's visible
// on every authenticated page and its own open/closed state survives page
// navigation the same way the underlying ChatContext conversation does -
// it's the same component instance the whole time, not remounted per page.
export default function FloatingChatWidget() {
  const { isAuthenticated } = useAuth()
  const location = useLocation()
  const navigate = useNavigate()
  const [open, setOpen] = useState(false)

  // Hidden while logged out (nothing to show), and on the full /assistant
  // page itself - a floating popup on top of the identical full-page chat
  // would just be a redundant second copy of the same view.
  if (!isAuthenticated || location.pathname === '/assistant') {
    return null
  }

  function handleExpand() {
    setOpen(false)
    navigate('/assistant')
  }

  return (
    <div className="fixed right-6 bottom-6 z-50 flex flex-col items-end">
      {open && (
        <ChatPanel
          compact
          className="mb-4 h-[32rem] w-96"
          headerActions={
            <>
              <button
                type="button"
                onClick={handleExpand}
                title="Expand to full page"
                aria-label="Expand to full page"
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-slate-300 bg-white text-slate-600 transition-colors hover:bg-slate-100"
              >
                <Maximize2 size={14} />
              </button>
              <button
                type="button"
                onClick={() => setOpen(false)}
                title="Close"
                aria-label="Close chat"
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-slate-300 bg-white text-slate-600 transition-colors hover:bg-slate-100"
              >
                <X size={14} />
              </button>
            </>
          }
        />
      )}
      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        aria-label={open ? 'Close chat assistant' : 'Open chat assistant'}
        className="flex h-14 w-14 shrink-0 items-center justify-center rounded-full bg-accent-600 text-white shadow-lg transition-transform hover:scale-105 hover:bg-accent-700"
      >
        {open ? <X size={22} /> : <Sparkles size={22} />}
      </button>
    </div>
  )
}
