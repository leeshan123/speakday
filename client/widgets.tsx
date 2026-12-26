import { useContext, useEffect, useState, useRef, ReactNode } from 'react'
import {
  Check,
  Copy,
  Volume2,
  Mic as Microphone,
  Square,
  X,
  LoaderCircle,
  ArrowUpRight,
  Bookmark,
  ChevronRight,
  Monitor,
  MessagesSquare,
  BookCheck,
  AudioLines,
  Ear,
} from 'lucide-react'
import { api, DemoMode, Item, Result, Status, startMic, Mic, msg, speak } from './lib'
import { usePlan } from './Plan'

export function Modal({
  children,
  close,
  title,
}: {
  children: ReactNode
  close: () => void
  title: string
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const d = dialog.current!
    d.showModal()
    return () => d.close()
  }, [])
  return (
    <dialog
      ref={dialog}
      onCancel={close}
      aria-label={title}
      onClick={(e) => {
        if (e.target === dialog.current) close()
      }}
    >
      <div className="modal">
        <div className="split">
          <h2>{title}</h2>
          <button aria-label="닫기" className="icon" onClick={close}>
            <X />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  )
}

export function ErrorText({ error }: { error?: string }) {
  return error ? (
    <p className="notice bad" role="alert">
      {error}
    </p>
  ) : null
}
export function Sound({ value }: { value: string }) {
  const [err, setErr] = useState('')
  return (
    <>
      <button
        title="영어 읽어주기"
        aria-label="영어 읽어주기"
        className="icon"
        onClick={() => {
          try {
            speak(value)
            setErr('')
          } catch (e) {
            setErr(msg(e))
          }
        }}
      >
        <Volume2 size={18} />
      </button>
      {err && <small>{err}</small>}
    </>
  )
}
export function Mark({ selected, change }: { selected: boolean; change: () => void }) {
  const label = selected ? '저장 취소' : '표현 저장'
  return (
    <button
      className={'icon ' + (selected ? 'accent' : '')}
      onClick={change}
      aria-label={label}
      title={label}
    >
      <Bookmark size={18} fill={selected ? 'currentColor' : 'none'} />
    </button>
  )
}
export function Source({ x }: { x: Item }) {
  if (useContext(DemoMode))
    return (
      <span className="muted">
        {x.book} · {x.id}번
      </span>
    )
  return (
    <a className="source" href={'/api/source/' + x.id + '#page=' + x.page} target="_blank" rel="noreferrer">
      {x.book} · {x.page}쪽 {x.row}행 <ArrowUpRight size={13} />
    </a>
  )
}
const modelLabels: Record<string, string> = {
  'small.en': 'Small',
  'medium.en': 'Medium',
  'large-v3-turbo': 'Turbo',
  'base.en': 'Base',
}
export const modelLabel = (name: string) => modelLabels[name] || name

