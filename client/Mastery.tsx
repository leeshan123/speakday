import { useRef, useState } from 'react'
import { ArrowRight, ChevronDown, ChevronRight, Lightbulb, Search } from 'lucide-react'
import type { Item, MasteryItem, MasteryReport } from './lib'
import { Sound } from './widgets'
import './mastery.css'

type Props = { report: MasteryReport; items: Item[] }
const source: Record<string, string> = {
  grade: '세트 첨삭',
  rewrite: '재작문',
  speak: '말하기',
  speak2: '두 번째 말하기',
  apply: '응용 연습',
}
const targetKnown = (row: MasteryItem) => row.tries > 0 || row.source === 'apply'
const untried = (row: MasteryItem) => targetKnown(row) && !row.target
const colors = ['#c7d1cd', '#de8455', '#e4ba4d', '#72c9ae', '#129e79', '#145c4d']

function Sentence({ row, item, report }: { row: MasteryItem; item: Item; report: MasteryReport }) {
  const current = Object.entries(row.errors)
  const tips = report.errors.filter((e) => e.tip && (row.errors[e.name] || row.previous.includes(e.name)))
  const due = row.due && row.due <= report.day
  return (
    <details className="masteryItem" data-item={row.id}>
      <summary>
        <span className="masteryMarker">
          <i style={{ backgroundColor: colors[row.level] }} />
          {report.levels[row.level]}
        </span>
        <span className="masteryText">
          <small>
            {row.id}번 · {item.book}
          </small>
          {item.ko}
        </span>
        {due && <span className="masteryDue">복습 필요</span>}
        <ChevronDown size={17} aria-hidden />
      </summary>
      <div className="masteryDetails">
        <div className="split">
          <span className="english" lang="en">
            {item.en}
          </span>
          <Sound value={item.en} />
        </div>
        <div className="row wrap">
          <b lang="en">{item.phrase}</b>
          <span className="mini">
            {targetKnown(row)
              ? row.target
                ? '목표 표현 활용'
                : '목표 표현 미활용'
              : '표현 활용 여부 미확인'}
          </span>
        </div>
        <dl>
          <div>
            <dt>첨삭 정답</dt>
            <dd>
              {row.correct} / {row.tries}회
            </dd>
          </div>
          <div>
            <dt>복습 중 스스로 성공</dt>
            <dd>
              {row.independent} / {row.practices}회
            </dd>
          </div>
          <div>
            <dt>최근 학습</dt>
            <dd>{row.last || '기록 없음'}</dd>
          </div>
          <div>
            <dt>다음 복습일</dt>
            <dd>{row.due || '미정'}</dd>
          </div>
        </dl>
        {targetKnown(row) && !row.target && (
          <p>목표 표현을 쓰지 않아도 다른 표현으로 맞게 답했다면 정답에 포함돼요.</p>
        )}
        <p>
          <strong>새 학습에서 확인한 오류</strong>　
          {current.length ? current.map(([name, n]) => name + ' ' + n + '회').join(' · ') : '기록 없음'}
        </p>
        {row.previous.length > 0 && (
          <p>
            <strong>이전 학습 오답</strong>　{row.previous.join(' · ')}
          </p>
        )}
        {tips.map((t) => (
          <p className="masteryTip" key={t.name}>
            <Lightbulb size={16} aria-hidden />
            {t.tip}
          </p>
        ))}
        <div className="split wrap">
          <span className="muted">
            {row.last
              ? '최근 활동 · ' + (source[row.source] || '복습')
              : item.page + '쪽 ' + item.row + '행'}
          </span>
          {!!row.seq && row.seq > 0 && (
            <a className="link" href={'#study/' + row.seq}>
              최근 세트 보기 <ArrowRight size={15} aria-hidden />
            </a>
          )}
        </div>
      </div>
    </details>
  )
}

const empty = { search: '', level: '', issue: '', unused: false }
const pageSize = 12

