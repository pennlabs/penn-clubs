import moment from 'moment-timezone'
import { useRouter } from 'next/router'
import { ReactElement, useEffect, useState } from 'react'
import { toast } from 'react-toastify'
import styled from 'styled-components'

import { Icon, Loading } from '~/components/common'
import { MD, mediaMaxWidth } from '~/constants'
import { Club } from '~/types'
import { doApiRequest } from '~/utils'

import {
  AdminDanger,
  AdminGhost,
  AdminGhostLink,
  AdminPrimary,
} from '../adminControls'
import { ADMIN_BORDER, ADMIN_NAVY } from '../adminTheme'
import { useConfirm } from '../ConfirmDialog'
import { IconButton } from '../EventEditor'
import ResponsesTab from './ResponsesTab'
import SettingsTab from './SettingsTab'
import {
  applicationState,
  Muted,
  Pill,
  SegmentedControl,
  WorkspaceApplication,
} from './shared'

const TABS = [
  { name: 'responses', label: 'Responses' },
  { name: 'settings', label: 'Settings' },
] as const

type Tab = (typeof TABS)[number]['name']

const Layout = styled.div<{ $listOpen?: boolean }>`
  display: grid;
  grid-template-columns: ${({ $listOpen }) =>
    $listOpen ? 'minmax(160px, 1fr) minmax(0, 4fr)' : 'minmax(0, 1fr)'};
  gap: 16px;
  align-items: stretch;
  flex: 1;
  min-height: 0;
  height: 100%;

  ${mediaMaxWidth(MD)} {
    /* everything is in one column, which scrolls as a whole */
    grid-template-columns: minmax(0, 1fr);
    grid-auto-rows: max-content;
    align-content: start;
    overflow: auto;
    /* leave room for the feedback button */
    padding-bottom: 72px;
  }
`

const Pane = styled.div`
  background: #fff;
  border: 1px solid ${ADMIN_BORDER};
  border-radius: 10px;
  display: flex;
  flex-direction: column;
  min-height: 0;
  min-width: 0;
  overflow: hidden;
  padding: 16px;

  ${mediaMaxWidth(MD)} {
    overflow: visible;
  }
`

const SideHead = styled.div`
  display: flex;
  align-items: center;
  gap: 8px;

  ${AdminPrimary} {
    flex: 1;
    min-width: 0;
    padding: 0 8px;
    white-space: nowrap;
  }

  ${IconButton} {
    margin-left: auto;
  }
`

const Sidebar = styled.nav`
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;

  ul {
    margin: 12px 0 0;
    overflow: auto;
  }

  li button {
    width: 100%;
    text-align: left;
    border: none;
    background: none;
    border-radius: 6px;
    padding: 10px 12px;
    cursor: pointer;
    color: ${ADMIN_NAVY};
  }

  li button:hover {
    background: #f7f8fb;
  }

  li button.is-selected {
    background: #f0f1fe;
  }

  .name {
    display: block;
    font-weight: 600;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
`

const Header = styled.div`
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  flex-shrink: 0;
  gap: 8px;
`

const ActionRow = styled.div`
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
`

const TabBar = styled.div`
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-start;
  flex-shrink: 0;
  gap: 8px;
  margin: 12px 0;
`

const ScrollBody = styled.div`
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
  overflow: auto;

  ${mediaMaxWidth(MD)} {
    overflow: visible;
  }
`

const applicationLink = (club: Club, application: WorkspaceApplication) =>
  `${window.location.origin}/club/${club.code}/application/${application.id}`

/**
 * One place to share an application, review its responses and change its
 * settings, laid out like Google Forms.
 */
