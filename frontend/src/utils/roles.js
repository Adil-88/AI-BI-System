// Display label for a role key - shared by every page that shows a role to
// a user (Sidebar, Users.jsx, ChatConversationsAdmin.jsx) so a rename never
// has to be kept in sync across duplicate copies. The role key itself
// (financial_analyst, sales_manager, ...) is never changed anywhere in the
// database or code - only how it reads on screen.
const ROLE_LABEL_OVERRIDES = {
  // "Finance Manager" reads better to end users than the literal
  // split_capitalize("financial_analyst") result ("Financial Analyst")
  // would - a display-only rename, the role key stays financial_analyst
  // everywhere else so this needs no data migration.
  financial_analyst: 'Finance Manager',
}

export function roleLabel(role) {
  if (!role) return ''
  if (ROLE_LABEL_OVERRIDES[role]) return ROLE_LABEL_OVERRIDES[role]
  return role
    .split('_')
    .map((word) => word[0].toUpperCase() + word.slice(1))
    .join(' ')
}
