import { useEffect, useRef, useState } from 'react'
import {
  ArrowLeft,
  Check,
  CircleCheck,
  Lightbulb,
  MessageCircle,
  Mic,
  PenLine,
  RotateCcw,
} from 'lucide-react'
import {
  api,
  msg,
  useDraftPrefix,
  type PracticeRating,
  type PracticeState,
  type PracticeStep,
  type Session,
} from './lib'
import { ErrorText, Recorder, Sound, SpeechCandidates } from './widgets'
import './practice.css'

const stages = {
  rewrite: { title: '안 보고 다시 쓰기', icon: PenLine, help: '한국어만 보고 영어로 다시 써 보세요.' },
  speak: { title: '직접 말하기', icon: Mic, help: '영어 문장을 떠올리고 소리 내어 말해 보세요.' },
  speak2: { title: '두 번째 말하기', icon: Mic, help: '첫 답변을 보지 않고 한 번 더 말해 보세요.' },
  apply: {
    title: '새 상황에 적용하기',
    icon: MessageCircle,
    help: '배운 표현으로 이 상황에 맞는 새 문장을 소리 내어 말해 보세요.',
  },
}
const ratings = { again: '다시 연습', hint: '힌트 사용', success: '스스로 성공' }
const icons = { again: RotateCcw, hint: Lightbulb, success: Check }
const choices: PracticeRating[] = ['again', 'hint', 'success']

type Props = {
  batch: Session
  onChange: (state: PracticeState) => void
  onClose: () => void
  endpoint?: string
}

function Progress({ state }: { state: PracticeState }) {
  const order = [...new Set(state.steps.map((s) => s.stage))]
  const current = state.steps.find((step) => !step.record)?.stage
  return (
    <div className="recallProgress">
      <div className="split">
        <strong>복습 진행</strong>
        <span data-testid="practice-progress">
          {state.done} / {state.total}
        </span>
      </div>
      <ol aria-label="복습 단계">
        {order.map((stage) => {
          const steps = state.steps.filter((v) => v.stage === stage)
          const done = steps.filter((v) => v.record).length
          const title =
            stage === 'speak' && order.includes('speak2') ? '첫 번째 말하기' : stages[stage].title
          return (
            <li key={stage} aria-current={stage === current ? 'step' : undefined}>
              <progress max={steps.length} value={done} aria-label={title} />
              <span>
                {done === steps.length && <Check size={14} aria-hidden />}
                {title}
              </span>
              <small>
                {done} / {steps.length}
              </small>
            </li>
          )
        })}
      </ol>
      {state.held.length > 0 && (
        <p className="helper">녹음을 확인할 {state.held.join('·')}번은 이번 복습에서 제외했어요.</p>
      )}
    </div>
  )
}

function Finished({
  state,
  onClose,
  daily,
}: {
  state: PracticeState
  onClose: () => void
  daily: boolean
}) {
  const saved = state.steps.flatMap((s) => (s.record ? [{ ...s, record: s.record }] : []))
  return (
    <div className="recallFinish">
      <CircleCheck size={40} aria-hidden />
      <h2 tabIndex={-1}>{daily ? '오늘의 응용 연습을 마쳤어요' : '세트 복습을 마쳤어요'}</h2>
      <p className="muted">직접 평가한 {saved.length}개 답변을 기록했어요.</p>
      <dl className="recallScores">
        {choices.map((rating) => (
          <div key={rating}>
            <dt>{ratings[rating]}</dt>
            <dd data-testid={'practice-stat-' + rating}>
              {saved.filter((s) => s.record?.rating === rating).length}
            </dd>
          </div>
        ))}
      </dl>
      <button className="primary" onClick={onClose}>
        <ArrowLeft size={17} aria-hidden />
        {daily ? '오늘의 학습으로' : '세트 리뷰로 돌아가기'}
      </button>
      {saved.length > 0 && (
        <details className="recallLog">
          <summary>복습 답변과 녹음 다시 보기</summary>
          {saved.map(({ stage, number, prompt, record }) => (
            <article key={stage + number}>
              <div className="split wrap">
                <span className="mini">
                  {stages[stage].title} · {number}번
                </span>
                <strong>{ratings[record.rating]}</strong>
              </div>
              <h3>{prompt}</h3>
              <p>
                {record.answer ||
                  (record.spoken
                    ? '녹음 없이 직접 말했어요.'
                    : record.audio
                      ? '녹음만 저장했어요.'
                      : '답변을 떠올리지 못했어요.')}
              </p>
              {record.audio && (
                <audio
                  controls
                  preload="none"
                  aria-label={stages[stage].title + ' ' + number + '번 녹음'}
                  src={'/api/voice/' + record.audio}
                />
              )}
            </article>
          ))}
        </details>
      )}
    </div>
  )
}

type Draft = {
  answer: string
  audio?: string
  spoken: boolean
  hinted: boolean
  revealed: boolean
  applied: boolean
}
function restore(key: string): Draft {
  const empty = { answer: '', spoken: false, hinted: false, revealed: false, applied: false }
  try {
    const saved = JSON.parse(sessionStorage.getItem(key) || 'null')
    if (typeof saved?.answer === 'string') return { ...empty, ...saved }
  } catch {
    // Keep practice available even if browser storage is unavailable.
  }
  return empty
}