export function Mastery({ report, items }: Props) {
  const [open, show] = useState(false)
  const [filters, set] = useState(empty)
  const [limit, expand] = useState(pageSize)
  const heading = useRef<HTMLHeadingElement>(null)
  const { search, level, issue, unused } = filters
  const catalog = new Map(items.map((item) => [item.id, item]))
  const query = search.trim().toLowerCase()
  const rows = open
    ? report.items.filter((r) => {
        const item = catalog.get(r.id)
        if (!item || (level && Number(level) !== r.level) || (unused && !untried(r))) return false
        if (issue.startsWith('old:') && !r.previous.includes(issue.slice(4))) return false
        if (issue.startsWith('new:') && !r.errors[issue.slice(4)]) return false
        if (!query) return true
        if (/^\d+$/.test(query)) return r.id === Number(query)
        return [item.book, item.en, item.ko, item.phrase].some((text) => text.toLowerCase().includes(query))
      })
    : []
  const change = (values: Partial<typeof empty>) => {
    set((v) => ({ ...v, ...values }))
    expand(pageSize)
  }
  const view = (values: Partial<typeof empty> = {}) => {
    change({ ...empty, ...values })
    show(true)
    requestAnimationFrame(() => heading.current?.focus())
  }
  const selected = report.errors.find((e) => e.name === issue.slice(4))
  const hasPrevious = report.errors.some((e) => e.legacy > 0)
  return (
    <div className="masteryGrid" data-testid="mastery">
      <section className="card">
        <div className="split wrap">
          <h2>문장별 숙련도</h2>
          <button aria-label="숙련도 전체 보기" className="link" onClick={() => view()}>
            전체 보기 <ChevronRight size={15} aria-hidden />
          </button>
        </div>
        <div className="masteryBar" aria-hidden>
          {report.counts.map(
            (n, i) => n > 0 && <span key={i} style={{ flexGrow: n, backgroundColor: colors[i] }} />,
          )}
        </div>
        <div className="masteryLevels">
          {report.levels.map((name, index) => (
            <button key={name} onClick={() => view({ level: String(index) })}>
              <span className="masteryMarker">
                <i style={{ backgroundColor: colors[index] }} />
                {name}
              </span>
              <b data-testid={'mastery-level-' + index}>{report.counts[index]}</b>
            </button>
          ))}
        </div>
        <p className="helper">
          ‘미확인’은 숙련도를 판단할 기록이 부족하다는 뜻이에요. 이미 공부한 문장도 여기에 표시될 수 있어요.
        </p>
      </section>
      <section className="card">
        <div className="split wrap">
          <h2>반복 실수</h2>
          <button className="link" onClick={() => view({ unused: true })}>
            목표 표현 미활용 {report.items.filter(untried).length}문장{' '}
            <ChevronRight size={15} aria-hidden />
          </button>
        </div>
        {report.errors.length ? (
          <>
            <div className="masteryErrorRow masteryHeading">
              <span>오류 유형</span>
              <span>새 학습</span>
              {hasPrevious && <span>이전 학습</span>}
            </div>
            {report.errors.slice(0, 3).map((e) => (
              <div className="masteryErrorRow" key={e.name}>
                <strong>{e.name}</strong>
                <button
                  aria-label={'새 학습 ' + e.name + ' ' + e.count + '회'}
                  disabled={!e.count}
                  onClick={() => view({ issue: 'new:' + e.name })}
                >
                  {e.count}회
                </button>
                {hasPrevious && (
                  <button
                    aria-label={'이전 학습 ' + e.name + ' ' + e.legacy + '문장'}
                    disabled={!e.legacy}
                    onClick={() => view({ issue: 'old:' + e.name })}
                  >
                    {e.legacy}문장
                  </button>
                )}
              </div>
            ))}
            <p className="helper">
              {hasPrevious
                ? '새 학습은 첨삭에서 확인한 횟수, 이전 학습은 해당 오류가 남은 문장 수예요.'
                : '첨삭에서 확인한 오류 횟수예요. 유형별 횟수를 누르면 해당 문장을 볼 수 있어요.'}
            </p>
          </>
        ) : (
          <p className="muted">
            첨삭에서 확인한 오류를 유형별로 모아요. 복습할 때 직접 내린 평가는 오류 횟수에 포함되지 않아요.
          </p>
        )}
      </section>
      {open && (
        <section className="card masteryAll">
          <div className="split wrap">
            <h2 ref={heading} tabIndex={-1}>
              문장별 학습 기록
            </h2>
            <button className="link" onClick={() => show(false)}>
              접기
            </button>
          </div>
          <div className="masteryFilters">
            <div>
              <Search size={16} aria-hidden />
              <input
                type="search"
                aria-label="숙련도 문장 검색"
                placeholder="문장 번호, 한글, 영어, 표현"
                value={search}
                onChange={(e) => change({ search: e.target.value })}
              />
            </div>
            <select
              aria-label="숙련도 단계"
              value={level}
              onChange={(e) => change({ level: e.target.value })}
            >
              <option value="">모든 숙련도</option>
              {report.levels.map((name, n) => (
                <option key={name} value={n}>
                  {name}
                </option>
              ))}
            </select>
            <select
              aria-label="오류 유형"
              value={issue}
              onChange={(e) => change({ issue: e.target.value })}
            >
              <option value="">모든 오류 유형</option>
              <optgroup label="새 학습">
                {report.errors
                  .filter((e) => e.count)
                  .map((e) => (
                    <option key={e.name} value={'new:' + e.name}>
                      {e.name} · {e.count}회
                    </option>
                  ))}
              </optgroup>
              {hasPrevious && (
                <optgroup label="이전 학습">
                  {report.errors
                    .filter((e) => e.legacy)
                    .map((e) => (
                      <option key={e.name} value={'old:' + e.name}>
                        {e.name} · {e.legacy}문장
                      </option>
                    ))}
                </optgroup>
              )}
            </select>
          </div>
          <div className="split wrap masteryCount">
            <label>
              <input
                type="checkbox"
                checked={unused}
                onChange={(e) => change({ unused: e.target.checked })}
              />
              목표 표현 미활용
            </label>
            <div className="row">
              <span role="status">{rows.length}문장</span>
              <button className="link" onClick={() => change(empty)}>
                필터 초기화
              </button>
            </div>
          </div>
          {selected?.tip && (
            <p className="masteryTip">
              <Lightbulb size={16} aria-hidden />
              {selected.tip}
            </p>
          )}
          {!rows.length && <p className="muted">조건에 맞는 문장이 없어요. 검색어나 필터를 바꿔 보세요.</p>}
          {rows.slice(0, limit).map((row) => (
            <Sentence key={row.id} row={row} item={catalog.get(row.id)!} report={report} />
          ))}
          {rows.length > limit && (
            <button className="secondary full" onClick={() => expand(limit + pageSize)}>
              문장 더 보기 · {limit} / {rows.length}
            </button>
          )}
        </section>
      )}
    </div>
  )
}
