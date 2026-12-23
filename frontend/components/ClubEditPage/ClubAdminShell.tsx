import { ReactElement, ReactNode } from 'react'
import Select from 'react-select'
import styled from 'styled-components'

import { MD, mediaMaxWidth, NAV_HEIGHT } from '../../constants/measurements'
import { Icon } from '../common'
import { ADMIN_CANVAS, ADMIN_NAVY } from './adminTheme'

export type AdminNavItem = {
  name: string
  label: string
  icon: string
}

const Body = styled.div`
  display: flex;
  align-items: flex-start;
  gap: 24px;
  padding: 1rem 0;

  ${mediaMaxWidth(MD)} {
    clear: both;
    display: block;
  }
`

const Sidebar = styled.nav`
  width: 208px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
  position: sticky;
  top: calc(${NAV_HEIGHT} + 1rem);

  ${mediaMaxWidth(MD)} {
    display: none;
  }
`

const NavButton = styled.button<{ $active?: boolean }>`
  appearance: none;
  border: 0;
  background: ${({ $active }) => ($active ? ADMIN_CANVAS : 'transparent')};
  color: ${ADMIN_NAVY};
  border-radius: 6px;
  text-align: left;
  font-size: 14px;
  padding: 8px 10px;
  display: flex;
  align-items: center;
  gap: 10px;
  cursor: pointer;
  width: 100%;

  &:hover {
    background: ${ADMIN_CANVAS};
  }
`

const ExtraLabel = styled.div`
  margin: 14px 10px 4px;
  font-size: 11px;
  color: #42424f;
  text-transform: uppercase;
  letter-spacing: 0.04em;
`

const Main = styled.div`
  flex: 1;
  min-width: 0;
`

const MobileNav = styled.div`
  display: none;
  padding: 0 0 16px;
  position: relative;
  z-index: 6;

  ${mediaMaxWidth(MD)} {
    display: block;
  }
`

type Props = {
  items: AdminNavItem[]
  extraItems?: AdminNavItem[]
  active: string
  onNavigate: (name: string) => void
  children: ReactNode
}

/**
 * Lays out the club admin pages with a sidebar for switching between them.
 * On small screens, the sidebar is replaced by a dropdown.
 */
export default function ClubAdminShell({
  items,
  extraItems = [],
  active,
  onNavigate,
  children,
}: Props): ReactElement<any> {
  const options = [...items, ...extraItems].map((item) => ({
    value: item.name,
    label: item.label,
  }))

  const renderItem = (item: AdminNavItem) => (
    <NavButton
      key={item.name}
      type="button"
      $active={item.name === active}
      aria-current={item.name === active ? 'page' : undefined}
      onClick={() => onNavigate(item.name)}
    >
      <Icon name={item.icon} alt="" size="1.15rem" />
      {item.label}
    </NavButton>
  )

  return (
    <Body>
      <Sidebar aria-label="Club admin">
        {items.map(renderItem)}
        {extraItems.length > 0 && (
          <>
            <ExtraLabel>More</ExtraLabel>
            {extraItems.map(renderItem)}
          </>
        )}
      </Sidebar>
      <Main>
        <MobileNav>
          <Select
            aria-label="Club admin section"
            isSearchable={false}
            options={options}
            value={options.find((item) => item.value === active) ?? null}
            onChange={(option) => {
              if (option) {
                onNavigate(option.value)
              }
            }}
          />
        </MobileNav>
        {children}
      </Main>
    </Body>
  )
}
