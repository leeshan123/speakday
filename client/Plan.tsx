import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { Check, CircleCheck, ExternalLink, ShieldCheck, X } from 'lucide-react'
import { api, msg } from './lib'

const usage = 'https://chatgpt.com/settings/usage'
type Plan = {
  connected: boolean
  confirmed: boolean
  available: boolean
  reason: string
  account: string
  generation: string
}
type Model = { slug: string; name: string }
const empty: Plan = {
  connected: false,
  confirmed: false,
  available: false,
  reason: '',
  account: '',
  generation: '',
}
const ctx = createContext({ ...empty, ready: false, model: '', open: () => {} })
export const usePlan = () => useContext(ctx)
const savedModel = () => localStorage.getItem('speakday.planModel') || ''

export function PlanProvider({ children }: { children: ReactNode }) {
  const [state, update] = useState(empty)
  const [model, pick] = useState(savedModel)
  const [options, setOptions] = useState<Model[]>([])
  const [visible, show] = useState(location.hash === '#plan')
  const [checking, busy] = useState('')
  const [error, issue] = useState('')
  const [checked, setChecked] = useState(false)
  const [pending, signin] = useState(false)
  const dialog = useRef<HTMLDialogElement>(null)
  const latest = useRef(0)
  const ready = !!(state.available && state.connected && state.confirmed && model && state.generation)
  const apply = (s: Plan) => {
    update(s)
    if (!s.available) {
      setOptions([])
      pick('')
    }
  }
  const refresh = async () => {
    const id = ++latest.current
    try {
      const s = await api<Plan>('/api/plan')
      if (id !== latest.current) return
      apply(s)
      if (s.generation !== state.generation) {
        setChecked(false)
        setOptions([])
        if (s.connected) {
          signin(false)
          issue('')
        }
        pick(s.available ? savedModel() : '')
      }
    } catch (e) {
      if (id === latest.current) {
        issue(msg(e))
        apply(empty)
      }
    }
  }
  const open = () => {
    setChecked(false)
    issue('')
    show(true)
    void refresh()
  }
  const close = () => {
    if (location.hash === '#plan') history.replaceState(null, '', '#today')
    show(false)
  }
  useEffect(() => {
    void refresh()
    function watch() {
      if (location.hash === '#plan') open()
    }
    window.addEventListener('hashchange', watch)
    return () => window.removeEventListener('hashchange', watch)
  }, [])
  useEffect(() => {
    const onFocus = () => {
      if (!checking) void refresh()
    }
    window.addEventListener('focus', onFocus)
    const timer = pending && visible && !checking ? window.setInterval(onFocus, 2000) : undefined
    return () => {
      window.removeEventListener('focus', onFocus)
      clearInterval(timer)
    }
  }, [pending, visible, checking, state.generation])
  useEffect(() => {
    if (visible && dialog.current) {
      const d = dialog.current
      d.showModal()
      return () => d.close()
    }
  }, [visible])

  const handle = async (action: 'enable' | 'disable' | 'models' | 'logout') => {
    if (checking) return
    const id = ++latest.current
    const generation = state.generation
    busy(action)
    issue('')
    try {
      if (action === 'logout') {
        apply(await api('/api/plan/logout', { generation }))
        setChecked(false)
        signin(false)
        return
      }
      if (action !== 'models') {
        const s = await api<Plan>('/api/plan/confirm', { generation, enabled: action === 'enable' })
        if (id !== latest.current) return
        setChecked(false)
        apply(s)
        if (!s.available || action === 'disable') return
      }
      const items = await api<Model[]>('/api/plan/models', { generation })
      if (id !== latest.current) return
      setOptions(items)
      const preferred = savedModel()
      const next =
        items.find((x) => x.slug === preferred) || items.find((x) => x.slug === 'gpt-6.3-astra') || items[0]
      if (next) {
        pick(next.slug)
        localStorage.setItem('speakday.planModel', next.slug)
      }
    } catch (e) {
      issue(msg(e))
      await refresh()
    } finally {
      busy('')
    }
  }
  return (
    <ctx.Provider value={{ ...state, model, ready, open }}>
      {children}
      {visible && (
        <dialog
          className="planDialog"
          ref={dialog}
          aria-label="ChatGPT 구독 연결"
          onCancel={close}
          onClick={(e) => {
            if (e.target === dialog.current) close()
          }}
        >
          <div className="modal stack">
            <div className="split">
              <span className="planLabel">
                <ShieldCheck size={18} /> Speakday · Codex
              </span>
              <button aria-label="연결 설정 닫기" className="icon" onClick={close}>
                <X size={21} />
              </button>
            </div>
            <div>
              <h2>ChatGPT 구독 연결</h2>
              <p>영작 10문장, 복기, 모의고사 11문항, AI 튜터에서 버튼을 누르면 Codex가 첨삭해요.</p>
            </div>
            <ol className="planSteps">
              {['계정 연결', '크레딧 차단 확인', '모델 선택'].map((text, i) => {
                const step = state.connected ? (state.confirmed ? 2 : 1) : 0
                return (
                  <li key={text} className={step === i ? 'current' : step > i ? 'done' : ''}>
                    <span>{step > i ? <Check size={14} /> : i + 1}</span>
                    {text}
                  </li>
                )
              })}
            </ol>
            {state.connected && (
              <div className="split wrap">
                <b className="planLabel">
                  <CircleCheck size={16} />
                  {state.account} 연결됨
                </b>
                <button className="link" disabled={!!checking} onClick={() => void handle('logout')}>
                  로그아웃
                </button>
              </div>
            )}
            {!state.connected ? (
              <>
                <div className="soft">
                  <h3>내 구독 사용량으로 첨삭받기</h3>
                  <p>
                    ChatGPT 로그인 후 구독 사용을 허용하세요. 연결만으로 답안을 전송하지 않아요. 다음
                    단계에서 외부 앱의 추가 크레딧 사용을 차단해 주세요.
                  </p>
                </div>
                <form
                  action="/api/plan/connect"
                  method="post"
                  target="_blank"
                  rel="noopener"
                  onSubmit={() => {
                    signin(true)
                    issue('')
                  }}
                >
                  <button className="primary full" type="submit">
                    Continue with ChatGPT <ExternalLink size={16} />
                  </button>
                </form>
                {pending && (
                  <div className="row wrap">
                    <span>새 탭에서 로그인하고 돌아오세요.</span>
                    <button className="link" onClick={() => void refresh()}>
                      연결 확인
                    </button>
                  </div>
                )}
              </>
            ) : !state.confirmed ? (
              <>
                <div className="soft">
                  <h3>구독 한도까지만 사용하려면</h3>
                  <p>
                    ChatGPT 사용량 설정의 앱 제한에서 <b>한도 도달 후 다른 앱의 크레딧 사용 허용</b>을 꺼
                    주세요. 이 설정은 다른 연결 앱에도 적용됩니다.
                  </p>
                  <a className="link" href={usage} target="_blank" rel="noreferrer">
                    ChatGPT 사용량 설정 <ExternalLink size={15} />
                  </a>
                </div>
                <label className="planCheck">
                  <input type="checkbox" checked={checked} onChange={(e) => setChecked(e.target.checked)} />
                  외부 앱의 크레딧 사용이 꺼져 있음을 직접 확인했어요.
                </label>
                <p className="muted">
                  Speakday는 해당 설정을 조회하거나 변경할 수 없어요. 확인할 수 없으면 체크하지 마세요.
                </p>
                <button
                  className="primary full"
                  disabled={!checked || !!checking}
                  onClick={() => void handle('enable')}
                >
                  차단 확인 및 모델 조회
                </button>
              </>
            ) : (
              <>
                <div className="planModel">
                  <label>
                    첨삭 모델
                    {options.length ? (
                      <select
                        value={model}
                        onChange={(e) => {
                          pick(e.target.value)
                          localStorage.setItem('speakday.planModel', e.target.value)
                        }}
                      >
                        {options.map((o) => (
                          <option value={o.slug} key={o.slug}>
                            {o.name}
                          </option>
                        ))}
                      </select>
                    ) : (
                      <span>{model || '계정에서 사용 가능한 모델을 조회하세요.'}</span>
                    )}
                  </label>
                  <button className="link" disabled={!!checking} onClick={() => void handle('models')}>
                    모델 목록 조회
                  </button>
                </div>
                <div className="soft">
                  <h3>ChatGPT 구독 사용량을 공유해요</h3>
                  <p>
                    크레딧 차단을 직접 확인한 상태예요. 설정을 다시 켜면 한도 초과 시 크레딧을 쓸 수 있어요.
                    바꾸기 전에 Speakday의 자동 첨삭을 중지하세요.
                  </p>
                  <div className="row wrap">
                    <a className="link" href={usage} target="_blank" rel="noreferrer">
                      사용량 확인 <ExternalLink size={14} />
                    </a>
                    <button className="link" disabled={!!checking} onClick={() => void handle('disable')}>
                      구독 첨삭 중지
                    </button>
                  </div>
                </div>
                {ready && (
                  <button className="primary full" disabled={!!checking} onClick={close}>
                    학습으로 돌아가기
                  </button>
                )}
              </>
            )}
            {checking && (
              <span role="status">
                {checking === 'logout' ? '로그아웃 중…' : '구독 설정을 확인하는 중…'}
              </span>
            )}
            {error && (
              <p role="alert" className="notice bad">
                {error}
              </p>
            )}
            {state.reason &&
              !state.available &&
              !state.reason.startsWith('Speakday') &&
              !state.reason.startsWith('다른 앱') && <p className="notice">{state.reason}</p>}
            <p className="muted">
              문제와 답변, 미확정 녹음의 인식 결과(최대 3개), 교재 표현과 복습에 필요한 기록을 텍스트로
              전송해요. 녹음과 PDF 원본은 이 Mac에 남습니다.
            </p>
          </div>
        </dialog>
      )}
    </ctx.Provider>
  )
}

export function PlanButton() {
  const { ready, open, connected } = usePlan()
  return (
    <button
      className={'planPill' + (ready ? ' enabled' : '')}
      onClick={open}
      title="ChatGPT 구독 연결 설정"
    >
      <ShieldCheck size={16} />
      {ready ? 'Codex 연결됨' : connected ? '구독 설정' : '구독 연결'}
    </button>
  )
}
