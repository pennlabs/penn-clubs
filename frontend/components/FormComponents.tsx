import 'react-datepicker/dist/react-datepicker.css'

import { ContentState, convertToRaw, EditorState } from 'draft-js'
import draftToHtml from 'draftjs-to-html'
import { useField, useFormikContext } from 'formik'
import React, {
  ReactElement,
  ReactNode,
  useContext,
  useEffect,
  useRef,
  useState,
} from 'react'
import DatePicker from 'react-datepicker'
import Select from 'react-select'
import CreatableSelect from 'react-select/creatable'
import styled from 'styled-components'
import { v4 as uuidv4 } from 'uuid'

import { DynamicQuestion } from '../types'
import { titleize } from '../utils'
import AddressField from './ClubEditPage/AddressField'
import { Icon } from './common'
import {
  selectComponents,
  selectMenuPortalTarget,
  selectMenuStyles,
  selectMenuStylesWhite,
  selectRowPickerStyles,
  selectRowStyles,
} from './common/selectStyles'
import CustomOption from './CustomOption'
import EmbedOption, {
  blockRendererFunction,
  entityToHtml,
  htmlToEntity,
} from './EmbedOption'

/**
 * All form fields should accept these properties.
 *
 * The form fields should render with Bulma styling in mind.
 */
interface BasicFormField {
  id?: string
  name: string
  required?: boolean
  label?: string
  helpText?: string
  placeholder?: string
  noLabel?: boolean
  // keep the label above the input, even when the form lays out fields as rows
  stacked?: boolean
}

const HelpTip = styled.button<{ $open?: boolean }>`
  appearance: none;
  background: transparent;
  border: 0;
  padding: 0;
  position: relative;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 16px;
  height: 16px;
  flex-shrink: 0;
  color: #757575;
  cursor: help;
  z-index: 8;

  .hint {
    display: ${({ $open }) => ($open ? 'block' : 'none')};
    position: absolute;
    left: 0;
    bottom: calc(100% + 6px);
    z-index: 9;
    width: max-content;
    max-width: 280px;
    padding: 8px 10px;
    background: #1f2049;
    color: #fff;
    border-radius: 6px;
    font-size: 0.75rem;
    font-weight: 400;
    line-height: 1.4;
    text-align: left;
    white-space: normal;
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.12);
  }

  .hint a {
    color: #c5ccff;
  }

  @media (hover: hover) {
    &:hover .hint {
      display: block;
    }
  }
`

export const FieldHelpTip = ({
  label,
  children,
}: {
  label: string
  children: ReactNode
}): ReactElement<any> => {
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    if (!open) {
      return
    }
    const close = (event: PointerEvent) => {
      if (!ref.current?.contains(event.target as Node)) {
        setOpen(false)
      }
    }
    document.addEventListener('pointerdown', close)
    return () => document.removeEventListener('pointerdown', close)
  }, [open])

  return (
    <HelpTip
      ref={ref}
      type="button"
      $open={open}
      aria-expanded={open}
      aria-label={`About ${label}`}
      onClick={() => setOpen((current) => !current)}
    >
      <Icon name="info" alt="" size="1rem" />
      <span className="hint">{children}</span>
    </HelpTip>
  )
}

/**
 * This interface allows for completely arbitrary props
 * to be passed to any of the form inputs.
 *
 * The ideal solution would be to explicitly define what
 * props each form field accepts.
 *
 * This is used for now so that we can at least guarantee
 * that a form field has the basic properties expected
 * of all form fields.
 */
interface AnyHack {
  [key: string]: any
}

const FormFieldClassContext = React.createContext<string>('')

/**
 * Whether the surrounding form shows each field as a label and value on one line.
 */
export const useIsRowLayout = (): boolean =>
  useContext(FormFieldClassContext).includes('admin-rows')

const useSelectStyles = (): typeof selectMenuStyles => {
  const fieldContext = useContext(FormFieldClassContext)
  if (fieldContext.includes('admin-rows')) {
    return selectRowStyles
  }
  return fieldContext.includes('admin-fields')
    ? selectMenuStylesWhite
    : selectMenuStyles
}

/**
 * To style all fields inside of a Formik form, wrap all fields with this component.
 *
 * @param isHorizontal Use the Bulma horizontal layout for form fields.
 * @param admin Use the club admin look, with help text shown in a tooltip.
 * @param rows Show each admin field as a label and value on one line.
 */
