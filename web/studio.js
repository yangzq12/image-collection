import {
  $,
  $$,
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
  cut,
} from './ui.js'
import { renamePage } from './navigation.js'
import { pickImages, combine, limits } from './picker.js'
import { delivery, shareOptions, sharedView } from './delivery.js'

let record = null,
  draft = null,
  activeRun = null,
  revision = 0
let archived = false,
  q = '',
  results = [],
  searchTimer,
  pollTimer,
  requestId = 0,
  recomputeTimer
let lastPrompt = '',
  recommendations = [],
  picked = null,
  pendingWrite = false
let dirty = false
const fields = ['title', 'topic', 'picture', 'line', 'design', 'confirm', 'ratio']
const blank = () => ({
  title: '',
  topic: '',
  picture: '',
  line: '',
  design: '',
  confirm: '',
  ratio: '',
  methods: [],
  images: [],
  references: [],
})
const nameOf = (p) => p.title || cut(p.topic || '未命名方案', 32)
const stamp = (n) =>
  new Date(n).toLocaleString('zh-CN', {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  })
const entry = (p) => ({ id: p.id, revision: p.revision })
const tempKey = (id) => 'draft.' + (id || 'new')
const active = (job) => ['running', 'queued', 'stopping'].includes(job?.state)
const labels = {
  done: '已交稿',
  failed: '未完成',
  queued: '排队中',
  running: '创作中',
  stopped: '已停止',
  stopping: '正在停止',
}

