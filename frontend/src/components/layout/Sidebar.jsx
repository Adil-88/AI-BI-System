import { Link, NavLink } from 'react-router-dom'
import {
  LayoutDashboard,
  ShoppingCart,
  Package,
  Wrench,
  Users,
  Truck,
  Receipt,
  BarChart3,
  PackagePlus,
  History,
  UserCog,
  Sparkles,
  MessagesSquare,
} from 'lucide-react'
import { useAuth } from '../../context/AuthContext'
import { roleLabel } from '../../utils/roles'

// `roles` mirrors the backend's per-route roles_required() allow-list -
// undefined/omitted means every authenticated role can see the item. Items
// restricted to a subset are hidden outright (not just disabled) for roles
// that would otherwise hit a 403 clicking through.
const NAV_ITEMS = [
  { label: 'Dashboard', to: '/dashboard', icon: LayoutDashboard },
  { label: 'AI Assistant', to: '/assistant', icon: Sparkles },
  { label: 'Sales', to: '/sales', icon: ShoppingCart },
  { label: 'Products', to: '/products', icon: Package },
  { label: 'Services', to: '/services', icon: Wrench },
  { label: 'Customers', to: '/customers', icon: Users },
  { label: 'Suppliers', to: '/suppliers', icon: Truck },
  {
    label: 'Purchase Orders',
    to: '/purchase-orders',
    icon: PackagePlus,
    roles: ['business_owner', 'inventory_manager', 'financial_analyst'],
  },
  // Raw expense data (itemized rows) is restricted to business_owner/
  // financial_analyst on the backend (routes/expenses.py VIEW_ROLES) -
  // matches that here. Reports.jsx's own aggregate expense figures are
  // served by a separate, unrestricted endpoint (see routes/reports.py),
  // so the Reports nav item below correctly stays open to everyone.
  {
    label: 'Expenses',
    to: '/expenses',
    icon: Receipt,
    roles: ['business_owner', 'financial_analyst'],
  },
  { label: 'Reports', to: '/reports', icon: BarChart3 },
  { label: 'Activity Log', to: '/activity-log', icon: History, roles: ['business_owner'] },
  { label: 'Users', to: '/users', icon: UserCog, roles: ['business_owner'] },
  {
    label: 'AI Conversations',
    to: '/admin/conversations',
    icon: MessagesSquare,
    roles: ['business_owner'],
  },
]

const itemClasses = (active) =>
  `group flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors ${
    active
      ? 'bg-accent-500/15 text-white ring-1 ring-inset ring-accent-500/40'
      : 'text-brand-200 hover:bg-white/5 hover:text-white'
  }`

const iconClasses = (active) =>
  active ? 'text-accent-400' : 'text-brand-300 group-hover:text-brand-100'

function NavItem({ label, to, icon: Icon }) {
  return (
    <NavLink to={to} className={({ isActive }) => itemClasses(isActive)}>
      {({ isActive }) => (
        <>
          <Icon size={18} strokeWidth={2} className={iconClasses(isActive)} />
          {label}
        </>
      )}
    </NavLink>
  )
}

function initials(name) {
  if (!name) return '?'
  const parts = name.trim().split(/\s+/)
  return parts
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase())
    .join('')
}

export default function Sidebar() {
  const { user } = useAuth()
  const navItems = NAV_ITEMS.filter((item) => !item.roles || item.roles.includes(user?.role))

  return (
    <aside className="flex h-screen w-64 shrink-0 flex-col bg-brand-950">
      {/* Brand */}
      <Link
        to="/dashboard"
        className="flex items-center gap-2.5 border-b border-white/10 px-5 py-5 transition-colors hover:bg-white/5"
      >
        <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-accent-500/15 ring-1 ring-inset ring-accent-500/40">
          <BarChart3 size={18} className="text-accent-400" strokeWidth={2.25} />
        </div>
        <div className="leading-tight">
          <p className="text-sm font-semibold text-white">Pulse</p>
          <p className="text-xs text-brand-300">Office Supply SME</p>
        </div>
      </Link>

      {/* Navigation */}
      <nav className="scrollbar-dark flex-1 space-y-1 overflow-y-auto px-3 py-4">
        {navItems.map((item) => (
          <NavItem key={item.label} {...item} />
        ))}
      </nav>

      {/* Footer / user display - Settings and Log out live in the header's user menu */}
      <div className="border-t border-white/10 px-3 py-4">
        <div className="flex items-center gap-3 rounded-lg px-3 py-2">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-brand-700 text-xs font-semibold text-brand-100">
            {initials(user?.name)}
          </div>
          <div className="min-w-0 leading-tight">
            <p className="truncate text-sm font-medium text-white">{user?.name || 'Guest'}</p>
            <p className="truncate text-xs text-brand-300">{roleLabel(user?.role)}</p>
          </div>
        </div>
      </div>
    </aside>
  )
}
