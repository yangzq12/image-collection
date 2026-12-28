// 进度来自已提交的字段差分。回到任一步只读当时的画面稿，未交付的内容不在这里预演。
import { icon, state, escape as e, media } from './ui.js'
import { productUrl } from './materials.js'

export function originalPhotos(ids) {
  if (!ids?.length) return ''
  return `<div class="input-photos">${ids.map((id, i) => `<button type="button" data-act="journey-original" data-key="${e(id)}" aria-label="查看第 ${i + 1} 张素材"><img src="${productUrl(id)}" alt="素材 ${i + 1}"></button>`).join('')}</div>`
}

const layers = {
  intake: '理解需求',
  concept: '核心画面',
  elements: '画面元素',
  expression: '表现方式',
  compose: '交付',
}
const pad = (n) => String(n).padStart(2, '0')
const selection = (story, role, i) =>
  story.steps[i]?.selection ?? (story.current?.role === role ? story.current.selection : story.assigned[role])
const currentIndex = (story, focus) => {
  const pos = story.plan.findIndex((node) => node.role === focus)
  return pos >= 0 ? pos : Math.max(0, story.steps.length - 1)
}
function snapshot(story, index) {
  const frame = { ...story.initial }
  const byRole = new Map()
  for (const step of story.steps.slice(0, index + 1)) {
    byRole.set(step.role, step)
    for (const change of step.changes) frame[change.field] = change.after
  }
  return { frame, byRole }
}
function steps(story, index) {
  return `<nav class="story-stops" aria-label="各岗位与所选 Agent">${story.plan
    .map(({ role, title }, i) => {
      const step = story.steps[i],
        choice = selection(story, role, i)
      const state = step?.status || (role === story.current?.role ? 'now' : 'pending')
      const agent = choice?.agent?.name || (choice ? '不启用' : '待分工')
      return `${layers[role] ? `<h3>${layers[role]}</h3>` : ''}<button type="button" data-act="journey-node" data-key="${e(role)}" data-status="${state}" aria-pressed="${i === index}" title="${e(title + ' · ' + agent)}"><span>${pad(i + 1)}</span><b>${e(title)}</b><small>${e(agent)}</small></button>`
    })
    .join('')}</nav>`
}

function controls(story, index, following, mode) {
  const { plan, steps } = story
  const next = (step, label, symbol) =>
    `<button type="button" class="subtle" data-act="journey-step" data-key="${e(step?.role)}" ${step ? '' : 'disabled'} aria-label="${label}">${icon(symbol, 16)}<span>${label}</span></button>`
  const opts =
    plan
      .map(({ role, title }, i) => {
        const head = layers[role]
        const state = steps[i]?.status === 'skip' ? '（不启用）' : i >= steps.length ? '（待交付）' : ''
        const group = head ? (i ? '</optgroup>' : '') + `<optgroup label="${e(head)}">` : ''
        return `${group}<option value="${e(role)}" ${i === index ? 'selected' : ''}>${pad(i + 1)} · ${e(title)}${state}</option>`
      })
      .join('') + '</optgroup>'
  return `<div class="story-controls">
     <div class="story-switch" role="group" aria-label="画面稿视图">
       <button type="button" data-act="journey-view" data-key="changes" aria-pressed="${mode === 'changes'}">本步变化</button>
       <button type="button" data-act="journey-view" data-key="frame" aria-pressed="${mode === 'frame'}">整张结构</button>
     </div>
     <div class="story-track"><button type="button" class="text-link" data-act="journey-step" data-key="intake">从头看</button>
      <input type="range" id="story-range" min="1" max="${plan.length}" value="${index + 1}" aria-label="回看画面步骤" aria-valuetext="第 ${index + 1} 步，${e(plan[index].title)}">
      <button class="text-link" type="button" data-act="journey-follow" aria-pressed="${following}">${steps.length === plan.length ? '看最终稿' : '跟随进度'}</button></div>
    <div class="story-pager">${next(plan[index - 1], '上一步', 'left')}<span>${pad(index + 1)} / ${plan.length}</span>
    <select aria-label="查看岗位步骤" id="story-picker">${opts}</select>
    ${next(plan[index + 1], '下一步', 'right')}</div>
  </div>`
}
function candidates(sel, job) {
  if (!sel?.options?.length) return ''
  const from = job.plan.find((p) => p.role === sel.by)?.title || '依据资料自动分配'
  return `<details class="agent-options">
    <summary>${e(from)} · ${sel.options.length} 种可用做法 ${icon('down', 14)}</summary>
    <ul>${sel.options.map((o) => `<li><b>${e(o.name)}${sel.agent?.id === o.id ? ' · 已选' : ''}</b><p>${e(o.when)}${o.avoid ? '　慎用情形　' + e(o.avoid) : ''}</p></li>`).join('')}</ul>
  </details>`
}
function evidence(job, role, step, fill) {
  if (!step) return ''
  if (role === 'intake')
    return `<div class="step-materials">${originalPhotos(job.materials.products)}${fill}</div>`
  if (role === 'sources' && job.network.sources.length)
    return `<div class="clue-grid">${job.network.sources.map((row) => `<button type="button" data-act="photo" data-key="${e(row.id)}">${media(row, { decorative: true })}<span><b>${e(row.title)}</b><small>${row.selected ? '指定案例' : '站内匹配'} · 仅供构思</small></span></button>`).join('')}</div>`
  if (['read', 'elements', 'expression'].includes(role)) {
    return `<div class="step-assign">${Object.entries(job.network.story.assigned)
      .filter(([, v]) => v.by === role)
      .map(
        ([id, v]) =>
          `<button data-act="journey-node" data-key="${e(id)}" type="button"><b>${e(job.network.story.plan.find((n) => n.role === id)?.title)} · ${e(v.agent?.name || '不启用')}</b><span>${e(v.why)}</span></button>`,
      )
      .join('')}</div>`
  }
  return step.methods
    .map((key) => {
      const method = state.named.get(key)
      return method
        ? `<button type="button" class="text-link step-method" data-act="method" data-key="${e(key)}">采用方法 · ${e(method.name)} ${icon('right', 14)}</button>`
        : ''
    })
    .join('')
}

