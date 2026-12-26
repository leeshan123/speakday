import { useContext, useEffect, useRef, useState } from 'react'
import {
  ArrowLeft,
  CheckCircle2,
  Clock3,
  ExternalLink,
  Link2,
  Mic as Microphone,
  Pause,
  Play,
  RefreshCw,
  Square,
  Timer,
} from 'lucide-react'
import { api, DemoMode, msg, startMic, useDraftPrefix, type Mic, type Result, type Item } from './lib'
import { usePlan } from './Plan'
import { SpeechCandidates, SpeechCheck, SpeechDecision, SpeechNotice } from './widgets'
import './exam.css'

type History = {
  id: number
  done: number
  started: string
  completed: string | null
  engine: string | null
}
type Video = {
  id: string
  title: string
  channel: string
  published: string
  local: boolean
  verified: string | null
  video_id: string
  custom: boolean
  starts: number[] | null
  topics: string[]
  schedule: string[][] | null
  lesson: string | null
  durations: number[]
  variants: Record<number, string[]>
}
type Card = Video & { history: History[] }
type Answer = {
  number: number
  status: 'recorded' | 'blank' | 'failed'
  audio: boolean
  speech: boolean
  redo: number
  answer: string
  missing: boolean
  context: string
  passage: string
}
type Attempt = {
  id: number
  exam: Video
  answers: Answer[]
  completed: string | null
  revision: number
  refs: Item[]
  results: Result[] | null
  engine: string | null
}
const base = '/api/exam'
const url = (video: Video) => 'https://www.youtube.com/watch?v=' + video.video_id
const path = (attempt: Attempt) => base + '/attempt/' + attempt.id
const part = (n: number) =>
  n < 3
    ? '지문 읽기'
    : n < 5
      ? '사진 묘사'
      : n < 8
        ? '질문에 답하기'
        : n < 11
          ? '표 보고 답하기'
          : '의견 제시'
const time = (t: number) => Math.floor(t / 60) + ':' + String(Math.floor(t % 60)).padStart(2, '0')
const labels = { correct: '잘했어요', improve: '복습 추천', blank: '무응답', unrated: '평가 보류' }
const speechHeld = (r: Result) => !!(r.speech_hold || r.speech_suggestion)
function Source({ v }: { v: Video }) {
  return !v.local ? (
    <a href={url(v)} target="_blank" rel="noreferrer">
      YouTube 원본 <ExternalLink size={14} />
    </a>
  ) : null
}
export default function Exam() {
  const [videos, setVideos] = useState<Card[]>([])
  const [attempt, setAttempt] = useState<Attempt | null>(null)
  const [link, setLink] = useState('')
  const [episode, setEpisode] = useState(1)
  const [adding, setAdding] = useState(false)
  const [busy, setBusy] = useState(false)
  const [filter, setFilter] = useState('전체')
  const [notice, setNotice] = useState('')
  async function load() {
    setVideos(await api(base + '/list'))
  }
  useEffect(() => {
    void load().catch((e) => setNotice(msg(e)))
  }, [])
  async function run(task: () => Promise<void>) {
    setBusy(true)
    setNotice('')
    try {
      await task()
    } catch (e) {
      setNotice(msg(e))
    } finally {
      setBusy(false)
    }
  }
  async function open(card: Card, historyId?: number) {
    await run(async () => {
      const a = historyId
        ? await api(base + '/attempt/' + historyId)
        : await api(base + '/start', { id: card.id })
      setAttempt(a)
      window.scrollTo(0, 0)
    })
  }
  function exit() {
    setAttempt(null)
    void run(load)
    window.scrollTo(0, 0)
  }
  if (attempt)
    return (
      <div className="exam">
        {attempt.completed ? (
          <Review initial={attempt} exit={exit} />
        ) : (
          <Session
            initial={attempt}
            exit={exit}
            finish={(a) => {
              setAttempt(a)
              window.scrollTo(0, 0)
            }}
          />
        )}
      </div>
    )
  const tests = videos.filter(
    (v) =>
      filter === '전체' ||
      (filter === '자동 녹음' ? v.verified : filter === '응시 기록' ? v.history.length : v.local),
  )
  return (
    <div className="exam">
      <div className="ex-row ex-head">
        <h1>실전 모의고사</h1>
        <div className="ex-buttons">
          <button
            className="secondary"
            disabled={busy}
            onClick={() =>
              run(async () => {
                const r = await api(base + '/refresh', {})
                await load()
                setNotice(
                  '새 영상 ' +
                    r.added +
                    '개' +
                    (r.failed.length
                      ? ' · 연결 실패 ' + r.failed.join(', ') + ' · 저장된 목록을 표시해요.'
                      : ' · 최신 공개 피드를 확인했어요.'),
                )
              })
            }
          >
            <RefreshCw size={16} />
            최신 회차 확인
          </button>
          <button className="primary" onClick={() => setAdding(!adding)}>
            <Link2 size={16} />
            링크 추가
          </button>
        </div>
      </div>
      {adding && (
        <form
          className="card ex-row ex-add"
          onSubmit={(e) => {
            e.preventDefault()
            void run(async () => {
              const res = await api(base + '/add', { url: link, part: episode })
              await load()
              setLink('')
              setEpisode(1)
              setAdding(false)
              setFilter('전체')
              setNotice(
                res.added
                  ? '영상을 추가했어요. 직접 녹음으로 연습할 수 있습니다.'
                  : '이미 등록한 영상이에요. 이전 기록을 그대로 유지했어요.',
              )
            })
          }}
        >
          <input
            aria-label="유튜브 영상 주소"
            placeholder="유튜브 모의고사 링크를 붙여 넣으세요"
            value={link}
            onChange={(e) => setLink(e.target.value)}
            maxLength={2000}
            required
          />
          <label>
            영상 내 회차{' '}
            <input
              type="number"
              min={1}
              max={99}
              value={episode}
              onChange={(e) => setEpisode(+e.target.value)}
              required
            />
          </label>
          <button className="primary" disabled={busy}>
            목록에 추가
          </button>
        </form>
      )}
      <div className="ex-row ex-explain">
        <span>
          <Timer size={17} />
          11문항 · 문항마다 Mac에 녹음 저장
        </span>
        <a
          href="https://www.toeicswt.co.kr/content/common/realQuestion.php"
          target="_blank"
          rel="noreferrer"
        >
          공식 기출 파트별 복습 <ExternalLink size={13} />
        </a>
      </div>
      <div className="ex-buttons ex-filters">
        {['전체', '자동 녹음', '응시 기록', '오프라인'].map((f) => (
          <button key={f} aria-pressed={filter === f} onClick={() => setFilter(f)}>
            {f}
          </button>
        ))}
      </div>
      {notice && (
        <p className="ex-note" role="status">
          {notice}
        </p>
      )}
      {busy && (
        <p role="status" className="muted">
          확인 중…
        </p>
      )}
      <div className="card ex-catalog">
        {tests.map((v) => {
          const completed = v.history.filter((h) => h.completed)
          const pending = v.history.find((h) => !h.completed && h.done > 0)
          return (
            <article key={v.id} className="ex-card">
              <div>
                <div className="ex-meta">
                  <span className={'ex-tag ' + (v.verified ? 'verified' : '')}>
                    {v.verified ? '자동 녹음' : '직접 녹음'}
                  </span>
                  <span>{v.channel}</span>
                  {!v.local && <span>{v.published || '공개일 미확인'}</span>}
                </div>
                <h3>{v.title}</h3>
                <div className="ex-meta">
                  <span>
                    {completed.length
                      ? completed.length +
                        '회독 완료' +
                        (completed[0].engine ? ' · 채점 완료' : ' · 채점 대기')
                      : pending
                        ? '첫 응시'
                        : '미응시'}
                  </span>
                  {pending && (
                    <b>
                      {completed.length + 1}회독 {pending.done}/11
                    </b>
                  )}
                  <span>
                    {v.custom ? '내가 확인한 구간' : v.verified ? '문항 자료 확인' : '자료 입력 후 채점'}
                  </span>
                  <Source v={v} />
                </div>
              </div>
              <div className="ex-buttons">
                {completed.length > 0 && (
                  <button className="secondary" onClick={() => open(v, completed[0].id)}>
                    최근 결과
                  </button>
                )}
                <button
                  className={v.verified ? 'primary' : 'secondary'}
                  disabled={busy}
                  onClick={() => open(v)}
                >
                  {pending ? '이어 풀기' : v.verified ? '실전 응시' : '직접 연습'}
                  <Play size={14} />
                </button>
              </div>
              {!v.verified && <Setup video={v} done={() => run(load)} />}
              {completed.length > 1 && (
                <details>
                  <summary>이전 응시 기록 {completed.length}개</summary>
                  {completed.map((h, i) => (
                    <button key={h.id} className="secondary" onClick={() => open(v, h.id)}>
                      {completed.length - i}회독 · {h.completed} · {h.engine ? '결과 보기' : '채점 대기'}
                    </button>
                  ))}
                </details>
              )}
            </article>
          )
        })}
        {!tests.length && <p className="muted">표시할 회차가 없어요.</p>}
      </div>
      <p className="ex-caption">
        최신 회차 확인은 두 채널의 최근 공개 영상 제목을 조회합니다. 문항별 시간을 확인한 회차에서 자동
        녹음을 지원합니다. YouTube 영상은 재생할 때 인터넷이 필요합니다.
      </p>
    </div>
  )
}

