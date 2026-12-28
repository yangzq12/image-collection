// 成图和修改版独立保存。预览不触发创作，只有确认的表单会发出生图请求。
import { $, icon, escape as e, api, panel, show, close, toast, unique, state, panelClose } from './ui.js'
import { entry, content } from './drafts.js'
import { active, noClient } from './writing.js'
import { inspectArtwork } from './inspection.js'
import { productUrl } from './materials.js'

export const phases = {
  queued: '等候生图',
  preparing: '整理制图要求',
  drawing: '正在生成图片',
  finishing: '正在接收原图',
  reviewing: '正在校对成图',
  done: '成图已保存',
  stopped: '已停止生图',
  stopping: '正在停止生图',
  failed: '未能完成生图',
}
export const picture = (id, full = false) =>
  ['poster', 'revision', 'book'].includes(id)
    ? '/api/example/' + id + (full ? '.png' : '.webp')
    : '/api/art/' + encodeURIComponent(id) + (full ? '?full=1' : '')
const download = (art, cls = 'btn plain') =>
  `<a class="${cls}" download="设计稿.png" href="${['poster', 'revision', 'book'].includes(art.token) ? picture(art.token, true) : picture(art.token) + '?download=1'}">${icon('download', 16)}下载原图</a>`
export const artThumb = (item) => `<img src="${picture(item.token)}" loading="lazy" alt="生成的设计图">`
const selectArt = (model) =>
  model.record.art.filter((a) => a.source === (model.job?.token || '') && a.number === model.selected)

export function findArt(model) {
  const list = selectArt(model)
  // 最新一次失败也应当可见，已保存的旧图仍可在下方选择。
  model.art = list.find((v) => v.token === model.image) || list[0]
}
function ratioNote(art) {
  if (!art.ratio || !art.width) return ''
  const [x, y] = art.ratio.split(':').map(Number)
  const correct = Math.abs((art.width * y) / (art.height * x) - 1) < 0.015
  return correct ? ' · ' + e(art.ratio) : ' · 与所选 ' + e(art.ratio) + ' 有差异'
}
const versionLabel = (a, i, n) => (a.parent ? '修改版 ' + (n - i) : n > 1 ? '原稿 ' + (n - i) : '成图')
export function pictureFrame(model) {
  const { art } = model
  if (!art) return ''
  const list = selectArt(model).filter((a) => a.ready)
  const live = active(art)
  const canCompare = list.length > 1 || (model.job?.materials || art.manual || model.record).products?.length
  return `<div class="picture-pane">
    ${
      art.ready
        ? `<button class="painting" type="button" aria-label="查看成图大图" data-act="journey-enlarge">
      ${artThumb(art)}<span>${icon('expand', 17)}</span></button>
      <div class="art-caption"><small>${art.width} × ${art.height}${ratioNote(art)}</small>
      ${canCompare ? `<button type="button" class="text-link" data-act="journey-compare">${icon('columns', 16)}对比</button>` : ''}
      ${download(art, 'text-link')}</div>`
        : `<div class="await-picture ${live ? 'processing' : ''}">${icon(live ? 'spark' : 'photo', 32)}
       <b>${e(phases[art.phase] || '正在处理')}</b>
       <p>${e(art.error || (live ? '可以先看方案和岗位记录，图片完成后会自动出现在这里。' : '原方案与素材已保留。'))}</p>
       </div>`
    }
    ${
      list.length > 1 || (!art.ready && list.length)
        ? `<div class="art-versions" aria-label="成图记录">${list
            .map(
              (a, i) =>
                `<button type="button" data-act="journey-image" aria-pressed="${art.token === a.token}" data-key="${a.token}">${artThumb(a)}${versionLabel(a, i, list.length)}</button>`,
            )
            .join('')}</div>`
        : ''
    }
    ${art.note ? `<details class="art-note"><summary>本版调整 ${icon('down', 14)}</summary><p>${e(art.note)}</p></details>` : ''}
  </div>`
}

export function proofCard(art, allowEdit) {
  if (!art?.ready) return ''
  if (!art.review)
    return art.error
      ? `<div class="warning proof-retry">
       <p>${e(art.error)}</p>
       ${allowEdit && !active(art) && state.info.codex ? '<button class="text-link" type="button" data-act="journey-proof">只补校对</button>' : ''}
     </div>`
      : ''
  const r = art.review
  const points = (title, items) =>
    items?.length ? `<div><b>${title}</b><ul>${items.map((s) => `<li>${e(s)}</li>`).join('')}</ul></div>` : ''
  return `<details class="proof-card">
    <summary>${icon('check', 16)} 成图校对 <small>${r.concerns.length ? '有 ' + r.concerns.length + ' 处建议复查' : '未发现明显问题'}</small>${icon('down', 16)}</summary>
    <p class="muted">以下为 Codex 目测建议，发布前请对照原件检查文字、商标与细节。</p>
    ${r.copy ? `<p>读到的标题&emsp;${e(r.copy)}</p>` : ''}
    ${points('保留了哪些特征', r.kept)}${points('建议复查', r.concerns)}
    <p>${e(r.next)}</p>
    ${allowEdit && r.next ? '<button type="button" data-act="journey-revise-advice" class="text-link">用这条建议调整</button>' : ''}
  </details>`
}