export function addMethods(ids, excluded = []) {
  const selected = ids
    .map(
      (k) => `<span class="method-tag">
    <input type="hidden" name="methods" value="${e(k)}">
    <button type="button" ${state.view !== 'plan' || (panel.classList.contains('note-dialog') && panel.open) ? 'disabled' : 'data-act="method"'} data-key="${e(k)}">${e(state.named.get(k)?.name || k)}</button>
    ${iconBtn('close', '移除方法', 'remove-method', `data-key="${e(k)}"`)}</span>`,
    )
    .join('')
  const usable = state.info.methods.filter(
    (m) => !ids.includes(m.id) && !excluded.includes(m.id) && m.status === '在用',
  )
  return `<div class="method-select" data-exclude="${e(excluded.join(','))}">
      ${selected ? `<div class="selected-methods">${selected}</div>` : ''}
      ${ids.length < 3 ? `<select class="method-picker" aria-label="添加方法">${options([['', '选择方法（最多三种）'], ...usable.map((m) => [m.id, m.layer + ' · ' + m.name])], '')}</select>` : ''}
    </div>`
}
function methodChange(container, key, remove = false) {
  const ids = $$('input[name=methods]', container)
    .map((el) => el.value)
    .filter((k) => k !== key)
  if (!remove) ids.push(key)
  if (ids.length > 3) throw new Error('最多选用三种方法')
  const edit = container.closest('#editor')
  container.outerHTML = addMethods(ids, container.dataset.exclude.split(',').filter(Boolean))
  if (edit) {
    draft.methods = ids
    markDirty()
    renderTips()
  }
}
document.addEventListener('change', (evt) => {
  if (evt.target.matches('.method-picker') && evt.target.value)
    methodChange(evt.target.closest('.method-select'), evt.target.value)
})
function tempData(p) {
  if (!p || (!p.id && !p.methods?.length && !p.images?.length && !fields.some((k) => p[k]?.trim()))) return null
  return {
    ...entry(p),
    ...Object.fromEntries(fields.map((k) => [k, p[k]])),
    methods: p.methods,
    images: p.images,
  }
}
function persistDraft() {
  if (!draft || !dirty) return
  persist(tempKey(record?.id), tempData(draft))
}
function markDirty() {
  dirty = true
  if ($('#save-state')) $('#save-state').textContent = '尚未保存'
  persistDraft()
}
function begin(data = {}) {
  persist(tempKey(), tempData({ ...blank(), ...data }))
  if (location.hash === '#plan/new') return workspace('plan', 'new')
  location.hash = 'plan/new'
}
export function start(data = {}) {
  if (state.view === 'plan' && !record && !Object.keys(data).length) {
    $('#editor [name=topic]')?.focus()
    return
  }
  const tmp = tempData(read(tempKey(), null))
  if (tmp) {
    picked = { replace: data }
    show(`<div class="dialog-bar"><h2 id="panel-name">还有一份本机草稿</h2>${panelClose}</div>
     <div class="form-pad"><p class="prose">${e(nameOf(tmp))}</p>
       <div class="dialog-foot"><button class="btn plain" data-act="replace-draft">放弃草稿并新建</button>
       <button class="btn accent" data-act="continue-draft">继续编辑</button></div></div>`)
    return
  }
  return begin(data)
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
    scheduleTips()
    toast('已加入当前方案')
    return
  }
  const page = revision
  const projects = (await api('plans', {})).projects
  if (page !== revision) return
  const tmp = tempData(read(tempKey(), null))
  const next = { ...combine({}, items), topic }
  if (!tmp && !projects.length) {
    close()
    return begin(next)
  }
  picked = { items: next, projects }
  show(`<div class="dialog-bar"><h2 id="panel-name">加入方案</h2>${panelClose}</div>
  <div class="form-pad add-list">
    ${tmp ? `<button class="choose-item" data-act="attach-to" data-key="new">${icon('edit')}<span>本机草稿 · ${e(nameOf(tmp))}</span>${icon('right', 16)}</button>` : ''}
    <button class="btn light" data-act="attach-new">${icon('plus')} 新建方案</button>
    ${projects.length ? '<span class="muted">最近编辑</span>' : ''}
    <div class="choices">${projects.map((p) => `<button class="choose-item" data-act="attach-to" data-key="${p.id}">${icon('plan')}<span>${e(nameOf(p))}</span>${icon('right', 16)}</button>`).join('')}</div>
  </div>`)
}
async function attachTo(id) {
  const { items } = picked
  let data = read(tempKey(id), null)
  if (id !== 'new') {
    const p = await api('plan/' + id)
    if (data && p.revision !== data.revision) throw new Error('这份方案已有新内容，请先在创作空间核对草稿')
    data = data || p
  }
  if (!data) throw new Error('找不到这份方案')
  Object.assign(data, combine(data, items))
  persist(tempKey(id), tempData(data))
  close()
  location.hash = 'plan/' + id
}
function plansView() {
  const local = tempData(read(tempKey(), null))
  main.innerHTML = `<section class="explore-head"><div class="explore-title"><h1>创作空间</h1></div>
    <div class="search-box">${icon('search', 20)}<input id="plans-query" maxlength="200" placeholder="搜索方案名称或需求" value="${e(q)}" aria-label="搜索方案"></div></section>
    <div class="toolbar">
      <div class="chips"><button class="chip" data-act="archive-tab" data-key="open" aria-pressed="${!archived}">全部方案</button>
        <button class="chip" data-act="archive-tab" data-key="archive" aria-pressed="${archived}">已归档</button></div>
      <small>仅此浏览器可见</small></div>
    ${!archived && local ? `<a href="#plan/new" class="local-draft">${icon('edit')}<b>继续本机草稿</b><span>${e(nameOf(local))}</span>${icon('right', 17)}</a>` : ''}
    <div id="plan-list"><div class="loading">打开方案…</div></div><div id="list-end" class="page-end"></div>`
  $('#plans-query').oninput = (evt) => {
    q = evt.target.value.trim()
    clearTimeout(searchTimer)
    searchTimer = setTimeout(() => fetchPlans().catch((err) => toast(err.message)), 220)
  }
  return fetchPlans()
}
async function fetchPlans(append = false) {
  const seq = ++requestId
  const data = await api('plans', { query: q, archived, offset: append ? results.length : 0 })
  if (seq !== requestId || !$('#plan-list')) return
  results = append ? results.concat(data.projects) : data.projects
  const list = $('#plan-list')
  if (!results.length) {
    list.innerHTML = q
      ? empty('search', '没有相关方案', '换个词试试。')
      : archived
        ? empty('archive', '还没有归档方案', '归档的方案可以随时恢复。')
        : empty(
            'plan',
            '开始第一份方案',
            '写下需求，选几张参考图，整理成制作说明。',
            '<button class="btn accent" data-act="new">新建方案</button>',
          )
  } else {
    list.innerHTML = `<div class="plan-grid">${results
      .map(
        (p) => `<article class="plan-card">
     <a href="#plan/${p.id}">
      <div class="plan-cover">${p.cover ? media(p.cover) : icon('plan', 32)}</div>
      <div class="plan-line"><span>${read(tempKey(p.id), null) ? '有本机草稿' : labels[p.state] || (p.picture ? '已写画面' : '待完善')}</span><small>${stamp(p.updated)}</small></div>
      <h3>${e(nameOf(p))}</h3><p>${e(p.picture || p.topic)}</p></a>
      <footer><span>${p.images} 张参考 · ${p.methods} 种方法</span>
       <button class="subtle" data-act="archive" data-key="${p.id}">${icon(archived ? 'back' : 'archive', 15)}${archived ? '恢复' : '归档'}</button></footer>
    </article>`,
      )
      .join('')}</div>`
  }
  $('#list-end').innerHTML = data.more
    ? '<button class="btn plain" data-act="load-plans">加载更多</button>'
    : ''
}
function references() {
  const byKey = new Map(draft.references.map((p) => [p.id, p]))
  return `<div class="chosen-images">${draft.images
    .map((k) => {
      const p = byKey.get(k)
      return `<div class="chosen-image"><button type="button" data-act="photo" data-key="${e(k)}" aria-label="查看参考图">${media(p)}</button>${iconBtn('close', '移除参考图', 'drop-image', `data-key="${e(k)}"`)}</div>`
    })
    .join('')}
 ${draft.images.length < 8 ? `<button type="button" class="choose-image" data-act="selector">${icon('plus', 20)}<span>选图</span></button>` : ''}</div>`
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
  if (!draft || !$('#sidebar')) return
  $('#sidebar').innerHTML = `<h3>参考图 <small>${draft.images.length} / 8</small></h3>
     ${references()}<h3>设计方法</h3>${addMethods(draft.methods)}
     <div id="tips"></div>`
  renderTips()
}
function renderTips() {
  if (!$('#tips') || !draft) return
  const ids = draft.methods
  const selected = ids.map((key) => state.named.get(key)).filter(Boolean)
  const extra = recommendations.filter((r) => !ids.includes(r.id) && r.status === '在用').slice(0, 3)
  $('#tips').innerHTML =
    selected
      .map(
        (m) => `<button type="button" data-act="method" data-key="${m.id}" class="method-hint">
    <b>${e(m.name)} ${icon('right', 15)}</b><span>${e(m.why)}</span></button>`,
      )
      .join('') +
    (extra.length && ids.length < 3
      ? `<h4>你可能用得上</h4>${extra
          .map(
            (m) => `<div class="method-choice">
       <button type="button" data-act="method" data-key="${m.id}">${e(m.name)}<small>${e(m.layer)}</small></button>
       ${iconBtn('plus', '添加方法', 'recommend', `data-key="${m.id}"`)}</div>`,
          )
          .join('')}`
      : '')
}
async function recommend() {
  const current = draft
  if (!current) return
  const topic = current.topic.trim()
  const source = current.images.join(',')
  const linked = current.references.filter((p) => current.images.includes(p.id)).flatMap((p) => p.methods)
  const result = topic ? (await api('methods', { query: topic })).methods : []
  if (!draft || draft !== current || draft.topic.trim() !== topic || draft.images.join(',') !== source) return
  const ids = [...new Set([...linked, ...result.map((m) => m.id)])]
  recommendations = ids.map((k) => state.named.get(k)).filter(Boolean)
  renderTips()
}
function scheduleTips() {
  clearTimeout(recomputeTimer)
  recomputeTimer = setTimeout(() => recommend().catch((err) => toast(err.message)), 340)
}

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
      <span id="save-state">${locked ? '已归档' : dirty ? '本机草稿' : record ? '已保存 ' + stamp(record.updated) : '仅在本机编辑'}</span>
      ${
        locked
          ? '<button class="btn plain" data-act="restore">恢复方案</button>'
          : `<button class="btn plain" data-act="export">${icon('download', 16)} 检查与导出</button>
        <button class="btn accent" data-act="save">保存方案</button>`
      }
    </div>
    <form id="editor">
      <fieldset class="editor-grid" ${locked ? 'disabled' : ''}>
        <section class="editing">
          <input name="title" maxlength="80" class="plan-title" placeholder="未命名方案" aria-label="方案名称" value="${e(draft.title)}">
          <div class="brief-box"><label>设计需求
            <textarea name="topic" required maxlength="800" rows="4" placeholder="想做什么图，给谁看，希望他们记住什么？">${e(draft.topic)}</textarea>
          </label>
          <div class="brief-foot"><small>手动编辑与检索免费</small><button type="button" class="btn light" data-act="generate">${icon('spark')} AI 写方案</button></div>
          </div>
          <div id="mobile-references"></div><div id="progress"></div>
          <div class="section-heading"><h2>画面方案</h2><label class="ratio">画幅<select name="ratio">${options(
            state.info.ratios.map((r) => [r, r || '不限']),
            draft.ratio,
          )}</select></label></div>
          <label>主画面<textarea name="picture" rows="4" maxlength="1000" placeholder="画面里有谁，正在做什么，关键物件如何呼应？">${e(draft.picture)}</textarea></label>
          <label>主文案<input name="line" maxlength="500" placeholder="画面上最重要的一句话，可留空" value="${e(draft.line)}"></label>
          <label>构图与表现<textarea name="design" maxlength="1800" rows="4" placeholder="视角、位置、色彩、字形与阅读顺序">${e(draft.design)}</textarea></label>
          <label>制作前核对<textarea name="confirm" maxlength="800" rows="2" placeholder="需要确认的产品数据、场地或素材">${e(draft.confirm)}</textarea></label>
        </section>
        <aside id="sidebar"></aside>
      </fieldset>
    </form>
    <footer class="editor-end">
       <small>${locked ? '恢复后可以继续编辑。' : '草稿自动暂存。请用同一浏览器打开已保存的方案。'}</small>
       ${locked ? '' : `<button class="subtle" data-act="discard">${record ? '放弃修改' : '清空草稿'}</button>`}
    </footer>
 </div>`
  positionSidebar()
  const form = $('#editor')
  form.addEventListener('input', (event) => {
    if (!fields.includes(event.target.name)) return
    draft[event.target.name] = event.target.value
    markDirty()
    if (event.target.name === 'topic') scheduleTips()
  })
  refreshSidebar()
  renderProgress()
  scheduleTips()
}
export function leaveWorkspace() {
  requestId++
  revision++
  for (const timer of [pollTimer, searchTimer, recomputeTimer]) clearTimeout(timer)
  draft = null
  record = null
  dirty = false
  recommendations = []
  activeRun = null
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
    const data = id && id !== 'new' ? await api('plan/' + encodeURIComponent(id)) : null
    if (revision !== stamp) return
    record = data
    const tmp = tempData(read(tempKey(data?.id), null))
    const stale = tmp && data && tmp.revision !== data.revision
    dirty = !!(tmp && !data?.archived && !stale)
    draft = { ...blank(), ...(dirty ? tmp : record), references: record?.references || [] }
    await fillReferences()
    if (stamp !== revision) return
    editor()
    if (stale && !data.archived) {
      picked = { tmp }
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
  return {
    ...Object.fromEntries(fields.map((k) => [k, draft[k]])),
    methods: [...draft.methods],
    images: [...draft.images],
    ...(record ? entry(record) : {}),
  }
}
async function saveDraft() {
  validateDraft()
  if (pendingWrite) throw new Error('正在保存，请稍等')
  pendingWrite = true
  const body = payload(),
    stamp = revision
  try {
    const saved = await api('save', body)
    if (revision !== stamp) return null
    const changed = JSON.stringify(body) !== JSON.stringify(payload())
    persist(tempKey(record?.id), null)
    record = saved
    if (!changed) {
      draft = { ...saved }
      dirty = false
    } else {
      draft = { ...draft, ...entry(saved) }
      markDirty()
    }
    renamePage('plan/' + record.id)
    $('#save-state').textContent = changed ? '尚有新修改' : '已保存 ' + stampText(saved.updated)
    if (changed) throw new Error('上一次内容已保存，请再保存刚才的修改')
    return record
  } catch (err) {
    if (err.status === 409) {
      picked = { tmp: body }
      show(`<div class="dialog-bar"><h2 id="panel-name">方案已更新</h2>${panelClose}</div><div class="form-pad">
       <p>当前文字仍保存在浏览器中。另存一份即可保留两边的内容。</p>
       <button class="btn accent" data-act="save-copy">另存一份</button></div>`)
    }
    throw err
  } finally {
    pendingWrite = false
  }
}
const stampText = stamp
async function exportDraft(expand = false) {
  validateDraft()
  const mark = revision
  const result = await api('preview', payload())
  if (mark !== revision) return
  lastPrompt = result.prompt
  delivery(result, record?.share, dirty || record?.share?.revision !== record?.revision)
  if (expand) shareOptions()
}
async function changeSharing(publish) {
  const mark = revision
  if (publish && (!record || dirty) && !(await saveDraft())) return
  const result = await api('share', { ...entry(record), publish })
  if (revision !== mark) return
  record.share = result.key ? result : null
  await exportDraft(publish)
  toast(publish ? '已更新只读链接' : '已取消分享，原链接失效')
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
      scheduleTips()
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
  persist(tempKey(record.id), null)
  close()
  editor()
  toast(number ? '已保存采用的方案' : '已撤销采用，保留编辑内容')
}
async function readRun(key) {
  if (dirty) throw new Error('请先保存编辑内容，再查看交稿')
  const job = await api('job', { id: record.id, token: key, action: 'status' })
  output(job)
}
async function changeArchive(p, to) {
  await api('archive', { ...entry(p), archived: to })
  toast(to ? '已移到归档' : '已恢复方案')
  if (state.view === 'plans') return fetchPlans()
  return workspace('plan', p.id)
}
export async function planSubmit(form) {
  if (form.id === 'paid-form') return sendPaid(form)
  if (form.id === 'editor' && (await saveDraft())) toast('已保存')
}

export async function planAction(btn) {
  const { act, key } = btn.dataset
  switch (act) {
    case 'remove-method':
      methodChange(btn.closest('.method-select'), key, true)
      break
    case 'continue-draft':
      close()
      location.hash = 'plan/new'
      break
    case 'replace-draft':
      close()
      return begin(picked.replace)
    case 'attach-new': {
      const data = picked.items
      close()
      return start(data)
    }
    case 'attach-to':
      return attachTo(key)
    case 'archive-tab':
      archived = key === 'archive'
      return plansView()
    case 'load-plans':
      return fetchPlans(true)
    case 'archive':
      return changeArchive(
        results.find((r) => r.id === key),
        !archived,
      )
    case 'restore':
      return changeArchive(record, false)
    case 'discard-local':
      persist(tempKey(record.id), null)
      close()
      break
    case 'save-copy': {
      const { id, ...body } = picked.tmp
      const created = await api('save', body)
      persist(tempKey(id), null)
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
      persist(tempKey(record?.id), null)
      close()
      if (record) return workspace('plan', record.id)
      location.hash = 'plans'
      break
    case 'save':
      if (await saveDraft()) toast('已保存到创作空间')
      break
    case 'export':
      return exportDraft()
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
      return copy($('#sharing input').value)
    case 'publish':
    case 'revoke':
      return changeSharing(act === 'publish')
    case 'copy':
      return copy(lastPrompt)
    case 'download':
      return download(lastPrompt, nameOf(draft))
    case 'drop-image':
      draft.images = draft.images.filter((k) => k !== key)
      markDirty()
      refreshSidebar()
      scheduleTips()
      break
    case 'selector':
      return selector()
    case 'recommend':
      changeAttachment({ methods: [key] })
      refreshSidebar()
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
      return copy(activeRun.result.ideas.find((idea) => idea['编号'].endsWith('-' + key))['制作说明'])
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
  }
}
