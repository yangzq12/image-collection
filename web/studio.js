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
  toast,
  empty,
  options,
  download,
  copy,
  cut,
} from './ui.js'
import { renamePage } from './navigation.js'
import { active, sameBrief, confirmCreation, requestRun } from './writing.js'
import { materialFields, bindMaterials, reloadProducts, focusIntroduction } from './materials.js'
import { paintForm, artThumb, phases } from './artwork.js'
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
  implicitRequest,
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
import { labels, stamp, plansView, leavePlans, listAction, archive, choosePlan } from './plans.js'

migrateDraft()
let record = null,
  draft = null,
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
  const page = revision,
    previous = panel.firstElementChild,
    showing = panel.open,
    route = location.hash
  const result = await api('plans', {})
  if (
    page !== revision ||
    showing !== panel.open ||
    previous !== panel.firstElementChild ||
    route !== location.hash
  )
    return
  const drafts = localDrafts()
  const next = { ...combine({}, items), topic }
  if (!drafts.length && !result.projects.length) {
    close()
    return start(next)
  }
  picked = { items: next }
  choosePlan(result, drafts)
}
async function attachTo(id) {
  const { items } = picked
  const page = revision
  const panelNode = $('.add-list')
  const saved = localId(id) ? null : await api('plan/' + id)
  if (page !== revision || !panelNode?.isConnected || !panel.open) return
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
  main.innerHTML = `<div class="plan-wrap"><h1 class="sr-only">${locked ? '已归档方案' : record ? '编辑方案' : '手动编写方案'}</h1><div class="plan-toolbar">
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
            <textarea name="topic" required maxlength="800" rows="3" placeholder="例如，给这款咖啡做张海报">${e(draft.topic)}</textarea>
          </label>
          ${materialFields(draft)}
          ${
            locked
              ? ''
              : `<div class="brief-foot"><small>素材不会加入图库</small>
            <button type="button" class="btn accent" data-act="generate">${icon('spark')} 生成图片思路</button></div>`
          }
          </div>
          <div id="progress"></div><div id="mobile-references"></div>
          <label>主画面<textarea name="picture" rows="3" maxlength="1000" placeholder="画面里有谁，正在做什么？哪些细节说明了主题？">${e(draft.picture)}</textarea></label>
          <label>主文案<textarea name="line" maxlength="500" rows="${Math.min(8, Math.max(2, draft.line.split('\n').length))}" placeholder="要印在画面上的文字，可换行或留空">${e(draft.line)}</textarea></label>
          <details class="spec" ${draft.design || draft.confirm ? 'open' : ''}>
            <summary>构图、表现与制作核对 ${icon('down', 16)}</summary>
            <label>构图与表现<textarea name="design" maxlength="1800" rows="3" placeholder="视角、位置、色彩、字形与阅读顺序">${e(draft.design)}</textarea></label>
            <label>制作前核对<textarea name="confirm" maxlength="800" rows="2" placeholder="需要确认的产品数据、场地或素材">${e(draft.confirm)}</textarea></label>
          </details>
          ${locked ? '' : `<button type="button" class="btn light from-manual" data-act="paint-draft">${icon('photo', 17)} 用当前画面生图</button>`}
          <div id="saved-images"></div>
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
  bindMaterials(form, draft, (products) => {
    draft.products = products
    markDirty()
  })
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
export function supplement(id, token, questions) {
  if (record?.id !== id || state.view !== 'plan' || record.archived || panel.open) return
  if (dirty || !record.runs.some((run) => run.token === token && run.matches)) {
    toast('当前资料已有修改，请先核对方案。')
    return
  }
  focusIntroduction($('#editor'), questions)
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
    if (revision !== stamp) return
    const missing = err.status === 404
    const local = missing && view === 'plan' && /^[a-f0-9]{32}$/.test(id) && readDraft(id)
    const back = '<a class="btn plain" href="#plans">返回创作空间</a>'
    if (local) {
      picked = { slot: id, edit: local.edit }
      main.innerHTML = empty(
        'edit',
        '仍有未保存的修改',
        '无法打开已保存的版本。可以把这个浏览器里的修改作为独立草稿继续编辑。',
        '<button class="btn accent" data-act="recover-draft">打开本机草稿</button>' + back,
      )
      return
    }
    const message =
      view === 'share'
        ? '分享已取消或链接不完整。请向分享者索取新的链接。'
        : '请用保存时的浏览器打开。查看他人的方案需要对方从「导出与分享」发来的分享链接。'
    main.innerHTML = empty('plan', '没有打开方案', missing ? message : err.message, back)
  }
}
function validateDraft() {
  if ($('#editor')?.dataset.attaching) throw new Error('请等素材处理完成')
  if (!draft?.topic.trim() && (draft?.products.length || draft?.intro.trim())) {
    draft.topic = implicitRequest(draft)
    $('#editor [name=topic]').value = draft.topic
    markDirty()
  }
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
    renderProgress()
    return record
  } catch (err) {
    if (err.code === 'material_missing' && revision === page && slot === key) {
      if (panel.open) close()
      reloadProducts($('#editor'))
    } else if ([404, 409].includes(err.status) && revision === page && slot === key) {
      picked = { tmp: payload(), slot, edit }
      show(`<div class="dialog-bar"><h2 id="panel-name">${err.status === 404 ? '无法访问原方案' : '方案已更新'}</h2>${panelClose}</div><div class="form-pad">
        <p>当前文字仍在这里。可以另存一份，原方案不会被更改。</p>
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
  // 交付说明不含私有照片。即便照片访问已失效，仍能导出当前文字。
  const body = { ...payload(), products: [] }
  show(`<div class="dialog-bar"><h2 id="panel-name">正在检查…</h2>${panelClose}</div>`)
  const loading = panel.firstElementChild
  try {
    let currentOnly = false
    const result = await api('preview', body).catch((err) => {
      if (!body.id || err.status !== 404 || mark !== revision || !loading.isConnected) throw err
      currentOnly = true
      return api('preview', content(body))
    })
    if (mark !== revision || !loading.isConnected || !panel.open) return
    preview = result
    if (currentOnly) {
      delivery(result, draft, { canShare: false })
      toast('无法访问原方案，仅导出当前内容')
    } else showExport()
  } catch (err) {
    if (loading.isConnected) close()
    throw err
  }
}
function showExport() {
  delivery(preview, draft, {
    link: record?.share,
    changed: dirty || record?.share?.revision !== record?.revision,
  })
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

function renderProgress() {
  clearTimeout(pollTimer)
  const el = $('#progress')
  if (!el) return
  const runs = record?.runs || [],
    art = record?.art || []
  const images = $('#saved-images')
  el.hidden = !runs.length
  el.innerHTML = runs
    .map((job) => {
      const used = record.adoption?.token === job.token
      const outdated = !sameBrief(record, job)
      const info = active(job) ? job.phase : job.state === 'done' ? job.count + ' 稿' : ''
      return `<div class="run" data-token="${job.token}">
       <div><b>${e(labels[job.state] || job.state)}${info ? ' · ' + e(info) : ''}</b>
       <small>${used ? '已采用 · ' : ''}${outdated ? '旧需求 · ' : ''}${stamp(job.created * 1000)}</small>
       ${job.adjustment != null ? `<small>${e(cut(job.adjustment || '换个思路', 24))}</small>` : ''}
       ${job.error ? `<small class="error">${e(job.error)}</small>` : ''}</div>
       <button type="button" class="text-link" data-act="read-run" data-key="${job.token}">${active(job) ? '查看进度' : '查看过程'} ${icon('right', 15)}</button>
     </div>`
    })
    .join('')
  images.hidden = !art.length
  images.innerHTML = art.length
    ? `<h3>方案图片</h3><div class="saved-art">${art
        .map(
          (a) =>
            `<button type="button" data-act="open-art" data-key="${a.token}">${a.ready ? artThumb(a) : icon('photo', 22)}
       <span>${a.ready ? (a.number ? '方向 ' + a.number : '手稿') : e(phases[a.phase])}</span></button>`,
        )
        .join('')}</div>`
    : ''
  const generate = $('[data-act=generate]', main)
  if (generate) generate.disabled = runs.some(active)
  const paint = $('[data-act=paint-draft]', main)
  if (paint) paint.disabled = art.some(active)
  if (runs.some(active) || art.some(active)) {
    const key = record.id
    const update = async () => {
      if (record?.id !== key) return
      try {
        const saved = await api('plan/' + key)
        if (record?.id !== key) return
        record.runs = saved.runs
        record.art = saved.art
        renderProgress()
      } catch {
        pollTimer = setTimeout(update, 4500)
      }
    }
    pollTimer = setTimeout(update, 2400)
  }
}
async function confirmRun() {
  validateDraft()
  const page = revision
  await refresh()
  if (page !== revision || panel.open) return
  if (record?.runs?.some(active)) throw new Error('这份方案正在写作，请先查看进度')
  const inactive = draft.methods.find((k) => state.named.get(k)?.status !== '在用')
  if (inactive) {
    refreshSidebar()
    $('.chosen-method')?.focus()
    throw new Error('请先移除已暂停的方法「' + (state.named.get(inactive)?.name || inactive) + '」')
  }
  confirmCreation(draft)
}
async function sendRun(form) {
  const page = revision
  const p = dirty || !record ? await saveDraft() : record
  if (!p || !form.isConnected || !panel.open || page !== revision) return
  const task = await requestRun(form, p)
  if (record?.id !== p.id || page !== revision) return
  if (form.isConnected) close()
  location.hash = 'journey/' + p.id + '/' + task.token
}
function showRun(navigate, token, art = null) {
  if (dirty) throw new Error('请先保存编辑内容，再查看创作过程')
  if (!record) return
  return navigate(
    'journey/' + record.id + '/' + token,
    art ? { image: art.token, selected: art.number } : undefined,
  )
}
export async function planSubmit(form) {
  if (form.id === 'generate-form') return sendRun(form)
  if (form.id === 'editor' && (await saveDraft())) toast('已保存')
}

export async function planAction(btn, navigate) {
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
    case 'recover-draft': {
      const { slot, edit } = picked
      const local = readDraft(slot)
      if (!local || local.edit !== edit) throw new Error('草稿已在别处更新，请重新打开')
      const key = newId()
      const { safe } = writeDraft(key, content(local))
      if (safe) forgetDraft(slot, edit)
      location.hash = 'plan/' + key
      break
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
      return confirmRun()
    case 'read-run':
      return showRun(navigate, key)
    case 'open-art': {
      const art = record.art.find((a) => a.token === key)
      return showRun(navigate, art.source || 'manual', art)
    }
    case 'paint-draft': {
      if (!draft.picture.trim()) {
        $('#editor [name=picture]').focus()
        throw new Error('请先填写主画面，或选择生成图片思路')
      }
      const p = await saveDraft()
      if (p && record?.id === p.id && !dirty) paintForm(p)
      return
    }
    default:
      return listAction(btn.dataset)
  }
}
