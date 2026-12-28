import {
  $,
  $$,
  main,
  icon,
  media,
  escape as e,
  api,
  empty,
  toast,
  state,
  saved,
  show,
  close,
  panelClose,
} from './ui.js'
import { projectStatus, projectFacts, followProgress } from './writing.js'
import { here, remember } from './navigation.js'
import { nameOf, readDraft, localDrafts, forgetDraft, entry } from './drafts.js'

export const stamp = (n) =>
  new Date(n).toLocaleString('zh-CN', {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  })
export { labels } from './writing.js'
let stopProgress
let query = '',
  archived = false,
  results = [],
  timer,
  seq = 0

export function leavePlans() {
  stopProgress?.()
  seq++
  clearTimeout(timer)
  document.body.classList.remove('first-plan')
}

function searchBox(id, value = '', hidden = false) {
  const hint = id === 'plans-query' ? '搜方案、草稿、文案或画面' : '搜索方案和草稿'
  return `<div class="search-box" ${hidden ? 'hidden' : ''}>${icon('search', 20)}
    <input id="${id}" maxlength="200" type="search" placeholder="${hint}" value="${e(value)}" aria-label="${hint}"></div>`
}

function onSearch(field, change) {
  field.oninput = (ev) => {
    if (!ev.isComposing) change()
  }
  field.oncompositionend = change
}

export function choosePlan(data, drafts) {
  const searchable = !!data.more || data.projects.length + drafts.length > 6
  show(`<div class="dialog-bar"><h2 id="panel-name">加入方案</h2>${panelClose}</div>
  <div class="form-pad add-list">
    <button class="btn light" data-act="attach-new">${icon('plus')} 新建方案</button>
    ${searchable ? searchBox('destination-query') : ''}
    <div id="destinations"></div>
    <button type="button" class="text-link" id="older-plans" hidden>加载更多</button>
  </div>`)
  const field = $('#destination-query'),
    holder = $('#destinations'),
    more = $('#older-plans')
  let pending,
    debounce,
    offset = 0
  const choice = (item) => {
    const p = item.key ? item : readDraft(item.id) || item
    const label = nameOf(p)
    return `<button type="button" class="choose-item" data-act="attach-to" title="${e(label)}" data-key="${item.key || item.id}">${icon(item.key ? 'edit' : 'plan')}
       <span><b>${e(label)}</b><small>${e(projectFacts(p))}${p !== item ? ' · 有本机修改' : ''}</small></span>${icon('right', 16)}</button>`
  }
  const group = (name, items) =>
    items.length
      ? `<span class="muted">${name}</span><div class="choices">${items.map(choice).join('')}</div>`
      : ''
  function render(result, local, append = false) {
    if (append) {
      const list = $('.choices:last-child', holder)
      list.insertAdjacentHTML('beforeend', result.projects.map(choice).join(''))
      list.children[offset]?.focus()
    } else {
      holder.innerHTML =
        group('本机草稿', local) + group('已保存', result.projects) ||
        '<p role="status" class="muted">没有相关方案，试试其他关键词。</p>'
    }
    offset = (append ? offset : 0) + result.projects.length
    more.hidden = !result.more
    more.disabled = false
  }
  async function load(append = false) {
    if (!holder.isConnected) return
    pending?.abort()
    pending = new AbortController()
    const { signal } = pending
    const q = field.value.trim()
    more.disabled = true
    try {
      const result = await api('plans', { query: q, offset: append ? offset : 0 }, signal)
      if (!signal.aborted && holder.isConnected) render(result, localDrafts(q), append)
    } catch (err) {
      if (signal.aborted || !holder.isConnected) return
      more.disabled = false
      if (!append)
        holder.innerHTML =
          '<p role="status" class="muted">暂时无法读取已保存的方案</p><button type="button" class="text-link">重试</button>'
      if (!append) $('button', holder).onclick = () => load()
      toast(err.message)
    }
  }
  if (field)
    onSearch(field, () => {
      clearTimeout(debounce)
      pending?.abort()
      more.hidden = true
      holder.innerHTML = '<span class="muted">正在查找…</span>'
      debounce = setTimeout(() => load(), 180)
    })
  more.onclick = () => load(true)
  render(data, drafts)
}

