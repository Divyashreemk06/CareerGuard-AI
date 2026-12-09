import { useCallback, useEffect, useId, useRef, useState } from 'react'
import { PipecatClient } from '@pipecat-ai/client-js'
import { SmallWebRTCTransport } from '@pipecat-ai/small-webrtc-transport'
import { Mic, MicOff, Phone, PhoneOff, RotateCcw, Volume2, X } from 'lucide-react'
import { useAuth } from '../hooks/useAuth'
import { API_BASE_URL, getValidAccessToken } from '../services/api'
import Alert from './Alert'
import Spinner from './Spinner'

const CLEAN_API_BASE_URL = API_BASE_URL.replace(/\/+$/, '')
const VOICE_START_ENDPOINT = `${CLEAN_API_BASE_URL}/voice/start`
const VOICE_OFFER_URL_TEMPLATE = `${CLEAN_API_BASE_URL}/voice/sessions/:sessionId/api/offer`
const DEFAULT_STUN_ICE_SERVERS = [{ urls: ['stun:stun.l.google.com:19302'] }]

function stripWrappingQuotes(value) {
  let text = value.trim()
  while (
    text.length >= 2 &&
    text[0] === text[text.length - 1] &&
    (text[0] === '"' || text[0] === "'")
  ) {
    text = text.slice(1, -1).trim()
  }
  return text
}

