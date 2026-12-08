import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'

const THEME_STORAGE_KEY = 'cg_theme_preference'
const VALID_THEMES = new Set(['light', 'dark', 'system'])

export function normalizeThemePreference(value) {
  if (typeof value !== 'string') return 'system'
  const cleaned = value.trim().toLowerCase()
  return VALID_THEMES.has(cleaned) ? cleaned : 'system'
}

export function getSystemPrefersDark() {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
    return false
  }
  return window.matchMedia('(prefers-color-scheme: dark)').matches
}

export function resolveTheme(preference, systemDark = getSystemPrefersDark()) {
  if (preference === 'dark') return 'dark'
  if (preference === 'light') return 'light'
  return systemDark ? 'dark' : 'light'
}

export function applyThemeToDocument(preference) {
  const normalized = normalizeThemePreference(preference)
  const resolved = resolveTheme(normalized)
  if (typeof document !== 'undefined') {
    const root = document.documentElement
    root.classList.toggle('dark', resolved === 'dark')
    root.dataset.theme = resolved
    root.style.colorScheme = resolved
  }
  return resolved
}

function readStoredTheme() {
  if (typeof window === 'undefined') return 'system'
  try {
    return normalizeThemePreference(window.localStorage.getItem(THEME_STORAGE_KEY))
  } catch {
    return 'system'
  }
}

export const ThemeContext = createContext({
  themePreference: 'system',
  resolvedTheme: 'light',
  setThemePreference: () => {},
})

export function ThemeProvider({ children }) {
  const [themePreference, setThemePreferenceState] = useState(readStoredTheme)
  const [systemDark, setSystemDark] = useState(getSystemPrefersDark)

  const resolvedTheme = resolveTheme(themePreference, systemDark)

  useEffect(() => {
    applyThemeToDocument(themePreference)
  }, [themePreference, systemDark])

  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
      return undefined
    }
    const media = window.matchMedia('(prefers-color-scheme: dark)')
    const handleChange = (event) => setSystemDark(event.matches)
    if (typeof media.addEventListener === 'function') {
      media.addEventListener('change', handleChange)
      return () => media.removeEventListener('change', handleChange)
    }
    media.addListener(handleChange)
    return () => media.removeListener(handleChange)
  }, [])

  const setThemePreference = useCallback((nextTheme) => {
    const normalized = normalizeThemePreference(nextTheme)
    setThemePreferenceState(normalized)
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, normalized)
    } catch {
      // Ignore storage errors in restricted environments
    }
    applyThemeToDocument(normalized)
  }, [])

  const value = useMemo(
    () => ({
      themePreference,
      resolvedTheme,
      setThemePreference,
    }),
    [themePreference, resolvedTheme, setThemePreference],
  )

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>
}

export function useTheme() {
  return useContext(ThemeContext)
}
