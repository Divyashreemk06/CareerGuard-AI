import { StrictMode } from 'react'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../services/api'
import { getChatbotSuggestions, sendChatbotQuery } from '../services/chatbot'
import HelpChatbot from './HelpChatbot'
import Modal from './ui/Modal'

vi.mock('../services/chatbot', () => ({
  getChatbotSuggestions: vi.fn(),
  sendChatbotQuery: vi.fn(),
}))

function createDeferred() {
  let resolve
  let reject
  const promise = new Promise((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

function renderChatbot({ initialEntries = ['/dashboard'], strictMode = false, extra = null } = {}) {
  const tree = (
    <MemoryRouter initialEntries={initialEntries}>
      <Routes>
        <Route
          path="/dashboard"
          element={
            <div>
              <h1>Dashboard View</h1>
              {extra}
              <HelpChatbot />
            </div>
          }
        />
        <Route
          path="/analyze"
          element={
            <div>
              <h1>Analyse Posting Page</h1>
              <HelpChatbot />
            </div>
          }
        />
      </Routes>
    </MemoryRouter>
  )
  return render(strictMode ? <StrictMode>{tree}</StrictMode> : tree)
}

const DEFAULT_SUGGESTIONS = {
  greeting: 'Welcome! Ask me how to use CareerGuard AI.',
  suggested_questions: ['What is CareerGuard AI?', 'How do I log out?'],
}

describe('HelpChatbot', () => {
  beforeEach(() => {
    vi.resetAllMocks()
  })

  it('opens and closes with button and Escape, restoring focus to launcher', async () => {
    const user = userEvent.setup()
    getChatbotSuggestions.mockResolvedValue(DEFAULT_SUGGESTIONS)

    renderChatbot()

    const launcher = screen.getByRole('button', { name: /open careerguard assistant/i })
    expect(screen.queryByRole('region', { name: /careerguard assistant/i })).not.toBeInTheDocument()
    expect(getChatbotSuggestions).not.toHaveBeenCalled()

    await user.click(launcher)
    const panel = await screen.findByRole('region', { name: /careerguard assistant/i })
    expect(panel).toBeInTheDocument()
    await waitFor(() => {
      expect(screen.getByLabelText(/ask a careerguard portal question/i)).toHaveFocus()
    })

    await user.keyboard('{Escape}')
    expect(screen.queryByRole('region', { name: /careerguard assistant/i })).not.toBeInTheDocument()
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /open careerguard assistant/i })).toHaveFocus()
    })

    // Re-open and close via header close button
    await user.click(screen.getByRole('button', { name: /open careerguard assistant/i }))
    expect(screen.getByRole('region', { name: /careerguard assistant/i })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /close assistant panel/i }))
    expect(screen.queryByRole('region', { name: /careerguard assistant/i })).not.toBeInTheDocument()
  })

  it('loads suggestions once on opening and avoids infinite retries on failure', async () => {
    const user = userEvent.setup()
    getChatbotSuggestions.mockRejectedValue(
      new ApiError(0, 'NETWORK_ERROR', 'Could not reach the server.'),
    )

    renderChatbot({ strictMode: true })

    await user.click(screen.getByRole('button', { name: /open careerguard assistant/i }))

    expect(
      await screen.findByText(/using offline starter prompts/i),
    ).toBeInTheDocument()
    expect(
      screen.getByText(/hi! ask me how to submit postings/i),
    ).toBeInTheDocument()

    // Wait an extra tick to confirm failed request never loops automatically
    await new Promise((r) => setTimeout(r, 30))
    expect(getChatbotSuggestions).toHaveBeenCalledTimes(1)
  })

  it('replaces fallback welcome on Retry when no user chat started, but keeps existing messages if user already chatted', async () => {
    const user = userEvent.setup()

    // Case A: Retry before sending any user message
    getChatbotSuggestions
      .mockRejectedValueOnce(new ApiError(0, 'NETWORK_ERROR', 'Could not reach the server.'))
      .mockResolvedValueOnce(DEFAULT_SUGGESTIONS)

    renderChatbot()
    await user.click(screen.getByRole('button', { name: /open careerguard assistant/i }))
    await screen.findByText(/using offline starter prompts/i)

    await user.click(screen.getByRole('button', { name: /^retry$/i }))

    expect(await screen.findByText(DEFAULT_SUGGESTIONS.greeting)).toBeInTheDocument()
    expect(screen.queryByText(/hi! ask me how to submit postings/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/using offline starter prompts/i)).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'How do I log out?' })).toBeInTheDocument()
  })

  it('preserves user conversation on suggestions Retry after user already sent a message, and clears stale banner on query success', async () => {
    const user = userEvent.setup()
    getChatbotSuggestions
      .mockRejectedValueOnce(new ApiError(0, 'NETWORK_ERROR', 'Could not reach the server.'))
      .mockResolvedValueOnce(DEFAULT_SUGGESTIONS)
    sendChatbotQuery
      .mockRejectedValueOnce(new ApiError(0, 'NETWORK_ERROR', 'Temporary error.'))
      .mockResolvedValueOnce({
        reply: 'Click Logout in the sidebar.',
        match_type: 'faq',
        matched: true,
        topic_id: 'logout',
        confidence: 0.95,
        suggested_routes: [],
        suggested_questions: [],
      })

    renderChatbot()
    await user.click(screen.getByRole('button', { name: /open careerguard assistant/i }))
    await screen.findByText(/using offline starter prompts/i)

    // User sends a message that temporarily fails; both bubbles/alerts coexist
    const textarea = screen.getByLabelText(/ask a careerguard portal question/i)
    await user.type(textarea, 'How do I log out?')
    await user.click(screen.getByRole('button', { name: /send message/i }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/could not reach the server\./i)

    // Click Retry on the offline starter prompts banner (first Retry button)
    const retryButtons = screen.getAllByRole('button', { name: /^retry$/i })
    await user.click(retryButtons[0])

    await waitFor(() => {
      expect(screen.queryByText(/using offline starter prompts/i)).not.toBeInTheDocument()
    })
    // User's existing message is preserved and welcome message was not duplicated
    expect(screen.getByText('How do I log out?')).toBeInTheDocument()
    expect(screen.queryByText(DEFAULT_SUGGESTIONS.greeting)).not.toBeInTheDocument()

    // Retrying the failed query succeeds cleanly
    await user.click(screen.getByRole('button', { name: /^retry$/i }))
    expect(await screen.findByText('Click Logout in the sidebar.')).toBeInTheDocument()
  })

  it('handles Enter to send and Shift+Enter for newline without submitting', async () => {
    const user = userEvent.setup()
    getChatbotSuggestions.mockResolvedValue(DEFAULT_SUGGESTIONS)
    sendChatbotQuery.mockResolvedValue({
      reply: 'Risk levels are low, medium, and high.',
      match_type: 'faq',
      matched: true,
      topic_id: 'risk_levels',
      confidence: 0.95,
      suggested_routes: [],
      suggested_questions: [],
    })

    renderChatbot()
    await user.click(screen.getByRole('button', { name: /open careerguard assistant/i }))
    await screen.findByText(DEFAULT_SUGGESTIONS.greeting)

    const textarea = screen.getByLabelText(/ask a careerguard portal question/i)
    await user.type(textarea, 'Line one{Shift>}{Enter}{/Shift}Line two')
    expect(sendChatbotQuery).not.toHaveBeenCalled()
    expect(textarea).toHaveValue('Line one\nLine two')

    await user.keyboard('{Enter}')
    await waitFor(() => {
      expect(sendChatbotQuery).toHaveBeenCalledTimes(1)
    })
    expect(sendChatbotQuery).toHaveBeenCalledWith(
      'Line one\nLine two',
      expect.objectContaining({ signal: expect.any(AbortSignal) }),
    )
    expect(await screen.findByText('Risk levels are low, medium, and high.')).toBeInTheDocument()
    expect(textarea).toHaveValue('')
  })

  it('shows loading state and prevents duplicate submissions while pending', async () => {
    const user = userEvent.setup()
    const deferred = createDeferred()
    getChatbotSuggestions.mockResolvedValue(DEFAULT_SUGGESTIONS)
    sendChatbotQuery.mockReturnValue(deferred.promise)

    renderChatbot()
    await user.click(screen.getByRole('button', { name: /open careerguard assistant/i }))
    await screen.findByText(DEFAULT_SUGGESTIONS.greeting)

    const textarea = screen.getByLabelText(/ask a careerguard portal question/i)
    await user.type(textarea, 'What are red flags?')
    await user.click(screen.getByRole('button', { name: /send message/i }))

    expect(screen.getByText(/finding answer/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /reset conversation/i })).toBeDisabled()
    expect(screen.getByRole('button', { name: /send message/i })).toBeDisabled()

    // Try hitting Enter with new text & clicking Send while request is still pending
    await user.type(textarea, 'Another question{Enter}')
    await user.click(screen.getByRole('button', { name: /send message/i }))
    expect(sendChatbotQuery).toHaveBeenCalledTimes(1)

    deferred.resolve({
      reply: 'Red flags are 10 deterministic rule checks.',
      match_type: 'faq',
      matched: true,
      topic_id: 'red_flags',
      confidence: 0.95,
      suggested_routes: [],
      suggested_questions: [],
    })

    expect(await screen.findByText('Red flags are 10 deterministic rule checks.')).toBeInTheDocument()
    expect(screen.queryByText(/finding answer/i)).not.toBeInTheDocument()
  })

  it('submits suggested question chips and navigates via sanitized route links only', async () => {
    const user = userEvent.setup()
    getChatbotSuggestions.mockResolvedValue(DEFAULT_SUGGESTIONS)
    sendChatbotQuery.mockResolvedValue({
      reply: 'Go to Analyse Job to paste and check a posting.',
      match_type: 'faq',
      matched: true,
      topic_id: 'analyze_posting',
      confidence: 0.95,
      suggested_routes: [
        { label: 'Open Analyse Job', path: '/analyze' },
        { label: 'Malicious Redirect', path: '//evil.example' },
      ],
      suggested_questions: ['What are red flags?'],
    })

    renderChatbot()
    await user.click(screen.getByRole('button', { name: /open careerguard assistant/i }))
    await screen.findByText(DEFAULT_SUGGESTIONS.greeting)

    await user.click(screen.getByRole('button', { name: 'What is CareerGuard AI?' }))
    expect(sendChatbotQuery).toHaveBeenCalledWith(
      'What is CareerGuard AI?',
      expect.any(Object),
    )

    const routeLink = await screen.findByRole('link', { name: /open analyse job/i })
    expect(screen.queryByRole('link', { name: /malicious redirect/i })).not.toBeInTheDocument()
    expect(screen.getByText('Portal Guide')).toBeInTheDocument()

    await user.click(routeLink)
    expect(screen.getByRole('heading', { name: 'Analyse Posting Page' })).toBeInTheDocument()
  })

  it('resets conversation and disables chips during reset fetch', async () => {
    const user = userEvent.setup()
    const resetDeferred = createDeferred()

    getChatbotSuggestions
      .mockResolvedValueOnce(DEFAULT_SUGGESTIONS)
      .mockReturnValueOnce(resetDeferred.promise)
    sendChatbotQuery.mockResolvedValue({
      reply: 'Click Logout in the sidebar.',
      match_type: 'faq',
      matched: true,
      topic_id: 'logout',
      confidence: 0.95,
      suggested_routes: [],
      suggested_questions: ['How do I register and log in?'],
    })

    renderChatbot()
    await user.click(screen.getByRole('button', { name: /open careerguard assistant/i }))
    await screen.findByText(DEFAULT_SUGGESTIONS.greeting)

    await user.click(screen.getByRole('button', { name: 'How do I log out?' }))
    expect(await screen.findByText('Click Logout in the sidebar.')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /reset conversation/i }))
    expect(screen.getByRole('button', { name: 'How do I register and log in?' })).toBeDisabled()

    resetDeferred.resolve({
      greeting: 'Fresh portal help session ready.',
      suggested_questions: ['What is CareerGuard AI?'],
    })

    expect(await screen.findByText('Fresh portal help session ready.')).toBeInTheDocument()
    expect(screen.queryByText('Click Logout in the sidebar.')).not.toBeInTheDocument()
  })

  it('aborts pending requests and ignores late resolutions on unmount', async () => {
    const user = userEvent.setup()
    const pendingQuery = createDeferred()
    let capturedSignal = null

    getChatbotSuggestions.mockResolvedValue(DEFAULT_SUGGESTIONS)
    sendChatbotQuery.mockImplementation((_msg, { signal } = {}) => {
      capturedSignal = signal
      return pendingQuery.promise
    })

    const consoleErrorSpy = vi.spyOn(console, 'error').mockImplementation(() => {})
    const { unmount } = renderChatbot()

    await user.click(screen.getByRole('button', { name: /open careerguard assistant/i }))
    await screen.findByText(DEFAULT_SUGGESTIONS.greeting)
    await user.click(screen.getByRole('button', { name: 'How do I log out?' }))

    expect(capturedSignal.aborted).toBe(false)
    unmount()
    expect(capturedSignal.aborted).toBe(true)

    pendingQuery.resolve({
      reply: 'Late reply',
      match_type: 'faq',
      matched: true,
      topic_id: 'logout',
      confidence: 0.95,
      suggested_routes: [],
      suggested_questions: [],
    })
    await new Promise((r) => setTimeout(r, 10))
    expect(consoleErrorSpy).not.toHaveBeenCalled()
    consoleErrorSpy.mockRestore()
  })

  it('aborts pending suggestions on unmount without stale state updates', async () => {
    const user = userEvent.setup()
    const pendingSuggestions = createDeferred()
    let capturedSignal = null

    getChatbotSuggestions.mockImplementation(({ signal } = {}) => {
      capturedSignal = signal
      return pendingSuggestions.promise
    })

    const consoleErrorSpy = vi.spyOn(console, 'error').mockImplementation(() => {})
    const { unmount } = renderChatbot()

    await user.click(screen.getByRole('button', { name: /open careerguard assistant/i }))
    expect(capturedSignal.aborted).toBe(false)

    unmount()
    expect(capturedSignal.aborted).toBe(true)

    pendingSuggestions.resolve(DEFAULT_SUGGESTIONS)
    await new Promise((r) => setTimeout(r, 10))
    expect(consoleErrorSpy).not.toHaveBeenCalled()
    consoleErrorSpy.mockRestore()
  })

  it('aborts pending suggestions when panel is closed and reloads cleanly when reopened', async () => {
    const user = userEvent.setup()
    const firstPending = createDeferred()
    let capturedSignal = null

    getChatbotSuggestions
      .mockImplementationOnce(({ signal } = {}) => {
        capturedSignal = signal
        signal?.addEventListener('abort', () => {
          firstPending.reject(new DOMException('Aborted', 'AbortError'))
        })
        return firstPending.promise
      })
      .mockResolvedValueOnce(DEFAULT_SUGGESTIONS)

    renderChatbot()

    // Open widget -> starts loading suggestions
    await user.click(screen.getByRole('button', { name: /open careerguard assistant/i }))
    expect(screen.getByText(/loading portal help topics/i)).toBeInTheDocument()
    expect(capturedSignal.aborted).toBe(false)

    // Close widget mid-flight -> aborts suggestions fetch cleanly without error state
    await user.click(screen.getByRole('button', { name: /close assistant panel/i }))
    expect(capturedSignal.aborted).toBe(true)
    await new Promise((r) => setTimeout(r, 10))

    // Reopen widget -> triggers a clean fetch and renders real suggestions without offline banner
    await user.click(screen.getByRole('button', { name: /open careerguard assistant/i }))
    expect(await screen.findByText(DEFAULT_SUGGESTIONS.greeting)).toBeInTheDocument()
    expect(screen.queryByText(/using offline starter prompts/i)).not.toBeInTheDocument()
    expect(getChatbotSuggestions).toHaveBeenCalledTimes(2)
  })

  it('handles 401, 422, 429, and network errors and retries without duplicating user message', async () => {
    const user = userEvent.setup()
    getChatbotSuggestions.mockResolvedValue(DEFAULT_SUGGESTIONS)

    sendChatbotQuery
      .mockRejectedValueOnce(new ApiError(401, 'UNAUTHENTICATED', 'Token expired.'))
      .mockRejectedValueOnce(
        new ApiError(422, 'VALIDATION_ERROR', 'Validation failed.', [
          { field: 'message', message: 'Message cannot be blank.' },
        ]),
      )
      .mockRejectedValueOnce(
        new ApiError(429, 'RATE_LIMITED', 'Chatbot rate limit of 30 requests per minute reached.'),
      )
      .mockRejectedValueOnce(new ApiError(0, 'NETWORK_ERROR', 'Network down'))
      .mockResolvedValueOnce({
        reply: 'Recovered answer.',
        match_type: 'faq',
        matched: true,
        topic_id: 'what_is_careerguard',
        confidence: 0.95,
        suggested_routes: [],
        suggested_questions: [],
      })

    renderChatbot()
    await user.click(screen.getByRole('button', { name: /open careerguard assistant/i }))
    await screen.findByText(DEFAULT_SUGGESTIONS.greeting)

    const textarea = screen.getByLabelText(/ask a careerguard portal question/i)

    // 401
    await user.type(textarea, 'Question one{Enter}')
    expect(
      await screen.findByText(/your session is no longer valid\. please sign in again\./i),
    ).toBeInTheDocument()

    // 422
    await user.type(textarea, 'Question two{Enter}')
    expect(await screen.findByText('Message cannot be blank.')).toBeInTheDocument()

    // 429
    await user.type(textarea, 'Question three{Enter}')
    expect(
      await screen.findByText('Chatbot rate limit of 30 requests per minute reached.'),
    ).toBeInTheDocument()

    // Network failure then retry
    await user.type(textarea, 'What is CareerGuard AI?{Enter}')
    expect(
      await screen.findByText(/could not reach the server/i),
    ).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /^retry$/i }))
    expect(await screen.findByText('Recovered answer.')).toBeInTheDocument()
    // Ensure Retry did NOT duplicate the user bubble
    expect(screen.getAllByText('What is CareerGuard AI?')).toHaveLength(1)
  })

  it('does not close on Escape when an open modal or mobile drawer is active', async () => {
    const user = userEvent.setup()
    getChatbotSuggestions.mockResolvedValue(DEFAULT_SUGGESTIONS)

    // 1. Active Modal
    const { unmount } = renderChatbot({
      extra: (
        <Modal open={true} onClose={() => {}} title="Confirm action">
          <p>Modal content</p>
        </Modal>
      ),
    })

    await user.click(screen.getByRole('button', { name: /open careerguard assistant/i }))
    expect(screen.getByRole('region', { name: /careerguard assistant/i })).toBeInTheDocument()

    await user.keyboard('{Escape}')
    expect(screen.getByRole('region', { name: /careerguard assistant/i })).toBeInTheDocument()
    unmount()

    // 2. Active Mobile Sidebar Drawer (aria-controls="app-sidebar" aria-expanded="true")
    renderChatbot({
      extra: (
        <button type="button" aria-controls="app-sidebar" aria-expanded="true">
          Mobile Drawer Open
        </button>
      ),
    })

    await user.click(screen.getByRole('button', { name: /open careerguard assistant/i }))
    expect(screen.getByRole('region', { name: /careerguard assistant/i })).toBeInTheDocument()

    await user.keyboard('{Escape}')
    expect(screen.getByRole('region', { name: /careerguard assistant/i })).toBeInTheDocument()
  })
})
