import {
  $,
  escape as e,
  icon,
  iconBtn,
  panelClose,
  main,
  panel,
  show,
  close,
  media,
  api,
  refresh,
  state,
  read,
  persist,
  toast,
  empty,
  options,
  download,
  copy,
  unique,
} from './ui.js'
import { renamePage } from './navigation.js'
import { methodField } from './methods.js'
import { pickImages, combine, limits } from './picker.js'
import {
  delivery,
  shareOptions,
  sharedView,
  exportText,
  printPlan,
  preparePrint,
  fixIssue,
} from './delivery.js'

import {
  nameOf,
  fields,
  entry,
  blank,
  content,
  meaningful,
  localDrafts,
  localId,
  newId,
  version,
  migrateDraft,
  readDraft,
  writeDraft,
  forgetDraft,
} from './drafts.js'
import { labels, stamp, plansView, leavePlans, listAction, archive } from './plans.js'

migrateDraft()
let record = null,
  draft = null,
  activeRun = null,
  revision = 0
let pollTimer, recomputeTimer
let preview = null,
  recommendations = [],
  suggestions = [],
  autoSearch,
  picked = null,
  pendingWrite = false
let dirty = false,
  slot = null,
  edit = null,
  safe = true
const active = (job) => ['running', 'queued', 'stopping'].includes(job?.state)
function saveState() {
  const status = $('#save-state')
  if (!status) return
  status.textContent = record?.archived
    ? '已归档'
    : pendingWrite
      ? '正在保存…'
      : dirty
        ? safe
          ? '草稿已暂存'
          : '仅在当前页面'
        : record
          ? '已保存 ' + stamp(record.updated)
          : '本机草稿'
  const save = $('.plan-toolbar [data-act=save]')
  if (save) {
    save.disabled = pendingWrite
    save.hidden = !!(record && !dirty)
    save.textContent = record ? '保存修改' : '保存方案'
    const exportButton = $('.plan-toolbar [data-act=export]')
    exportButton.disabled = pendingWrite
    exportButton.classList.toggle('accent', save.hidden)
    exportButton.classList.toggle('plain', !save.hidden)
  }
  const discard = $('.editor-end [data-act=discard]')
  if (discard) {
    discard.hidden = !dirty
    discard.textContent = record ? '放弃修改' : '清空草稿'
  }
}
function markDirty() {
  if (!draft || !slot) return
  if (version(slot) !== edit) {
    slot = newId()
    record = null
    delete draft.id
    delete draft.revision
    renamePage('plan/' + slot)
    renderProgress()
    toast('另一个窗口也在编辑，这里的内容已保留为独立草稿')
  }
  dirty = meaningful(draft)
  const write = writeDraft(slot, draft)
  edit = write.edit
  safe = write.safe
  saveState()
}
export function start(data = {}) {
  const key = newId()
  writeDraft(key, content(data))
  location.hash = 'plan/' + key
}
export const attached = (kind, key) => state.view === 'plan' && draft?.[kind]?.includes(key)
function changeAttachment(items) {
  const merged = combine(draft, items)
  if (merged.images.length === draft.images.length && merged.methods.length === draft.methods.length) {
    toast('已经在当前方案中')
    return false
  }
  Object.assign(draft, merged)
  markDirty()
  return true
}
export async function attach(items, topic = '') {
  if (state.view === 'plan' && draft) {
    if (record?.archived) throw new Error('请先恢复这份方案')
    if (!changeAttachment(items)) return
    close()
    await fillReferences()
    refreshSidebar()
    toast('已加入当前方案')
    return
  }
  const page = revision
  const projects = (await api('plans', {})).projects
  if (page !== revision) return
  const drafts = localDrafts()
  const next = { ...combine({}, items), topic }
  if (!drafts.length && !projects.length) {
    close()
    return start(next)
  }
  picked = { items: next }
  const choice = (p, isDraft) =>
    `<button class="choose-item" data-act="attach-to" data-key="${isDraft ? p.key : p.id}">${icon(isDraft ? 'edit' : 'plan')}<span>${e(nameOf(p))}</span>${icon('right', 16)}</button>`
  show(`<div class="dialog-bar"><h2 id="panel-name">加入方案</h2>${panelClose}</div>
  <div class="form-pad add-list">
    <button class="btn light" data-act="attach-new">${icon('plus')} 新建方案</button>
    ${drafts.length ? `<span class="muted">本机草稿</span><div class="choices">${drafts.map((d) => choice(d, true)).join('')}</div>` : ''}
    ${projects.length ? `<span class="muted">最近编辑</span><div class="choices">${projects.map((p) => choice(p, false)).join('')}</div>` : ''}
  </div>`)
}
async function attachTo(id) {
  const { items } = picked
  const page = revision
  const panelNode = $('.add-list')
  const saved = localId(id) ? null : await api('plan/' + id)
  if (page !== revision || !panelNode?.isConnected) return
  const local = readDraft(id)
  if (saved?.archived) throw new Error('请先恢复这份方案')
  if (saved && local && saved.revision !== local.revision)
    throw new Error('这份方案已有新内容，请先在创作空间核对草稿')
  const data = local || saved
  if (!data) throw new Error('这份草稿已保存或清除，请重新选择')
  const merged = combine(data, items)
  if (merged.images.length !== data.images.length || merged.methods.length !== data.methods.length)
    writeDraft(id, { ...data, ...merged })
  close()
  location.hash = 'plan/' + id
}
function references() {
  const byKey = new Map(draft.references.map((p) => [p.id, p]))
  const choose =
    draft.images.length < limits.images
      ? `<button type="button" class="text-link" data-act="selector">${icon('plus', 16)} 选图</button>`
      : ''
  const pictures = draft.images
    .map((k, i) => {
      const p = byKey.get(k)
      const label = e(p?.title || String(i + 1))
      return `<div class="chosen-image"><button type="button" data-act="photo" data-key="${e(k)}" aria-label="查看参考图，${label}" title="${label}">${media(p)}</button>${iconBtn('close', '移除参考图 ' + String(i + 1), 'drop-image', `data-key="${e(k)}"`)}</div>`
    })
    .join('')
  return `<div class="ref-title"><span>参考图 <small>${draft.images.length} / ${limits.images}</small></span>${choose}</div>
    ${pictures ? `<div class="chosen-images">${pictures}</div>` : ''}`
}
async function fillReferences() {
  const current = draft
  const keys = new Set(current.references.map((p) => p.id))
  const missing = current.images.filter((k) => !keys.has(k))
  if (missing.length) {
    const result = await api('search', { favorite: missing, limit: 8 })
    current.references.push(...result.pictures)
  }
}
function refreshSidebar() {
  const sidebar = $('#sidebar')
  if (!draft || !sidebar) return
  const wasOpen = $('#inspiration')?.open ?? matchMedia('(min-width: 821px)').matches
  sidebar.innerHTML = `${references()}
    ${methodField(draft.methods)}
    <details id="inspiration" ${wasOpen ? 'open' : ''} hidden>
      <summary><span></span>${icon('down', 15)}</summary>
      <div id="tips"></div>
    </details>`
  renderTips()
}
function renderTips() {
  const area = $('#inspiration')
  if (!area || !draft) return
  const images =
    draft.images.length < limits.images
      ? suggestions.filter((p) => !draft.images.includes(p.id)).slice(0, 3)
      : []
  const linked = draft.images.flatMap((k) => draft.references.find((p) => p.id === k)?.methods || [])
  const matches = new Map(recommendations.map((m) => [m.id, m]))
  const all = [...new Set([...linked, ...matches.keys()])]
  const methods =
    draft.methods.length < limits.methods
      ? all
          .map((k) => matches.get(k) || state.named.get(k))
          .filter((m) => m && !draft.methods.includes(m.id) && m.status === '在用')
          .slice(0, 3)
      : []
  area.hidden = !!record?.archived || !(methods.length || images.length)
  if (area.hidden) {
    $('#tips').replaceChildren()
    return
  }
  $('summary span', area).textContent =
    draft.images.length && draft.topic.trim()
      ? '根据需求和参考图推荐'
      : draft.images.length
        ? '参考图里的方法'
        : '根据需求推荐'
  const pics = images
    .map(
      (p) => `<div class="suggest-picture">
    <button type="button" data-act="photo" data-key="${e(p.id)}" title="${e(p.title)}" aria-label="查看推荐图片，${e(p.title)}">${media(p)}${p.hasImage ? '' : `<span>${e(p.title)}</span>`}</button>
    ${iconBtn('plus', '加入参考图，' + p.title, 'suggest-photo', `data-key="${e(p.id)}"`)}</div>`,
    )
    .join('')
  $('#tips').innerHTML =
    (pics ? `<div class="suggest-grid">${pics}</div>` : '') +
    methods
      .map((m) => {
        const source = draft.images.findIndex((k) =>
          draft.references.find((p) => p.id === k)?.methods.includes(m.id),
        )
        const words = m.matched
          ?.filter((t) => t.length <= 8)
          .slice(0, 2)
          .join(' · ')
        const reason = source >= 0 ? '来自参考图 ' + (source + 1) : words ? '匹配 ' + words : m.post
        return `<div class="method-choice">
      <button type="button" data-act="method" data-key="${e(m.id)}">${e(m.name)}<small>${e(reason)}</small></button>
      ${iconBtn('plus', '添加方法，' + m.name, 'recommend', `data-key="${e(m.id)}"`)}</div>`
      })
      .join('')
}
function scheduleTips() {
  clearTimeout(recomputeTimer)
  autoSearch?.abort()
  suggestions = []
  recommendations = []
  renderTips()
  const topic = draft?.topic.trim()
  if (!topic || record?.archived) return
  const request = new AbortController()
  autoSearch = request
  recomputeTimer = setTimeout(async () => {
    try {
      const result = await api('search', { query: topic, limit: 11, related: true }, request.signal)
      if (request.signal.aborted || draft?.topic.trim() !== topic) return
      recommendations = result.methods || []
      suggestions = result.pictures
      renderTips()
    } catch {
      // 检索中断时仍可用选中图片上的方法，不打断用户输入。
    }
  }, 400)
}

