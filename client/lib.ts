import { createContext, useContext } from 'react'

export const DemoMode = createContext(false)

// A different catalog can run at the same localhost address in the same tab.
export function useDraftPrefix() {
  return useContext(DemoMode) ? 'demo-' : ''
}

export async function api<T = any>(url: string, body?: any): Promise<T> {
  const data = body instanceof FormData
  const r = await fetch(
    url,
    body === undefined
      ? { cache: 'no-store' }
      : {
          method: 'POST',
          body: data ? body : JSON.stringify(body),
          headers: data ? {} : { 'content-type': 'application/json' },
        },
  )
  const v = await r.json().catch(() => null)
  if (!r.ok)
    throw new Error(
      typeof v?.detail === 'string'
        ? v.detail
        : r.status === 422
          ? '입력 내용과 파일 형식을 확인해 주세요.'
          : '저장하지 못했습니다. Mac에서 사이트가 실행 중인지 확인해 주세요.',
    )
  return v
}
export type Mic = { begin: () => void; end: () => Promise<Blob>; close: () => void }
function wav(frames: Float32Array[], hz: number) {
  const len = frames.reduce((s, f) => s + f.length, 0)
  if (len < hz * 0.05) throw new Error('녹음이 너무 짧습니다. 마이크를 확인하고 다시 시도해 주세요.')
  const source = new Float32Array(len)
  let p = 0
  for (const frame of frames) {
    source.set(frame, p)
    p += frame.length
  }
  const ratio = hz / 16000,
    n = Math.floor(len / ratio)
  const bytes = new ArrayBuffer(44 + 2 * n),
    d = new DataView(bytes)
  const ascii = (off: number, s: string) => {
    for (let i = 0; i < s.length; i++) d.setUint8(off + i, s.charCodeAt(i))
  }
  ascii(0, 'RIFF')
  d.setUint32(4, 36 + 2 * n, true)
  ascii(8, 'WAVEfmt ')
  d.setUint32(16, 16, true)
  d.setUint16(20, 1, true)
  d.setUint16(22, 1, true)
  d.setUint32(24, 16000, true)
  d.setUint32(28, 32000, true)
  d.setUint16(32, 2, true)
  d.setUint16(34, 16, true)
  ascii(36, 'data')
  d.setUint32(40, 2 * n, true)
  for (let i = 0; i < n; i++) {
    const a = Math.floor(i * ratio),
      b = Math.min(len, Math.max(a + 1, Math.floor((i + 1) * ratio)))
    let sum = 0
    for (let j = a; j < b; j++) sum += source[j]
    d.setInt16(44 + 2 * i, Math.round(Math.max(-1, Math.min(1, sum / (b - a))) * 32767), true)
  }
  return new Blob([bytes], { type: 'audio/wav' })
}
export async function startMic(): Promise<Mic> {
  if (!navigator.mediaDevices?.getUserMedia)
    throw new Error('Mac 브라우저에서 마이크 접근을 허용해 주세요.')
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true },
  })
  const context = new AudioContext()
  try {
    await context.resume()
    await context.audioWorklet.addModule('/pcm.js')
    const input = context.createMediaStreamSource(stream)
    const node = new AudioWorkletNode(context, 'speakday-capture')
    const muted = context.createGain()
    muted.gain.value = 0
    input.connect(node)
    node.connect(muted).connect(context.destination)
    let frames: Float32Array[] = [],
      running = false,
      closed = false,
      broken = false
    const track = stream.getAudioTracks()[0]
    track.onended = () => {
      broken = true
    }
    track.onmute = () => {
      if (running) broken = true
    }
    node.port.onmessage = (e: MessageEvent<Float32Array>) => {
      if (running) frames.push(e.data)
    }
    const check = () => {
      if (closed || broken || track.readyState !== 'live' || track.muted)
        throw new Error('마이크 연결이 끊어졌습니다. 다시 녹음해 주세요.')
    }
    return {
      begin() {
        check()
        frames = []
        running = true
      },
      async end() {
        running = false
        check()
        return wav(frames, context.sampleRate)
      },
      close() {
        if (!closed) {
          closed = true
          running = false
          stream.getTracks().forEach((t) => t.stop())
          input.disconnect()
          node.disconnect()
          void context.close()
        }
      },
    }
  } catch (e) {
    stream.getTracks().forEach((t) => t.stop())
    void context.close()
    throw e
  }
}
export type Item = {
  id: number
  book: string
  page: number
  row: number
  ko: string
  en: string
  phrase: string
}
export type Entry = Item & {
  seq: number
  number: number
  review: boolean
  answer: string
  audio?: string
  speech?: boolean
  missing: boolean
  done: boolean
  seconds?: number
  intent: string
}
export type Result = {
  number: number
  verdict: 'correct' | 'improve' | 'unrated' | 'blank'
  corrected: string
  expanded: string
  good: string
  reason: string
  grammar: string
  reminder: string
  used: boolean
  score: number | null
  speech_suggestion?: string
  speech_answer?: string
  speech_source?: string
  speech_reason?: string
  speech_hold?: boolean
}
export type MasteryItem = {
  id: number
  level: number
  previous: string[]
  errors: Record<string, number>
  correct: number
  independent: number
  tries: number
  practices: number
  last: string
  due: string
  streak: number
  source: string
  target: boolean
  seq?: number
}
export type Mistake = { name: string; count: number; legacy: number; tip: string }
export type MasteryReport = {
  aliases: Record<string, string>
  items: MasteryItem[]
  levels: string[]
  counts: number[]
  errors: Mistake[]
  day: string
  daily: { total: number; done: number }
}
export type PracticeStage = 'rewrite' | 'speak' | 'speak2' | 'apply'
export type PracticeRating = 'again' | 'hint' | 'success'
export type PracticeRecord = {
  answer: string
  audio?: string | null
  rating: PracticeRating
  day: string
  seconds?: number | null
  spoken?: boolean
  applied?: boolean
}
export type PracticeStep = {
  stage: PracticeStage
  number: number
  prompt: string
  record?: PracticeRecord
}
export type PracticeState = {
  seq: number
  revision: number
  reviewed: boolean
  steps: PracticeStep[]
  done: number
  total: number
  complete: boolean
  held: number[]
}
export type Session = {
  practice?: PracticeState
  training?: Pick<PracticeState, 'done' | 'total' | 'reviewed' | 'complete'>
  seq: number
  cycle: number
  round_no: number
  start_at: number
  completed?: string
  engine?: string
  entries: Entry[]
  results?: Result[]
  revision: number
  repeats?: any[]
}
export type Dashboard = {
  demo: boolean
  imported: { baseline: number; set_start: number; errors: number }
  confirmed: boolean
  baseline: number
  date: string
  target: string
  cycle: number
  offset: number
  number: number
  active: Session | null
  history: Session[]
  week: { day: string; count: number }[]
  plan: {
    left: number
    days: number
    today_goal: number
    remaining: number
    sets_left: number
    deadline: string
    deadlines: string[]
  }
  today_sets: number
  weak_count: number
  marked: number[]
  audio_count: number
}
export type Status = {
  local: { available: boolean; reason: string }
  codex: { available: boolean; reason: string }
  voice: boolean
  voice_model?: string
  voice_models?: string[]
}
export const engineName = (v?: string) =>
  ({ local: 'Mac AI', codex: 'Codex', import: 'ChatGPT', reference: '교재 대조' })[v || ''] || '첨삭 대기'
export const msg = (e: unknown) => (e instanceof Error ? e.message : String(e))
export function speak(text: string) {
  const u = new SpeechSynthesisUtterance(text)
  u.lang = 'en-US'
  u.rate = Number(localStorage.getItem('speed') || '.95')
  const us = window.speechSynthesis
    .getVoices()
    .filter((v) => v.localService && v.lang.replace('_', '-') === 'en-US')
  if (!us.length) throw new Error('Mac의 영어 읽기 음성을 확인한 후 다시 시도해 주세요.')
  u.voice = us.find((v) => v.name === 'Samantha') || us[0]
  speechSynthesis.cancel()
  speechSynthesis.speak(u)
}

export const cycleTasks = [
  ['영작', '첨삭 리뷰', '재작문', '말하기'],
  ['영작', '첨삭 리뷰', '말하기 1차', '말하기 2차'],
  ['말하기', '첨삭 리뷰', '오답 재작문', '다시 말하기'],
  ['15초 말하기', '첨삭 리뷰', '상황 응용'],
  ['무작위 10초 말하기', '첨삭 리뷰', '자유 응용'],
]
export function sequence(cycle: number) {
  return cycleTasks[Math.min(5, cycle) - 1]
}