function Setup({ video, done }: { video: Video; done: () => Promise<void> }) {
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  return (
    <details>
      <summary>자동 녹음 구간 직접 등록</summary>
      <p className="ex-caption">
        영상에서 각 문항의 답변 시작 시간과 문제 자료를 확인하세요. 1~2번에는 읽기 지문을, 사진과 표에는
        직접 확인한 사실만 입력하세요. 등록 후 구간은 고정됩니다.
      </p>
      <form
        onSubmit={async (e) => {
          e.preventDefault()
          setBusy(true)
          setError('')
          const form = new FormData(e.currentTarget)
          const starts = form.getAll('start').map((t) =>
            String(t)
              .split(':')
              .reduce((value, s) => value * 60 + Number(s), 0),
          )
          try {
            await api(base + '/mapping', {
              id: video.id,
              starts,
              topics: form.getAll('topic'),
              confirmed: form.has('confirmed'),
            })
            await done()
          } catch (e) {
            setError(msg(e))
          } finally {
            setBusy(false)
          }
        }}
      >
        {video.durations.map((d, i) => (
          <div className="ex-setup" key={i}>
            <span>
              Q{i + 1} · {d}초
            </span>
            <input
              aria-label={'Q' + (i + 1) + ' 답변 시작 시간'}
              name="start"
              placeholder="분:초"
              pattern="[0-9]{1,3}:[0-5][0-9]([.][0-9]+)?"
              required
            />
            <input
              aria-label={'Q' + (i + 1) + ' 문제 자료'}
              name="topic"
              placeholder={i < 2 ? '읽기 지문' : '질문과 확인한 자료'}
              required
              maxLength={2500}
            />
          </div>
        ))}
        <label>
          <input type="checkbox" required name="confirmed" /> 11문항의 답변 구간과 자료를 모두 확인했어요.
        </label>
        <button className="secondary" disabled={busy}>
          자동 녹음 등록
        </button>
        {error && (
          <p className="ex-note" role="alert">
            {error}
          </p>
        )}
      </form>
    </details>
  )
}

