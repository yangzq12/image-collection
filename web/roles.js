// 「岗位设计」读取当前模板。「本次执行」只读取已归档的派工及答复，绝不把两者互相替代。
import { $, escape as e, show, panel, panelClose, state, icon, api, options, toast, main, empty } from './ui.js'
import {
  nativeBlock,
  requestSummary,
  requestText,
  refs,
  outputPhoto,
  nativeHint,
  asFile,
  pretty,
} from './exchange.js'

import { renamePage } from './navigation.js'

const icons = ['search', 'spark', 'check', 'columns', 'grid', 'photo']
const describe = {
  intake: '提取已知事实和待确认事项',
  sources: '查找案例与可借鉴的方法',
  read: '识别需求，决定怎样分工',
  blind: '只读画面，复述看懂的意思',
  gate: '核验需求、事实与读者理解',
  fix: '修正误读，尽量保留原意',
  rank: '隐去作者，比较各稿的长处',
  compose: '写成提示词，标明参考图用途',
  paint: '按提示词和参考图出图',
  proof: '对照成图，检查外观与文字',
}
const status = {
  running: '执行中',
  done: '已完成',
  invalid: '格式未通过',
  rejected: '退回修正',
  interrupted: '已中断',
  failed: '未通过',
  stopped: '已停止',
}
const names = {
  subject: '主体',
  facts: '已知事实',
  visible: '从照片看见',
  unknown: '待确认',
  direction: '初步建议',
  search: '检索词',
  kind: '类型',
  use: '用途',
  audience: '受众',
  message: '传达的信息',
  hard: '设计难点',
  plain: '直接说明',
  fit: '岗位匹配',
  post: '岗位',
  score: '匹配分',
  why: '依据',
  ideas: '创意稿',
  path: '方向',
  ok: '成立',
  item: '采用方法',
  basis: '判断依据',
  confirm: '发布前核对',
  truth: '切入点',
  picture: '画面',
  line: '画面文案',
  needs: '点名的岗位',
  reason: '未采用原因',
  evidence: '可见依据',
  clear: '表达清晰',
  rows: '逐稿核对',
  no: '方向',
  on_topic: '切题',
  factual: '事实有据',
  readable: '能读懂',
  core: '原创意核心',
  self_contained: '画面独立成立',
  same_core: '核心保留',
  principle_ok: '方法适用',
  principle_why: '方法依据',
  note: '修改说明',
  slots: '制作决定',
  design: '具体做法',
  order: '优选顺序',
  letter: '匿名稿号',
  craft: '专业处理',
  interest: '吸引力',
  difference: '区别',
  ratio: '画幅',
  medium: '媒介',
  layout: '构图与空间',
  view: '视角与焦点',
  setting: '场景与细节',
  light: '光线、色彩与材质',
  typography: '文字版式',
  avoid: '特别避免',
  references: '逐图用途',
  additional: '附加文字',
  kept: '保留的特点',
  concerns: '值得复查',
  copy: '图上文字',
  next: '下一步建议',
  intake: '资料整理',
  images: '所选案例',
  sources: '案例',
  suggested: '推荐方法',
  selected: '用户选择',
  title: '标题',
  id: '编号',
  clue: '观察',
  methods: '关联方法',
}
let page, sheet

function indexRoles(data) {
  return new Map(data.groups.flatMap((g, i) => g.roles.map((r) => [r.id, { ...r, group: g.name, section: i }])))
}
function stats(data) {
  return `<div class="roster-stats"><span>${data.agents} 个智能体岗位</span><span>${data.programs} 个检索程序</span><span>${data.methods} 条在用方法</span></div>`
}
function board(data, calls, small = false) {
  return `<div class="role-board ${small ? 'role-board-small' : ''}">${data.groups
    .map(
      (g, n) => `
    <section class="role-band layer-${n}"><div class="role-stage">
      <span>${icon(icons[n], 18)}</span>${small ? `<h3>${e(g.name)}</h3>` : `<h2>${e(g.name)}</h2>`}<small>${g.roles.length}</small></div>
      <div class="role-list">${g.roles
        .map((r) => {
          const count = calls?.filter((c) => c.role === r.id).length
          return `<button class="role-cell" type="button" data-act="role-design" data-key="${r.id}">
          <span><b>${e(r.name)}</b>${r.layer ? `<small>${r.id}</small>` : ''}${icon('right', 14)}</span>
          <span>${e(describe[r.id] || r.job)}</span>
          ${calls ? `<span class="role-count${count ? ' called' : ''}">${count ? '本次 ' + count + ' 条记录' : '本次未记录'}</span>` : r.count ? `<small>${r.count} 条方法</small>` : ''}
        </button>`
        })
        .join('')}</div>
    </section>`,
    )
    .join('')}</div>`
}