export const FormStyle = ({
  children,
  isHorizontal,
  admin,
  rows,
}: React.PropsWithChildren<{
  isHorizontal?: boolean
  admin?: boolean
  rows?: boolean
}>): ReactElement<any> => {
  const value = [
    isHorizontal ? 'is-horizontal' : '',
    admin ? 'admin-fields' : '',
    admin && rows ? 'admin-rows' : '',
  ]
    .filter(Boolean)
    .join(' ')

  if (!value) {
    return <>{children}</>
  }

  return (
    <FormFieldClassContext.Provider value={value}>
      {children}
    </FormFieldClassContext.Provider>
  )
}

type FieldWrapperProps = BasicFormField & { isError?: boolean }

/**
 * This field wrapper is used to automatically add labels and help texts
 * for most components. The components that use this wrapper only need
 * to specify the input itself.
 */
function useFieldWrapper<T extends FieldWrapperProps>(
  Element: React.ComponentType<
    Omit<T, 'label' | 'noLabel' | 'helpText' | 'stacked'>
  >,
): (props: T) => ReactElement<any> {
  return (props: any) => {
    const { label, noLabel, helpText, stacked, ...other } = props
    const { errors, status, submitCount } = useFormikContext<any>()
    const actualLabel = label ?? titleize(props.name)
    // Prefer server/status errors; after submit, also show Formik validate errors.
    const errorMessage =
      status?.[props.name] ??
      (submitCount > 0 ? errors?.[props.name] : undefined)
    const fieldContext = useContext(FormFieldClassContext)
    const isHorizontal = fieldContext.includes('is-horizontal')
    const adminFields = fieldContext.includes('admin-fields')
    const isRow = fieldContext.includes('admin-rows') && !stacked && !noLabel

    const fieldLabel = (
      <label className="label" htmlFor={other.id}>
        <span>
          {actualLabel}
          {props.required && <span style={{ color: 'red' }}>*</span>}
        </span>
        {adminFields && helpText ? (
          <FieldHelpTip label={actualLabel}>{helpText}</FieldHelpTip>
        ) : null}
      </label>
    )

    const showHelp = Boolean(errorMessage) || (!adminFields && helpText)
    const fieldBody = (
      <>
        <div className="control">
          <Element {...other} isError={!!errorMessage} />
        </div>
        {showHelp && (errorMessage || helpText) ? (
          <p className={`help ${errorMessage ? 'is-danger' : ''}`}>
            {errorMessage || helpText}
          </p>
        ) : null}
      </>
    )

    return (
      <div
        className={`field ${fieldContext}${isRow ? ' is-row' : ''}`}
        data-field-name={props.name}
      >
        {noLabel ||
          (isHorizontal ? (
            <div className="field-label">{fieldLabel}</div>
          ) : (
            fieldLabel
          ))}
        {isHorizontal ? (
          <div className="field-body">
            <div className="field">{fieldBody}</div>
          </div>
        ) : (
          fieldBody
        )}
      </div>
    )
  }
}

/**
 * We can only initialize these properties on the client side.
 * Disable them for server side rendering or errors will be thrown.
 */
let htmlToDraft: any = null
let Editor: ((props: any) => ReactElement<any>) | null = null
if (process.browser) {
  // eslint-disable-next-line @typescript-eslint/no-var-requires
  htmlToDraft = require('html-to-draftjs').default
  // eslint-disable-next-line @typescript-eslint/no-var-requires
  Editor = require('react-draft-wysiwyg').Editor
}

type RichTextEditorProps = {
  value: string | null | undefined
  onChange: (value: string) => void
  placeholder?: string
  allowEmbed?: boolean
}

/**
 * A rich text editor that accepts and outputs HTML, for use outside of Formik.
 * Pass allowEmbed={false} to hide the iframe embed button (e.g. for emails).
 */
