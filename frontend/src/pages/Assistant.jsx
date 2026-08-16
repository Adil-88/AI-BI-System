import AppLayout from '../components/layout/AppLayout'
import ChatPanel from '../components/chat/ChatPanel'

export default function Assistant() {
  return (
    <AppLayout title="AI Assistant" subtitle="Ask about your stock, sales, purchase orders, and expenses">
      <ChatPanel className="h-[calc(100vh-8rem)]" />
    </AppLayout>
  )
}
