import { CSSProperties } from 'react'

import { ADMIN_BORDER } from './adminTheme'

export const EDIT_SECTION_ATTR = 'data-edit-section'

export const editSectionCardStyle: CSSProperties = {
  marginBottom: 16,
  boxShadow: 'none',
  border: `1px solid ${ADMIN_BORDER}`,
  borderRadius: 10,
  scrollMarginTop: '7.5rem',
}

export const editSectionHeaderStyle: CSSProperties = {
  boxShadow: 'none',
  borderBottom: 'none',
}

export function toSectionId(title: string): string {
  return title
    .toLowerCase()
    .replace(/\([^)]*\)/g, '')
    .trim()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/(^-|-$)/g, '')
}
