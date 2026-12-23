import Link from 'next/link'
import { useRouter } from 'next/router'
import { ReactElement, useEffect, useMemo, useRef, useState } from 'react'
import Select from 'react-select'
import { toast } from 'react-toastify'
import styled from 'styled-components'

import { MD, mediaMaxWidth } from '../../constants'
import { Club, MembershipRank } from '../../types'
import {
  doApiRequest,
  formatResponse,
  getApiUrl,
  getRoleDisplay,
} from '../../utils'
import {
  MEMBERSHIP_ROLE_NAMES,
  OBJECT_MEMBERSHIP_DEFAULT_TITLE,
  OBJECT_NAME_SINGULAR,
  SHOW_APPLICATIONS,
  SHOW_MEMBERSHIP_REQUEST,
} from '../../utils/branding'
import { Icon, Modal } from '../common'
import {
  selectComponents,
  selectMenuPortalTarget,
  selectMenuStyles,
} from '../common/selectStyles'
import Table from '../common/Table'
import { AdminActions, AdminGhost, AdminPrimary } from './adminControls'
import {
  ADMIN_FONT,
  ADMIN_INPUT_BORDER,
  ADMIN_MUTED,
  ADMIN_NAVY,
} from './adminTheme'
import { PageHeading, PageTitle } from './ClubAdminShell'
import { useConfirm } from './ConfirmDialog'
import { IconButton } from './EventEditor'
import { Tab, Tabs } from './EventsCard'
import { MEMBERSHIP_ROLES } from './MembersCard'
import {
  HideFeedback,
  SideCard,
  SideCardBody,
  SideCardFooter,
  SideCardHeader,
} from './SideCard'

type Member = {
  username: string
  name: string
  email: string
  title: string
  role: number
  active: boolean
  description?: string
}

type Invite = {
  id: number
  email: string
  title: string
  role: number
  updated_at: string
}

type RequestRow = {
  username: string
  name: string
  email: string
  graduation_year?: number | null
  major?: { name: string }[]
  school?: { name: string }[]
  created_at?: string
}

type Recipient = {
  id: string
  label: string
  email?: string
  kind: 'member' | 'invite' | 'request'
}

type MessageType = 'invite' | 'general'

type Draft = {
  id: string
  type: MessageType
  subject: string
  body: string
  tags: string
  recipientIds: string[]
}

const MESSAGE_TYPES: { value: MessageType; label: string }[] = [
  { value: 'invite', label: 'Invite' },
  { value: 'general', label: 'Message' },
]

const messageTypeLabel = (type: MessageType) =>
  MESSAGE_TYPES.find(({ value }) => value === type)?.label ?? ''

const people = (count: number) =>
  `${count} ${count === 1 ? 'person' : 'people'}`

type ColumnKey =
  | 'name'
  | 'year'
  | 'date'
  | 'major'
  | 'subteam'
  | 'bio'
  | 'email'
  | 'role'

const DEFAULT_COLUMNS: ColumnKey[] = ['name', 'email', 'role', 'subteam', 'bio']

const COLUMN_LABELS: Record<ColumnKey, string> = {
  name: 'Name',
  year: 'Year',
  date: 'Date joined',
  major: 'Major',
  subteam: 'Subteam',
  bio: 'Bio',
  email: 'Email',
  role: 'Role',
}

// how the columns share the width until someone resizes them
const COLUMN_SHARES: Partial<Record<ColumnKey, number>> = {
  name: 1.3,
  email: 1.6,
  role: 0.8,
  year: 0.7,
}

const Fill = styled.div`
  display: flex;
  flex: 1;
  flex-direction: column;
  height: 100%;
  min-height: 0;
  overflow: hidden;
`

const Layout = styled.div<{ $split: boolean }>`
  display: grid;
  grid-template-columns: ${({ $split }) =>
    $split ? 'minmax(0, 1fr) 440px' : 'minmax(0, 1fr)'};
  gap: 8px;
  align-items: stretch;
  box-sizing: border-box;
  flex: 1;
  min-height: 0;
  height: 100%;
  overflow: hidden;

  /* the message card covers part of the table instead */
  @media (max-width: 1100px) {
    grid-template-columns: minmax(0, 1fr);
  }
`

const Column = styled.section`
  padding: 12px 8px 0;
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;

  ${PageHeading} {
    align-items: center;
    flex-shrink: 0;
    gap: 8px;
    margin-bottom: 12px;
  }

  ${PageTitle} {
    flex: 1;
  }

  ${mediaMaxWidth(MD)} {
    padding: 0;
  }
`

const MessageCard = styled(SideCard)`
  /* in line with the page title, and with the space beside other pages */
  margin: 12px 8px 0 0;

  @media (max-width: 1100px) {
    position: fixed;
    top: 84px;
    right: 24px;
    bottom: 16px;
    z-index: 1001;
    width: 440px;
    margin: 0;
  }

  ${mediaMaxWidth(MD)} {
    inset: 0;
    width: 100%;
  }
`