export function SpeechCandidates({
  url,
  answer,
  active,
  selfCheck,
  disabled,
  onPick,
}: {
  url: string
  answer: string
  active: boolean
  selfCheck?: boolean
  disabled?: boolean
  onPick?: (answer: string, speech: boolean) => void
}) {
  const [choices, setChoices] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState('load')
  const [error, setError] = useState('')
  const request = useRef(0)
  const hasAnswer = !!answer.trim()
  async function read(retry: boolean) {
    const id = ++request.current
    setBusy(retry ? 'decode' : 'load')
    setError('')
    try {
      const result = await api(url, retry ? {} : undefined)
      if (request.current !== id) return
      setChoices(result.candidates)
      if (retry && !Object.keys(result.candidates).length)
        setError('문장을 알아듣지 못했어요. 녹음을 듣고 직접 입력해 주세요.')
    } catch (e) {
      if (request.current === id) setError(msg(e))
    } finally {
      if (request.current === id) setBusy('')
    }
  }
  useEffect(() => {
    setChoices({})
    void read(false)
    return () => {
      request.current++
    }
  }, [url, hasAnswer])
  const rows = Object.entries(choices)
  const count = rows.length
  const draft = rows[0]?.[1]
  const comparing = active && !!count
  return (
    <details className="speechCandidates">
      <summary>
        음성 인식 결과 · {busy === 'load' ? '확인 중' : count + '/3'}
        {comparing && count > 1 && <span>함께 비교</span>}
      </summary>
      <div className="choices">
        {rows.map(([key, text]) => (
          <div key={key} className="speechChoice">
            <strong>{modelLabel(key)}</strong>
            <span lang="en">{text}</span>
            {onPick && (
              <button
                type="button"
                className="link"
                disabled={disabled || !!busy || (!active && answer === text)}
                onClick={() => onPick(text, false)}
              >
                {!active && answer === text ? '확정한 문장' : '이 문장 사용'}
              </button>
            )}
          </div>
        ))}
        {count > 0 && (
          <small>
            {selfCheck
              ? '실제로 말한 문장을 골라 보세요. 여기서는 스스로 확인해요.'
              : comparing
                ? count > 1
                  ? 'Codex가 문제와 문맥을 보고 채점할 문장을 골라요. 확실하지 않으면 채점을 보류해요.'
                  : '인식된 문장 한 개로 첨삭해요.'
                : '직접 입력하거나 고른 답변만 채점해요.'}
          </small>
        )}
        {count < 3 && !busy && (
          <small>
            {count ? '일부 모델의 인식 결과가 없어요.' : '저장된 인식 결과가 없어요.'} 다시 인식해도 입력한
            답변은 유지돼요.
          </small>
        )}
        <div className="row wrap">
          {count < 3 && (
            <button
              type="button"
              className="secondary"
              disabled={disabled || !!busy}
              onClick={() => read(true)}
            >
              {busy === 'decode' ? 'Mac에서 인식 중…' : '세 모델로 다시 인식'}
            </button>
          )}
          {onPick && !selfCheck && !active && count > 1 && (
            <button
              type="button"
              className="secondary"
              disabled={disabled || !!busy}
              onClick={() => onPick(draft, true)}
            >
              인식 초안으로 바꾸고 함께 비교
            </button>
          )}
        </div>
        <ErrorText error={error} />
      </div>
    </details>
  )
}

export function SpeechDecision({ result }: { result: Result }) {
  if (!result.speech_answer || !result.speech_source || result.speech_hold) return null
  return (
    <section className="speechDecision">
      <strong>채점 기준 · {modelLabel(result.speech_source)}</strong>
      <div className="english" lang="en">
        {result.speech_answer}
      </div>
      {result.speech_reason && <p>{result.speech_reason}</p>}
    </section>
  )
}

export function SpeechCheck({
  active,
  onChange,
  disabled,
}: {
  active: boolean
  onChange: (enabled: boolean) => void
  disabled?: boolean
}) {
  return (
    <div className="speechCheck">
      <span>
        {active ? <AudioLines size={17} /> : <Check size={17} />}
        {active ? '첨삭할 때 음성 인식 오류도 확인해요.' : '입력한 문장 그대로 첨삭해요.'}
      </span>
      <button type="button" className="link" disabled={disabled} onClick={() => onChange(!active)}>
        {active ? '말한 그대로예요' : '인식 오류 검사 켜기'}
      </button>
    </div>
  )
}

export function SpeechNotice({ result }: { result: Result }) {
  if (!result.speech_hold && !result.speech_suggestion) return null
  return (
    <section className="speechNotice">
      <strong>
        <Ear size={17} /> 음성 인식 오류 의심 · 채점 보류
      </strong>
      <p>{result.reason}</p>
      {result.speech_suggestion && (
        <div className="english" lang="en">
          {result.speech_suggestion}
        </div>
      )}
      <small>
        {result.speech_suggestion && '이 문장은 추정이에요. '}녹음을 듣고 말한 문장을 확인해 주세요. 점수와
        오답 집계에서 뺐어요.
      </small>
    </section>
  )
}

export function Feedback({ x, r }: { x?: Item; r: Result }) {
  return (
    <div className="feedback">
      <SpeechDecision result={r} />
      <SpeechNotice result={r} />
      {r.corrected && (
        <section>
          <strong>내 답변 교정본</strong>
          <div className="english">
            {r.corrected} <Sound value={r.corrected} />
          </div>
        </section>
      )}
      {r.good && <p className="accent">{r.good}</p>}
      {r.reason && !r.speech_hold && !r.speech_suggestion && <p>{r.reason}</p>}
      {r.expanded && (
        <section className="suggest">
          <strong>{r.verdict === 'blank' ? '이렇게 시작해 보세요' : 'AL 목표 예시'}</strong>
          <div className="english">
            {r.expanded} <Sound value={r.expanded} />
          </div>
        </section>
      )}
      {x && (
        <section className="reference">
          <div className="split wrap">
            <strong>교재 원문</strong>
            <Source x={x} />
          </div>
          <div className="english">
            {x.en} <Sound value={x.en} />
          </div>
          <p>
            <b>{x.phrase}</b>{' '}
            {r.speech_hold || r.speech_suggestion
              ? '· 활용 여부 확인 대기'
              : r.used
                ? '· 직접 활용했어요'
                : '· 다음에 써 보세요'}
          </p>
          {r.reminder && r.reminder !== x.phrase && <p>{r.reminder}</p>}
        </section>
      )}
    </div>
  )
}

