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
import { nameOf, readDraft, localDrafts, forgetDraft, entry } from './drafts.js'

export const stamp = (n) =>
  new Date(n).toLocaleString('zh-CN', {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  })
export const labels = {
  done: '已交稿',
  failed: '未完成',
  queued: '排队中',
  running: '创作中',
  stopped: '已停止',
  stopping: '正在停止',
}
let query = '',
  archived = false,
  results = [],
  timer,
  seq = 0

export function leavePlans() {
  seq++
  clearTimeout(timer)
  document.body.classList.remove('first-plan')
}
export function plansView() {
  main.innerHTML = `<section class="explore-head projects-head">
    <div class="explore-title"><h1>创作空间</h1></div>
    <div class="search-box" hidden>${icon('search', 20)}
      <input id="plans-query" maxlength="200" type="search" placeholder="搜索方案和草稿" value="${e(query)}" aria-label="搜索方案和草稿"></div>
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
  field.oninput = (ev) => {
    if (!ev.isComposing) input()
  }
  field.oncompositionend = input
  return fetchPlans()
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
      <small>${p.images.length} 张参考 · ${p.methods.length} 种方法${p.touched ? ' · ' + stamp(p.touched) : ''}</small></span></a>
      <button class="subtle" data-act="remove-draft" data-key="${p.key}" data-edit="${e(p.edit)}" aria-label="清除草稿，${e(nameOf(p))}">清除</button>
    </article>`,
      )
      .join('')}`
    : ''
}
function card(p) {
  const here = readDraft(p.id)
  const subject = nameOf(p)
  const note = p.title ? p.picture || p.topic : p.picture && p.topic ? p.picture : ''
  const status = here ? '有本机修改' : labels[p.state] || (p.picture ? '已写画面' : '待完善')
  const shared = p.shared
    ? `<span class="share-state">${icon('link', 14)}${p.shared === p.revision && !here ? '已分享' : '已分享旧版'}</span>`
    : ''
  return `<article class="plan-card">
    <a href="#plan/${p.id}">
      <div class="plan-cover">${p.cover ? media(p.cover) : icon('plan', 32)}</div>
      <div class="plan-line"><span>${status}</span>${shared}<small>${stamp(p.updated)}</small></div>
      <h3>${e(subject)}</h3>${note ? `<p>${e(note)}</p>` : ''}</a>
    <footer><span>${p.images} 张参考 · ${p.methods} 种方法</span>
      <button class="subtle" data-act="archive" data-key="${p.id}">${icon(archived ? 'back' : 'archive', 15)}${archived ? '恢复' : '归档'}</button></footer></article>`
}
function initialView() {
  const favorites = saved('image').length || saved('method').length
  return empty(
    'plan',
    '开始第一份方案',
    '写下需求，选几张参考图，整理成可分享的制作说明。',
    `<div class="first-actions"><button class="btn accent" data-act="first-plan">${icon('plus', 16)} 新建方案</button>
   ${favorites ? '<a class="btn plain" href="#saved">从收藏选用</a>' : ''}</div>`,
  )
}
async function fetchPlans(append = false) {
  const request = ++seq
  let data
  try {
    data = await api('plans', { query, archived, offset: append ? results.length : 0 })
  } catch (error) {
    if (request !== seq || !$('#plan-list')) return
    showDrafts(localDrafts(query))
    $('#plan-list').innerHTML = empty(
      'plan',
      '暂时无法读取已保存的方案',
      error.message,
      '<button class="btn plain" data-act="retry-plans">重试</button>',
    )
    $('#list-end').innerHTML = ''
    return
  }
  if (request !== seq || !$('#plan-list')) return
  if (!data.archived && archived) {
    archived = false
    return fetchPlans()
  }
  results = append ? results.concat(data.projects) : data.projects
  const all = localDrafts(),
    rows = archived ? [] : query ? localDrafts(query) : all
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
  if (state.view === 'plans') await fetchPlans()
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
      return fetchPlans()
  }
}
window.addEventListener('storage', (ev) => {
  if (state.view === 'plans' && ev.key?.startsWith('ic.draft.')) {
    clearTimeout(timer)
    timer = setTimeout(() => fetchPlans().catch((err) => toast(err.message)), 260)
  }
})