window.addEventListener('beforeprint', () => {
  if (state.view === 'plan' && draft && $('#editor')) preparePrint(draft)
})
window.addEventListener('afterprint', () => $('#print-document')?.remove())

function positionSidebar() {
  const side = $('#sidebar'),
    dest = $('#mobile-references')
  if (!side || !dest) return
  const parent = matchMedia('(max-width: 820px)').matches ? dest : $('.editor-grid')
  if (parent !== side.parentNode) parent.append(side)
}
window.addEventListener('resize', positionSidebar)
function editor() {
  const locked = !!record?.archived
  main.innerHTML = `<div class="plan-wrap"><div class="plan-toolbar">
      <a class="subtle" href="#plans">${icon('back', 17)} 创作空间</a>
      <span id="save-state" role="status"></span>
      ${
        locked
          ? '<button class="btn plain" data-act="restore">恢复方案</button>'
          : `<button class="btn plain" data-act="export">${icon('download', 16)} 导出与分享</button>
        <button class="btn accent" data-act="save">保存方案</button>`
      }
    </div>
    <form id="editor">
      <fieldset class="editor-grid" aria-label="编辑方案" ${locked ? 'disabled' : ''}>
        <section class="editing">
          <div class="editor-title">
            <input name="title" maxlength="80" class="plan-title" placeholder="方案名称（选填）" aria-label="方案名称" value="${e(draft.title)}">
            <label class="ratio">画幅<select name="ratio">${options(
              state.info.ratios.map((r) => [r, r || '不限']),
              draft.ratio,
            )}</select></label>
          </div>
          <div class="brief-box"><label>设计需求
            <textarea name="topic" required maxlength="800" rows="3" placeholder="想做什么图，给谁看，希望他们记住什么？">${e(draft.topic)}</textarea>
          </label>
          ${
            locked
              ? ''
              : `<div class="brief-foot"><small>仅填需求即可保存</small>
            <button type="button" class="btn light" data-act="generate">${icon('spark')} AI 写方案 · 付费</button></div>`
          }
          </div>
          <div id="progress"></div><div id="mobile-references"></div>
          <label>主画面<textarea name="picture" rows="3" maxlength="1000" placeholder="画面里有谁，正在做什么？哪些细节说明了主题？">${e(draft.picture)}</textarea></label>
          <label>主文案<input name="line" maxlength="500" placeholder="画面上最重要的一句话，可留空" value="${e(draft.line)}"></label>
          <details class="spec" ${draft.design || draft.confirm ? 'open' : ''}>
            <summary>构图、表现与制作核对 ${icon('down', 16)}</summary>
            <label>构图与表现<textarea name="design" maxlength="1800" rows="3" placeholder="视角、位置、色彩、字形与阅读顺序">${e(draft.design)}</textarea></label>
            <label>制作前核对<textarea name="confirm" maxlength="800" rows="2" placeholder="需要确认的产品数据、场地或素材">${e(draft.confirm)}</textarea></label>
          </details>
        </section>
        <aside id="sidebar"></aside>
      </fieldset>
    </form>
    <footer class="editor-end">
       <small>${locked ? '恢复后可以继续编辑。' : '草稿留在本机。保存后可在此浏览器的创作空间找回。'}</small>
       ${locked ? '' : `<button class="subtle" data-act="discard"></button>`}
    </footer>
 </div>`
  positionSidebar()
  saveState()
  const form = $('#editor')
  form.addEventListener('methodchange', (ev) => {
    draft.methods = ev.detail
    markDirty()
    renderTips()
  })
  form.addEventListener('input', (event) => {
    if (!fields.includes(event.target.name)) return
    draft[event.target.name] = event.target.value
    markDirty()
    if (event.target.name === 'topic' && !event.isComposing) scheduleTips()
  })
  form.addEventListener('compositionend', (ev) => {
    if (ev.target.name === 'topic') scheduleTips()
  })
  refreshSidebar()
  renderProgress()
  scheduleTips()
}
export function leaveWorkspace() {
  leavePlans()
  slot = edit = null
  safe = true
  revision++
  for (const timer of [pollTimer, recomputeTimer]) clearTimeout(timer)
  draft = null
  record = null
  dirty = false
  recommendations = []
  suggestions = []
  autoSearch?.abort()
  activeRun = null
  preview = null
  picked = null
  pendingWrite = false
}
export async function workspace(view, id) {
  const stamp = ++revision
  if (view === 'plans') return plansView()
  main.innerHTML = '<div class="loading">正在整理方案…</div>'
  try {
    if (view === 'share') {
      const data = await api('share/' + encodeURIComponent(id))
      if (revision !== stamp) return
      draft = data
      return sharedView(data)
    }
    const scratch = !id || id === 'new' || localId(id)
    const data = scratch ? null : await api('plan/' + encodeURIComponent(id))
    if (revision !== stamp) return
    record = data
    slot = data?.id || (localId(id) ? id : newId())
    if (id !== slot) renamePage('plan/' + slot)
    const tmp = readDraft(slot)
    edit = tmp?.edit ?? null
    const stale = !!(tmp && data && tmp.revision !== data.revision)
    if (stale) edit = null
    dirty = !!(tmp && !data?.archived && !stale)
    draft = { ...blank(), ...(dirty ? tmp : record), references: record?.references || [] }
    await fillReferences()
    if (stamp !== revision) return
    editor()
    if (stale && !data.archived) {
      picked = { tmp, slot, edit: tmp.edit }
      show(`<div class="dialog-bar"><h2 id="panel-name">这份方案已在别处更新</h2>${panelClose}</div>
          <div class="form-pad"><p class="prose">已打开最新保存内容。可将本机的修改单独存为另一份方案。</p>
          <div class="dialog-foot"><button class="btn plain" data-act="discard-local">放弃本机修改</button>
          <button class="btn accent" data-act="save-copy">另存本机草稿</button></div></div>`)
    }
  } catch (err) {
    if (revision === stamp)
      main.innerHTML = empty(
        'plan',
        '没有打开方案',
        err.message,
        '<a class="btn plain" href="#plans">返回创作空间</a>',
      )
  }
}
function validateDraft() {
  if (!draft?.topic.trim()) {
    if (panel.open) close()
    $('#editor [name=topic]')?.focus()
    throw new Error('请先写下设计需求')
  }
}
function payload() {
  return { ...content(draft), ...(record ? entry(record) : {}) }
}
async function saveDraft() {
  validateDraft()
  if (pendingWrite) throw new Error('正在保存，请稍等')
  if (!dirty && record) return record
  const body = payload(),
    page = revision,
    key = slot,
    original = edit
  pendingWrite = true
  saveState()
  try {
    const saved = await api('save', body)
    if (revision !== page || slot !== key) {
      forgetDraft(key, original)
      return null
    }
    const changed = JSON.stringify(body) !== JSON.stringify(payload())
    forgetDraft(key, edit)
    record = saved
    slot = record.id
    edit = null
    dirty = false
    renamePage('plan/' + slot)
    if (changed) {
      draft = { ...draft, ...entry(saved) }
      markDirty()
      throw new Error('上一次内容已保存。刚才的修改仍在草稿里。')
    }
    draft = { ...saved }
    return record
  } catch (err) {
    if (err.status === 409 && revision === page && slot === key) {
      picked = { tmp: payload(), slot, edit }
      show(`<div class="dialog-bar"><h2 id="panel-name">方案已更新</h2>${panelClose}</div><div class="form-pad">
        <p>当前文字仍保存在浏览器中。另存一份即可保留两边的内容。</p>
        <button class="btn accent" data-act="save-copy">另存一份</button></div>`)
    }
    throw err
  } finally {
    if (page === revision) {
      pendingWrite = false
      saveState()
    }
  }
}
async function exportDraft() {
  validateDraft()
  const mark = revision
  const body = payload()
  show(`<div class="dialog-bar"><h2 id="panel-name">正在检查…</h2>${panelClose}</div>`)
  const loading = panel.firstElementChild
  try {
    const result = await api('preview', body)
    if (mark !== revision || !loading.isConnected || !panel.open) return
    preview = result
    showExport()
  } catch (err) {
    if (loading.isConnected) close()
    throw err
  }
}
function showExport() {
  delivery(preview, draft, record?.share, dirty || record?.share?.revision !== record?.revision)
}
async function changeSharing(publish) {
  const mark = revision
  const box = $('#sharing')
  const previous = record?.share?.key ?? null
  if (publish && (!record || dirty) && !(await saveDraft())) return
  if (!box.isConnected || !panel.open || revision !== mark) return
  const result = await api('share', { ...entry(record), publish, previous })
  if (revision !== mark) return
  record.share = result.key ? result : null
  if (box.isConnected && panel.open) {
    showExport()
    if (publish) {
      shareOptions()
      return
    }
  }
  toast(publish ? '已分享方案' : '已取消分享，原链接失效')
}
function selector() {
  const source = draft
  return pickImages({
    title: '选择参考图',
    limit: limits.images,
    initial: source.images.map((id) => source.references.find((p) => p.id === id)).filter(Boolean),
    query: source.topic,
    onFinish: (items) => {
      if (source !== draft) return
      close()
      const keys = items.map((p) => p.id)
      if (source.images.join(',') === keys.join(',')) return
      draft.images = keys
      draft.references = items
      markDirty()
      refreshSidebar()
    },
  })
}

