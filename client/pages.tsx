import { useState, useEffect, useRef } from 'react'
import {
  ArrowRight,
  ChevronRight,
  ChevronDown,
  ArrowLeft,
  BookOpen,
  Bookmark,
  Download,
  Upload,
  Mic,
  ExternalLink,
} from 'lucide-react'
import {
  api,
  Item,
  Entry,
  Result,
  Dashboard,
  Session,
  Status,
  engineName,
  msg,
  PracticeState,
  MasteryReport,
  sequence,
  Mistake,
  useDraftPrefix,
} from './lib'
import { Practice } from './Practice'
import './journey.css'
import { usePlan } from './Plan'
import {
  GradeBox,
  ErrorText,
  Source,
  Sound,
  Feedback,
  Mark,
  Modal,
  Recorder,
  SpeechCheck,
  SpeechCandidates,
} from './widgets'

type Shared = { d: Dashboard; items: Item[]; mark: (i: number) => void; status: Status | null }
const words = { correct: '정답', improve: '다시 연습', blank: '무응답', unrated: '확인 대기' }
const held = (r?: Result) => !!(r?.speech_hold || r?.speech_suggestion)
const labelFor = (r: Result) => (held(r) ? '녹음 확인' : words[r.verdict])
const answerLabel = (answer: string, r?: Result) =>
  held(r) || (r?.speech_answer && r.speech_answer !== answer) ? '전사 초안' : '내 답변'

function transcript(answer: string, audio?: string, speech = false) {
  return { answer, audio: audio || undefined, speech: !!(speech && audio && answer.trim()) }
}

function RecordingOptions({
  value: { answer, audio, speech },
  onPick,
  disabled,
}: {
  value: Pick<Entry, 'answer' | 'audio' | 'speech'>
  onPick: (answer: string, speech: boolean) => void
  disabled: boolean
}) {
  if (!audio) return null
  return (
    <>
      {answer.trim() && (
        <SpeechCheck active={!!speech} onChange={(active) => onPick(answer, active)} disabled={disabled} />
      )}
      <SpeechCandidates
        key={audio}
        url={'/api/voice/' + audio + '/candidates'}
        active={!!speech}
        answer={answer}
        onPick={onPick}
        disabled={disabled}
      />
    </>
  )
}

function SpeechSubmission() {
  return (
    <p className="muted small">
      확인 전인 녹음은 최대 세 모델의 전사문을 함께 보내 비교해요. 직접 고르거나 수정·확정한 답변은 그
      문장만 채점해요.
    </p>
  )
}

function Question({
  entry,
  cycle,
  save,
  busy,
  editing,
  back,
}: {
  entry: Entry
  cycle: number
  save: (e: Entry, finish: boolean) => Promise<void>
  busy: boolean
  editing: boolean
  back?: () => void
}) {
  const draftKey = useDraftPrefix() + 'speakday-draft-' + entry.seq + '-' + entry.number
  const [x, set] = useState<Entry>(() => {
      if (editing || entry.done) return entry
      try {
        const saved = JSON.parse(sessionStorage.getItem(draftKey) || 'null')
        if (saved?.id !== entry.id || typeof saved.answer !== 'string') return entry
        return {
          ...entry,
          ...transcript(saved.answer, saved.audio ?? entry.audio, saved.speech),
          intent: saved.intent,
          seconds: saved.seconds,
        }
      } catch {
        return entry
      }
    }),
    [lock, hold] = useState(false)
  useEffect(() => {
    if (!editing && !entry.done)
      sessionStorage.setItem(
        draftKey,
        JSON.stringify({
          id: x.id,
          ...transcript(x.answer, x.audio, x.speech),
          intent: x.intent,
          seconds: x.seconds,
        }),
      )
  }, [x])
  const disabled = lock || busy
  const oral = cycle >= 3
  const limit = cycle >= 5 ? 10 : cycle === 4 ? 15 : undefined
  const self = useRef<HTMLTextAreaElement>(null)
  return (
    <div className="question">
      <div className="row">
        <span className="badge">{x.review ? '복습' : '진도'}</span>
        <span className="muted">
          {x.book} · {x.page}쪽 {x.row}행
        </span>
      </div>
      <h2>{x.ko}</h2>
      <p className="taskLead">
        {oral
          ? cycle >= 5
            ? '바로 말해 보세요. 문장을 무작위로 섞었어요.'
            : '먼저 소리 내어 말한 뒤, 인식된 문장을 확인하세요.'
          : '영어 예문을 보지 않고 먼저 작문하세요.'}
      </p>
      {!oral && (
        <textarea
          rows={3}
          aria-label="내 영어 답변"
          ref={self}
          lang="en"
          spellCheck={false}
          autoComplete="off"
          autoCorrect="off"
          maxLength={3000}
          readOnly={lock}
          value={x.answer}
          placeholder="한국어를 보고 떠오르는 영어 문장을 써 보세요."
          onChange={(e) => set({ ...x, answer: e.target.value, missing: false, speech: false })}
        />
      )}
      <Recorder
        maxSeconds={limit}
        audio={x.audio}
        lock={hold}
        onResult={(text, name, seconds) => {
          const draft = { ...x, seconds, missing: false, ...transcript(text, name, true) }
          set(draft)
          if (!editing && !entry.done) void save(draft, false)
          self.current?.focus()
        }}
      />
      {oral && (
        <textarea
          rows={3}
          aria-label="내 영어 답변"
          ref={self}
          lang="en"
          spellCheck={false}
          maxLength={3000}
          readOnly={lock}
          value={x.answer}
          placeholder="영어로 답해 보세요. 녹음한 문장은 여기서 수정할 수 있어요."
          onChange={(e) => set({ ...x, answer: e.target.value, missing: false, speech: false })}
        />
      )}
      <RecordingOptions
        value={x}
        disabled={disabled}
        onPick={(answer, speech) => set({ ...x, ...transcript(answer, x.audio, speech), missing: false })}
      />
      <details open={!!entry.intent}>
        <summary>다르게 말하고 싶은 내용이 있어요</summary>
        <input
          type="text"
          placeholder="예) 출퇴근 시간을 줄이고 싶다는 내용으로 바꿔 줘"
          maxLength={500}
          value={x.intent}
          onChange={(e) => set({ ...x, intent: e.target.value })}
        />
      </details>
      <div className="split controls">
        <button
          className="plain"
          disabled={disabled}
          onClick={() => save({ ...x, missing: true, answer: '', speech: false }, true)}
        >
          모르겠어요
        </button>
        <div className="row">
          {back && (
            <button className="secondary" onClick={back}>
              취소
            </button>
          )}
          <button
            className="primary"
            disabled={disabled || !x.answer.trim()}
            onClick={() => save({ ...x, missing: false }, true)}
          >
            {editing ? '수정 저장' : x.number === 10 ? '세트 마치기' : '다음 문장'} <ArrowRight size={17} />
          </button>
        </div>
      </div>
    </div>
  )
}
type Rehearsal = {
  id: number
  number: number
  day: string
  answer: string
  audio?: string
  speech?: boolean
  model?: string
  result?: Result
}