export async function rosterPage() {
  const id = (page = {})
  main.innerHTML = '<div class="loading">正在读取创作岗位…</div>'
  try {
    const data = await api('roles')
    if (page !== id || state.view !== 'roles') return
    id.data = data
    main.innerHTML = `<div class="roster-page">
      <div class="roster-top">
        <div><h1>岗位总览</h1><p>从接收资料到成图校对，按题目分工。点开岗位查看提示词、工具和设计方法。</p>${stats(data)}</div>
        <div class="roster-jump">${state.info.example || state.info.bookExample ? `<a class="btn plain" href="${state.info.example ? '#example' : '#example/book'}">看一次实际分工</a>` : ''}
          <a class="btn accent" href="#create">开始创作 ${icon('next', 16)}</a></div>
      </div>${board(data)}
      <p class="roster-note">创意、元素和表现三层共有 16 个专业岗位。只需查阅或操作的题目可直接走图形标注和构图版式，省去创意发散。</p>
    </div>`
  } catch (err) {
    if (page === id && state.view === 'roles')
      main.innerHTML = empty(
        'grid',
        '岗位信息暂时无法加载',
        err.message,
        '<button class="btn plain" type="button" data-act="role-reload">重新加载</button>',
      )
  }
}

function titleBar(title, back = '') {
  return `<div class="dialog-bar inspector-bar">
    ${back ? `<button type="button" class="subtle back-team" data-act="role-${back}">${icon('back', 16)}${back === 'logs' ? '本次记录' : '岗位总览'}</button>` : ''}
    <h2 id="panel-name">${e(title)}</h2>${panelClose}</div>`
}
const mount = (s, html, cls = '') => {
  if (s !== sheet) return
  show(html, 'team-sheet ' + cls)
}
const waiting = (s, title) => {
  mount(s, titleBar(title) + '<p role="status" class="loading">正在整理资料…</p>')
  return $('#panel-name', panel)
}
const live = (s, node) => s === sheet && panel.open && node.isConnected
const pill = (label, act, on = false, key = '') =>
  `<button type="button" class="role-pill" data-act="role-${act}" data-key="${e(key)}" aria-pressed="${on}">${e(label)}</button>`

function overview(s, logs) {
  s.origin = logs ? 'logs' : 'all'
  const controls = logs
    ? `<div class="record-tools">
      ${!s.m.demo && (s.calls.some((c) => c.state === 'running') || [s.m.job, s.m.art].some((t) => ['running', 'queued', 'stopping'].includes(t?.state))) ? '<button class="text-link" type="button" data-act="role-refresh">刷新记录</button>' : ''}
      ${
        s.calls.length
          ? `<button class="subtle" type="button" data-act="role-export" title="仅下载全部记录的 JSON">仅 JSON</button>
      <button class="text-link" type="button" data-act="role-archive">${icon('download', 16)}下载完整记录</button>`
          : ''
      }
    </div>`
    : ''
  const menu = `<div class="role-menu">
    <div>${pill('岗位总览', 'all', !logs)}${pill('本次记录 · ' + s.calls.length, 'logs', logs)}</div>
    ${controls}
    </div>`
  const header = titleBar('创作团队')
  const content = logs ? ledger(s) : `${stats(s.data)}${board(s.data, s.calls, true)}`
  mount(s, `${header}<div class="team-contents">${menu}${content}</div>`, 'team-overview')
}

