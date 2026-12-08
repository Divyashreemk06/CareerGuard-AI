import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { useAuth } from '../hooks/useAuth'
import { getProfile, updateProfile } from '../services/profile'
import { DEFAULT_SETTINGS, getSettings, updateSettings } from '../services/settings'
import { getApiErrorMessage } from '../utils/apiErrors'
import { useTheme } from './ThemeContext'

export const UserDataContext = createContext(null)

function buildSignupBackfill(profileData, authUser) {
  const meta = authUser?.user_metadata
  if (!meta || typeof meta !== 'object' || !profileData) return null

  try {
    if (window.localStorage.getItem(`cg_signup_synced_${authUser.id}`) === '1') {
      return null
    }
  } catch {
    // Ignore storage restrictions
  }

  const patch = {}
  const scalarKeys = [
    'full_name',
    'phone_number',
    'college',
    'degree',
    'department',
    'specialization',
  ]
  for (const key of scalarKeys) {
    const existing = profileData[key]
    const metaVal = typeof meta[key] === 'string' ? meta[key].trim() : ''
    if ((!existing || !String(existing).trim()) && metaVal) {
      patch[key] = metaVal
    }
  }

  if (profileData.graduation_year == null && meta.graduation_year != null) {
    const year = Number(meta.graduation_year)
    if (Number.isInteger(year) && year >= 1980 && year <= 2035) {
      patch.graduation_year = year
    }
  }

  const existingSkills = Array.isArray(profileData.technical_skills)
    ? profileData.technical_skills
    : []
  if (existingSkills.length === 0 && Array.isArray(meta.technical_skills)) {
    const cleanSkills = meta.technical_skills
      .map((item) => String(item || '').trim())
      .filter(Boolean)
    if (cleanSkills.length > 0) {
      patch.technical_skills = cleanSkills
    }
  }

  return Object.keys(patch).length > 0 ? patch : null
}

function markSignupSynced(userId) {
  if (!userId) return
  try {
    window.localStorage.setItem(`cg_signup_synced_${userId}`, '1')
  } catch {
    // Ignore storage restrictions
  }
}

export function UserDataProvider({ children }) {
  const { user, loading: authLoading } = useAuth()
  const { setThemePreference } = useTheme()

  const [profile, setProfile] = useState(null)
  const [profileLoading, setProfileLoading] = useState(false)
  const [profileError, setProfileError] = useState(null)

  const [settings, setSettings] = useState(DEFAULT_SETTINGS)
  const [settingsLoading, setSettingsLoading] = useState(false)
  const [settingsError, setSettingsError] = useState(null)

  const userId = user?.id ?? null

  const refreshProfile = useCallback(async () => {
    if (!userId) return null
    setProfileLoading(true)
    setProfileError(null)
    try {
      const data = await getProfile()
      if (!data || typeof data !== 'object') {
        throw new Error('Received an invalid response from the server.')
      }
      setProfile(data)
      return data
    } catch (err) {
      const message = getApiErrorMessage(err)
      setProfileError(message)
      return null
    } finally {
      setProfileLoading(false)
    }
  }, [userId])

  const refreshSettings = useCallback(async () => {
    if (!userId) return null
    setSettingsLoading(true)
    setSettingsError(null)
    try {
      const data = await getSettings()
      if (!data || typeof data !== 'object') {
        throw new Error('Received an invalid settings response from the server.')
      }
      setSettings(data)
      if (data.theme_preference) {
        setThemePreference(data.theme_preference)
      }
      return data
    } catch (err) {
      setSettingsError(getApiErrorMessage(err))
      return null
    } finally {
      setSettingsLoading(false)
    }
  }, [userId, setThemePreference])

  // Load cleanly once authenticated and clear state when user logs out or changes.
  useEffect(() => {
    if (authLoading) return undefined
    if (!userId) {
      setProfile(null)
      setProfileError(null)
      setProfileLoading(false)
      setSettings(DEFAULT_SETTINGS)
      setSettingsError(null)
      setSettingsLoading(false)
      return undefined
    }

    let cancelled = false
    setProfileLoading(true)
    setSettingsLoading(true)
    setProfileError(null)
    setSettingsError(null)

    getProfile()
      .then(async (data) => {
        if (cancelled || !data || typeof data !== 'object') return
        const backfill = buildSignupBackfill(data, user)
        if (backfill) {
          try {
            const synced = await updateProfile(backfill)
            markSignupSynced(userId)
            if (!cancelled && synced && typeof synced === 'object') {
              setProfile(synced)
              return
            }
          } catch {
            // Non-blocking: fall back to loaded profile row.
          }
        } else {
          markSignupSynced(userId)
        }
        if (!cancelled) {
          setProfile(data)
        }
      })
      .catch((err) => {
        if (!cancelled) setProfileError(getApiErrorMessage(err))
      })
      .finally(() => {
        if (!cancelled) setProfileLoading(false)
      })

    getSettings()
      .then((data) => {
        if (!cancelled && data && typeof data === 'object') {
          setSettings(data)
          if (data.theme_preference) {
            setThemePreference(data.theme_preference)
          }
        }
      })
      .catch((err) => {
        if (!cancelled) setSettingsError(getApiErrorMessage(err))
      })
      .finally(() => {
        if (!cancelled) setSettingsLoading(false)
      })

    return () => {
      cancelled = true
    }
  }, [userId, authLoading, setThemePreference])

  const saveProfile = useCallback(async (changes) => {
    const updated = await updateProfile(changes)
    if (!updated || typeof updated !== 'object') {
      throw new Error('Invalid profile response.')
    }
    setProfile(updated)
    setProfileError(null)
    return updated
  }, [])

  const saveSettings = useCallback(
    async (patch) => {
      const updated = await updateSettings(patch)
      if (!updated || typeof updated !== 'object') {
        throw new Error('Invalid settings response.')
      }
      setSettings(updated)
      setSettingsError(null)
      if (updated.theme_preference) {
        setThemePreference(updated.theme_preference)
      }
      return updated
    },
    [setThemePreference],
  )

  const value = useMemo(
    () => ({
      profile,
      profileLoading,
      profileError,
      setProfile,
      refreshProfile,
      saveProfile,
      settings,
      settingsLoading,
      settingsError,
      refreshSettings,
      saveSettings,
    }),
    [
      profile,
      profileLoading,
      profileError,
      refreshProfile,
      saveProfile,
      settings,
      settingsLoading,
      settingsError,
      refreshSettings,
      saveSettings,
    ],
  )

  return <UserDataContext.Provider value={value}>{children}</UserDataContext.Provider>
}

export function useOptionalUserData() {
  return useContext(UserDataContext)
}