function Retell({
  x,
  close,
  saved,
}: {
  x: Entry
  close: () => void
  saved?: (attempt: Rehearsal) => void
}) {
  const plan = usePlan()
  const storage = useDraftPrefix() + 'speakday-rehearsal-' + x.seq + '-' + x.number + '-' + x.id
  const [draft, setDraft] = useState<ReturnType<typeof transcript> & { key: string }>(() => {
    try {
      const prior = JSON.parse(sessionStorage.getItem(storage) || 'null')
      if (prior?.key && typeof prior.answer === 'string')
        return { ...transcript(prior.answer, prior.audio, prior.speech), key: prior.key }
    } catch {
      /* Start with a fresh draft. */
    }
    return { ...transcript(''), key: crypto.randomUUID() }
  })
  const [history, setHistory] = useState<Rehearsal[]>([])
  const editor = useRef<HTMLTextAreaElement>(null)
  const [recording, lock] = useState(false),
    [busy, wait] = useState('loading'),
    [error, issue] = useState('')
  const endpoint = '/api/rehearsal'
  const query = '?seq=' + x.seq + '&number=' + x.number + '&item=' + x.id
  const disabled = !!busy || recording
  useEffect(() => {
    let live = true
    api<Rehearsal[]>(endpoint + query)
      .then((h) => {
        if (live) setHistory(h)
      })
      .catch((e) => {
        if (live) issue(msg(e))
      })
      .finally(() => {
        if (live) wait('')
      })
    return () => {
      live = false
    }
  }, [query])
  const edit = (answer: string, audio?: string, speech = false) => {
    const next = { ...transcript(answer, audio, speech), key: crypto.randomUUID() }
    setDraft(next)
    if (answer || audio) sessionStorage.setItem(storage, JSON.stringify(next))
    else sessionStorage.removeItem(storage)
  }
  const update = (record: Rehearsal) => {
    setHistory((list) => [record, ...list.filter((a) => a.id !== record.id)])
    saved?.(record)
  }
  const process = async (withGrade: boolean, previous?: Rehearsal) => {
    if (disabled) return
    if (withGrade && !plan.ready) {
      close()
      plan.open()
      return
    }
    issue('')
    let current = previous
    try {
      if (!current) {
        wait('saving')
        current = await api<Rehearsal>(endpoint, {
          item: x.id,
          number: x.number,
          seq: x.seq,
          answer: draft.answer,
          audio: draft.audio,
          speech: draft.speech,
          request_id: draft.key,
        })
        update(current)
        edit('')
      }
      if (!withGrade) {
        close()
        return
      }
      wait('grading')
      update(
        await api<Rehearsal>(endpoint + '/' + current.id + '/grade', {
          item: x.id,
          engine: 'codex',
          model: plan.model,
          generation: plan.generation,
        }),
      )
    } catch (e) {
      issue((current ? '답변은 저장했어요. 아래 기록에서 다시 요청할 수 있어요. ' : '') + msg(e))
    } finally {
      wait('')
    }
  }
  return (
    <Modal close={close} title="다시 말하기">
      <p>{x.ko}</p>
      <div className="stack">
        {x.answer && !x.missing && (
          <details>
            <summary>이전 답변 확인</summary>
            <p className="english">{x.answer}</p>
          </details>
        )}
        {!busy && <Recorder audio={draft.audio} lock={lock} onResult={(t, a) => edit(t, a, true)} />}
        <textarea
          ref={editor}
          value={draft.answer}
          onChange={(e) => edit(e.target.value, draft.audio)}
          disabled={disabled}
          lang="en"
          spellCheck={false}
          maxLength={3000}
          rows={3}
          placeholder="다시 말한 답변"
          aria-label="녹음한 답변을 확인하거나 직접 다시 쓰기"
        />
        <RecordingOptions
          value={draft}
          disabled={disabled}
          onPick={(answer, speech) => edit(answer, draft.audio, speech)}
        />
        <span className="muted small">
          녹음한 영어를 확인하거나 직접 써 보세요. 복기 기록은 진도와 오답 횟수에 영향을 주지 않아요.
        </span>
        {(draft.audio || history.some((h) => h.speech && !h.result)) && <SpeechSubmission />}
        <div className="row wrap">
          {draft.audio && history.some((h) => h.audio === draft.audio) && (
            <button className="link" disabled={disabled} onClick={() => edit('')}>
              불러온 초안 비우기
            </button>
          )}
          <button
            className="secondary"
            disabled={disabled || (!draft.answer.trim() && !draft.audio)}
            onClick={() => void process(false)}
          >
            연습 기록 저장
          </button>
          <button
            className="primary"
            disabled={disabled || (plan.ready && !draft.answer.trim())}
            onClick={() => void process(true)}
          >
            {plan.ready ? '저장하고 Codex 첨삭받기' : 'Codex 연결 설정'}
          </button>
        </div>
        {busy && (
          <span role="status">
            {busy === 'grading'
              ? 'Codex로 이 답변을 첨삭하고 있어요…'
              : busy === 'saving'
                ? '기록 저장 중…'
                : '복기 기록을 불러오고 있어요…'}
          </span>
        )}
        <ErrorText error={error} />
        {history.length > 0 && <h3>이 문장의 복기 기록</h3>}
        {history.map((h) => (
          <article className="response" key={h.id}>
            <div className="split wrap">
              <span className="muted small">
                {h.day}
                {h.model && ' · ' + h.model}
              </span>
              {h.result && <span className={'tag ' + h.result.verdict}>{labelFor(h.result)}</span>}
            </div>
            <p className="english">
              {h.answer ? answerLabel(h.answer, h.result) + ' · ' + h.answer : '영문 답변을 입력해 주세요.'}
            </p>
            {h.audio && <audio className="clip" controls src={'/api/voice/' + h.audio} />}
            {h.result && <Feedback x={x} r={h.result} />}
            <div className="row wrap">
              {plan.ready && !h.result && h.answer.trim() && (
                <button className="secondary" disabled={disabled} onClick={() => void process(true, h)}>
                  이 답변 Codex 첨삭받기
                </button>
              )}
              <button
                className="link"
                disabled={disabled || !!draft.answer || !!draft.audio}
                onClick={() => {
                  edit(h.answer, h.audio, h.speech)
                  editor.current?.focus()
                }}
              >
                {held(h.result)
                  ? '녹음 확인하고 다시 쓰기'
                  : h.audio
                    ? '이 답으로 다시 쓰기 · 녹음 재인식'
                    : '이 답으로 다시 쓰기'}
              </button>
            </div>
          </article>
        ))}
      </div>
    </Modal>
  )
}
function MistakeNote({ value: x }: { value: Mistake }) {
  if (x.legacy + x.count < 2) return null
  return (
    <div className="mistakeNote">
      <strong>반복 실수 · {x.name}</strong>
      <span>
        이번 학습 {x.count}회 · 이전 오답 {x.legacy}문장
      </span>
      {x.tip && <p>{x.tip}</p>}
    </div>
  )
}
export function Study({
  seq,
  status,
  d,
  start,
  refresh,
  mark,
}: Shared & { seq?: number; start: () => void; refresh: () => Promise<void> }) {
  const draftPrefix = useDraftPrefix()
  const [b, set] = useState<Session>(),
    [n, pick] = useState(1),
    [busy, lock] = useState(false),
    [err, issue] = useState(''),
    [editing, edit] = useState(false),
    [retell, repeat] = useState<Entry>(),
    [focus, setFocus] = useState<boolean | null>(null),
    [report, setReport] = useState<MasteryReport>()
  const sync = (res: Session) => {
    set(res)
    setFocus(null)
    edit(false)
    pick(res.entries.find((x) => !x.done)?.number || 1)
  }
  useEffect(() => {
    if (seq)
      api('/api/study/' + seq)
        .then(sync)
        .catch((e) => issue(msg(e)))
  }, [seq])
  useEffect(() => {
    if (!b?.results) return
    let active = true
    api<MasteryReport>('/api/mastery')
      .then((v) => {
        if (active) setReport(v)
      })
      .catch((e) => {
        if (active) issue(msg(e))
      })
    return () => {
      active = false
    }
  }, [b?.revision, b?.practice?.complete, focus])
  if (!seq)
    return (
      <section className="card empty">
        <h2>교재 연습</h2>
        <p>한국어를 보고 직접 말해 보세요.</p>
        <button className="primary" onClick={start}>
          학습 시작하기
        </button>
      </section>
    )
  if (!b) return <ErrorText error={err} />
  const answered = b.entries.filter((x) => x.done).length
  const save = async (x: Entry, done: boolean) => {
    lock(true)
    issue('')
    try {
      const res = await api('/api/study/' + seq + '/answer', { ...x, revision: b.revision, done })
      if (!done) {
        set(res)
        return
      }
      sessionStorage.removeItem(draftPrefix + 'speakday-draft-' + seq + '-' + x.number)
      if (editing) {
        edit(false)
        set(res.revision === b.revision ? b : res)
      } else sync(res)
      void refresh()
    } catch (e) {
      issue(msg(e))
    } finally {
      lock(false)
    }
  }
  const p = b.practice
  const practicing = !!(p && !editing && (focus ?? (p.reviewed && !p.complete)))
  const moveToPractice = async () => {
    if (!p || busy) return
    lock(true)
    issue('')
    try {
      const practice = p.reviewed
        ? p
        : await api<PracticeState>('/api/study/' + seq + '/practice', {
            revision: b.revision,
            stage: 'review',
          })
      set({ ...b, practice })
      setFocus(true)
      window.scrollTo(0, 0)
      void refresh()
    } catch (e) {
      issue(msg(e))
    } finally {
      lock(false)
    }
  }
  const nextStage = p?.steps.find((s) => !s.record)?.stage
  const label = nextStage === 'rewrite' ? '재작문' : nextStage === 'apply' ? '응용' : '말하기'
  const beginLabel = p?.complete
    ? '복습 기록 보기'
    : p?.reviewed
      ? label + ' 이어하기'
      : '리뷰 완료 · ' + label + ' 시작'
  const showQuestion = !b.completed || editing
  const pending = b.results?.filter(held) || []
  const revisit = b.results?.filter((x) => !held(x) && (x.verdict !== 'correct' || !x.used)) || []
  const mistakes = Array.from(new Set(revisit.map((x) => x.grammar).filter(Boolean)))
  const keyExpressions = Array.from(new Set(revisit.map((x) => b.entries[x.number - 1].phrase)))

  return (
    <>
      <div className="pageTitle">
        <div className="row">
          <button className="icon" onClick={() => (location.hash = 'today')} aria-label="오늘의 학습으로">
            <ArrowLeft size={21} />
          </button>
          <h1>
            {b.cycle}회독 · {b.round_no}세트
          </h1>
        </div>
        <span className="pill">{b.completed ? engineName(b.engine) : answered + ' / 10문장'}</span>
      </div>
      <ol className="journey" aria-label="이번 회독의 학습 순서">
        {sequence(b.cycle).map((task, index) => {
          const stage = p?.steps.find((s) => !s.record)?.stage
          const current = showQuestion
            ? 0
            : !practicing
              ? 1
              : stage === 'speak2' || (stage === 'speak' && [1, 3].includes(b.cycle))
                ? 3
                : 2
          return (
            <li
              key={task}
              aria-current={current === index && !p?.complete ? 'step' : undefined}
              className={p?.complete || index < current ? 'past' : ''}
            >
              <b>{index + 1}</b>
              {task}
            </li>
          )
        })}
      </ol>
      <div className="practiceLayout">
        <section className="card session">
          {practicing ? (
            <Practice
              batch={b}
              onChange={(practice) => {
                setFocus(true)
                set({ ...b, practice })
                if (practice.complete) void refresh()
              }}
              onClose={() => {
                setFocus(false)
                void refresh()
                window.scrollTo(0, 0)
              }}
            />
          ) : showQuestion ? (
            <>
              <div className="numbers">
                {b.entries.map((x) => (
                  <button
                    key={x.id}
                    className={n === x.number ? 'on' : x.done ? 'done' : ''}
                    disabled={
                      busy ||
                      (b.completed && editing && n !== x.number) ||
                      (!x.done && b.entries.find((y) => !y.done)?.number !== x.number)
                    }
                    onClick={() => pick(x.number)}
                  >
                    {x.number}
                  </button>
                ))}
              </div>
              {editing && (
                <p className="notice">수정하면 기존 첨삭을 비우고 세트 전체를 다시 첨삭할 수 있어요.</p>
              )}
              <Question
                key={n}
                entry={b.entries[n - 1]}
                cycle={b.cycle}
                busy={busy}
                save={save}
                editing={editing}
                back={editing ? () => edit(false) : undefined}
              />
            </>
          ) : (
            <div className="finished">
              <div className="split wrap">
                <h2>{b.results ? '세트 리뷰' : '10문장을 모두 마쳤어요'}</h2>
                <span className="muted">{b.completed}</span>
              </div>
              {b.results ? (
                <div className="row wrap breakdown">
                  {(Object.keys(words) as (keyof typeof words)[]).map((v) => (
                    <span key={v} className={'tag ' + v}>
                      {words[v]} {b.results!.filter((x) => !held(x) && x.verdict === v).length}
                    </span>
                  ))}
                  {pending.length > 0 && <span className="tag unrated">녹음 확인 {pending.length}</span>}
                </div>
              ) : (
                <p className="muted">내 답변을 확인한 다음 원하는 방식으로 한 번에 첨삭받으세요.</p>
              )}
              {b.entries.some((x) => x.audio && !x.missing) && <SpeechSubmission />}
              <GradeBox
                url={'/api/study/' + seq + '/grade'}
                body={{ revision: b.revision }}
                onDone={(v) => {
                  sync(v)
                  void refresh()
                }}
                status={status}
                reference
                label={b.results ? '다시 첨삭받기' : '세트 첨삭받기'}
              />
              {b.results && (
                <section className="soft recap">
                  <h3>이번 세트에서 기억할 것</h3>
                  {pending.length > 0 && (
                    <>
                      <div className="row wrap">
                        <strong>녹음 확인</strong>
                        {pending.map((r) => (
                          <button
                            className="chip"
                            key={r.number}
                            onClick={() =>
                              document
                                .getElementById('q' + r.number)
                                ?.scrollIntoView({ behavior: 'smooth' })
                            }
                          >
                            {r.number}번
                          </button>
                        ))}
                      </div>
                      <p>
                        ‘답변 수정’에서 녹음을 듣고 실제로 말한 문장을 고르거나 직접 고쳐 주세요. 현재
                        문장이 맞으면 ‘말한 그대로예요’를 선택하고 다시 첨삭받으세요.
                      </p>
                    </>
                  )}
                  {mistakes.length > 0 && (
                    <p>
                      <strong>핵심 문법</strong>　{mistakes.join(' · ')}
                    </p>
                  )}
                  {keyExpressions.length > 0 && (
                    <p>
                      <strong>교재 표현</strong>　{keyExpressions.join(' · ')}
                    </p>
                  )}
                  {revisit.length ? (
                    <div className="row wrap">
                      <strong>다시 풀 번호</strong>
                      {revisit.map((r) => (
                        <button
                          className="chip"
                          key={r.number}
                          onClick={() =>
                            document.getElementById('q' + r.number)?.scrollIntoView({ behavior: 'smooth' })
                          }
                        >
                          {r.number}번
                        </button>
                      ))}
                    </div>
                  ) : (
                    !pending.length && <p>모든 문장에서 교재 표현을 직접 활용했어요.</p>
                  )}
                  <p className="muted">
                    교재 표현을 쓰지 않은 정답도 다시 볼 수 있어요. 오답 횟수는 늘지 않아요.
                  </p>
                </section>
              )}
              {p && p.total > 0 && (
                <section className="beginPractice">
                  <div>
                    <strong>
                      {p.complete
                        ? '세트 복습 완료'
                        : p.reviewed
                          ? '복습을 이어서 해 보세요'
                          : '리뷰를 읽은 뒤 영어를 가리고 연습해요'}
                    </strong>
                    <p>
                      {p.done} / {p.total}회 · 직접 확인 · 추가 AI 요청 없음
                      {p.held.length ? ' · 녹음 보류 ' + p.held.length + '개 제외' : ''}
                    </p>
                  </div>
                  <button
                    data-testid="start-practice"
                    className="primary"
                    disabled={busy}
                    onClick={moveToPractice}
                  >
                    {beginLabel}
                    <ArrowRight size={16} />
                  </button>
                </section>
              )}
              {b.entries.map((x, i) => {
                const r = b.results?.[i]
                const stat = report?.items[x.id - 1]
                const mistake =
                  r?.grammar && r.verdict === 'improve'
                    ? report?.errors.find((v) => v.name === (report.aliases[r.grammar] || r.grammar))
                    : undefined
                return (
                  <article className="response" key={x.number} id={'q' + x.number}>
                    <div className="split">
                      <span className="mini">
                        Q{String(x.number).padStart(2, '0')} · {x.review ? '복습' : '진도'}
                      </span>
                      <div className="row">
                        {r && <span className={'tag ' + r.verdict}>{labelFor(r)}</span>}
                        <Mark selected={d.marked.includes(x.id)} change={() => mark(x.id)} />
                      </div>
                    </div>
                    <h3>{x.ko}</h3>
                    <div className="myAnswer">
                      <strong>{answerLabel(x.answer, r)}</strong>
                      <div className="english">{x.missing ? '무응답' : x.answer}</div>
                      {x.audio && <audio src={'/api/voice/' + x.audio} controls />}
                      {x.audio && x.seconds && <small>녹음 {x.seconds}초</small>}
                      {x.intent && <p>{x.intent}</p>}
                    </div>
                    {r && <Feedback x={x} r={r} />}
                    {mistake && <MistakeNote value={mistake} />}
                    {r && !held(r) && stat && !!stat.level && (
                      <p className="skillTag">
                        현재 숙련도 · {report?.levels[stat.level]} {stat.due && '　다음 복습 ' + stat.due}
                      </p>
                    )}
                    <div className="row wrap">
                      <button
                        className="link"
                        onClick={() => {
                          pick(x.number)
                          edit(true)
                          window.scrollTo(0, 0)
                        }}
                      >
                        답변 수정
                      </button>
                      <button
                        className="link"
                        onClick={() => repeat({ ...x, answer: r?.speech_answer || x.answer })}
                      >
                        <Mic size={15} />
                        다시 말하기
                      </button>
                      {r && (
                        <a className="link" href={'#tutor/' + x.id + '/' + b.seq + '-' + x.number}>
                          더 쉽게 바꾸기 <ChevronRight size={14} />
                        </a>
                      )}
                    </div>
                    {b.repeats
                      ?.filter((t) => t.number === x.number)
                      .map((t) => (
                        <p key={t.id}>
                          다시 말한 답변 · {t.answer || '녹음만 저장됨'}{' '}
                          <button
                            className="link"
                            onClick={() => repeat({ ...x, answer: r?.speech_answer || x.answer })}
                          >
                            복기 기록과 첨삭 보기
                          </button>
                          {t.audio && <audio className="clip" controls src={'/api/voice/' + t.audio} />}
                        </p>
                      ))}
                  </article>
                )
              })}
              <div className="split controls">
                <a className="link" href={'#notes/' + b.completed}>
                  복습 자료 받기
                </a>
                {p && p.total > 0 && !p.complete ? (
                  <button className="primary" disabled={busy} onClick={moveToPractice}>
                    {beginLabel}
                    <ArrowRight size={16} />
                  </button>
                ) : (
                  <button className="primary" onClick={start}>
                    다음 세트 <ArrowRight size={18} />
                  </button>
                )}
              </div>
            </div>
          )}
          <ErrorText error={err} />
        </section>
        <aside className="stack">
          <section className="card">
            <h2>{showQuestion ? '이번 세트' : '학습 기록'}</h2>
            <p className="cycleLead">{sequence(b.cycle).join(' → ')}</p>
            <div className="listLine">
              교재 진도 <b>{b.entries.filter((x) => !x.review).length}문장</b>
            </div>
            <div className="listLine">
              다시 연습 <b>{b.entries.filter((x) => x.review).length}문장</b>
            </div>
            <div className="listLine">
              저장된 녹음{' '}
              <b>
                {b.entries.filter((x) => x.audio).length +
                  (p?.steps.filter((s) => s.record?.audio).length || 0)}
                개
              </b>
            </div>
            <p className="helper">
              {showQuestion
                ? '다음 문장으로 이동할 때 저장해요. 한 세트를 마치기 전에는 정답을 보여주지 않아요.'
                : '세트별 기록과 녹음은 이 Mac에 남아요.'}
            </p>
            {p && p.total > 0 && (
              <div className="listLine">
                세트 복습
                <b>
                  {p.done} / {p.total}회
                </b>
              </div>
            )}
            {b.completed && !editing && (!practicing || p?.complete) && (
              <button className={p?.complete ? 'primary full' : 'link full'} onClick={start}>
                {p?.complete ? '다음 세트' : '나중에 복습하고 다음 세트로'} <ArrowRight size={17} />
              </button>
            )}
          </section>
          {b.completed && (
            <section className="card">
              <h2>복습 노트</h2>
              <p>오늘 연습한 문장으로 갤럭시 탭용 문제지와 해설본을 만들어 보세요.</p>
              <a className="link" href={'#notes/' + b.completed}>
                PDF 받기 <ArrowRight size={16} />
              </a>
            </section>
          )}
        </aside>
      </div>
      {retell && (
        <Retell
          x={retell}
          close={() => repeat(undefined)}
          saved={(record) =>
            set(
              (current) =>
                current && {
                  ...current,
                  repeats: [...(current.repeats || []).filter((h) => h.id !== record.id), record],
                },
            )
          }
        />
      )}
    </>
  )
}