export const RichTextEditor = ({
  value,
  onChange,
  placeholder,
  allowEmbed = true,
}: RichTextEditorProps): ReactElement<any> => {
  const textValue = useRef<string | null | undefined>(null)
  // the editor only loads in the browser, so render it after hydration
  const [isMounted, setIsMounted] = useState<boolean>(false)

  const [editorState, setEditorState] = useState<EditorState>(() =>
    EditorState.createEmpty(),
  )

  useEffect(() => {
    setIsMounted(true)
  }, [])

  useEffect(() => {
    if (value !== textValue.current) {
      if (value && value.length) {
        setEditorState(
          EditorState.createWithContent(
            ContentState.createFromBlockArray(
              htmlToDraft(value, htmlToEntity).contentBlocks,
            ),
          ),
        )
      } else {
        setEditorState(EditorState.createEmpty())
      }
      textValue.current = value
    }
  }, [value])

  return (
    <div>
      {isMounted && Editor != null && (
        <Editor
          editorState={editorState}
          placeholder={placeholder}
          onEditorStateChange={(state): void => {
            setEditorState(state)
            // moving the cursor also ends up here, and isn't an edit
            if (state.getCurrentContent() === editorState.getCurrentContent()) {
              return
            }
            const newValue = draftToHtml(
              convertToRaw(state.getCurrentContent()),
              undefined,
              undefined,
              entityToHtml,
            )
            textValue.current = newValue
            onChange(newValue)
          }}
          toolbar={{
            options: [
              'inline',
              'fontSize',
              'fontFamily',
              'list',
              'textAlign',
              'colorPicker',
              'link',
              'image',
              'remove',
              'history',
            ],
          }}
          editorStyle={{
            border: '1px solid #dbdbdb',
            padding: '0 1em',
            backgroundColor: 'white',
          }}
          toolbarCustomButtons={allowEmbed ? [<EmbedOption />] : []}
          customBlockRenderFunc={blockRendererFunction}
        />
      )}
    </div>
  )
}

/**
 * A rich text editor that accepts and outputs HTML.
 * Pass allowEmbed={false} to hide the iframe embed button (e.g. for emails).
 */
export const RichTextField = useFieldWrapper(
  (props: BasicFormField & AnyHack): ReactElement<any> => {
    const { setFieldValue } = useFormikContext()

    return (
      <RichTextEditor
        value={props.value}
        onChange={(value) => setFieldValue(props.name, value)}
        placeholder={props.placeholder}
        allowEmbed={props.allowEmbed}
      />
    )
  },
)

/**
 * A rich text editor that accepts and outputs HTML as well as basic templating features.
 */
export const ApplicationUpdateTextField = useFieldWrapper(
  (props: BasicFormField & AnyHack): ReactElement<any> => {
    const { setFieldValue } = useFormikContext()
    const textValue = useRef<string | null>(null)

    const [editorState, setEditorState] = useState<EditorState>(() =>
      EditorState.createEmpty(),
    )

    useEffect(() => {
      if (props.value !== textValue.current) {
        if (props.value && props.value.length) {
          setEditorState(
            EditorState.createWithContent(
              ContentState.createFromBlockArray(
                htmlToDraft(props.value, htmlToEntity).contentBlocks,
              ),
            ),
          )
        } else {
          setEditorState(EditorState.createEmpty())
        }
        textValue.current = props.value
      }
    }, [props.value])

    return (
      <div>
        {Editor != null && (
          <Editor
            editorState={editorState}
            placeholder={props.placeholder}
            onEditorStateChange={(state): void => {
              setEditorState(state)
              const newValue = draftToHtml(
                convertToRaw(state.getCurrentContent()),
                undefined,
                undefined,
                entityToHtml,
              )
              textValue.current = newValue
              setFieldValue(props.name, newValue)
            }}
            toolbar={{
              options: [
                'inline',
                'fontSize',
                'fontFamily',
                'list',
                'textAlign',
                'colorPicker',
                'link',
                'image',
                'remove',
                'history',
              ],
            }}
            editorStyle={{
              border: '1px solid #dbdbdb',
              padding: '0 1em',
            }}
            toolbarCustomButtons={[<CustomOption />]}
            customBlockRenderFunc={blockRendererFunction}
          />
        )}
      </div>
    )
  },
)

const DatePickerWrapper = styled.span`
  & .react-datepicker-wrapper {
    width: 100%;
  }

  & .react-datepicker-popper {
    z-index: 3;
  }
`

/**
 * A datetime field that allows the user to choose a date and a time.
 */