function preference() {
  const counts = { steady: 0, fresh: 0 }
  if (!read('adapt', true)) return counts
  for (const value of Object.values(read('choices', {}))) {
    if (value === '稳') counts.steady++
    if (value === '奇') counts.fresh++
  }
  return counts
}
function renderProgress() {
  clearTimeout(pollTimer)
  const el = $('#progress')
  if (!el) return
  const runs = record?.runs || []
  el.hidden = !runs.length
  if (!runs.length) return
  el.innerHTML = runs
    .map((job) => {
      const use = record.adoption?.token === job.token
      const clickable = job.state === 'done'
      return `<div class="run" data-token="${job.token}">
       <div><b>${e(labels[job.state] || job.state)}${active(job) ? ' · ' + e(job.phase) : clickable ? ' · ' + job.count + ' 稿' : ''}</b>
         <small>${use ? '已采用 · ' : ''}${stamp(job.created * 1000)}</small>
         ${job.error ? `<small class="error">${e(job.error)}</small>` : ''}</div>
       ${
         clickable
           ? `<button type="button" class="text-link" data-act="read-run" data-key="${job.token}">查看方案 ${icon('right', 15)}</button>`
           : active(job)
             ? `<button class="subtle" type="button" data-act="stop" data-key="${job.token}" ${job.state === 'stopping' ? 'disabled' : ''}>停止写作</button>`
             : `<button class="text-link" type="button" data-act="retry" data-key="${job.token}">继续写作</button>`
       }
     </div>`
    })
    .join('')
  const job = runs.find(active)
  if (job) {
    const key = record.id
    const update = async () => {
      if (!record || record.id !== key) return
      try {
        const saved = await api('plan/' + key)
        if (record?.id !== key) return
        record.runs = saved.runs
        renderProgress()
        if (!saved.runs.some(active)) toast('写作任务已结束，请在方案中查看')
      } catch {
        pollTimer = setTimeout(update, 4500)
      }
    }
    pollTimer = setTimeout(update, 2200)
  }
}
async function confirmPaid(token) {
  validateDraft()
  await refresh()
  if (record?.runs?.some(active)) throw new Error('这份方案正在写作，请先查看进度')
  const b = state.info.budget
  const balance = b ? Math.max(0, b.limit - b.spent - b.reserved) : 0
  const offer = state.info.paid
  show(`<div class="dialog-bar"><h2 id="panel-name">${offer ? '确认付费写作' : '自动写作暂不可用'}</h2>${panelClose}</div>
    <form class="form-pad" id="paid-form">
      <p class="prose">${offer ? '将保存当前方案，并把需求和相关方法的文字交给 97API 的 gpt-6.1-sol。过程中会分次计费，不上传图片，不自动生图。' : '请检查服务端的模型配置和写作额度。你仍可以手动编辑和导出方案。'}</p>
      ${b ? `<div class="payment"><b>本站可用额度约 $${balance.toFixed(4)}</b><p>上限 $${b.limit.toFixed(2)}，已用 $${b.spent.toFixed(4)}，预留 $${b.reserved.toFixed(4)}。按记录估算，剩余额度不足时会停止。</p></div>` : ''}
      ${
        offer && !token
          ? `<label>期望稿数<select name="n">${options(
              [
                ['1', '1 稿'],
                ['2', '2 稿'],
                ['3', '3 稿'],
              ],
              '3',
            )}</select></label><p class="muted">只交付通过审题、盲读和核对的画面，可能少于期望稿数。</p>`
          : ''
      }
      ${offer && !token ? '<label class="pref"><input type="checkbox" name="adapt" ' + (read('adapt', true) ? 'checked' : '') + '>参考本机之前的采纳偏好</label>' : ''}
      <input type="hidden" name="token" value="${e(token || '')}">
      <div class="dialog-foot">
        <button type="button" data-act="close" class="btn plain">返回编辑</button>
        ${offer ? `<button type="submit" class="btn accent">${token ? '确认付费继续' : '确认付费写作'}</button>` : ''}
      </div>
    </form>`)
}
async function sendPaid(form) {
  const data = new FormData(form)
  const p = dirty || !record ? await saveDraft() : record
  if (!p) return
  const retry = data.get('token')
  if (!retry) persist('adapt', data.has('adapt'))
  if (!form.dataset.token) form.dataset.token = unique()
  const task = await api(retry ? 'job' : 'generate', {
    ...entry(p),
    paid: true,
    token: retry || form.dataset.token,
    ...(retry
      ? { action: 'retry' }
      : { n: Number(data.get('n')), profile: preference(), previous: p.runs[0]?.token }),
  })
  if (record?.id !== p.id) return
  const existing = record.runs.find((r) => r.token === task.token)
  if (existing) Object.assign(existing, { phase: task.stage, state: task.state, error: task.error })
  else record.runs.unshift({ ...task, phase: task.stage })
  renderProgress()
  close()
  toast('写作已开始，可离开后在创作空间查看')
}
function output(job) {
  activeRun = job
  const result = job.result
  if (!result) throw new Error('任务尚未完成')
  const detail = result.review
  const ideas = new Map(result.ideas.map((idea) => [Number(idea['编号'].split('-').pop()), idea]))
  const same = draft.topic.trim().replace(/\s+/g, ' ') === result.topic
  show(
    `<div class="dialog-bar"><h2 id="panel-name">交付方案 · ${ideas.size} 稿</h2>${panelClose}</div>
    <div class="export-body">
    <p class="prose">${e(result.topic)}</p>
    ${!same ? '<div class="warning">需求已有变化，当前只能查看原稿。</div>' : ''}
    ${detail.order
      .map((rank, i) => {
        const item = ideas.get(rank.no),
          c = item['创意']
        const chosen = result.ratings[item['编号']]
        const slots = [...Object.values(item['元素']), ...Object.values(item['表现'])]
        const reader = detail.readings.filter((r) => r.no === rank.no).at(-1)
        return `<article class="result">
          <h3>${i === 0 ? '推荐稿' : '备选稿 ' + (i + 1)} ${chosen ? '· 已采用' : ''}</h3>
          ${c['主要的一句字'] ? `<h2>${e(c['主要的一句字'])}</h2>` : ''}
          <p class="prose">${e(c['画面'])}</p>
          ${slots.map((s) => `<p><b>${e(s['岗位'])}</b>&emsp;${e(s['决定'])}</p>`).join('')}
          <details class="evidence"><summary>设计理由与盲读 ${icon('down', 15)}</summary>
            <p>${e(c['靠的真相'])}</p><p>${e(rank.craft)} ${e(rank.interest)} ${e(rank.difference)}</p>
            <p>读者理解&emsp;${e(reader?.reader.message)}</p>
            ${detail.edits[rank.no] ? `<p>修改&emsp;${e(detail.edits[rank.no])}</p>` : ''}
            ${item['发布前核对'] ? `<p>制作前核对&emsp;${e(item['发布前核对'])}</p>` : ''}
          </details>
          <div class="result-actions"><button class="subtle" data-act="copy-idea" data-key="${rank.no}">${icon('copy', 16)} 复制说明</button>
          ${same || chosen ? `<button class="btn ${chosen ? 'plain' : 'accent'}" data-act="adopt" data-key="${chosen ? 0 : rank.no}">${chosen ? '撤销采用' : '采用这一稿'}</button>` : ''}</div>
       </article>`
      })
      .join('')}
    ${result.dropped.length ? `<div class="warning"><b>未交稿的原因</b>${result.dropped.map((d) => `<p>${e(d.reason)}</p>`).join('')}</div>` : ''}
    <p class="muted">采用后会把这一稿填入当前方案并保存。撤销只取消采纳记录，保留手边文字。</p>
    </div>`,
    'method-detail',
  )
}
async function adopt(number) {
  const p = record,
    token = activeRun.token
  const result = await api('adopt', { ...entry(p), token, number })
  const pref = read('choices', {})
  if (result.choice.preference) pref[token] = result.choice.preference
  else delete pref[token]
  persist('choices', pref)
  if (record?.id !== p.id) return
  record = result.project
  draft = { ...record }
  dirty = false
  forgetDraft(slot, edit)
  edit = null
  close()
  editor()
  toast(number ? '已保存采用的方案' : '已撤销采用，保留编辑内容')
}
async function readRun(key) {
  if (dirty) throw new Error('请先保存编辑内容，再查看交稿')
  const job = await api('job', { id: record.id, token: key, action: 'status' })
  output(job)
}
export async function planSubmit(form) {
  if (form.id === 'paid-form') return sendPaid(form)
  if (form.id === 'editor' && (await saveDraft())) toast('已保存')
}

