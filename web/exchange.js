// 同一个附件清单服务于制图交付和每次岗位记录。缩略图只用于展示，打开后提供完整附件。
import { escape as e, thumb, icon, copy, $, toast } from './ui.js'
import { productUrl } from './materials.js'

export const textOf = (packet) => packet.request.fields?.prompt ?? packet.request['turn/start'].input[0].text
export function asFile(data, filename) {
  const url = URL.createObjectURL(data)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 3000)
}
export const pretty = (data) => JSON.stringify(data, null, 2)

export function nativeBlock(data, name = '输入字段', cls = '') {
  return `<div class="wire-block ${cls}">
    <div><b>${e(name)}</b>
      <button type="button" class="subtle" data-act="wire-copy">${icon('copy', 15)}复制</button>
      <button type="button" class="subtle" data-act="wire-save">${icon('download', 15)}JSON</button>
    </div><pre tabindex="0" aria-label="${e(name)}">${e(pretty(data))}</pre>
    </div>`
}

export function wireAction(btn) {
  const text = $('pre', btn.closest('.wire-block'))?.textContent
  if (!text) return toast('本次没有记录')
  if (btn.dataset.act === 'wire-copy') return copy(text, btn)
  asFile(new Blob([text], { type: 'application/json;charset=utf-8' }), 'request-record.json')
}

export function outputPhoto(key, large = false) {
  return '/api/art/' + encodeURIComponent(key) + (large ? '?full=1' : '')
}

export function galleryPreview(item, large = false) {
  return item.saved
    ? '/api/attachment/' + encodeURIComponent(item.saved.art) + '?position=' + item.saved.position
    : thumb(item, large)
}

function inputUrl(item, index, art, large) {
  if (item.kind === 'product') return productUrl(item.key, large)
  if (item.kind === 'guide') {
    if (!art) return thumb({ id: item.key }) + (large ? '?reference=' + item.sha256 : '')
    return '/api/attachment/' + encodeURIComponent(art) + '?position=' + index
  }
  if (!large) return outputPhoto(item.key)
  return '/api/attachment/' + encodeURIComponent(item.key)
}

export function refs(packet, art = '', small = false) {
  let guide = 0
  if (!packet.images.length) return ''
  return `<div class="input-files${small ? ' compact-refs' : ''}">${packet.images
    .map((ref) => {
      if (ref.kind === 'guide') guide++
      const source = {
        product: ref.key === 'product' ? '示例原图' : '你上传的素材',
        guide: '你选的图库图',
        parent: '修改底图',
      }[ref.kind]
      const title = `图 ${ref.index} · ${e(source || ref.label)}${source && source !== ref.label ? ' · ' + e(ref.label) : ''}`
      const old = ref.kind === 'guide' && !art && packet.available?.find((r) => r.id === ref.key && r.saved)
      const src = old ? galleryPreview(old) : inputUrl(ref, guide, art, false)
      const large = old ? src : inputUrl(ref, guide, art, true)
      return `<a class="ref-file" href="${e(large)}" target="_blank" rel="noopener noreferrer" title="在新窗口打开${title}">
      <img src="${e(src)}" alt="${small ? title : ''}" loading="lazy" decoding="async">
      ${
        small
          ? ''
          : `<div><strong>${title}</strong><span>${e(ref.use)}</span>
        <small>${e(ref.file)} · ${ref.width} × ${ref.height} · ${Math.max(1, Math.round(ref.bytes / 1024))} KB</small></div>
        ${icon('expand', 15)}`
      }</a>`
    })
    .join('')}</div>`
}

export const nativeHint = `<p class="request-hint">按应用实际使用的 Codex 字段展示。附件路径简写为文件名，省略临时工作目录和会话号。登录信息和模型内部推理不在记录中。</p>`

export const imageHint = `<p class="request-hint">显示 97API 的请求字段，已省略服务端密钥。有附件时，按图序将输入包里的文件逐一放入 image[]。</p>`

export function imageParams(request) {
  const { fields, files } = request
  return [
    files.length ? '带图生成' : '文生图',
    fields.size.replace('x', ' × '),
    '质量 ' + fields.quality,
    '生成 ' + fields.n + ' 张',
  ].join(' · ')
}

export function requestText(native) {
  if (native.fields)
    return `<div class="request-words">
    <h4>生图提示词 <small>prompt</small></h4><p>${e(native.fields.prompt)}</p>
    <h4>请求参数</h4><p>${e(imageParams(native))}</p></div>`
  const thread = native['thread/start'],
    turn = native['turn/start']
  return `<div class="request-words">
      <h4>通用指令 <small>baseInstructions</small></h4><p>${e(thread.baseInstructions)}</p>
      <h4>岗位提示词 <small>developerInstructions</small></h4><p>${e(thread.developerInstructions)}</p>
      <h4>任务内容 <small>input[0].text</small></h4><p>${e(turn.input[0].text)}</p></div>`
}

export function requestSummary(policy, model) {
  if (!policy?.client) return ''
  if (policy.client === '97API')
    return `<div class="run-policy"><span>97API</span><span>${e(policy.model)}</span><span>确认后计费</span><span>最长 ${policy.timeoutSeconds} 秒</span></div>`
  return `<div class="run-policy"><span>${e(policy.client)}</span><span>${e(model || '客户端默认模型')}</span><span>只读</span><span>最长 ${policy.timeoutSeconds} 秒</span></div>`
}
