import { Field, Form, Formik, FormikProps, useFormikContext } from 'formik'
import moment from 'moment'
import { ReactElement, useEffect, useRef, useState } from 'react'
import { toast } from 'react-toastify'
import styled, { createGlobalStyle, keyframes } from 'styled-components'

import { MD, mediaMaxWidth } from '../../constants'
import { Club, ClubEvent, ClubEventType, EventShowing } from '../../types'
import { doApiRequest, formatResponse } from '../../utils'
import { FAIR_NAME, OBJECT_EVENT_TYPES } from '../../utils/branding'
import { Icon } from '../common'
import EventModal from '../EventPage/EventModal'
import {
  CheckboxField,
  DateTimeField,
  FileField,
  FormStyle,
  RichTextField,
  SelectField,
  TextField,
} from '../FormComponents'
import {
  ADMIN_ACCENT,
  ADMIN_BORDER,
  ADMIN_NAVY,
  THIN_SCROLLBAR,
} from './adminTheme'
import { useConfirm } from './ConfirmDialog'

export const EVENT_TYPES = [
  { value: ClubEventType.RECRUITMENT, label: 'Recruitment' },
  { value: ClubEventType.GBM, label: 'General Body Meeting (GBM)' },
  { value: ClubEventType.SOCIAL, label: 'Social' },
  { value: ClubEventType.CAREER, label: 'Career' },
  { value: ClubEventType.SPEAKER, label: 'Speaker Event' },
  { value: ClubEventType.FAIR, label: `${FAIR_NAME} Fair` },
  { value: ClubEventType.OTHER, label: 'Other' },
].filter(({ value }) => OBJECT_EVENT_TYPES.has(value))

const REPEAT_OPTIONS = [
  { value: 0, label: 'Does not repeat' },
  { value: 1, label: 'Every day' },
  { value: 7, label: 'Every week' },
  { value: 14, label: 'Every 2 weeks' },
  { value: 28, label: 'Every 4 weeks' },
]

const EDITOR_WIDTH = 540

// what time a new event starts, until another time is picked
const DEFAULT_HOUR = 18

type DateValue = Date | string | null

type EventDate = {
  id?: number
  start_time: DateValue
  end_time: DateValue
  location: string
  location_visible_to_public: boolean
  ticket_drop_time: DateValue
  ticket_order_limit: number | ''
  ticketed?: boolean
}

export type EventValues = {
  id?: number
  name: string
  type: ClubEventType | null
  description: string
  url: string
  image: File | string | null
  dates: EventDate[]
  // number of days between dates, or zero for a single date
  repeat: number
  repeat_until: DateValue
}

const emptyDate = (from?: EventDate): EventDate => ({
  start_time: null,
  end_time: null,
  location: from?.location ?? '',
  location_visible_to_public: from?.location_visible_to_public ?? false,
  ticket_drop_time: null,
  ticket_order_limit: 10,
})

export const emptyEvent = (): EventValues => ({
  name: '',
  type: null,
  description: '',
  url: '',
  image: null,
  dates: [emptyDate()],
  repeat: 0,
  repeat_until: null,
})

const toEventDate = (showing: EventShowing): EventDate => ({
  id: showing.id,
  start_time: showing.start_time,
  end_time: showing.end_time,
  location: showing.location ?? '',
  location_visible_to_public: showing.location_visible_to_public ?? false,
  ticket_drop_time: showing.ticket_drop_time ?? null,
  ticket_order_limit: showing.ticket_order_limit ?? '',
  ticketed: showing.ticketed,
})

export const toEventValues = (event: ClubEvent): EventValues => ({
  ...emptyEvent(),
  id: event.id,
  name: event.name,
  type: event.type,
  description: event.description ?? '',
  url: event.url ?? '',
  image: event.image_url,
  dates: [...(event.showings ?? [])]
    .sort((a, b) => moment(a.start_time).diff(b.start_time))
    .map(toEventDate),
})

/** Copy everything but the dates and the image, which can't be reused. */
export const duplicateEvent = (event: ClubEvent): EventValues => {
  const { id: _id, ...values } = toEventValues(event)
  return { ...values, image: null, dates: [emptyDate(values.dates[0])] }
}

export const fadeInFromRight = keyframes`
  from {
    opacity: 0;
    transform: translateX(16px);
  }
`

