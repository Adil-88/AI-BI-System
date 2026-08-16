import { useEffect, useMemo, useRef, useState } from 'react'
import { Check, ChevronDown, X } from 'lucide-react'

const inputClasses =
  'block w-full rounded-lg border border-slate-300 py-2.5 pr-16 pl-3.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-accent-500 focus:ring-2 focus:ring-accent-500/30 focus:outline-none disabled:cursor-not-allowed disabled:bg-slate-50 disabled:text-slate-400'

// A searchable combobox: a text input that filters `options` as you type,
// shows matching results (optionally grouped) below, and selects on click.
// Options are a flat list of { value, label, group? } - group renders as a
// section header, matching the <optgroup> convention this replaces.
export default function SearchableSelect({
  value,
  onChange,
  options,
  placeholder = 'Search…',
  disabled = false,
  ariaLabel,
  id,
}) {
  const [query, setQuery] = useState('')
  const [open, setOpen] = useState(false)
  const [highlightIndex, setHighlightIndex] = useState(0)
  const containerRef = useRef(null)

  const selectedOption = useMemo(
    () => options.find((option) => String(option.value) === String(value)) ?? null,
    [options, value]
  )

  useEffect(() => {
    function handleClickOutside(event) {
      if (containerRef.current && !containerRef.current.contains(event.target)) {
        setOpen(false)
        setQuery('')
      }
    }
    document.addEventListener('mousedown', handleClickOutside)
    return () => document.removeEventListener('mousedown', handleClickOutside)
  }, [])

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return options
    return options.filter((option) => option.label.toLowerCase().includes(q))
  }, [options, query])

  const groups = useMemo(() => {
    const map = new Map()
    for (const option of filtered) {
      const key = option.group ?? ''
      if (!map.has(key)) map.set(key, [])
      map.get(key).push(option)
    }
    return [...map.entries()]
  }, [filtered])

  useEffect(() => {
    setHighlightIndex(0)
  }, [query])

  function selectOption(option) {
    onChange(option.value)
    setQuery('')
    setOpen(false)
  }

  function handleFocus() {
    if (disabled) return
    setOpen(true)
    setQuery('')
  }

  function handleKeyDown(event) {
    if (disabled) return
    if (!open) {
      if (event.key === 'ArrowDown' || event.key === 'Enter') {
        event.preventDefault()
        setOpen(true)
      }
      return
    }
    if (event.key === 'ArrowDown') {
      event.preventDefault()
      setHighlightIndex((index) => Math.min(index + 1, filtered.length - 1))
    } else if (event.key === 'ArrowUp') {
      event.preventDefault()
      setHighlightIndex((index) => Math.max(index - 1, 0))
    } else if (event.key === 'Enter') {
      event.preventDefault()
      if (filtered[highlightIndex]) selectOption(filtered[highlightIndex])
    } else if (event.key === 'Escape') {
      setOpen(false)
      setQuery('')
    }
  }

  const displayValue = open ? query : (selectedOption?.label ?? '')

  return (
    <div ref={containerRef} className="relative">
      <div className="relative">
        <input
          id={id}
          type="text"
          aria-label={ariaLabel}
          disabled={disabled}
          value={displayValue}
          onFocus={handleFocus}
          onChange={(event) => setQuery(event.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={placeholder}
          autoComplete="off"
          className={inputClasses}
        />
        <div className="pointer-events-none absolute top-1/2 right-3 flex -translate-y-1/2 items-center gap-1">
          {selectedOption && !open && (
            <button
              type="button"
              aria-label="Clear selection"
              onClick={() => onChange('')}
              className="pointer-events-auto rounded p-0.5 text-slate-400 transition-colors hover:text-slate-600"
            >
              <X size={14} />
            </button>
          )}
          <ChevronDown size={15} className="text-slate-400" />
        </div>
      </div>

      {open && !disabled && (
        <div className="absolute z-30 mt-1 max-h-64 w-full overflow-y-auto rounded-lg border border-slate-200 bg-white py-1 shadow-lg">
          {filtered.length === 0 ? (
            <p className="px-3.5 py-3 text-sm text-slate-400">No matches</p>
          ) : (
            groups.map(([groupName, groupOptions]) => (
              <div key={groupName || '__ungrouped__'}>
                {groupName && (
                  <p className="px-3.5 pt-2 pb-1 text-xs font-semibold tracking-wide text-slate-400 uppercase">
                    {groupName}
                  </p>
                )}
                {groupOptions.map((option) => {
                  const flatIndex = filtered.indexOf(option)
                  const isSelected = selectedOption && String(option.value) === String(selectedOption.value)
                  const isHighlighted = flatIndex === highlightIndex
                  return (
                    <button
                      key={option.value}
                      type="button"
                      onClick={() => selectOption(option)}
                      onMouseEnter={() => setHighlightIndex(flatIndex)}
                      className={`flex w-full items-center justify-between px-3.5 py-2 text-left text-sm ${
                        isHighlighted ? 'bg-accent-50 text-accent-700' : 'text-slate-700'
                      }`}
                    >
                      <span className="truncate">{option.label}</span>
                      {isSelected && <Check size={14} className="shrink-0 text-accent-600" />}
                    </button>
                  )
                })}
              </div>
            ))
          )}
        </div>
      )}
    </div>
  )
}