export const DateTimeField = useFieldWrapper(
  (props: BasicFormField & AnyHack): ReactElement<any> => {
    const { name, value, placeholder, ...other } = props
    const { setFieldValue } = useFormikContext()

    return (
      <DatePickerWrapper>
        <DatePicker
          showTimeSelect
          dateFormat="MMMM d, yyyy h:mm aa"
          selected={Date.parse(value) || value}
          placeholderText={placeholder}
          {...other}
          className="input"
          onChange={(val) => {
            setFieldValue(name, val)
          }}
        />
      </DatePickerWrapper>
    )
  },
)

/**
 * Field that allows users to add new multi-select items
 */

export const CreatableMultipleSelectField = useFieldWrapper(
  (props: BasicFormField & AnyHack): ReactElement<any> => {
    const {
      name,
      value,
      placeholder,
      initialValues,
      choices,
      serialize,
      deserialize,
    } = props
    const { setFieldValue } = useFormikContext()
    const selectStyles = useSelectStyles()

    const handleChange = (
      val: Array<{ label: string; value: string; _isNew?: boolean }>,
      _action: any,
    ) => {
      const serializedValue = serialize ? serialize(val) : val
      setFieldValue(name, serializedValue)
    }

    const formatOptions = (choices: any) => {
      return (
        choices &&
        choices.map((choice) => ({
          label: choice.label,
          value: choice.value,
        }))
      )
    }

    const formattedValue =
      initialValues || value
        ? deserialize
          ? deserialize(initialValues || value)
          : initialValues || value
        : undefined

    return (
      <CreatableSelect
        name={name}
        onChange={handleChange}
        isMulti
        placeholder={placeholder}
        value={formattedValue}
        options={formatOptions(choices)}
        menuPortalTarget={selectMenuPortalTarget}
        menuPosition="fixed"
        styles={selectStyles}
        components={selectComponents}
      />
    )
  },
)
/**
 * A field that allows the user to enter an arbitrary line of text.
 */
const TextEditField = ({ field, setField }): ReactElement<any> => {
  return (
    <div className="mb-3 box">
      <div className="mb-2">
        <b>Text Field:</b> The user can enter arbitrary text.
      </div>
      <input
        type="text"
        className="input"
        value={field.label}
        placeholder="Add your question here!"
        onChange={(e) => setField({ ...field, label: e.target.value })}
      />
      {['Text', 'Textarea', 'HTML'].map((type) => {
        const value = type.toLowerCase()

        return (
          <div>
            <label>
              <input
                type="radio"
                value={value}
                checked={value === field.type}
                onChange={(e) => setField({ ...field, type: e.target.value })}
              />{' '}
              {type}
            </label>
          </div>
        )
      })}
    </div>
  )
}

/**
 * A field that allows the user to specify a radio input field.
 */
const RadioEditField = ({ field, setField }): ReactElement<any> => {
  return (
    <div className="mb-3 box">
      <div className="mb-2">
        <b>Radio Field:</b> The user can select a single choice from a list of
        choices.
      </div>
      <input
        type="text"
        className="input"
        value={field.label}
        placeholder="Add your question here!"
        onChange={(e) => setField({ ...field, label: e.target.value })}
      />
      <div className="content">
        <ul>
          {field.choices?.map(
            (choice: { id: string; label: string }, i: number) => (
              <li key={i}>
                <div className="level">
                  <div className="level-left">
                    [
                    <input
                      type="text"
                      className="input is-small"
                      value={choice.id}
                      placeholder="Value"
                      onChange={(e) => {
                        const newChoices = [...field.choices]
                        newChoices[i].id = e.target.value
                        setField({ ...field, choices: newChoices })
                      }}
                    />
                    ]{' '}
                  </div>
                  <div className="level-item">
                    <input
                      type="text"
                      className="input is-small"
                      value={choice.label}
                      placeholder="Label"
                      onChange={(e) => {
                        const newChoices = [...field.choices]
                        newChoices[i].label = e.target.value
                        setField({ ...field, choices: newChoices })
                      }}
                    />
                  </div>
                </div>
              </li>
            ),
          )}
          <li>
            <button
              type="button"
              className="button is-success is-small"
              onClick={() => {
                const newChoices = [...field.choices]
                newChoices.push({ id: '', label: '' })
                setField({ ...field, choices: newChoices })
              }}
            >
              <Icon name="plus" /> Add Choice
            </button>
          </li>
        </ul>
      </div>
    </div>
  )
}