const Panel = styled.aside`
  position: fixed;
  /* a card next to the list, below the site header */
  top: 84px;
  right: calc(24px + var(--admin-gutter, 0px));
  bottom: 16px;
  z-index: 1001;
  width: ${EDITOR_WIDTH}px;
  max-width: 100%;
  background: white;
  border: 1px solid ${ADMIN_BORDER};
  border-radius: 10px;
  color: ${ADMIN_NAVY};
  animation: ${fadeInFromRight} 0.2s ease-out;

  &:focus {
    outline: none;
  }

  @media (prefers-reduced-motion: reduce) {
    animation: none;
  }

  form {
    display: flex;
    flex-direction: column;
    height: 100%;
  }

  /* keep the times next to the calendar instead of below it */
  .react-datepicker {
    display: flex;
    width: max-content;
  }

  /* fill the screen on phones */
  ${mediaMaxWidth(MD)} {
    inset: 0;
    width: 100%;
    border: 0;
    border-radius: 0;
  }
`

const PageStyle = createGlobalStyle`
  /* make room for the card next to the list when both fit */
  @media (min-width: 1200px) {
    #club-edit-content {
      padding-right: calc(${EDITOR_WIDTH + 40}px + var(--admin-gutter, 0px));
    }
  }

  /* the feedback button would stick out from behind the card */
  a[title='Feedback'] {
    display: none !important;
  }
`

const PanelHeader = styled.div`
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px 20px 6px;

  h2 {
    flex: 1;
    min-width: 0;
    margin: 0;
    overflow: hidden;
    font-size: 1.125rem;
    font-weight: 600;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
`

const PanelBody = styled.div`
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
  ${THIN_SCROLLBAR}
  padding: 8px 20px 24px;
`

const PanelFooter = styled.div`
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 12px 20px;
  border-top: 1px solid ${ADMIN_BORDER};
`

export const IconButton = styled.button<{ $danger?: boolean }>`
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  width: 36px;
  height: 36px;
  padding: 0;
  border: 0;
  border-radius: 6px;
  background: transparent;
  cursor: pointer;

  /* some of these are links, which would be blue */
  && {
    color: ${({ $danger }) => ($danger ? '#b3202a' : ADMIN_NAVY)};
  }

  &:hover {
    background: ${({ $danger }) => ($danger ? '#fdeaea' : '#eeeef3')};
  }

  &:disabled {
    background: transparent;
    cursor: default;
    opacity: 0.3;
  }
`

const Pair = styled.div`
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 12px;
  margin-bottom: 12px;

  .field {
    margin-bottom: 0 !important;
  }

  .react-datepicker-wrapper {
    width: 100%;
  }
`

const Section = styled.div`
  margin-bottom: 12px;
  padding: 12px;
  border: 1px solid ${ADMIN_BORDER};
  border-radius: 10px;
`

const TextButton = styled.button`
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 32px;
  padding: 0;
  border: 0;
  background: transparent;
  color: ${ADMIN_ACCENT};
  font-size: 0.875rem;
  cursor: pointer;
`

const DateSummary = styled.button`
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex: 1;
  min-width: 0;
  min-height: 40px;
  padding: 8px 12px;
  border: 1px solid ${ADMIN_BORDER};
  border-radius: 10px;
  background: white;
  color: ${ADMIN_NAVY};
  font-size: 0.875rem;
  text-align: left;
  cursor: pointer;

  &:hover {
    border-color: ${ADMIN_ACCENT};
  }
`

const DateRow = styled.div`
  display: flex;
  align-items: center;
  gap: 4px;
  margin-bottom: 8px;
`

const Notice = styled.p`
  margin-bottom: 12px;
  padding: 8px 12px;
  border-radius: 6px;
  background: #fdf3d8;
  font-size: 0.875rem;
`

const Problem = styled(Notice)`
  background: #fdeaea;
  color: #b3202a;
`

const getTicketsUrl = (eventId: number, dateId: number): string =>
  `/events/${eventId}/tickets/${dateId}/?action=create`

const formatDate = (date: EventDate): string => {
  if (!date.start_time) {
    return 'New date'
  }
  const start = moment(date.start_time).format('ddd, MMM D, h:mma')
  return date.location ? `${start} · ${date.location}` : start
}

