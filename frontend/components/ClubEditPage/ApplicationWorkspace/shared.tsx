import moment from 'moment-timezone'
import styled from 'styled-components'

import { CLUBS_GREY } from '~/constants'
import {
  Application,
  ApplicationQuestion,
  ApplicationQuestionType,
  ApplicationResponse,
  ApplicationStatusType,
  ApplicationSubmission,
} from '~/types'

import { ADMIN_INPUT_BORDER, ADMIN_MUTED, ADMIN_NAVY } from '../adminTheme'

export type WorkspaceApplication = Application & {
  active?: boolean
  cycle?: string
}

// a submission as the officer submissions endpoint returns it
export type Submission = Omit<ApplicationSubmission, 'status' | 'committee'> & {
  status: ApplicationStatusType
  committee: { name: string } | null
}

export const fullName = (submission: Submission) =>
  `${submission.first_name} ${submission.last_name}`.trim() || submission.email

export const STATUS_LABELS: { [status: number]: string } = {
  [ApplicationStatusType.Pending]: 'Pending',
  [ApplicationStatusType.Accepted]: 'Accepted',
  [ApplicationStatusType.RejectedWritten]: 'Rejected (written)',
  [ApplicationStatusType.RejectedInterview]: 'Rejected (interview)',
}

// status colors carry a text label, so they never stand alone
const STATUS_COLORS: { [status: number]: [string, string] } = {
  [ApplicationStatusType.Pending]: ['#f1f2f4', CLUBS_GREY],
  [ApplicationStatusType.Accepted]: ['#e3f5e8', '#1e6b35'],
  [ApplicationStatusType.RejectedWritten]: ['#fde8e8', '#a32020'],
  [ApplicationStatusType.RejectedInterview]: ['#fde8e8', '#a32020'],
}

export const Pill = styled.span<{ $status?: number }>`
  display: inline-block;
  padding: 1px 8px;
  border-radius: 6px;
  font-size: 0.75rem;
  font-weight: 600;
  white-space: nowrap;
  background-color: ${({ $status }) =>
    STATUS_COLORS[$status ?? ApplicationStatusType.Pending][0]};
  color: ${({ $status }) =>
    STATUS_COLORS[$status ?? ApplicationStatusType.Pending][1]};
`

export const Panel = styled.div`
  background: transparent;
  border: 0;
  border-radius: 0;
  padding: 0;
  margin-bottom: 16px;
`

export const Muted = styled.span`
  color: ${ADMIN_MUTED};
  font-size: 0.875rem;
  font-variant-numeric: tabular-nums;
`

// each button needs its text in data-label too
export const SegmentedControl = styled.div`
  display: inline-flex;
  flex-shrink: 0;
  overflow: hidden;
  border: 1px solid ${ADMIN_INPUT_BORDER};
  border-radius: 6px;
  background: #fff;

  button {
    border: none;
    background: #fff;
    height: 36px;
    padding: 0 14px;
    cursor: pointer;
    font-size: 0.875rem;
    font-variant-numeric: tabular-nums;
    color: ${ADMIN_NAVY};
  }

  button + button {
    border-left: 1px solid ${ADMIN_INPUT_BORDER};
  }

  button:hover {
    background: #f5f5f8;
  }

  button.is-active {
    background: #e3e5fd;
    font-weight: 600;
  }

  /* bold text is wider, so its width is always reserved */
  button::after {
    content: attr(data-label);
    display: block;
    height: 0;
    overflow: hidden;
    font-weight: 600;
    visibility: hidden;
  }
`

// whether the application is open now, hasn't opened yet, or has closed
export function applicationState(application: Application): {
  label: string
  detail: string
  tone: ApplicationStatusType
} {
  const now = moment()
  const start = moment(application.application_start_time)
  const end = moment(application.application_end_time)
  const format = (time: moment.Moment) =>
    time.tz('America/New_York').format('MMM D [at] h:mm A')
  if (now.isBefore(start)) {
    return {
      label: 'Scheduled',
      detail: `Opens ${format(start)}`,
      tone: ApplicationStatusType.Pending,
    }
  }
  if (now.isAfter(end)) {
    return {
      label: 'Closed',
      detail: `Closed ${format(end)}`,
      tone: ApplicationStatusType.RejectedWritten,
    }
  }
  return {
    label: 'Open',
    detail: `Closes ${format(end)}`,
    tone: ApplicationStatusType.Accepted,
  }
}

// the answer to a question as plain text
export function answerText(response: ApplicationResponse | undefined): string {
  if (response == null) {
    return ''
  }
  if (response.multiple_choice != null) {
    return response.multiple_choice.value
  }
  return response.text ?? ''
}

// questions applicants answer, in the order they see them
export const answerableQuestions = (questions: ApplicationQuestion[]) =>
  questions.filter(
    (question) => question.question_type !== ApplicationQuestionType.InfoText,
  )
