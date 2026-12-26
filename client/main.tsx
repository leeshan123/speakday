import React, { useState, useEffect } from 'react'
import { createRoot } from 'react-dom/client'
import {
  Settings2,
  BookOpen,
  ChevronRight,
  ArrowRight,
  Check,
  CalendarDays,
  MessagesSquare,
  NotepadText,
  Headphones,
  Flag,
  Settings,
} from 'lucide-react'
import { api, Dashboard, DemoMode, Item, Status, msg, Session, MasteryReport, sequence } from './lib'
import { Modal, ErrorText, modelLabel } from './widgets'
import { Study, Tutor, Library, Review } from './pages'
import Exam from './Exam'
import { Practice } from './Practice'
import { Mastery } from './Mastery'
import { PlanProvider, PlanButton } from './Plan'
import './style.css'

const routes = ['오늘의 학습', '교재 연습', 'AI 튜터', '실전 모의고사', '복습 노트', '표현 보관함']
const slugs = ['today', 'study', 'tutor', 'exam', 'notes', 'library']
const fmt = (date: string) =>
  new Date(date + 'T12:00:00').toLocaleDateString('ko-KR', {
    month: 'long',
    day: 'numeric',
    weekday: 'long',
  })
function progressLabel(b: Session) {
  if (!b.completed) return '이어 풀기'
  if (!b.training) return '첨삭 대기'
  if (!b.training.total) return '녹음 확인'
  if (b.training.complete) return '복습 완료'
  return b.training.reviewed ? '복습 ' + b.training.done + '/' + b.training.total : '리뷰 확인'
}

function DailyPractice() {
  const [session, set] = useState<Session>()
  const [error, fail] = useState('')
  useEffect(() => {
    api<Session>('/api/daily/start', {})
      .then(set)
      .catch((e) => fail(msg(e)))
  }, [])
  return (
    <>
      <div className="pageTitle">
        <h1>오늘의 응용 연습</h1>
        {!session && (
          <a className="link" href="#today">
            오늘의 학습으로
          </a>
        )}
      </div>
      <div className="card session dailySession">
        <ErrorText error={error} />
        {session ? (
          <Practice
            batch={session}
            endpoint="/api/daily/practice"
            onChange={(practice) => set({ ...session, practice })}
            onClose={() => {
              location.hash = 'today'
            }}
          />
        ) : (
          !error && <p role="status">연습할 문장을 준비하고 있어요.</p>
        )}
      </div>
    </>
  )
}