const EventDateFields = ({
  index,
  eventId,
}: {
  index: number
  eventId?: number
}): ReactElement<any> => {
  const { values, setFieldValue } = useFormikContext<EventValues>()
  const date = values.dates[index]
  const prefix = `dates.${index}`
  const previousStart = useRef<DateValue>(date.start_time)

  // keep the length of the event when its start moves, starting at an hour
  useEffect(() => {
    const oldStart = previousStart.current
    previousStart.current = date.start_time
    if (!date.start_time || moment(date.start_time).isSame(oldStart)) {
      return
    }
    // the calendar picks midnight, which is rarely when an event starts
    if (!oldStart && moment(date.start_time).format('HH:mm') === '00:00') {
      setFieldValue(
        `${prefix}.start_time`,
        moment(date.start_time).hour(DEFAULT_HOUR).toDate(),
      )
      previousStart.current = null
      return
    }
    const length =
      oldStart && date.end_time ? moment(date.end_time).diff(oldStart) : 0
    setFieldValue(
      `${prefix}.end_time`,
      moment(date.start_time)
        .add(length > 0 ? length : 60 * 60 * 1000, 'ms')
        .toDate(),
    )
  }, [date.start_time])

  return (
    <>
      <Pair>
        <Field
          name={`${prefix}.start_time`}
          id={`${prefix}.start_time`}
          label="Starts"
          required
          placeholder="Pick a date and time"
          as={DateTimeField}
          timeIntervals={15}
          dateFormat="MMM d, yyyy h:mm aa"
          autoComplete="off"
        />
        <Field
          name={`${prefix}.end_time`}
          id={`${prefix}.end_time`}
          label="Ends"
          required
          placeholder="One hour later"
          as={DateTimeField}
          timeIntervals={15}
          dateFormat="MMM d, yyyy h:mm aa"
          autoComplete="off"
        />
      </Pair>
      <Field
        name={`${prefix}.location`}
        id={`${prefix}.location`}
        label="Location"
        placeholder="Where will it take place?"
        as={TextField}
      />
      <Field
        name={`${prefix}.location_visible_to_public`}
        label="Show the location to people who are not signed in"
        noLabel
        as={CheckboxField}
      />
      {eventId != null && date.id != null && (
        <>
          {date.ticketed && (
            <Pair>
              <Field
                name={`${prefix}.ticket_drop_time`}
                id={`${prefix}.ticket_drop_time`}
                label="Tickets available from"
                placeholder="Right away"
                as={DateTimeField}
                timeIntervals={15}
                dateFormat="MMM d, yyyy h:mm aa"
                autoComplete="off"
              />
              <Field
                name={`${prefix}.ticket_order_limit`}
                id={`${prefix}.ticket_order_limit`}
                label="Tickets per order"
                type="number"
                min="1"
                as={TextField}
              />
            </Pair>
          )}
          <a
            href={getTicketsUrl(eventId, date.id)}
            target="_blank"
            rel="noreferrer"
          >
            <Icon name="credit-card" alt="" />{' '}
            {date.ticketed ? 'Manage tickets' : 'Add tickets'}
          </a>
        </>
      )}
    </>
  )
}

