import styled, { createGlobalStyle } from 'styled-components'

import { MD, mediaMaxWidth } from '../../constants'
import {
  ADMIN_BORDER,
  ADMIN_FONT,
  ADMIN_MUTED,
  ADMIN_NAVY,
  THIN_SCROLLBAR,
} from './adminTheme'
import { fadeInFromRight, IconButton } from './EventEditor'

/** A card that opens next to a list, for something that is about the list. */
export const SideCard = styled.aside`
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  background: white;
  border: 1px solid ${ADMIN_BORDER};
  border-radius: 10px;
  color: ${ADMIN_NAVY};
  font-size: ${ADMIN_FONT};
  animation: ${fadeInFromRight} 0.2s ease-out;

  &:focus {
    outline: none;
  }

  @media (prefers-reduced-motion: reduce) {
    animation: none;
  }

  /* fill the screen on phones */
  ${mediaMaxWidth(MD)} {
    position: fixed;
    inset: 0;
    z-index: 1001;
    width: 100%;
    margin: 0;
    border: 0;
    border-radius: 0;
  }
`

export const SideCardHeader = styled.div`
  display: flex;
  align-items: flex-start;
  gap: 4px;
  flex-shrink: 0;
  padding: 14px 20px 6px;

  /* line up the icons, not their hover shapes, with the fields below */
  > ${IconButton}:first-child {
    margin-left: -10px;
  }

  > ${IconButton}:last-child {
    margin-right: -10px;
  }

  > div {
    flex: 1;
    min-width: 0;
  }

  h2 {
    margin: 0;
    font-size: 1.125rem;
    font-weight: 600;
    line-height: 36px;
  }

  p {
    color: ${ADMIN_MUTED};
    font-variant-numeric: tabular-nums;
  }
`

export const SideCardBody = styled.div`
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
  ${THIN_SCROLLBAR}
  padding: 8px 20px 24px;
`

export const SideCardFooter = styled.div`
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  flex-shrink: 0;
  padding: 12px 20px;
  border-top: 1px solid ${ADMIN_BORDER};
`

export const HideFeedback = createGlobalStyle`
  /* the feedback button would cover the bottom of the card */
  a[title='Feedback'] {
    display: none !important;
  }
`
