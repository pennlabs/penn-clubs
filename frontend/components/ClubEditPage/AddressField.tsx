import { LoadScript } from '@react-google-maps/api'
import { Libraries } from '@react-google-maps/api/dist/utils/make-load-script-url'
import { ReactElement, useState } from 'react'
import CreatableSelect from 'react-select/creatable'
import usePlacesAutocomplete from 'use-places-autocomplete'

import { BORDER, CLUBS_GREY, FOCUS_GRAY } from '../../constants/colors'
import {
  selectComponents,
  selectMenuPortalTarget,
  selectMenuStyles,
  selectRowStyles,
} from '../common/selectStyles'

const styles = {
  control: ({ background, ...base }) => {
    return {
      ...base,
      border: `1px solid ${BORDER}`,
      boxShadow: 'none',
    }
  },
  option: ({ background, ...base }, { isFocused, isSelected }) => {
    const isEmphasized = isFocused || isSelected
    return {
      ...base,
      background: isEmphasized ? FOCUS_GRAY : background,
      color: CLUBS_GREY,
    }
  },
}

type AddressProps = {
  addressValue: string
  changeAddress: (state: string) => void
  placeholder?: string
  asRow?: boolean
}

const AddressTypeaheadField = ({
  changeAddress,
  addressValue,
  placeholder = '',
  asRow,
}: AddressProps): ReactElement<any> => {
  const {
    suggestions: { data },
    setValue,
  } = usePlacesAutocomplete({
    requestOptions: {
      location: { lat: () => 39.952104, lng: () => -75.193739 } as any,
      radius: 4 * 1000,
      // Coordinates are for the university of Pennsylvania. This prioritizes the suggestions which
      // are within a 4Km radius.
    },
  })

  const [searchInput, setSearchInput] = useState<string>('')

  const handleValueChange = (newValue) => {
    if (newValue) {
      changeAddress(newValue.value)
      setValue(newValue.value)
    } else {
      changeAddress('')
    }
  }

  const handleSearchChange = (newValue) => {
    setSearchInput(newValue)
    setValue(newValue)
  }

  const components = {
    ...selectComponents,
    DropdownIndicator: () => null,
  }

  return (
    <CreatableSelect
      isClearable
      components={components}
      menuPortalTarget={selectMenuPortalTarget}
      menuPosition="fixed"
      styles={
        asRow
          ? selectRowStyles
          : {
              ...selectMenuStyles,
              ...styles,
              control: (base, state) => ({
                ...selectMenuStyles.control(base, state),
                border: `1px solid #d8d8d8`,
                boxShadow: 'none',
              }),
            }
      }
      inputValue={searchInput}
      onInputChange={handleSearchChange}
      value={addressValue ? { label: addressValue, value: addressValue } : null}
      onChange={handleValueChange}
      placeholder={placeholder}
      allowCreateWhileLoading={false}
      createOptionPosition="first"
      formatCreateLabel={(inputValue) => inputValue}
      options={data.map((suggestion) => {
        return { value: suggestion.description, label: suggestion.description }
      })}
    />
  )
}

const LIBRARIES: Libraries = ['places']

const AddressField = ({
  changeAddress,
  addressValue,
  placeholder,
  asRow,
}: AddressProps): ReactElement<any> => {
  const apiKey: string = process.env.NEXT_PUBLIC_GOOGLE_API_KEY ?? ''

  if (apiKey.length <= 0) {
    return (
      <input
        className="input"
        value={addressValue ?? ''}
        placeholder={placeholder}
        onChange={(e) => changeAddress(e.target.value)}
      />
    )
  }

  return (
    <LoadScript googleMapsApiKey={apiKey} libraries={LIBRARIES}>
      <AddressTypeaheadField
        changeAddress={changeAddress}
        addressValue={addressValue}
        placeholder={placeholder}
        asRow={asRow}
      />
    </LoadScript>
  )
}

export default AddressField