const EditorFields = ({ club }: { club: Club }): ReactElement<any> => {
  const {
    values,
    initialValues,
    setFieldValue,
    status,
    setStatus,
    submitCount,
  } = useFormikContext<EventValues>()
  const revealedFor = useRef<number>(0)
  const [openDate, setOpenDate] = useState<number | null>(
    values.dates.length === 1 ? 0 : null,
  )
  const [showMore, setShowMore] = useState<boolean>(
    Boolean(initialValues.url || initialValues.image),
  )
  const [showPreview, setShowPreview] = useState<boolean>(false)

  // reveal the first field with a problem
  useEffect(() => {
    const name = Object.keys(status ?? {}).find((key) => key !== 'form')
    if (!name || revealedFor.current === submitCount) {
      return
    }
    revealedFor.current = submitCount
    const date = /^dates\.(\d+)/.exec(name)
    if (date) {
      setOpenDate(Number(date[1]))
    }
    if (name === 'url' || name === 'image') {
      setShowMore(true)
    }
    setTimeout(() =>
      document
        .querySelector(`#event-editor [data-field-name="${name}"]`)
        ?.scrollIntoView({ block: 'center' }),
    )
  }, [status])

  // stop complaining about a field as soon as it is fixed
  useEffect(() => {
    if (!status || status.form) {
      return
    }
    const problems = findProblems(values)
    setStatus(
      Object.fromEntries(
        Object.keys(status)
          .filter((name) => name in problems)
          .map((name) => [name, problems[name]]),
      ),
    )
  }, [values])

  const isNew = values.id == null

  return (
    <>
      {status?.form && <Problem role="alert">{status.form}</Problem>}
      <Field name="name" id="name" as={TextField} required autoComplete="off" />
      {values.dates.length === 1 ? (
        <EventDateFields index={0} eventId={values.id} />
      ) : (
        values.dates.map((date, index) =>
          openDate === index ? (
            <Section key={date.id ?? `new-${index}`}>
              <EventDateFields index={index} eventId={values.id} />
              {date.id == null && (
                <TextButton
                  type="button"
                  onClick={() => {
                    setFieldValue(
                      'dates',
                      values.dates.filter((_, other) => other !== index),
                    )
                    setOpenDate(values.dates.length === 2 ? 0 : null)
                  }}
                >
                  Remove this date
                </TextButton>
              )}
            </Section>
          ) : (
            <DateRow key={date.id ?? `new-${index}`}>
              <DateSummary type="button" onClick={() => setOpenDate(index)}>
                {formatDate(date)}
                <Icon name="edit" alt="Edit date" />
              </DateSummary>
              {values.id != null && date.id != null && (
                <IconButton
                  as="a"
                  href={getTicketsUrl(values.id, date.id)}
                  target="_blank"
                  rel="noreferrer"
                  title={date.ticketed ? 'Manage tickets' : 'Add tickets'}
                  aria-label={`${date.ticketed ? 'Manage' : 'Add'} tickets for ${formatDate(date)}`}
                >
                  <Icon name="credit-card" alt="" />
                </IconButton>
              )}
            </DateRow>
          ),
        )
      )}
      {values.repeat === 0 && (
        <div className="mb-3">
          <TextButton
            type="button"
            onClick={() => {
              setFieldValue('dates', [
                ...values.dates,
                emptyDate(values.dates[values.dates.length - 1]),
              ])
              setOpenDate(values.dates.length)
            }}
          >
            <Icon name="plus" alt="" /> Add another date
          </TextButton>
        </div>
      )}
      {isNew && values.dates.length === 1 && (
        <Pair>
          <Field
            name="repeat"
            label="Repeats"
            as={SelectField}
            choices={REPEAT_OPTIONS}
            serialize={({ value }) => value}
            isMulti={false}
            valueDeserialize={(val) =>
              REPEAT_OPTIONS.find(({ value }) => value === val)
            }
          />
          {values.repeat > 0 && (
            <Field
              name="repeat_until"
              id="repeat_until"
              label="Until"
              required
              placeholder="Last possible day"
              as={DateTimeField}
              showTimeSelect={false}
              dateFormat="MMM d, yyyy"
              autoComplete="off"
            />
          )}
        </Pair>
      )}
      <Field
        name="type"
        as={SelectField}
        required
        choices={EVENT_TYPES}
        serialize={({ value }) => value}
        isMulti={false}
        valueDeserialize={(val) => EVENT_TYPES.find((x) => x.value === val)}
      />
      <Field
        name="description"
        placeholder="What should people know before they come?"
        as={RichTextField}
      />
      {showMore ? (
        <>
          <Field
            name="url"
            id="url"
            as={TextField}
            type="url"
            label="Meeting Link"
            placeholder="https://"
          />
          <Field
            name="image"
            as={FileField}
            isImage
            noLabel
            accept="image/*"
            fileRow={{ title: 'Image', note: 'Shown at the top of the event' }}
          />
        </>
      ) : (
        <div>
          <TextButton type="button" onClick={() => setShowMore(true)}>
            <Icon name="plus" alt="" /> Add a meeting link or image
          </TextButton>
        </div>
      )}
      <div>
        <TextButton
          type="button"
          aria-expanded={showPreview}
          onClick={() => setShowPreview(!showPreview)}
        >
          <Icon name="eye" alt="" /> {showPreview ? 'Hide' : 'Show'} preview
        </TextButton>
      </div>
      {showPreview && <EventPreview club={club} values={values} />}
    </>
  )
}

