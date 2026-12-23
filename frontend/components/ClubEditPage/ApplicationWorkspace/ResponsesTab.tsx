import moment from 'moment-timezone'
import { ReactElement, ReactNode, useEffect, useRef, useState } from 'react'
import Select from 'react-select'
import { toast } from 'react-toastify'
import styled from 'styled-components'

import { Icon, Loading } from '~/components/common'
import { MD, mediaMaxWidth } from '~/constants'
import { ApplicationQuestion, ApplicationStatusType } from '~/types'
import { doApiRequest } from '~/utils'

import {
  selectCompactStyles,
  selectComponents,
  selectMenuPortalTarget,
} from '../../common/selectStyles'
import { AdminGhost, AdminPrimary } from '../adminControls'
import { ADMIN_BORDER, ADMIN_NAVY, THIN_SCROLLBAR } from '../adminTheme'
import { IconButton } from '../EventEditor'
import ResultsCard from './ResultsCard'
import {
  answerableQuestions,
  answerText,
  fullName,
  Muted,
  Panel,
  Pill,
  SegmentedControl,
  STATUS_LABELS,
  Submission,
  WorkspaceApplication,
} from './shared'
import SummaryView from './SummaryView'

const Toolbar = styled.div`
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  /* moves to its own row, instead of splitting up, when space runs out */
  flex: 1 1 640px;
  gap: 8px;
  min-width: 0;

  .actions {
    margin-left: auto;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
  }
`

const Fill = styled.div`
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;

  ${mediaMaxWidth(MD)} {
    overflow: visible;
  }
`

const SummaryScroll = styled.div`
  flex: 1;
  min-height: 0;
  overflow: auto;

  ${mediaMaxWidth(MD)} {
    overflow: visible;
  }
`

const Split = styled.div<{ $listOpen?: boolean }>`
  display: grid;
  grid-template-columns: ${({ $listOpen }) =>
    $listOpen ? '300px minmax(0, 1fr)' : 'minmax(0, 1fr)'};
  gap: 16px;
  align-items: stretch;
  flex: 1;
  min-height: 0;
  height: 100%;

  ${mediaMaxWidth(MD)} {
    grid-template-columns: minmax(0, 1fr);
    height: auto;
  }
`

const Column = styled.div`
  display: flex;
  flex-direction: column;
  min-height: 0;
  min-width: 0;
`

const ListHead = styled.div`
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
  height: 36px;
  margin-bottom: 8px;

  > button:last-child {
    margin-left: auto;
  }
`

const DetailScroll = styled.div`
  flex: 1;
  min-height: 0;
  overflow: auto;
  ${THIN_SCROLLBAR}

  ${mediaMaxWidth(MD)} {
    overflow: visible;
  }
`

const SelectApplicants = styled.label`
  display: flex;
  align-items: center;
  gap: 8px;
  color: ${ADMIN_NAVY};
  cursor: pointer;
  flex-shrink: 0;
  font-size: 14px;
  font-variant-numeric: tabular-nums;
  margin: 0;
  /* line up with the checkboxes in the list */
  padding-left: 8px;
`

const PickAll = styled.button`
  padding: 8px 2px;
  border: 0;
  background: none;
  color: #3b46d8;
  cursor: pointer;
  font-size: 14px;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;

  &:hover {
    text-decoration: underline;
  }
`

const ApplicantList = styled.ul`
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  ${THIN_SCROLLBAR}
  list-style: none;
  margin: 0;
  padding: 0;

  li {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 10px 8px;
    border-top: 1px solid ${ADMIN_BORDER};
    cursor: pointer;
  }

  li:hover {
    background: #f8f8fb;
  }

  li.is-selected {
    background: #f0f1fe;
  }

  .who {
    flex: 1;
    min-width: 0;
  }

  .line {
    align-items: center;
    display: flex;
    gap: 8px;
    min-width: 0;
  }

  .name {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .line > :last-child {
    flex-shrink: 0;
  }

  .is-missing {
    color: #b3202a;
  }

  /* a few people at a time, above the one who is open */
  ${mediaMaxWidth(MD)} {
    flex: none;
    max-height: 320px;
  }
`

// the actions for the selected applicants take the place of the filters, so
// both have the same height and nothing below them moves
const Filters = styled.div`
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 8px;
  flex-shrink: 0;
  height: 36px;
  margin-bottom: 8px;

  .input {
    height: 36px;
  }
`

