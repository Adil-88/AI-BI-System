import { BrowserRouter, Navigate, Outlet, Route, Routes } from 'react-router-dom'
import { AuthProvider, useAuth } from './context/AuthContext'
import { ProductsProvider } from './context/ProductsContext'
import { BusinessSettingsProvider } from './context/BusinessSettingsContext'
import { ChatProvider } from './context/ChatContext'
import FloatingChatWidget from './components/chat/FloatingChatWidget'
import RequireAuth from './components/auth/RequireAuth'
import Landing from './pages/Landing'
import Login from './pages/Login'
import Dashboard from './pages/Dashboard'
import Sales from './pages/Sales'
import Products from './pages/Products'
import Services from './pages/Services'
import Customers from './pages/Customers'
import Suppliers from './pages/Suppliers'
import PurchaseOrders from './pages/PurchaseOrders'
import Expenses from './pages/Expenses'
import Reports from './pages/Reports'
import ActivityLog from './pages/ActivityLog'
import Settings from './pages/Settings'
import Users from './pages/Users'
import Assistant from './pages/Assistant'
import ChatConversationsAdmin from './pages/ChatConversationsAdmin'

function RootRedirect() {
  const { isAuthenticated } = useAuth()
  return <Navigate to={isAuthenticated ? '/dashboard' : '/login'} replace />
}

// The public landing page at "/" - shown to logged-out visitors. An
// already-authenticated user hitting "/" is sent straight to their
// dashboard instead, the same way RootRedirect already treats unknown
// paths, so the landing page never gets in the way of a signed-in user.
function RootRoute() {
  const { isAuthenticated } = useAuth()
  if (isAuthenticated) {
    return <Navigate to="/dashboard" replace />
  }
  return <Landing />
}

// Genuine access control for routes restricted to a subset of roles -
// nests inside RequireAuth (so isAuthenticated is already guaranteed) and
// redirects to /dashboard for a logged-in user whose role isn't in the
// allow-list, the same way RequireAuth redirects an unauthenticated visitor
// to /login. This is what actually stops sales_manager/inventory_manager
// from reaching /expenses by typing the URL directly - hiding the sidebar
// link alone never did that, it only hid the entry point.
function RequireRole({ roles }) {
  const { user } = useAuth()
  if (!roles.includes(user?.role)) {
    return <Navigate to="/dashboard" replace />
  }
  return <Outlet />
}

function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />

      <Route element={<RequireAuth />}>
        <Route path="/dashboard" element={<Dashboard />} />
        <Route path="/sales" element={<Sales />} />
        <Route path="/products" element={<Products />} />
        <Route path="/services" element={<Services />} />
        <Route path="/customers" element={<Customers />} />
        <Route path="/suppliers" element={<Suppliers />} />
        <Route path="/purchase-orders" element={<PurchaseOrders />} />

        <Route element={<RequireRole roles={['business_owner', 'financial_analyst']} />}>
          <Route path="/expenses" element={<Expenses />} />
        </Route>

        <Route path="/reports" element={<Reports />} />
        <Route path="/activity-log" element={<ActivityLog />} />
        <Route path="/settings" element={<Settings />} />
        <Route path="/users" element={<Users />} />
        <Route path="/assistant" element={<Assistant />} />

        <Route element={<RequireRole roles={['business_owner']} />}>
          <Route path="/admin/conversations" element={<ChatConversationsAdmin />} />
        </Route>
      </Route>

      <Route path="/" element={<RootRoute />} />
      <Route path="*" element={<RootRedirect />} />
    </Routes>
  )
}

// Sibling of <AppRoutes/>, inside the same <BrowserRouter/> - needs router
// context (useLocation/useNavigate) but must not remount on navigation the
// way an element rendered *by* a route would, so its own open/closed state
// survives moving between pages exactly like the ChatContext conversation
// it displays does.
function AppShell() {
  return (
    <>
      <AppRoutes />
      <FloatingChatWidget />
    </>
  )
}

function App() {
  return (
    <AuthProvider>
      <ProductsProvider>
        <BusinessSettingsProvider>
          <ChatProvider>
            <BrowserRouter>
              <AppShell />
            </BrowserRouter>
          </ChatProvider>
        </BusinessSettingsProvider>
      </ProductsProvider>
    </AuthProvider>
  )
}

export default App