/**
 * A field that allows users to make form fields.
 * Accepts and returns form fields in a serialized JSON format.
 */
export const DynamicQuestionField = useFieldWrapper(
  ({ name, value }: BasicFormField & AnyHack): ReactElement<any> => {
    const { setFieldValue } = useFormikContext()

    const values: DynamicQuestion[] =
      (typeof value === 'string' ? JSON.parse(value) : value) ?? []

    const addField = (type: string): void => {
      values.push({
        name: uuidv4(),
        label: '',
        type,
        choices: [],
      })
      setFieldValue(name, JSON.stringify(values))
    }

    return (
      <>
        {values.map((field: DynamicQuestion, i: number) => {
          let Class = TextEditField
          if (field.type === 'radio') {
            Class = RadioEditField
          }
          return (
            <Class
              key={i}
              field={field}
              setField={(field) => {
                values[i] = field
                setFieldValue(name, JSON.stringify(values))
              }}
            />
          )
        })}
        <div className="buttons">
          <button
            type="button"
            className="button is-success is-small"
            onClick={() => addField('radio')}
          >
            <Icon name="plus" /> Add Radio Field
          </button>
          <button
            type="button"
            className="button is-success is-small"
            onClick={() => addField('text')}
          >
            <Icon name="plus" /> Add Text Field
          </button>
        </div>
      </>
    )
  },
)

/**
 * A field that allows the user to type in text.
 * @param type This can be used to override the type of the text input (for example, you can specify "email" or "date"). If you specify "textarea", a textarea will be rendered instead.
 */
export const TextField = useFieldWrapper(
  (props: BasicFormField & AnyHack): ReactElement<any> => {
    const {
      type = 'text',
      isError,
      value,
      customHandleChange,
      readOnly,
      ...other
    } = props

    const { setFieldValue } = useFormikContext()

    // It turns out that URL fields confuse people because Chrome doesn't let you submit unless its a valid URL.
    // People don't include the https:// schema or enter something that isn't a URL, causing Chrome to reject these URLs.
    // We have some server side processing that is more flexible, so just turn URL fields into text fields for now.
    let actualType = type
    if (type === 'url') {
      actualType = 'text'
    }

    if (type === 'textarea') {
      return (
        <textarea
          value={value ?? ''}
          {...other}
          className={`textarea ${isError ? 'is-danger' : ''}`}
          readOnly={readOnly ?? false}
        ></textarea>
      )
    }

    if (type === 'radio') {
      return (
        <>
          {other.choices
            .map(({ id, label }) => (
              <label key={id} className="radio">
                <input
                  type="radio"
                  name={other.name}
                  value={id}
                  onChange={() => setFieldValue(other.name, id)}
                />{' '}
                {label}
              </label>
            ))
            .map((item: ReactNode, i: number) => [
              item,
              <br key={`break-${i}`} />,
            ])
            .flat()}
        </>
      )
    }

    return (
      <input
        type={actualType}
        value={value != null ? value.toString() : ''}
        readOnly={readOnly ?? false}
        {...other}
        className={`input ${isError ? 'is-danger' : ''}`}
      />
    )
  },
)

const FileRow = styled.div<{ $over?: boolean }>`
  display: flex;
  align-items: center;
  gap: 12px;
  min-height: 52px;
  margin: 0 -8px;
  padding: 6px 8px;
  border-radius: 6px;
  background: ${({ $over }) => ($over ? '#eef0fe' : 'transparent')};

  .thumb {
    display: flex;
    align-items: center;
    justify-content: center;
    flex: none;
    width: 40px;
    height: 40px;
    border-radius: 6px;
    background: #eeeef3;
    color: #1f2049;
    overflow: hidden;
  }

  .thumb img {
    width: 100%;
    height: 100%;
    object-fit: contain;
  }

  .about {
    flex: 1;
    min-width: 0;
    line-height: 1.35;
  }

  .name {
    color: #1f2049;
    font-weight: 500;
  }

  .detail {
    color: #5a5a6b;
    font-size: 0.8125rem;
    overflow-wrap: anywhere;
  }

  .actions {
    display: flex;
    flex: none;
    gap: 12px;
  }

  .action {
    position: relative;
    padding: 6px 0;
    border: 0;
    background: none;
    color: #3b46d8;
    font-size: 0.875rem;
    font-weight: 500;
    cursor: pointer;
  }

  .action:hover {
    color: #1f2049;
  }

  .action.is-disabled {
    color: #757575;
    cursor: not-allowed;
  }

  .action:focus-within {
    border-radius: 4px;
    outline: 2px solid #4954f4;
    outline-offset: 2px;
  }

  .action input {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    opacity: 0;
    cursor: inherit;
  }
`