export default function ApplicationWorkspace({
  club,
  listOpen = true,
  onCloseList,
}: {
  club: Club
  listOpen?: boolean
  onCloseList?: () => void
}): ReactElement {
  const [applications, setApplications] = useState<
    WorkspaceApplication[] | null
  >(null)
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const router = useRouter()
  const [tab, setTab] = useState<Tab>('responses')
  const [showResults, setShowResults] = useState(false)
  const [copied, setCopied] = useState(false)
  const [confirmDialog, confirm] = useConfirm()
  const baseUrl = `/clubs/${club.code}/applications/`

  // newest first, keeping the selection unless told what to select
  const load = async (select?: number): Promise<WorkspaceApplication[]> => {
    const resp = await doApiRequest(`${baseUrl}?format=json`)
    const payload = await resp.json()
    const loaded: WorkspaceApplication[] = Array.isArray(payload) ? payload : []
    loaded.sort((a, b) =>
      b.application_start_time.localeCompare(a.application_start_time),
    )
    setApplications(loaded)
    setSelectedId(
      (current) =>
        select ??
        (loaded.some(({ id }) => id === current) ? current : loaded[0]?.id) ??
        null,
    )
    return loaded
  }

  useEffect(() => {
    load()
  }, [club.code])

  // other pages can link to a tab, such as ?view=responses
  useEffect(() => {
    const linked = TABS.find(({ name }) => name === router.query.view)
    if (linked) {
      setTab(linked.name)
    }
  }, [router.query.view])

  useEffect(() => {
    if (!copied) {
      return
    }
    const timer = window.setTimeout(() => setCopied(false), 2000)
    return () => window.clearTimeout(timer)
  }, [copied])

  const create = async () => {
    const now = moment()
    const resp = await doApiRequest(`${baseUrl}?format=json`, {
      method: 'POST',
      body: {
        name: 'Untitled application',
        // opens in a week, leaving time to write questions and committees,
        // which lock once the application opens
        application_start_time: now.clone().add(7, 'days').toISOString(),
        application_end_time: now.clone().add(21, 'days').toISOString(),
        result_release_time: now.clone().add(28, 'days').toISOString(),
      },
    })
    if (!resp.ok) {
      toast.error('Could not create an application. Please try again.')
      return
    }
    const created = await resp.json()
    await load(created.id)
    setTab('settings')
  }

  const duplicate = async (application: WorkspaceApplication) => {
    const resp = await doApiRequest(
      `${baseUrl}${application.id}/duplicate/?format=json`,
      { method: 'POST' },
    )
    if (!resp.ok) {
      toast.error('Could not duplicate this application.')
      return
    }
    // the copy is the newest application, so it has the highest id
    const all = await load()
    setSelectedId(Math.max(...all.map(({ id }) => id)))
    setTab('settings')
    toast.success('Copied. Set the new dates, then save.')
  }

  const remove = async (application: WorkspaceApplication) => {
    const confirmed = await confirm({
      title: `Delete "${application.name}"?`,
      message:
        "Its questions and every answer to them are deleted too. This can't be undone.",
      confirmLabel: 'Delete Application',
      cancelLabel: 'Keep Application',
    })
    if (!confirmed) {
      return
    }
    const resp = await doApiRequest(
      `${baseUrl}${application.id}/?format=json`,
      {
        method: 'DELETE',
      },
    )
    if (!resp.ok) {
      toast.error('Could not delete this application.')
      return
    }
    toast.success('Application deleted.')
    await load()
    setTab('responses')
  }

  if (applications === null) {
    return <Loading />
  }

  const selected = applications.find(({ id }) => id === selectedId)

  const sidebar = listOpen ? (
    <Pane>
      <Sidebar>
        <SideHead>
          {!club.is_wharton && (
            <AdminPrimary type="button" onClick={create}>
              <Icon name="plus" alt="" /> New application
            </AdminPrimary>
          )}
          {onCloseList && (
            <IconButton
              type="button"
              aria-label="Close applications list"
              title="Close applications list"
              onClick={onCloseList}
            >
              <Icon name="x" alt="" />
            </IconButton>
          )}
        </SideHead>
        <ul>
          {applications.map((application) => (
            <li key={application.id}>
              <button
                className={application.id === selectedId ? 'is-selected' : ''}
                onClick={() => {
                  setSelectedId(application.id)
                  setShowResults(false)
                }}
              >
                <span className="name">{application.name}</span>
                <Muted>
                  {[application.cycle, applicationState(application).label]
                    .filter(Boolean)
                    .join(' · ')}
                </Muted>
              </button>
            </li>
          ))}
        </ul>
      </Sidebar>
    </Pane>
  ) : null

  if (selected == null) {
    return (
      <Layout $listOpen={listOpen}>
        {sidebar}
        <Pane style={{ justifyContent: 'center', textAlign: 'center' }}>
          <h3 className="title is-5" style={{ color: ADMIN_NAVY }}>
            Create your first application
          </h3>
          <p className="mb-4">
            Set the dates here and write the questions under Application
            Questions, then share the link with students and review their
            responses in one place.
          </p>
          {!club.is_wharton && (
            <AdminPrimary type="button" onClick={create}>
              <Icon name="plus" alt="" /> New application
            </AdminPrimary>
          )}
        </Pane>
      </Layout>
    )
  }

  const state = applicationState(selected)

  const mainTabs = (
    <SegmentedControl>
      {TABS.map(({ name, label }) => (
        <button
          key={name}
          className={tab === name ? 'is-active' : ''}
          aria-pressed={tab === name}
          data-label={label}
          onClick={() => setTab(name)}
        >
          {label}
        </button>
      ))}
    </SegmentedControl>
  )

  return (
    <Layout $listOpen={listOpen}>
      {sidebar}

      <Pane>
        <Header>
          <div>
            <h2
              className="title is-4 mb-1"
              style={{ color: ADMIN_NAVY, fontSize: '1.25rem' }}
            >
              {selected.name}
            </h2>
            <Pill $status={state.tone}>{state.label}</Pill>{' '}
            <Muted>{state.detail}</Muted>
          </div>
          <ActionRow>
            <AdminGhost
              type="button"
              style={{ minWidth: 122 }}
              onClick={() =>
                navigator.clipboard
                  .writeText(applicationLink(club, selected))
                  .then(() => setCopied(true))
                  .catch(() => toast.error('Could not copy the link.'))
              }
            >
              <Icon name={copied ? 'check' : 'link'} alt="" />
              <span role="status">{copied ? 'Copied' : 'Copy link'}</span>
            </AdminGhost>
            <AdminGhostLink
              href={applicationLink(club, selected)}
              target="_blank"
              rel="noreferrer"
            >
              <Icon name="eye" alt="" /> Preview
            </AdminGhostLink>
            {!club.is_wharton && (
              <>
                <AdminGhost type="button" onClick={() => duplicate(selected)}>
                  <Icon name="clipboard" alt="" /> Duplicate
                </AdminGhost>
                <AdminDanger type="button" onClick={() => remove(selected)}>
                  <Icon name="trash" alt="" /> Delete
                </AdminDanger>
              </>
            )}
          </ActionRow>
        </Header>

        {tab === 'responses' && (
          <ResponsesTab
            key={selected.id}
            clubCode={club.code}
            application={selected}
            showResults={showResults}
            onShowResults={setShowResults}
            onApplicationChanged={() => load()}
            chrome={(toolbar) => (
              <TabBar>
                {mainTabs}
                {toolbar}
              </TabBar>
            )}
          />
        )}
        {tab === 'settings' && (
          <>
            <TabBar>{mainTabs}</TabBar>
            <ScrollBody>
              <SettingsTab
                key={selected.id}
                club={club}
                application={selected}
                onSaved={() => load()}
                onOpenResults={() => {
                  setShowResults(true)
                  setTab('responses')
                }}
              />
            </ScrollBody>
          </>
        )}
        {confirmDialog}
      </Pane>
    </Layout>
  )
}