export function Library({ d, items, mark }: Shared) {
  const [q, set] = useState(''),
    [category, filter] = useState('전체 교재'),
    [saved, toggle] = useState(false)
  const rows = items.filter(
    (x) =>
      (!saved || d.marked.includes(x.id)) &&
      (category === '전체 교재' || x.book === category) &&
      [x.en, x.ko, x.phrase, String(x.id)].some((s) => s.toLowerCase().includes(q.toLowerCase())),
  )
  const [limit, more] = useState(30)
  return (
    <>
      <div className="pageTitle">
        <h1>표현 보관함</h1>
        <button onClick={() => toggle(!saved)} className={'chip ' + (saved ? 'on' : '')}>
          <Bookmark size={15} />
          저장한 표현 {d.marked.length}
        </button>
      </div>
      {!d.demo && <Guides />}
      <section className="card">
        <div className="filters">
          <select aria-label="교재 선택" value={category} onChange={(e) => filter(e.target.value)}>
            {['전체 교재', ...new Set(items.map((x) => x.book))].map((b) => (
              <option key={b}>{b}</option>
            ))}
          </select>
          <input
            type="search"
            placeholder="한글, 영문, 표현 또는 문장 번호 검색"
            aria-label="표현 검색"
            value={q}
            onChange={(e) => set(e.target.value)}
          />
        </div>
        <p className="muted">{rows.length}문장</p>
        {rows.slice(0, limit).map((x) => (
          <article className="libraryRow" key={x.id}>
            <div className="split wrap">
              <span className="mini">
                #{x.id}　<Source x={x} />
              </span>
              <div className="row">
                <a className="link" href={'#tutor/' + x.id}>
                  튜터에게 묻기 <ChevronRight size={15} />
                </a>
                <Mark selected={d.marked.includes(x.id)} change={() => mark(x.id)} />
              </div>
            </div>
            <h3>{x.ko}</h3>
            <div className="english">
              {x.en}
              <Sound value={x.en} />
            </div>
            <span className="accent">{x.phrase}</span>
          </article>
        ))}
        {rows.length > limit && (
          <button className="secondary full" onClick={() => more(limit + 30)}>
            더 보기
          </button>
        )}
      </section>
    </>
  )
}

