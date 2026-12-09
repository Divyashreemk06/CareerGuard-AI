import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { useAuth } from '../hooks/useAuth'
import { API_BASE_URL } from '../services/api'
import VoiceAssistant, { normalizeIceServerUrl, sanitizeIceServers } from './VoiceAssistant'

const mockTransportInstances = []
const mockClientInstances = []

let nextStartBotImpl = async () => ({
  sessionId: 'sess-123',
  iceConfig: { iceServers: [{ urls: 'stun:stun.l.google.com:19302' }] },
})
let nextConnectImpl = async (client) => {
  client.connected = true
  client.options?.callbacks?.onConnected?.()
  return {}
}

vi.mock('@pipecat-ai/small-webrtc-transport', () => ({
  SmallWebRTCTransport: vi.fn().mockImplementation(function MockTransport(opts) {
    this.opts = opts
    this.iceServers = []
    mockTransportInstances.push(this)
  }),
}))

vi.mock('@pipecat-ai/client-js', () => ({
  PipecatClient: vi.fn().mockImplementation(function MockClient(options) {
    this.options = options
    this.connected = false
    this.isMicEnabled = true
    this.startBot = vi.fn((...args) => nextStartBotImpl(...args))
    this.connect = vi.fn((...args) => nextConnectImpl(this, ...args))
    this.disconnect = vi.fn(async () => {
      this.connected = false
    })
    this.enableMic = vi.fn((enabled) => {
      this.isMicEnabled = enabled
    })
    mockClientInstances.push(this)
  }),
}))

vi.mock('../hooks/useAuth', () => ({
  useAuth: vi.fn(),
}))