function Home({
  d,
  items,
  go,
  start,
  settings,
  open,
}: {
  d: Dashboard
  items: Item[]
  go: (p: number) => void
  start: () => void
  settings: () => void
  open: (id: number) => void
}) {
  const [plan, show] = useState(false),
    [calendar, pick] = useState(false)
  const [report, setReport] = useState<MasteryReport>()
  const [loadError, fail] = useState('')
  useEffect(() => {
    let active = true
    api<MasteryReport>('/api/mastery')
      .then((r) => {
        if (active) setReport(r)
      })
      .catch((e) => {
        if (active) fail(msg(e))
      })
    return () => {
      active = false
    }
  }, [d])
  const percent = (d.offset / 395) * 100
  const last = d.history[0]
  const resume = !d.active && last?.completed && !last.training?.complete ? last : undefined
  const daily = d.history.filter((b) => b.completed === d.date).reverse()
  const [more, showMore] = useState(false)
  const [future, setFuture] = useState(0)
  const count = d.active?.entries.filter((x) => x.done).length || 0
  const futureCount = Math.max(1, d.plan.left)
  const today = d.date.slice(0, 4) + '년 ' + fmt(d.date)
  const links = [
    {
      name: 'AI 튜터',
      desc: '내 답변을 쉬운 영어로 바꾸기',
      icon: MessagesSquare,
      tab: 2,
      color: 'purple',
    },
    {
      name: '실전 모의고사',
      desc: '11문항 연속 녹음과 일괄 채점',
      icon: Headphones,
      tab: 3,
      color: 'blue',
    },
    { name: '복습 노트', desc: '취약 문장과 필기용 PDF', icon: NotepadText, tab: 4, color: 'orange' },
  ]
  return (
    <>
      <div className="pageTitle">
        <h1>오늘의 학습</h1>
        <button className="date" onClick={() => pick(true)}>
          <CalendarDays size={17} />
          {today}
        </button>
      </div>
      <div className="grid-main">
        <section className="hero">
          <img src="/run.svg" alt="" aria-hidden="true" className="heroArt" />
          <div className="heroCopy">
            <div className="row">
              <span className="badge heroLabel">
                <BookOpen size={15} /> 교재 연습
              </span>
              <span className="heroRound">{resume?.cycle || d.cycle}회독</span>
            </div>
            <h2>
              {resume?.round_no || d.number}세트
              {resume
                ? ' ' + progressLabel(resume)
                : d.active
                  ? ' 이어서 풀기'
                  : d.confirmed || !d.baseline
                    ? '를 시작해 볼까요?'
                    : '부터 이어갈까요?'}
            </h2>
            <p>
              {resume
                ? resume.training
                  ? '첨삭은 저장됐어요. 이어서 연습하세요.'
                  : '10문장을 제출했어요. 한 번에 첨삭받으세요.'
                : d.active
                  ? count + '문장 완료 · ' + (10 - count) + '문장 남았어요'
                  : !d.confirmed
                    ? d.baseline
                      ? '지난 영작 기록에서 ' + d.baseline + '문장까지 공부했어요.'
                      : '한국어를 보고 영어로 열 문장을 써 보세요.'
                    : d.cycle > 5
                      ? '5회독을 마쳤어요. 더 연습할 수 있어요.'
                      : d.plan.left === 0
                        ? '오늘 목표를 마쳤어요. 추가로 연습할 수 있어요.'
                        : d.cycle < 4
                          ? '복습 ' +
                            (10 - Math.min(7, 395 - d.offset)) +
                            '문장과 진도 ' +
                            Math.min(7, 395 - d.offset) +
                            '문장을 연습해요.'
                          : '5권에서 문장을 골고루 섞어 연습해요.'}
            </p>
            <p className="heroMethod">{sequence(resume?.cycle || d.cycle).join(' → ')}</p>
            <button className="heroAction" onClick={resume ? () => open(resume.seq) : start}>
              {resume ? '세트 이어가기' : d.active ? '이어서 학습하기' : '학습 시작하기'}
              <ArrowRight size={19} />
            </button>
          </div>
        </section>
        <section className="card progressCard">
          <div className="split">
            <h2>회독 진도</h2>
            <button className="link" onClick={() => show(true)}>
              학습 계획 <ChevronRight size={16} />
            </button>
          </div>
          <div className="progressContent">
            <div
              className="ring"
              style={{ background: 'conic-gradient(#06a576 ' + percent + '%, #edf2ef 0)' }}
            >
              <div>
                <b>
                  {Math.round(percent)}
                  <small>%</small>
                </b>
              </div>
            </div>
            <div>
              <span className="muted">{d.confirmed || !d.baseline ? '현재 진도' : '기존 영작 기록'}</span>
              <div className="big">
                {d.offset} <span>/ 395문장</span>
              </div>
              <small className="accent">{395 - d.offset}문장 남음</small>
            </div>
          </div>
          <div className="split stepsHead">
            <span>{d.cycle > 5 ? '5회독 달성' : d.cycle + '회독 진행 중'}</span>
            <span>목표 5회독</span>
          </div>
          <div className="steps">
            {[1, 2, 3, 4, 5].map((n) => (
              <div key={n}>
                <i style={{ width: (n < d.cycle ? 100 : n === d.cycle ? percent : 0) + '%' }} />
              </div>
            ))}
          </div>
        </section>
        <section className="card taskCard">
          <div className="split">
            <div className="row">
              <h2>오늘의 세트</h2>
              <span className="pill">
                {d.plan.left + daily.length === 0
                  ? '목표 달성'
                  : daily.length + ' / ' + (daily.length + d.plan.left) + ' 제출'}
              </span>
            </div>
            <span className="muted small">한 세트 10문장</span>
          </div>
          <div className="tiles">
            {daily.map((b) => (
              <button
                key={b.seq}
                className={b.training?.complete ? 'tile done' : 'tile inReview'}
                onClick={() => open(b.seq)}
              >
                <div className="split">
                  <b>{b.round_no}세트</b>
                  {b.training?.complete ? <Check size={17} /> : <ChevronRight size={16} />}
                </div>
                <span>{progressLabel(b)}</span>
              </button>
            ))}
            {Array.from({ length: futureCount }, (_, i) => (
              <button
                key={'p' + i}
                className={'tile ' + (i === 0 ? 'current' : '')}
                onClick={() => (i === 0 ? start() : setFuture(i))}
              >
                <div className="split">
                  <b>{d.number + i}세트</b>
                  {i === 0 ? (
                    <span className="play">
                      <ArrowRight size={14} />
                    </span>
                  ) : (
                    <span className="emptyCheck" />
                  )}
                </div>
                <span>
                  {!i
                    ? d.active
                      ? count + ' / 10문장'
                      : d.plan.left
                        ? '시작하기'
                        : '추가 연습'
                    : '학습 전'}
                </span>
              </button>
            ))}
          </div>
          {!d.confirmed && (
            <button className="link checkProgress" onClick={settings}>
              <Settings2 size={16} /> 시작 진도 변경
            </button>
          )}
        </section>
        <section className="card quick">
          <h2>바로가기</h2>
          {links.map(({ name, desc, icon: Icon, tab, color }) => (
            <button className="quickRow" key={tab} onClick={() => go(tab)}>
              <span className={'squircle ' + color}>
                <Icon size={21} />
              </span>
              <div>
                <b>{name}</b>
                <span>{desc}</span>
              </div>
              <ChevronRight size={18} />
            </button>
          ))}
        </section>
      </div>
      {report && report.daily.total > 0 && (
        <section className="card dailyChallenge split wrap">
          <div>
            <h2>오늘의 응용 연습</h2>
            <p>
              복습일이 된 표현 {report.daily.total}개를 새로운 상황에서 써 보세요. 세트 진도와 별도로
              기록해요.
            </p>
          </div>
          <a className="secondary" href="#today/practice">
            {report.daily.done} / {report.daily.total} ·{' '}
            {report.daily.done === report.daily.total
              ? '기록 보기'
              : report.daily.done
                ? '이어서 연습'
                : '응용 시작'}{' '}
            <ArrowRight size={17} />
          </a>
        </section>
      )}
      <ErrorText error={loadError} />
      {report && <Mastery report={report} items={items} />}
      {d.history.length > 0 && (
        <section className="card recent">
          <div className="split">
            <h2>최근 학습 기록</h2>
            {d.history.length > 5 && (
              <button className="link" onClick={() => showMore(!more)}>
                {more ? '접기' : '전체 보기'} <ChevronRight size={16} />
              </button>
            )}
          </div>
          {d.history.slice(0, more ? undefined : 5).map((b) => (
            <button className="recentRow" key={b.seq} onClick={() => open(b.seq)}>
              <BookOpen size={18} />
              <b>
                {b.cycle}회독 · {b.round_no}세트
              </b>
              <span className="muted">{b.completed || '진행 중'}</span>
              <span>{progressLabel(b)}</span>
              <ChevronRight size={18} />
            </button>
          ))}
        </section>
      )}
      {plan && (
        <Modal title="시험일까지 학습 계획" close={() => show(false)}>
          <p className="muted">
            {d.target} · AL 목표 · 5회독까지 남은 {d.plan.sets_left}세트
          </p>
          {[1, 2, 3, 4, 5].map((n, i) => {
            const end = new Date(d.plan.deadlines[i] + 'T12:00:00')
            return (
              <div className="planRow" key={n}>
                <b className={n === d.cycle ? 'accent' : ''}>{n}회독</b>
                <div>
                  {sequence(n).join(' → ')}
                  <small>{n < 4 ? '진도 7문장 + 복습 3문장' : '무작위 10문장'}</small>
                  <small>
                    {n < d.cycle
                      ? '완료'
                      : n === d.cycle
                        ? d.plan.remaining + '세트 남음'
                        : n < 4
                          ? '57세트'
                          : '40세트'}
                  </small>
                </div>
                <span>
                  {end.getMonth() + 1}월 {end.getDate()}일까지
                </span>
              </div>
            )
          })}
          <p>
            세트 진도는 처음 열 문장을 제출할 때 반영해요. 재작문과 말하기는 복습 완료로 따로 표시해요.
            마지막 세트는 남은 문장과 취약 표현으로 채워요. 복습은 진도에 중복으로 세지 않아요.
          </p>
          <button
            className="secondary"
            onClick={() => {
              show(false)
              settings()
            }}
          >
            시험일 설정
          </button>
        </Modal>
      )}
      {calendar && (
        <Modal title="최근 7일 학습량" close={() => pick(false)}>
          {d.week.map((day) => (
            <div className="planRow" key={day.day}>
              <b>{fmt(day.day)}</b>
              <span>{day.count}세트</span>
              <button
                className="link"
                onClick={() => {
                  location.hash = 'notes/' + day.day
                }}
              >
                복습 <ChevronRight size={14} />
              </button>
            </div>
          ))}
        </Modal>
      )}
      {future > 0 && (
        <Modal title={d.number + future + '세트'} close={() => setFuture(0)}>
          <p>복습 문제는 앞 세트에 남긴 답변에 따라 달라져요. {d.number}세트부터 순서대로 풀어 주세요.</p>
          <button
            className="primary"
            onClick={() => {
              setFuture(0)
              start()
            }}
          >
            {d.number}세트 시작하기 <ArrowRight size={16} />
          </button>
        </Modal>
      )}
    </>
  )
}

