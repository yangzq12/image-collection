import { pickImages } from './picker.js'
import {
  $,
  $$,
  api,
  escape as e,
  icon,
  media,
  options,
  panelClose,
  show,
  state,
  toast,
  panel,
  read,
  persist,
  cut,
  close,
  thumb,
  encode,
} from './ui.js'
import { methodField } from './methods.js'

export const wayLabel = {
  巧思: '创意巧思',
  讲解: '信息讲解',
  展示: '产品展示',
  感染: '情绪感染',
  证明: '效果证明',
  素材: '素材',
}
const own = (p) => (p?.canEdit ? p.note : p?.observations?.find((note) => note.mine))
export function noteLabel(p) {
  return !p ? '上传图片' : p.canEdit ? '编辑资料' : own(p) ? '编辑观察' : '写观察'
}
export function observations(p) {
  const rows = p.observations || []
  if (!rows.length) return ''
  return `<h3>站内观察</h3>${rows
    .map(
      (row) => `<div class="observation">
    <p>${row.mine ? '<small>我写的</small> ' : ''}${e(row.insight)}</p>
    ${row.tags ? `<small>${e(row.tags)}</small>` : ''}
    </div>`,
    )
    .join('')}`
}

const dropMessage = () =>
  `${icon('upload', 23)}<b>点击、拖入或粘贴图片</b><span>JPG、PNG、WebP · 单张 16 MB 以内</span>`
let file, preview
export function clearUpload() {
  if (preview) URL.revokeObjectURL(preview)
  file = preview = null
}
function chooseFile(next) {
  if (!next || !$('#dropzone')) return
  const label = $('#note-form [name=title]')
  const update = !label.value.trim() || label.value === label.dataset.file
  clearUpload()
  const box = $('#dropzone .drop-inner')
  if (next.size > 16 * 1024 * 1024 || !['image/jpeg', 'image/png', 'image/webp'].includes(next.type)) {
    box.innerHTML = dropMessage()
    $('#upload-file').value = ''
    if (update) label.value = ''
    toast('请使用 16 MB 以内的 JPG、PNG 或 WebP 图片')
    return
  }
  file = next
  preview = URL.createObjectURL(file)
  box.innerHTML = `<img alt="上传预览" src="${preview}"><span>${e(file.name)} · 点击更换</span>`
  if (update) label.value = label.dataset.file = file.name.replace(/\.[^.]+$/, '').slice(0, 120)
}