/**
 * A field that allows the user to upload a file.
 * If an image is uploaded, the image will be shown as a preview.
 *
 * @param isImage Whether or not this file upload field is intended to accept images.
 * @param canDelete Whether or not images can be deleted instead of just replaced.
 * @param fileRow Show the file on a single line with this title, note, and optional download link.
 */
export const FileField = useFieldWrapper(
  ({
    name,
    placeholder,
    onBlur,
    value,
    isImage = false,
    canDelete = false,
    disabled = false,
    accept,
    required,
    fileRow,
  }: BasicFormField & AnyHack): ReactElement<any> => {
    const { setFieldValue } = useFormikContext()

    const [imageUrl, setImageUrl] = useState<string | null>(null)
    const [newlyUploaded, setNewlyUploaded] = useState<boolean>(false)
    const [dragOver, setDragOver] = useState(false)

    useEffect(() => {
      if (value === null) {
        setImageUrl(null)
        setNewlyUploaded(false)
      } else if (value instanceof File) {
        if (isImage) {
          const reader = new FileReader()
          reader.onload = (e) => {
            setImageUrl(e.target?.result as string)
          }
          reader.readAsDataURL(value)
          setNewlyUploaded(true)
        } else {
          setImageUrl(`FILE:${value.name}`)
        }
      } else {
        setImageUrl(value)
        setNewlyUploaded(false)
      }
    }, [value])

    if (fileRow) {
      const pickedName = value instanceof File ? value.name : null
      const hasFile = Boolean(imageUrl)
      return (
        <FileRow
          $over={dragOver}
          onDragOver={(e) => {
            e.preventDefault()
            if (!disabled) {
              setDragOver(true)
            }
          }}
          onDragLeave={() => setDragOver(false)}
          onDrop={(e) => {
            e.preventDefault()
            setDragOver(false)
            const file = e.dataTransfer.files?.[0]
            if (!disabled && file) {
              setFieldValue(name, file)
            }
          }}
        >
          <span className="thumb">
            {isImage && imageUrl ? (
              <img alt="" src={imageUrl} />
            ) : (
              <Icon name={isImage ? 'image' : 'file'} alt="" size="1.15rem" />
            )}
          </span>
          <div className="about">
            <div className="name">
              {fileRow.title}
              {required && <span style={{ color: 'red' }}>*</span>}
            </div>
            <div className="detail">
              {pickedName ? (
                `${pickedName} (save to upload)`
              ) : fileRow.url ? (
                <a href={fileRow.url} target="_blank" rel="noreferrer">
                  Download current file
                </a>
              ) : (
                fileRow.note
              )}
            </div>
          </div>
          <div className="actions">
            {hasFile && (canDelete || isImage) && !disabled && (
              <button
                type="button"
                className="action"
                aria-label={`Remove ${fileRow.title}`}
                onClick={() => setFieldValue(name, null)}
              >
                Remove
              </button>
            )}
            <label className={`action${disabled ? ' is-disabled' : ''}`}>
              {hasFile || fileRow.url ? 'Replace' : 'Upload'}
              <input
                type="file"
                name={name}
                accept={accept}
                disabled={disabled}
                aria-label={`Upload ${fileRow.title}`}
                onBlur={onBlur}
                onChange={(e) => {
                  const file = e.target.files?.[0]
                  if (file) {
                    setFieldValue(name, file)
                  }
                }}
              />
            </label>
          </div>
        </FileRow>
      )
    }

    return (
      <>
        {imageUrl &&
          (imageUrl.startsWith('FILE:') ? (
            <div className="mb-3">
              <Icon name="file" alt="file" /> {imageUrl.substr(5)}
            </div>
          ) : (
            <div
              style={{
                border: '1px solid #dbdbdb',
                borderRadius: 6,
                display: 'inline-block',
                lineHeight: 0,
                marginBottom: '0.75rem',
                maxWidth: 300,
                overflow: 'hidden',
              }}
            >
              <img
                alt=""
                src={imageUrl}
                style={{ display: 'block', maxWidth: '100%' }}
              />
            </div>
          ))}
        <div className="file">
          <label
            className="file-label"
            style={{
              cursor: disabled ? 'not-allowed' : 'pointer',
            }}
          >
            <input
              className="file-input"
              type="file"
              name={name}
              accept={accept}
              disabled={disabled}
              onDragOver={(e) => {
                if (!disabled) {
                  e.preventDefault()
                }
              }}
              onDrop={(e) => {
                e.preventDefault()
                if (!disabled && e.dataTransfer.files?.[0]) {
                  setFieldValue(name, e.dataTransfer.files[0])
                }
              }}
              onChange={(e) => {
                if (e.target.files) {
                  setFieldValue(name, e.target.files[0])
                }
              }}
              onBlur={onBlur}
              placeholder={placeholder}
              onClick={(e) => {
                if (disabled) {
                  e.preventDefault()
                }
              }}
            />
            <span className="file-cta">
              Choose a {isImage ? 'image' : 'file'}...
            </span>
          </label>
          {imageUrl && (canDelete || isImage) && (
            <button
              type="button"
              onClick={() => {
                setFieldValue(name, null)
              }}
              className="ml-3 button is-danger"
            >
              <Icon name="trash" /> Remove {isImage ? 'Image' : 'File'}
            </button>
          )}
        </div>
        {newlyUploaded && (
          <p className="is-size-7">(Submit this form to confirm upload)</p>
        )}
      </>
    )
  },
)