export function normalizeIceServerUrl(rawUrl) {
  if (typeof rawUrl !== 'string') return null
  const candidate = stripWrappingQuotes(rawUrl)
  if (!candidate) return null

  const schemeMatch = candidate.match(/^(stuns?|turns?):(?:\/\/)?(.*)$/i)
  if (!schemeMatch) return null

  const scheme = schemeMatch[1].toLowerCase()
  const remainder = schemeMatch[2].trim()
  if (!remainder) return null

  let authorityPart = remainder
  let query = ''
  const qIndex = remainder.indexOf('?')
  if (qIndex !== -1) {
    authorityPart = remainder.slice(0, qIndex)
    query = remainder.slice(qIndex + 1)
  } else {
    const ampIdx = remainder.toLowerCase().indexOf('&transport=')
    if (ampIdx !== -1) {
      authorityPart = remainder.slice(0, ampIdx)
      query = remainder.slice(ampIdx + 1)
    }
  }

  let authority = authorityPart.trim().replace(/\/+$/, '')
  if (!authority) return null

  const atIndex = authority.indexOf('@')
  if (atIndex !== -1) {
    authority = authority.slice(atIndex + 1).trim()
    if (!authority) return null
  }

  let host = ''
  let port = null
  const ipv6Match = authority.match(/^\[([0-9a-fA-F:]+)\](?::(.*))?$/)
  if (ipv6Match) {
    host = `[${ipv6Match[1]}]`
    if (ipv6Match[2] !== undefined) port = ipv6Match[2].trim()
  } else {
    const colonIdx = authority.indexOf(':')
    if (colonIdx !== -1) {
      host = authority.slice(0, colonIdx).trim()
      port = authority.slice(colonIdx + 1).trim()
    } else {
      host = authority.trim()
    }
  }

  if (!host || /[\s"'<>\\/]/.test(host)) return null

  if (port !== null) {
    if (port === '') {
      port = null
    } else if (!/^\d+$/.test(port)) {
      return null
    } else {
      const portNum = Number.parseInt(port, 10)
      if (portNum < 1 || portNum > 65535) return null
      port = String(portNum)
    }
  }

  let normalizedQuery = ''
  if (query.trim() && (scheme === 'turn' || scheme === 'turns')) {
    const params = new URLSearchParams(query.trim())
    const transportRaw = params.get('transport')
    const transport = transportRaw ? transportRaw.trim().replace(/\/+$/, '').toLowerCase() : ''
    if (scheme === 'turn' && (transport === 'udp' || transport === 'tcp')) {
      normalizedQuery = `?transport=${transport}`
    } else if (scheme === 'turns' && transport === 'tcp') {
      normalizedQuery = '?transport=tcp'
    }
  }

  return `${scheme}:${host}${port !== null ? `:${port}` : ''}${normalizedQuery}`
}

export function sanitizeIceServers(rawServers) {
  if (!Array.isArray(rawServers)) return []
  const cleaned = []

  for (const entry of rawServers) {
    const entryObj = typeof entry === 'string' ? { urls: entry } : entry
    if (!entryObj || typeof entryObj !== 'object') continue

    const rawUrls = entryObj.urls
    const candidates =
      typeof rawUrls === 'string'
        ? rawUrls.includes(',')
          ? rawUrls.split(',').map((u) => u.trim()).filter(Boolean)
          : [rawUrls]
        : Array.isArray(rawUrls)
          ? rawUrls
          : []

    const validUrls = candidates.map((u) => normalizeIceServerUrl(u)).filter(Boolean)
    if (validUrls.length === 0) continue

    const nextEntry = {
      urls: typeof rawUrls === 'string' && validUrls.length === 1 ? validUrls[0] : validUrls,
    }
    const hasTurn = validUrls.some((u) => u.startsWith('turn:') || u.startsWith('turns:'))
    if (hasTurn) {
      if (typeof entryObj.username === 'string' && entryObj.username.trim()) {
        nextEntry.username = entryObj.username.trim()
      }
      if (typeof entryObj.credential === 'string' && entryObj.credential.trim()) {
        nextEntry.credential = entryObj.credential.trim()
      }
    }
    cleaned.push(nextEntry)
  }

  return cleaned
}

function normalizeStartBotIceConfig(startResponse) {
  if (!startResponse || typeof startResponse !== 'object') return startResponse
  if (!('iceConfig' in startResponse) || !startResponse.iceConfig || typeof startResponse.iceConfig !== 'object') {
    return startResponse
  }

  const rawIceServers = startResponse.iceConfig.iceServers
  if (!Array.isArray(rawIceServers)) return startResponse

  const validIceServers = sanitizeIceServers(rawIceServers)
  const resolvedIceServers =
    validIceServers.length > 0 ? validIceServers : DEFAULT_STUN_ICE_SERVERS

  return {
    ...startResponse,
    iceConfig: {
      ...startResponse.iceConfig,
      iceServers: resolvedIceServers,
    },
  }
}

function formatVoiceError(err) {
  if (!err) return 'Unable to start the voice conversation.'

  const statusCode = typeof err === 'object' ? err.status : undefined
  const name = typeof err === 'object' ? err.name || err.type || '' : ''
  const rawMessage =
    typeof err === 'string'
      ? err
      : err?.message || err?.data?.message || err?.info || err?.detail || ''
  const lower = `${name} ${rawMessage}`.toLowerCase()

  if (
    name === 'NotAllowedError' ||
    name === 'PermissionDeniedError' ||
    lower.includes('permission') ||
    lower.includes('notallowed') ||
    lower.includes('denied')
  ) {
    return 'Microphone permission was denied. Allow microphone access in your browser and try again.'
  }

  if (
    name === 'NotFoundError' ||
    name === 'DevicesNotFoundError' ||
    lower.includes('no microphone') ||
    lower.includes('requested device not found')
  ) {
    return 'No microphone was found. Connect a microphone and try again.'
  }

  if (
    lower.includes('api_key') ||
    lower.includes('api key') ||
    lower.includes('gemini') ||
    lower.includes('1008') ||
    lower.includes('policy violation') ||
    lower.includes('permission_denied')
  ) {
    return 'Gemini authentication failed. Verify that the Gemini API key is configured on the voice service.'
  }

  if (statusCode === 401 || lower.includes('401') || lower.includes('unauthenticated') || lower.includes('unauthorized')) {
    return 'Your session has expired or could not be authenticated. Sign in again to use the voice assistant.'
  }

  if (
    lower.includes('ice server') ||
    lower.includes('invalid port') ||
    lower.includes('rtcpeerconnection')
  ) {
    return 'Voice WebRTC ICE/TURN server configuration is invalid. Verify PIPECAT_ICE_SERVERS on the voice service.'
  }

  if (statusCode === 404 || lower.includes('status 404') || lower.includes('404')) {
    return 'Voice session expired or could not be found on the voice service. Click Retry connection to start a new session.'
  }

  if (statusCode === 502 || lower.includes('502') || lower.includes('bad gateway') || lower.includes('unavailable')) {
    return 'Voice service is unavailable or failed to start a session. Confirm the CareerGuard voice service is running and Gemini API credentials are configured.'
  }

  if (rawMessage) {
    return rawMessage
  }

  return 'Unable to connect to the voice assistant right now.'
}

function getStatusMeta(status, botSpeaking, micMuted) {
  if (status === 'connecting') {
    return {
      primary: 'Connecting',
      detail: 'Setting up microphone & WebRTC…',
      dotClass: 'bg-amber-400 animate-pulse',
    }
  }
  if (status === 'connected') {
    return {
      primary: 'Connected',
      detail: botSpeaking ? 'Assistant speaking' : micMuted ? 'Microphone muted' : 'Listening',
      dotClass: 'bg-emerald-400 animate-pulse',
    }
  }
  if (status === 'disconnected') {
    return {
      primary: 'Disconnected',
      detail: 'Conversation ended',
      dotClass: 'bg-slate-400',
    }
  }
  if (status === 'error') {
    return {
      primary: 'Connection failed',
      detail: 'Unable to reach assistant',
      dotClass: 'bg-rose-500',
    }
  }
  return {
    primary: 'Ready',
    detail: 'Not connected',
    dotClass: 'bg-slate-400',
  }
}

export default function VoiceAssistant() {
  const { session } = useAuth()
  const accessToken = session?.access_token ?? null

  const [open, setOpen] = useState(false)
  const [status, setStatus] = useState('idle') // 'idle' | 'connecting' | 'connected' | 'disconnected' | 'error'
  const [micMuted, setMicMuted] = useState(false)
  const [botSpeaking, setBotSpeaking] = useState(false)
  const [error, setError] = useState(null)
  const [audioBlocked, setAudioBlocked] = useState(false)

  const panelId = useId()
  const launcherRef = useRef(null)
  const botAudioRef = useRef(null)
  const clientRef = useRef(null)
  const sessionIdRef = useRef(null)
  const fallbackMicStreamRef = useRef(null)
  const diagTimerRef = useRef(null)
  const accessTokenRef = useRef(accessToken)
  accessTokenRef.current = accessToken
  const attemptRef = useRef(0)
  const mountedRef = useRef(true)
  const statusRef = useRef('idle')

  const updateStatus = useCallback((next) => {
    statusRef.current = next
    setStatus(next)
  }, [])

  const attachAudioTrack = useCallback((track) => {
    const audioEl = botAudioRef.current
    if (!track || track.kind !== 'audio' || !audioEl) return
    const existingTracks =
      audioEl.srcObject && typeof audioEl.srcObject.getAudioTracks === 'function'
        ? audioEl.srcObject.getAudioTracks()
        : []
    if (existingTracks.some((t) => t === track)) {
      if (audioEl.paused && typeof audioEl.play === 'function') {
        void Promise.resolve(audioEl.play()).catch(() => {
          if (mountedRef.current) setAudioBlocked(true)
        })
      }
      return
    }
    audioEl.muted = false
    audioEl.volume = 1
    audioEl.srcObject = new MediaStream([track])
    console.info('[VoiceDiag] Attached remote bot audio track', {
      readyState: track.readyState,
      enabled: track.enabled,
      muted: track.muted,
    })
    const playPromise = audioEl.play?.()
    if (playPromise && typeof playPromise.catch === 'function') {
      playPromise
        .then(() => {
          if (mountedRef.current) setAudioBlocked(false)
        })
        .catch((err) => {
          console.warn('[VoiceDiag] Assistant audio play() blocked by browser:', err?.name || 'Error')
          if (mountedRef.current) setAudioBlocked(true)
        })
    }
  }, [])

  const syncRemoteAudioFromPeer = useCallback(
    (client, transport) => {
      const botAudio = client?.tracks?.()?.bot?.audio
      if (botAudio) {
        attachAudioTrack(botAudio)
        return true
      }
      const pc = transport?.pc
      if (pc && typeof pc.getReceivers === 'function') {
        const audioReceiver = pc.getReceivers().find((r) => r?.track?.kind === 'audio')
        if (audioReceiver?.track) {
          attachAudioTrack(audioReceiver.track)
          return true
        }
      }
      return false
    },
    [attachAudioTrack],
  )

  const verifyAndEnsureMicTrack = useCallback(async (client, transport) => {
    const pc = transport?.pc
    if (!pc || typeof pc.getSenders !== 'function') {
      return { verified: true, micEnabled: Boolean(client?.isMicEnabled) }
    }

    if (typeof navigator !== 'undefined' && navigator.permissions?.query) {
      try {
        const perm = await navigator.permissions.query({ name: 'microphone' })
        console.info('[VoiceDiag] Browser microphone permission state:', perm.state)
        if (perm.state === 'denied') {
          throw new Error('Microphone permission was denied.')
        }
      } catch (permErr) {
        if (String(permErr?.message || '').toLowerCase().includes('denied')) {
          throw permErr
        }
      }
    }

    const transceivers = typeof pc.getTransceivers === 'function' ? pc.getTransceivers() : []
    const audioSender =
      pc.getSenders().find((s) => s?.track?.kind === 'audio') ||
      transceivers.find(
        (t) => t?.mid === '0' || t?.sender?.track?.kind === 'audio' || t?.receiver?.track?.kind === 'audio',
      )?.sender ||
      null

    let micTrack = client?.tracks?.()?.local?.audio || audioSender?.track || null

    if ((!micTrack || micTrack.readyState !== 'live') && typeof navigator !== 'undefined' && navigator.mediaDevices?.getUserMedia) {
      console.warn('[VoiceDiag] Transport local audio track unavailable; acquiring track via getUserMedia')
      const fallbackStream = await navigator.mediaDevices.getUserMedia({ audio: true })
      fallbackMicStreamRef.current = fallbackStream
      micTrack = fallbackStream.getAudioTracks()[0] || null
    }

    if (!micTrack || micTrack.readyState !== 'live') {
      throw new Error('No microphone audio track is active for this session.')
    }

    micTrack.enabled = true
    if (audioSender && audioSender.track !== micTrack && typeof audioSender.replaceTrack === 'function') {
      await audioSender.replaceTrack(micTrack)
      console.info('[VoiceDiag] Attached live microphone track to WebRTC audio sender')
    }

    console.info('[VoiceDiag] Local microphone track verified', {
      readyState: micTrack.readyState,
      enabled: micTrack.enabled,
      muted: micTrack.muted,
      senderAttached: Boolean(audioSender?.track || micTrack),
    })

    return { verified: true, micEnabled: micTrack.enabled }
  }, [])

  const clearAudioElement = useCallback(() => {
    const audioEl = botAudioRef.current
    if (audioEl) {
      audioEl.srcObject = null
    }
    if (mountedRef.current) {
      setAudioBlocked(false)
    }
  }, [])

  const releaseBackendSession = useCallback((sessionId, token) => {
    if (!sessionId || !token || typeof fetch !== 'function') return
    const base = API_BASE_URL.replace(/\/+$/, '')
    void Promise.resolve(
      fetch(`${base}/voice/sessions/${encodeURIComponent(sessionId)}`, {
        method: 'DELETE',
        headers: { Authorization: `Bearer ${token}` },
        keepalive: true,
      }),
    ).catch(() => {})
  }, [])

  const teardownClient = useCallback(async () => {
    attemptRef.current += 1
    if (diagTimerRef.current) {
      clearTimeout(diagTimerRef.current)
      diagTimerRef.current = null
    }
    if (fallbackMicStreamRef.current) {
      fallbackMicStreamRef.current.getTracks().forEach((t) => t.stop())
      fallbackMicStreamRef.current = null
    }
    const active = clientRef.current
    const activeSessionId = sessionIdRef.current
    clientRef.current = null
    sessionIdRef.current = null
    clearAudioElement()
    if (active) {
      try {
        await active.disconnect()
      } catch {
        // Ignore teardown errors when closing transport.
      }
    }
    releaseBackendSession(activeSessionId, accessTokenRef.current)
  }, [clearAudioElement, releaseBackendSession])

  // Disconnect cleanly on unmount.
  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
      void teardownClient()
    }
  }, [teardownClient])

  // Disconnect immediately if user logs out or session expires.
  useEffect(() => {
    if (!accessToken && clientRef.current) {
      void teardownClient().then(() => {
        if (mountedRef.current) {
          updateStatus('disconnected')
          setBotSpeaking(false)
          setMicMuted(false)
        }
      })
    }
  }, [accessToken, teardownClient, updateStatus])

  // Close expanded panel on Escape.
  useEffect(() => {
    if (!open) return undefined
    const handleKeyDown = (event) => {
      if (event.key === 'Escape') {
        setOpen(false)
        launcherRef.current?.focus()
      }
    }
    document.addEventListener('keydown', handleKeyDown)
    return () => document.removeEventListener('keydown', handleKeyDown)
  }, [open])

  const handleDisconnect = useCallback(async () => {
    await teardownClient()
    if (mountedRef.current) {
      updateStatus('disconnected')
      setBotSpeaking(false)
      setMicMuted(false)
    }
  }, [teardownClient, updateStatus])

  const handleStart = useCallback(async () => {
    if (clientRef.current || statusRef.current === 'connecting' || statusRef.current === 'connected') {
      return
    }

    if (!accessToken) {
      setError('Sign in to start a voice conversation.')
      updateStatus('error')
      return
    }

    const attempt = ++attemptRef.current
    const isCurrentAttempt = () => mountedRef.current && attemptRef.current === attempt

    setError(null)
    setAudioBlocked(false)
    setBotSpeaking(false)
    setMicMuted(false)
    updateStatus('connecting')

    let client = null
    let webrtcConnected = false
    let hadError = false
    let peerTrackListenerAttached = false
    let micVerified = false
    let verifyInFlight = null
    let activeBearerToken = (await getValidAccessToken()) ?? accessToken
    if (!activeBearerToken) {
      setError('Sign in to start a voice conversation.')
      updateStatus('error')
      return
    }
    accessTokenRef.current = activeBearerToken

    if (botAudioRef.current) {
      botAudioRef.current.muted = false
      botAudioRef.current.volume = 1
    }

    try {
      const transport = new SmallWebRTCTransport({
        offerUrlTemplate: VOICE_OFFER_URL_TEMPLATE,
      })

      const ensureConnectedAudioState = async () => {
        if (!isCurrentAttempt() || hadError || statusRef.current === 'error') return
        if (transport?.pc && !peerTrackListenerAttached && typeof transport.pc.addEventListener === 'function') {
          peerTrackListenerAttached = true
          transport.pc.addEventListener('track', (evt) => {
            if (evt?.track?.kind === 'audio' && isCurrentAttempt()) {
              attachAudioTrack(evt.track)
            }
          })
        }
        syncRemoteAudioFromPeer(client, transport)
        if (micVerified) return
        if (verifyInFlight) {
          await verifyInFlight
          return
        }
        verifyInFlight = (async () => {
          try {
            const micCheck = await verifyAndEnsureMicTrack(client, transport)
            syncRemoteAudioFromPeer(client, transport)
            if (!isCurrentAttempt() || hadError || statusRef.current === 'error') return
            micVerified = true
            webrtcConnected = true
            updateStatus('connected')
            setMicMuted(!micCheck.micEnabled)
          } catch (audioErr) {
            if (!isCurrentAttempt()) return
            hadError = true
            setError(formatVoiceError(audioErr))
            updateStatus('error')
            void client?.disconnect?.().catch(() => {})
          } finally {
            verifyInFlight = null
          }
        })()
        await verifyInFlight
      }

      client = new PipecatClient({
        transport,
        enableMic: true,
        enableCam: false,
        callbacks: {
          onConnected: () => {
            void ensureConnectedAudioState()
          },
          onBotReady: () => {
            if (!isCurrentAttempt() || hadError || statusRef.current === 'error') return
            console.info('[VoiceDiag] RTVI bot-ready received')
            syncRemoteAudioFromPeer(client, transport)
            void ensureConnectedAudioState()
          },
          onDisconnected: () => {
            clearAudioElement()
            if (clientRef.current === client) {
              clientRef.current = null
            }
            if (!mountedRef.current) return
            setBotSpeaking(false)
            setMicMuted(false)
            if (statusRef.current !== 'error') {
              updateStatus('disconnected')
            }
          },
          onTransportStateChanged: (nextState) => {
            if (!isCurrentAttempt()) return
            console.info('[VoiceDiag] Transport state:', nextState)
            if ((nextState === 'connected' || nextState === 'ready') && !hadError && statusRef.current !== 'error') {
              syncRemoteAudioFromPeer(client, transport)
              void ensureConnectedAudioState()
            } else if (nextState === 'error') {
              hadError = true
              updateStatus('error')
            }
          },
          onBotStartedSpeaking: () => {
            if (!isCurrentAttempt()) return
            syncRemoteAudioFromPeer(client, transport)
            setBotSpeaking(true)
          },
          onBotStoppedSpeaking: () => {
            if (isCurrentAttempt()) setBotSpeaking(false)
          },
          onTrackStarted: (track, participant) => {
            if (!isCurrentAttempt()) return
            if (track?.kind === 'audio' && !participant?.local) {
              attachAudioTrack(track)
            }
          },
          onTrackStopped: (track, participant) => {
            if (track?.kind === 'audio' && !participant?.local) {
              clearAudioElement()
            }
          },
          onDeviceError: (deviceErr) => {
            if (!isCurrentAttempt()) return
            hadError = true
            setError(formatVoiceError(deviceErr))
            updateStatus('error')
          },
          onError: (rtviMsg) => {
            if (!isCurrentAttempt()) return
            hadError = true
            const detail =
              rtviMsg?.data?.message || rtviMsg?.data?.error || 'Voice assistant error occurred.'
            setError(formatVoiceError(detail))
            updateStatus('error')
            if (clientRef.current === client) {
              clientRef.current = null
              void client.disconnect().catch(() => {})
            }
          },
        },
      })

      clientRef.current = client

      const buildStartBotParams = (bearerToken) => ({
        endpoint: VOICE_START_ENDPOINT,
        headers: new Headers({
          Authorization: `Bearer ${bearerToken}`,
          'Content-Type': 'application/json',
        }),
        requestData: {
          transport: 'webrtc',
          enableDefaultIceServers: true,
        },
      })

      let startResponse
      try {
        startResponse = await client.startBot(buildStartBotParams(activeBearerToken))
      } catch (startErr) {
        if (startErr?.status === 401) {
          const refreshedToken = await getValidAccessToken({ forceRefresh: true })
          if (refreshedToken && refreshedToken !== activeBearerToken) {
            activeBearerToken = refreshedToken
            accessTokenRef.current = refreshedToken
            startResponse = await client.startBot(buildStartBotParams(refreshedToken))
          } else {
            throw startErr
          }
        } else {
          throw startErr
        }
      }
      const resolvedSessionId =
        startResponse?.sessionId || startResponse?.session_id || null
      if (resolvedSessionId) {
        sessionIdRef.current = resolvedSessionId
      }
      if (!isCurrentAttempt()) {
        sessionIdRef.current = null
        await client.disconnect().catch(() => {})
        releaseBackendSession(resolvedSessionId, activeBearerToken)
        return
      }

      const normalizedStartResponse = normalizeStartBotIceConfig(startResponse)
      if (
        normalizedStartResponse &&
        typeof normalizedStartResponse === 'object' &&
        'iceConfig' in normalizedStartResponse &&
        Array.isArray(normalizedStartResponse.iceConfig?.iceServers)
      ) {
        transport.iceServers = normalizedStartResponse.iceConfig.iceServers
      }

      await client.connect(normalizedStartResponse)
      if (!isCurrentAttempt()) {
        await client.disconnect().catch(() => {})
        return
      }

      if (!hadError && statusRef.current !== 'error' && (webrtcConnected || client.connected)) {
        await ensureConnectedAudioState()
      }

      if (transport?.pc && typeof transport.pc.getStats === 'function' && isCurrentAttempt()) {
        diagTimerRef.current = setTimeout(async () => {
          if (!isCurrentAttempt() || !transport.pc) return
          try {
            const stats = await transport.pc.getStats()
            const summary = {}
            stats.forEach((report) => {
              if (report.type === 'outbound-rtp' && report.kind === 'audio') {
                summary.outboundPackets = report.packetsSent
                summary.outboundBytes = report.bytesSent
              } else if (report.type === 'inbound-rtp' && report.kind === 'audio') {
                summary.inboundPackets = report.packetsReceived
                summary.inboundBytes = report.bytesReceived
                summary.inboundPacketsLost = report.packetsLost
                summary.inboundJitterMs =
                  typeof report.jitter === 'number' ? Math.round(report.jitter * 1000) : undefined
              }
            })
            console.info('[VoiceDiag] WebRTC RTP stats (2s):', summary)
          } catch {
            // Ignore getStats errors when closing.
          }
        }, 2000)
      }
    } catch (err) {
      const failedSessionId = sessionIdRef.current
      sessionIdRef.current = null
      if (clientRef.current === client) {
        clientRef.current = null
      }
      if (fallbackMicStreamRef.current) {
        fallbackMicStreamRef.current.getTracks().forEach((t) => t.stop())
        fallbackMicStreamRef.current = null
      }
      await client?.disconnect().catch(() => {})
      releaseBackendSession(failedSessionId, activeBearerToken)
      clearAudioElement()
      if (isCurrentAttempt()) {
        setError(formatVoiceError(err))
        updateStatus('error')
        setBotSpeaking(false)
      }
    }
  }, [
    accessToken,
    attachAudioTrack,
    clearAudioElement,
    releaseBackendSession,
    syncRemoteAudioFromPeer,
    updateStatus,
    verifyAndEnsureMicTrack,
  ])

  function handleToggleMute() {
    const client = clientRef.current
    if (!client || status !== 'connected') return
    const nextEnabled = micMuted
    client.enableMic(nextEnabled)
    if (fallbackMicStreamRef.current) {
      fallbackMicStreamRef.current.getAudioTracks().forEach((track) => {
        track.enabled = nextEnabled
      })
    }
    setMicMuted(!nextEnabled)
  }

  function handleEnableAudio() {
    const audioEl = botAudioRef.current
    if (!audioEl) return
    audioEl
      .play?.()
      .then(() => setAudioBlocked(false))
      .catch(() => setAudioBlocked(true))
  }

  const meta = getStatusMeta(status, botSpeaking, micMuted)
  const isActive = status === 'connecting' || status === 'connected'

  return (
    <>
      {/* Hidden audio sink for incoming Gemini Live bot speech */}
      <audio ref={botAudioRef} autoPlay playsInline className="sr-only" aria-hidden="true" />

      {open && (
        <section
          id={panelId}
          role="region"
          aria-label="CareerGuard Voice Assistant"
          className="fixed inset-x-3 bottom-20 z-[26] overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-[var(--shadow-elevated)] sm:inset-x-auto sm:right-44 sm:w-80"
        >
          <div className="flex items-start justify-between gap-3 bg-navy-900 px-4 py-3.5 text-white">
            <div className="flex min-w-0 items-start gap-2.5">
              <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-brand-600/25 text-teal-300 ring-1 ring-teal-400/30">
                <Mic className="h-4 w-4" aria-hidden="true" />
              </span>
              <div className="min-w-0">
                <h2 className="text-sm font-semibold tracking-tight text-white">
                  Voice Assistant
                </h2>
                <p className="mt-0.5 text-xs text-slate-300">
                  Talk live with CareerGuard AI
                </p>
              </div>
            </div>

            <button
              type="button"
              onClick={() => setOpen(false)}
              aria-label="Minimize voice assistant"
              className="rounded-lg p-1.5 text-slate-300 transition hover:bg-white/10 hover:text-white focus:outline-none focus-visible:ring-2 focus-visible:ring-white"
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>

          <div className="space-y-3.5 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2">
              <div className="flex items-center gap-2 text-xs font-medium text-slate-800">
                <span className={`h-2.5 w-2.5 rounded-full ${meta.dotClass}`} aria-hidden="true" />
                <span>{meta.primary}</span>
                <span className="text-slate-400">·</span>
                <span className="text-slate-600">{meta.detail}</span>
              </div>

              {status === 'connected' && (
                <div className="flex items-center gap-1.5">
                  <span
                    className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
                      micMuted
                        ? 'bg-rose-100 text-rose-700'
                        : 'bg-emerald-100 text-emerald-700'
                    }`}
                  >
                    {micMuted ? 'Muted' : 'Unmuted'}
                  </span>
                  {botSpeaking && (
                    <Volume2 className="h-4 w-4 text-brand-600" aria-hidden="true" />
                  )}
                </div>
              )}
            </div>

            {error && <Alert variant="error">{error}</Alert>}

            {audioBlocked && status === 'connected' && (
              <button
                type="button"
                onClick={handleEnableAudio}
                className="w-full rounded-xl border border-amber-300 bg-amber-50 px-3 py-2 text-xs font-medium text-amber-900 hover:bg-amber-100"
              >
                Browser blocked audio autoplay — click to enable assistant audio
              </button>
            )}

            <p className="text-xs leading-relaxed text-slate-600">
              {status === 'connected'
                ? 'Your microphone is live. Ask questions about suspicious job offers, red flags, or how to verify recruiters.'
                : status === 'connecting'
                  ? 'Requesting microphone access and establishing a secure WebRTC audio session…'
                  : status === 'disconnected'
                    ? 'The voice session is disconnected. Start a new conversation whenever you are ready.'
                    : 'Start a real-time voice conversation using your microphone.'}
            </p>

            <div className="flex flex-col gap-2">
              {!isActive ? (
                <button
                  type="button"
                  onClick={handleStart}
                  className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-brand-600 px-4 py-2.5 text-sm font-semibold text-white shadow-xs transition hover:bg-brand-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 focus-visible:ring-offset-2"
                >
                  {status === 'error' ? (
                    <>
                      <RotateCcw className="h-4 w-4" aria-hidden="true" />
                      Retry connection
                    </>
                  ) : (
                    <>
                      <Phone className="h-4 w-4" aria-hidden="true" />
                      Start conversation
                    </>
                  )}
                </button>
              ) : (
                <div className="flex items-center gap-2">
                  {status === 'connected' && (
                    <button
                      type="button"
                      onClick={handleToggleMute}
                      aria-label={micMuted ? 'Unmute microphone' : 'Mute microphone'}
                      aria-pressed={micMuted}
                      className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-slate-300 bg-white px-3 py-2.5 text-sm font-medium text-slate-700 transition hover:bg-slate-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500"
                    >
                      {micMuted ? (
                        <>
                          <MicOff className="h-4 w-4 text-rose-600" aria-hidden="true" />
                          <span>Unmute</span>
                        </>
                      ) : (
                        <>
                          <Mic className="h-4 w-4 text-emerald-600" aria-hidden="true" />
                          <span>Mute</span>
                        </>
                      )}
                    </button>
                  )}

                  <button
                    type="button"
                    onClick={handleDisconnect}
                    className="inline-flex flex-1 items-center justify-center gap-2 rounded-xl bg-rose-600 px-4 py-2.5 text-sm font-semibold text-white shadow-xs transition hover:bg-rose-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-rose-500 focus-visible:ring-offset-2"
                  >
                    {status === 'connecting' ? (
                      <>
                        <Spinner className="h-4 w-4" />
                        <span>Cancel</span>
                      </>
                    ) : (
                      <>
                        <PhoneOff className="h-4 w-4" aria-hidden="true" />
                        <span>End conversation</span>
                      </>
                    )}
                  </button>
                </div>
              )}
            </div>
          </div>
        </section>
      )}

      {/* Floating voice launcher positioned beside HelpChatbot */}
      <button
        ref={launcherRef}
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        aria-expanded={open}
        aria-controls={panelId}
        aria-label={open ? 'Close Voice Assistant' : 'Open Voice Assistant'}
        className="fixed bottom-5 right-20 z-[25] inline-flex items-center gap-2 rounded-full bg-brand-600 px-4 py-3 text-sm font-semibold text-white shadow-[var(--shadow-elevated)] ring-1 ring-white/15 transition hover:bg-brand-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 focus-visible:ring-offset-2 sm:right-44"
      >
        {status === 'connected' && (
          <span className="h-2 w-2 rounded-full bg-emerald-300 animate-pulse" aria-hidden="true" />
        )}
        <Mic className="h-5 w-5" aria-hidden="true" />
        <span className="hidden sm:inline">
          {status === 'connected' ? 'Voice live' : 'Voice chat'}
        </span>
      </button>
    </>
  )
}