function SettingsDialog({
  d,
  status,
  close,
  save,
  starting,
}: {
  d: Dashboard
  status: Status | null
  close: () => void
  save: (v: any) => Promise<void>
  starting: boolean
}) {
  const [base, setBase] = useState(String(d.baseline)),
    [num, setNum] = useState(String(d.number - 1))
  const [target, setTarget] = useState(d.target),
    [err, issue] = useState(''),
    [saving, set] = useState(false)
  const locked = d.history.length > 0
  const previous = d.imported
  const presets: [number, number, string][] = [[0, 0, '처음부터']]
  if (previous.baseline > 0 && previous.baseline < 395)
    presets.push([previous.baseline, previous.set_start, previous.set_start + '세트에서 계속'])
  presets.push([395, 56, '1회독 완료'])
  const accept = async (e: React.FormEvent) => {
    e.preventDefault()
    set(true)
    try {
      await save({ baseline: +base, set_start: +num, target })
    } catch (e) {
      issue(msg(e))
    } finally {
      set(false)
    }
  }
  return (
    <Modal title={starting ? '어디까지 공부하셨나요?' : '학습 설정'} close={close}>
      <form className="stack" onSubmit={accept}>
        {!locked && (
          <>
            <p className="muted">
              {previous.baseline ? (
                <>
                  이전 학습 {previous.set_start}세트 기록은 {previous.baseline}번까지예요. 이후에 더
                  풀었다면 마지막 진도를 맞춰 주세요.
                  {previous.errors > 0 &&
                    ` ${previous.baseline}번부터는 기존 오답 ${previous.errors}개도 복습에 활용해요.`}
                </>
              ) : (
                '처음 공부한다면 바로 시작하세요. 이미 푼 문장이 있다면 마지막 문장 번호와 마친 세트 수를 입력하세요.'
              )}
            </p>
            <div className="row wrap">
              {presets.map(([n, k, label]) => (
                <button
                  key={n}
                  type="button"
                  className={Number(base) === n ? 'chip on' : 'chip'}
                  onClick={() => {
                    setBase(String(n))
                    setNum(String(k))
                  }}
                >
                  {label}
                </button>
              ))}
            </div>
            <div className="pair">
              <label>
                마친 문장 번호
                <input
                  required
                  type="number"
                  min={0}
                  max={395}
                  value={base}
                  onChange={(e) => setBase(e.target.value)}
                />
              </label>
              <label>
                마친 세트 수
                <input
                  required
                  min={0}
                  max={10000}
                  type="number"
                  value={num}
                  onChange={(e) => setNum(e.target.value)}
                />
              </label>
            </div>
          </>
        )}
        <label>
          목표 시험일
          <input
            required
            type="date"
            min="2025-01-01"
            max="2099-12-31"
            value={target}
            onChange={(e) => setTarget(e.target.value)}
          />
        </label>
        {!starting && (
          <>
            <label>
              예문 읽기 속도
              <select
                defaultValue={localStorage.getItem('speed') || '0.95'}
                onChange={(e) => localStorage.setItem('speed', e.target.value)}
              >
                {[0.75, 0.85, 0.95, 1, 1.15].map((n) => (
                  <option key={n} value={n}>
                    {n}배속
                  </option>
                ))}
              </select>
            </label>
            <div className="soft">
              <h3>첨삭과 녹음</h3>
              <p>상단의 구독 연결에서 Codex 첨삭을 설정할 수 있어요.</p>
              <p>Mac AI · {status?.local.reason || '확인 중'}</p>
              <p>
                음성 전사 ·{' '}
                {status?.voice_models?.length
                  ? 'Mac에서 Whisper ' + status.voice_models.map(modelLabel).join(' · ')
                  : status?.voice
                    ? 'Mac에서 사용 가능'
                    : '확인 중'}
              </p>
              <p>
                녹음은 Mac에서 글로 바꿔요. Codex 첨삭을 누르면 인식 결과를 문맥에 맞게 한 번에 비교해요.
                확실하지 않은 문항은 점수와 오답 집계에서 빼요.
              </p>
              <p>원본 녹음과 학습 기록은 Mac에 저장해요.</p>
            </div>
          </>
        )}
        <ErrorText error={err} />
        <button className="primary" disabled={saving}>
          {starting ? (+base === 395 ? '2회독 1세트' : +num + 1 + '세트') + ' 시작하기' : '설정 저장'}
          <ArrowRight size={17} />
        </button>
      </form>
    </Modal>
  )
}
function App() {
  const [hash, setHash] = useState(location.hash),
    [d, setD] = useState<Dashboard>(),
    [status, setStatus] = useState<Status | null>(null)
  const [items, setItems] = useState<Item[]>([]),
    [modal, show] = useState(''),
    [err, issue] = useState('')
  const [route, id, extra] = hash.replace(/^#/, '').split('/'),
    tab = Math.max(0, slugs.indexOf(route))
  const refresh = () =>
    api<Dashboard>('/api/dashboard')
      .then(setD)
      .catch((e) => issue(msg(e)))
  const go = (n: number) => {
    location.hash = slugs[n]
  }
  const open = (seq: number) => {
    location.hash = 'study/' + seq
  }
  const start = async (skip = false) => {
    if (!skip && !d?.confirmed) {
      show('start')
      return
    }
    try {
      const b = await api('/api/study/start', {})
      await refresh()
      open(b.seq)
    } catch (e) {
      issue(msg(e))
    }
  }
  useEffect(() => {
    void refresh()
    api<Item[]>('/api/catalog')
      .then(setItems)
      .catch((e) => issue(msg(e)))
    api<Status>('/api/status')
      .then(setStatus)
      .catch((e) => issue(msg(e)))
    const change = () => {
      show('')
      issue('')
      setHash(location.hash)
      window.scrollTo(0, 0)
      window.speechSynthesis?.cancel()
      void refresh()
    }
    window.addEventListener('hashchange', change)
    const update = () => {
      if (!document.hidden) void refresh()
    }
    const clock = window.setInterval(() => {
      const local = new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Seoul' })
      if (local !== document.body.dataset.today) update()
    }, 60000)
    document.addEventListener('visibilitychange', update)
    window.speechSynthesis?.getVoices()
    return () => {
      clearInterval(clock)
      removeEventListener('hashchange', change)
      document.removeEventListener('visibilitychange', update)
    }
  }, [])
  useEffect(() => {
    if (d) document.body.dataset.today = d.date
  }, [d?.date])
  if (!d || !items.length)
    return (
      <main className="loading">
        {err ? (
          <ErrorText error={err} />
        ) : (
          <>
            <img width="44" src="/mark.svg" alt="" />
            학습 기록을 불러오고 있어요.
          </>
        )}
      </main>
    )
  const mark = async (i: number) => {
    try {
      const marked = await api('/api/mark/' + i, {})
      setD((prev) => prev && { ...prev, marked })
    } catch (e) {
      issue(msg(e))
    }
  }
  const quick = { d, items, status, mark }
  const nav = (n: number) => {
    if (n === 1 && !d.active && d.history[0]?.completed && !d.history[0].training?.complete)
      open(d.history[0].seq)
    else if (n === 1) void start()
    else go(n)
  }
  return (
    <DemoMode.Provider value={d.demo}>
      <header className="top">
        <div className="shell">
          <a className="brand" href="#today">
            <img width={35} src="/mark.svg" alt="" />
            Speakday
          </a>
          <nav>
            {routes.map((n, i) => (
              <button key={n} onClick={() => nav(i)} aria-current={tab === i ? 'page' : undefined}>
                {n}
              </button>
            ))}
          </nav>
          <div className="tools">
            <PlanButton />
            <button className="examDay" onClick={() => show('settings')}>
              <Flag size={15} fill="currentColor" />
              AL <i />{' '}
              {d.plan.days === 0
                ? 'D-Day'
                : d.plan.days < 0
                  ? 'D+' + Math.abs(d.plan.days)
                  : 'D−' + d.plan.days}
            </button>
            <button
              className="icon"
              aria-label="학습 설정"
              title="학습 설정"
              onClick={() => show('settings')}
            >
              <Settings size={21} />
            </button>
          </div>
        </div>
      </header>
      <main className="shell">
        {d.demo && (
          <div className="demoNotice" role="note">
            <span className="badge">예제 모드</span>
            예제 문장으로 연습한 기록은 따로 저장해요.
          </div>
        )}
        <ErrorText error={err} />
        {tab === 0 ? (
          id === 'practice' ? (
            <DailyPractice />
          ) : (
            <Home
              d={d}
              items={items}
              start={() => start()}
              go={go}
              open={open}
              settings={() => show('settings')}
            />
          )
        ) : tab === 1 ? (
          <Study
            key={id}
            seq={Number(id) || d.active?.seq}
            {...quick}
            refresh={refresh}
            start={() => start()}
          />
        ) : tab === 2 ? (
          <Tutor key={hash} {...quick} itemId={Number(id)} context={extra} />
        ) : tab === 3 ? (
          <Exam />
        ) : tab === 4 ? (
          <Review key={hash} {...quick} day={id} />
        ) : (
          <Library {...quick} />
        )}
      </main>
      {modal && (
        <SettingsDialog
          d={d}
          status={status}
          close={() => show('')}
          starting={modal === 'start'}
          save={async (body) => {
            const next = await api('/api/setup', body)
            setD(next)
            show('')
            if (modal === 'start') await start(true)
          }}
        />
      )}
    </DemoMode.Provider>
  )
}
createRoot(document.getElementById('root')!).render(
  <PlanProvider>
    <App />
  </PlanProvider>,
)