export function Recorder({
  audio,
  onResult,
  maxSeconds,
  lock,
}: {
  audio?: string
  onResult: (text: string, name: string, seconds: number) => void
  maxSeconds?: number
  lock?: (v: boolean) => void
}) {
  const mic = useRef<Mic | null>(null),
    alive = useRef(true)
  const [state, set] = useState(''),
    [sec, time] = useState(0),
    [err, issue] = useState(''),
    [retry, setRetry] = useState<Blob>()
  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
      mic.current?.close()
      lock?.(false)
    }
  }, [])
  useEffect(() => {
    if (state !== 'rec') return
    const id = setInterval(() => time((t) => t + 1), 1000)
    return () => clearInterval(id)
  }, [state])
  useEffect(() => {
    if (sec >= (maxSeconds || 145) && state === 'rec') void stop()
  }, [sec])
  const begin = async () => {
    issue('')
    time(0)
    set('wait')
    lock?.(true)
    try {
      window.speechSynthesis?.cancel()
      const m = await startMic()
      if (!alive.current) {
        m.close()
        return
      }
      mic.current = m
      m.begin()
      set('rec')
    } catch {
      mic.current?.close()
      issue('마이크에 연결하지 못했어요. 브라우저의 마이크 권한을 확인하거나 직접 입력해 주세요.')
      set('')
      lock?.(false)
    }
  }
  const send = async (blob: Blob) => {
    set('send')
    lock?.(true)
    issue('')
    setRetry(blob)
    try {
      const form = new FormData()
      form.append('audio', blob, 'voice.wav')
      const r = await api('/api/transcribe', form)
      if (alive.current) {
        onResult(r.text, r.name, Math.max(1, Math.round((blob.size - 44) / 32000)))
        setRetry(undefined)
        if (!r.text) issue(r.message || '소리가 작거나 말이 인식되지 않았어요. 녹음을 듣고 수정해 주세요.')
      }
    } catch (e) {
      issue(msg(e))
    } finally {
      set('')
      lock?.(false)
    }
  }
  const stop = async () => {
    try {
      const blob = await mic.current!.end()
      mic.current?.close()
      await send(blob)
    } catch (e) {
      issue(msg(e))
      mic.current?.close()
      set('')
      lock?.(false)
    }
  }
  return (
    <div className="record">
      {maxSeconds && (
        <div className="paceClock">
          <span>
            {state === 'rec' ? '남은 시간' : '말하기 제한 시간'}{' '}
            <b>{Math.max(0, maxSeconds - (state === 'rec' ? sec : 0))}초</b>
          </span>
          <progress max={maxSeconds} value={state === 'rec' ? Math.max(0, maxSeconds - sec) : maxSeconds} />
          <small>녹음과 함께 시작하고 시간이 끝나면 자동으로 멈춰요.</small>
        </div>
      )}
      <div className="row wrap">
        <button
          className={'recBtn ' + (state === 'rec' ? 'live' : '')}
          disabled={state === 'send' || state === 'wait'}
          onClick={state === 'rec' ? stop : begin}
        >
          {state === 'rec' ? (
            <>
              <Square size={14} fill="currentColor" /> 녹음 마치기 · {Math.floor(sec / 60)}:
              {String(sec % 60).padStart(2, '0')}
            </>
          ) : state ? (
            <>
              <LoaderCircle className="spin" size={17} />
              {state === 'send' ? 'Mac에서 세 모델로 인식 중' : '마이크 연결 중'}
            </>
          ) : (
            <>
              <Microphone size={18} />
              {audio ? '다시 녹음' : '녹음 시작'}
            </>
          )}
        </button>
        {audio && !state && <audio className="clip" controls src={'/api/voice/' + audio} />}
        {!audio && !state && <span className="muted">또는 아래에 직접 입력하세요.</span>}
        {retry && !state && (
          <button className="secondary" onClick={() => send(retry)}>
            녹음 저장 재시도
          </button>
        )}
      </div>
      <ErrorText error={err} />
    </div>
  )
}