const DetailHeader = styled.div`
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  flex-shrink: 0;
  gap: 16px;

  h3 {
    min-width: 0;
    overflow-wrap: anywhere;
  }

  h3 {
    font-size: 1.25rem;
    font-weight: 600;
    color: ${ADMIN_NAVY};
    margin-bottom: 2px;
  }
`

const Pager = styled.div`
  flex: none;
  display: inline-flex;
  align-items: center;
  gap: 2px;

  button:disabled {
    opacity: 0.3;
    cursor: default;
  }

  span {
    padding: 0 4px;
    font-size: 0.875rem;
    font-variant-numeric: tabular-nums;
    color: ${ADMIN_NAVY};
    line-height: 30px;
  }
`

const DecisionBox = styled.div`
  border: 1px solid ${ADMIN_BORDER};
  border-radius: 10px;
  padding: 14px 16px;
  margin: 16px 0;

  .row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 12px;
    margin-bottom: 10px;
  }

  textarea {
    min-height: 0;
    font-size: 0.9rem;
  }
`

const Answer = styled.div`
  padding: 12px 0;
  border-top: 1px solid ${ADMIN_BORDER};

  h5 {
    font-weight: 600;
    margin-bottom: 4px;
  }

  p {
    white-space: pre-wrap;
  }
`

const StatusSelect = ({
  value,
  onChange,
  placeholder,
  statuses,
  styles = selectCompactStyles,
}: {
  value?: ApplicationStatusType
  onChange: (status: ApplicationStatusType) => void
  placeholder?: string
  statuses?: ApplicationStatusType[]
  styles?: typeof selectCompactStyles
}): ReactElement => (
  <Select
    aria-label={placeholder ?? 'Status'}
    isSearchable={false}
    styles={styles}
    components={selectComponents}
    menuPortalTarget={selectMenuPortalTarget}
    menuPosition="fixed"
    isClearable={Boolean(placeholder)}
    placeholder={placeholder ?? 'Status'}
    value={value != null ? { value, label: STATUS_LABELS[value] } : null}
    options={Object.entries(STATUS_LABELS)
      .map(([status, label]) => ({ value: Number(status), label }))
      .filter(({ value }) => statuses?.includes(value) ?? true)}
    onChange={(option) => {
      if (option) {
        onChange(option.value)
      }
    }}
  />
)