export function Tutor({
  d,
  items,
  status,
  itemId,
  context,
  mark,
}: Shared & { itemId: number; context?: string }) {
  const defaultRequest = '쉬운 표현으로 바꿔 주세요.'
  const draftKey = useDraftPrefix() + 'speakday-tutor-' + (itemId || 'new')
  const [saved] = useState(() => {
    // A study link always opens the latest version of that answer.
    if (context) return
    try {
      const value = JSON.parse(sessionStorage.getItem(draftKey) || 'null')
      if (
        value &&
        (!itemId || value.item === itemId) &&
        items[value.item - 1] &&
        typeof value.answer === 'string'
      )
        return value
    } catch {
      return
    }
  })
  const [item, pick] = useState<number>(saved?.item || itemId || Math.min(d.offset + 1, 395)),
    [question, ask] = useState<string>(saved?.question || ''),
    [draft, type] = useState(() => transcript(saved?.answer || '', saved?.audio, saved?.speech)),
    [request, describe] = useState<string>(saved?.request ?? defaultRequest),
    [conversation, resetRecorder] = useState(0),
    [recording, hold] = useState(false),
    [loading, wait] = useState(!!context),
    [error, issue] = useState('')
  const { answer, audio } = draft
  const disabled = recording || loading
  const [results, set] = useState<any>(),
    [history, remember] = useState<any[]>([]),
    [part, choose] = useState<string>(saved?.part || '교재 영작')
  const x = items[item - 1] || items[0]
  const load = () => api('/api/tutor').then(remember)
  useEffect(() => {
    void load().catch((e) => issue(msg(e)))
    if (!context) return
    let active = true
    const [seq, n] = context.split('-')
    void api<Session>('/api/study/' + seq)
      .then((b) => {
        if (!active) return
        const a = b.entries[+n - 1]
        if (a?.id !== itemId) throw new Error('교재 문장과 답변이 일치하지 않아요.')
        type(transcript(a.answer, a.audio, a.speech))
        if (a.intent) describe(a.intent)
      })
      .catch((e) => {
        if (active) issue(msg(e))
      })
      .finally(() => {
        if (active) wait(false)
      })
    return () => {
      active = false
    }
  }, [])
  useEffect(() => {
    if (context) return
    if (answer || audio || question || request !== defaultRequest)
      sessionStorage.setItem(draftKey, JSON.stringify({ ...draft, item, question, request, part }))
    else sessionStorage.removeItem(draftKey)
  }, [draft, item, question, request, part, context, draftKey])
  const parts = [
    '교재 영작',
    'Q1–2 지문 읽기',
    'Q3–4 사진 묘사',
    'Q5–7 질문 답하기',
    'Q8–10 정보 응답',
    'Q11 의견 제시',
  ]
  return (
    <>
      <div className="pageTitle">
        <h1>AI 튜터</h1>
        <span className="badge">목표 AL</span>
      </div>
      <div className="practiceLayout">
        <section className="card stack">
          <div className="row wrap">
            {parts.map((p) => (
              <button
                className={'chip ' + (part === p ? 'on' : '')}
                key={p}
                disabled={disabled}
                onClick={() => {
                  choose(p)
                  set(null)
                }}
              >
                {p}
              </button>
            ))}
          </div>
          <label>
            참고할 교재 문장
            <select
              value={x.id}
              disabled={disabled}
              onChange={(e) => {
                pick(+e.target.value)
                set(null)
                ask('')
              }}
            >
              {items.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.id} · {v.ko}
                </option>
              ))}
            </select>
          </label>
          <div className="soft">
            <div className="split">
              <Source x={x} />
              <Mark selected={d.marked.includes(x.id)} change={() => mark(x.id)} />
            </div>
            <div className="english">
              {x.en} <Sound value={x.en} />
            </div>
          </div>
          <label>
            질문 또는 말하고 싶은 상황
            <input
              value={question}
              onChange={(e) => ask(e.target.value)}
              placeholder={part === parts[0] ? x.ko : '질문과 사진·표에서 확인한 내용을 적어 주세요.'}
            />
          </label>
          <ErrorText error={error} />
          {loading ? (
            <span role="status">답변을 불러오고 있어요…</span>
          ) : (
            <Recorder
              key={conversation}
              audio={audio}
              lock={hold}
              onResult={(text, name) => {
                type(transcript(text, name, true))
                set(null)
              }}
            />
          )}
          <textarea
            aria-label="답변 초안"
            value={answer}
            disabled={disabled}
            maxLength={3000}
            onChange={(e) => {
              type(transcript(e.target.value, audio))
              set(null)
            }}
            placeholder="영어 답변을 입력하거나 녹음하세요. 초안 없이 한국어로 요청해도 돼요."
            rows={3}
          />
          <RecordingOptions
            value={draft}
            disabled={disabled}
            onPick={(text, active) => {
              type(transcript(text, audio, active))
              set(null)
            }}
          />
          <label>
            튜터에게 요청하기
            <textarea rows={2} value={request} onChange={(e) => describe(e.target.value)} />
          </label>
          <div className="row wrap">
            {['쉬운 표현으로 바꿔 주세요.', '교재 표현을 넣어 주세요.', '이유와 예시를 더해 주세요.'].map(
              (t) => (
                <button className="chip" key={t} onClick={() => describe(t)}>
                  {t}
                </button>
              ),
            )}
          </div>
          {audio && answer.trim() && <SpeechSubmission />}
          <GradeBox
            url="/api/tutor"
            body={{ item: x.id, question, ...draft, instruction: part + ' · ' + request }}
            label="튜터에게 묻기"
            disabled={disabled || !request.trim() || (part !== parts[0] && !question.trim())}
            status={status}
            onDone={(res) => {
              set({ ...res, x, ...draft, request })
              void load().catch((e) => issue(msg(e)))
              setTimeout(
                () => document.getElementById('tutorResult')?.scrollIntoView({ behavior: 'smooth' }),
                50,
              )
            }}
          />
          {results && (
            <article id="tutorResult" className="response">
              <h3>{results.request}</h3>
              <p>
                {answerLabel(results.answer, results.results[0])} · {results.answer || '초안 없음'}
              </p>
              {results.audio && results.audio !== audio && (
                <audio className="clip" controls src={'/api/voice/' + results.audio} />
              )}
              <Feedback r={results.results[0]} x={results.x} />
              {held(results.results[0]) && (
                <p>녹음을 듣고 말한 문장을 고르거나 초안을 수정하세요. 직접 확인한 뒤 다시 물어보세요.</p>
              )}
            </article>
          )}
        </section>
        <aside className="stack">
          <section className="card">
            <div className="split">
              <h2>대화 기록</h2>
              <button
                className="link"
                disabled={disabled}
                onClick={() => {
                  ask('')
                  type(transcript(''))
                  resetRecorder((v) => v + 1)
                  describe(defaultRequest)
                  set(null)
                }}
              >
                새 대화
              </button>
            </div>
            {!history.length && (
              <p className="muted">첨삭한 대화를 다시 열고 다른 표현을 요청할 수 있어요.</p>
            )}
            {history.map((t) => (
              <button
                key={t.id}
                className="chatRow"
                disabled={disabled}
                onClick={() => {
                  pick(t.item)
                  ask(t.question)
                  type(transcript(t.answer, t.audio, t.speech))
                  resetRecorder((v) => v + 1)
                  describe(t.instruction.split(' · ').slice(1).join(' · ') || t.instruction)
                  choose(t.instruction.split(' · ')[0])
                  set({
                    x: items[t.item - 1],
                    answer: t.answer,
                    audio: t.audio,
                    request: t.instruction,
                    results: [t.result],
                  })
                }}
              >
                <small>
                  {t.day}
                  {held(t.result) && ' · 녹음 확인'}
                </small>
                {t.question}
              </button>
            ))}
          </section>
          {!d.demo && parts.indexOf(part) > 0 && <Guides current={parts.indexOf(part)} />}
          <section className="card">
            <h2>제이크 풀이 참고</h2>
            <p className="muted">공식 채널의 파트별 핵심 정리 영상이에요.</p>
            {['qtuVB_T9VSo', 'U_Nqi4FZAHE', 'HU7VpP1HVsk', 'qA2WhENuyLA', '2V4PGVDXm4s'].map((id, i) => (
              <a
                className="listLine"
                key={id}
                target="_blank"
                rel="noreferrer"
                href={'https://www.youtube.com/watch?v=' + id}
              >
                {parts[i + 1]}
                <ExternalLink size={15} />
              </a>
            ))}
          </section>
        </aside>
      </div>
    </>
  )
}

