import { Field, Form, Formik } from 'formik'
import moment from 'moment'
import { ReactElement, ReactNode, useState } from 'react'
import { toast } from 'react-toastify'
import styled, { keyframes } from 'styled-components'

import { Icon } from '~/components/common'
import { Club } from '~/types'
import { doApiRequest } from '~/utils'

import { DateTimeField, RichTextField, TextField } from '../../FormComponents'
import ModelForm from '../../ModelForm'
import { AdminGhost, AdminPrimary } from '../adminControls'
import { ADMIN_ACCENT, ADMIN_BORDER, ADMIN_NAVY } from '../adminTheme'
import { Muted, WorkspaceApplication } from './shared'

// DRF answers a rejected save with {field: [messages]} or a list of messages
const errorText = (data: any): string =>
  data == null
    ? 'Could not save. Please try again.'
    : Object.values(data).flat().join(' ')

const List = styled.div`
  flex-shrink: 0;
  margin-bottom: 12px;
  border: 1px solid ${ADMIN_BORDER};
  border-radius: 10px;

  > * + * {
    border-top: 1px solid ${ADMIN_BORDER};
  }
`

const StepHead = styled.button`
  display: flex;
  align-items: center;
  gap: 16px;
  width: 100%;
  min-height: 60px;
  padding: 10px 14px;
  border: 0;
  border-radius: 10px;
  background: none;
  color: ${ADMIN_NAVY};
  cursor: pointer;
  font-size: 0.875rem;
  text-align: left;

  &:hover {
    background: #f8f8fb;
  }

  &:focus-visible {
    outline: 2px solid ${ADMIN_ACCENT};
    outline-offset: -2px;
  }

  .text {
    flex: 1;
    min-width: 0;
  }

  .name {
    font-weight: 600;
  }

  .answer {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
`

const appear = keyframes`
  from {
    opacity: 0;
  }
`

const StepBody = styled.div`
  padding: 4px 14px 16px;
  animation: ${appear} 0.15s ease-out;

  @media (prefers-reduced-motion: reduce) {
    animation: none;
  }
`

const SaveBar = styled.div`
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  flex-shrink: 0;
  margin-bottom: 16px;
`

/** Shows its answer while closed, so that the page doubles as a summary. */
const Step = ({
  name,
  answer,
  isOpen,
  onToggle,
  children,
}: {
  name: string
  answer: string
  isOpen: boolean
  onToggle: () => void
  children: ReactNode
}): ReactElement => (
  <div>
    <StepHead type="button" aria-expanded={isOpen} onClick={onToggle}>
      <div className="text">
        <div className="name">{name}</div>
        {!isOpen && (
          <Muted as="div" className="answer">
            {answer}
          </Muted>
        )}
      </div>
      <Icon name={isOpen ? 'chevron-up' : 'chevron-down'} alt="" />
    </StepHead>
    {isOpen && <StepBody>{children}</StepBody>}
  </div>
)

// in the browser's time zone, like the fields themselves
const day = (time: string | Date | null): string =>
  time ? moment(time).format('MMM D, h:mm A') : 'not set'

const hasText = (html?: string | null): boolean =>
  Boolean(html?.replace(/<[^>]*>|&nbsp;/g, '').trim())

type StepName = 'about' | 'dates' | 'emails' | 'extensions'

export default function SettingsTab({
  club,
  application,
  onSaved,
  onOpenResults,
}: {
  club: Club
  application: WorkspaceApplication
  onSaved: () => void
  /** Opens the result emails, which are written next to the responses. */
  onOpenResults: () => void
}): ReactElement {
  const url = `/clubs/${club.code}/applications/${application.id}/`
  const [open, setOpen] = useState<StepName | null>(null)

  const step = (name: StepName) => ({
    isOpen: open === name,
    onToggle: () => setOpen(open === name ? null : name),
  })

  const missingEmails = [
    !hasText(application.acceptance_email) && 'acceptance',
    !hasText(application.rejection_email) && 'rejection',
  ].filter(Boolean)

  return (
    <Formik
      initialValues={{
        name: application.name,
        description: application.description,
        application_start_time: application.application_start_time,
        application_end_time: application.application_end_time,
        result_release_time: application.result_release_time,
      }}
      enableReinitialize
      onSubmit={async (values, { setSubmitting }) => {
        const resp = await doApiRequest(`${url}?format=json`, {
          method: 'PATCH',
          body: values,
        })
        setSubmitting(false)
        if (resp.ok) {
          toast.success('Settings saved.')
          setOpen(null)
          onSaved()
        } else {
          toast.error(errorText(await resp.json().catch(() => null)))
        }
      }}
    >
      {({ dirty, isSubmitting, submitForm, values }) => (
        <>
          <List>
            <Step
              {...step('about')}
              name="Name and description"
              answer={[
                values.name || 'No name yet',
                !hasText(values.description) && 'no description',
              ]
                .filter(Boolean)
                .join(' · ')}
            >
              <Form>
                <Field name="name" as={TextField} label="Name" />
                <Field
                  name="description"
                  as={RichTextField}
                  helpText="Shown at the top of the application."
                />
              </Form>
            </Step>
            <Step
              {...step('dates')}
              name="Dates"
              answer={`Opens ${day(values.application_start_time)} · Closes ${day(values.application_end_time)} · Decisions by ${day(values.result_release_time)}`}
            >
              <Form>
                <div className="columns">
                  {[
                    ['application_start_time', 'Opens'],
                    ['application_end_time', 'Closes'],
                    ['result_release_time', 'Decisions released by'],
                  ].map(([name, label]) => (
                    <div className="column" key={name}>
                      <Field
                        name={name}
                        as={DateTimeField}
                        label={label}
                        required
                      />
                    </div>
                  ))}
                </div>
              </Form>
            </Step>
            <Step
              {...step('emails')}
              name="Result emails"
              answer={
                missingEmails.length === 0
                  ? 'Acceptance and rejection emails written'
                  : `No ${missingEmails.join(' or ')} email yet`
              }
            >
              <p className="mb-3">
                Write, review and send these next to the applicants who will get
                them.
              </p>
              <AdminGhost type="button" onClick={onOpenResults}>
                <Icon name="mail" alt="" /> Open in Responses
              </AdminGhost>
            </Step>
            <Step
              {...step('extensions')}
              name="Extensions"
              answer="Give individual applicants more time"
            >
              <ModelForm
                key={application.id}
                baseUrl={`${url}extensions/`}
                fields={
                  <>
                    <Field
                      name="username"
                      as={TextField}
                      required
                      helpText="The applicant's PennKey."
                    />
                    <Field name="end_time" as={DateTimeField} required />
                  </>
                }
                tableFields={[
                  { name: 'first_name', label: 'First name' },
                  { name: 'last_name', label: 'Last name' },
                  { name: 'username', label: 'PennKey' },
                  { name: 'end_time', label: 'Extended until' },
                ]}
                confirmDeletion
                noun="Extension"
              />
            </Step>
          </List>
          <SaveBar>
            <AdminPrimary
              type="button"
              disabled={!dirty || isSubmitting}
              onClick={submitForm}
            >
              {isSubmitting ? 'Saving…' : 'Save Settings'}
            </AdminPrimary>
            <Muted role="status">
              {dirty
                ? 'You have unsaved changes.'
                : missingEmails.length > 0
                  ? `Still to write: ${missingEmails.join(' and ')} email.`
                  : 'Everything is saved.'}
            </Muted>
          </SaveBar>
        </>
      )}
    </Formik>
  )
}
