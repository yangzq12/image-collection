// 用户的创作过程。真实数据、只读示例与历史稿共用同一张分工图。
import {
  $,
  $$,
  main,
  panel,
  panelClose,
  state,
  show,
  close,
  escape as e,
  api,
  icon,
  toast,
  cut,
  options,
} from './ui.js'
import { active, sameBrief, confirmCreation, requestRun } from './writing.js'
import { entry, nameOf, readDraft, displayTopic } from './drafts.js'
import { here, remember, renamePage } from './navigation.js'
import { originalPhotos, network } from './network.js'
import { inspectPhoto, focusIntroduction } from './materials.js'
import { enlarge, findArt, paintForm, phases, pictureFrame, productionNotes } from './artwork.js'
import { useExample } from './create.js'
import { examplesFor } from './examples.js'
import { promptCard, previewInput, inputAction, adjustments } from './handoff.js'
import { previewProposal, typesetCopy } from './proposal.js'

let current
const code = /^[a-f0-9]{32}$/
function editable(m) {
  if (m.demo || m.record.archived) return false
  if (m.job) return sameBrief(m.record, m.job)
  const original = m.art?.manual
  if (!original) return !m.art || m.art.revision === m.record.revision
  return ['topic', 'picture', 'line', 'design', 'confirm', 'ratio', 'products'].every(
    (key) => JSON.stringify(original[key]) === JSON.stringify(m.record[key]),
  )
}
const selectedIdea = (m) => m.job?.result?.ideas.find((i) => i['编号'].endsWith('-' + m.selected))
const withImage = (m) => m.record.art.find((a) => active(a) && a.source === (m.job?.token || ''))
function otherTask(m) {
  const job = m.record.runs?.find((r) => active(r) && r.token !== m.job?.token)
  if (job) return { run: job.token, message: '另一条创作记录正在生成思路' }
  const art = m.record.art.find((a) => active(a) && a.source !== (m.job?.token || ''))
  if (art)
    return {
      run: art.source || 'manual',
      message: art.source ? '另一条创作记录正在生图' : '手稿正在生图',
    }
}
const waiting = (m) => active(m.job) || !!withImage(m) || !!otherTask(m)
const manual = (m) => m.record.art.filter((a) => !a.source)
const fmt = (t) =>
  new Date(t * 1000).toLocaleString('zh-CN', {
    month: 'numeric',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  })

function supplementButton(m) {
  if (!m.job?.network.intake?.unknown?.length) return ''
  if (!m.demo && (!editable(m) || waiting(m) || readDraft(m.record.id))) return ''
  return `<button type="button" class="text-link" data-act="journey-supplement">${m.demo ? '用示例试填' : '补充资料'} ${icon('right', 14)}</button>`
}
function header(m) {
  const { job: j, record: p, demo } = m
  const samples = demo ? examplesFor(state.info) : []
  const run = j?.token || 'manual'
  const views = (p.runs || []).map((r, i) => [
    r.token,
    `第 ${p.runs.length - i} 次 · ${r.adjustment != null ? cut(r.adjustment || '换个思路', 16) : fmt(r.created)}`,
  ])
  if (manual(m).length || (!j && p.picture)) views.unshift(['manual', m.draft ? '手稿输入' : '手稿成图'])
  const materials = j?.materials || m.art?.manual || p
  const missing = j?.network.intake?.unknown?.length
  return `<div class="journey-toolbar">
    <a class="subtle" href="${demo ? '#create' : '#plans'}">${icon('back', 16)}${demo ? '开始创作' : '我的方案'}</a>
    ${!j && m.art ? '<button type="button" class="text-link" data-act="journey-logs">本次记录</button>' : ''}
    ${views.length > 1 ? `<select aria-label="切换历史任务" id="run-history">${options(views, run)}</select>` : ''}
    <div class="journey-tools">
    ${
      samples.length > 1
        ? `<select id="example-picker" aria-label="切换创作示例">${options(
            samples.map((r) => [r.hash, r.name]),
            samples.find((r) => r.key === demo).hash,
          )}</select>`
        : ''
    }
    ${
      demo
        ? `<button class="btn accent" type="button" data-act="journey-use">试用这份需求 ${icon('next', 16)}</button>`
        : `<a class="btn plain" href="#plan/${p.id}">${icon('edit', 16)}${p.archived ? '查看原稿' : '编辑方案'}</a>`
    }
    </div>
  </div>
  <header class="journey-title">
    <div>${demo ? '<span class="demo-badge">真实示例 · 只读</span>' : ''}
    <h1>${e(cut(displayTopic(j?.topic, j?.network.intake?.subject) || m.art?.manual?.topic || nameOf(p), 95))}</h1></div>
    <div class="brief-strip">${originalPhotos(materials.products)}
      ${[
        j ? j.ratio : materials.ratio,
        materials.intro ? '已附介绍' : '',
        materials.products?.length ? materials.products.length + ' 张素材' : '',
      ]
        .filter(Boolean)
        .map((v) => `<span>${e(v)}</span>`)
        .join('')}
      ${j ? `<button type="button" class="text-link" data-act="journey-brief">查看需求${missing ? ' · ' + missing + ' 项待确认' : ''}</button>` : ''}
      ${j?.state === 'done' ? `<button type="button" class="text-link jump-process" data-act="journey-process">看画面演变 ${icon('down', 15)}</button>` : ''}
    </div>
  </header>
  ${materials.iteration?.adjustment ? `<div class="round-note"><b>本轮偏好</b>${e(cut(materials.iteration.adjustment, 95))}</div>` : ''}`
}

