import { useCallback, useEffect, useId, useRef, useState } from 'react'
import {
  ArrowUpRight,
  HelpCircle,
  MessageCircle,
  RotateCcw,
  Send,
  X,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import { getChatbotSuggestions, sendChatbotQuery } from '../services/chatbot'
import { getApiErrorMessage } from '../utils/apiErrors'
import {
  FALLBACK_STARTER_QUESTIONS,
  FALLBACK_WELCOME,
  MATCH_TYPE_META,
  MAX_MESSAGE_LENGTH,
  formatChatError,
  normalizeQueryResponse,
  normalizeSuggestionsResponse,
} from '../utils/chatbot'
import Alert from './Alert'
import Spinner from './Spinner'
import { Badge } from './ui'

function createMessageId() {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  return `${Date.now()}-${Math.random().toString(36).slice(2, 9)}`
}

export default function HelpChatbot() {
  const panelId = useId()
  const inputId = useId()

  const launcherRef = useRef(null)
  const inputRef = useRef(null)
  const listRef = useRef(null)
  const mountedRef = useRef(true)

  const sendingRef = useRef(false)
  const suggestionsLoadingRef = useRef(false)
  const suggestionsAbortRef = useRef(null)
  const queryAbortRef = useRef(null)
  const suggestionsGenRef = useRef(0)
  const queryGenRef = useRef(0)

  const [open, setOpen] = useState(false)
  const [suggestionsStatus, setSuggestionsStatus] = useState('idle') // 'idle' | 'loading' | 'loaded' | 'error'
  const suggestionsStatusRef = useRef('idle')
  const [suggestionsError, setSuggestionsError] = useState(null)

  const [messages, setMessages] = useState([])
  const [input, setInput] = useState('')
  const [sending, setSending] = useState(false)
  const [queryError, setQueryError] = useState(null)
  const [lastFailedQuery, setLastFailedQuery] = useState(null)

  const loadingSuggestions = suggestionsStatus === 'loading'

  // Track mounted lifecycle cleanly under React StrictMode and abort pending fetches on unmount/logout.
  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
      suggestionsAbortRef.current?.abort()
      queryAbortRef.current?.abort()
    }
  }, [])

  const loadSuggestions = useCallback(async ({ resetConversation = false, externalSignal } = {}) => {
    suggestionsAbortRef.current?.abort()
    const controller = new AbortController()
    suggestionsAbortRef.current = controller

    const onExternalAbort = () => controller.abort()
    if (externalSignal) {
      if (externalSignal.aborted) {
        controller.abort()
      } else {
        externalSignal.addEventListener('abort', onExternalAbort, { once: true })
      }
    }

    const gen = ++suggestionsGenRef.current
    suggestionsLoadingRef.current = true
    suggestionsStatusRef.current = 'loading'
    setSuggestionsStatus('loading')
    setSuggestionsError(null)

    try {
      const data = await getChatbotSuggestions({ signal: controller.signal })
      if (!mountedRef.current || gen !== suggestionsGenRef.current) return
      if (controller.signal.aborted) {
        if (!resetConversation) {
          suggestionsStatusRef.current = 'idle'
          setSuggestionsStatus('idle')
        }
        return
      }

      const { greeting, starters } = normalizeSuggestionsResponse(data)
      setMessages((prev) => {
        const welcomeMsg = {
          id: createMessageId(),
          role: 'assistant',
          text: greeting,
          matchType: 'greeting',
          routes: [],
          followUps: starters,
          isFallbackWelcome: false,
        }
        if (resetConversation || prev.length === 0) return [welcomeMsg]
        const hasUserMessage = prev.some((msg) => msg.role === 'user')
        if (!hasUserMessage && prev.length === 1 && prev[0].isFallbackWelcome) {
          return [welcomeMsg]
        }
        return prev
      })
      suggestionsStatusRef.current = 'loaded'
      setSuggestionsStatus('loaded')
    } catch (error) {
      if (!mountedRef.current || gen !== suggestionsGenRef.current) return

      if (error?.name === 'AbortError' || controller.signal.aborted) {
        if (!resetConversation) {
          suggestionsStatusRef.current = 'idle'
          setSuggestionsStatus('idle')
        }
        return
      }

      setSuggestionsError(formatChatError(error, getApiErrorMessage))
      suggestionsStatusRef.current = 'error'
      setSuggestionsStatus('error')
      setMessages((prev) => {
        if (!resetConversation && prev.length > 0) return prev
        return [
          {
            id: createMessageId(),
            role: 'assistant',
            text: FALLBACK_WELCOME,
            matchType: 'greeting',
            routes: [],
            followUps: FALLBACK_STARTER_QUESTIONS,
            isFallbackWelcome: true,
          },
        ]
      })
    } finally {
      if (externalSignal) {
        externalSignal.removeEventListener('abort', onExternalAbort)
      }
      if (suggestionsAbortRef.current === controller) {
        suggestionsAbortRef.current = null
      }
      if (gen === suggestionsGenRef.current) {
        suggestionsLoadingRef.current = false
      }
    }
  }, [])

  // Fetch initial suggestions once on first open; failed loads stay in 'error' until explicit Retry/Reset.
  useEffect(() => {
    if (!open || suggestionsStatusRef.current !== 'idle') return undefined
    const controller = new AbortController()
    loadSuggestions({ externalSignal: controller.signal })
    return () => {
      if (suggestionsStatusRef.current === 'loading') {
        suggestionsStatusRef.current = 'idle'
        controller.abort()
      }
    }
  }, [open, loadSuggestions])

  // Move focus into the message box when opened; close on Escape only when topmost interactive layer.
  useEffect(() => {
    if (!open) return undefined
    const frameId = window.requestAnimationFrame(() => {
      inputRef.current?.focus()
    })
    const handleKeyDown = (event) => {
      if (event.key !== 'Escape') return
      if (
        document.querySelector(
          '[aria-modal="true"], [aria-controls="app-sidebar"][aria-expanded="true"]',
        )
      ) {
        return
      }
      setOpen(false)
      window.requestAnimationFrame(() => launcherRef.current?.focus())
    }
    document.addEventListener('keydown', handleKeyDown)
    return () => {
      window.cancelAnimationFrame(frameId)
      document.removeEventListener('keydown', handleKeyDown)
    }
  }, [open])

  // Keep the latest reply visible inside the chat log container without scrolling the outer page.
  useEffect(() => {
    if (open && listRef.current) {
      listRef.current.scrollTop = listRef.current.scrollHeight
    }
  }, [open, messages, sending, queryError])

  const submitMessage = useCallback(async (rawText, { isRetry = false } = {}) => {
    const cleaned = rawText.trim()
    if (!cleaned || sendingRef.current || suggestionsLoadingRef.current) return
    if (cleaned.length > MAX_MESSAGE_LENGTH) {
      setQueryError(`Message must be at most ${MAX_MESSAGE_LENGTH} characters.`)
      return
    }

    queryAbortRef.current?.abort()
    const controller = new AbortController()
    queryAbortRef.current = controller
    const gen = ++queryGenRef.current

    sendingRef.current = true
    setSending(true)
    setQueryError(null)
    setLastFailedQuery(null)

    if (!isRetry) {
      setMessages((prev) => [
        ...prev,
        { id: createMessageId(), role: 'user', text: cleaned },
      ])
      setInput('')
    }

    try {
      const res = await sendChatbotQuery(cleaned, { signal: controller.signal })
      if (!mountedRef.current || controller.signal.aborted || gen !== queryGenRef.current) return

      const normalized = normalizeQueryResponse(res)
      setSuggestionsError(null)
      setMessages((prev) => [
        ...prev,
        {
          id: createMessageId(),
          role: 'assistant',
          text: normalized.reply,
          matchType: normalized.matchType,
          routes: normalized.routes,
          followUps: normalized.followUps,
        },
      ])
    } catch (error) {
      if (!mountedRef.current || gen !== queryGenRef.current) return
      if (error?.name === 'AbortError' || controller.signal.aborted) return

      setQueryError(formatChatError(error, getApiErrorMessage))
      setLastFailedQuery(cleaned)
    } finally {
      if (queryAbortRef.current === controller) {
        queryAbortRef.current = null
      }
      if (gen === queryGenRef.current) {
        sendingRef.current = false
        if (mountedRef.current) {
          setSending(false)
        }
      }
    }
  }, [])

  function handleFormSubmit(event) {
    event.preventDefault()
    submitMessage(input)
  }

  function handleTextareaKeyDown(event) {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent?.isComposing) {
      event.preventDefault()
      submitMessage(input)
    }
  }

  function handleReset() {
    if (sendingRef.current || suggestionsLoadingRef.current) return
    queryAbortRef.current?.abort()
    queryGenRef.current += 1
    sendingRef.current = false
    setSending(false)
    setQueryError(null)
    setLastFailedQuery(null)
    setInput('')
    loadSuggestions({ resetConversation: true })
  }

  function handleRouteClick() {
    if (typeof window !== 'undefined' && window.innerWidth < 640) {
      setOpen(false)
    }
  }

  const trimmedLength = input.trim().length

  return (
    <>
      {open && (
        <section
          id={panelId}
          role="region"
          aria-label="CareerGuard Assistant"
          className="fixed inset-x-3 bottom-20 z-[25] flex max-h-[75dvh] flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-[var(--shadow-elevated)] sm:inset-x-auto sm:right-5 sm:w-[24rem] sm:max-h-[34rem]"
        >
          {/* Header */}
          <div className="flex items-start justify-between gap-3 bg-navy-900 px-4 py-3.5 text-white">
            <div className="flex min-w-0 items-start gap-2.5">
              <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-teal-600/20 text-teal-300 ring-1 ring-teal-500/30">
                <HelpCircle className="h-4 w-4" aria-hidden="true" />
              </span>
              <div className="min-w-0">
                <h2 className="text-sm font-semibold tracking-tight text-white">
                  CareerGuard Assistant
                </h2>
                <p className="mt-0.5 text-xs leading-snug text-slate-300">
                  Helps you navigate and use the CareerGuard AI portal.
                </p>
              </div>
            </div>

            <div className="flex shrink-0 items-center gap-1">
              <button
                type="button"
                onClick={handleReset}
                disabled={sending || loadingSuggestions}
                aria-label="Reset conversation"
                title="Reset conversation"
                className="rounded-lg p-1.5 text-slate-300 transition hover:bg-white/10 hover:text-white focus:outline-none focus-visible:ring-2 focus-visible:ring-white disabled:cursor-not-allowed disabled:opacity-50"
              >
                <RotateCcw className="h-4 w-4" aria-hidden="true" />
              </button>
              <button
                type="button"
                onClick={() => {
                  setOpen(false)
                  window.requestAnimationFrame(() => launcherRef.current?.focus())
                }}
                aria-label="Close assistant panel"
                className="rounded-lg p-1.5 text-slate-300 transition hover:bg-white/10 hover:text-white focus:outline-none focus-visible:ring-2 focus-visible:ring-white"
              >
                <X className="h-4 w-4" aria-hidden="true" />
              </button>
            </div>
          </div>

          {/* Conversation area */}
          <div
            ref={listRef}
            role="log"
            aria-live="polite"
            aria-label="Assistant messages"
            className="flex-1 space-y-3.5 overflow-y-auto px-4 py-4"
          >
            {loadingSuggestions && messages.length === 0 && (
              <div className="flex items-center gap-2 rounded-xl border border-slate-200/80 bg-slate-50 px-3.5 py-3 text-xs text-slate-600">
                <Spinner className="h-4 w-4 text-brand-600" />
                <span>Loading portal help topics…</span>
              </div>
            )}

            {suggestionsError && (
              <Alert variant="info" className="text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span>Using offline starter prompts ({suggestionsError})</span>
                  <button
                    type="button"
                    onClick={() => loadSuggestions()}
                    disabled={loadingSuggestions || sending}
                    className="shrink-0 rounded font-semibold underline hover:no-underline focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 disabled:opacity-50"
                  >
                    Retry
                  </button>
                </div>
              </Alert>
            )}

            {messages.map((msg, index) => {
              const isUser = msg.role === 'user'
              const isLatestAssistant = !isUser && index === messages.length - 1
              const matchMeta = !isUser ? MATCH_TYPE_META[msg.matchType] : null

              return (
                <div
                  key={msg.id}
                  className={`flex flex-col ${isUser ? 'items-end' : 'items-start'}`}
                >
                  <div
                    className={`max-w-[90%] rounded-2xl px-3.5 py-2.5 text-sm leading-relaxed ${
                      isUser
                        ? 'rounded-br-sm bg-brand-600 text-white'
                        : 'rounded-bl-sm border border-slate-200/80 bg-slate-50 text-slate-800'
                    }`}
                  >
                    {!isUser && matchMeta && (
                      <div className="mb-1.5">
                        <Badge variant={matchMeta.variant} className="px-2 py-0 text-[10px]">
                          {matchMeta.label}
                        </Badge>
                      </div>
                    )}

                    <p className="whitespace-pre-line">{msg.text}</p>

                    {!isUser && msg.routes?.length > 0 && (
                      <div className="mt-2.5 flex flex-wrap gap-1.5">
                        {msg.routes.map((route) => (
                          <Link
                            key={`${msg.id}-${route.path}-${route.label}`}
                            to={route.path}
                            onClick={handleRouteClick}
                            className="inline-flex items-center gap-1 rounded-lg border border-brand-200 bg-white px-2.5 py-1 text-xs font-semibold text-brand-700 transition hover:border-brand-300 hover:bg-brand-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500"
                          >
                            {route.label}
                            <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
                          </Link>
                        ))}
                      </div>
                    )}
                  </div>

                  {isLatestAssistant && msg.followUps?.length > 0 && (
                    <div
                      className="mt-2 flex flex-wrap gap-1.5"
                      aria-label="Suggested questions"
                    >
                      {msg.followUps.map((question) => (
                        <button
                          key={`${msg.id}-${question}`}
                          type="button"
                          disabled={sending || loadingSuggestions}
                          onClick={() => submitMessage(question)}
                          className="rounded-full border border-slate-200 bg-white px-2.5 py-1 text-left text-xs font-medium text-slate-700 transition hover:border-brand-300 hover:bg-brand-50 hover:text-brand-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 disabled:cursor-not-allowed disabled:opacity-50"
                        >
                          {question}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              )
            })}

            {sending && (
              <div className="flex items-start">
                <div className="inline-flex items-center gap-2 rounded-2xl rounded-bl-sm border border-slate-200/80 bg-slate-50 px-3.5 py-2.5 text-xs text-slate-600">
                  <Spinner className="h-3.5 w-3.5 text-brand-600" />
                  <span>Finding answer…</span>
                </div>
              </div>
            )}

            {queryError && (
              <Alert variant="error" className="text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span>{queryError}</span>
                  {lastFailedQuery && (
                    <button
                      type="button"
                      disabled={sending || loadingSuggestions}
                      onClick={() => submitMessage(lastFailedQuery, { isRetry: true })}
                      className="shrink-0 rounded font-semibold underline hover:no-underline focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 disabled:opacity-50"
                    >
                      Retry
                    </button>
                  )}
                </div>
              </Alert>
            )}
          </div>

          {/* Input composer */}
          <form
            onSubmit={handleFormSubmit}
            className="border-t border-slate-200/80 bg-slate-50/70 p-3"
          >
            <div className="flex items-end gap-2">
              <div className="min-w-0 flex-1">
                <label htmlFor={inputId} className="sr-only">
                  Ask a CareerGuard portal question
                </label>
                <textarea
                  ref={inputRef}
                  id={inputId}
                  rows={2}
                  maxLength={MAX_MESSAGE_LENGTH}
                  value={input}
                  onChange={(event) => {
                    setInput(event.target.value)
                    if (queryError) setQueryError(null)
                  }}
                  onKeyDown={handleTextareaKeyDown}
                  placeholder="Ask how to use CareerGuard AI…"
                  className="block w-full resize-none rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-brand-600 focus:outline-none focus:ring-2 focus:ring-brand-100"
                />
              </div>

              <button
                type="submit"
                disabled={sending || loadingSuggestions || trimmedLength === 0}
                aria-label="Send message"
                className="inline-flex h-10 shrink-0 items-center justify-center gap-1.5 rounded-xl bg-brand-600 px-3.5 text-sm font-semibold text-white shadow-xs transition hover:bg-brand-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {sending ? (
                  <Spinner className="h-4 w-4" />
                ) : (
                  <Send className="h-4 w-4" aria-hidden="true" />
                )}
                <span className="sr-only sm:not-sr-only">Send</span>
              </button>
            </div>

            <div className="mt-1.5 flex items-center justify-between text-[11px] text-slate-500">
              <span>Portal navigation &amp; FAQ only · Enter to send</span>
              {trimmedLength >= 400 && (
                <span className="font-mono">
                  {trimmedLength}/{MAX_MESSAGE_LENGTH}
                </span>
              )}
            </div>
          </form>
        </section>
      )}

      {/* Floating launcher */}
      <button
        ref={launcherRef}
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        aria-expanded={open}
        aria-controls={panelId}
        aria-label={open ? 'Close CareerGuard Assistant' : 'Open CareerGuard Assistant'}
        className="fixed bottom-5 right-5 z-[25] inline-flex items-center gap-2 rounded-full bg-navy-900 px-4 py-3 text-sm font-semibold text-white shadow-[var(--shadow-elevated)] ring-1 ring-white/10 transition hover:bg-navy-800 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 focus-visible:ring-offset-2"
      >
        {open ? (
          <X className="h-5 w-5" aria-hidden="true" />
        ) : (
          <MessageCircle className="h-5 w-5 text-teal-300" aria-hidden="true" />
        )}
        <span className="hidden sm:inline">{open ? 'Close help' : 'Portal help'}</span>
      </button>
    </>
  )
}
