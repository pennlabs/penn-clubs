import moment from 'moment'
import { ReactElement, useEffect, useRef, useState } from 'react'
import { toast } from 'react-toastify'
import styled from 'styled-components'

import { MD, mediaMaxWidth } from '../../constants'
import { Club, ClubEvent, EventShowing } from '../../types'
import { doApiRequest, formatResponse } from '../../utils'
import { Icon, Loading } from '../common'
import {
  ADMIN_ACCENT,
  ADMIN_BORDER,
  ADMIN_INPUT_BORDER,
  ADMIN_MUTED,
  ADMIN_NAVY,
} from './adminTheme'
import { PageHeading, PageTitle } from './ClubAdminShell'
import { useConfirm } from './ConfirmDialog'
import EventEditor, {
  duplicateEvent,
  emptyEvent,
  EVENT_TYPES,
  EventValues,
  IconButton,
  toEventValues,
} from './EventEditor'
import EventsImportCard from './EventsImportCard'

const PAGE_SIZE = 25

const Page = styled.div`
  /* leave room for the feedback button below the last event */
  padding-bottom: 48px;
`

const Bar = styled.div`
  position: sticky;
  top: var(--admin-sticky-top, 0);
  z-index: 10;
  margin: -8px 0 0;
  padding: 8px 0 12px;
  background: white;

  ${PageHeading} {
    align-items: center;
    gap: 8px;
    margin-bottom: 12px;
  }

  ${PageTitle} {
    flex: 1;
  }

  /* nothing above it to scroll past here */
  ${mediaMaxWidth(MD)} {
    margin-top: 0;
    padding-top: 0;
  }
`

const Tools = styled.div`
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;

  .input {
    flex: 1 1 180px;
    max-width: 320px;
  }
`

export const Tabs = styled.div`
  display: inline-flex;
  border: 1px solid ${ADMIN_INPUT_BORDER};
  border-radius: 6px;
  overflow: hidden;
`

export const Tab = styled.button<{ $active: boolean }>`
  height: 36px;
  padding: 0 14px;
  border: 0;
  background: ${({ $active }) => ($active ? '#e3e5fd' : 'white')};
  color: ${ADMIN_NAVY};
  font-size: 0.875rem;
  font-weight: ${({ $active }) => ($active ? 600 : 400)};
  cursor: pointer;

  & + & {
    border-left: 1px solid ${ADMIN_INPUT_BORDER};
  }

  &:hover {
    background: ${({ $active }) => ($active ? '#e3e5fd' : '#f5f5f8')};
  }

  /* bold text is wider, so its width is always reserved */
  &::after {
    content: attr(data-label);
    display: block;
    height: 0;
    overflow: hidden;
    font-weight: 600;
    visibility: hidden;
  }
`

/* only lines between the events, like the members table */
const List = styled.ul`
  border-top: 1px solid ${ADMIN_BORDER};
`

const Row = styled.li<{ $active: boolean }>`
  position: relative;
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 14px 12px;
  border-bottom: 1px solid ${ADMIN_BORDER};
  background: ${({ $active }) => ($active ? '#f0f1fe' : 'white')};

  &:hover {
    background: ${({ $active }) => ($active ? '#f0f1fe' : '#f8f8fb')};
  }

  /* sits above the stretched click area of the row */
  ${IconButton} {
    position: relative;
    z-index: 1;
  }

  /* the icons wait until the row is in use, or are lighter on touch screens */
  &:not(:hover):not(:focus-within) ${IconButton} {
    color: ${ADMIN_MUTED};

    @media (hover: hover) {
      opacity: 0;
    }
  }

  /* leave room for the name on phones: tapping the row opens the editor, which
     can also show the page and delete */
  ${mediaMaxWidth(MD)} {
    .is-extra {
      display: none;
    }
  }
`

const RowMain = styled.button`
  display: flex;
  flex: 1;
  align-items: center;
  gap: 20px;
  min-width: 0;
  padding: 0;
  border: 0;
  background: transparent;
  color: ${ADMIN_NAVY};
  font-size: 0.875rem;
  /* digits of equal width, so that dates and times line up */
  font-variant-numeric: tabular-nums;
  text-align: left;
  cursor: pointer;

  /* the whole row opens the event */
  &::after {
    content: '';
    position: absolute;
    inset: 0;
  }

  &:focus-visible {
    outline: none;
  }

  &:focus-visible::after {
    outline: 2px solid ${ADMIN_ACCENT};
    outline-offset: -2px;
  }

  .day {
    flex-shrink: 0;
    width: 40px;
    color: ${ADMIN_MUTED};
    font-size: 0.8125rem;
    line-height: 1.25;
    text-align: center;
  }

  .day b {
    display: block;
    color: ${ADMIN_NAVY};
    font-size: 1.125rem;
    font-weight: 600;
  }

  .text {
    min-width: 0;
  }

  .name,
  .detail {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .name {
    font-weight: 500;
  }

  .detail {
    margin-top: 4px;
    color: ${ADMIN_MUTED};
  }

  ${mediaMaxWidth(MD)} {
    gap: 12px;
  }
`