const Individual = ({
  submissions,
  questions,
  filters,
  results,
  selectedPk,
  onSelect,
  onStatus,
  onReason,
}: {
  submissions: Submission[]
  questions: ApplicationQuestion[]
  filters: ReactNode
  /** The results email, which takes the place of the applicant's answers. */
  results: ReactNode
  selectedPk: number | null
  onSelect: (pk: number) => void
  onStatus: (pks: number[], status: ApplicationStatusType) => Promise<void>
  onReason: (pk: number, reason: string) => Promise<void>
}): ReactElement => {
  const [listOpen, setListOpen] = useState(true)
  const [checked, setChecked] = useState<number[]>([])
  const index = Math.max(
    submissions.findIndex(({ pk }) => pk === selectedPk),
    0,
  )
  const selected = submissions[index]
  const [reason, setReason] = useState(selected?.reason ?? '')
  const isListShown = listOpen || Boolean(results)

  useEffect(() => setReason(selected?.reason ?? ''), [selected?.pk])

  if (submissions.length === 0) {
    return (
      <Split $listOpen>
        <Column>
          {filters}
          <Muted>No applicants match. Clear the search to see everyone.</Muted>
        </Column>
        {results}
      </Split>
    )
  }

  const chosen = submissions.filter(({ pk }) => checked.includes(pk))
  // offer the rest of a group once everyone selected has the same decision
  const sameStatus =
    chosen.length > 0 &&
    chosen.every(({ status }) => status === chosen[0].status)
      ? submissions.filter(({ status }) => status === chosen[0].status)
      : []
  const setStatus = (status: ApplicationStatusType) =>
    onStatus(
      chosen.map(({ pk }) => pk),
      status,
    ).then(() => setChecked([]))

  const toggle = (pk: number) =>
    setChecked(
      checked.includes(pk)
        ? checked.filter((other) => other !== pk)
        : [...checked, pk],
    )

  return (
    <Split $listOpen={isListShown}>
      {isListShown && (
        <Column>
          <ListHead>
            <SelectApplicants>
              <input
                type="checkbox"
                aria-label="Select everyone"
                checked={chosen.length === submissions.length}
                ref={(element) => {
                  if (element) {
                    element.indeterminate =
                      chosen.length > 0 && chosen.length < submissions.length
                  }
                }}
                onChange={(e) =>
                  setChecked(
                    e.target.checked ? submissions.map(({ pk }) => pk) : [],
                  )
                }
              />
              {chosen.length > 0
                ? `${chosen.length} selected`
                : `${submissions.length} applicant${submissions.length === 1 ? '' : 's'}`}
            </SelectApplicants>
            {sameStatus.length > chosen.length && (
              <PickAll
                type="button"
                title={`Select everyone with the status ${STATUS_LABELS[chosen[0].status]}`}
                onClick={() => setChecked(sameStatus.map(({ pk }) => pk))}
              >
                Select all {sameStatus.length}{' '}
                {STATUS_LABELS[chosen[0].status].split(' ')[0].toLowerCase()}
              </PickAll>
            )}
            {chosen.length > 0 ? (
              <IconButton
                type="button"
                aria-label="Clear selection"
                title="Clear selection"
                onClick={() => setChecked([])}
              >
                <Icon name="x" alt="" />
              </IconButton>
            ) : (
              !results && (
                <IconButton
                  type="button"
                  aria-label="Hide applicant list"
                  title="Hide applicant list"
                  onClick={() => setListOpen(false)}
                >
                  <Icon name="chevron-left" alt="" />
                </IconButton>
              )
            )}
          </ListHead>
          {chosen.length === 0 ? (
            filters
          ) : (
            <Filters>
              <AdminGhost
                type="button"
                onClick={() => setStatus(ApplicationStatusType.Accepted)}
              >
                Accept
              </AdminGhost>
              <StatusSelect
                placeholder="Reject…"
                styles={selectCompactStyles}
                statuses={[
                  ApplicationStatusType.RejectedWritten,
                  ApplicationStatusType.RejectedInterview,
                  ApplicationStatusType.Pending,
                ]}
                onChange={setStatus}
              />
            </Filters>
          )}
          <ApplicantList>
            {submissions.map((submission) => (
              <li
                key={submission.pk}
                className={
                  !results && submission.pk === selected.pk ? 'is-selected' : ''
                }
                onClick={() => onSelect(submission.pk)}
              >
                <input
                  type="checkbox"
                  aria-label={`Select ${fullName(submission)}`}
                  checked={checked.includes(submission.pk)}
                  onClick={(e) => e.stopPropagation()}
                  onChange={() => toggle(submission.pk)}
                />
                <span className="who">
                  <span className="line">
                    <span className="name">{fullName(submission)}</span>
                    <Pill $status={submission.status}>
                      {STATUS_LABELS[submission.status]}
                    </Pill>
                  </span>
                  <Muted>
                    {[
                      submission.committee?.name,
                      submission.notified && 'Emailed',
                    ]
                      .filter(Boolean)
                      .join(' · ')}
                    {submission.status !== ApplicationStatusType.Pending &&
                      !submission.reason &&
                      !submission.notified && (
                        <span className="is-missing">
                          {submission.committee && ' · '}Needs a reason
                        </span>
                      )}
                  </Muted>
                </span>
              </li>
            ))}
          </ApplicantList>
        </Column>
      )}

      {results || (
        <Column>
          <DetailHeader>
            <h3>{fullName(selected)}</h3>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              {!isListShown && (
                <AdminGhost type="button" onClick={() => setListOpen(true)}>
                  Applicants
                </AdminGhost>
              )}
              <Pager>
                <IconButton
                  type="button"
                  title="Previous applicant"
                  disabled={index === 0}
                  onClick={() => onSelect(submissions[index - 1].pk)}
                >
                  <Icon name="chevron-left" alt="previous" />
                </IconButton>
                <span>
                  {index + 1} of {submissions.length}
                </span>
                <IconButton
                  type="button"
                  title="Next applicant"
                  disabled={index === submissions.length - 1}
                  onClick={() => onSelect(submissions[index + 1].pk)}
                >
                  <Icon name="chevron-right" alt="next" />
                </IconButton>
              </Pager>
            </div>
          </DetailHeader>
          <Muted as="p" className="mt-1" style={{ flexShrink: 0 }}>
            {[
              selected.email,
              selected.graduation_year &&
                `Class of ${selected.graduation_year}`,
              selected.committee?.name,
            ]
              .filter(Boolean)
              .join(' · ')}
            <br />
            Submitted{' '}
            {moment(selected.created_at)
              .tz('America/New_York')
              .format('MMM D [at] h:mm A')}
            {' · '}
            {selected.notified
              ? 'Decision email sent'
              : 'No decision email yet'}
          </Muted>

          <DetailScroll>
            <DecisionBox>
              <div className="row">
                <b>Decision</b>
                <StatusSelect
                  value={selected.status}
                  onChange={(status) => onStatus([selected.pk], status)}
                />
              </div>
              <textarea
                className="textarea"
                rows={2}
                placeholder="Reason, used in the decision email"
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                onBlur={() =>
                  reason !== selected.reason && onReason(selected.pk, reason)
                }
              />
            </DecisionBox>

            {answerableQuestions(questions).map((question) => {
              const answer = answerText(
                selected.responses.find(
                  (response) => response.question.id === question.id,
                ),
              )
              return (
                <Answer key={question.id}>
                  <h5>{question.prompt}</h5>
                  {answer ? <p>{answer}</p> : <Muted>No answer</Muted>}
                </Answer>
              )
            })}
          </DetailScroll>
        </Column>
      )}
    </Split>
  )
}