function version(s, call) {
  if (!call.art) return ''
  const list = s.images.filter((i) => i.number === call.path)
  const i = list.findIndex((a) => a.token === call.art)
  return list.length > 1 && i >= 0 ? '第 ' + (i + 1) + ' 版' : ''
}
function tag(s, call) {
  const path = call.path
    ? '方向 ' + call.path
    : call.mapping?.directions?.length
      ? '方向 ' + call.mapping.directions.join('、')
      : ''
  return [
    path,
    version(s, call),
    call.pass > 1 ? '第 ' + call.pass + ' 轮' : '',
    call.repair ? '修正交稿' : call.attempt > 1 ? '第 ' + call.attempt + ' 次' : '',
  ]
    .filter(Boolean)
    .join(' · ')
}
function elapsed(call) {
  if (!call.started || !call.finished) return ''
  const v = call.finished - call.started
  return v < 1000 ? Math.max(0, v) + ' ms' : (v / 1000).toFixed(1) + ' 秒'
}
function badge(c) {
  return `<span class="run-badge ${c.state === 'done' ? 'completed' : c.state === 'running' ? 'working' : 'returned'}">${e(status[c.state] || '未完成')}</span>`
}
function ledger(s) {
  if (!s.calls.length) return `<p class="team-note">还没有可查看的执行记录。旧版方案仅保留当时归档的资料。</p>`
  const participants = new Set(s.calls.filter((c) => c.role !== 'sources').map((c) => c.role))
  return `<p class="team-note">本次涉及 ${participants.size} 个智能体岗位。并行交付、修正和校对分别列出。完整记录含原文与收发的图片，解压后打开 index.html 查看。</p>
    <div class="run-list">${s.calls
      .map(
        (c, i) => `<button type="button" data-act="role-log" data-key="${i}">
      <small>${String(i + 1).padStart(2, '0')}</small><b>${e(c.title)}</b>
      <span>${e(tag(s, c) || (c.kind === 'program' ? '站内检索' : c.stage))}</span>
      <small>${e(elapsed(c))}</small>${badge(c)}${icon('right', 16)}</button>`,
      )
      .join('')}</div>`
}

export async function openTeam(m, view = 'all', key = '', path = m.selected, art = m.art?.token) {
  const s = (sheet = { m, origin: view === 'all' ? 'all' : 'logs', calls: [], images: [], path, art })
  const node = waiting(s, '创作团队')
  try {
    const [data, records] = await Promise.all([
      api('roles'),
      m.demo
        ? api('example/' + (m.book ? 'book' : 'case') + '-log.json')
        : api('traces', { id: m.record.id, source: m.job?.token || '' }),
    ])
    if (!live(s, node)) return
    Object.assign(s, { data, roles: indexRoles(data), calls: records.calls, images: records.images })
    if (!key) return overview(s, view === 'logs')
    return select(s, key, view)
  } catch (err) {
    if (live(s, node)) mount(s, titleBar('创作团队') + `<div class="team-contents">${e(err.message)}</div>`)
  }
}
function preferred(s, key) {
  const entries = s.calls.filter((c) => c.role === key)
  const relevant = (c) =>
    c.path ? c.path === s.path : !c.mapping?.directions?.length || c.mapping.directions.includes(s.path)
  return (
    entries.findLast((c) => relevant(c) && (!c.art || c.art === s.art)) ||
    entries.findLast(relevant) ||
    entries.at(-1)
  )
}

async function select(s, key, tab = 'design', call = preferred(s, key)) {
  if (!s.roles.has(key)) return toast('岗位尚未登记')
  const node = waiting(s, s.roles.get(key).name)
  s.key = key
  s.call = call
  s.tab = call ? tab : 'design'
  try {
    if (s.design?.role.id !== key) s.design = await api('role/' + encodeURIComponent(key))
    if (!live(s, node)) return
    display(s)
  } catch (err) {
    if (!live(s, node)) return
    if (call) {
      s.design = null
      s.tab = 'run'
      display(s)
    } else mount(s, titleBar('岗位设计', s.origin) + `<p class="team-contents">${e(err.message)}</p>`)
  }
}