function progress(m) {
  const job = m.job,
    art = withImage(m)
  const recording = active(job)
  const running = recording ? job : art
  if (!running) {
    const elsewhere = otherTask(m)
    return elsewhere
      ? `<div class="work-progress"><span class="pulse">${icon('spark', 23)}</span>
        <div class="live-brief"><b>${elsewhere.message}</b><p>当前查看的是历史记录。</p></div>
        <a class="text-link" href="#journey/${m.record.id}/${elsewhere.run}">看进度 ${icon('right', 16)}</a></div>`
      : ''
  }
  const current = job?.network.story?.current
  const question = job?.network.story?.plan.find((p) => p.role === current?.role)?.question
  const title = recording
    ? job.stage + ' · ' + (current?.selection?.agent?.name || '生成提示词')
    : phases[art.phase]
  const note = recording
    ? question || '正在准备画面稿。'
    : '成图会保存在本方案中。停止仅结束本站等待，97API 已接收的请求仍可能计费。'
  const stopping = running.state === 'stopping'
  const previous = !recording && m.art?.token !== art.token
  return `<div class="work-progress"><span class="pulse">${icon('spark', 23)}</span><div class="live-brief">
    <b>${stopping ? '正在停止' : running.state === 'queued' ? '排队中' : e(title)}</b>
    <p>${stopping ? '已完成的内容会保留。' : e(note)}</p>
    </div><div class="progress-controls">
      ${previous ? `<button type="button" class="text-link" data-act="journey-image" data-key="${e(art.token)}">看新一版</button>` : ''}
      ${!m.demo && !previous ? `<button class="subtle" type="button" data-act="journey-stop" ${stopping ? 'disabled' : ''}>停止${recording ? '创作' : '生图'}</button>` : ''}
    </div></div>`
}