/**
 * A field that provides autosuggestions for address completion.
 *
 * If no Google API key is set, this will fall back to a text field.
 */
export const FormikAddressField = useFieldWrapper(
  (props: BasicFormField & AnyHack): ReactElement<any> => {
    const { setFieldValue } = useFormikContext()
    const asRow = useIsRowLayout()
    return (
      <AddressField
        addressValue={props.value}
        placeholder={props.placeholder}
        asRow={asRow}
        changeAddress={(val) => setFieldValue(props.name, val)}
      />
    )
  },
)

type SelectFieldProps<T> = {
  name: string
  choices: T[]
  placeholder?: string
  value: string | T | T[]
  onBlur: () => void
  serialize?: (inpt: { value: string; label: string }) => T
  deserialize?: (inpt: T) => { value: string; label: string }
  valueDeserialize?: (
    inpt: string | T | T[],
  ) => typeof inpt extends Array<T>
    ? { value: string; label: string }[]
    : { value: string; label: string }
  formatOptionLabel: (inpt: any) => string | ReactElement<any>
  isMulti?: boolean
  creatable?: boolean
  customHandleChange?: (updated: any) => void
}

/**
 * A field where you can select one or more tags from a list of tags.
 *
 * @param choices The choices that the user is allowed to select from.
 * @param isMulti If set to true, you can select more than one tag. Otherwise, you can only select one tag.
 */
export const SelectField = useFieldWrapper(
  ({
    name,
    choices,
    placeholder,
    value,
    onBlur,
    serialize,
    deserialize,
    valueDeserialize,
    isMulti,
    formatOptionLabel,
    customHandleChange,
  }: BasicFormField &
    SelectFieldProps<
      { [key: string]: string | number } | string
    >): ReactElement<any> => {
    const { setFieldValue } = useFormikContext()
    const defaultStyles = useSelectStyles()
    const selectStyles = useIsRowLayout()
      ? selectRowPickerStyles
      : defaultStyles

    /**
     * Convert from react-select format to the final value that is being set.
     */
    const actualSerialize = (opt) => {
      if (opt == null) {
        return isMulti ? [] : null
      }
      if (serialize == null) {
        if (choices.length > 0 && typeof choices[0] !== 'object') {
          serialize = ({ value }) => value
        } else {
          serialize = ({ value, label }) => ({
            id: value,
            name: label,
          })
        }
      }
      return Array.isArray(opt) ? opt.map(serialize) : serialize(opt)
    }

    /**
     * Convert from the props that were passed in to the format that react-select is expecting.
     */
    const actualDeserialize = (opt) => {
      if (opt == null) {
        return isMulti ? [] : null
      }
      if (deserialize == null) {
        deserialize = (item) => {
          if (typeof item === 'object') {
            return {
              value: (item.id ?? item.value) as string,
              label: (item.name ?? item.label) as string,
            }
          }
          return {
            value: item,
            label: item,
          }
        }
      }
      return Array.isArray(opt) ? opt.map(deserialize) : deserialize(opt)
    }

    return (
      <Select
        instanceId={name}
        key={name}
        placeholder={placeholder}
        isMulti={isMulti}
        value={(valueDeserialize ?? actualDeserialize)(value)}
        options={
          actualDeserialize(choices) as {
            label: string | ReactElement<any>
            value: string
          }[]
        }
        formatOptionLabel={formatOptionLabel}
        onChange={(opt): void => {
          setFieldValue(name, actualSerialize(opt))
          if (customHandleChange !== undefined) {
            customHandleChange(opt)
          }
        }}
        onBlur={onBlur}
        menuPortalTarget={selectMenuPortalTarget}
        menuPosition="fixed"
        styles={selectStyles}
        components={selectComponents}
      />
    )
  },
)