function attribute(name, value) {
  return value ? `<div class="role-attribute"><b>${e(name)}</b><p>${e(value)}</p></div>` : ''
}

function roleName(s, id) {
  return id === 'X' ? '直接说明' : s.roles.get(id)?.name
}
function skills(design) {
  if (!design.cards.length) return ''
  const usage =
    design.role.layer === '创意' && design.role.id !== 'D2'
      ? '创意提案时只提供候选方法的原理和提问。'
      : '派工时提供候选方法的原理、提问、做法、适用条件和最多两个例子。'
  return `<h3>岗位方法 <small>${design.cards.length} 条</small></h3>
    <p class="team-note">${usage}实际传入哪些方法见本次输入，最终取舍见输出的「采用方法」字段。</p>
    <div class="role-cards">${design.cards
      .map(
        (
          m,
        ) => `<details><summary><small>${e(m.id)}</small><b>${e(m.name)}</b><span>${e(m.status)}</span>${icon('down', 14)}</summary><div>
      ${attribute('原理', m.why)}${attribute('先问', m.check)}${attribute('做法', m.how)}${attribute('适用', m.when)}${attribute('慎用', m.not_when)}
      ${(m.examples || []).map((row) => attribute(row.subject || '示例', [row.say, row.see].filter(Boolean).join(' → '))).join('')}</div></details>`,
      )
      .join('')}</div>`
}
function taskTemplate(design, i) {
  const sample = design.variants[i],
    { role } = design
  const native = sample.request
  const schema = native['turn/start']?.outputSchema
  const fields = schema ? Object.keys(schema.properties) : []
  const policy = sample.policy
  const tools = policy.tools.join('、') || '无'
  return `<h3>工具与技能</h3>
    ${attribute('可用工具', role.kind === 'program' ? '站内案例检索与方法匹配 · ' + tools : tools)}
    ${attribute('外部 Skills', policy.skills.join('、') || '未挂载')}
    ${role.kind === 'program' ? '' : attribute('运行方式', '独立临时会话，使用已登录的 Codex 客户端。关闭命令执行、联网搜索、MCP 与插件。') + requestSummary(policy, state.info.model)}
    ${
      role.kind === 'program'
        ? nativeBlock({ input: sample.request, output: sample.output }, '程序输入与输出')
        : `
    <h3>提示词与交付格式</h3>
    <p class="team-note">由当前派工代码生成。〈 〉里的内容、示例画幅和候选方法会按任务替换。${role.id === 'proof' ? '最后一张附件为待核对的成图。' : ''}</p>
    ${design.variants.length > 1 ? `<div class="role-modes">${design.variants.map((v, n) => pill(v.label, 'mode', n === i, n)).join('')}</div>` : ''}
    ${requestText(native)}
    ${sample.repair ? `<div class="request-words"><h4>重交时追加</h4><p>${e(sample.repair.trim())}</p></div>` : ''}
    ${fields.length ? `<div class="contract-fields">${fields.map((k) => `<span>${e(names[k] || k)} <code>${e(k)}</code></span>`).join('')}</div>` : ''}
    <details class="expander"><summary>完整请求模板与输出约束 ${icon('down', 15)}</summary>
      ${nativeBlock(native, '请求模板') + nativeBlock(policy, '运行配置')}</details>`
    }`
}

function blueprint(s) {
  const design = s.design,
    r = design.role
  return `<div class="role-design"><div class="role-flow">
      <div><b>接收</b><p>${e(r.input)}</p></div>${icon('next', 18)}
      <div><b>交付</b><p>${e(r.output)}</p></div>
      </div>
      ${attribute('何时参与', r.route)}${attribute('如何判断', r.how)}${attribute('切入方式', r.seat)}
      <div class="design-actions"><button type="button" class="text-link" data-act="copy-link" data-key="roles/${r.id}">${icon('link', 15)}复制岗位链接</button>
        <button type="button" class="subtle" data-act="role-download">${icon('download', 15)}下载岗位设计</button></div>
      <div id="role-template">${taskTemplate(design, 0)}</div>
      ${skills(design)}
      ${
        design.links.length
          ? `<details class="expander"><summary>关联的专业岗位 · ${design.links.length} ${icon('down', 15)}</summary>
        <p class="team-note">连线只提供历史配合信息。没有被点名的岗位不会因此自动参加。</p>
        <ul class="role-links">${design.links.map((pair) => `<li>${e(roleName(s, pair.from) || pair.from)} → ${e(roleName(s, pair.to) || pair.to)} <small>样本 ${pair.prior}</small></li>`).join('')}</ul></details>`
          : ''
      }
    </div>`
}