function article(job, index, fill, mode) {
  const story = job.network.story
  const { role, title, question } = story.plan[index]
  const step = story.steps[index]
  const sel = selection(story, role, index)
  const { frame, byRole } = snapshot(story, index)
  const delta = step?.changes || []
  const updated = delta.map((c) => c.field)
  const previous = delta.find((c) => c.field === 'picture')?.before
  const live = story.current?.role === role
  const skipped = step?.status === 'skip'
  const hasRecord = step?.status === 'done' || job.network.calls.some((c) => c.task === role && c.attempts)
  const why = step?.why || ''
  const state = skipped ? '不启用' : !step ? (live ? '待交付' : '尚未执行') : sel.agent?.name
  const label = step
    ? updated.length
      ? updated.map((k) => story.fields[k]).join('、')
      : '画面内容不变'
    : story.steps.length
      ? '以下为最近一次交付'
      : '等待第一步交付'
  const isDesign = updated.includes(role)
  const produced = job.result?.ideas?.[0]?.['制图']?.sections?.filter((r) => r.origin?.step === index + 1) || []
  const part =
    produced.find((r) => r.origin.field === role) || produced.find((r) => r.key === 'picture') || produced[0]
  const factNames = ['facts', 'visible', 'unknown', 'use', 'audience', 'hard', 'copy', 'subject', 'topic']
  const trace = new Map()
  for (const { role, changes, status } of story.steps.slice(0, index + 1)) {
    for (const change of changes) trace.set(change.field, role)
    if (status === 'skip') trace.set(role, role)
  }
  const row = (field) => {
    const value = frame[field]
    const own = byRole.get(field),
      skip = own?.status === 'skip'
    const changed = updated.includes(field)
    const explain = skip ? own.why : !value ? '待确定' : ''
    const source = trace.get(field)
    const name = source
      ? `<button type="button" data-act="journey-field" data-key="${e(source)}" aria-label="查看${e(story.fields[field])}的决定过程">${e(story.fields[field])} ${icon('right', 12)}</button>`
      : e(story.fields[field])
    return `<div data-field="${e(field)}" class="story-field ${changed ? 'updated' : ''} ${value ? '' : 'empty'}">
        <dt>${name}${changed ? '<i>本步</i>' : ''}</dt><dd>${value ? e(value) : skip ? `<span>不启用 · ${e(explain)}</span>` : e(explain)}</dd>
      </div>`
  }
  return `<article class="step-state" id="role-detail" tabindex="-1" aria-label="${e(title)}的画面稿">
    <div class="step-role"><div class="step-identity"><span>${pad(index + 1)}</span><h3>${e(title)}</h3><b>${e(state)}</b></div>
      <div class="step-links">
       ${hasRecord ? `<button class="text-link" data-act="journey-log" data-key="${e(role)}" type="button">输入与输出 ${icon('right', 14)}</button>` : ''}
       <button class="text-link" data-act="journey-design" data-key="${e(role)}" type="button">${role === 'sources' ? '检索规则' : 'Agent 设计'} ${icon('right', 14)}</button></div>
    </div>
    <p class="job-question">${e(question)}</p>
    <div class="moment">
      <div class="moment-title"><b>${frame.picture ? '这一步的整体画面' : '当前画面稿'}</b>
      <span>${step && updated.length ? '本步更新　' : ''}${e(label)}</span></div>
      <p class="scene-now">${e(frame.picture || frame.message || frame.subject || frame.topic)}</p>
      ${previous ? `<details class="earlier"><summary>对照上一步画面 ${icon('down', 14)}</summary><p>${e(previous)}</p></details>` : ''}
    </div>
    <section class="agent-result" ${mode === 'frame' ? 'hidden' : ''}>
      ${isDesign ? `<div class="own-decision"><b>${e(title)}决定</b><p>${e(step.decision)}</p></div>` : ''}
      ${role === 'sources' && step ? `<p>${e(step.decision)}</p>` : ''}
      ${sel?.why ? `<p><b>${skipped ? '未启用原因' : role === 'sources' ? '检索方式' : '选择依据'}</b>${e(sel.why)}</p>` : ''}
      ${why && why !== sel?.why ? `<p><b>${role === 'intake' ? '资料建议' : '交付说明'}</b>${e(why)}</p>` : ''}
      ${!step ? `<p>${sel?.agent ? '已分配给「' + e(sel.agent.name) + '」，尚未交付。' : '这一步还没有交付。'}</p>` : ''}
      ${part ? `<button type="button" class="text-link jump-field" data-act="journey-input" data-section="${e(part.key)}">在提示词中看「${e(part.title.split('，')[0])}」 ${icon('right', 14)}</button>` : ''}
      ${evidence(job, role, step, fill)}
      ${candidates(sel, story)}
    </section>
    <div class="structure" ${mode === 'changes' ? 'hidden' : ''}>
      <h3>画面结构 <small>截至第 ${index + 1} 步</small></h3>
      <dl>${['message', 'truth'].map(row).join('')}</dl>
      <details class="story-brief" ${index <= 2 ? 'open' : ''}><summary>原始需求与资料 ${icon('down', 14)}</summary><dl>${factNames
        .filter((k) => frame[k])
        .map(row)
        .join('')}</dl></details>
      ${story.groups
        .slice(2)
        .map(
          (group) => `<section><h4>${e(group.title)}</h4>
          <dl>${group.fields.map((field) => (field === 'references' && !job.materials.products.length ? '' : row(field))).join('')}</dl></section>`,
        )
        .join('')}
    </div>
  </article>`
}