function alerts(m) {
  const j = m.job
  if (m.demo) return ''
  const old = !editable(m)
  const stopped = ['failed', 'stopped'].includes(j?.state)
  const label = m.record.archived
    ? '方案已归档，恢复后可以继续。'
    : old
      ? j
        ? '需求、介绍、素材或设计条件已变化。这次的记录仅供查看和复制。'
        : '手稿或素材已变化。这里保留生图时的内容，请在编辑方案中用当前画面生图。'
      : readDraft(m.record.id)
        ? '这份方案还有未保存的修改。继续前请先保存或放弃草稿。'
        : ''
  const warn = label ? `<div class="warning">${e(label)}</div>` : ''
  if (!j || (!j.error && !stopped)) return warn
  return (
    warn +
    `<div class="paused" role="status"><div><b>${stopped ? '创作已暂停' : '交稿提醒'}</b>
    <p>${e(j.error || '已保留完成的步骤，稍后可以继续。')}</p></div>
    ${stopped && !old ? `<button type="button" class="btn plain" data-act="journey-retry">继续生成</button>` : ''}</div>`
  )
}
function outcome(m) {
  const { job: j, record: p, art } = m
  const idea = selectedIdea(m)
  if (j && !idea) return j.state === 'done' ? '<div class="warning">这次记录没有可用的提示词。</div>' : ''
  const hand = art?.manual || p
  const headline = idea ? idea['创意']['主要的一句字'] : hand.line
  const scene = idea ? idea['创意']['画面'] : hand.picture
  const adopted = !!(j && j.result.ratings[idea['编号']])
  const can = editable(m) && !readDraft(p.id) && !waiting(m)
  const primary = art?.ready
    ? '在这张图上修改'
    : art?.parent
      ? '重试修改'
      : art
        ? '重新生图'
        : '使用这份输入生图'
  const frame = pictureFrame(m)
  const notes = idea ? j.result.preflight?.drafts?.[j.result.ideas.indexOf(idea)]?.notes || [] : []
  const legacy = j?.result.ideas.length > 1
  const labels = legacy
    ? j.result.ideas.map((i) => [
        i['编号'].split('-').at(-1),
        '历史稿 · ' + cut(i['创意']['主要的一句字'] || i['创意']['画面'], 22),
      ])
    : []
  return `<div class="result-sheet ${frame ? 'illustrated' : ''}">
    ${frame}
    <article class="proposal">
      ${legacy ? `<select id="old-idea" aria-label="切换旧版稿件">${options(labels, String(m.selected))}</select>` : ''}
      <div class="proposal-body">
        <small class="stage-kicker">${j ? '第一阶段 · 提示词已完成' : '手稿'}</small>
        <h2>${typesetCopy(cut(headline || j?.network.intake?.subject || '主画面', 110))}</h2>
        <p class="main-idea">${e(scene)}</p>
      </div>
      ${promptCard(m)}
      ${notes.length ? `<details class="make-steps"><summary>资料提醒 ${icon('down', 16)}</summary>${productionNotes(notes)}</details>` : ''}
      <div class="make-actions">
        ${
          j && can
            ? `<button type="button" class="subtle" data-act="journey-again">${icon('edit', 15)}调整思路</button>
           <button type="button" class="subtle" data-act="journey-adopt" data-key="${adopted ? 0 : m.selected}">${icon(adopted ? 'back' : 'check', 15)}${adopted ? '撤销采用' : '采用并编辑'}</button>`
            : ''
        }
        <button type="button" class="subtle" data-act="journey-export">${icon('download', 15)}导出提案</button>
        ${can && j && art ? `<button type="button" class="subtle" data-act="journey-base-paint">按提示词新生一张</button>` : ''}
        ${m.demo ? `<a class="optional-demo" href="#roles/paint">第二阶段 · 查看 97API 生图设置 ${icon('right', 14)}</a>` : can ? `<button class="text-link optional-paint" data-act="journey-paint" type="button"><span>第二阶段 · 可选</span>${primary} ${icon('right', 14)}</button>` : ''}
      </div>
    </article>
  </div>`
}