function readable(s, data, field = '') {
  if (data == null || data === '') return '<span class="unfilled">空</span>'
  if (typeof data === 'boolean') return data ? '是' : '否'
  if (typeof data !== 'object') {
    // 方法名来自该次执行快照，避免用新版方法替换旧记录。
    const label =
      field === 'post'
        ? roleName(s, data)
        : field === 'item'
          ? s.call.methods.find((m) => m.id === data)?.name
          : ''
    return label ? `${e(label)} <small>${e(data)}</small>` : e(data)
  }
  if (!Object.keys(data).length) return '<span class="unfilled">无</span>'
  if (Array.isArray(data)) {
    return `<ol class="read-items">${data.map((row) => `<li>${readable(s, row, field)}</li>`).join('')}</ol>`
  }
  return `<dl class="read-fields${field ? ' sub' : ''}">${Object.entries(data)
    .map(
      ([k, v]) =>
        `<div><dt>${e(names[k] || k)}${names[k] ? `<small>${e(k)}</small>` : ''}</dt><dd>${readable(s, v, k)}</dd></div>`,
    )
    .join('')}</dl>`
}
function binding(call) {
  const { letters, directions } = call.mapping || {}
  if (letters)
    return attribute(
      '匿名稿对应',
      Object.entries(letters)
        .map(([key, no]) => key + ' → 方向 ' + no)
        .join('　'),
    )
  if (directions?.length) return attribute('核对方向', directions.join('、'))
  return ''
}
function result(s) {
  const { call } = s
  if (call.issue) return `<p class="team-note">${e(call.issue)}</p>`
  if (!call.response)
    return `<p class="team-note">${call.state === 'running' ? '岗位仍在执行，可稍后刷新记录。' : '未收到可归档的输出。'}</p>`
  if (call.role === 'paint' && call.response.kind === 'image') {
    const img = call.response
    return `<a class="delivered-photo" href="${outputPhoto(img.key, true)}" target="_blank" rel="noopener noreferrer">
     <img src="${outputPhoto(img.key)}" alt="该次实际成图"><span>查看 PNG 原图 ${icon('expand', 15)}<small>${img.width} × ${img.height}<br>SHA-256 ${e(img.sha256)}</small></span></a>`
  }
  if (call.kind === 'program') {
    const { sources, suggested } = call.response
    return `<p class="team-note">${sources.length} 张案例 · ${suggested.length} 条候选方法</p>
     ${sources.map((row) => attribute(row.title, row.clue || '无额外观察')).join('')}
     ${attribute('推荐方法', suggested.join('、') || '无')}
     <details class="expander"><summary>检索结果完整字段 ${icon('down', 15)}</summary>${nativeBlock(call.response, '程序输出')}</details>`
  }
  return readable(s, call.response)
}