export function editNote(p = null) {
  clearUpload()
  const note = own(p) || {}
  const original = !p || p.canEdit
  const extra = !!(note.tags || note.methods?.length)
  const linked = p?.methods?.filter((m) => !note.methods?.includes(m.id)) || []
  const label = noteLabel(p)
  show(
    `<div class="dialog-bar"><h2 id="panel-name">${label}</h2>${panelClose}</div>
    <form id="note-form" class="form-pad" data-edit="${!p ? 'upload' : original ? 'note' : 'observe'}"
      data-image="${e(p?.id)}" data-revision="${note.revision || 0}">
      ${
        !p
          ? `<label id="dropzone"><input type="file" id="upload-file" aria-label="选择本地图片" accept="image/jpeg,image/png,image/webp">
             <span class="drop-inner">${dropMessage()}</span></label>`
          : `<div class="note-source">${media(p)}<b>${e(p.title)}</b></div>`
      }
      ${original ? `<label>图片标题<input name="title" required maxlength="120" value="${e(p?.title)}" placeholder="选图后可修改文件名"></label>` : ''}
      <label>${original ? '观察笔记（可选）' : '发现了什么细节？'}
        <textarea name="insight" maxlength="1500" rows="${original ? 3 : 5}" ${original ? '' : 'required autofocus'}
           placeholder="例如，杯口的蒸汽像倒立的体操运动员，能让人想到活力。">${e(note.insight)}</textarea></label>
      <details class="note-more" ${extra ? 'open' : ''}>
        <summary>${original ? '分类、' : ''}标签和关联方法 ${icon('down', 16)}</summary>
        <div class="form-row">
          ${
            original
              ? `<label>分类<select name="way">${options(
                  state.info.ways.map((w) => [w, wayLabel[w]]),
                  p?.way || '素材',
                )}</select></label>`
              : ''
          }
          <label>标签<input name="tags" maxlength="200" value="${e(note.tags)}" placeholder="用逗号分隔"></label>
        </div>
        <div>
          ${linked.map((m) => `<span class="fixed-link">${e(m.name)}</span>`).join('')}
          ${methodField(
            note.methods || [],
            'note',
            linked.map((m) => m.id),
          )}</div>
      </details>
      <small>${p ? '保存后站内可见。其他浏览器可以补充自己的观察。' : '图片和笔记会加入内网共享图库。原图不会发给模型或同步到 GitHub。'}</small>
      ${
        !original && note.revision
          ? `<details class="remove-note"><summary>删除我的观察</summary>
        <button type="button" data-act="remove-observation" class="btn plain">确认删除这条观察</button></details>`
          : ''
      }
      <footer class="dialog-foot"><button type="button" class="btn plain" data-act="${p ? 'cancel-note' : 'close'}">取消</button>
        <button class="btn accent" type="submit">${p ? '保存' : '添加到图库'}</button></footer>
    </form>`,
    'note-dialog',
  )
  if (p) return
  $('#upload-file').onchange = (ev) => chooseFile(ev.target.files[0])
  const drop = $('#dropzone')
  drop.ondragover = (ev) => {
    ev.preventDefault()
    drop.classList.add('drag')
  }
  drop.ondragleave = () => drop.classList.remove('drag')
  drop.ondrop = (ev) => {
    ev.preventDefault()
    drop.classList.remove('drag')
    chooseFile(ev.dataTransfer.files[0])
  }
  $('#note-form').onpaste = (ev) => {
    const next = ev.clipboardData?.files?.[0]
    if (next) {
      ev.preventDefault()
      chooseFile(next)
    }
  }
}
export async function submitNote(form, remove = false) {
  const { edit, image, revision } = form.dataset
  const fields = new FormData(form)
  const note = { ...Object.fromEntries(fields), methods: fields.getAll('methods').filter(Boolean) }
  if (edit !== 'upload') return api(edit, { ...note, id: image, revision: Number(revision), remove })
  if (!file) throw new Error('请先选择一张图片')
  const data = new FormData()
  data.set('note', JSON.stringify(note))
  data.set('image', file)
  return api('upload', data)
}

const learningFields = ['post', 'name', 'why', 'check', 'how', 'when', 'not_when', 'terms']
const draftKey = 'learning'
const loadWork = () => read(draftKey, null)
export const learningLabel = () => (loadWork() ? '继续提炼' : '提炼方法')

function answers(form) {
  const data = new FormData(form)
  const examples = $$('.learning-example', form).map((el) => ({
    pic: el.dataset.pic,
    ...Object.fromEntries($$('[name]', el).map((field) => [field.name, field.value])),
  }))
  return { ...Object.fromEntries(learningFields.map((key) => [key, data.get(key)])), examples }
}
function updateWork(work) {
  persist(draftKey, work)
  const btn = $('.learn-btn span')
  if (btn) btn.textContent = learningLabel()
}
function stage(form, writing) {
  form.dataset.writing = String(writing)
  $('#compare', form).hidden = writing
  $('#principle', form).hidden = !writing
  $('#learn-back', form).textContent = writing ? '返回对照' : '重选图片'
  $('[type=submit]', form).textContent = writing ? '收录方法' : '归纳做法'
  $('#panel-name').textContent = writing ? '归纳共同做法' : '对照两张图'
  panel.scrollTop = 0
}