const Widget = styled.div`
  min-width: 0;
  min-height: 0;
  flex: 1;
  display: flex;
  flex-direction: column;
  overflow: hidden;

  td[data-column='name'] {
    font-weight: 500;
  }

  && td[data-column='email']:not(:nth-child(2)) {
    color: ${ADMIN_MUTED};
  }

  /* the icons are lighter than the names, until the row is in use */
  tbody tr:not(:hover):not(:focus-within) ${IconButton} {
    color: ${ADMIN_MUTED};
  }
`

const SelectionBar = styled.div`
  display: flex;
  align-items: center;
  flex: 1;
  gap: 8px;
  min-width: 0;
  color: ${ADMIN_NAVY};
  font-variant-numeric: tabular-nums;

  .count {
    padding: 0 8px 0 12px;
    font-weight: 600;
    white-space: nowrap;
  }

  .all {
    height: 32px;
    padding: 0 8px;
    border: 0;
    background: none;
    color: #3b46d8;
    cursor: pointer;
    font-size: ${ADMIN_FONT};
    white-space: nowrap;
  }

  .all:hover {
    text-decoration: underline;
  }

  .button {
    height: 36px;
  }

  ${mediaMaxWidth(MD)} {
    .all,
    .button + .button {
      display: none;
    }
  }
`

const ListToolbar = styled.div`
  display: flex;
  align-items: center;
  justify-content: flex-start;
  gap: 10px;
  flex-wrap: wrap;
  flex-shrink: 0;
  margin: 0 0 12px;
`

const AddRow = styled.button`
  display: flex;
  align-items: center;
  /* in line with the names */
  gap: 22px;
  width: 100%;
  height: 100%;
  padding: 0 12px;
  border: 0;
  background: none;
  color: ${ADMIN_MUTED};
  cursor: pointer;
  font: inherit;
  text-align: left;

  &:hover {
    background: #f8f8fb;
    color: ${ADMIN_NAVY};
  }
`

const Check = styled.input.attrs({ type: 'checkbox' })`
  width: 15px;
  height: 15px;
  margin: 0;
  accent-color: #4954f4;
  cursor: pointer;
  vertical-align: middle;
`

const ActionRow = styled.div`
  display: flex;
  gap: 4px;
  /* the buttons are taller than the text; keep the rows as they were */
  margin: -8px 0;
`

const InputLabel = styled.label`
  display: block;
  font-size: ${ADMIN_FONT};
  font-weight: 400;
  color: ${ADMIN_NAVY};
  margin: 12px 0 4px;
`

const TextInput = styled.input`
  width: 100%;
  box-sizing: border-box;
  background: white;
  border: 1px solid ${ADMIN_INPUT_BORDER};
  border-radius: 6px;
  padding: 8px 10px;
  color: ${ADMIN_NAVY};
  font-family: inherit;
  font-size: ${ADMIN_FONT};
`

const Area = styled.textarea`
  width: 100%;
  box-sizing: border-box;
  min-height: 160px;
  background: white;
  border: 1px solid ${ADMIN_INPUT_BORDER};
  border-radius: 6px;
  padding: 8px 10px;
  color: ${ADMIN_NAVY};
  font-family: inherit;
  font-size: ${ADMIN_FONT};
  resize: vertical;

  &::placeholder {
    color: #6b6b7b;
  }
`

const Chips = styled.div`
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
  background: white;
  border: 1px solid ${ADMIN_INPUT_BORDER};
  border-radius: 6px;
  padding: 6px 10px;
  min-height: 40px;
`

const ChipPlaceholder = styled.span`
  color: #6b6b7b;
  font-size: ${ADMIN_FONT};
`

const Chip = styled.span`
  display: inline-flex;
  align-items: center;
  gap: 4px;
  background: #eeeef3;
  color: ${ADMIN_NAVY};
  border-radius: 6px;
  padding-left: 8px;
  font-size: 0.8125rem;

  button {
    display: inline-flex;
    padding: 7px;
    border: 0;
    border-radius: 6px;
    background: transparent;
    color: inherit;
    cursor: pointer;
  }

  button:hover {
    background: #dcdce6;
  }
`

const DraftList = styled.div`
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
  padding: 8px 20px 12px;
`

const Hint = styled.p`
  color: ${ADMIN_MUTED};
  font-size: ${ADMIN_FONT};
  margin: 16px 0 0;
`

const draftKey = (code: string) => `penn-clubs-message-drafts:${code}`

function loadDrafts(code: string): Draft[] {
  if (typeof window === 'undefined') {
    return []
  }
  try {
    const raw = window.sessionStorage.getItem(draftKey(code))
    const drafts = raw ? JSON.parse(raw) : []
    return Array.isArray(drafts)
      ? drafts.filter(({ type }) => messageTypeLabel(type))
      : []
  } catch {
    return []
  }
}