/**
 * A field that renders a single checkbox with a label.
 */
export const CheckboxField = (
  props: BasicFormField & AnyHack,
): ReactElement<any> => {
  const { label, value, onChange, helpText, required, ...other } = props
  const { errors, status, submitCount, setFieldValue } = useFormikContext<any>()
  const errorMessage =
    status?.[props.name] ?? (submitCount > 0 ? errors?.[props.name] : undefined)
  const fieldContext = useContext(FormFieldClassContext)
  const isHorizontal = fieldContext.includes('is-horizontal')
  const adminFields = fieldContext.includes('admin-fields')

  const innerBody = (
    <>
      <div className="control">
        <label
          className="checkbox"
          style={
            adminFields
              ? { display: 'inline-flex', alignItems: 'center', gap: 6 }
              : undefined
          }
        >
          <input
            type="checkbox"
            checked={value}
            {...other}
            onChange={(e) => {
              setFieldValue(props.name, e.target.checked)
            }}
          />{' '}
          {label}
          {adminFields && helpText ? (
            <FieldHelpTip label={String(label ?? props.name)}>
              {helpText}
            </FieldHelpTip>
          ) : null}
        </label>
      </div>
      {!adminFields && helpText && <p className="help">{helpText}</p>}
      {errorMessage && <p className="help is-danger">{errorMessage}</p>}
    </>
  )

  return (
    <div className={`field ${fieldContext}`} data-field-name={props.name}>
      {isHorizontal ? (
        <>
          <div className="field-label">
            <label className="label">{titleize(props.name)}</label>
          </div>
          <div className="field-body">{innerBody}</div>
        </>
      ) : (
        innerBody
      )}
    </div>
  )
}

export const CheckboxTextField: React.FC<BasicFormField & AnyHack> = (
  props,
) => {
  const { label, onChange, textRequired, ...other } = props
  const fieldContext = useContext(FormFieldClassContext)
  const [input, meta, helpers] = useField({
    name: props.name,
    validate: (value) => {
      if (
        !!textRequired &&
        value?.checked &&
        (!value?.detail || value?.detail?.length === 0)
      ) {
        return textRequired
      }
      return null
    },
  })

  const value = meta.value || props.value

  return (
    <>
      <div
        className={`field ${fieldContext}`}
        style={{ display: 'flex', alignItems: 'center' }}
      >
        <div className="control">
          <label className="checkbox">
            <input
              type="checkbox"
              style={{ transform: 'scale(1.5)' }}
              checked={value?.checked ?? false}
              onChange={(e) =>
                helpers.setValue({
                  ...value,
                  checked: e.target.checked,
                })
              }
            />{' '}
            <span style={{ display: 'inline-block', marginLeft: '8px' }}>
              {label}
            </span>
          </label>
        </div>
        <div className="field-text" style={{ marginLeft: '8px', flex: 1 }}>
          <input
            type="text"
            className="input"
            style={{ width: '100%' }}
            value={value?.detail ?? ''}
            onChange={(e) =>
              helpers.setValue({ ...value, detail: e.target.value })
            }
          />
        </div>
      </div>
      {meta.error && (
        <p className="help is-danger" style={{ marginBottom: '8px' }}>
          {meta.error}
        </p>
      )}
    </>
  )
}