export function GradeBox({
  url,
  body,
  status,
  onDone,
  label = '세트 첨삭받기',
  reference = false,
  disabled = false,
}: {
  url: string
  body: any
  status: Status | null
  onDone: (v: any) => void
  label?: string
  reference?: boolean
  disabled?: boolean
}) {
  const [busy, setBusy] = useState(''),
    [error, issue] = useState(''),
    [prompt, show] = useState(''),
    [json, setJson] = useState(''),
    [copied, copy] = useState(false)
  const plan = usePlan()
  const running = useRef(false)
  const run = async (engine: string) => {
    if (running.current || disabled) return
    if (engine === 'codex' && !plan.ready) {
      plan.open()
      return
    }
    running.current = true
    setBusy(engine)
    issue('')
    try {
      const res = await api(url, {
        ...body,
        engine,
        ...(engine === 'codex' ? { generation: plan.generation, model: plan.model } : {}),
        text: engine === 'import' ? json : '',
      })
      if (res.prompt) {
        show(res.prompt)
        copy(false)
        setJson('')
      } else {
        show('')
        onDone(res)
      }
    } catch (e) {
      issue(msg(e))
    } finally {
      running.current = false
      setBusy('')
    }
  }
  const off = !!busy || disabled
  return (
    <div className="grade-box">
      <div className="row wrap">
        {plan.ready ? (
          <button className="primary" disabled={off} onClick={() => run('codex')}>
            {label} · Codex
          </button>
        ) : (
          <button className="primary" disabled={!!busy} onClick={plan.open}>
            {plan.connected ? '구독 설정 확인' : 'ChatGPT 연결하기'}
          </button>
        )}
        <button className="secondary" disabled={off} onClick={() => run('export')}>
          <MessagesSquare size={17} />
          요청문 복사
        </button>
        <button
          className="secondary"
          disabled={off || status?.local.available === false}
          title={status?.local.reason}
          onClick={() => run('local')}
        >
          <Monitor size={17} />
          Mac에서 첨삭
        </button>
        {reference && (
          <button className="plain" disabled={off} onClick={() => run('reference')}>
            <BookCheck size={17} />
            교재 대조
          </button>
        )}
      </div>
      {busy ? (
        <p className="row muted" role="status">
          <LoaderCircle size={16} className="spin" />
          {busy === 'codex' ? 'Codex가 첨삭하고 있어요.' : '요청을 처리하고 있어요.'} 이 화면을 유지해
          주세요.
        </p>
      ) : (
        <p className="helper">
          {plan.ready
            ? 'ChatGPT 구독 사용 · ' + plan.model + ' · 답변과 비교할 인식 결과를 텍스트로만 보내요.'
            : '처음 한 번 구독을 연결하면 Codex 첨삭 결과가 여기에 표시돼요.'}
        </p>
      )}
      {!prompt && <ErrorText error={error} />}
      {prompt && (
        <Modal title="ChatGPT에서 첨삭받기" close={() => show('')}>
          <p>
            1. 요청문을 복사해 기존 ChatGPT 또는 Codex 채팅에 붙여 넣으세요. 문제와 교재 예문, 풀이 요약,
            답변과 미확정 녹음의 인식 결과, 요청이 포함됩니다.
          </p>
          <textarea
            aria-label="첨삭 요청문"
            readOnly
            value={prompt}
            rows={4}
            onFocus={(e) => e.target.select()}
          />
          <div className="row">
            <button
              className="secondary"
              onClick={async () => {
                try {
                  await navigator.clipboard.writeText(prompt)
                  copy(true)
                } catch {
                  issue('요청문을 선택해 직접 복사해 주세요.')
                }
              }}
            >
              {copied ? <Check size={16} /> : <Copy size={16} />}
              {copied ? '복사됨' : '요청문 복사'}
            </button>
            <a className="source" href="https://chatgpt.com/" target="_blank" rel="noreferrer">
              ChatGPT 열기 <ArrowUpRight size={15} />
            </a>
          </div>
          <p>2. 답변으로 받은 JSON 전체를 아래에 붙여 넣으세요.</p>
          <textarea
            aria-label="첨삭 결과"
            placeholder="JSON 결과 붙여넣기"
            rows={4}
            value={json}
            onChange={(e) => setJson(e.target.value)}
          />
          <ErrorText error={error} />
          <button className="primary" disabled={off || !json.trim()} onClick={() => run('import')}>
            결과 가져오기 <ChevronRight size={16} />
          </button>
        </Modal>
      )}
    </div>
  )
}