function saveDrafts(code: string, drafts: Draft[]) {
  window.sessionStorage.setItem(draftKey(code), JSON.stringify(drafts))
}

function majorText(major?: { name: string }[]) {
  return (
    major
      ?.map((item) => item.name)
      .filter(Boolean)
      .join(', ') || ''
  )
}

function dateText(value?: string) {
  if (!value) {
    return ''
  }
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) {
    return ''
  }
  return date.toLocaleDateString()
}

function SelectAllCheckbox({
  rows,
  recipients,
  onToggle,
}: {
  rows: { recipient: Recipient }[]
  recipients: Recipient[]
  onToggle: (next: Recipient[]) => void
}): ReactElement<any> {
  const ref = useRef<HTMLInputElement>(null)
  const selected = new Set(recipients.map((item) => item.id))
  const count = rows.filter((row) => selected.has(row.recipient.id)).length
  const all = rows.length > 0 && count === rows.length
  const some = count > 0 && !all

  useEffect(() => {
    if (ref.current) {
      ref.current.indeterminate = some
    }
  }, [some])

  return (
    <Check
      ref={ref}
      checked={all}
      aria-label="Select all members"
      onChange={() => {
        if (all) {
          const ids = new Set(rows.map((row) => row.recipient.id))
          onToggle(recipients.filter((item) => !ids.has(item.id)))
          return
        }
        const have = new Set(recipients.map((item) => item.id))
        const add = rows
          .filter((row) => !have.has(row.recipient.id))
          .map((row) => row.recipient)
        onToggle([...recipients, ...add])
      }}
    />
  )
}