const bookNames: Record<string, string> = {
  '28': '28시간에 끝내는 토익스피킹',
  key: '15개 템플릿 · 본교재',
  '15': '15개 템플릿 · 해설',
}
function Guides({ current }: { current?: number }) {
  const [guides, set] = useState<any[]>([]),
    [filter, pick] = useState(1)
  useEffect(() => {
    api('/api/books').then(set)
  }, [])
  const selected = current || filter
  return (
    <section className="card guide">
      <h2>제이크 전자책</h2>
      {!current && (
        <div className="row wrap">
          {['지문 읽기', '사진 묘사', '질문 답변', '정보 응답', '의견 제시'].map((s, i) => (
            <button
              key={s}
              className={'chip ' + (selected === i + 1 ? 'on' : '')}
              onClick={() => pick(i + 1)}
            >
              {s}
            </button>
          ))}
        </div>
      )}
      <div className="books">
        {guides
          .filter((g) => g.part === selected)
          .map((g, i) => (
            <div key={i}>
              <b>{g.title}</b>
              <p>{g.tip}</p>
              <a
                target="_blank"
                rel="noreferrer"
                className="source"
                href={'/api/books/' + g.book + '#page=' + g.page}
              >
                {bookNames[g.book]} · {g.page}쪽 <ArrowIcon />
              </a>
            </div>
          ))}
      </div>
      {!current && (
        <div className="row wrap">
          {['28', 'key', '15'].map((key) => (
            <a key={key} className="link" target="_blank" rel="noreferrer" href={'/api/books/' + key}>
              <BookOpen size={16} />
              {bookNames[key]}
            </a>
          ))}
        </div>
      )}
    </section>
  )
}
const ArrowIcon = () => <ExternalLink size={13} />
type ReviewRow = Entry &
  Result & {
    mastery?: string
    due?: string
    recurring?: Mistake
    legacy?: number
    round: number
    set_no: number
    previous?: string
    seq: number
  }