export function network(m, fill) {
  const job = m.job
  const story = job.network.story
  if (!story)
    return `<section class="process"><p>这次交付未保存逐步画面稿。</p><button class="text-link" data-act="journey-logs" type="button">查看当时的记录</button></section>`
  const index = currentIndex(story, m.focus)
  const mode = m.mode || (index === story.plan.length - 1 && job.state === 'done' ? 'frame' : 'changes')
  const skip = story.steps.filter((s) => s.status === 'skip').length
  return `<section class="process" aria-labelledby="process-title">
    <div class="process-head"><div><h2 id="process-title">画面是怎样形成的</h2>
      <p>${story.steps.length} / ${story.plan.length} 步已完成${skip ? '，其中 ' + skip + ' 步无需处理' : ''}。选择任一步，查看当时的整张画面稿。</p></div>
      <div><button type="button" class="subtle" data-act="journey-team">${icon('team', 16)}岗位总览</button><button type="button" class="subtle" data-act="journey-logs">${icon('clock', 16)}执行记录</button></div>
    </div>
    ${controls(story, index, !m.focus, mode)}
    <div class="story-work">${steps(story, index)}${article(job, index, fill, mode)}</div>
    ${job.state === 'done' ? `<button type="button" class="text-link story-back" data-act="journey-result">回到最终提示词 ${icon('right', 16)}</button>` : ''}
  </section>`
}
