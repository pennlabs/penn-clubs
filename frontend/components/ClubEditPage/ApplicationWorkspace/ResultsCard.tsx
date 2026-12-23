import { Field, Form, Formik, FormikProps } from 'formik'
import Link from 'next/link'
import { ReactElement, useEffect, useRef, useState } from 'react'
import { toast } from 'react-toastify'
import styled from 'styled-components'

import { Icon } from '~/components/common'
import { ApplicationStatusType } from '~/types'
import { doApiRequest } from '~/utils'

import { ApplicationUpdateTextField } from '../../FormComponents'
import { ADMIN_BORDER, ADMIN_MUTED } from '../adminTheme'
import { IconButton } from '../EventEditor'
import { Tab, Tabs } from '../EventsCard'
import {
  HideFeedback,
  SideCard,
  SideCardBody,
  SideCardFooter,
  SideCardHeader,
} from '../SideCard'
import { fullName, Submission, WorkspaceApplication } from './shared'

export type ResultKind = 'acceptance' | 'rejection'

type EmailTexts = { acceptance_email: string; rejection_email: string }

const isAccepted = ({ status }: Submission) =>
  status === ApplicationStatusType.Accepted

const plural = (count: number, noun: string) =>
  `${count} ${noun}${count === 1 ? '' : 's'}`

/** The email as the server fills it in for one applicant. */
const fillIn = (template: string, submission: Submission) => {
  const details: Record<string, string> = {
    name: submission.first_name ?? '',
    committee: submission.committee?.name ?? '',
    reason: submission.reason ?? '',
  }
  return template.replace(/{{\s*(\w+)\s*}}/g, (_, key) => details[key] ?? '')
}

/** Who the server would email, and why it would skip the others. */
const sortRecipients = (
  submissions: Submission[],
  kind: ResultKind,
  resend: boolean,
) => {
  const group = submissions.filter(
    (submission) =>
      submission.status !== ApplicationStatusType.Pending &&
      isAccepted(submission) === (kind === 'acceptance'),
  )
  const isReady = ({ reason, email }: Submission) => Boolean(reason && email)
  const isDone = ({ notified }: Submission) => notified && !resend
  return {
    recipients: group.filter((one) => isReady(one) && !isDone(one)),
    needsReason: group.filter((one) => !isReady(one) && !isDone(one)),
    alreadySent: group.filter(({ notified }) => notified).length,
    pending: submissions.filter(
      ({ status }) => status === ApplicationStatusType.Pending,
    ).length,
  }
}

const Preview = styled.iframe`
  display: block;
  width: 100%;
  height: 180px;
  margin: 4px 0 16px;
  border: 1px solid ${ADMIN_BORDER};
  border-radius: 6px;
  background: white;
`

const Person = styled.div`
  display: flex;
  align-items: center;
  gap: 4px;

  p {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  b {
    color: inherit;
    font-weight: 600;
  }

  span {
    color: ${ADMIN_MUTED};
    font-variant-numeric: tabular-nums;
  }

  > :last-child {
    margin-right: -10px;
  }
`

const LeftOut = styled.div`
  padding-top: 14px;
  border-top: 1px solid ${ADMIN_BORDER};

  h3 {
    margin-bottom: 4px;
    font-weight: 600;
  }

  li {
    padding: 2px 0;
  }

  button {
    padding: 0;
    border: 0;
    background: none;
    color: inherit;
    cursor: pointer;
    font-size: inherit;
    text-decoration: underline;
    text-underline-offset: 2px;
  }
`

/**
 * The acceptance or rejection email: write it, see it filled in for the people
 * who will get it, then send it. The text is saved with the application.
 */