function illustration(pic, index, value) {
  const r = pic.record
  const facts = r.keys?.map((k) => k.see) || []
  const image = media(pic, { full: true, eager: true })
  const description = value?.say ?? cut(r.core || pic.title, 155)
  const evidence = value?.see ?? cut(facts[0] || pic.note?.insight || '', 235)
  return `<section class="learning-example" data-pic="${e(pic.id)}">
    <div class="learning-image">${pic.hasImage ? `<a href="${thumb(pic, true)}" target="_blank" rel="noopener" aria-label="在新窗口看原图 ${index + 1}">${image}</a>` : image}</div>
    <label>主体 ${index + 1}<input name="subject" required maxlength="50" value="${e(value?.subject ?? pic.subject)}" placeholder="图中主要的人或物"></label>
    <label>想表达什么<textarea name="say" required rows="2" maxlength="160">${e(description)}</textarea></label>
    <div class="evidence-edit">
      <label>看得见的依据<textarea name="see" required rows="3" maxlength="240" placeholder="具体的形状、位置、动作或文字">${e(evidence)}</textarea></label>
      ${facts.length > 1 ? `<button type="button" class="text-link" data-rotate="${index}">换一条依据 ${icon('shuffle', 14)}</button>` : ''}
    </div>
  </section>`
}

const plainName = (text) =>
  text
    .normalize('NFKC')
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]/gu, '')
function methodAnchor(m) {
  return `<a class="text-link" target="_blank" rel="noopener" href="#method/${encode(m.id)}">${e(m.name)} ${icon('right', 15)}</a>`
}
function commonMethods(details) {
  const shared = details[0].methods.filter(
    (m) => m.status === '在用' && details[1].methods.some((k) => k.id === m.id),
  )
  if (!shared.length) return ''
  return `<details class="evidence already-linked"><summary>两图已共用的方法 · ${shared.length} ${icon('down', 15)}</summary>
    ${shared.map((m) => `<p>${methodAnchor(m)}</p>`).join('')}</details>`
}
function checkName(form) {
  const field = form.elements.namedItem('name')
  const name = plainName(field.value)
  const existing = name && state.info.methods.find((m) => plainName(m.name) === name)
  const box = $('#name-match', form)
  box.hidden = !existing
  field.setCustomValidity(existing ? '方法名已存在，请区别于已有做法。' : '')
  box.innerHTML = existing ? `已有同名方法 ${methodAnchor(existing)}` : ''
}
function principle() {
  const layers = ['创意', '元素', '表现']
  const groups = layers
    .map(
      (layer) =>
        `<optgroup label="${layer}">${options(
          state.info.posts.filter((p) => p.layer === layer).map((p) => [p.id, p.name]),
          '',
        )}</optgroup>`,
    )
    .join('')
  return `<div id="principle" hidden>
    <div class="form-row">
      <label>方法名称<input maxlength="40" name="name" required placeholder="例如，让轨迹指向主体"></label>
      <label>用于哪个环节<select name="post" required><option value="">选择环节</option>${groups}</select></label>
    </div>
    <div id="name-match" class="warning" role="status" hidden></div>
    <label>怎么做<textarea name="how" rows="2" maxlength="350" required placeholder="写出换个主体也能照做的步骤"></textarea></label>
    <label>为什么有效<textarea name="why" rows="2" maxlength="220" required placeholder="观众会从这些细节看懂什么？"></textarea></label>
    <div class="form-row">
      <label>适合<input name="when" required maxlength="120" placeholder="什么条件下成立"></label>
      <label>慎用<input name="not_when" required maxlength="120" placeholder="什么情况下会误解"></label>
    </div>
    <label>使用前先问<input required maxlength="160" name="check" placeholder="例如，观众能顺着轨迹找到主体吗？"></label>
    <label>补充检索词（可选）<input name="terms" maxlength="160" placeholder="用逗号分隔，方法正文已可搜索"></label>
    <label class="pref"><input type="checkbox" name="confirmed" required>已核对两张图的依据。方法和例证文字可供站内查看，也可用于智能体和经确认的付费写作。</label>
  </div>`
}
async function compare(photos, work, writing = false) {
  const previous = panel.firstElementChild
  const page = location.hash
  const details = await Promise.all(photos.map((p) => api('photo/' + encode(p.id))))
  if (page !== location.hash || previous !== panel.firstElementChild) return
  show(
    `<div class="dialog-bar"><h2 id="panel-name">对照两张图</h2><button type="button" id="clear-study" class="subtle" ${work ? '' : 'hidden'}>清除草稿</button>${panelClose}</div>
    <form id="learn-form" class="form-pad" novalidate>
      <div id="compare">
        <p class="muted">核对已有记录，找出不同主体上都成立的做法。点击图片查看原图。</p>
        ${commonMethods(details)}
        <div class="pair">${details
          .map((p, i) =>
            illustration(
              p,
              i,
              work?.examples?.find((v) => v.pic === p.id),
            ),
          )
          .join('')}</div>
      </div>
      ${principle()}
      <footer class="dialog-foot">
        <button type="button" id="learn-back" class="subtle"></button>
        <span id="learn-state"></span>
        <button class="btn accent" type="submit"></button>
      </footer>
    </form>`,
    'method-detail study-dialog',
  )
  const form = $('#learn-form')
  if (work) for (const name of learningFields) form.elements.namedItem(name).value = work[name] || ''
  stage(form, writing)
  const clear = $('#clear-study')
  clear.onclick = () => {
    if (!confirm('清除这次对照和未收录的文字？')) return
    updateWork(null)
    close()
  }
  function remember() {
    clear.hidden = false
    updateWork({ ...answers(form), writing: form.dataset.writing === 'true' })
    $('#learn-state').textContent = '草稿已暂存'
  }
  checkName(form)
  form.oninput = (ev) => {
    if (ev.target.name === 'name') checkName(form)
    remember()
  }
  $('#learn-back').onclick = () => {
    if (form.dataset.writing === 'true') {
      stage(form, false)
      remember()
    } else choosePair(details, answers(form))
  }
  for (const btn of $$('[data-rotate]', form)) {
    const i = Number(btn.dataset.rotate)
    const field = btn.closest('.learning-example').querySelector('[name=see]')
    const variants = details[i].record.keys.map((k) => cut(k.see, 235))
    btn.onclick = () => {
      const pos = variants.indexOf(field.value)
      if (pos < 0 && field.value.trim()) variants.push(field.value)
      field.value = variants[(pos + 1) % variants.length]
      remember()
    }
  }
}