const Empty = styled.div`
  padding: 32px 16px;
  border: 1px solid ${ADMIN_BORDER};
  border-radius: 10px;
  text-align: center;
`

type EventDraft = {
  id: string
  values: EventValues
}

const draftsKey = (code: string) => `penn-clubs-event-drafts:${code}`

const loadDrafts = (code: string): EventDraft[] => {
  try {
    const drafts = JSON.parse(localStorage.getItem(draftsKey(code)) ?? '[]')
    return Array.isArray(drafts)
      ? drafts.filter((draft) => Array.isArray(draft?.values?.dates))
      : []
  } catch {
    return []
  }
}

type View = 'upcoming' | 'past' | 'drafts'

type Editing = {
  // changes whenever something else is opened
  key: string
  values: EventValues
  draftId?: string
  isImported?: boolean
}

type Item = {
  key: string
  name: string
  start: string | Date | null
  detail: string
  search: string
  onOpen: () => void
  actions: ReactElement<any>
}

/** The date to show in the list: the next one, or the last one if it is over. */
const getMainDate = (event: ClubEvent): EventShowing | undefined => {
  const dates = [...(event.showings ?? [])].sort((a, b) =>
    moment(a.start_time).diff(b.start_time),
  )
  return (
    dates.find((date) => moment(date.end_time).isAfter()) ??
    dates[dates.length - 1]
  )
}

const isUpcoming = (event: ClubEvent): boolean =>
  (event.showings ?? []).some((date) => moment(date.end_time).isAfter())

const startOf = (event: ClubEvent): number =>
  moment(getMainDate(event)?.start_time ?? 0).valueOf()

const getTypeLabel = (type: EventValues['type']): string | undefined =>
  EVENT_TYPES.find(({ value }) => value === type)?.label

type EventsCardProps = {
  club: Club
}