export default function ResultsCard({
  url,
  clubCode,
  application,
  submissions,
  onClose,
  onApplicationChanged,
  onOpenApplicant,
  onSent,
}: {
  url: string
  clubCode: string
  application: WorkspaceApplication
  submissions: Submission[]
  onClose: () => void
  onApplicationChanged: () => void
  onOpenApplicant: (pk: number) => void
  onSent: () => Promise<void>
}): ReactElement {
  const [kind, setKind] = useState<ResultKind>('acceptance')
  const [step, setStep] = useState<'write' | 'review' | 'sent'>('write')
  const [resend, setResend] = useState(false)
  const [position, setPosition] = useState(0)
  const [busy, setBusy] = useState(false)
  const [sentCount, setSentCount] = useState(0)
  const [saved, setSaved] = useState<EmailTexts>({
    acceptance_email: application.acceptance_email ?? '',
    rejection_email: application.rejection_email ?? '',
  })
  const card = useRef<HTMLElement>(null)
  const formik = useRef<FormikProps<EmailTexts>>(null)

  useEffect(() => {
    card.current?.focus({ preventScroll: true })
  }, [step])

  const { recipients, needsReason, alreadySent, pending } = sortRecipients(
    submissions,
    kind,
    resend,
  )
  const index = Math.min(position, Math.max(recipients.length - 1, 0))
  const person = recipients[index]
  const isAcceptance = kind === 'acceptance'
  const group = isAcceptance ? 'accepted' : 'rejected'
  const field = isAcceptance ? 'acceptance_email' : 'rejection_email'

  const save = async (values: EmailTexts): Promise<boolean> => {
    if (
      values.acceptance_email === saved.acceptance_email &&
      values.rejection_email === saved.rejection_email
    ) {
      return true
    }
    const resp = await doApiRequest(`${url}?format=json`, {
      method: 'PATCH',
      body: values,
    })
    if (!resp.ok) {
      toast.error('Could not save this email. Please try again.')
      return false
    }
    setSaved(values)
    onApplicationChanged()
    return true
  }

  const review = async (values: EmailTexts) => {
    if (await save(values)) {
      setPosition(0)
      setStep('review')
    }
  }

  // closing keeps what was written
  const close = async () => {
    const values = formik.current?.values
    if (!busy && (values == null || (await save(values)))) {
      onClose()
    }
  }

  const send = async () => {
    setBusy(true)
    const count = recipients.length
    try {
      const resp = await doApiRequest(`${url}send_emails/?format=json`, {
        method: 'POST',
        body: {
          // eslint-disable-next-line camelcase
          email_type: { id: kind },
          dry_run: false,
          allow_resend: resend,
        },
      })
      if (!resp.ok) {
        toast.error('Could not send these emails. Please try again.')
        return
      }
      setSentCount(count)
      setResend(false)
      setStep('sent')
      await onSent()
    } finally {
      setBusy(false)
    }
  }

  return (
    <SideCard
      ref={card}
      tabIndex={-1}
      aria-label={isAcceptance ? 'Acceptance email' : 'Rejection email'}
      onKeyDown={(event) => {
        if (
          event.key === 'Escape' &&
          !event.defaultPrevented &&
          // the sample email opens on top of the card
          !(event.target as HTMLElement).closest('.modal')
        ) {
          close()
        }
      }}
    >
      <HideFeedback />
      <SideCardHeader>
        <div>
          <h2>{isAcceptance ? 'Acceptance Email' : 'Rejection Email'}</h2>
          {step !== 'sent' && (
            <p>
              {recipients.length === 0
                ? `No ${group} applicants are ready to email`
                : `To ${plural(recipients.length, `${group} applicant`)}`}
            </p>
          )}
        </div>
        <IconButton
          type="button"
          title="Close"
          aria-label="Close"
          onClick={close}
        >
          <Icon name="x" alt="" />
        </IconButton>
      </SideCardHeader>

      {step === 'write' && (
        <Formik innerRef={formik} initialValues={saved} onSubmit={review}>
          {({ isSubmitting, values }) => (
            <Form
              style={{
                display: 'flex',
                flex: 1,
                flexDirection: 'column',
                minHeight: 0,
              }}
            >
              <SideCardBody>
                <Tabs style={{ marginBottom: 16 }}>
                  {(['acceptance', 'rejection'] as const).map((option) => {
                    const label =
                      option === 'acceptance' ? 'Accepted' : 'Rejected'
                    return (
                      <Tab
                        key={option}
                        type="button"
                        aria-pressed={kind === option}
                        data-label={label}
                        $active={kind === option}
                        onClick={() => setKind(option)}
                      >
                        {label}
                      </Tab>
                    )
                  })}
                </Tabs>
                <Field
                  key={field}
                  name={field}
                  as={ApplicationUpdateTextField}
                  label="Email"
                  helpText="{{ name }}, {{ committee }} and {{ reason }} are filled in for each person."
                />
              </SideCardBody>
              <SideCardFooter>
                <button
                  type="submit"
                  className="button is-primary"
                  disabled={isSubmitting || !values[field]?.trim()}
                >
                  {isSubmitting ? 'Saving...' : 'Review'}
                </button>
              </SideCardFooter>
            </Form>
          )}
        </Formik>
      )}

      {step === 'review' && (
        <>
          <SideCardBody>
            {person && (
              <>
                <Person>
                  <p>
                    <b>{fullName(person)}</b>{' '}
                    <span>
                      {index + 1} of {recipients.length}
                    </span>
                  </p>
                  <IconButton
                    type="button"
                    title="Previous applicant"
                    aria-label="Previous applicant"
                    disabled={index === 0}
                    onClick={() => setPosition(index - 1)}
                  >
                    <Icon name="chevron-left" alt="" />
                  </IconButton>
                  <IconButton
                    type="button"
                    title="Next applicant"
                    aria-label="Next applicant"
                    disabled={index === recipients.length - 1}
                    onClick={() => setPosition(index + 1)}
                  >
                    <Icon name="chevron-right" alt="" />
                  </IconButton>
                </Person>
                {/* sandboxed, since the email is HTML that someone wrote */}
                <Preview
                  title={`Email to ${fullName(person)}`}
                  sandbox=""
                  srcDoc={`<style>body{margin:12px 14px;color:#1f2049;font:14px/1.5 Inter,system-ui,sans-serif;overflow-wrap:anywhere}p{margin:0 0 12px}</style>${fillIn(saved[field], person)}`}
                />
              </>
            )}
            {alreadySent > 0 && (
              <label className="checkbox mb-4">
                <input
                  type="checkbox"
                  checked={resend}
                  onChange={(event) => {
                    setResend(event.target.checked)
                    setPosition(0)
                  }}
                />
                Also email the {alreadySent} who already got one
              </label>
            )}
            {(needsReason.length > 0 || pending > 0) && (
              <LeftOut>
                <h3>Will not get it</h3>
                <ul>
                  {needsReason.map((one) => (
                    <li key={one.pk}>
                      <button
                        type="button"
                        onClick={() => onOpenApplicant(one.pk)}
                      >
                        {fullName(one)}
                      </button>
                      : needs a reason
                    </li>
                  ))}
                  {pending > 0 && (
                    <li>
                      {plural(pending, 'applicant')} without a decision yet
                    </li>
                  )}
                </ul>
              </LeftOut>
            )}
          </SideCardBody>
          <SideCardFooter>
            <button
              type="button"
              className="button is-primary"
              disabled={busy || recipients.length === 0}
              onClick={send}
            >
              {busy
                ? 'Sending...'
                : recipients.length === 0
                  ? 'No One to Email'
                  : `Send ${plural(recipients.length, `${isAcceptance ? 'Acceptance' : 'Rejection'} Email`)}`}
            </button>
            <button
              type="button"
              className="button"
              disabled={busy}
              onClick={() => setStep('write')}
            >
              Edit
            </button>
          </SideCardFooter>
        </>
      )}

      {step === 'sent' && (
        <>
          <SideCardBody role="status">
            <p>
              <Icon name="check" alt="" /> Sent{' '}
              {plural(sentCount, `${kind} email`)}.
            </p>
            {isAcceptance && (
              <p className="mt-3">
                Each person was also invited to join the club. Invites last 5
                days.{' '}
                <Link
                  shallow
                  href={`/club/${clubCode}/edit/member?view=pending`}
                >
                  See pending invites
                </Link>
              </p>
            )}
          </SideCardBody>
          <SideCardFooter>
            <button type="button" className="button" onClick={onClose}>
              Done
            </button>
          </SideCardFooter>
        </>
      )}
    </SideCard>
  )
}
