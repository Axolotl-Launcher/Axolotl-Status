import { useSyncExternalStore } from 'react'

export type ThemePreference = 'system' | 'light' | 'dark'
export type ResolvedTheme = 'light' | 'dark'

const STORAGE_KEY = 'axolotl-theme'
const DARK_QUERY = '(prefers-color-scheme: dark)'

let preference: ThemePreference = readStoredPreference()
const listeners = new Set<() => void>()
let initialized = false

function readStoredPreference(): ThemePreference {
  try {
    const stored = window.localStorage.getItem(STORAGE_KEY)
    if (stored === 'light' || stored === 'dark' || stored === 'system') return stored
  } catch {
    // Ignore storage access errors (private mode / restricted environments).
  }
  return 'system'
}

export function resolveTheme(pref: ThemePreference = preference): ResolvedTheme {
  if (pref === 'light' || pref === 'dark') return pref
  return window.matchMedia(DARK_QUERY).matches ? 'dark' : 'light'
}

function applyTheme(pref: ThemePreference) {
  document.documentElement.dataset.theme = resolveTheme(pref)
}

function notify() {
  for (const listener of listeners) listener()
}

export function initTheme() {
  if (initialized) return
  initialized = true
  applyTheme(preference)
  window.matchMedia(DARK_QUERY).addEventListener('change', () => {
    if (preference === 'system') {
      applyTheme(preference)
      notify()
    }
  })
  window.addEventListener('storage', (event) => {
    if (event.key !== STORAGE_KEY) return
    preference = readStoredPreference()
    applyTheme(preference)
    notify()
  })
}

export function setThemePreference(next: ThemePreference) {
  preference = next
  try {
    if (next === 'system') window.localStorage.removeItem(STORAGE_KEY)
    else window.localStorage.setItem(STORAGE_KEY, next)
  } catch {
    // Ignore storage errors.
  }
  applyTheme(next)
  notify()
}

const ORDER: ThemePreference[] = ['system', 'light', 'dark']

export function cycleThemePreference() {
  const next = ORDER[(ORDER.indexOf(preference) + 1) % ORDER.length]
  setThemePreference(next)
}

function subscribe(listener: () => void) {
  initTheme()
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

export function useTheme() {
  const pref = useSyncExternalStore(subscribe, () => preference, () => 'system' as ThemePreference)
  return {
    preference: pref,
    resolved: resolveTheme(pref),
    setPreference: setThemePreference,
    cycle: cycleThemePreference,
  }
}
