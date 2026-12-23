import { ReactElement, ReactNode, useState } from 'react'

import { Modal } from '../common'

type ConfirmOptions = {
  /** Asks the question and names what it is about, "Delete "Fall social"?" */
  title: string
  /** What happens if they agree. */
  message: ReactNode
  /** Repeats the action, so that the buttons make sense on their own. */
  confirmLabel: string
  cancelLabel?: string
}

/**
 * An in-page replacement for window.confirm. Render the returned dialog
 * somewhere, then `await confirm({...})` to find out what the user picked.
 */
export function useConfirm(): [
  ReactElement<any> | null,
  (options: ConfirmOptions) => Promise<boolean>,
] {
  const [request, setRequest] = useState<
    (ConfirmOptions & { resolve: (confirmed: boolean) => void }) | null
  >(null)

  const confirm = (options: ConfirmOptions) => {
    const askedFrom = document.activeElement as HTMLElement | null
    return new Promise<boolean>((resolve) =>
      setRequest({
        ...options,
        resolve: (confirmed) => {
          resolve(confirmed)
          askedFrom?.focus({ preventScroll: true })
        },
      }),
    )
  }

  const close = (confirmed: boolean) => {
    setRequest(null)
    request?.resolve(confirmed)
  }

  const dialog = request && (
    <Modal
      show
      closeModal={() => close(false)}
      width="min(440px, calc(100vw - 32px))"
      marginBottom={false}
    >
      <h3 className="title is-5 mb-3">{request.title}</h3>
      <p>{request.message}</p>
      <div className="buttons">
        <button type="button" className="button" onClick={() => close(false)}>
          {request.cancelLabel ?? 'Cancel'}
        </button>
        <button
          type="button"
          className="button is-danger"
          onClick={() => close(true)}
        >
          {request.confirmLabel}
        </button>
      </div>
    </Modal>
  )

  return [dialog, confirm]
}