export async function planAction(btn) {
  const { act, key } = btn.dataset
  switch (act) {
    case 'first-plan':
      return start()
    case 'attach-new': {
      const data = picked.items
      close()
      return start(data)
    }
    case 'attach-to':
      return attachTo(key)
    case 'restore': {
      if (await archive(record, false)) return workspace('plan', record.id)
      return
    }
    case 'discard-local':
      forgetDraft(picked.slot, picked.edit)
      edit = null
      close()
      break
    case 'save-copy': {
      const previous = picked
      const created = await api('save', content(previous.tmp))
      forgetDraft(previous.slot, previous.edit)
      if (!btn.isConnected) return
      close()
      location.hash = 'plan/' + created.id
      break
    }
    case 'discard':
      show(`<div class="dialog-bar"><h2 id="panel-name">放弃未保存的修改？</h2>${panelClose}</div>
      <div class="form-pad"><p class="prose">此浏览器里的草稿将被清除。已保存的方案不受影响。</p>
       <div class="dialog-foot"><button class="btn plain" data-act="close">保留草稿</button><button class="btn accent" data-act="confirm-discard">放弃修改</button></div></div>`)
      break
    case 'confirm-discard':
      forgetDraft(slot, edit)
      close()
      if (record) return workspace('plan', record.id)
      location.hash = 'plans'
      break
    case 'save':
      if (await saveDraft()) toast('已保存到创作空间')
      break
    case 'export':
      return exportDraft()
    case 'fix':
      return fixIssue(key, btn.dataset.quote)
    case 'print-plan':
      return printPlan(draft)
    case 'print':
      return window.print()
    case 'save-shared': {
      const saved = await api('save', payload())
      if (state.view === 'share') {
        location.hash = 'plan/' + saved.id
        toast('已保存副本，可以继续编辑')
      }
      break
    }
    case 'share-options':
      return shareOptions()
    case 'copy-share':
      return copy($('#sharing input').value, btn)
    case 'publish':
    case 'revoke':
      return changeSharing(act === 'publish')
    case 'copy':
      return copy(preview.instructions, btn)
    case 'download':
      return download(exportText(preview, draft), nameOf(draft))
    case 'drop-image':
      draft.images = draft.images.filter((k) => k !== key)
      markDirty()
      refreshSidebar()
      break
    case 'selector':
      return selector()
    case 'suggest-photo': {
      const pic = suggestions.find((p) => p.id === key)
      if (!pic || !changeAttachment({ images: [key] })) return
      if (!draft.references.some((p) => p.id === key)) draft.references.push(pic)
      refreshSidebar()
      $('.chosen-image:last-child [data-act=photo]')?.focus({ preventScroll: true })
      break
    }
    case 'recommend':
      if (changeAttachment({ methods: [key] })) {
        refreshSidebar()
        $('.method-tag:last-child .chosen-method')?.focus({ preventScroll: true })
      }
      break
    case 'generate':
      return confirmPaid()
    case 'retry':
      return confirmPaid(key)
    case 'stop': {
      const r = await api('job', { id: record.id, token: key, action: 'stop' })
      const j = record.runs.find((v) => v.token === key)
      if (j) {
        j.state = r.state
        renderProgress()
      }
      break
    }
    case 'read-run':
      return readRun(key)
    case 'copy-idea':
      return copy(activeRun.result.ideas.find((idea) => idea['编号'].endsWith('-' + key))['制作说明'], btn)
    case 'adopt':
      if (key !== '0' && [draft.picture, draft.line, draft.design, draft.confirm].some(Boolean)) {
        show(`<div class="dialog-bar"><h2 id="panel-name">使用这一稿？</h2>${panelClose}</div>
          <div class="form-pad"><p class="prose">当前主画面、文案、设计和核对项将被替换并保存。请先导出需要保留的文字。</p>
            <div class="dialog-foot"><button class="btn plain" data-act="back-results">返回</button><button class="btn accent" data-act="confirm-adopt" data-key="${e(key)}">确认采用</button></div></div>`)
        return
      }
      return adopt(Number(key))
    case 'confirm-adopt':
      return adopt(Number(key))
    case 'back-results':
      return output(activeRun)
    default:
      return listAction(btn.dataset)
  }
}