const EventPreview = ({
  club,
  values,
}: {
  club: Club
  values: EventValues
}): ReactElement<any> => {
  const [imageUrl, setImageUrl] = useState<string | null>(null)

  useEffect(() => {
    if (!(values.image instanceof File)) {
      setImageUrl(values.image)
      return
    }
    const url = URL.createObjectURL(values.image)
    setImageUrl(url)
    return () => URL.revokeObjectURL(url)
  }, [values.image])

  const toString = (time: DateValue) => (time ? moment(time).format() : '')

  return (
    <Section>
      <EventModal
        event={
          {
            ...values,
            club: club.code,
            club_name: club.name,
            image_url: imageUrl,
            large_image_url: imageUrl,
          } as unknown as ClubEvent
        }
        start_time={toString(values.dates[0]?.start_time)}
        end_time={toString(values.dates[0]?.end_time)}
      />
    </Section>
  )
}

const findProblems = (values: EventValues): { [name: string]: string } => {
  const problems: { [name: string]: string } = {}
  if (!values.name.trim()) {
    problems.name = 'Give your event a name.'
  }
  values.dates.forEach((date, index) => {
    if (!date.start_time) {
      problems[`dates.${index}.start_time`] = 'Pick when it starts.'
    }
    if (!date.end_time) {
      problems[`dates.${index}.end_time`] = 'Pick when it ends.'
    } else if (
      date.start_time &&
      !moment(date.end_time).isAfter(date.start_time)
    ) {
      problems[`dates.${index}.end_time`] = 'This must be after the start.'
    }
  })
  if (values.repeat > 0) {
    if (!values.repeat_until) {
      problems.repeat_until = 'Pick when it stops repeating.'
    } else if (
      moment(values.repeat_until)
        .endOf('day')
        .isBefore(values.dates[0].start_time)
    ) {
      problems.repeat_until = 'This must be after the first date.'
    }
  }
  if (values.type == null) {
    problems.type = 'Pick a type.'
  }
  return problems
}

const request = async (path: string, method: string, body: any) => {
  const resp = await doApiRequest(`${path}?format=json`, { method, body })
  const json = await resp.json().catch(() => null)
  if (!resp.ok) {
    throw json ?? 'Something went wrong while saving. Please try again.'
  }
  return json
}

const dateBody = (date: EventDate) => ({
  start_time: moment(date.start_time).format(),
  end_time: moment(date.end_time).format(),
  location: date.location,
  location_visible_to_public: date.location_visible_to_public,
})

type EventEditorProps = {
  club: Club
  initialValues: EventValues
  isImported?: boolean
  /** Called whenever something has been saved, even if a later step fails. */
  onSaved: () => void
  onClose: () => void
  onSaveDraft: (values: EventValues) => boolean
  onDelete: (event: { id: number; name: string }) => void
  /** Filled in with a function that closes the editor, if the user agrees. */
  closeRef: React.MutableRefObject<(() => Promise<boolean>) | null>
}

/**
 * A panel next to the list of events, to create or edit one of them.
 */