export function plansView() {
  const last = here().browse
  archived = !!last?.archived
  query = last?.query || ''
  results = []
  main.innerHTML = `<section class="explore-head projects-head">
    <div class="explore-title"><h1>创作空间</h1></div>
    ${searchBox('plans-query', query, true)}
  </section>
  <div class="toolbar project-switch" hidden>
    <div class="chips">
      <button class="chip" data-act="archive-tab" data-key="open">我的方案</button>
      <button class="chip" data-act="archive-tab" data-key="archive">已归档</button>
    </div>
  </div>
  <section id="scratch" hidden aria-label="本机草稿"></section>
  <div id="plan-list"><div class="loading">正在打开方案…</div></div>
  <div id="list-end" class="page-end"></div>
  <p class="privacy-tip" hidden>方案跟随当前浏览器。只有主动分享的版本能通过链接查看。</p>`
  const field = $('#plans-query')
  const input = () => {
    query = field.value.trim()
    clearTimeout(timer)
    seq++
    timer = setTimeout(() => fetchPlans().catch((err) => toast(err.message)), 180)
  }
  onSearch(field, input)
  return fetchPlans(false, last?.count)
}
function showDrafts(rows) {
  const holder = $('#scratch')
  holder.hidden = !rows.length
  holder.innerHTML = rows.length
    ? `<h2>本机草稿 <small>${rows.length}</small></h2>
    ${rows
      .map(
        (p) => `<article class="local-draft">
      <a href="#plan/${p.key}">${icon('edit', 18)}<span><b>${e(nameOf(p))}</b>
      <small>${e(projectFacts(p))}${p.touched ? ' · ' + stamp(p.touched) : ''}</small></span></a>
      <button class="subtle" data-act="remove-draft" data-key="${p.key}" data-edit="${e(p.edit)}" aria-label="清除草稿，${e(nameOf(p))}">清除</button>
    </article>`,
      )
      .join('')}`
    : ''
}
function foundIdea(p) {
  const hit = p.ideaMatch
  if (!hit) return ''
  return `<a class="idea-match" href="#journey/${p.id}/${hit.token}/${hit.number}">
    <span>方向 ${hit.number} · ${e(hit.field)} ${icon('right', 14)}</span>
    <small>${e(hit.before)}<mark>${e(hit.term)}</mark>${e(hit.after)}</small>
  </a>`
}
function concept(quote) {
  if (!quote?.text) return icon('plan', 32)
  const source = quote.number ? '方向 ' + quote.number : '手稿'
  return `<span class="concept"><small>${e(source)} · ${e(quote.field)}</small><b>${e(quote.text)}</b></span>`
}
function card(p) {
  const local = readDraft(p.id)
  const current = local && !p.archived && local.revision === p.revision ? local : null
  const cover = !current || current.images[0] === p.cover?.id ? p.cover : null
  const text = current || p
  const subject = nameOf(text)
  const quote = current
    ? { text: current.line || current.picture, field: current.line ? '主文案' : '画面构想' }
    : p.quote
  const detail = text.picture && (!quote?.text || !text.picture.startsWith(quote.text)) ? text.picture : ''
  const note = text.title ? detail || text.topic : detail && text.topic ? detail : ''
  const status = local ? '有本机修改' : projectStatus(p)
  const route = !p.archived && !current && (p.state || p.painting) ? 'journey' : 'plan'
  const product = current ? current.products?.[0] : p.product
  const photo = !current && p.art ? '/api/art/' + p.art : product ? '/api/material/' + product : null
  const shared = p.shared
    ? `<span class="share-state">${icon('link', 14)}${p.shared === p.revision && !local ? '已分享' : '已分享旧版'}</span>`
    : ''
  return `<article class="plan-card">
    <a href="#${route}/${p.id}">
      <div class="plan-cover" ${current ? '' : `data-progress-cover="${p.id}"`}>${photo ? `<img loading="lazy" src="${e(photo)}" alt="">` : cover ? media(cover) : concept(quote)}</div>
      <div class="plan-line"><span ${local ? '' : `data-progress="${p.id}"`}>${status}</span>${shared}<small>${stamp(current?.touched || p.updated)}</small></div>
      <h3>${e(subject)}</h3>${note ? `<p>${e(note)}</p>` : ''}</a>
    ${foundIdea(p)}
    <footer><span ${current ? '' : `data-project-facts="${p.id}"`}>${e(projectFacts(text))}</span>
      <button class="subtle" data-act="archive" data-key="${p.id}">${icon(archived ? 'back' : 'archive', 15)}${archived ? '恢复' : '归档'}</button></footer></article>`
}
function initialView() {
  const favorites = saved('image').length || saved('method').length
  return empty(
    'plan',
    '开始第一份方案',
    '写下需求或放张照片，看图片思路如何变成成图。',
    `<div class="first-actions"><a href="#create" class="btn accent">${icon('spark', 16)} 开始创作</a><button class="btn plain" data-act="first-plan">手动编写</button>
   ${favorites ? '<a class="btn plain" href="#saved">从收藏选用</a>' : ''}</div>`,
  )
}
async function fetchPlans(append = false, target = 0) {
  stopProgress?.()
  const request = ++seq
  let data
  const batch = append ? [...results] : []
  try {
    // 从编辑器返回时取回之前读到的位置，再一次绘制，避免列表先缩短后变长。
    do {
      data = await api('plans', { query, archived, includeIdeas: true, offset: batch.length })
      if (request !== seq || !$('#plan-list')) return
      batch.push(...data.projects)
    } while (data.more && data.projects.length && batch.length < target)
  } catch (error) {
    if (request !== seq || !$('#plan-list')) return
    showDrafts(localDrafts(query, true))
    $('#plan-list').innerHTML = empty(
      'plan',
      '暂时无法读取已保存的方案',
      error.message,
      '<button class="btn plain" data-act="retry-plans">重试</button>',
    )
    $('#list-end').innerHTML = ''
    return
  }
  if (!data.archived && archived) {
    archived = false
    return fetchPlans()
  }
  results = batch
  remember({ query, archived, count: results.length })
  const listed = new Set(results.map((item) => item.id))
  const all = localDrafts('', true)
  const rows = archived ? [] : (query ? localDrafts(query, true) : all).filter((item) => !listed.has(item.key))
  showDrafts(rows)
  const total = data.open + data.archived + all.length
  const first = !total && !query
  document.body.classList.toggle('first-plan', first)
  $('.projects-head .search-box').hidden = !query && !data.open && !data.archived && all.length <= 1
  $('.project-switch').hidden = !data.archived
  for (const b of $$('.project-switch button'))
    b.setAttribute('aria-pressed', String(archived === (b.dataset.key === 'archive')))
  const list = $('#plan-list')
  list.innerHTML = results.length
    ? `${rows.length ? '<h2>已保存</h2>' : ''}<div class="plan-grid">${results.map(card).join('')}</div>`
    : rows.length
      ? ''
      : first
        ? initialView()
        : query
          ? empty(
              'search',
              '没有相关方案',
              '换个词，或清除搜索。',
              '<button class="btn plain" data-act="reset-plans">清除搜索</button>',
            )
          : empty('archive', '没有使用中的方案', '归档的方案可以随时恢复。')
  $('#list-end').innerHTML = data.more
    ? '<button class="btn plain" data-act="load-plans">加载更多</button>'
    : ''
  $('.privacy-tip').hidden = false
  stopProgress = followProgress(results, list)
}
export async function archive(p, to) {
  if (!p) return
  const local = readDraft(p.id)
  if (to && local) throw new Error('这份方案还有本机修改，请打开后保存或放弃修改再归档')
  if (to && p.shared && !confirm('归档后，现有分享链接会失效。仍要归档这份方案吗？')) return
  const page = seq
  await api('archive', { ...entry(p), archived: to, shared: p.shared ?? null })
  if (page !== seq) return
  toast(to ? '已移到归档' : '已恢复方案')
  if (state.view === 'plans') await fetchPlans(false, results.length)
  return true
}
export function listAction({ act, key, edit }) {
  switch (act) {
    case 'archive-tab':
      archived = key === 'archive'
      return fetchPlans()
    case 'load-plans':
      return fetchPlans(true)
    case 'archive':
      return archive(
        results.find((p) => p.id === key),
        !archived,
      )
    case 'retry-plans':
      return fetchPlans()
    case 'reset-plans':
      query = ''
      $('#plans-query').value = ''
      return fetchPlans()
    case 'remove-draft': {
      const item = readDraft(key)
      if (!item || item.edit !== edit) return fetchPlans()
      show(`<div class="dialog-bar"><h2 id="panel-name">清除这份草稿？</h2>${panelClose}</div>
        <div class="form-pad"><p class="prose">${e(nameOf(item))}</p>
          <div class="dialog-foot"><button class="btn plain" data-act="close">保留</button>
          <button class="btn accent" data-act="delete-draft" data-key="${e(key)}" data-edit="${e(edit)}">清除草稿</button></div>
        </div>`)
      return
    }
    case 'delete-draft':
      forgetDraft(key, edit)
      close()
      return fetchPlans(false, results.length)
  }
}
window.addEventListener('storage', (ev) => {
  if (state.view === 'plans' && ev.key?.startsWith('ic.draft.')) {
    clearTimeout(timer)
    timer = setTimeout(() => fetchPlans(false, results.length).catch((err) => toast(err.message)), 260)
  }
})