function runContent(s) {
  const c = s.call
  const methodNames = c.methods.map((k) => k.id + ' ' + k.name).join('、')
  const client = c.kind === 'codex'
  const title = s.roles.get(c.role)
  return `<div class="run-inside">
    <div class="call-stamp">${badge(c)}<span>${e(elapsed(c))}</span>
       <span>${e(c.model || (c.kind === 'program' ? '站内程序' : '未记录模型'))}</span>
       ${c.started ? `<time datetime="${new Date(c.started).toISOString()}">${new Date(c.started).toLocaleString('zh-CN', { hour12: false })}</time>` : ''}
    </div>
    ${binding(c)}
    ${client && !c.model && !c.response ? '<p class="team-note">以下是本次准备的输入，尚未收到客户端的提交确认。</p>' : ''}
    <div class="jump-heading"><h3 id="run-input" tabindex="-1">输入 ${c.images.length ? `<small>按发送顺序 · ${c.images.length} 张附件</small>` : ''}</h3>
    <button type="button" class="text-link" data-act="role-jump" data-key="output">跳到输出 ${icon('down', 14)}</button></div>
    ${refs(c, c.art)}
    ${
      c.kind === 'legacy'
        ? '<p class="team-note">这次执行早于完整归档功能，无法还原当时的全部请求。保留的交付如下。</p>'
        : client
          ? `<div class="sent-text">${e(c.request['turn/start'].input[0].text)}</div>
        <details class="expander"><summary>本次岗位指令与输出格式 ${icon('down', 15)}</summary>
          <div class="request-words"><h4>通用指令</h4><p>${e(c.request['thread/start'].baseInstructions)}</p>
           <h4>岗位提示词</h4><p>${e(c.request['thread/start'].developerInstructions)}</p></div>
          ${c.request['turn/start'].outputSchema ? nativeBlock(c.request['turn/start'].outputSchema, '输出约束') : '<p>交付一张 PNG 原图。</p>'}
        </details>
        ${attribute('传入方法', methodNames)}
        ${attribute('实际工具', c.tools.length ? c.tools.join('、') : '未记录工具调用')}
        ${attribute('外部 Skills', c.policy.skills.join('、') || '未挂载')}`
          : `${readable(s, c.request)}${attribute('检索程序', c.policy.tools.join('、'))}`
    }
    <div class="jump-heading"><h3 id="run-output" tabindex="-1">输出 <small>${e(title?.name)}</small></h3>
    <button type="button" class="text-link" data-act="role-jump" data-key="input">回到输入</button></div>${result(s)}
    ${c.adjusted ? `<h3>程序整理后</h3><p class="team-note">${c.adjusted.line ? '岗位选用了整段原文。按原介绍恢复分行，保留原字样。' : '从事实清单中移除了仍待核对的提问。'}其余字段不变。</p>${readable(s, c.adjusted)}` : ''}
    <button type="button" class="text-link see-native" data-act="role-tab" data-key="raw">查看完整原始字段 ${icon('next', 15)}</button>
    </div>`
}

function rawContent(s) {
  const { request, response, ...log } = s.call
  return `<div class="raw-message">
    ${s.call.kind === 'codex' ? nativeHint : ''}
    ${request ? nativeBlock(request, '输入 · ' + (s.call.kind === 'codex' ? 'thread/start + turn/start' : '站内检索')) : '<p class="team-note">此历史岗位没有原始输入记录。</p>'}
    ${nativeBlock(response, '输出 · ' + (s.call.role === 'paint' ? 'PNG 原图信息' : '完整交付'))}
    ${nativeBlock(log, '归档信息 · 附件、图序与执行参数' + (s.call.adjusted ? '、程序整理后的字段' : ''))}
    </div>`
}