function normalize(text: string) {
  return text
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, ' ')
    .trim()
}

function Recall({
  batch,
  state,
  step,
  onChange,
  onClose,
  endpoint,
  storage,
}: Props & { state: PracticeState; step: PracticeStep; storage: string }) {
  const { stage, number } = step
  const entry = batch.entries.find((x) => x.number === number)!
  const result = batch.results?.find((x) => x.number === number)
  const reference = result?.corrected?.trim() || entry.en
  const oral = stage !== 'rewrite'
  const apply = stage === 'apply'
  const Icon = stages[stage].icon
  const [draft, setDraft] = useState<Draft>(() => restore(storage))
  const [locked, lock] = useState(false)
  const [saving, wait] = useState(false)
  const [error, issue] = useState('')
  const sending = useRef(false)
  const comparison = useRef<HTMLHeadingElement>(null)
  const { answer, audio, spoken, revealed, applied, hinted } = draft
  const answered = oral ? (audio ? !!answer.trim() : spoken) : !!answer.trim()
  const repeated =
    apply &&
    !!answer.trim() &&
    [entry.en, reference, entry.answer, result?.speech_answer].some(
      (v) => v && normalize(v) === normalize(answer),
    )
  const canSucceed = answered && !hinted && (!apply || (applied && !repeated))
  const update = (change: Partial<Draft>) => setDraft((d) => ({ ...d, ...change }))
  useEffect(() => {
    try {
      sessionStorage.setItem(storage, JSON.stringify(draft))
    } catch {
      issue('이 탭에서 임시 저장을 할 수 없어요. 페이지를 닫기 전에 복습 결과를 저장해 주세요.')
    }
  }, [draft, storage])
  useEffect(() => {
    if (revealed) comparison.current?.focus()
  }, [revealed])

  const rate = async (rating: PracticeRating) => {
    if (
      !revealed ||
      locked ||
      sending.current ||
      (rating === 'success' && !canSucceed) ||
      (rating === 'hint' && (!answered || repeated))
    )
      return
    sending.current = true
    wait(true)
    issue('')
    try {
      const next = await api<PracticeState>(endpoint || '/api/study/' + state.seq + '/practice', {
        revision: state.revision,
        stage,
        number,
        answer: answer.trim(),
        audio,
        spoken: oral && spoken && !audio,
        ...(apply && rating === 'success' ? { applied: true } : {}),
        rating,
      })
      try {
        sessionStorage.removeItem(storage)
      } catch {
        // The server already saved this step.
      }
      onChange(next)
    } catch (e) {
      issue(msg(e))
      sending.current = false
      wait(false)
    }
  }
  return (
    <>
      <div className="split wrap">
        <span className="recallStage">
          <Icon size={17} aria-hidden />
          {stages[stage].title} · {number}번
        </span>
        <button className="link" disabled={locked || saving} onClick={onClose}>
          <ArrowLeft size={15} aria-hidden />
          {endpoint ? '오늘의 학습으로' : '리뷰로 돌아가기'}
        </button>
      </div>
      <h2 className="recallPrompt" tabIndex={-1}>
        {step.prompt}
      </h2>
      {!revealed ? (
        <>
          <p className="muted">{stages[stage].help}</p>
          {oral && (
            <Recorder
              audio={audio}
              lock={lock}
              onResult={(text, name) => update({ answer: text, audio: name, spoken: false })}
            />
          )}
          <textarea
            aria-label="복습 영어 답변"
            lang="en"
            value={answer}
            rows={3}
            maxLength={3000}
            disabled={locked}
            spellCheck={false}
            autoComplete="off"
            autoCorrect="off"
            onChange={(e) => update({ answer: e.target.value })}
            placeholder={
              oral ? '녹음한 영어를 확인하거나 직접 입력하세요.' : '기억나는 영어 문장을 써 보세요.'
            }
          />
          {oral && !audio && (
            <label className="recallCheck">
              <input
                type="checkbox"
                checked={spoken}
                disabled={locked}
                onChange={(e) => update({ spoken: e.target.checked })}
              />
              녹음 없이 직접 말했어요
            </label>
          )}
          {oral && !audio && !spoken && answer.trim() && (
            <p className="muted">소리 내어 말한 뒤 위 항목을 체크해야 ‘스스로 성공’을 선택할 수 있어요.</p>
          )}
          {audio && (
            <SpeechCandidates
              key={audio}
              url={'/api/voice/' + audio + '/candidates'}
              answer={answer}
              active={false}
              selfCheck
              disabled={locked}
              onPick={(text) => update({ answer: text })}
            />
          )}
          {hinted && (
            <div className="recallHint">
              <Lightbulb size={18} aria-hidden />
              <div>
                <strong lang="en">{entry.phrase}</strong>
                <br />
                힌트를 본 뒤 떠올린 답변은 ‘힌트 사용’으로 기록해 주세요.
              </div>
            </div>
          )}
          <div className="split wrap controls">
            {!hinted && (
              <button className="plain" disabled={locked} onClick={() => update({ hinted: true })}>
                <Lightbulb size={16} aria-hidden />
                표현 힌트
              </button>
            )}
            <button className="primary" disabled={locked} onClick={() => update({ revealed: true })}>
              답안 확인
            </button>
          </div>
        </>
      ) : (
        <>
          <div className="recallMine">
            <h3 ref={comparison} tabIndex={-1}>
              이번 답변
            </h3>
            <p>
              {answer ||
                (spoken
                  ? '녹음 없이 직접 말했어요.'
                  : audio
                    ? '녹음을 듣고 말한 내용을 확인해 주세요.'
                    : '답변을 떠올리지 못했어요.')}
            </p>
            {audio && <audio aria-label="이번 답변 재생" controls src={'/api/voice/' + audio} />}
          </div>
          {oral && !audio && answer.trim() && (
            <label className="recallCheck">
              <input
                type="checkbox"
                checked={spoken}
                disabled={saving}
                onChange={(e) => update({ spoken: e.target.checked, applied: false })}
              />
              답안을 보기 전에 녹음 없이 직접 말했어요
            </label>
          )}
          <div className="recallReference">
            <strong>
              {apply
                ? '원래 문장에서 쓴 표현'
                : result?.corrected?.trim()
                  ? '첨삭에서 확인한 문장'
                  : '교재 예문'}
            </strong>
            <div className="english" lang="en">
              {reference} <Sound value={reference} />
            </div>
            <b lang="en">{entry.phrase}</b>
            {result?.reminder && result.reminder !== entry.phrase && <p>{result.reminder}</p>}
            {apply && <p>예문과 다른 상황에서도 같은 표현을 자연스럽게 썼는지 확인하세요.</p>}
          </div>
          {apply && answered && !repeated && !hinted && (
            <label className="recallCheck">
              <input
                type="checkbox"
                checked={applied}
                disabled={saving}
                onChange={(e) => update({ applied: e.target.checked })}
              />
              새 상황에 이 표현을 사용했어요
            </label>
          )}
          <p className="muted">
            {repeated
              ? '원래 답변과 같아요. 새 상황에 맞춰 다른 문장을 만들어 보세요.'
              : oral && !audio && !spoken && !!answer.trim()
                ? '직접 말한 문장인지 확인해 주세요.'
                : !answered
                  ? '답변이 비어 있어요. 힌트를 보고 시도하거나 다시 연습할 문장으로 남겨 두세요.'
                  : hinted
                    ? '힌트를 보고 떠올렸다면 ‘힌트 사용’을 선택해 주세요.'
                    : '의미와 표현을 스스로 확인하세요. 평가를 선택하면 저장하고 다음으로 넘어가요.'}
          </p>
          <div className="recallChoices" role="group" aria-label="직접 평가">
            {choices.map((rating) => {
              const RatingIcon = icons[rating]
              return (
                <button
                  key={rating}
                  className={rating === 'success' ? 'primary' : 'secondary'}
                  disabled={
                    saving ||
                    (rating === 'success' && !canSucceed) ||
                    (rating === 'hint' && (!answered || repeated))
                  }
                  onClick={() => void rate(rating)}
                >
                  <RatingIcon size={17} aria-hidden />
                  {ratings[rating]}
                </button>
              )
            })}
          </div>
          <button
            className="link"
            disabled={saving}
            onClick={() => update({ revealed: false, applied: false, hinted: true })}
          >
            힌트를 보고 다시 시도
          </button>
          {saving && (
            <span className="muted" role="status">
              복습 결과를 저장하고 있어요…
            </span>
          )}
        </>
      )}
      <ErrorText error={error} />
    </>
  )
}

export function Practice(props: Props) {
  const draftPrefix = useDraftPrefix()
  const { batch, endpoint, onClose } = props
  const state = batch.practice
  const step = state?.steps.find((s) => !s.record)
  const root = useRef<HTMLElement>(null)
  useEffect(() => {
    root.current?.querySelector<HTMLHeadingElement>('h2')?.focus()
  }, [state?.seq, state?.done])
  if (!state || (!state.complete && !step))
    return (
      <button className="link" onClick={onClose}>
        {endpoint ? '오늘의 학습으로' : '리뷰로 돌아가기'}
      </button>
    )
  const storage =
    draftPrefix + ['speakday-practice', state.seq, state.revision, step?.stage, step?.number].join('-')
  return (
    <section
      className="recall"
      ref={root}
      aria-label="세트 복습"
      data-testid="practice"
      data-stage={state.complete ? 'complete' : step?.stage}
      data-number={step?.number}
    >
      <Progress state={state} />
      {state.complete ? (
        <Finished state={state} daily={!!endpoint} onClose={onClose} />
      ) : (
        step && <Recall key={storage} {...props} state={state} step={step} storage={storage} />
      )}
    </section>
  )
}