function LocalPrompt({ video, n, reading }: { video: Video; n: number; reading: boolean }) {
  if (n === 3 || n === 4)
    return (
      <img
        key={n}
        className="ex-photo"
        src={'/photos/q' + n + '.jpg'}
        alt={n + '번 문제 사진'}
        onError={({ currentTarget: img }) => {
          const fallback = '/scene' + n + '.svg'
          if (img.getAttribute('src') !== fallback) img.src = fallback
        }}
      />
    )
  const table = video.schedule && n >= 8 && n <= 10
  return (
    <div className="ex-material">
      {table && (
        <>
          <h3>Riverside Arts Day · Saturday</h3>
          <table>
            <thead>
              <tr>
                <th>Time</th>
                <th>Workshop</th>
                <th>Location</th>
              </tr>
            </thead>
            <tbody>
              {video.schedule!.map((row) => (
                <tr key={row[0]}>
                  {row.map((c) => (
                    <td key={c}>{c}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
      {!reading && <p>{video.topics[n - 1]}</p>}
    </div>
  )
}

function recording(number: number, audio?: Blob, failed = false, redo = false) {
  const body = new FormData()
  body.append('number', String(number))
  body.append('status', audio ? 'recorded' : failed ? 'failed' : 'blank')
  if (audio) body.append('audio', audio, 'response.wav')
  if (redo) body.append('redo', 'true')
  return body
}

type Phase = 'ready' | 'waiting' | 'reading' | 'preparing' | 'asking' | 'recording' | 'saving' | 'retry'
type Live = { phase: Phase; remaining: number }
const ready: Live = { phase: 'ready', remaining: 0 }
const descriptions: Record<Phase, string> = {
  ready: '응시 준비',
  waiting: '영상 재생 대기',
  reading: '자료 읽기',
  preparing: '답변 준비',
  asking: '질문 듣기',
  recording: '답변 녹음 중',
  saving: '녹음 저장 중',
  retry: '저장 재시도 필요',
}
const ytOrigin = 'https://www.youtube.com'

function Session({
  initial,
  exit,
  finish,
}: {
  initial: Attempt
  exit: () => void
  finish: (a: Attempt) => void
}) {
  const [attempt, setAttempt] = useState(initial)
  const video = attempt.exam
  const n = attempt.answers.length + 1
  const [live, setLive] = useState<Live>(ready)
  const [error, setError] = useState('')
  const [playerReady, setPlayerReady] = useState(false)
  const [manual, setManual] = useState(!video.verified)
  const [busy, setBusy] = useState(false)
  const frame = useRef<HTMLIFrameElement>(null)
  const mic = useRef<Mic | null>(null)
  const run = useRef(0)
  const pending = useRef<FormData | null>(null)
  const current = useRef({ time: 0, state: -1, rate: 1, updated: 0 })
  const active = live.phase !== 'ready'
  const speaking = live.phase === 'recording'

  // Use the cross-origin player frame only. No external script executes in the local app.
  function send(params: object) {
    frame.current?.contentWindow?.postMessage(JSON.stringify(params), ytOrigin)
  }
  function control(fn: string, ...args: unknown[]) {
    send({ event: 'command', func: fn, args })
  }
  function close() {
    run.current++
    mic.current?.close()
    mic.current = null
    if (video.local) window.speechSynthesis?.cancel()
    else control('pauseVideo')
  }
  function interrupt(note: string) {
    close()
    setLive(ready)
    setError(note)
    setBusy(false)
  }
  useEffect(() => {
    if (video.local) return () => close()
    const receive = (ev: MessageEvent) => {
      if (ev.origin !== ytOrigin || ev.source !== frame.current?.contentWindow) return
      let message
      try {
        message = JSON.parse(ev.data)
      } catch {
        return
      }
      const state = current.current
      if (message.event === 'onError') {
        setPlayerReady(false)
        setError('영상을 열 수 없어요. 원본 링크를 열고 직접 녹음으로 전환해 주세요.')
      }
      if (message.event === 'onStateChange') state.state = message.info
      const info = message.info
      if (typeof info?.playerState === 'number') state.state = info.playerState
      if (typeof info?.playbackRate === 'number') state.rate = info.playbackRate
      if (typeof info?.currentTime === 'number') {
        state.time = info.currentTime
        state.updated = performance.now()
      }
      if (message.event === 'onReady' || typeof info?.currentTime === 'number') {
        setPlayerReady(true)
      }
    }
    window.addEventListener('message', receive)
    const handshake = window.setInterval(() => {
      if (!current.current.updated) send({ event: 'listening', id: initial.id })
    }, 400)
    return () => {
      window.removeEventListener('message', receive)
      window.clearInterval(handshake)
      close()
    }
  }, [])
  useEffect(() => {
    if (!active || live.phase === 'saving' || live.phase === 'retry') return
    const stop = () => {
      if (document.hidden && !manual)
        interrupt('화면을 벗어나 응시를 멈췄어요. 이 문항부터 다시 시작하세요.')
    }
    document.addEventListener('visibilitychange', stop)
    return () => document.removeEventListener('visibilitychange', stop)
  }, [active, live.phase, manual])

  async function persist(form: FormData, id: number) {
    pending.current = form
    setLive({ phase: 'saving', remaining: 0 })
    let next: Attempt
    try {
      next = await api(path(attempt) + '/answer', form)
    } catch (e) {
      if (id !== run.current) return
      close()
      setLive({ phase: 'retry', remaining: 0 })
      setError(msg(e))
      return
    }
    if (id !== run.current) return
    pending.current = null
    if (next.completed) {
      close()
      finish(next)
      return
    }
    setAttempt(next)
    if (manual || !mic.current) {
      close()
      setLive(ready)
      return
    }
    if (video.local) void localQuestion(next.answers.length + 1, id)
    else syncedQuestion(next.answers.length + 1, id)
  }
  async function stopRecording(q: number, id: number, blank = false) {
    if (id !== run.current || pending.current) return
    setLive({ phase: 'saving', remaining: 0 })
    let blob: Blob | undefined
    if (!blank) {
      try {
        blob = await mic.current!.end()
      } catch {
        setError(q + '번 녹음이 끊겼어요. 시험을 마치고 다시 녹음할 수 있어요.')
      }
    }
    if (id === run.current) await persist(recording(q, blob, !blank && !blob), id)
  }
  function countdown(phase: Phase, duration: number, id: number, done: () => void) {
    const until = performance.now() + duration * 1000
    function update() {
      if (id !== run.current || pending.current) return
      const left = Math.ceil((until - performance.now()) / 1000)
      if (left <= 0) {
        done()
        return
      }
      setLive({ phase, remaining: left })
      window.setTimeout(update, 100)
    }
    update()
  }
  function begin(q: number, id: number) {
    try {
      mic.current!.begin()
    } catch {
      interrupt('마이크 연결을 확인하고 이 문항부터 다시 시작해 주세요.')
      return
    }
    countdown('recording', video.durations[q - 1], id, () => stopRecording(q, id))
  }
  async function localQuestion(q: number, id: number) {
    if (id !== run.current) return
    if (q === 8) {
      await new Promise<void>((resolve) => countdown('reading', 45, id, resolve))
      if (id !== run.current) return
    }
    if (q >= 5) {
      const engine = window.speechSynthesis
      const voice = engine?.getVoices().find((v) => v.localService && v.lang.replace('_', '-') === 'en-US')
      if (voice) {
        setLive({ phase: 'asking', remaining: 0 })
        for (let i = 0; i < (q === 10 ? 2 : 1); i++) {
          const ok = await new Promise<boolean>((resolve) => {
            const u = new SpeechSynthesisUtterance(video.topics[q - 1])
            u.voice = voice
            u.lang = voice.lang
            u.onend = () => resolve(true)
            u.onerror = () => resolve(false)
            engine.speak(u)
            window.setTimeout(() => resolve(false), 22000)
          })
          if (id !== run.current) return
          if (!ok) {
            engine.cancel()
            setError('질문을 읽지 못했어요. 화면의 영어 질문을 확인하세요.')
            break
          }
        }
      } else setError('기기 내 영어 음성이 없어서 질문을 화면으로 제공해요.')
    }
    countdown('preparing', q <= 4 || q === 11 ? 45 : 3, id, () => begin(q, id))
  }
  function syncedQuestion(q: number, id: number) {
    const start = video.starts![q - 1],
      end = start + video.durations[q - 1]
    const since = performance.now()
    let seen = false,
      recordingNow = false,
      last = 0,
      lastWall = 0
    const sync = () => {
      if (id !== run.current || pending.current) return
      const { time: t, state, rate, updated } = current.current
      const now = performance.now()
      const pos = t + (state === 1 ? Math.min(0.3, (now - updated) / 1000) : 0)
      if (state === 1 && pos < start + 0.85) seen = true
      if (!seen) {
        if (now - since > 18000) {
          interrupt('영상을 재생하고 다시 시작하거나 직접 녹음으로 바꿔 주세요.')
          return
        }
        setLive({ phase: 'waiting', remaining: 0 })
      } else if (state === 0 && recordingNow && last >= end - 0.6) {
        void stopRecording(q, id)
        return
      } else if (
        (lastWall && Math.abs(pos - last) > (now - lastWall) / 1000 + 1.2) ||
        rate !== 1 ||
        state === 2 ||
        state === 0 ||
        now - updated > 2600 ||
        (recordingNow && state !== 1)
      ) {
        interrupt('재생이 멈추거나 위치가 바뀌었어요. 1배속으로 이 문항부터 이어서 풀 수 있습니다.')
        return
      } else if (pos >= end) {
        if (recordingNow) void stopRecording(q, id)
        else interrupt('답변 구간을 건너뛰었어요. 이 문항을 다시 재생해 주세요.')
        return
      } else {
        last = pos
        lastWall = now
        if (pos >= start && !recordingNow && state === 1) {
          try {
            mic.current!.begin()
          } catch {
            interrupt('마이크가 연결되지 않았어요. 문항을 다시 시작해 주세요.')
            return
          }
          recordingNow = true
        }
        setLive({
          phase: recordingNow ? 'recording' : 'preparing',
          remaining: Math.ceil((recordingNow ? end : start) - pos),
        })
      }
      window.setTimeout(sync, 75)
    }
    sync()
  }
  async function start() {
    setError('')
    setBusy(true)
    const id = ++run.current
    try {
      const input = await startMic()
      if (id !== run.current) {
        input.close()
        return
      }
      mic.current = input
      if (manual) begin(n, id)
      else if (video.local) void localQuestion(n, id)
      else {
        const seek =
          n === 1 ? Math.max(0, video.starts![0] - 90) : video.starts![n - 2] + video.durations[n - 2] - 0.5
        current.current.state = -1
        control('setPlaybackRate', 1)
        control('seekTo', seek, true)
        control('playVideo')
        syncedQuestion(n, id)
      }
    } catch (e) {
      interrupt(msg(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <>
      <div className="ex-row">
        <button
          className="secondary"
          disabled={live.phase === 'saving' || live.phase === 'retry'}
          onClick={() => {
            close()
            exit()
          }}
        >
          <ArrowLeft size={15} /> 목록
        </button>
        <Source v={video} />
      </div>
      <div className="ex-meta ex-title">
        {video.channel} · {video.title}
      </div>
      <div className="ex-row">
        <h2>
          Q{n} · {part(n)}
        </h2>
        <b>{n - 1} / 11 완료</b>
      </div>
      <div className="ex-track">
        {video.durations.map((_, i) => (
          <i key={i} className={i < n - 1 ? 'done' : i === n - 1 ? 'current' : ''} />
        ))}
      </div>
      <div className="ex-room">
        <section className="card ex-visual">
          {video.local ? (
            <LocalPrompt video={video} n={n} reading={live.phase === 'reading' || (n === 8 && !active)} />
          ) : (
            <iframe
              title="모의고사 동영상"
              ref={frame}
              allow="autoplay; encrypted-media; fullscreen"
              src={
                ytOrigin +
                '/embed/' +
                video.video_id +
                '?enablejsapi=1&playsinline=1&origin=' +
                encodeURIComponent(location.origin) +
                '&rel=0'
              }
            />
          )}
        </section>
        <aside className="card ex-controls">
          <div className={'ex-phase ' + (speaking ? 'recording' : '')}>
            <span>
              {speaking ? <Microphone /> : <Clock3 />}
              {descriptions[live.phase]}
            </span>
            <strong>{time(active ? live.remaining : video.durations[n - 1])}</strong>
          </div>
          {error && (
            <div className="ex-note" role="alert">
              {error}
            </div>
          )}
          {!active && (
            <>
              <button
                className="primary"
                onClick={start}
                disabled={busy || (!manual && !video.local && !playerReady)}
              >
                <Microphone size={16} />
                {manual ? '지금 녹음 시작' : n === 1 ? '자동 녹음 시작' : '이 문항부터 이어 풀기'}
              </button>
              {manual && (
                <button
                  className="secondary"
                  onClick={() => stopRecording(n, ++run.current, true)}
                  disabled={busy}
                >
                  무응답으로 다음 문항
                </button>
              )}
              {video.verified && !video.local && (
                <button
                  className="secondary"
                  disabled={busy}
                  onClick={() => {
                    setManual(!manual)
                    setError('')
                  }}
                >
                  {manual ? '자동 녹음으로 전환' : '직접 녹음으로 전환'}
                </button>
              )}
            </>
          )}
          {active && live.phase !== 'saving' && live.phase !== 'retry' && (
            <button
              className="secondary"
              onClick={() => interrupt('이 문항의 녹음을 취소했어요. 앞선 문항은 저장되어 있어요.')}
            >
              <Pause size={16} />
              응시 중단
            </button>
          )}
          {live.phase === 'retry' && (
            <button
              className="primary"
              onClick={() => {
                setError('')
                void persist(pending.current!, run.current)
              }}
            >
              같은 녹음 저장 재시도
            </button>
          )}
          <p>
            {manual
              ? '유튜브에서 문항을 재생하고 답변 시간이 시작되면 녹음을 누르세요. 녹음은 제한 시간에 자동 종료됩니다.'
              : video.local
                ? '준비 시간이 끝나면 답변 녹음을 시작합니다. 5번부터 기기에 설치된 영어 음성으로 질문을 읽어요.'
                : '자동 녹음을 시작하면 영상의 답변 구간에서만 녹음합니다. 시험 중에는 탭을 계속 열어두고 1배속을 유지하세요.'}
          </p>
          <small>
            이어폰을 사용하세요. 11번 종료 직후 회독을 기록하며, 그 전까지 답안과 해설을 공개하지 않습니다.
          </small>
        </aside>
      </div>
    </>
  )
}

function Review({ initial, exit }: { initial: Attempt; exit: () => void }) {
  const { ready, connected, open, generation, model } = usePlan()
  const canGrade = ready && connected && !!generation && !!model
  const [a, setA] = useState(initial)
  const demo = useContext(DemoMode)
  const draftKey = useDraftPrefix() + 'exam-draft-' + initial.id
  const [draft, setDraft] = useState<Answer[]>(() => {
    try {
      const stored = JSON.parse(sessionStorage.getItem(draftKey) || 'null')
      if (stored?.revision === initial.revision && stored.answers?.length === 11) {
        return stored.answers.map((row: Answer) => ({ ...row, speech: !!row.speech }))
      }
    } catch {
      /* Private browsing may limit session storage. */
    }
    return initial.answers
  })
  const [busy, setBusy] = useState('')
  const [note, setNote] = useState('')
  const [codexError, setCodexError] = useState('')
  const running = useRef(false)
  const [prompt, setPrompt] = useState('')
  const [json, setJson] = useState('')
  const [redo, setRedo] = useState(0)
  const mic = useRef<Mic | null>(null)
  const timeout = useRef(0)
  const dirty = JSON.stringify(draft) !== JSON.stringify(a.answers)
  useEffect(() => {
    try {
      if (dirty) sessionStorage.setItem(draftKey, JSON.stringify({ revision: a.revision, answers: draft }))
      else sessionStorage.removeItem(draftKey)
    } catch {
      /* Manual saving still persists through SQLite. */
    }
  }, [dirty, draft, draftKey, a.revision])
  const video = a.exam
  const basePath = path(a)
  useEffect(
    () => () => {
      window.clearTimeout(timeout.current)
      mic.current?.close()
    },
    [],
  )
  function adopt(next: Attempt) {
    setA(next)
    setDraft(next.answers)
    setPrompt('')
    setJson('')
  }
  async function exec(message: string, fn: () => Promise<void>) {
    if (running.current) return
    running.current = true
    setBusy(message)
    setNote('')
    setCodexError('')
    try {
      await fn()
    } catch (e) {
      setNote(msg(e))
    } finally {
      running.current = false
      setBusy('')
    }
  }
  async function save(answers = draft): Promise<Attempt> {
    if (JSON.stringify(answers) === JSON.stringify(a.answers)) return a
    let next: Attempt
    try {
      next = await api<Attempt>(basePath + '/save', {
        revision: a.revision,
        answers: answers.map(({ number, answer, missing, speech, context, passage }) => ({
          number,
          answer,
          missing,
          speech,
          context,
          passage,
        })),
      })
    } catch (e) {
      const stored = await api<Attempt>(basePath).catch(() => null)
      if (
        !stored ||
        stored.revision !== a.revision + 1 ||
        stored.results ||
        JSON.stringify(stored.answers) !== JSON.stringify(answers)
      )
        throw e
      next = stored
    }
    adopt(next)
    return next
  }
  async function transcribe() {
    const edits = [...draft]
    let missed = 0
    for (const r of edits) {
      if (!r.audio || r.answer.trim() || r.missing) continue
      setBusy('Mac에서 최대 세 가지 음성 모델로 전사 중 · Q' + r.number + ' / 11')
      try {
        const result = await api<{ text: string; speech: boolean; candidates: Record<string, string> }>(
          basePath + '/transcribe/' + r.number,
          {},
        )
        if (!result.text?.trim()) missed++
        else edits[r.number - 1] = { ...r, answer: result.text, speech: result.speech }
      } catch {
        missed++
      }
    }
    setDraft(edits)
    await save(edits)
    setNote(
      missed
        ? '인식이 어려운 ' + missed + '개 문항은 다시 듣고 입력하거나 무응답을 선택해 주세요.'
        : '전사문을 확인한 뒤 한 번에 채점하세요. 직접 수정하면 해당 문장은 입력한 내용으로만 채점합니다.',
    )
  }
  async function review(method: 'codex' | 'mac' | 'prompt' | 'import') {
    if (method === 'codex' && !canGrade) {
      open()
      return
    }
    const next = await save()
    try {
      const result = await api(basePath + '/review', {
        method,
        revision: next.revision,
        ...(method === 'codex' ? { generation, model } : {}),
        ...(method === 'import' ? { text: json } : {}),
      })
      if (result.prompt) {
        setPrompt(result.prompt)
        return
      }
      adopt(result)
      window.scrollTo(0, 0)
    } catch (e) {
      if (method !== 'codex') throw e
      // A lost HTTP response does not imply that the previous grade failed to commit.
      const stored = await api<Attempt>(basePath).catch(() => null)
      if (
        stored &&
        stored.revision > next.revision &&
        stored.engine === 'codex' &&
        stored.results &&
        JSON.stringify(stored.answers) === JSON.stringify(next.answers)
      ) {
        adopt(stored)
        setNote('이미 저장된 Codex 채점 결과를 불러왔어요.')
        return
      }
      setCodexError(msg(e))
    }
  }
  function change(n: number, update: Partial<Answer>) {
    setCodexError('')
    setDraft((rows) => rows.map((row) => (row.number === n ? { ...row, ...update } : row)))
    setPrompt('')
    setJson('')
  }
  function finishRedo(n: number) {
    window.clearTimeout(timeout.current)
    const input = mic.current
    if (!input) return
    mic.current = null
    setRedo(0)
    void exec('재녹음 저장 중', async () => {
      try {
        const form = recording(n, await input.end(), false, true)
        adopt(await api(basePath + '/answer', form))
      } finally {
        input.close()
      }
    })
  }
  async function startRedo(n: number) {
    await save()
    const input = await startMic()
    try {
      input.begin()
    } catch (e) {
      input.close()
      throw e
    }
    mic.current = input
    setRedo(n)
    timeout.current = window.setTimeout(() => finishRedo(n), video.durations[n - 1] * 1000)
  }
  const locked = !!busy || !!redo
  const results = dirty ? null : a.results
  // Confirming one transcript should not hide the other candidates in this draft.
  const checks =
    a.results?.filter(
      (r, i) =>
        speechHeld(r) &&
        draft[i].speech &&
        draft[i].answer === a.answers[i].answer &&
        draft[i].context === a.answers[i].context &&
        draft[i].passage === a.answers[i].passage,
    ) || []
  const scored = results?.filter((r) => r.score != null && !speechHeld(r)) || []
  const improve = results?.filter((r) => !speechHeld(r) && ['improve', 'blank'].includes(r.verdict)) || []
  const missing = draft.filter((r) => r.status === 'failed')
  const pending = draft.filter((r) => r.status !== 'failed' && !r.missing && !r.answer.trim())
  return (
    <>
      <div className="ex-row">
        <button
          className="secondary"
          disabled={locked}
          onClick={() =>
            exec('저장 중', async () => {
              await save()
              exit()
            })
          }
        >
          <ArrowLeft size={15} />
          저장 후 목록
        </button>
        <Source v={video} />
      </div>
      <div className="ex-row ex-title">
        <div>
          <div className="eyebrow">
            {a.completed} · {video.title}
          </div>
          <h2>11문항 응시 완료 · {results ? '채점 완료' : '채점 대기'}</h2>
        </div>
        <CheckCircle2 color="#087858" size={32} />
      </div>
      <section className="card ex-summary">
        {results ? (
          <>
            <div className="ex-row">
              <h3>
                전체 평가 · {a.engine === 'mac' ? 'Mac AI' : a.engine === 'import' ? 'ChatGPT' : 'Codex'}
              </h3>
              <b>
                {scored.length
                  ? '연습 점수 ' +
                    scored.reduce((s, r) => s + (r.score || 0), 0) +
                    ' / ' +
                    scored.reduce((s, r) => s + (r.number === 11 ? 5 : 3), 0)
                  : '점수 산출 보류'}
              </b>
            </div>
            <p>
              잘한 답변 {results.filter((r) => r.verdict === 'correct').length}개 · 고칠 답변{' '}
              {results.filter((r) => r.verdict === 'improve').length}개 · 무응답{' '}
              {results.filter((r) => r.verdict === 'blank').length}개 · 평가 보류{' '}
              {results.filter((r) => r.verdict === 'unrated').length}개
            </p>
            {!!improve.length && (
              <p>
                다음 연습에서는 {improve.map((r) => 'Q' + r.number).join(', ')}을 먼저 다시 말해 보세요.{' '}
                {improve[0].reminder}
              </p>
            )}
            <small>
              자료와 답변이 확인된 문항의 연습 점수입니다. 공식 점수나 등급으로 환산하지 않으며 발음·억양은
              채점하지 않습니다.
            </small>
          </>
        ) : (
          <>
            <h3>
              녹음 {draft.filter((r) => r.audio).length}개 저장 · 답변 미입력 {pending.length}개
            </h3>
            <p>
              {pending.length
                ? 'Mac에서 세 음성 모델로 녹음을 글로 변환합니다. 전사되지 않은 답변은 직접 입력하거나 무응답을 선택해 주세요.'
                : '전사문을 확인한 뒤 11문항을 한 번에 채점하세요.'}
            </p>
          </>
        )}
        {!!missing.length && (
          <div className="ex-note">
            녹음 오류 · {missing.map((r) => 'Q' + r.number).join(', ')}은 다시 녹음할 수 있어요. 재녹음 없이
            채점하면 해당 문항은 보류합니다.
          </div>
        )}
        {!!checks.length && (
          <div className="ex-note ex-speech">
            <strong>음성 인식 확인이 필요한 {checks.length}문항은 점수에서 제외했어요.</strong>
            <p>녹음을 듣고 전사문을 고치거나 ‘말한 그대로예요’를 선택한 뒤 다시 채점하세요.</p>
            <div className="ex-buttons">
              {checks.map(({ number }) => (
                <button
                  key={number}
                  className="secondary"
                  onClick={() =>
                    document.getElementById('exam-answer-' + number)?.scrollIntoView({ behavior: 'smooth' })
                  }
                >
                  Q{number} 확인
                </button>
              ))}
            </div>
          </div>
        )}
        {dirty && a.results && (
          <p className="ex-note">수정된 답변을 저장하면 이전 평가를 지우고 다시 채점할 수 있습니다.</p>
        )}
        <div className="ex-buttons">
          {pending.some((r) => r.audio) && (
            <button
              className="primary"
              disabled={locked}
              onClick={() => exec('세 음성 모델로 전사 중', transcribe)}
            >
              빈 답변 음성 변환
            </button>
          )}
          {canGrade ? (
            <button
              className="primary"
              disabled={locked || !!pending.length}
              onClick={() => exec('Codex로 11문항을 한꺼번에 채점하고 있어요…', () => review('codex'))}
            >
              {codexError ? 'Codex 채점 재시도' : 'Codex로 일괄 채점'}
            </button>
          ) : (
            <button className="primary" disabled={locked} onClick={() => open()}>
              {connected ? '구독 설정 확인' : 'ChatGPT 연결하기'}
            </button>
          )}
          <button
            className="secondary"
            disabled={locked || !dirty}
            onClick={() =>
              exec('저장 중', async () => {
                await save()
                setNote('답변을 저장했어요.')
              })
            }
          >
            답변 저장
          </button>
          <button
            className="secondary"
            disabled={locked || !!pending.length}
            onClick={() => exec('Mac에서 전체 채점 중…', () => review('mac'))}
          >
            Mac에서 채점
          </button>
          <button
            className="secondary"
            disabled={locked || !!pending.length}
            onClick={() => exec('준비 중', () => review('prompt'))}
          >
            ChatGPT용 요청문
          </button>
        </div>
        {codexError && (
          <div role="alert" className="ex-codex-error">
            <strong>Codex 채점 결과를 받지 못했어요.</strong>
            <p>{codexError}</p>
            <p>답안과 녹음은 Mac에 저장돼 있어요. 다시 채점해도 회독 수는 그대로예요.</p>
            {canGrade && (
              <button className="secondary" disabled={locked} onClick={() => open()}>
                구독 설정 확인
              </button>
            )}
          </div>
        )}
        <p className="ex-caption">
          {canGrade
            ? '선택한 모델 ' + model + '로 11문항을 한 번에 채점합니다.'
            : 'Codex 채점은 ChatGPT를 연결하고 외부 앱의 크레딧 사용 차단을 직접 확인한 뒤 사용할 수 있어요.'}{' '}
          Codex에는 문제 정보, 관련 교재 표현과 답변 텍스트를 전송합니다. 음성 인식 검사가 켜진 문항은 세
          모델이 만든 전사 후보도 함께 보내 비교합니다. 직접 수정하거나 확정한 문항은 입력한 답변만
          채점합니다. 녹음은 Mac에 남고 Mac 채점은 기기 안에서 처리합니다.
        </p>
        {video.lesson && (
          <a href={video.lesson} target="_blank" rel="noreferrer">
            제이크의 8~10번 해설 <ExternalLink size={14} />
          </a>
        )}
        {prompt && (
          <div className="ex-copy">
            <textarea
              readOnly
              aria-label="채점 요청문"
              value={prompt}
              onFocus={(e) => e.currentTarget.select()}
            />
            <button
              className="secondary"
              disabled={locked}
              onClick={() =>
                exec('복사 중', async () => {
                  await navigator.clipboard.writeText(prompt)
                  setNote('요청문을 복사했습니다. ChatGPT에서 받은 JSON을 붙여 넣어 주세요.')
                })
              }
            >
              요청문 복사
            </button>
            <textarea
              aria-label="채점 결과"
              value={json}
              placeholder="ChatGPT가 준 JSON 결과를 붙여 넣으세요"
              onChange={(e) => setJson(e.target.value)}
            />
            <button
              className="primary"
              disabled={locked || !json.trim()}
              onClick={() => exec('검증 중', () => review('import'))}
            >
              결과 저장
            </button>
          </div>
        )}
        {(busy || note) && (
          <p role="status" className="ex-note">
            {busy || note}
          </p>
        )}
      </section>
      {draft.map((r, i) => {
        const n = i + 1,
          grade = results?.[i] ?? checks.find((check) => check.number === n),
          source = a.refs[i]
        return (
          <section key={n} id={'exam-answer-' + n} className="card ex-review">
            <div className="ex-row">
              <h3>
                Q{n} · {part(n)} {r.redo === 1 && <span className="ex-tag">재녹음</span>}
              </h3>
              {grade && (
                <b>
                  {labels[grade.verdict]}{' '}
                  {grade.score != null && ' · ' + grade.score + ' / ' + (n === 11 ? '5' : '3')}
                </b>
              )}
              {video.starts && (
                <a
                  href={url(video) + '&t=' + Math.max(0, Math.floor(video.starts[i] - 12)) + 's'}
                  target="_blank"
                  rel="noreferrer"
                >
                  문항 보기 <ExternalLink size={13} />
                </a>
              )}
            </div>
            {video.topics[i] && <p>{video.topics[i]}</p>}
            {video.local && n >= 8 && n <= 10 && (
              <details>
                <summary>일정표 다시 보기</summary>
                <LocalPrompt video={video} n={n} reading />
              </details>
            )}
            {video.local && (n === 3 || n === 4) && (
              <details>
                <summary>사진 다시 보기</summary>
                <LocalPrompt video={video} n={n} reading />
              </details>
            )}
            {r.status === 'failed' ? (
              <button
                className="secondary"
                disabled={locked && redo !== n}
                onClick={() => (redo === n ? finishRedo(n) : exec('마이크 준비 중', () => startRedo(n)))}
              >
                {redo === n ? (
                  <>
                    <Square size={14} />
                    녹음 종료
                  </>
                ) : (
                  <>
                    <Microphone size={16} />
                    오류 문항 다시 녹음
                  </>
                )}
              </button>
            ) : (
              <>
                {!video.local && !video.custom && n <= 2 && (
                  <textarea
                    aria-label={n + '번 지문'}
                    disabled={locked}
                    value={r.passage}
                    maxLength={3000}
                    placeholder="지문 원문을 입력하면 읽기 연습에 사용합니다. 비워 두면 대조를 보류합니다."
                    onChange={(e) => change(n, { passage: e.target.value })}
                  />
                )}
                {!video.local && n > 2 && (
                  <details open={!video.verified || !!video.variants[n] || undefined}>
                    <summary>채점용 질문·사진·표 설명 입력</summary>
                    {video.variants[n]?.map((t) => (
                      <button
                        className="secondary"
                        key={t}
                        disabled={locked}
                        onClick={() => change(n, { context: t })}
                      >
                        {t}
                      </button>
                    ))}
                    <textarea
                      aria-label={n + '번 문제 자료'}
                      disabled={locked}
                      value={r.context}
                      maxLength={2500}
                      placeholder="직접 확인한 질문과 장면 또는 일정 정보를 적어 주세요. 입력하면 위 요약 대신 사용합니다."
                      onChange={(e) => change(n, { context: e.target.value })}
                    />
                  </details>
                )}
                <div className="ex-row">
                  {r.audio && <audio controls preload="none" src={basePath + '/audio/' + n} />}
                  <label>
                    <input
                      disabled={locked}
                      type="checkbox"
                      checked={r.missing}
                      onChange={(e) =>
                        change(n, {
                          missing: e.target.checked,
                          answer: e.target.checked ? '' : r.answer,
                          speech: false,
                        })
                      }
                    />{' '}
                    무응답
                  </label>
                </div>
                {!r.missing && (
                  <textarea
                    disabled={locked}
                    aria-label={'Q' + n + ' 내 답변'}
                    placeholder="실제로 말한 답변"
                    value={r.answer}
                    maxLength={5000}
                    onChange={(e) => change(n, { answer: e.target.value, speech: false })}
                  />
                )}
                {grade && <SpeechDecision result={grade} />}
                {grade && speechHeld(grade) && <SpeechNotice result={grade} />}
                {r.audio && !r.missing && (
                  <SpeechCandidates
                    key={a.id + ':' + n + ':' + r.redo}
                    url={basePath + '/transcribe/' + n}
                    answer={r.answer}
                    active={!!r.speech}
                    disabled={locked}
                    onPick={(answer, speech) => change(n, { answer, speech })}
                  />
                )}
                {r.audio && !r.missing && !!r.answer.trim() && (
                  <SpeechCheck
                    active={!!r.speech}
                    onChange={(speech) => change(n, { speech })}
                    disabled={locked}
                  />
                )}
              </>
            )}
            {grade && (!speechHeld(grade) || n <= 2) && (
              <div className="ex-feedback">
                {grade.good && <p>{grade.good}</p>}
                {!speechHeld(grade) && <p>{grade.reason}</p>}
                {grade.corrected && (
                  <p>
                    <b>내 답변 교정본</b>
                    {grade.corrected}
                  </p>
                )}
                {grade.expanded && (
                  <p>
                    <b>{n <= 2 ? '읽기 원문' : 'AL 목표 확장 예시'}</b>
                    {grade.expanded}
                  </p>
                )}
                {grade.reminder && <p>{grade.reminder}</p>}
                {source &&
                  n > 2 &&
                  r.status !== 'failed' &&
                  (r.context || (video.verified && !video.variants[n])) &&
                  (demo ? (
                    <p>
                      {source.book} · {source.phrase}
                    </p>
                  ) : (
                    <a
                      href={'/api/source/' + source.id + '#page=' + source.page}
                      target="_blank"
                      rel="noreferrer"
                    >
                      {source.book} {source.page}쪽 {source.row}행 · {source.phrase}{' '}
                      <ExternalLink size={13} />
                    </a>
                  ))}
              </div>
            )}
          </section>
        )
      })}
      <button className="secondary" onClick={() => window.scrollTo({ top: 0, behavior: 'smooth' })}>
        전체 평가와 채점으로 돌아가기
      </button>
    </>
  )
}