function footprint(m) {
  return JSON.stringify([
    m.job?.state,
    m.job?.stage,
    m.job?.network.calls.map((v) => [v.state, v.attempts]),
    m.record.revision,
    m.record.runs?.map((r) => [r.token, r.state]),
    m.record.art.map((a) => [a.token, a.phase, a.ready, a.state, a.error]),
  ])
}
function present(m) {
  if (m !== current) return
  const j = m.job
  if (!j) m.selected = 0
  else if (j.result?.ideas.length && !selectedIdea(m))
    m.selected = Number(j.result.ideas[0]['编号'].split('-').at(-1))
  if (m.draft) m.art = null
  else findArt(m)
  document.title =
    cut(displayTopic(j?.topic, j?.network.intake?.subject) || m.art?.manual?.topic || nameOf(m.record), 35) +
    ' · 图片知识库'
  const holding = document.activeElement?.closest('[data-act]')
  const focused = holding && main.contains(holding) ? [holding.dataset.act, holding.dataset.key] : null
  const expanded = new Set($$('details[open]', main).map((el) => el.className))
  const result = outcome(m)
  const networkBlock = j ? network(m, supplementButton(m)) : ''
  const announcement = active(j)
    ? j.stage || '创作中'
    : withImage(m)
      ? phases[withImage(m).phase]
      : j?.state === 'done'
        ? '提示词已完成'
        : ''
  if (!$('#journey'))
    main.innerHTML =
      '<div class="journey-panel" id="journey"></div><div class="sr-only" id="live-step" role="status"></div>'
  const title = $('#live-step')
  if (title.textContent !== announcement) title.textContent = announcement
  $('#journey').innerHTML = `${header(m)}${progress(m)}${alerts(m)}
    ${result}${networkBlock}
    ${j && active(j) ? '<p class="privacy-tip">离开页面后创作会继续。回到「我的方案」即可查看最新进度。</p>' : ''}
    <div id="network-warning" hidden role="status"></div>`
  for (const node of $$('details', main)) if (expanded.has(node.className)) node.open = true
  previewInput(m)
  const picker = $('#example-picker')
  if (picker)
    picker.onchange = () => {
      location.hash = picker.value
    }
  const history = $('#run-history')
  if (history)
    history.onchange = () => {
      location.hash = 'journey/' + m.record.id + '/' + history.value
    }
  if (focused)
    $$('[data-act]', main)
      .find((el) => el.dataset.act === focused[0] && el.dataset.key === focused[1])
      ?.focus({ preventScroll: true })
  const old = $('#old-idea')
  if (old)
    old.onchange = () => {
      m.selected = Number(old.value)
      m.image = ''
      saveLocation(m)
      present(m)
    }
  bindStory(m)
}
function poll(m, delay = 1700) {
  clearTimeout(m.timer)
  if (m !== current || m.demo || !waiting(m)) return
  m.timer = setTimeout(async () => {
    if (m !== current) return
    const before = footprint(m)
    try {
      const j = m.job
      const job = active(j) ? await api('job', { id: m.record.id, token: j.token, action: 'status' }) : j
      if (m !== current) return
      let record = m.record
      if ((active(j) && !active(job)) || withImage(m) || otherTask(m)) {
        record = await api('plan/' + m.record.id)
      }
      if (m !== current) return
      // 如果用户在请求进行时主动停止，不得用旧的轮询响应覆盖操作结果。
      if (before !== footprint(m)) {
        poll(m)
        return
      }
      m.job = job
      m.record = record
      $('#network-warning').hidden = true
      if (before !== footprint(m)) present(m)
      poll(m, document.hidden ? 6500 : 1650)
    } catch {
      if (current !== m) return
      const warn = $('#network-warning')
      warn.hidden = false
      warn.textContent = '进度暂时无法更新，正在重连。已提交的任务不会重复发送。'
      poll(m, 5000)
    }
  }, delay)
}
export function leave() {
  clearTimeout(current?.timer)
  current = null
}
// 从“继续创作”进入时优先看进行中的任务，其次回到最近一次请求。
// 显式选择历史批次时保留该批次。旧资料缺少任务标记，才按时间推断。
function recentRun(record) {
  const live = record.runs.find(active)
  if (live) return live.token
  const painting = record.art.find(active)
  if (painting) return painting.source || 'manual'
  const last = record.latestTask
  if (last && !last.painting) return last.token
  const art = record.art.find((a) => a.token === last?.token)
  if (art) return art.source || 'manual'
  const image = record.art[0]
  const run = record.runs[0]
  return image && (!run || image.created >= run.created) ? image.source || 'manual' : run?.token
}
function lastArt(m) {
  const task = m.record.latestTask
  if (m.demo || !task?.painting) return
  return m.record.art.find((a) => a.token === task.token && a.source === (m.job?.token || ''))
}
export async function open(view, id, token, direction) {
  const sample = view === 'example'
  const m = (current = { demo: '', focus: '', selected: 1 })
  if (sample) {
    const samples = examplesFor(state.info)
    const item = id ? samples.find((r) => r.key === id) : samples[0]
    if (!item) throw new Error('这台服务器未安装该示例图包。')
    m.demo = item.key
    const data = await api('example/' + m.demo + '.json')
    m.record = data.record
    m.job = data.job
  } else {
    if (!code.test(id || '') || (token && token !== 'manual' && !code.test(token)))
      throw new Error('方案链接不完整。')
    m.record = await api('plan/' + id)
    if (current !== m) return
    const run = token || recentRun(m.record)
    if (run && run !== 'manual') {
      const row = m.record.runs.find((r) => r.token === run)
      if (!row) throw new Error('没有找到本次创作记录。')
      m.job = await api('job', { id, token: run, action: 'status' })
      // 方案和过程是两次读取。若恰好在两次请求之间交稿，同时刷新保存记录。
      if (m === current && row.state !== m.job.state && !active(m.job)) m.record = await api('plan/' + id)
    } else if (!m.record.picture && !manual(m).length) {
      if (current === m) location.replace('#plan/' + id)
      return
    }
  }
  if (m !== current) return
  const saved = here().browse
  const requested = !sample && m.job && /^[123]$/.test(direction) ? Number(direction) : 0
  if (saved?.selected || requested) {
    m.selected = saved?.selected || requested
  } else if (m.job) {
    const last = withImage(m) || lastArt(m) || m.record.art.find((a) => a.source === m.job.token)
    const adopted = m.record.adoption
    if (last || adopted?.token === m.job.token) {
      m.selected = last?.number || adopted.number
    }
  }
  m.draft = !m.job && !!m.record.picture && !!saved?.draft
  m.mode = ['frame', 'changes'].includes(saved?.mode) ? saved.mode : ''
  m.focus = saved?.node || ''
  // 仅预装的公开示例接受步骤直达。历史记录里的滚动位置和选择优先。
  const linked = sample && !saved && m.job.network.story?.plan.some((r) => r.role === token)
  if (linked) {
    m.focus = token
    m.mode = ['frame', 'changes'].includes(direction) ? direction : ''
  }
  m.image = saved?.image || (saved?.selected ? undefined : (withImage(m) || lastArt(m))?.token)
  present(m)
  poll(m)
  if (linked) {
    saveLocation(m)
    $('#role-detail')?.focus({ preventScroll: true })
    return $('.story-controls')
  }
}
function saveLocation(m) {
  // 复制地址就能回到示例的当前一步。仅替换当前历史条目，拖动时不增加后退次数。
  if (m.demo && !here().trail.length) {
    const landing = examplesFor(state.info)
      .find((item) => item.key === m.demo)
      .hash.slice(1)
    const role = m.focus || (m.mode && m.job.network.story?.steps.at(-1)?.role)
    const mode = m.mode ? '/' + m.mode : ''
    const link = role ? `example/${m.demo}/${role}${mode}` : landing
    if (link !== here().base) renamePage(link)
  }
  remember({
    ...here().browse,
    draft: m.draft,
    mode: m.mode,
    selected: m.selected,
    node: m.focus,
    image: m.image,
  })
}
function lookAt(selector) {
  const target = $(selector)
  if (!target) return
  target.scrollIntoView({
    block: 'start',
    behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth',
  })
}
function alignStops() {
  const next = $('.story-stops [aria-pressed=true]')
  if (!next || !next.offsetHeight) return
  const box = next.parentElement
  const edge = next.getBoundingClientRect().top - box.getBoundingClientRect().top
  if (edge < 0 || edge + next.offsetHeight > box.clientHeight) box.scrollTop += edge - box.clientHeight / 2
}
function bindStory(m) {
  const picker = $('#story-picker')
  if (!picker) return
  alignStops()
  picker.onchange = () => changeStep(m, picker.value, '#story-picker')
  const range = $('#story-range')
  range.oninput = () => {
    const index = Number(range.value) - 1
    m.focus = m.job.network.story.plan[index].role
    const temp = document.createElement('div')
    temp.innerHTML = network(m, supplementButton(m))
    $('#role-detail').replaceWith($('#role-detail', temp))
    $('.story-stops').replaceWith($('.story-stops', temp))
    $('.story-switch').replaceWith($('.story-switch', temp))
    alignStops()
    $('.story-pager').replaceWith($('.story-pager', temp))
    range.setAttribute('aria-valuetext', $('#story-range', temp).getAttribute('aria-valuetext'))
    $('[data-act=journey-follow]').setAttribute('aria-pressed', 'false')
    $('#story-picker').onchange = () => changeStep(m, $('#story-picker').value, '#story-picker')
  }
  range.onchange = () => saveLocation(m)
}
function changeStep(m, key, focus) {
  m.focus = key
  const section = $('.process')
  if (!section) return
  const top = section.getBoundingClientRect().top
  section.outerHTML = network(m, supplementButton(m))
  bindStory(m)
  saveLocation(m)
  const node = $(focus) || $('#role-detail')
  node.focus({ preventScroll: true })
  if (top < -140 || top > innerHeight - 345) lookAt('.story-controls')
}
function showBrief(m) {
  const j = m.job,
    fill = supplementButton(m),
    fields = j.materials,
    focus = j.focus.map((k) => state.named.get(k)?.name).filter(Boolean)
  show(`<div class="dialog-bar"><h2 id="panel-name">这次的需求</h2>${panelClose}</div>
    <div class="form-pad brief-summary"><p>${e(j.topic)}</p>${originalPhotos(fields.products)}
    ${fields.intro ? `<p>${e(fields.intro)}</p>` : ''}
    ${
      j.network.intake?.unknown?.length
        ? `<div class="pending-facts"><b>待确认</b>
      <ul>${j.network.intake.unknown.map((q) => `<li>${e(q)}</li>`).join('')}</ul>${fill}</div>`
        : ''
    }
    ${
      fields.iteration
        ? `<div><strong>本轮画面偏好</strong>
    <p>${e(fields.iteration.adjustment || '尝试不同的画面')}</p>
    <button type="button" data-act="journey-origin" class="text-link">查看上次画面 ${icon('right', 15)}</button></div>`
        : ''
    }
    <p class="muted">${[j.ratio || '自动画幅', focus.join('、')].filter(Boolean).map(e).join(' · ')}</p>
    ${
      m.demo
        ? '<small>示例中的品牌、产品或活动均为演示素材。</small>'
        : fill
          ? ''
          : `<a href="#plan/${m.record.id}" class="text-link">${m.record.archived ? '查看原稿' : '编辑当前方案'} ${icon('right', 16)}</a>`
    }</div>`)
}
async function adopt(m, number) {
  if (readDraft(m.record.id)) throw new Error('请先保存或放弃此方案的本机草稿')
  const job = m.job
  const res = await api('adopt', { ...entry(m.record), token: job.token, number })
  if (m !== current) return
  if (panel.open) close()
  if (number) {
    toast('已采用，画面与文案已填入方案')
    location.hash = 'plan/' + m.record.id
  } else {
    m.record = res.project
    job.result.ratings = res.choice.ratings
    present(m)
    toast('已撤销采用，保留编辑内容')
  }
}
export async function action(btn, navigate) {
  const m = current
  if (!m) return
  const { act, key } = btn.dataset
  const { record: p, job: j, art } = m
  if (['journey-team', 'journey-logs', 'journey-log', 'journey-design'].includes(act)) {
    const { openTeam } = await import('./roles.js')
    if (m !== current || !btn.isConnected) return
    return openTeam(
      m,
      { 'journey-team': 'all', 'journey-logs': 'logs', 'journey-log': 'run', 'journey-design': 'design' }[act],
      key,
      Number(btn.dataset.route) || m.selected,
      btn.dataset.art || m.art?.token,
    )
  }
  if (act === 'journey-original') return inspectPhoto(key)
  if (act === 'journey-brief') return showBrief(m)
  if (act === 'journey-supplement' && supplementButton(m)) {
    const questions = j.network.intake.unknown
    if (panel.open) close()
    if (m.demo)
      return useExample(
        m.job,
        () => current === m,
        async () => {
          await navigate('create')
          focusIntroduction($('#start-form'), questions)
        },
      )
    await navigate('plan/' + p.id)
    const studio = await import('./studio.js')
    studio.supplement(p.id, j.token, questions)
    return
  }
  if (act === 'journey-process') return lookAt('.process')
  if (act === 'journey-result') return lookAt('.result-sheet')
  if (act === 'journey-use' && m.demo) return useExample(m.job, () => current === m)
  if (act === 'journey-enlarge' || act === 'journey-compare') return enlarge(m, act === 'journey-compare')
  if (act === 'journey-export') return previewProposal(m, selectedIdea(m))
  if (['journey-copy', 'journey-zip', 'journey-input', 'journey-configure', 'journey-reset'].includes(act))
    return inputAction(m, btn)
  if (act === 'journey-view') {
    m.mode = key
    return changeStep(m, m.focus, '.story-switch [aria-pressed=true]')
  }
  if (act === 'journey-field') {
    m.mode = 'changes'
    changeStep(m, key, '#role-detail')
    return lookAt('.story-controls')
  }
  if (act === 'journey-source') {
    m.mode = 'changes'
    close()
    changeStep(m, key, '#role-detail')
    return lookAt('.story-controls')
  }
  if (act === 'journey-node') return changeStep(m, key, '.story-stops [aria-pressed=true]')
  if (act === 'journey-step' || act === 'journey-follow') {
    if (act === 'journey-follow') m.mode = ''
    return changeStep(m, key || '', '#role-detail')
  }
  if (act === 'journey-image') {
    m.image = key
    saveLocation(m)
    present(m)
    return
  }
  if (m.demo) return
  if (act === 'journey-origin') {
    const { source, number } = j.materials.iteration
    close()
    return navigate('journey/' + p.id + '/' + source, { selected: number })
  }
  if (act === 'journey-stop') {
    if (active(j)) m.job = await api('job', { id: p.id, token: j.token, action: 'stop' })
    else {
      const image = withImage(m)
      if (image) Object.assign(image, await api('painting', { id: p.id, token: image.token, action: 'stop' }))
    }
    if (m !== current) return
    present(m)
    poll(m, 500)
    return
  }
  if (act === 'journey-retry') return confirmCreation(p, j)
  if (!editable(m)) return
  if (act === 'journey-again') {
    if (waiting(m) || j.state !== 'done') return
    if (readDraft(p.id)) throw new Error('请先保存或放弃此方案的本机草稿')
    return confirmCreation(p, null, { job: j, number: m.selected, picture: selectedIdea(m)['创意']['画面'] })
  }
  if (act === 'journey-paint' || act === 'journey-base-paint') {
    if (waiting(m) || readDraft(p.id)) return
    const fresh = !art || act === 'journey-base-paint'
    const config = fresh ? adjustments(m) : {}
    return paintForm(p, {
      job: j,
      selected: m.selected,
      parent: fresh ? undefined : art?.ready ? art : p.art.find((a) => a.token === art?.parent && a.ready),
      retry: !fresh && art && !art.ready && art.digest ? art : undefined,
      guides: config.guides,
      note: fresh ? config.note || '' : !art.ready ? art.note : '',
      done: (item) => {
        if (m !== current) return
        m.record.art = [item, ...m.record.art.filter((v) => v.token !== item.token)]
        m.draft = false
        m.image = item.token
        m.focus = ''
        saveLocation(m)
        present(m)
        poll(m, 700)
        lookAt('.work-progress')
      },
    })
  }
  if (act === 'journey-adopt') {
    if (Number(key) && [p.picture, p.line, p.design, p.confirm].some(Boolean)) {
      show(`<div class="dialog-bar"><h2 id="panel-name">采用这一稿？</h2>${panelClose}</div>
        <div class="form-pad"><p>将替换已保存的画面、文案、设计与核对项。现有的图片与创作记录会保留。</p>
          <div class="dialog-foot"><button type="button" class="btn plain" data-act="close">返回</button>
          <button type="button" class="btn accent" data-act="journey-confirm" data-key="${key}">确认采用</button></div></div>`)
      return
    }
    return adopt(m, Number(key))
  }
  if (act === 'journey-confirm') return adopt(m, Number(key))
}
export async function submit(form) {
  const m = current
  if (form.id !== 'generate-form' || !m?.job || m.demo || !editable(m)) return
  if (readDraft(m.record.id)) throw new Error('请先保存或放弃此方案的本机草稿')
  if (form.dataset.source) {
    if (form.dataset.source !== m.job.token || waiting(m) || m.job.state !== 'done') return
    const job = await requestRun(form, m.record)
    if (m !== current || !form.isConnected || !panel.open) return
    close()
    location.hash = 'journey/' + m.record.id + '/' + job.token
    return
  }
  if (form.elements.token.value !== m.job.token) return
  m.job = await api('job', { ...entry(m.record), token: m.job.token, action: 'retry', confirmed: true })
  if (m !== current) return
  close()
  m.focus = ''
  present(m)
  poll(m, 500)
}