export default function EventsCard({
  club,
}: EventsCardProps): ReactElement<any> {
  const [view, setView] = useState<View>('upcoming')
  const [events, setEvents] = useState<ClubEvent[] | null>(null)
  // past events are only downloaded once someone looks at them
  const [hasPast, setHasPast] = useState<boolean>(false)
  const [drafts, setDrafts] = useState<EventDraft[]>([])
  const [search, setSearch] = useState<string>('')
  const [limit, setLimit] = useState<number>(PAGE_SIZE)
  const [showImport, setShowImport] = useState<boolean>(false)
  const [editing, setEditing] = useState<Editing | null>(null)

  const [confirmDialog, confirm] = useConfirm()

  const closeEditor = useRef<(() => Promise<boolean>) | null>(null)
  const openedFrom = useRef<HTMLElement | null>(null)
  const latestRequest = useRef<number>(0)

  const loadEvents = async (includePast: boolean): Promise<void> => {
    const requestId = ++latestRequest.current
    const since = moment().subtract(2, 'days').format('YYYY-MM-DD')
    const resp = await doApiRequest(
      `/clubs/${club.code}/events/?format=json${
        includePast ? '' : `&latest_start_time__gte=${since}`
      }`,
    )
    const json = await resp.json().catch(() => null)
    if (requestId !== latestRequest.current) {
      return
    }
    if (!resp.ok || !Array.isArray(json)) {
      toast.error('Could not load your events. Please refresh the page.')
      setEvents((previous) => previous ?? [])
      return
    }
    setEvents(json)
    setHasPast(includePast)
  }

  useEffect(() => {
    loadEvents(false)
    setDrafts(loadDrafts(club.code))
  }, [club.code])

  const changeView = (newView: View): void => {
    setView(newView)
    setLimit(PAGE_SIZE)
    if (newView === 'past' && !hasPast) {
      loadEvents(true)
    }
  }

  const updateDrafts = (newDrafts: EventDraft[]): boolean => {
    try {
      localStorage.setItem(draftsKey(club.code), JSON.stringify(newDrafts))
    } catch {
      toast.error('Your browser could not save this draft.')
      return false
    }
    setDrafts(newDrafts)
    return true
  }

  const saveDraft = (values: EventValues): boolean => {
    const id = editing?.draftId ?? `${Date.now()}`
    const isSaved = updateDrafts([
      // files can't be kept in browser storage
      { id, values: { ...values, image: null } },
      ...drafts.filter((draft) => draft.id !== id),
    ])
    if (isSaved) {
      toast.success(
        values.image
          ? 'Saved to your drafts, without the image.'
          : 'Saved to your drafts.',
      )
    }
    return isSaved
  }

  const open = async (newEditing: Editing): Promise<void> => {
    if (newEditing.key === editing?.key) {
      return
    }
    const trigger = document.activeElement as HTMLElement | null
    if (closeEditor.current && !(await closeEditor.current())) {
      return
    }
    openedFrom.current = trigger
    setEditing(newEditing)
  }

  const onClose = (): void => {
    setEditing(null)
    openedFrom.current?.focus({ preventScroll: true })
  }

  const createEvent = (values = emptyEvent()): Promise<void> =>
    open({ key: `new-${Date.now()}`, values })

  const openEvent = (event: ClubEvent): Promise<void> =>
    open({
      key: `event-${event.id}`,
      values: toEventValues(event),
      isImported: event.is_ics_event,
    })

  const deleteEvent = async ({
    id,
    name,
  }: {
    id: number
    name: string
  }): Promise<void> => {
    const isConfirmed = await confirm({
      title: `Delete "${name}"?`,
      message: "All of its dates are deleted too. This can't be undone.",
      confirmLabel: 'Delete Event',
      cancelLabel: 'Keep Event',
    })
    if (!isConfirmed) {
      return
    }
    const resp = await doApiRequest(
      `/clubs/${club.code}/events/${id}/?format=json`,
      { method: 'DELETE' },
    )
    if (!resp.ok) {
      const json = await resp.json().catch(() => null)
      toast.error(json ? formatResponse(json) : 'Could not delete this event.')
      return
    }
    toast.success('Event deleted.')
    setEvents((previous) => previous?.filter((e) => e.id !== id) ?? null)
    setEditing((current) => (current?.values.id === id ? null : current))
  }

  const toEventItem = (event: ClubEvent): Item => {
    const date = getMainDate(event)
    const count = event.showings?.length ?? 0
    return {
      key: `event-${event.id}`,
      name: event.name,
      start: date?.start_time ?? null,
      detail: [
        date && moment(date.start_time).format('ddd h:mma'),
        date?.location,
        getTypeLabel(event.type),
        count > 1 && `${count} dates`,
        event.is_ics_event && 'Imported',
      ]
        .filter(Boolean)
        .join(' · '),
      search: `${event.name} ${date?.location ?? ''}`,
      onOpen: () => openEvent(event),
      actions: (
        <>
          <IconButton
            type="button"
            className="is-extra"
            title="Edit"
            aria-label={`Edit ${event.name}`}
            onClick={() => openEvent(event)}
          >
            <Icon name="edit" alt="" />
          </IconButton>
          <IconButton
            as="a"
            className="is-extra"
            href={`/events/${event.id}/`}
            target="_blank"
            rel="noreferrer"
            title="View page"
            aria-label={`View the page of ${event.name}`}
          >
            <Icon name="eye" alt="" />
          </IconButton>
          <IconButton
            type="button"
            title="Duplicate"
            aria-label={`Duplicate ${event.name}`}
            onClick={() => createEvent(duplicateEvent(event))}
          >
            <Icon name="copy" alt="" />
          </IconButton>
          <IconButton
            type="button"
            className="is-extra"
            $danger
            title="Delete"
            aria-label={`Delete ${event.name}`}
            onClick={() => deleteEvent(event)}
          >
            <Icon name="trash" alt="" />
          </IconButton>
        </>
      ),
    }
  }

  const toDraftItem = ({ id, values }: EventDraft): Item => {
    const date = values.dates[0]
    const name = values.name || 'Untitled event'
    return {
      key: `draft-${id}`,
      name,
      start: date?.start_time ?? null,
      detail: [
        date?.start_time
          ? moment(date.start_time).format('ddd h:mma')
          : 'No date yet',
        date?.location,
        getTypeLabel(values.type),
      ]
        .filter(Boolean)
        .join(' · '),
      search: `${name} ${date?.location ?? ''}`,
      onOpen: () => open({ key: `draft-${id}`, values, draftId: id }),
      actions: (
        <IconButton
          type="button"
          $danger
          title="Delete draft"
          aria-label={`Delete draft ${name}`}
          onClick={async () => {
            const isConfirmed = await confirm({
              title: `Delete the draft "${name}"?`,
              message: 'It is only saved in this browser.',
              confirmLabel: 'Delete Draft',
              cancelLabel: 'Keep Draft',
            })
            if (isConfirmed) {
              updateDrafts(drafts.filter((draft) => draft.id !== id))
              if (editing?.draftId === id) {
                setEditing(null)
              }
            }
          }}
        >
          <Icon name="trash" alt="" />
        </IconButton>
      ),
    }
  }

  const upcoming = (events ?? [])
    .filter(isUpcoming)
    .sort((a, b) => startOf(a) - startOf(b))
  const past = (events ?? [])
    .filter((event) => !isUpcoming(event))
    .sort((a, b) => startOf(b) - startOf(a))

  const items =
    view === 'drafts'
      ? drafts.map(toDraftItem)
      : (view === 'past' ? past : upcoming).map(toEventItem)
  const query = search.trim().toLowerCase()
  const found = items.filter((item) =>
    item.search.toLowerCase().includes(query),
  )
  const isLoading =
    view !== 'drafts' && (events === null || (view === 'past' && !hasPast))

  const tabs: { name: View; label: string }[] = [
    { name: 'upcoming', label: 'Upcoming' },
    { name: 'past', label: 'Past' },
    {
      name: 'drafts',
      label: drafts.length > 0 ? `Drafts (${drafts.length})` : 'Drafts',
    },
  ]

  return (
    <Page>
      <Bar>
        <PageHeading>
          <PageTitle>Events</PageTitle>
          <button
            type="button"
            className="button"
            aria-expanded={showImport}
            onClick={() => setShowImport(!showImport)}
          >
            Import Calendar
          </button>
          <button
            type="button"
            className="button is-primary"
            onClick={() => createEvent()}
          >
            <Icon name="plus" alt="" /> Create Event
          </button>
        </PageHeading>
        <Tools>
          <Tabs>
            {tabs.map(({ name, label }) => (
              <Tab
                key={name}
                type="button"
                aria-pressed={view === name}
                data-label={label}
                $active={view === name}
                onClick={() => changeView(name)}
              >
                {label}
              </Tab>
            ))}
          </Tabs>
          <input
            className="input"
            type="text"
            aria-label="Search events"
            placeholder="Search by name or location"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value)
              setLimit(PAGE_SIZE)
            }}
          />
        </Tools>
      </Bar>
      {showImport && (
        <div
          className="mb-3"
          ref={(element) => element?.scrollIntoView({ block: 'nearest' })}
        >
          <EventsImportCard
            club={club}
            onFetchEvents={() => loadEvents(hasPast)}
          />
        </div>
      )}
      {!(club.approved || club.is_ghost) && (
        <p className="mb-3">
          Your club must be approved before the public can see its events.
        </p>
      )}
      {isLoading ? (
        <Loading />
      ) : found.length === 0 ? (
        <Empty>
          {query
            ? `Nothing matches "${search.trim()}".`
            : view === 'drafts'
              ? 'No drafts. New events you leave unfinished are kept here, in this browser only.'
              : view === 'past'
                ? 'No past events.'
                : 'No upcoming events. Create one to get started.'}
        </Empty>
      ) : (
        <List>
          {found.slice(0, limit).map((item) => (
            <Row key={item.key} $active={editing?.key === item.key}>
              <RowMain type="button" onClick={item.onOpen}>
                <span className="day">
                  {item.start ? (
                    <>
                      {moment(item.start).format('MMM')}
                      <b>{moment(item.start).format('D')}</b>
                    </>
                  ) : (
                    <Icon name="calendar" alt="" />
                  )}
                </span>
                <span className="text">
                  <div className="name">{item.name}</div>
                  <div className="detail">{item.detail}</div>
                </span>
              </RowMain>
              {item.actions}
            </Row>
          ))}
        </List>
      )}
      {!isLoading && found.length > limit && (
        <button
          type="button"
          className="button mt-3"
          onClick={() => setLimit(limit + PAGE_SIZE)}
        >
          Show {Math.min(PAGE_SIZE, found.length - limit)} more
        </button>
      )}
      {view === 'drafts' && found.length > 0 && (
        <p className="mt-3">Drafts are only saved in this browser.</p>
      )}
      {confirmDialog}
      {editing && (
        <EventEditor
          key={editing.key}
          club={club}
          initialValues={editing.values}
          isImported={editing.isImported}
          closeRef={closeEditor}
          onClose={onClose}
          onSaveDraft={saveDraft}
          onDelete={deleteEvent}
          onSaved={() => {
            if (editing.draftId) {
              updateDrafts(drafts.filter(({ id }) => id !== editing.draftId))
            }
            loadEvents(hasPast)
          }}
        />
      )}
    </Page>
  )
}