function choosePair(initial, work) {
  return pickImages({
    title: '选两张不同主体的图片',
    initial,
    limit: 2,
    min: 2,
    confirm: '对照图片',
    onFinish: (items) => compare(items, work),
  })
}
export function learnMethod(initial = []) {
  const work = loadWork()
  if (work?.examples?.length === 2) {
    const ids = work.examples.map((v) => v.pic)
    if (initial.every((p) => ids.includes(p.id)))
      return compare(
        ids.map((id) => ({ id })),
        work,
        work.writing,
      )
    show(`<div class="dialog-bar"><h2 id="panel-name">保留上次的提炼吗？</h2>${panelClose}</div>
      <div class="form-pad">
        <p>${e(work.name || '上次的两张图还有未收录的记录。')}</p>
        <div class="dialog-foot"><button class="btn plain" id="discard-learning">放弃并重选</button>
        <button class="btn accent" id="resume-learning">继续上次</button></div>
      </div>`)
    $('#resume-learning').onclick = () => learnMethod().catch((err) => toast(err.message))
    $('#discard-learning').onclick = () => {
      updateWork(null)
      Promise.resolve(learnMethod(initial)).catch((err) => toast(err.message))
    }
    return
  }
  return initial.length === 2 ? compare(initial, null) : choosePair(initial, null)
}
export async function submitMethod(form) {
  const writing = form.dataset.writing === 'true'
  const area = writing ? $('#principle') : $('#compare')
  for (const field of $$('[name]', area)) {
    if (!field.reportValidity()) return
    if (field.required && !field.value.trim()) {
      field.focus()
      throw new Error('请补充这项内容')
    }
  }
  const body = answers(form)
  if (!writing) {
    const [a, b] = body.examples
    const same = (k) => plainName(a[k]) === plainName(b[k])
    if (same('subject') || same('see')) throw new Error('请对比不同主体，分别填入它们的可见依据')
    updateWork({ ...body, writing: true })
    stage(form, true)
    $('#clear-study').hidden = false
    $('#principle [name=name]').focus({ preventScroll: true })
    return
  }
  if (!body.terms.trim()) delete body.terms
  const item = await api('learn', { ...body, confirmed: form.elements.namedItem('confirmed').checked })
  updateWork(null)
  return item
}