export default function MembershipWorkspace({
  club,
}: {
  club: Club
}): ReactElement<any> {
  const router = useRouter()
  const [segment, setSegment] = useState<'active' | 'pending' | 'requests'>(
    'active',
  )
  const [confirmDialog, confirm] = useConfirm()
  const [copied, setCopied] = useState(false)
  const [members, setMembers] = useState<Member[]>([])
  const [invites, setInvites] = useState<Invite[]>([])
  const [requests, setRequests] = useState<RequestRow[]>([])
  const [recipients, setRecipients] = useState<Recipient[]>([])
  const [messageType, setMessageType] = useState<MessageType>('invite')
  const [subject, setSubject] = useState('')
  const [body, setBody] = useState('')
  const [tags, setTags] = useState('')
  const [inviteEmails, setInviteEmails] = useState('')
  const [inviteTitle, setInviteTitle] = useState(
    OBJECT_MEMBERSHIP_DEFAULT_TITLE,
  )
  const [inviteRole, setInviteRole] = useState(
    () =>
      MEMBERSHIP_ROLES.find(({ value }) => value in MEMBERSHIP_ROLE_NAMES) ??
      MEMBERSHIP_ROLES[0],
  )
  const [sending, setSending] = useState(false)
  const [composing, setComposing] = useState(false)
  const [draftsOpen, setDraftsOpen] = useState(false)
  const card = useRef<HTMLElement>(null)
  const composeButton = useRef<HTMLButtonElement>(null)
  const [drafts, setDrafts] = useState<Draft[]>([])
  const [editing, setEditing] = useState<Member | null>(null)

  const reloadMembers = () => {
    doApiRequest(`/clubs/${club.code}/members/?format=json`)
      .then((resp) => resp.json())
      .then((data) => setMembers(Array.isArray(data) ? data : []))
      .catch(() => setMembers([]))
  }

  const reloadInvites = () => {
    doApiRequest(`/clubs/${club.code}/invites/?format=json`)
      .then((resp) => resp.json())
      .then((data) => setInvites(Array.isArray(data) ? data : []))
      .catch(() => setInvites([]))
  }

  const reloadRequests = () => {
    if (!SHOW_MEMBERSHIP_REQUEST) {
      return
    }
    doApiRequest(`/clubs/${club.code}/membershiprequests/?format=json`)
      .then((resp) => resp.json())
      .then((data) => setRequests(Array.isArray(data) ? data : []))
      .catch(() => setRequests([]))
  }

  useEffect(() => {
    reloadMembers()
    reloadInvites()
    reloadRequests()
    setDrafts(loadDrafts(club.code))
  }, [club.code])

  // the page for result emails links to the invites that they sent
  useEffect(() => {
    if (router.query.view === 'pending') {
      setSegment('pending')
    }
  }, [router.query.view])

  useEffect(() => {
    if (!copied) {
      return
    }
    const timer = window.setTimeout(() => setCopied(false), 2000)
    return () => window.clearTimeout(timer)
  }, [copied])

  useEffect(() => {
    if (composing) {
      card.current?.focus({ preventScroll: true })
    }
  }, [composing])

  // what was written stays in place for when the card is opened again
  const closeCard = () => {
    setComposing(false)
    setDraftsOpen(false)
    // the button is only shown again after this render
    window.requestAnimationFrame(() => composeButton.current?.focus())
  }

  const toggleRecipient = (recipient: Recipient) => {
    setRecipients((current) => {
      const exists = current.some((item) => item.id === recipient.id)
      return exists
        ? current.filter((item) => item.id !== recipient.id)
        : [...current, recipient]
    })
  }

  const rows = useMemo(() => {
    if (segment === 'pending') {
      return invites.map((invite) => ({
        id: `invite-${invite.id}`,
        recipient: {
          id: `invite-${invite.id}`,
          label: invite.email,
          email: invite.email,
          kind: 'invite' as const,
        },
        cells: {
          name: invite.email,
          year: '',
          date: dateText(invite.updated_at),
          major: '',
          subteam: invite.title,
          bio: '',
          email: invite.email,
          role: getRoleDisplay(invite.role as MembershipRank),
        },
        actions: (
          <ActionRow>
            <IconButton
              type="button"
              title="Resend"
              aria-label={`Resend the invite to ${invite.email}`}
              onClick={() => {
                doApiRequest(
                  `/clubs/${club.code}/invites/${invite.id}/resend/?format=json`,
                  { method: 'PUT' },
                )
                  .then((resp) => resp.json())
                  .then((data) => toast.info(data.detail || 'Invite resent'))
              }}
            >
              <Icon name="send" alt="" />
            </IconButton>
            <IconButton
              type="button"
              $danger
              title="Remove"
              aria-label={`Remove the invite to ${invite.email}`}
              onClick={async () => {
                const isConfirmed = await confirm({
                  title: `Remove the invite to ${invite.email}?`,
                  message: 'The link in their email stops working.',
                  confirmLabel: 'Remove Invite',
                  cancelLabel: 'Keep Invite',
                })
                if (!isConfirmed) {
                  return
                }
                doApiRequest(
                  `/clubs/${club.code}/invites/${invite.id}/?format=json`,
                  { method: 'DELETE' },
                ).then(() => {
                  toast.success('Invitation has been removed!')
                  reloadInvites()
                })
              }}
            >
              <Icon name="trash" alt="" />
            </IconButton>
          </ActionRow>
        ),
      }))
    }

    if (segment === 'requests') {
      return requests.map((request) => ({
        id: `request-${request.username}`,
        recipient: {
          id: `request-${request.username}`,
          label: request.name || request.username,
          email: request.email,
          kind: 'request' as const,
        },
        cells: {
          name: request.name || request.username,
          year: request.graduation_year ? String(request.graduation_year) : '',
          date: dateText(request.created_at),
          major: majorText(request.major),
          subteam: '',
          bio: '',
          email: request.email,
          role: 'Request',
        },
        actions: (
          <ActionRow>
            <IconButton
              type="button"
              title="Accept"
              aria-label={`Accept ${request.name || request.username}`}
              onClick={() => {
                doApiRequest(
                  `/clubs/${club.code}/membershiprequests/${request.username}/accept/?format=json`,
                  { method: 'POST' },
                ).then(() => {
                  toast.success('Request accepted')
                  reloadRequests()
                  reloadMembers()
                })
              }}
            >
              <Icon name="check" alt="" />
            </IconButton>
            <IconButton
              type="button"
              $danger
              title="Delete"
              aria-label={`Delete the request from ${request.name || request.username}`}
              onClick={async () => {
                const isConfirmed = await confirm({
                  title: `Delete the request from ${request.name || request.username}?`,
                  message: 'They are not added to the club.',
                  confirmLabel: 'Delete Request',
                  cancelLabel: 'Keep Request',
                })
                if (!isConfirmed) {
                  return
                }
                doApiRequest(
                  `/clubs/${club.code}/membershiprequests/${request.username}/?format=json`,
                  { method: 'DELETE' },
                ).then(() => {
                  toast.success('Request removed')
                  reloadRequests()
                })
              }}
            >
              <Icon name="trash" alt="" />
            </IconButton>
          </ActionRow>
        ),
      }))
    }

    return members.map((member) => ({
      id: `member-${member.username}`,
      recipient: {
        id: `member-${member.username}`,
        label: member.name || member.username,
        email: member.email,
        kind: 'member' as const,
      },
      cells: {
        name: member.name || member.username,
        year: '',
        date: '',
        major: '',
        subteam: member.title,
        bio: member.description || '',
        email: member.email,
        role: getRoleDisplay(member.role as MembershipRank),
      },
      actions: (
        <ActionRow>
          <IconButton
            type="button"
            title="Edit"
            aria-label={`Edit ${member.name || member.username}`}
            onClick={() => setEditing(member)}
          >
            <Icon name="edit" alt="" />
          </IconButton>
          <IconButton
            type="button"
            $danger
            title="Remove"
            aria-label={`Remove ${member.name || member.username}`}
            onClick={async () => {
              const isConfirmed = await confirm({
                title: `Remove ${member.name || member.username} from this ${OBJECT_NAME_SINGULAR}?`,
                message: 'They lose member access right away.',
                confirmLabel: 'Remove Member',
                cancelLabel: 'Keep Member',
              })
              if (!isConfirmed) {
                return
              }
              doApiRequest(
                `/clubs/${club.code}/members/${member.username}/?format=json`,
                { method: 'DELETE' },
              ).then((resp) => {
                if (resp.ok) {
                  toast.success('Member removed')
                  reloadMembers()
                } else {
                  resp.json().then((err) => toast.error(formatResponse(err)))
                }
              })
            }}
          >
            <Icon name="trash" alt="" />
          </IconButton>
        </ActionRow>
      ),
    }))
  }, [segment, members, invites, requests, club.code])

  const tableData = useMemo(
    () =>
      rows.map((row) => ({
        id: row.id,
        recipient: row.recipient,
        roleValue:
          segment === 'active'
            ? members.find((member) => `member-${member.username}` === row.id)
                ?.role
            : undefined,
        ...row.cells,
        actions: row.actions,
      })),
    [rows, segment, members],
  )

  const tableColumns = useMemo(() => {
    const keys: ColumnKey[] =
      segment === 'active'
        ? DEFAULT_COLUMNS
        : segment === 'pending'
          ? ['email', 'subteam', 'role', 'date']
          : ['name', 'year', 'date', 'major', 'email']
    return [
      {
        name: 'select',
        label: 'Select',
        header: (
          <SelectAllCheckbox
            rows={rows}
            recipients={recipients}
            onToggle={setRecipients}
          />
        ),
        render: (id: string) => {
          const row = rows.find((item) => item.id === id)
          if (row == null) {
            return null
          }
          const selected = recipients.some(
            (item) => item.id === row.recipient.id,
          )
          return (
            <Check
              aria-label={`Select ${row.cells.name || row.cells.email}`}
              checked={selected}
              onChange={() => toggleRecipient(row.recipient)}
            />
          )
        },
      },
      ...keys.map((key) => ({
        name: key,
        grow: COLUMN_SHARES[key] ?? 1,
        label:
          key === 'date' && segment === 'pending'
            ? 'Sent'
            : key === 'subteam' && segment === 'pending'
              ? 'Title'
              : COLUMN_LABELS[key],
      })),
      {
        name: 'Actions',
        render: (id: string) => rows.find((item) => item.id === id)?.actions,
      },
    ]
  }, [segment, rows, recipients])

  const roleFilterOptions = useMemo(
    () =>
      segment === 'active'
        ? [
            {
              label: 'role',
              options: [
                { key: '0', label: 'Owner' },
                { key: '10', label: 'Officer' },
                { key: '20', label: 'Member' },
              ],
              filterFunction: (selection, row) =>
                row.roleValue === Number(selection),
            },
          ]
        : undefined,
    [segment],
  )

  const activeEmails = new Set(
    members.map((member) => (member.email || '').toLowerCase()).filter(Boolean),
  )

  const typedEmails = inviteEmails
    .split(/(?:\n|\||,)/)
    .map((email) => email.trim())
    .filter((email) => email.length > 0)

  const inviteTargets = Array.from(
    new Set(
      [
        ...recipients
          .filter((item) => item.kind !== 'member' && item.email)
          .map((item) => item.email as string),
        ...typedEmails,
      ].map((email) => email.trim()),
    ),
  ).filter((email) => email && !activeEmails.has(email.toLowerCase()))

  const generalEmails = Array.from(
    new Set(
      recipients
        .map((item) => item.email)
        .filter((email): email is string => Boolean(email && email.trim())),
    ),
  )

  const isInvite = messageType === 'invite'
  const recipientCount = isInvite ? inviteTargets.length : generalEmails.length

  const sendDisabled =
    sending || recipientCount === 0 || (!isInvite && !body.trim())

  const sendInvites = async () => {
    setSending(true)
    const chunks: string[][] = []
    for (let i = 0; i < inviteTargets.length; i += 10) {
      chunks.push(inviteTargets.slice(i, i + 10))
    }
    let sent = 0
    let skipped = 0
    try {
      for (const chunk of chunks) {
        const resp = await doApiRequest(
          `/clubs/${club.code}/invite/?format=json`,
          {
            method: 'POST',
            body: {
              emails: chunk.join('\n'),
              role: inviteRole.value,
              title: inviteTitle,
            },
          },
        )
        const data = await resp.json()
        if (!data.success) {
          toast.error(formatResponse(data))
          return
        }
        sent += data.sent || 0
        skipped += data.skipped || 0
      }
      toast.success(
        `Sent invites to ${sent} emails! ${skipped} emails were skipped because they are already invited or a member.`,
      )
      setInviteEmails('')
      reloadInvites()
    } finally {
      setSending(false)
    }
  }

  // the server can't email chosen members yet, so this stops at the design
  const sendGeneral = () =>
    toast.info(
      'This feature is frontend only for now, so nothing was sent. Your message is still here.',
    )

  const copyEmails = () =>
    navigator.clipboard
      .writeText(generalEmails.join(', '))
      .then(() => setCopied(true))
      .catch(() => toast.error('Could not copy the emails.'))

  const compose = (type?: MessageType) => {
    if (type) {
      setMessageType(type)
    }
    setDraftsOpen(false)
    setComposing(true)
  }

  const saveDraft = () => {
    const draft: Draft = {
      id: `${Date.now()}`,
      type: messageType,
      subject,
      body,
      tags,
      recipientIds: recipients.map((item) => item.id),
    }
    const next = [draft, ...drafts].slice(0, 20)
    setDrafts(next)
    saveDrafts(club.code, next)
    toast.success('Draft saved in this browser tab')
  }

  const cardTitle = isInvite ? 'Invite Members' : 'Message Members'

  const copyButton = (
    <button
      type="button"
      className="button"
      style={{ minWidth: 128 }}
      disabled={generalEmails.length === 0}
      onClick={copyEmails}
    >
      <Icon name={copied ? 'check' : 'copy'} alt="" />
      <span role="status">{copied ? 'Copied' : 'Copy Emails'}</span>
    </button>
  )

  const allSelected = rows.every((row) =>
    recipients.some(({ id }) => id === row.recipient.id),
  )
  const groupName =
    segment === 'active'
      ? 'members'
      : segment === 'pending'
        ? 'invites'
        : 'requests'

  // takes the place of the search and filters, at the same height
  const selectionBar =
    recipients.length === 0 ? undefined : (
      <SelectionBar>
        <span className="count" role="status">
          {recipients.length} selected
        </span>
        {!allSelected && (
          <button
            type="button"
            className="all"
            onClick={() =>
              setRecipients((current) => [
                ...current,
                ...rows
                  .map((row) => row.recipient)
                  .filter(({ id }) => !current.some((one) => one.id === id)),
              ])
            }
          >
            Select all {rows.length} {groupName}
          </button>
        )}
        <button
          type="button"
          className="button"
          onClick={() => compose('general')}
        >
          <Icon name="mail" alt="" /> Message
        </button>
        {copyButton}
        <IconButton
          type="button"
          title="Clear selection"
          aria-label="Clear selection"
          onClick={() => setRecipients([])}
        >
          <Icon name="x" alt="" />
        </IconButton>
      </SelectionBar>
    )

  const emptyMessages = {
    active: 'No members yet. Use New Message to invite people.',
    pending:
      'No one is waiting on an invite. People you invite stay here until they accept.',
    requests:
      'No requests right now. People who ask to join from your club page show up here.',
  }

  const segments: { name: typeof segment; label: string }[] = [
    { name: 'active', label: 'Active' },
    { name: 'pending', label: 'Pending' },
    ...(SHOW_MEMBERSHIP_REQUEST
      ? [{ name: 'requests' as const, label: 'Requests' }]
      : []),
  ]

  const recipientChips = (
    <>
      <InputLabel as="div">Recipients</InputLabel>
      <Chips>
        {recipients.length === 0 ? (
          <ChipPlaceholder>Selected members will appear here.</ChipPlaceholder>
        ) : (
          recipients.map((recipient) => (
            <Chip key={recipient.id}>
              {recipient.label}
              <button
                type="button"
                aria-label={`Remove ${recipient.label}`}
                onClick={() => toggleRecipient(recipient)}
              >
                <Icon name="x" alt="" size="0.75rem" fitSize noMargin />
              </button>
            </Chip>
          ))
        )}
      </Chips>
    </>
  )

  return (
    <Fill>
      <Layout $split={composing}>
        <Column>
          <PageHeading>
            <PageTitle>Members</PageTitle>
            <a
              className="button"
              href={getApiUrl(`/clubs/${club.code}/members/?format=xlsx`)}
            >
              <Icon name="download" alt="" /> Download List
            </a>
            {!composing && (
              <button
                ref={composeButton}
                type="button"
                className="button is-primary"
                onClick={() => compose()}
              >
                <Icon name="plus" alt="" /> New Message
              </button>
            )}
          </PageHeading>
          <ListToolbar>
            <Tabs>
              {segments.map(({ name, label }) => (
                <Tab
                  key={name}
                  type="button"
                  aria-pressed={segment === name}
                  data-label={label}
                  $active={segment === name}
                  onClick={() => setSegment(name)}
                >
                  {label}
                </Tab>
              ))}
            </Tabs>
          </ListToolbar>
          <Widget>
            <Table
              key={segment}
              variant="sheet"
              fillParent
              resizable
              initialPageSize={50}
              data={tableData}
              columns={tableColumns}
              searchableColumns={[
                'name',
                'email',
                'subteam',
                'bio',
                'major',
                'year',
                'role',
              ]}
              filterOptions={roleFilterOptions}
              selectionBar={selectionBar}
              emptyMessage={emptyMessages[segment]}
              countLabel={(count) =>
                `${count} ${count === 1 ? groupName.slice(0, -1) : groupName}`
              }
              lastRow={
                segment !== 'requests' && (
                  <AddRow type="button" onClick={() => compose('invite')}>
                    <Icon name="plus" alt="" /> Invite someone
                  </AddRow>
                )
              }
              isRowSelected={(row) =>
                recipients.some((item) => item.id === row.recipient?.id)
              }
            />
          </Widget>
        </Column>
        {composing && (
          <MessageCard
            id="message-card"
            ref={card}
            tabIndex={-1}
            aria-label={draftsOpen ? 'Drafts' : cardTitle}
            onKeyDown={(event) => {
              if (event.key === 'Escape' && !event.defaultPrevented) {
                closeCard()
              }
            }}
          >
            <HideFeedback />
            <SideCardHeader>
              {!draftsOpen && (
                <IconButton
                  type="button"
                  title="Drafts"
                  aria-label="View drafts"
                  onClick={() => setDraftsOpen(true)}
                >
                  <Icon name="chevron-left" alt="" />
                </IconButton>
              )}
              <div>
                <h2>{draftsOpen ? 'Drafts' : cardTitle}</h2>
                {!draftsOpen && (
                  <p>
                    {recipientCount > 0
                      ? `To ${people(recipientCount)}`
                      : isInvite
                        ? 'Type an email address below'
                        : 'Select people in the table'}
                  </p>
                )}
              </div>
              {draftsOpen && (
                <IconButton
                  type="button"
                  title="New message"
                  aria-label="Back to the new message"
                  onClick={() => setDraftsOpen(false)}
                >
                  <Icon name="plus" alt="" />
                </IconButton>
              )}
              <IconButton
                type="button"
                title="Close"
                aria-label="Close"
                onClick={closeCard}
              >
                <Icon name="x" alt="" />
              </IconButton>
            </SideCardHeader>
            {draftsOpen ? (
              <DraftList>
                <Table
                  variant="sheet"
                  fillParent
                  resizable
                  focusable
                  initialPageSize={50}
                  data={drafts.map((draft) => ({
                    id: draft.id,
                    name:
                      draft.subject ||
                      (draft.type === 'general' ? 'No subject' : 'Invite'),
                    type: messageTypeLabel(draft.type),
                    tags: draft.tags || '',
                    draft,
                  }))}
                  columns={[
                    { name: 'name', label: 'Subject' },
                    { name: 'type', label: 'Type' },
                    { name: 'tags', label: 'Tags' },
                  ]}
                  emptyMessage="No drafts yet."
                  countLabel={(count) =>
                    `${count} ${count === 1 ? 'draft' : 'drafts'}`
                  }
                  searchableColumns={['name', 'type', 'tags']}
                  onClick={(row) => {
                    const draft = row.original?.draft as Draft
                    if (!draft) {
                      return
                    }
                    setMessageType(draft.type)
                    setSubject(draft.subject)
                    setBody(draft.body)
                    setTags(draft.tags)
                    setDraftsOpen(false)
                  }}
                />
              </DraftList>
            ) : (
              <>
                <SideCardBody>
                  <InputLabel htmlFor="message-type">Type</InputLabel>
                  <Select
                    inputId="message-type"
                    aria-label="Message type"
                    styles={selectMenuStyles}
                    components={selectComponents}
                    menuPortalTarget={selectMenuPortalTarget}
                    menuPosition="fixed"
                    isSearchable={false}
                    options={MESSAGE_TYPES}
                    value={{
                      value: messageType,
                      label: messageTypeLabel(messageType),
                    }}
                    onChange={(option) => {
                      if (option) {
                        setMessageType(option.value)
                      }
                    }}
                  />
                  {!isInvite ? (
                    <>
                      {recipientChips}
                      <InputLabel htmlFor="message-subject">Subject</InputLabel>
                      <TextInput
                        id="message-subject"
                        value={subject}
                        onChange={(event) => setSubject(event.target.value)}
                        placeholder="Subject"
                      />
                      <InputLabel htmlFor="message-tags">Tags</InputLabel>
                      <TextInput
                        id="message-tags"
                        value={tags}
                        onChange={(event) => setTags(event.target.value)}
                        placeholder="Optional tags"
                      />
                      <InputLabel htmlFor="message-body">Email body</InputLabel>
                      <Area
                        id="message-body"
                        value={body}
                        onChange={(event) => setBody(event.target.value)}
                        placeholder="Write your message"
                      />
                    </>
                  ) : (
                    <>
                      {recipientChips}
                      <InputLabel htmlFor="invite-emails">Emails</InputLabel>
                      <Area
                        id="invite-emails"
                        placeholder="Enter email addresses separated by commas or newlines. Invites are not sent to people who are already members."
                        data-testid="invite-emails-input"
                        value={inviteEmails}
                        onChange={(event) =>
                          setInviteEmails(event.target.value)
                        }
                      />
                      <InputLabel>Permissions</InputLabel>
                      <Select
                        aria-label="Invite permissions"
                        styles={selectMenuStyles}
                        components={selectComponents}
                        menuPortalTarget={selectMenuPortalTarget}
                        menuPosition="fixed"
                        isSearchable={false}
                        options={MEMBERSHIP_ROLES.filter(
                          ({ value }) => value in MEMBERSHIP_ROLE_NAMES,
                        )}
                        value={inviteRole}
                        onChange={(option) => {
                          if (!option) {
                            return
                          }
                          setInviteRole(option)
                          if (
                            MEMBERSHIP_ROLES.map((role) => role.label).includes(
                              inviteTitle,
                            )
                          ) {
                            setInviteTitle(option.label)
                          }
                        }}
                      />
                      <InputLabel htmlFor="invite-title">Title</InputLabel>
                      <TextInput
                        id="invite-title"
                        value={inviteTitle}
                        onChange={(event) => setInviteTitle(event.target.value)}
                      />
                    </>
                  )}
                  <Hint>
                    {isInvite ? (
                      <>
                        People who are already members or invited are skipped.
                        {SHOW_APPLICATIONS && (
                          <>
                            {' '}
                            Emailing applicants?{' '}
                            <Link
                              shallow
                              href={`/club/${club.code}/edit/recruitment?view=responses`}
                            >
                              Send results from Recruitment
                            </Link>
                          </>
                        )}
                      </>
                    ) : (
                      'Sending is not connected to the server yet. You can copy the emails and send this from your own email.'
                    )}
                  </Hint>
                </SideCardBody>
                <SideCardFooter>
                  <button
                    type="button"
                    className="button is-primary"
                    disabled={sendDisabled}
                    data-testid="invite-emails-submit"
                    onClick={() => (isInvite ? sendInvites() : sendGeneral())}
                  >
                    <Icon name="send" alt="" />{' '}
                    {isInvite
                      ? [
                          'Send',
                          inviteTargets.length || '',
                          inviteTargets.length === 1 ? 'Invite' : 'Invites',
                        ]
                          .filter(Boolean)
                          .join(' ')
                      : 'Send Message'}
                  </button>
                  <button type="button" className="button" onClick={saveDraft}>
                    Save Draft
                  </button>
                  {!isInvite && copyButton}
                </SideCardFooter>
              </>
            )}
          </MessageCard>
        )}
      </Layout>
      {confirmDialog}
      {editing && (
        <Modal
          show
          closeModal={() => setEditing(null)}
          width="min(480px, calc(100vw - 32px))"
        >
          <form
            onSubmit={(event) => {
              event.preventDefault()
              doApiRequest(
                `/clubs/${club.code}/members/${editing.username}/?format=json`,
                {
                  method: 'PATCH',
                  body: {
                    title: editing.title,
                    role: editing.role,
                    active: editing.active,
                  },
                },
              ).then(async (resp) => {
                if (resp.ok) {
                  toast.success('Member updated')
                  setEditing(null)
                  reloadMembers()
                } else {
                  toast.error(formatResponse(await resp.json()))
                }
              })
            }}
          >
            <h2>Edit {editing.name}</h2>
            <InputLabel htmlFor="member-title">Title</InputLabel>
            <TextInput
              id="member-title"
              value={editing.title}
              onChange={(event) =>
                setEditing({ ...editing, title: event.target.value })
              }
            />
            <InputLabel htmlFor="member-role">Type</InputLabel>
            <Select
              inputId="member-role"
              styles={selectMenuStyles}
              components={selectComponents}
              menuPortalTarget={selectMenuPortalTarget}
              menuPosition="fixed"
              isSearchable={false}
              getOptionLabel={(role) => role.label}
              getOptionValue={(role) => String(role.value)}
              value={
                MEMBERSHIP_ROLES.find((role) => role.value === editing.role) ??
                null
              }
              options={MEMBERSHIP_ROLES.filter(
                ({ value }) => value in MEMBERSHIP_ROLE_NAMES,
              )}
              onChange={(option) => {
                if (option) {
                  setEditing({ ...editing, role: option.value })
                }
              }}
            />
            <label style={{ display: 'block', margin: '12px 0' }}>
              <input
                type="checkbox"
                checked={editing.active}
                onChange={(event) =>
                  setEditing({ ...editing, active: event.target.checked })
                }
              />{' '}
              Active member
            </label>
            <AdminActions>
              <AdminGhost type="button" onClick={() => setEditing(null)}>
                Cancel
              </AdminGhost>
              <AdminPrimary type="submit">Save member</AdminPrimary>
            </AdminActions>
          </form>
        </Modal>
      )}
    </Fill>
  )
}