export function Review({ d, day, items, status, mark }: Shared & { day?: string }) {
  const [rehearse, retry] = useState<ReviewRow>()
  const [selected, choose] = useState(day || d.date),
    [scope, filter] = useState('weak')
  const [res, set] = useState<any>(),
    [err, issue] = useState(''),
    [busy, wait] = useState(false),
    [answers, update] = useState<string[]>([])
  const [ocr, read] = useState<any>(),
    [confirmed, check] = useState(false),
    [start, pick] = useState(0)
  const query = '?day=' + selected + '&scope=' + scope
  const load = () =>
    api('/api/review' + query)
      .then(set)
      .catch((e) => issue(msg(e)))
  useEffect(() => {
    let active = true
    read(undefined)
    set(undefined)
    issue('')
    check(false)
    pick(0)
    if (selected)
      api('/api/review' + query)
        .then((v) => {
          if (active) set(v)
        })
        .catch((e) => {
          if (active) issue(msg(e))
        })
    return () => {
      active = false
    }
  }, [query])
  const rows: ReviewRow[] = res?.rows || []
  const upload = async (file?: File) => {
    if (!file) return
    read(undefined)
    wait(true)
    issue('')
    check(false)
    pick(0)
    try {
      const form = new FormData()
      form.append('file', file)
      const result = await api('/api/handwriting' + query, form)
      read(result)
      update(result.pages.map((a: any) => a.text))
    } catch (e) {
      issue(msg(e))
    } finally {
      wait(false)
    }
  }
  return (
    <>
      <div className="pageTitle wrap">
        <h1>복습 노트</h1>
        {rehearse && <Retell x={rehearse} close={() => retry(undefined)} />}
        <input
          className="datePicker"
          disabled={busy}
          type="date"
          aria-label="복습 날짜"
          value={selected}
          max={d.date}
          onChange={(e) => choose(e.target.value)}
        />
      </div>
      <div className="practiceLayout">
        <section className="stack">
          <div className="card">
            <div className="split wrap">
              <div className="row wrap">
                <button
                  disabled={busy}
                  className={'chip ' + (scope === 'weak' ? 'on' : '')}
                  onClick={() => filter('weak')}
                >
                  취약 문장
                </button>
                <button
                  disabled={busy}
                  className={'chip ' + (scope === 'all' ? 'on' : '')}
                  onClick={() => filter('all')}
                >
                  전체 문제
                </button>
                {d.imported.errors > 0 && (
                  <button
                    disabled={busy}
                    className={'chip ' + (scope === 'archive' ? 'on' : '')}
                    onClick={() => filter('archive')}
                  >
                    기존 영작 오답
                  </button>
                )}
              </div>
              <span className="muted">{rows.length}문장</span>
            </div>
            {scope === 'archive' && (
              <p className="soft">
                이전 학습 {d.imported.set_start}세트까지 남은 오답 {d.imported.errors}개를 10문장씩 다시
                묶었어요. 이 목록은 그때의 기록으로 보관하고, 새 학습 결과는 취약 문장에 반영해요.
              </p>
            )}
            {scope === 'weak' && res?.speech_count > 0 && (
              <div className="soft split wrap">
                <span>녹음 확인이 필요한 답변 {res.speech_count}개는 취약 문장에서 제외했어요.</span>
                <button className="link" disabled={busy} onClick={() => filter('all')}>
                  전체 문제에서 확인하기 <ArrowRight size={16} />
                </button>
              </div>
            )}
            {res && !rows.length && (
              <div className="empty">
                <BookOpen size={28} />
                <h3>{res.all_count ? '취약 문장이 없어요.' : '아직 완료한 세트가 없어요.'}</h3>
                <p className="muted">
                  {res.all_count
                    ? '전체 문제에서 모든 답변을 볼 수 있어요.'
                    : '10문장을 마치면 이곳에서 답변과 복습 자료를 확인할 수 있어요.'}
                </p>
                <a className="link" href="#today">
                  오늘의 학습으로 <ArrowRight size={16} />
                </a>
              </div>
            )}
            {rows.map((x, i) => (
              <details className="reviewItem" key={i} open={held(x) ? true : undefined}>
                <summary>
                  <div className="split">
                    <span className="mini">
                      {x.legacy ? '복습 ' + x.set_no + '세트' : x.round + '회독 · ' + x.set_no + '세트'}{' '}
                      {x.number}번
                    </span>
                    <span className={'tag ' + x.verdict}>{labelFor(x)}</span>
                  </div>
                  <div className="split">
                    <h3>{x.ko}</h3>
                    <ChevronDown size={18} />
                  </div>
                </summary>
                {x.legacy ? (
                  <p>기존 영작 {x.legacy}세트에서 확인한 내용</p>
                ) : (
                  <p>
                    {x.previous && (
                      <>
                        처음 답변 · {x.previous}
                        <br />
                      </>
                    )}
                    {answerLabel(x.answer, x)} · {x.answer || '무응답'}
                    {held(x) && x.audio && (
                      <audio className="clip" controls src={'/api/voice/' + x.audio} />
                    )}
                  </p>
                )}
                <button
                  className="secondary"
                  onClick={() => retry({ ...x, answer: x.speech_answer || x.answer })}
                >
                  <Mic size={15} /> 다시 풀기 · 복기 기록
                </button>
                <Feedback r={x} x={x} />
                {x.recurring && <MistakeNote value={x.recurring} />}
                {x.mastery && (
                  <p className="skillTag">
                    숙련도 · {x.mastery} {x.due && '　다음 복습 ' + x.due}
                  </p>
                )}
                <div className="split">
                  <a className="link" href={x.legacy ? '#tutor/' + x.id : '#study/' + x.seq}>
                    {x.legacy ? '튜터에게 묻기' : held(x) ? '세트에서 전사문 확인하기' : '세트 다시 보기'}{' '}
                    <ChevronRight size={16} />
                  </a>
                  <Mark selected={d.marked.includes(x.id)} change={() => mark(x.id)} />
                </div>
              </details>
            ))}
          </div>
          {ocr && (
            <section className="card stack">
              <h2>필기 내용 확인</h2>
              <p>인식한 문장이 원본과 같은지 확인하세요. 비워 둔 칸은 무응답으로 남아요.</p>
              {ocr.pages.slice(start, start + 10).map((p: any, k: number) => {
                const i = k + start
                return (
                  <label key={i}>
                    {rows[i].set_no}세트 {rows[i].number}번 · {rows[i].ko}
                    <img className="preview" alt={i + 1 + '번 원본 필기'} src={p.preview} />
                    <input
                      aria-label={'필기 ' + (i + 1)}
                      spellCheck={false}
                      value={answers[i]}
                      onChange={(e) => {
                        check(false)
                        update(answers.map((a, j) => (i === j ? e.target.value : a)))
                      }}
                    />
                  </label>
                )
              })}
              <div className="split">
                <button
                  className="secondary"
                  disabled={start === 0}
                  onClick={() => {
                    check(false)
                    pick(start - 10)
                  }}
                >
                  이전
                </button>
                {start + 1}~{Math.min(start + 10, answers.length)} / {answers.length}
                <button
                  className="secondary"
                  disabled={answers.length <= start + 10}
                  onClick={() => {
                    check(false)
                    pick(start + 10)
                  }}
                >
                  다음
                </button>
              </div>
              <label className="row">
                <input type="checkbox" checked={confirmed} onChange={(e) => check(e.target.checked)} />
                원본과 대조했고 빈칸과 철자를 확인했어요.
              </label>
              <GradeBox
                status={status}
                disabled={!confirmed}
                url="/api/handwriting/grade"
                label="필기 재첨삭"
                body={{
                  day: selected,
                  scope,
                  answers: answers.slice(start, start + 10),
                  start,
                  confirmed,
                  ids: ocr.ids,
                }}
                onDone={() => {
                  check(false)
                  void load()
                }}
              />
            </section>
          )}
          {res?.written?.map((h: any) => (
            <section className="card" key={h.id}>
              <h2>필기 재첨삭 · {engineName(h.engine)}</h2>
              <p className="muted">
                {h.recorded} · {h.grades.length}문장
              </p>
              {h.grades.map((g: Result, i: number) => (
                <details key={i}>
                  <summary>{h.answers[i].ko}</summary>
                  <p>{h.answers[i].answer || '무응답'}</p>
                  <Feedback
                    r={g}
                    x={items.find(
                      (v) =>
                        v.book === h.answers[i].book &&
                        v.page === h.answers[i].page &&
                        v.row === h.answers[i].row,
                    )}
                  />
                </details>
              ))}
            </section>
          ))}
        </section>
        <aside className="stack">
          <section className="card stack">
            <h2>갤럭시 탭 복습 자료</h2>
            <span className="muted">
              {scope === 'weak' ? '취약 문장' : scope === 'archive' ? '기존 영작 오답' : '전체 문제'} ·{' '}
              {rows.length}문장
            </span>
            {rows.length ? (
              <>
                <a className="primary" href={'/api/paper' + query + '&solutions=false'} download>
                  <Download size={17} />
                  필기용 문제지 PDF
                </a>
                <a className="secondary" href={'/api/paper' + query + '&solutions=true'} download>
                  <Download size={17} />
                  정답·해설 PDF
                </a>
                <label className="upload">
                  <Upload size={17} />
                  {busy ? '인식 중…' : '필기한 PDF 불러오기'}
                  <input
                    aria-label="필기 PDF"
                    type="file"
                    accept="application/pdf"
                    disabled={busy}
                    onChange={(e) => {
                      void upload(e.target.files?.[0])
                      e.target.value = ''
                    }}
                  />
                </label>
                <span className="muted small">
                  같은 날짜와 범위의 문제지에 작성해 주세요. 필기는 Mac에서 읽으며 회독과 오답 수에 영향을
                  주지 않아요.
                </span>
              </>
            ) : (
              <p className="muted">복습할 문장이 있으면 두 종류의 PDF를 받을 수 있어요.</p>
            )}
            <ErrorText error={err} />
          </section>
          <section className="card">
            <h2>자주 하는 실수</h2>
            {res?.errors?.length ? (
              res.errors.map(([e, n]: [string, number]) => (
                <div className="listLine" key={e}>
                  {e}
                  <b>{n}회</b>
                </div>
              ))
            ) : (
              <p className="muted">첨삭에서 확인한 실수를 유형별로 모아요.</p>
            )}
          </section>
          <section className="card">
            <h2>학습한 날짜</h2>
            {[...new Set(d.history.map((b) => b.completed).filter(Boolean))].map((day) => (
              <button disabled={busy} className="listLine full" key={day} onClick={() => choose(day!)}>
                {day}
                <ChevronRight size={16} />
              </button>
            ))}
          </section>
        </aside>
      </div>
    </>
  )
}