export default function EventEditor({
  club,
  initialValues,
  isImported,
  onSaved,
  onClose,
  onSaveDraft,
  onDelete,
  closeRef,
}: EventEditorProps): ReactElement<any> {
  const formik = useRef<FormikProps<EventValues>>(null)
  const panel = useRef<HTMLElement>(null)
  const [confirmDialog, confirm] = useConfirm()

  // new events are kept as a draft, changes to existing events are discarded
  const close = async (): Promise<boolean> => {
    const form = formik.current
    if (form?.isSubmitting) {
      return false
    }
    if (form?.dirty) {
      const isKept =
        form.values.id == null
          ? onSaveDraft(form.values)
          : await confirm({
              title: `Discard your changes to "${initialValues.name}"?`,
              message: 'The event stays as it was before you opened it.',
              confirmLabel: 'Discard Changes',
              cancelLabel: 'Keep Editing',
            })
      if (!isKept) {
        return false
      }
    }
    onClose()
    return true
  }
  closeRef.current = close

  useEffect(() => {
    const field =
      initialValues.name && !initialValues.id ? 'dates.0.start_time' : 'name'
    // don't open the calendar over the form, only move to the panel
    if (field === 'name') {
      document.getElementById('name')?.focus({ preventScroll: true })
    } else {
      panel.current?.focus({ preventScroll: true })
    }
    return () => {
      closeRef.current = null
    }
  }, [])

  const submit = async (values: EventValues, { setStatus, setValues }) => {
    const problems = findProblems(values)
    setStatus(problems)
    if (Object.keys(problems).length > 0) {
      return
    }

    const saved: EventValues = { ...values, dates: [...values.dates] }
    try {
      const fields = {
        name: values.name,
        type: values.type,
        description: values.description,
        url: values.url,
      }
      if (saved.id == null) {
        const event = await request(`/clubs/${club.code}/events/`, 'POST', {
          ...fields,
          ...dateBody(values.dates[0]),
          ...(values.repeat > 0 && {
            offset: values.repeat,
            end_date: moment(values.repeat_until).endOf('day').format(),
          }),
        })
        saved.id = event.id
        saved.dates = [...toEventValues(event).dates, ...values.dates.slice(1)]
        saved.repeat = 0
      } else {
        await request(
          `/clubs/${club.code}/events/${saved.id}/`,
          'PATCH',
          fields,
        )
      }

      if (values.image !== initialValues.image) {
        let body: FormData | { image: null } = { image: null }
        if (values.image instanceof File) {
          body = new FormData()
          body.append('image', values.image)
        }
        await request(`/clubs/${club.code}/events/${saved.id}/`, 'PATCH', body)
      }

      for (let index = 0; index < saved.dates.length; index++) {
        const date = saved.dates[index]
        if (date.id == null) {
          const showing = await request(
            `/events/${saved.id}/showings/`,
            'POST',
            dateBody(date),
          )
          saved.dates[index] = toEventDate(showing)
        } else if (
          values.id != null &&
          JSON.stringify(date) !==
            JSON.stringify(initialValues.dates.find(({ id }) => id === date.id))
        ) {
          await request(`/events/${saved.id}/showings/${date.id}/`, 'PATCH', {
            ...dateBody(date),
            ...(date.ticketed && {
              ticket_drop_time: date.ticket_drop_time
                ? moment(date.ticket_drop_time).format()
                : null,
              ticket_order_limit: date.ticket_order_limit || 10,
            }),
          })
        }
      }
    } catch (error) {
      // keep what was saved, so that trying again doesn't create it twice
      if (saved.id != null) {
        setValues(saved)
        onSaved()
      }
      setStatus({ form: formatResponse(error as any) })
      return
    }

    toast.success(values.id == null ? 'Event created!' : 'Event saved!')
    onSaved()
    onClose()
  }

  const isNew = initialValues.id == null

  return (
    <>
      <Panel
        id="event-editor"
        ref={panel}
        tabIndex={-1}
        aria-label={isNew ? 'New event' : `Edit ${initialValues.name}`}
        onKeyDown={(e) => {
          if (
            e.key === 'Escape' &&
            !e.defaultPrevented &&
            !panel.current?.querySelector('.react-datepicker-popper')
          ) {
            close()
          }
        }}
      >
        <PageStyle />
        <Formik
          innerRef={formik}
          initialValues={initialValues}
          onSubmit={submit}
        >
          {({ isSubmitting, values }) => (
            <Form noValidate>
              <PanelHeader>
                <h2>{isNew ? 'New Event' : 'Edit Event'}</h2>
                {values.id != null && (
                  <a
                    href={`/events/${values.id}/`}
                    target="_blank"
                    rel="noreferrer"
                  >
                    View page <Icon name="external-link" alt="" />
                  </a>
                )}
                <IconButton type="button" aria-label="Close" onClick={close}>
                  <Icon name="x" alt="" />
                </IconButton>
              </PanelHeader>
              <PanelBody>
                {isImported && (
                  <Notice>
                    This event comes from your imported calendar. Changes you
                    make here may be overwritten by the next import.
                  </Notice>
                )}
                <FormStyle admin>
                  <EditorFields club={club} />
                </FormStyle>
              </PanelBody>
              <PanelFooter>
                <button
                  type="submit"
                  className="button is-primary"
                  disabled={isSubmitting}
                >
                  {isSubmitting
                    ? 'Saving...'
                    : values.id == null
                      ? 'Create Event'
                      : 'Save Changes'}
                </button>
                {values.id == null ? (
                  <button
                    type="button"
                    className="button"
                    disabled={isSubmitting}
                    onClick={() => onSaveDraft(values) && onClose()}
                  >
                    Save Draft
                  </button>
                ) : (
                  <button
                    type="button"
                    className="button is-danger is-light ml-auto"
                    disabled={isSubmitting}
                    onClick={() =>
                      onDelete({
                        id: values.id as number,
                        name: initialValues.name,
                      })
                    }
                  >
                    <Icon name="trash" alt="" /> Delete
                  </button>
                )}
              </PanelFooter>
            </Form>
          )}
        </Formik>
      </Panel>
      {confirmDialog}
    </>
  )
}
