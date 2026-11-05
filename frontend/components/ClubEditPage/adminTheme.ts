import { css } from 'styled-components'

export const ADMIN_NAVY = '#1f2049'
export const ADMIN_CANVAS = '#f3f3f3'
export const ADMIN_LINE = '#dbdbdb'
export const ADMIN_MUTED = '#757575'
export const ADMIN_ACCENT = '#4954f4'
export const ADMIN_GREEN = '#3eaa6d'
export const ADMIN_RADIUS = '6px'
export const ADMIN_CANVAS_GAP = '12px'
export const ADMIN_CANVAS_PAD = '24px'
export const ADMIN_CARD_PAD = '16px'
export const ADMIN_PAD_FIELD = '1.5rem'
export const ADMIN_PAD_SECTION = '32px'
export const ADMIN_FONT = '0.875rem'
export const ADMIN_GRADIENT =
  'linear-gradient(208deg, #50a2c8 6%, #48598b 79%)'

export const adminScrollbar = css`
  scrollbar-width: thin;
  scrollbar-color: #c4c4c4 #f3f3f3;

  &::-webkit-scrollbar {
    width: 8px;
    height: 8px;
  }

  &::-webkit-scrollbar-track {
    background: #f3f3f3;
    border-radius: 8px;
  }

  &::-webkit-scrollbar-thumb {
    background: #c4c4c4;
    border-radius: 8px;
  }

  &::-webkit-scrollbar-thumb:hover {
    background: #a8a8a8;
  }

  &::-webkit-scrollbar-corner {
    background: #f3f3f3;
  }
`