export default function ResponsesTab({
  clubCode,
  application,
  showResults,
  onShowResults,
  onApplicationChanged,
  chrome,
}: {
  clubCode: string
  application: WorkspaceApplication
  showResults: boolean
  onShowResults: (show: boolean) => void
  onApplicationChanged: () => void
  chrome?: (toolbar: ReactNode) => ReactNode
}): ReactElement {
  const url = `/clubs/${clubCode}/applications/${application.id}/`
  const [submissions, setSubmissions] = useState<Submission[] | null>(null)
  const [questions, setQuestions] = useState<ApplicationQuestion[]>([])
  const [view, setView] = useState<'summary' | 'individual'>('summary')
  const [statusFilter, setStatusFilter] = useState<ApplicationStatusType>()
  const [search, setSearch] = useState('')
  const [selectedPk, setSelectedPk] = useState<number | null>(null)
  const resultsButton = useRef<HTMLButtonElement>(null)
  const committees = (application.committees ?? []).map(({ name }) => name)

  const load = () =>
    Promise.all(
      ['submissions', 'questions'].map((path) =>
        doApiRequest(`${url}${path}/?format=json`).then((resp) => resp.json()),
      ),
    ).then(([submissions, questions]) => {
      setSubmissions(submissions)
      setQuestions(questions)
    })

  useEffect(() => {
    load()
  }, [url])

  if (submissions === null) {
    return (
      <>
        {chrome?.(null)}
        <Fill>
          <Loading />
        </Fill>
      </>
    )
  }

  const visible = submissions.filter(
    (submission) =>
      (statusFilter == null || submission.status === statusFilter) &&
      `${fullName(submission)} ${submission.email}`
        .toLowerCase()
        .includes(search.toLowerCase()),
  )

  const update = (pks: number[], changes: Partial<Submission>) =>
    setSubmissions(
      submissions.map((submission) =>
        pks.includes(submission.pk)
          ? { ...submission, ...changes }
          : submission,
      ),
    )

  const post = async (path: string, body: object) => {
    const resp = await doApiRequest(`${url}submissions/${path}/?format=json`, {
      method: 'POST',
      body,
    })
    if (!resp.ok) {
      toast.error('Could not save that change. Please try again.')
    }
    return resp.ok
  }

  const onStatus = async (pks: number[], status: ApplicationStatusType) => {
    if (await post('status', { status, submissions: pks })) {
      update(pks, { status })
    }
  }

  const onReason = async (pk: number, reason: string) => {
    if (await post('reason', { submissions: [{ id: pk, reason }] })) {
      update([pk], { reason })
    }
  }

  // the visible responses as rows, with a header row first
  const exportRows = (): string[][] => {
    const asked = answerableQuestions(questions)
    return [
      [
        'First name',
        'Last name',
        'Email',
        'Committee',
        'Status',
        'Reason',
        'Graduation year',
        'Submitted',
        ...asked.map(({ prompt }) => prompt),
      ],
      ...visible.map((submission) => [
        submission.first_name,
        submission.last_name,
        submission.email,
        submission.committee?.name ?? 'General Member',
        STATUS_LABELS[submission.status],
        submission.reason,
        submission.graduation_year ?? '',
        moment(submission.created_at).tz('America/New_York').format('LLL'),
        ...asked.map((question) =>
          answerText(
            submission.responses.find(
              (response) => response.question.id === question.id,
            ),
          ),
        ),
      ]),
    ]
  }

  const downloadCsv = () => {
    const csv = exportRows()
      .map((row) =>
        row
          .map((cell) => `"${String(cell ?? '').replace(/"/g, '""')}"`)
          .join(','),
      )
      .join('\n')
    const link = document.createElement('a')
    link.href = URL.createObjectURL(
      new Blob([csv], { type: 'text/csv;charset=utf-8' }),
    )
    link.download = `${application.name} responses.csv`
    link.click()
    URL.revokeObjectURL(link.href)
  }

  const filters = (
    <Filters>
      <input
        className="input"
        type="text"
        aria-label="Search applicants"
        placeholder="Search"
        value={search}
        onChange={(e) => setSearch(e.target.value)}
      />
      <Select
        aria-label="Filter by status"
        styles={selectCompactStyles}
        components={selectComponents}
        menuPortalTarget={selectMenuPortalTarget}
        menuPosition="fixed"
        isClearable
        placeholder="Any status"
        value={
          statusFilter != null
            ? { value: statusFilter, label: STATUS_LABELS[statusFilter] }
            : null
        }
        options={Object.entries(STATUS_LABELS).map(([status, label]) => ({
          value: Number(status),
          label,
        }))}
        onChange={(option) =>
          setStatusFilter(option ? option.value : undefined)
        }
      />
    </Filters>
  )

  // the results email sits next to the list of applicants
  const shownView = showResults ? 'individual' : view
  const viewLabels = {
    summary: 'Summary',
    individual: `Individual (${submissions.length})`,
  }

  const openApplicant = (pk: number) => {
    setSelectedPk(pk)
    setView('individual')
    onShowResults(false)
  }

  // next to the applicants, so that a missing reason is one click away
  const results = showResults && (
    <ResultsCard
      url={url}
      clubCode={clubCode}
      application={application}
      submissions={submissions}
      onClose={() => {
        onShowResults(false)
        // the button is only shown again after this render
        window.requestAnimationFrame(() => resultsButton.current?.focus())
      }}
      onApplicationChanged={onApplicationChanged}
      onOpenApplicant={(pk) => {
        // it may be hidden by the filters
        setSearch('')
        setStatusFilter(undefined)
        openApplicant(pk)
      }}
      onSent={load}
    />
  )

  const toolbar =
    submissions.length === 0 ? null : (
      <Toolbar>
        <SegmentedControl>
          {(['summary', 'individual'] as const).map((option) => (
            <button
              key={option}
              className={shownView === option ? 'is-active' : ''}
              aria-pressed={shownView === option}
              data-label={viewLabels[option]}
              onClick={() => {
                setView(option)
                onShowResults(false)
              }}
            >
              {viewLabels[option]}
            </button>
          ))}
        </SegmentedControl>
        <div className="actions">
          <AdminGhost type="button" onClick={downloadCsv}>
            <Icon name="download" alt="" /> CSV
          </AdminGhost>
          {/* keeps its space while the card is open, so nothing moves */}
          <AdminPrimary
            ref={resultsButton}
            type="button"
            style={showResults ? { visibility: 'hidden' } : undefined}
            onClick={() => {
              setView('individual')
              onShowResults(true)
            }}
          >
            <Icon name="mail" alt="" /> Send Results
          </AdminPrimary>
        </div>
      </Toolbar>
    )

  if (submissions.length === 0) {
    return (
      <>
        {chrome?.(null)}
        <Fill>
          {results || (
            <Panel className="has-text-centered py-6">
              <h3 className="title is-5">No responses yet</h3>
              <Muted>
                Copy the link at the top of this page to share it. Responses
                show up here as students apply.
              </Muted>
              <div className="mt-4">
                <AdminGhost type="button" onClick={() => onShowResults(true)}>
                  Write the Result Emails
                </AdminGhost>
              </div>
            </Panel>
          )}
        </Fill>
      </>
    )
  }

  return (
    <>
      {chrome?.(toolbar)}
      <Fill>
        {shownView === 'summary' ? (
          <SummaryScroll>
            <SummaryView
              submissions={submissions}
              questions={questions}
              committees={committees}
            />
          </SummaryScroll>
        ) : (
          <Individual
            submissions={visible}
            questions={questions}
            filters={filters}
            results={results}
            selectedPk={selectedPk}
            onSelect={openApplicant}
            onStatus={onStatus}
            onReason={onReason}
          />
        )}
      </Fill>
    </>
  )
}