export function enlarge(model, compare = false) {
  const { art } = model
  if (!art?.ready) return
  const versions = selectArt(model).filter((v) => v.ready)
  const photos = (model.job?.materials || art.manual || model.record).products || []
  const items = versions.map((v, i) => ({
    token: v.token,
    url: picture(v.token, true),
    label: versionLabel(v, i, versions.length),
  }))
  const previous = items.find((v) => v.token === art.parent)
  const sources = [
    ...(previous ? [{ ...previous, label: '调整前 · ' + previous.label }] : []),
    ...photos.map((id, i) => ({
      url: productUrl(id, true),
      label: photos.length === 1 ? '原始素材' : i === 0 ? '素材 1 · 主图' : '素材 ' + (i + 1),
    })),
    ...items.filter((v) => v.token !== art.token && v.token !== art.parent),
  ]
  inspectArtwork(
    { ...items.find((v) => v.token === art.token), width: art.width, height: art.height },
    compare ? sources : [],
    download(art, 'text-link'),
  )
}

export function productionNotes(notes = []) {
  return notes
    .map((note) => {
      const words = [
        ...new Set(
          (note.quotes || []).map((q) => (q.original ? q.text + '（资料中为' + q.original + '）' : q.text)),
        ),
      ]
      return `<div><b>${e(note.title)}</b>
      ${words.length ? `<p class="check-phrases">${e(words.join('、'))}${note.more ? ' 等' : ''}</p>` : ''}
      <p>${e(note.advice)}</p></div>`
    })
    .join('')
}

function specifications(remarks, notes, instructions, unknown = []) {
  return `${
    remarks || notes?.length
      ? `<div class="before-paint">
    ${remarks ? `<div><b>请先核对</b><p>${e(remarks)}</p></div>` : ''}
    ${productionNotes(notes)}
    </div>`
      : ''
  }
    ${!remarks && unknown.length ? `<details class="paint-details"><summary>资料中尚未确认的内容 · ${unknown.length} 项 ${icon('down', 15)}</summary><ul>${unknown.map((v) => `<li>${e(v)}</li>`).join('')}</ul></details>` : ''}
    ${instructions ? `<details class="paint-details print-preview"><summary>查看制图说明 ${icon('down', 15)}</summary><pre>${e(instructions)}</pre></details>` : ''}`
}

export function paintForm(record, { job, selected = 0, parent, note = '', done } = {}) {
  if (!state.info.codex) throw new Error(noClient)
  const count = record.products?.length || 0
  const data = {
    ...entry(record),
    source: job?.token || '',
    number: selected,
    parent: parent?.token || '',
    previous: record.art?.[0]?.token,
    token: unique(),
    confirmed: true,
  }
  const index = job?.result.ideas.findIndex((i) => i['编号'].endsWith('-' + selected))
  const idea = job?.result.ideas[index]
  if (job && !idea) throw new Error('请重新选择已交付的方向')
  const text = idea ? idea['创意']['画面'] : record.picture
  const line = idea ? idea['创意']['主要的一句字'] : record.line
  const preview = idea
    ? specifications(
        idea['发布前核对'],
        job.result.preflight?.drafts?.[index]?.notes,
        idea['制作说明'],
        job.network.intake?.unknown,
      )
    : '正在整理制图说明…'
  show(`<div class="dialog-bar"><h2 id="panel-name">${parent ? '在这张图上修改' : '生成图片'}</h2>${panelClose}</div>
    <form class="form-pad" id="paint-form">
      <div class="paint-source">${parent ? artThumb(parent) : ''}<div>
      <b>${selected ? '方向 ' + selected : '已保存的主画面'}${record.ratio ? ' · ' + e(record.ratio) : ''}</b>
      <p>${e(text)}</p>
      <p class="print-line"><strong>${parent ? '原方案主文案' : '主文案'}</strong>${e(line || '未单独指定')}</p></div></div>
      <div class="preflight" aria-live="polite">${preview}</div>
      <label>${parent ? '你想调整什么？' : '补充制图要求（选填）'}
        <textarea rows="3" name="note" maxlength="600" ${parent ? 'required autofocus' : ''} placeholder="例如，保留瓶身和标签，标题再小一些。">${e(note)}</textarea>
      </label>
      <p class="muted">将用 Codex 原生生图并校对，使用本站的 ChatGPT 额度。本次发送制图说明${count ? '、' + count + ' 张素材照片' : ''}${parent ? '和这一版成图' : ''}。图片保存在本方案中。</p>
      <p class="paint-error" role="alert" hidden></p>
      <div class="dialog-foot"><button type="button" class="btn plain" data-act="close">取消</button>
        <button type="submit" class="btn accent" ${job ? '' : 'disabled'}>${icon('spark', 16)}${parent ? '生成修改版' : '确认生图'}</button>
      </div>
    </form>`)
  const form = $('#paint-form')
  const button = $('[type=submit]', form)
  if (!job) {
    const section = $('.preflight', form)
    api('preview', { ...content(record), ...entry(record) })
      .then((result) => {
        if (!form.isConnected) return
        section.innerHTML = specifications(record.confirm, result.notes, result.instructions)
        button.disabled = false
      })
      .catch((err) => {
        if (!form.isConnected) return
        section.innerHTML = specifications(record.confirm, [], null)
        const notice = document.createElement('p')
        notice.textContent = '暂时无法预览完整说明。' + err.message
        section.appendChild(notice)
        button.disabled = false
      })
  }
  form.onsubmit = async (event) => {
    event.preventDefault()
    event.stopPropagation()
    if (form.dataset.busy || button.disabled) return
    const input = form.elements.note.value.trim()
    if (parent && !input) {
      form.elements.note.focus()
      toast('请写下想调整的地方')
      return
    }
    const error = $('.paint-error', form)
    form.dataset.busy = '1'
    button.disabled = true
    try {
      const info = await api('paint', { ...data, note: input })
      if (!form.isConnected || !panel.open) return
      close()
      if (done) done(info)
      else location.hash = 'journey/' + record.id + '/manual'
    } catch (err) {
      error.textContent = err.message
      error.hidden = false
    } finally {
      delete form.dataset.busy
      button.disabled = false
    }
  }
}