describe('VoiceAssistant', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockTransportInstances.length = 0
    mockClientInstances.length = 0
    nextStartBotImpl = async () => ({
      sessionId: 'sess-123',
      iceConfig: { iceServers: [{ urls: 'stun:stun.l.google.com:19302' }] },
    })
    nextConnectImpl = async (client) => {
      client.connected = true
      client.options?.callbacks?.onConnected?.()
      return {}
    }
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, status: 204 })))
    useAuth.mockReturnValue({
      session: { access_token: 'supabase-jwt-token' },
    })
  })

  afterEach(() => {
    vi.unstubAllEnvs()
    vi.unstubAllGlobals()
  })

  it('starts minimized, opens panel on click, and requires a valid access token', async () => {
    const user = userEvent.setup()
    useAuth.mockReturnValue({ session: null })

    render(<VoiceAssistant />)

    const launcher = screen.getByRole('button', { name: /open voice assistant/i })
    expect(launcher).toHaveAttribute('aria-expanded', 'false')

    await user.click(launcher)
    expect(screen.getByRole('region', { name: /careerguard voice assistant/i })).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /start conversation/i }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/sign in to start/i)
    expect(screen.getByText('Connection failed')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /retry connection/i })).toBeInTheDocument()
    expect(mockClientInstances).toHaveLength(0)

    await user.keyboard('{Escape}')
    expect(
      screen.queryByRole('region', { name: /careerguard voice assistant/i }),
    ).not.toBeInTheDocument()
  })

  it('shows Connecting until WebRTC connects, then Connected/Listening/Speaking/Muted/Disconnected', async () => {
    const user = userEvent.setup()
    let resolveConnect
    nextConnectImpl = () =>
      new Promise((resolve) => {
        resolveConnect = resolve
      })

    render(<VoiceAssistant />)

    await user.click(screen.getByRole('button', { name: /open voice assistant/i }))
    await user.click(screen.getByRole('button', { name: /start conversation/i }))

    await waitFor(() => {
      expect(mockClientInstances).toHaveLength(1)
    })
    const client = mockClientInstances[0]
    const transport = mockTransportInstances[0]

    expect(client.options.transport).toBe(transport)
    expect(client.options.enableMic).toBe(true)
    expect(client.options.enableCam).toBe(false)

    // Still connecting — must NOT display fake Connected state yet
    expect(screen.getByText('Connecting')).toBeInTheDocument()
    expect(screen.queryByText('Connected')).not.toBeInTheDocument()

    const startArgs = client.startBot.mock.calls[0][0]
    expect(startArgs.endpoint).toBe(`${API_BASE_URL.replace(/\/+$/, '')}/voice/start`)
    expect(startArgs.headers).toBeInstanceOf(Headers)
    expect(startArgs.headers.get('Authorization')).toBe('Bearer supabase-jwt-token')
    expect(startArgs.headers.get('Content-Type')).toBe('application/json')
    expect(startArgs.requestData).toEqual({
      transport: 'webrtc',
      enableDefaultIceServers: true,
    })

    // Complete WebRTC connection via SDK callback
    await act(async () => {
      client.connected = true
      client.options.callbacks.onConnected()
      resolveConnect({})
    })
    expect(client.connect).toHaveBeenCalledWith(
      expect.objectContaining({
        sessionId: 'sess-123',
        iceConfig: { iceServers: [{ urls: 'stun:stun.l.google.com:19302' }] },
      }),
    )
    expect(transport.iceServers).toEqual([{ urls: 'stun:stun.l.google.com:19302' }])

    expect(screen.getByText('Connected')).toBeInTheDocument()
    expect(screen.getByText('Listening')).toBeInTheDocument()
    expect(screen.getByText('Unmuted')).toBeInTheDocument()

    // Bot starts and stops speaking
    await act(async () => {
      client.options.callbacks.onBotStartedSpeaking()
    })
    expect(screen.getByText('Assistant speaking')).toBeInTheDocument()

    await act(async () => {
      client.options.callbacks.onBotStoppedSpeaking()
    })
    expect(screen.getByText('Listening')).toBeInTheDocument()

    // Toggle mic mute/unmute
    await user.click(screen.getByRole('button', { name: /mute microphone/i }))
    expect(client.enableMic).toHaveBeenCalledWith(false)
    expect(screen.getByText('Muted')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /unmute microphone/i }))
    expect(client.enableMic).toHaveBeenCalledWith(true)
    expect(screen.getByText('Unmuted')).toBeInTheDocument()

    // Disconnect cleanly -> Disconnected state & terminates backend session mapping
    await user.click(screen.getByRole('button', { name: /end conversation/i }))
    await waitFor(() => {
      expect(client.disconnect).toHaveBeenCalledTimes(1)
      expect(globalThis.fetch).toHaveBeenCalledWith(
        `${API_BASE_URL.replace(/\/+$/, '')}/voice/sessions/sess-123`,
        expect.objectContaining({
          method: 'DELETE',
          headers: { Authorization: 'Bearer supabase-jwt-token' },
        }),
      )
    })
    expect(screen.getByText('Disconnected')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /start conversation/i })).toBeInTheDocument()
  })

  it('shows friendly microphone error and Gemini auth guidance with Retry connection', async () => {
    const user = userEvent.setup()
    const deniedErr = new Error('Permission denied')
    deniedErr.name = 'NotAllowedError'
    nextStartBotImpl = async () => {
      throw deniedErr
    }

    render(<VoiceAssistant />)
    await user.click(screen.getByRole('button', { name: /open voice assistant/i }))
    await user.click(screen.getByRole('button', { name: /start conversation/i }))

    expect(await screen.findByRole('alert')).toHaveTextContent(/microphone permission was denied/i)
    expect(screen.getByText('Connection failed')).toBeInTheDocument()
    await waitFor(() => {
      expect(mockClientInstances[0].disconnect).toHaveBeenCalledTimes(1)
    })

    // Retry triggers new attempt; simulate Gemini API key failure
    nextStartBotImpl = async () => ({ sessionId: 'sess-retry' })
    nextConnectImpl = async (client) => {
      client.connected = true
      client.options.callbacks.onConnected()
      client.options.callbacks.onError({ data: { message: 'API_KEY_INVALID for Gemini' } })
    }

    await user.click(screen.getByRole('button', { name: /retry connection/i }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/gemini authentication failed/i)
    expect(screen.getByText('Connection failed')).toBeInTheDocument()

    // Simulate 502 Voice service unavailable error
    const unavailableErr = new Error('Voice service is unavailable.')
    unavailableErr.status = 502
    nextStartBotImpl = async () => {
      throw unavailableErr
    }
    await user.click(screen.getByRole('button', { name: /retry connection/i }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/voice service is unavailable/i)
    expect(screen.getByText('Connection failed')).toBeInTheDocument()
  })

  it('prevents duplicate sessions when connecting and disconnects on logout or unmount', async () => {
    const user = userEvent.setup()
    let resolveStart
    nextStartBotImpl = () =>
      new Promise((resolve) => {
        resolveStart = resolve
      })

    const { rerender, unmount } = render(<VoiceAssistant />)
    await user.click(screen.getByRole('button', { name: /open voice assistant/i }))
    await user.click(screen.getByRole('button', { name: /start conversation/i }))

    expect(screen.queryByRole('button', { name: /start conversation/i })).not.toBeInTheDocument()
    expect(screen.getByText('Connecting')).toBeInTheDocument()
    expect(mockClientInstances).toHaveLength(1)

    await act(async () => {
      resolveStart({ sessionId: 'sess-live' })
    })
    expect(await screen.findByText('Connected')).toBeInTheDocument()

    // Simulate logout -> session cleared -> disconnects active client automatically
    useAuth.mockReturnValue({ session: null })
    rerender(<VoiceAssistant />)

    await waitFor(() => {
      expect(mockClientInstances[0].disconnect).toHaveBeenCalledTimes(1)
    })
    expect(screen.getByText('Disconnected')).toBeInTheDocument()

    // Reconnect and verify unmount cleanup
    useAuth.mockReturnValue({ session: { access_token: 'token-2' } })
    nextStartBotImpl = async () => ({ sessionId: 'sess-2' })
    rerender(<VoiceAssistant />)
    await user.click(screen.getByRole('button', { name: /start conversation/i }))
    expect(await screen.findByText('Connected')).toBeInTheDocument()

    unmount()
    expect(mockClientInstances[1].disconnect).toHaveBeenCalledTimes(1)
  })

  it('uses VITE_API_BASE_URL for production cross-origin voice requests', async () => {
    const user = userEvent.setup()
    vi.stubEnv('VITE_API_BASE_URL', 'https://api.careerguard.example/api/v1/')
    vi.resetModules()

    const { useAuth: reloadedUseAuth } = await import('../hooks/useAuth')
    reloadedUseAuth.mockReturnValue({
      session: { access_token: 'prod-jwt-token' },
    })
    const { default: ReloadedVoiceAssistant } = await import('./VoiceAssistant')

    render(<ReloadedVoiceAssistant />)
    await user.click(screen.getByRole('button', { name: /open voice assistant/i }))
    await user.click(screen.getByRole('button', { name: /start conversation/i }))

    await waitFor(() => {
      expect(mockClientInstances).toHaveLength(1)
    })
    const startArgs = mockClientInstances[0].startBot.mock.calls[0][0]
    expect(startArgs.endpoint).toBe('https://api.careerguard.example/api/v1/voice/start')
    expect(mockTransportInstances[0].opts).toEqual({
      offerUrlTemplate: 'https://api.careerguard.example/api/v1/voice/sessions/:sessionId/api/offer',
    })
  })

  it('surfaces actionable session-expired guidance when offer signaling returns 404', async () => {
    const user = userEvent.setup()
    nextConnectImpl = async () => {
      const err = new Error('WebRTC offer rejected with status 404')
      err.status = 404
      throw err
    }

    render(<VoiceAssistant />)
    await user.click(screen.getByRole('button', { name: /open voice assistant/i }))
    await user.click(screen.getByRole('button', { name: /start conversation/i }))

    expect(await screen.findByRole('alert')).toHaveTextContent(/voice session expired/i)
    expect(screen.getByRole('button', { name: /retry connection/i })).toBeInTheDocument()
  })

  it('normalizes and filters malformed ICE server ports before RTCPeerConnection setup', async () => {
    const user = userEvent.setup()

    expect(normalizeIceServerUrl('turns://global.relay.metered.ca:443/?transport=tcp')).toBe(
      'turns:global.relay.metered.ca:443?transport=tcp',
    )
    expect(normalizeIceServerUrl('turn:global.relay.metered.ca:port')).toBeNull()
    expect(normalizeIceServerUrl('turn:global.relay.metered.ca:99999')).toBeNull()
    expect(
      sanitizeIceServers([
        { urls: 'stun:stun.relay.metered.ca:80' },
        {
          urls: 'turns://global.relay.metered.ca:443/?transport=tcp',
          username: 'u1',
          credential: 'c1',
        },
        { urls: 'turn:broken.example.com:invalid' },
      ]),
    ).toEqual([
      { urls: 'stun:stun.relay.metered.ca:80' },
      {
        urls: 'turns:global.relay.metered.ca:443?transport=tcp',
        username: 'u1',
        credential: 'c1',
      },
    ])

    nextStartBotImpl = async () => ({
      sessionId: 'sess-ice-clean',
      iceConfig: {
        iceServers: [
          { urls: 'stun://stun.relay.metered.ca:80/' },
          {
            urls: 'turns://global.relay.metered.ca:443/?transport=tcp',
            username: 'm-user',
            credential: 'm-cred',
          },
          { urls: 'turn:bad.relay.metered.ca:notaport', username: 'm-user', credential: 'm-cred' },
        ],
      },
    })

    render(<VoiceAssistant />)
    await user.click(screen.getByRole('button', { name: /open voice assistant/i }))
    await user.click(screen.getByRole('button', { name: /start conversation/i }))

    expect(await screen.findByText('Connected')).toBeInTheDocument()
    const expectedClean = [
      { urls: 'stun:stun.relay.metered.ca:80' },
      {
        urls: 'turns:global.relay.metered.ca:443?transport=tcp',
        username: 'm-user',
        credential: 'm-cred',
      },
    ]
    expect(mockTransportInstances[0].iceServers).toEqual(expectedClean)
    expect(mockClientInstances[0].connect).toHaveBeenCalledWith({
      sessionId: 'sess-ice-clean',
      iceConfig: { iceServers: expectedClean },
    })
  })

  it('recovers missing mic sender track via getUserMedia and attaches remote receiver audio', async () => {
    const user = userEvent.setup()
    const micTrack = { kind: 'audio', readyState: 'live', enabled: true, muted: false, stop: vi.fn() }
    const botTrack = { kind: 'audio', readyState: 'live', enabled: true, muted: false }
    const replaceTrack = vi.fn(async (track) => {
      sender.track = track
    })
    const sender = { track: null, replaceTrack }
    const mockPc = {
      getSenders: () => [sender],
      getReceivers: () => [{ track: botTrack }],
      getTransceivers: () => [{ mid: '0', sender, receiver: { track: botTrack } }],
      addEventListener: vi.fn(),
      getStats: vi.fn(async () => new Map()),
    }

    const originalMediaDevices = navigator.mediaDevices
    const originalMediaStream = globalThis.MediaStream
    const getUserMediaMock = vi.fn(async () => ({
      getAudioTracks: () => [micTrack],
      getTracks: () => [micTrack],
    }))
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: { getUserMedia: getUserMediaMock },
    })
    globalThis.MediaStream = class MockMediaStream {
      constructor(tracks) {
        this._tracks = tracks
      }
      getAudioTracks() {
        return this._tracks
      }
    }

    const playSpy = vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue(undefined)
    nextConnectImpl = async (client) => {
      mockTransportInstances[0].pc = mockPc
      client.connected = true
      client.options?.callbacks?.onConnected?.()
      return {}
    }

    try {
      render(<VoiceAssistant />)
      await user.click(screen.getByRole('button', { name: /open voice assistant/i }))
      await user.click(screen.getByRole('button', { name: /start conversation/i }))

      expect(await screen.findByText('Connected')).toBeInTheDocument()
      expect(getUserMediaMock).toHaveBeenCalledWith({ audio: true })
      expect(replaceTrack).toHaveBeenCalledWith(micTrack)
      expect(playSpy).toHaveBeenCalled()
    } finally {
      playSpy.mockRestore()
      Object.defineProperty(navigator, 'mediaDevices', {
        configurable: true,
        value: originalMediaDevices,
      })
      globalThis.MediaStream = originalMediaStream
    }
  })

  it('does not show Listening when WebRTC audio sender has no live microphone track', async () => {
    const user = userEvent.setup()
    const sender = { track: null, replaceTrack: vi.fn(async () => {}) }
    const mockPc = {
      getSenders: () => [sender],
      getReceivers: () => [],
      getTransceivers: () => [{ mid: '0', sender }],
      addEventListener: vi.fn(),
    }

    const originalMediaDevices = navigator.mediaDevices
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: {
        getUserMedia: vi.fn(async () => {
          throw new DOMException('Permission denied', 'NotAllowedError')
        }),
      },
    })

    nextConnectImpl = async (client) => {
      mockTransportInstances[0].pc = mockPc
      client.connected = true
      client.options?.callbacks?.onConnected?.()
      return {}
    }

    try {
      render(<VoiceAssistant />)
      await user.click(screen.getByRole('button', { name: /open voice assistant/i }))
      await user.click(screen.getByRole('button', { name: /start conversation/i }))

      expect(await screen.findByRole('alert')).toHaveTextContent(/microphone permission was denied/i)
      expect(screen.queryByText('Listening')).not.toBeInTheDocument()
      expect(screen.getByText('Connection failed')).toBeInTheDocument()
    } finally {
      Object.defineProperty(navigator, 'mediaDevices', {
        configurable: true,
        value: originalMediaDevices,
      })
    }
  })
})
