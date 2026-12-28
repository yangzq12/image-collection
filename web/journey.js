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
  unique,
} from './ui.js'
import { active, sameBrief, rememberChoice, confirmCreation, requestRun } from './writing.js'
import { entry, nameOf, readDraft, displayTopic } from './drafts.js'
import { here, remember } from './navigation.js'
import { originalPhotos, position, network, connect, disconnect } from './network.js'
import { inspectPhoto, focusIntroduction } from './materials.js'
import { enlarge, findArt, paintForm, phases, pictureFrame, proofCard, productionNotes } from './artwork.js'
import { useExample } from './create.js'
import { examplesFor } from './examples.js'
import { promptCard, previewInput, inputAction } from './handoff.js'
import { previewProposal, typesetCopy, productionSlots } from './proposal.js'

let current
const code = /^[a-f0-9]{32}$/
const descriptions = {
  资料: ['整理资料', '分开记录介绍中的事实、照片里的外观和需要确认的信息。'],
  审题: ['理解需求', '从图库查找线索，判断这次要讲清什么，选择合适的岗位。'],
  创意: ['提出画面', '每个入选岗位各自提出一条画面思路。'],
  信息: ['梳理信息', '判断读者先查什么，再把要点排成可执行的画面。'],
  盲读: ['独立盲读', '只给读者看画面和文案，检验他们能读出什么。'],
  核对: ['核对表达', '对照你的需求和读者反馈，排查误读和缺乏依据的说法。'],
  修改: ['修正误读', '保留主意，只修改影响理解的细节，随后重新盲读。'],
  元素: ['设计画面元素', '确定主体、道具和文字的细节。'],
  表现: ['确定视觉表现', '落实版式、镜头、光线等制作决定。'],
  统稿: ['整理生图输入', '把每一稿写成可直接制图的提示词，核对画幅、排字与参考图顺序。'],
  优选: ['比较方案', '按专业处理、吸引力和区别度挑选推荐稿。'],
}
function editable(m) {
  if (m.demo || m.record.archived) return false
  if (m.job) return sameBrief(m.record, m.job)
  const original = m.art?.manual
  if (!original) return !m.art || m.art.revision === m.record.revision
  return ['topic', 'picture', 'line', 'design', 'confirm', 'ratio', 'products'].every(
    (key) => JSON.stringify(original[key]) === JSON.stringify(m.record[key]),
  )
}
const naming = (j) => j.result?.review?.order || j.network.order || []
const choices = (j) => (naming(j).length ? naming(j).map((r) => r.no) : j.network.paths.map((p) => p.no))
const selectedIdea = (m) => m.job?.result?.ideas.find((i) => i['编号'].endsWith('-' + m.selected))
const withImage = (m) => m.record.art.find((a) => active(a) && a.source === (m.job?.token || ''))
function otherTask(m) {
  const job = m.record.runs?.find((r) => active(r) && r.token !== m.job?.token)
  if (job) return { run: job.token, message: '另一条创作记录正在生成思路' }
  const art = m.record.art.find((a) => active(a) && a.source !== (m.job?.token || ''))
  if (art)
    return {
      run: art.source || 'manual',
      message: art.ready ? '另一条记录正在校对成图' : art.source ? '另一条创作记录正在生图' : '手稿正在生图',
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
  if (manual(m).length) views.unshift(['manual', '手稿成图'])
  const materials = j?.materials || m.art?.manual || p
  const missing = j?.network.intake?.unknown?.length
  return `<div class="journey-toolbar">
    <a class="subtle" href="${demo ? '#create' : '#plans'}">${icon('back', 16)}${demo ? '开始创作' : '我的方案'}</a>
    ${!j ? '<button type="button" class="text-link" data-act="journey-logs">本次记录</button>' : ''}
    ${views.length > 1 ? `<select aria-label="切换创作记录" id="run-history">${options(views, run)}</select>` : ''}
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
      ${j?.state === 'done' ? `<button type="button" class="text-link jump-process" data-act="journey-process">${demo ? '看方案与成图' : '看创作过程'} ${icon('down', 15)}</button>` : ''}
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
  const calls = recording ? job.network.calls.filter((c) => c.state === 'running') : []
  const names =
    job && ['创意', '元素', '表现', '盲读', '修改'].includes(job.stage)
      ? [...new Set(calls.map((c) => c.title))]
      : []
  const [title, note] = recording
    ? descriptions[job.stage] || ['准备创作', '正在安排岗位。']
    : [
        phases[art.phase],
        art.ready ? '成图已保存，校对期间也可以查看和下载。' : '图片将保存在本方案中，可离开后再回来。',
      ]
  const stopping = running.state === 'stopping'
  const another = !recording && art.number !== m.selected
  const previous = !recording && !another && m.art?.token !== art.token
  return `<div class="work-progress"><span class="pulse">${icon('spark', 23)}</span><div class="live-brief">
     <b>${stopping ? '正在停止' : running.state === 'queued' ? '排队中' : title}</b>
     ${names.length ? `<span>${e(names.join(' · '))}</span>` : ''}
     <p>${stopping ? '已完成的内容会保留。' : e(another ? '正在处理方向 ' + art.number + '，可切换查看进度。' : note)}</p>
     </div>
     <div class="progress-controls">
      ${another ? `<button type="button" class="text-link" data-act="journey-direction" data-key="${art.number}">看方向 ${art.number}</button>` : ''}
      ${previous ? `<button type="button" class="text-link" data-act="journey-image" data-key="${art.token}">${art.ready ? '看校对进度' : '看新一版'}</button>` : ''}
      ${!m.demo && !another && !previous ? `<button class="subtle" type="button" data-act="journey-stop" ${stopping ? 'disabled' : ''}>停止${recording ? '创作' : art.ready ? '校对' : '生图'}</button>` : ''}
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
function switches(m) {
  const j = m.job
  if (!j) return ''
  const order = choices(j).sort((a, b) => a - b)
  if (order.length === 0) return ''
  const delivered = j.state === 'done' && j.result.ideas.length
  const again = delivered && editable(m) && !waiting(m) && !readDraft(m.record.id)
  return `<div class="directions" aria-label="创意方向">${order
    .map((no) => {
      const p = j.network.paths.find((r) => r.no === no)
      const pick = naming(j)[0]?.no === no
      const adopted = m.record.adoption?.token === j.token && m.record.adoption.number === no
      const line = p?.post === 'X' ? '信息设计' : position(p?.post)
      return `<button type="button" data-act="journey-direction" data-key="${no}" aria-pressed="${m.selected === no}">
      <span>方向 ${no}</span><b>${e(line)}</b>${adopted ? '<em>已采用</em>' : pick && order.length > 1 ? '<em>推荐</em>' : ''}
      ${m.record.art.some((a) => a.source === j.token && a.number === no && a.ready) ? icon('photo', 16) : ''}
    </button>`
    })
    .join('')}
    ${delivered && order.length > 1 ? `<button type="button" class="compare-directions" data-act="journey-compare-ideas">${icon('columns', 16)}对比思路</button>` : ''}
    ${again ? `<button type="button" class="compare-directions" data-act="journey-again">${icon('shuffle', 16)}换个思路</button>` : ''}
    </div>`
}

function compareIdeas(m) {
  const job = m.job,
    order = naming(job)
  const cards = choices(job)
    .sort((a, b) => a - b)
    .map((no) => {
      const path = job.network.paths.find((p) => p.no === no)
      const rank = order.find((p) => p.no === no)
      const read = job.network.readings.filter((r) => r.no === no).at(-1)
      if (!path?.idea || !rank) return ''
      const { line, picture, truth, item } = path.idea
      const method = state.named.get(item)?.name
      const row = (label, text) => (text ? `<div><dt>${e(label)}</dt><dd>${e(text)}</dd></div>` : '')
      const recommended = order[0].no === no
      return `<article class="idea-column ${recommended ? 'recommended' : ''}">
      <div><strong>方向 ${no} · ${e(position(path.post))}</strong>${recommended ? '<em>推荐</em>' : ''}</div>
      <h3>${typesetCopy(line || '以画面为主')}</h3>
      <dl>
      ${row('主画面', picture)}
      ${row(method ? '切入点 · ' + method : '切入点', truth)}
      ${row('读者的理解', read?.reader?.message)}
      ${row('独特之处', rank.difference)}
      </dl>
      <button class="btn ${recommended ? 'accent' : 'plain'}" data-act="journey-choose" data-key="${no}">看方向 ${no} ${icon('right', 15)}</button>
    </article>`
    })
    .join('')
  show(
    `<div class="dialog-bar"><h2 id="panel-name">对比思路</h2>${panelClose}</div>
    <div class="idea-comparison">${cards}</div>`,
    'compare-ideas',
  )
}

function production(m, idea) {
  const slots = productionSlots(idea)
  const index = m.job.result.ideas.indexOf(idea)
  const notes = m.job.result.preflight?.drafts?.[index]?.notes || []
  const remarks = idea['发布前核对']
  if (!slots.length && !notes.length && !remarks) return ''
  return `<details class="make-steps"><summary>${icon('plan', 16)} 制作细节${remarks || notes.length ? '与核对项' : ''} ${icon('down', 16)}</summary>
    ${slots.map((v) => `<div><b>${e(v['岗位'])}</b><p>${e(v['决定'])}</p></div>`).join('')}
    ${remarks ? `<div><b>制作前核对</b><p>${e(remarks)}</p></div>` : ''}
    ${productionNotes(notes)}
  </details>`
}
function outcome(m) {
  const { job: j, record: p, selected: no, art } = m
  const idea = selectedIdea(m)
  const path = j?.network.paths.find((v) => v.no === no)
  if (j && !idea) {
    if (j.state !== 'done')
      return path?.idea
        ? `<aside class="draft-glimpse"><h3>方向 ${no} · 画面草案</h3>
       <p>${e(path.idea.picture)}</p><small>${active(j) ? '正在核对和完善，最终请以交稿为准。' : '保留了停止前的草稿。'}</small></aside>`
        : ''
    return `<div class="paused"><div><b>这次没有通过核对的稿件</b>
      <p>${e(j.network.dropped.map((d) => d.reason).join(' ') || '请尝试补充主体、用途或已有介绍。')}</p></div>
      ${editable(m) ? `<a href="#plan/${p.id}" class="btn accent">补充需求</a>` : ''}</div>`
  }
  const c = idea?.['创意']
  const rank = j?.network.order.find((r) => r.no === no)
  const hand = art?.manual || p
  const headline = c ? c['主要的一句字'] : hand.line
  const adopted = !!(j && j.result.ratings[idea['编号']])
  const can = editable(m) && !readDraft(p.id)
  const canPaint = can && !m.record.art.some(active)
  const primary = art?.ready ? '在这张图上修改' : art?.parent ? '重试修改' : art ? '重新生图' : '生成这张图'
  const frame = pictureFrame(m)
  return `<div class="result-sheet ${frame ? 'illustrated' : ''}">
    ${frame}
    <article class="proposal">
      <div class="proposal-body">
       <h2>${typesetCopy(headline || (j ? '主画面' : '手稿成图'))}</h2>
       <p class="main-idea">${e(c ? c['画面'] : hand.picture)}</p>
       ${rank ? `<div class="ranking"><b>${j.network.order.length > 1 && j.network.order[0].no === no ? '推荐理由' : '画面看点'}</b><p>${e(rank.interest)}</p></div>` : ''}
      </div>
      ${promptCard(m)}
      <div class="make-actions">
       ${canPaint ? `<button type="button" class="btn accent" data-act="journey-paint">${icon('spark', 17)}${primary}</button>` : ''}
       ${j && can ? `<button type="button" class="btn plain" data-act="journey-adopt" data-key="${adopted ? 0 : no}">${icon(adopted ? 'back' : 'check', 16)}${adopted ? '撤销采用' : '采用并编辑'}</button>` : ''}
       <button type="button" class="subtle" data-act="journey-export">${icon('download', 16)}导出提案</button>
      </div>
      ${
        idea
          ? production(m, idea)
          : hand.design || hand.confirm
            ? `<details class="make-steps"><summary>${icon('plan', 16)} 手稿细节 ${icon('down', 16)}</summary>
         ${hand.design ? `<div><b>构图与表现</b><p>${e(hand.design)}</p></div>` : ''}
         ${hand.confirm ? `<div><b>制作前核对</b><p>${e(hand.confirm)}</p></div>` : ''}</details>`
            : ''
      }
      ${art?.ready ? proofCard(art, canPaint) : ''}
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
  if (j) {
    const valid = choices(j)
    if (!valid.includes(m.selected) || (!m.pinned && j.state === 'done')) m.selected = valid[0] || 1
  } else m.selected = 0
  findArt(m)
  document.title =
    cut(displayTopic(j?.topic, j?.network.intake?.subject) || m.art?.manual?.topic || nameOf(m.record), 35) +
    ' · 图片知识库'
  const holding = document.activeElement?.closest('[data-act]')
  const focused = holding && main.contains(holding) ? [holding.dataset.act, holding.dataset.key] : null
  const expanded = new Set($$('details[open]', main).map((el) => el.className))
  const later = m.demo || (j && j.state !== 'done')
  const result = outcome(m)
  const networkBlock = j ? network(m, supplementButton(m)) : ''
  const announcement = active(j)
    ? descriptions[j.stage]?.[0] || '创作中'
    : withImage(m)
      ? phases[withImage(m).phase]
      : j?.state === 'done'
        ? '已交付 ' + j.result.ideas.length + ' 个方向'
        : ''
  if (!$('#journey'))
    main.innerHTML =
      '<div class="journey-panel" id="journey"></div><div class="sr-only" id="live-step" role="status"></div>'
  const title = $('#live-step')
  if (title.textContent !== announcement) title.textContent = announcement
  $('#journey').innerHTML = `${header(m)}${progress(m)}${alerts(m)}${switches(m)}
    ${later ? networkBlock + result : result + networkBlock}
    ${
      j?.network.dropped.length && j.result?.ideas.length
        ? `<details class="dropped"><summary>未入选的思路 · ${j.network.dropped.length}</summary>
      ${j.network.dropped.map((x) => `<p>${e(position(x.post))}&emsp;${e(x.reason)}</p>`).join('')}</details>`
        : ''
    }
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
  connect(m)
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
  disconnect()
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
  const m = (current = { demo: '', focus: '', all: false, selected: 1 })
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
      // 方案和过程是两次读取。若恰好在两次请求之间交稿，同时取回刚排队的成图。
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
    m.pinned = true
  } else if (m.job) {
    const last = withImage(m) || lastArt(m) || m.record.art.find((a) => a.source === m.job.token)
    const adopted = m.record.adoption
    if (last || adopted?.token === m.job.token) {
      m.selected = last?.number || adopted.number
      m.pinned = true
    }
  }
  m.focus = saved?.node || ''
  m.image = saved?.image || (saved?.selected ? undefined : (withImage(m) || lastArt(m))?.token)
  m.all = !!saved?.all
  present(m)
  poll(m)
}
function saveLocation(m) {
  remember({ ...here().browse, selected: m.selected, node: m.focus, image: m.image, all: m.all })
}
function switchChoice(m, key) {
  m.selected = Number(key)
  m.pinned = true
  m.focus = ''
  m.image = ''
}
function lookAt(selector) {
  const target = $(selector)
  if (!target) return
  target.scrollIntoView({
    block: 'start',
    behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth',
  })
}
function change(m, act, btn) {
  const { key } = btn.dataset
  const reading = ['journey-node', 'journey-step'].includes(act)
  const anchor = reading || act === 'journey-all' || act === 'journey-follow' ? '.process' : '.directions'
  const top = $(anchor)?.getBoundingClientRect().top
  if (act === 'journey-direction') switchChoice(m, key)
  if (act === 'journey-image') m.image = key
  if (reading) {
    if (btn.dataset.route && Number(btn.dataset.route) !== m.selected) switchChoice(m, btn.dataset.route)
    m.focus = key
  }
  if (act === 'journey-all') {
    m.all = !m.all
    if (!m.all && $('.net-post.unused[aria-pressed=true]')) m.focus = ''
  }
  if (act === 'journey-follow') m.focus = ''
  present(m)
  const next = $(anchor)?.getBoundingClientRect().top
  if (top != null && next != null) window.scrollBy(0, next - top)
  if (reading) {
    const detail = $('#role-detail')
    const bounds = detail.getBoundingClientRect()
    detail.focus({ preventScroll: true })
    if (bounds.top < 80 || bounds.top > innerHeight - 210 || act === 'journey-step') {
      const process = $('.process').getBoundingClientRect()
      // 宽屏尽量同时保留分工图和交付，手机直接定位到所选岗位。
      lookAt(process.height < innerHeight - 125 ? '.process' : '#role-detail')
    }
  }
  saveLocation(m)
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
    <button type="button" data-act="journey-origin" class="text-link">查看当时选的方向 ${fields.iteration.number} ${icon('right', 15)}</button></div>`
        : ''
    }
    <p class="muted">${[j.ratio || '自动画幅', j.n + ' 个方向', focus.join('、')].filter(Boolean).map(e).join(' · ')}</p>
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
  rememberChoice(job.token, res.choice)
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
  if (act === 'journey-compare-ideas') return compareIdeas(m)
  if (act === 'journey-choose') {
    close()
    change(m, 'journey-direction', btn)
    $('.directions [aria-pressed=true]')?.focus({ preventScroll: true })
    lookAt(m.demo ? '.result-sheet' : '.directions')
    return
  }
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
  if (act === 'journey-process') return lookAt(m.demo ? '.result-sheet' : '.process')
  if (act === 'journey-map') {
    $('.net-post[aria-pressed=true]')?.focus({ preventScroll: true })
    return lookAt('.process')
  }
  if (act === 'journey-result') return lookAt('.result-sheet')
  if (act === 'journey-use' && m.demo) return useExample(m.job, () => current === m)
  if (act === 'journey-enlarge' || act === 'journey-compare') return enlarge(m, act === 'journey-compare')
  if (act === 'journey-export') return previewProposal(m, selectedIdea(m))
  if (['journey-copy', 'journey-zip', 'journey-input'].includes(act)) return inputAction(m, btn)
  if (
    [
      'journey-direction',
      'journey-image',
      'journey-all',
      'journey-follow',
      'journey-node',
      'journey-step',
    ].includes(act)
  )
    return change(m, act, btn)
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
  if (act === 'journey-proof' || act === 'journey-confirm-proof') {
    if (!art?.ready || art.review || !art.error || p.art.some(active)) return
    if (readDraft(p.id)) throw new Error('请先保存或放弃此方案的本机草稿')
    if (act === 'journey-proof') {
      show(`<div class="dialog-bar"><h2 id="panel-name">只补校对</h2>${panelClose}</div>
        <div class="form-pad"><p class="prose">Codex 将对照本版成图、制图说明和当时的素材，检查文字和画面细节。使用本站的 ChatGPT 额度，保留原图，不会重新生图。</p>
          <div class="dialog-foot"><button type="button" class="btn plain" data-act="close">取消</button>
          <button type="button" class="btn accent" data-act="journey-confirm-proof" data-key="${e(art.token)}" data-request="${unique()}">开始校对</button></div></div>`)
      return
    }
    if (key !== art.token) return
    const updated = await api('painting', {
      ...entry(p),
      token: key,
      action: 'review',
      confirmed: true,
      request: btn.dataset.request,
    })
    if (m !== current) return
    Object.assign(art, updated)
    if (btn.isConnected && panel.open) close()
    present(m)
    poll(m, 600)
    return
  }
  if (act === 'journey-paint' || act === 'journey-revise-advice') {
    return paintForm(p, {
      job: j,
      selected: m.selected,
      parent: art?.ready ? art : p.art.find((a) => a.token === art?.parent && a.ready),
      retry: art && !art.ready && art.digest ? art : undefined,
      note: act === 'journey-revise-advice' ? art.review.next : art && !art.ready ? art.note : '',
      done: (item) => {
        if (m !== current) return
        m.record.art = [item, ...m.record.art.filter((v) => v.token !== item.token)]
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