function display(s) {
  const role = s.roles.get(s.key)
  const i = s.calls.indexOf(s.call)
  const tabs = s.call
    ? `<div class="role-tabs">
    ${pill('输入输出', 'tab', s.tab === 'run', 'run')}
    ${s.design ? pill('岗位设计', 'tab', s.tab === 'design', 'design') : ''}
    ${pill('原始字段', 'tab', s.tab === 'raw', 'raw')}
    </div>`
    : ''
  const matches = s.calls.filter((c) => c.role === s.key)
  const picker =
    s.call && s.tab !== 'design'
      ? `<div class="run-picker">
      <label>${matches.length > 1 ? '选择一次执行' : '本次执行'}</label>
      ${
        matches.length === 1
          ? `<b>${e(tag(s, s.call) || s.call.stage)}</b>`
          : `<select id="run-picker" aria-label="切换同一岗位的执行记录">${options(
              matches.map((c) => [
                s.calls.indexOf(c),
                (tag(s, c) || c.stage) + ' · ' + (status[c.state] || c.state),
              ]),
              i,
            )}</select>`
      }
      <button type="button" title="导出本条记录" aria-label="导出本条记录" class="icon" data-act="role-export" data-key="one">${icon('download', 17)}</button>
      </div>`
      : ''
  const content = s.tab === 'run' ? runContent(s) : s.tab === 'raw' ? rawContent(s) : blueprint(s)
  mount(
    s,
    `${titleBar(role.name, s.m ? s.origin : '')}
    <div class="team-contents layer-${role.section}">
      <div class="team-head"><div class="role-symbol">${icon(icons[role.section], 25)}</div>
        <div><span>${e(role.group)} / ${e(role.job)}${role.layer ? '　·　' + role.id : ''}</span><p>${e(role.owns)}</p></div>
      </div>
      ${tabs}
      ${!s.call && s.m ? '<p class="team-note">本次没有该岗位的执行记录。以下为当前岗位设计。</p>' : ''}
      ${picker}${content}
    </div>`,
  )
  const dropdown = $('#run-picker', panel)
  if (dropdown)
    dropdown.onchange = () => {
      s.call = s.calls[Number(dropdown.value)]
      display(s)
      $('#run-picker', panel)?.focus({ preventScroll: true })
    }
}
async function exportBundle(s, btn) {
  const { m } = s
  if (m.demo) {
    const link = document.createElement('a')
    link.href = '/api/example/' + (m.book ? 'book' : 'case') + '-records.zip'
    link.download = '创作记录.zip'
    link.click()
    return
  }
  btn.disabled = true
  const label = btn.innerHTML
  btn.textContent = '正在打包…'
  try {
    const data = await api('record-files', { id: m.record.id, source: m.job?.token || '' })
    if (!(data instanceof Blob)) throw new Error('暂时无法下载记录。')
    asFile(data, '创作记录.zip')
  } finally {
    btn.disabled = false
    btn.innerHTML = label
  }
}

export function openDesign(key) {
  if (!page?.data || state.view !== 'roles') return
  const s = (sheet = { data: page.data, roles: indexRoles(page.data), calls: [], images: [] })
  return select(s, key)
}

export function roleAction(btn) {
  const { act, key } = btn.dataset
  if (act === 'role-reload') return rosterPage()
  if (act === 'role-design' && !panel.contains(btn)) return openDesign(key)
  const s = sheet
  if (!s || !panel.contains(btn)) return
  if (act === 'role-design') return select(s, key)
  if (act === 'role-archive') return exportBundle(s, btn)
  if (act === 'role-refresh') return openTeam(s.m, 'logs')
  if (act === 'role-download')
    return asFile(
      new Blob([pretty(s.design)], { type: 'application/json;charset=utf-8' }),
      '岗位设计-' + s.key + '.json',
    )
  if (act === 'role-jump') {
    const target = $('#run-' + key, panel)
    if (target) {
      target.scrollIntoView({ block: 'start' })
      target.focus({ preventScroll: true })
    }
    return
  }
  if (act === 'role-logs' || act === 'role-all') return overview(s, act === 'role-logs')
  if (act === 'role-log') {
    const call = s.calls[Number(key)]
    return select(s, call.role, 'run', call)
  }
  if (act === 'role-tab') {
    s.tab = key
    display(s)
    $(`[data-act="role-tab"][data-key="${key}"]`, panel)?.focus({ preventScroll: true })
  }
  if (act === 'role-mode') {
    const area = $('#role-template', panel)
    const last = btn.getBoundingClientRect().top
    area.innerHTML = taskTemplate(s.design, Number(key))
    const next = $(`[data-act="role-mode"][data-key="${key}"]`, area)
    if (next) {
      panel.scrollTop += next.getBoundingClientRect().top - last
      next.focus({ preventScroll: true })
    }
  }
  if (act === 'role-export') {
    const one = key === 'one'
    const data = one ? s.call : { version: 1, calls: s.calls, images: s.images }
    asFile(
      new Blob([pretty(data)], { type: 'application/json;charset=utf-8' }),
      one ? 'role-' + s.key + '.json' : 'project-records.json',
    )
  }
}
panel.addEventListener('close', () => {
  if (!panel.open) {
    if (!sheet?.m && sheet?.key && state.view === 'roles' && location.hash === '#roles/' + sheet.key)
      renamePage('roles')
    sheet = null
  }
})
