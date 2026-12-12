'use strict'
const $ = selector => document.querySelector(selector)
const view = $('#view'), modal = $('#modal')
const types = ['fact', 'preference', 'event', 'decision', 'hypothetical']
const pages = {
  Pending: 'Review claims and their original evidence before they enter memory.',
  Memories: 'Choose what your agent can recall. Active memories include pinned items.',
  Episodes: 'Browse original conversations, preserved word for word.',
  Pinned: 'Always available at session start. The Sentinel skips these memories.',
  'Recall Log': 'See what the Sentinel considered and why it made each decision.'
}
const storageKey = 'chartroom.console'
let page = 'Pending', filters = {}, generation = 0, timer
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({
  '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
})[c])
const date = value => value ? new Date(value).toLocaleString('en', {
  dateStyle:'medium', timeStyle:'medium', timeZone:'UTC'
}) + ' UTC' : 'Present'
const shortDate = value => new Date(value).toLocaleDateString('en', {dateStyle:'medium', timeZone:'UTC'})
const count = (n, unit) => n + ' ' + unit + (n === 1 ? '' : 's')
const percent = score => (score * 100).toFixed(1) + '%'
const tag = (name, style = name) =>
  `<span class="tag ${esc(style)}">${esc(name[0].toUpperCase() + name.slice(1).replaceAll('_',' '))}</span>`
const warning = type => type === 'hypothetical' ?
  '<p class="warn">Hypothetical / creative context: not a real-world fact, user preference, or adopted decision.</p>' : ''
const text = (name, placeholder, value = '') =>
  `<input name="${name}" aria-label="${placeholder}" placeholder="${placeholder}" value="${esc(value)}">`
const options = (values, selected) => values.map(v =>
  `<option value="${esc(v)}" ${selected === v ? 'selected' : ''}>${esc(v[0].toUpperCase() + v.slice(1))}</option>`).join('')
const button = (action, label, style = '') =>
  `<button type="button" class="${style}" data-action="${action}">${label}</button>`
const evidence = s => `<div class="evidence"><blockquote>${esc(s.quote)}</blockquote>
  <div class="source"><span>${esc(s.speaker)}</span>
    <details><summary>Source details</summary>
      <p>Session · ${esc(s.session_id)} · ${date(s.timestamp)}</p>
      <p class="quote">${esc(s.text)}</p><code>${esc(s.episode_id)}</code>
    </details>
  </div></div>`

function notice(message) {
  clearTimeout(timer)
  $('#notice').textContent = message
  $('#notice').hidden = false
  timer = setTimeout(() => $('#notice').hidden = true, 4800)
}

function logout() {
  generation++
  sessionStorage.removeItem(storageKey)
  modal.close()
  modal.replaceChildren()
  view.replaceChildren()
  $('#notice').hidden = $('#app').hidden = true
  $('#gate').hidden = false
  $('#login').reset()
  $('#login-error').textContent = ''
  $('#token').focus()
}

async function api(path, body, credential = sessionStorage.getItem(storageKey)) {
  const response = await fetch('/api/' + path, {
    method: body === undefined ? 'GET' : 'POST',
    headers: {Authorization:'Bearer ' + credential, 'Content-Type':'application/json'},
    body: JSON.stringify(body), redirect:'error'
  })
  if (response.status === 401) {
    logout()
    $('#login-error').textContent = 'Check your Console token and try again.'
    throw new Error('Invalid Console token')
  }
  const data = await response.json()
  if (!response.ok) throw new Error(data?.error || 'Request failed')
  return data
}

async function login(token) {
  try {
    await api('status', undefined, token)
    sessionStorage.setItem(storageKey, token)
    $('#token').value = ''
    $('#gate').hidden = true
    $('#app').hidden = false
    await navigate('Pending')
  } catch (err) {
    $('#login-error').textContent = err.message
  }
}
$('#login').onsubmit = event => { event.preventDefault(); login($('#token').value.trim()) }
$('#logout').onclick = logout

function navigate(name) {
  page = name
  filters = {}
  $('nav').innerHTML = Object.keys(pages).map(key =>
    `<button ${key === page ? 'aria-current="page"' : ''}>${key}</button>`).join('')
  window.scrollTo(0, 0)
  return render()
}
$('nav').onclick = event => {
  if (event.target.matches('button')) navigate(event.target.textContent)
}

// Highlight the changed span, preserving exact spacing and escaping both claims.
function compareClaims(before, after) {
  if (!before || before === after) return [esc(before), esc(after)]
  const a = before.split(/(\s+)/), b = after.split(/(\s+)/)
  let start = 0, end = 0
  while (start < a.length && a[start] === b[start]) start++
  while (end < Math.min(a.length,b.length) - start && a.at(-end-1) === b.at(-end-1)) end++
  const mark = (parts, element) => {
    const changed = esc(parts.slice(start,parts.length-end).join(''))
    return esc(parts.slice(0,start).join('')) +
      (changed ? `<${element}>${changed}</${element}>` : '') +
      esc(parts.slice(parts.length-end).join(''))
  }
  return [mark(a,'del'), mark(b,'ins')]
}

function pendingCard(item) {
  const attach = item.action === 'reinforce'
  const [before,after] = compareClaims(item.target_content, item.content)
  return `<article data-id="${item.proposal_id}">
    <div class="split"><div class="row">${tag(item.memory_type)}${tag(item.action,'neutral')}</div>
    <time>${shortDate(item.created_at)}</time></div>
    ${item.action === 'change' ? `<p class="quote">${before}</p>` : ''}
    <h2 class="claim quote">${attach ? esc(item.target_content) : after}</h2>
    ${warning(item.memory_type)}${item.sources.map(evidence).join('')}
    <div class="actions">${button('approve', attach ? 'Approve Evidence' : 'Approve','primary')}
    ${attach ? '' : button('edit_approve','Edit & Approve')}${button('reject','Reject','danger')}</div>
  </article>`
}

function memoryCard(item) {
  const confirmed = item.status === 'confirmed'
  const enabled = item.recall_enabled
  const pin = button(item.pinned ? 'unpin' : 'pin', item.pinned ? 'Unpin' : 'Pin')
  const toggle = button(enabled ? 'disable' : 'enable', enabled ? 'Disable recall' : 'Enable recall')
  return `<article data-id="${item.memory_id}" data-revision="${item.revision_id}" data-type="${item.memory_type}">
    <div class="split"><div class="row">${tag(item.memory_type)}
    ${confirmed ? '' : tag(item.status,'neutral')}${item.pinned ? tag('Pinned','pinned') : ''}
    ${confirmed && !enabled ? tag('Recall off','paused') : ''}</div>
    <time>${shortDate(item.valid_from || item.created_at)}</time></div>
    <h2 class="claim">${esc(item.content)}</h2>
    ${item.revision_id ? `<div class="actions">
      ${button('history','History & Sources')}
      ${confirmed && enabled ? pin : ''}
      ${confirmed && page === 'Memories' ? button('edit','Edit') + toggle + button('forget','Forget','danger') : ''}
    </div>
    <div class="history" hidden><p>Memory #${item.memory_id} · ${count(item.revision_count,'revision')} · ${count(item.source_count,'source')} on this revision</p>
      <div class="timeline"></div>
    </div>` : ''}</article>`
}

function episodeCard(item) {
  return `<article><div class="split">${tag(item.speaker,'neutral')}
    <time>${shortDate(item.timestamp)}</time></div><p class="quote">${esc(item.text)}</p>
    <details><summary>Episode details</summary><p>Session · ${esc(item.session_id)} · ${date(item.timestamp)}</p>
    <code>${esc(item.episode_id)}</code></details></article>`
}

const states = {retained:'All retained',active:'Active',pinned:'Pinned',recall_off:'Recall off',
                pending:'Pending',rejected:'Rejected',forgotten:'Forgotten',all:'All'}
function searchForm() {
  const memories = page === 'Memories'
  return `<form id="search" class="filters ${memories ? 'memory-filters' : ''}">
    <label>Keywords${text('query','Search ' + page.toLowerCase(), filters.query)}</label>
    ${page === 'Episodes' ? `<label>Session ID${text('session_id','All sessions',filters.session_id)}</label>` :
      `<label>Type<select name="memory_type"><option value="">All types</option>${options(types, filters.memory_type)}</select></label>`}
    ${memories ? `<label>State<select name="state">
      ${Object.entries(states).map(([key,label]) =>
        `<option value="${key}" ${filters.state === key ? 'selected' : ''}>${label}</option>`).join('')}</select></label>
      <label>From<input type="date" name="since" value="${esc(filters.since)}"></label>
      <label>To<input type="date" name="until" value="${esc(filters.until)}"></label>` : ''}
    <div class="row"><button class="primary">Search</button>${button('clear','Reset')}</div></form>`
}

const importer = `<details class="panel" id="importer"><summary>Import a transcript</summary>
  <form id="import"><label>Session ID<input required name="session_id" placeholder="e.g. release-planning"></label>
  <label>Paste a transcript<textarea name="transcript" placeholder="User: Use blue labels.&#10;Assistant: Understood."></textarea></label>
  <label class="dropzone">
    <input type="file" name="file" accept=".txt,.json,text/plain,application/json" aria-label="Upload transcript">
    <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <path d="M12 16V3m-5 5 5-5 5 5M4 15v4q0 2 2 2h12q2 0 2-2v-4"/>
    </svg>
    <span>Drop a transcript here or <u>browse files</u></span>
    <aside>UTF-8 text or JSON</aside>
  </label>
  <div class="row" id="selection" hidden><span aria-live="polite"></span>${button('clear-file','Clear')}</div>
  <aside>Use Speaker: text lines or a JSON array with speaker, text and optional timestamp and message_id fields. A selected file takes priority.</aside>
  <div><button class="primary">Import Episodes</button></div></form></details>`

function bindUpload() {
  const zone = $('.dropzone'), input = zone.querySelector('input')
  const display = () => {
    const file = input.files[0]
    $('#selection').hidden = !file
    $('#selection span').textContent = file?.name || ''
  }
  input.onchange = display
  zone.ondragover = event => {
    event.preventDefault()
    zone.classList.add('over')
  }
  zone.ondragleave = () => zone.classList.remove('over')
  zone.ondrop = event => {
    event.preventDefault()
    zone.classList.remove('over')
    if (event.dataTransfer.files.length !== 1) return notice('Choose one transcript at a time.')
    input.files = event.dataTransfer.files
    display()
  }
}

function logCard(item) {
  const intent = item.listen_output
  return `<article><div class="split">${tag(item.decision)}
    <time>${shortDate(item.timestamp)}</time></div>
    <h2>${esc(item.query_text)}</h2>
    <div class="split"><aside>${percent(item.score)}${item.selected_memory_id ? ' · Memory #' + item.selected_memory_id : ''}</aside></div>
    <details><summary>Inspect decision</summary>
    <p>${tag(item.mode,'neutral')} ${esc(item.reason)} · ${date(item.timestamp)}</p>
    <p>Listener · ${esc(intent.source)}${intent.forced ? ' · explicit cue' : ''}</p>
    ${intent.thresholds ? `<p>Minimum coverage · ${percent(intent.thresholds.score_threshold)} · Cooldown · ${intent.thresholds.cooldown_hours}h
      <br>Lexical floor · ${percent(intent.thresholds.sem_floor)} · Minimum z-score · ${intent.thresholds.sem_z}</p>` : ''}
    <p>Topic · ${esc(intent.topic || '—')}<br>Terms · ${esc((intent.terms || intent.keywords).join(', ') || '—')}</p>
    <p>${count(item.candidates_json.length,'candidate')}</p>
    ${item.candidates_json.map(c => `<blockquote>#${c.memory_id} · Revision ${c.revision_id}<br>Lexical coverage ${percent(c.score)}${c.sem_z === null ? '' : ' · Semantic z ' + c.sem_z.toFixed(2)}<br>${c.cooldown ? 'Cooldown' : c.passed ? 'Passed' : 'Below threshold'}</blockquote>`).join('')}
    </details></article>`
}

function testPanel(config) {
  const numeric = {score_threshold:'Minimum coverage',recent_hours:'Skip recent hours',cooldown_hours:'Cooldown hours',sem_floor:'Lexical floor',sem_z:'Minimum z-score'}
  return `<aside><section class="panel"><h2>Test Turn</h2><form id="test">
    <label>Incoming message<textarea name="message" required placeholder="What did we decide about labels?"></textarea></label>
    <label>Mode<select name="mode">${options(['shadow','live'],config.mode)}</select></label>
    <button class="primary">Run Check</button>
    <aside>Shadow logs matches. Live starts a cooldown when a memory is returned.</aside>
    <p id="test-result" role="status"></p></form></section>
    <details class="panel"><summary>Sentinel settings</summary><form id="settings">
    <label>Default mode<select name="mode">${options(['shadow','live'],config.mode)}</select></label>
    ${Object.entries(numeric).map(([key,label]) => `<label>${label}<input required type="number" min="0" step="any" name="${key}" value="${config[key]}"></label>`).join('')}
    <aside>Set recent hours to 0 to include new memories in tests.</aside>
    <strong>Optional provider</strong>
    <aside>Leave blank for local search. Chat sends the turn and recent context. Embeddings send the turn and eligible memories. Only use a trusted provider. Set CHARTROOM_SENTINEL_API_KEY on the server.</aside>
    <label>Base URL${text('base_url','https://…/v1',config.base_url)}</label>
    <label>Chat model${text('model','Optional chat model',config.model)}</label>
    <label>Embedding model${text('embedding_model','Optional embedding model',config.embedding_model)}</label>
    <button>Save Settings</button></form></details></aside>`
}

function empty() {
  const [heading, detail] = {
    Pending:['No proposals to review','Import a conversation, then ask your connected agent to nominate a memory.'],
    Memories:['No matching memories','Approved claims will appear here. Try a different search or status.'],
    Episodes:['No matching episodes','Import a conversation or adjust your search.'],
    Pinned:['No matching pins','Pin approved items in Memories to include them at session start.'],
    'Recall Log':['No decisions yet','Run a test turn to see how the Sentinel works.']
  }[page]
  return `<div class="empty"><h2>${heading}</h2><p>${detail}</p>${page === 'Pending' ? button('import','Import a transcript') : ''}</div>`
}

function pager(data) {
  const end = data.offset + data.results.length
  return `<div class="pager"><aside>${data.total ? data.offset + 1 : 0}–${end} of ${data.total}</aside>
    <div class="row">${data.offset ? button('previous','Previous') : ''}${end < data.total ? button('next','Next') : ''}</div></div>`
}

async function render() {
  const seq = ++generation
  const title = `<div class="title"><div><small>Approval Console</small><h1>${page}</h1><p>${pages[page]}</p></div>${button('refresh','Refresh')}</div>`
  view.innerHTML = title + '<p>Loading…</p>'
  try {
    let body
    if (page === 'Pending') {
      const data = await api('pending')
      body = data.map(pendingCard).join('') || empty()
    } else if (page === 'Recall Log') {
      const [entries,config] = await Promise.all([api('recall-log'),api('sentinel/config')])
      body = `<div class="columns">${testPanel(config)}<section id="entries">${entries.map(logCard).join('') || empty()}</section></div>`
    } else {
      const episodes = page === 'Episodes'
      const params = new URLSearchParams(filters)
      if (page === 'Pinned') params.set('pinned','true')
      const data = await api((episodes ? 'episodes?' : 'memories?') + params)
      body = (episodes ? importer : '') + searchForm() + pager(data) +
        (data.results.map(episodes ? episodeCard : memoryCard).join('') || empty()) +
        (data.results.length > 10 ? pager(data) : '')
    }
    if (seq === generation) {
      view.innerHTML = title + body
      if (page === 'Episodes') bindUpload()
    }
  } catch (err) {
    if (seq === generation) view.innerHTML = title + `<p class="error">${esc(err.message)}</p>`
  }
}

async function historyFor(article, id) {
  const box = article.querySelector('.history')
  const trigger = article.querySelector('[data-action=history]')
  if (!box.hidden) {
    box.hidden = true
    trigger.setAttribute('aria-expanded','false')
    return
  }
  const rows = await api('history?memory_id=' + id)
  const sections = await Promise.all(rows.reverse().map(async row => {
    const data = await api('get_sources?revision_id=' + row.revision_id)
    return `<section>${tag(row.memory_type)} ${tag(row.status,'neutral')} <time>${date(row.valid_from)} → ${date(row.valid_to)}</time>
      <h3>${esc(row.content)}</h3>${data.sources.map(evidence).join('') || '<p>Human revision without attached quotes.</p>'}</section>`
  }))
  box.querySelector('.timeline').innerHTML = sections.join('')
  box.hidden = false
  trigger.setAttribute('aria-expanded','true')
}

function confirmAction(action, article, id) {
  const forget = action === 'forget', edit = action === 'edit_approve'
  const title = forget ? 'Forget this memory?' : edit ? 'Edit & Approve' : 'Edit memory'
  const content = article.querySelector('.claim').textContent
  modal.innerHTML = `<form><h2>${title}</h2>
    ${forget ? `<strong>${esc(content)}</strong><p>This removes the memory from recall, pins and passive suggestions. Original episodes and review history remain preserved.</p>` :
    `<label>Claim<textarea name="content" rows="2" maxlength="2000" required>${esc(content)}</textarea></label>
    ${edit ? '<aside>The original verified quotes stay attached.</aside>' :
    `<label>Type<select name="memory_type">${options(types,article.dataset.type)}</select></label>
    <fieldset><legend>How should this edit be saved?</legend>
      <label><input type="radio" name="mode" value="revision" checked>Update claim (new revision)</label>
      <label><input type="radio" name="mode" value="correction">Quick correction</label>
    </fieldset>
    <div id="revision-options">
      <aside>Keep the previous claim and its sources in history. Start a new revision now.</aside>
      <details><summary>Attach new evidence</summary>
      <label>Episode ID<input name="episode"></label><label>Exact quote<textarea name="quote"></textarea></label></details>
    </div>
    <aside id="correction-note" hidden>Update the current wording or type in place. Dates and verified quotes stay attached. The audit log records the edit.</aside>`}`}
    <div class="error" role="alert"></div>
    <div class="split">${button('cancel','Cancel')}<button class="${forget ? 'danger':'primary'}">${forget ? 'Forget' : edit ? title : 'Save changes'}</button></div>
    </form>`
  modal.querySelector('[data-action=cancel]').onclick = () => modal.close()
  modal.querySelector('form').onchange = event => {
    if (event.target.name !== 'mode') return
    const quick = event.target.value === 'correction'
    $('#revision-options').hidden = quick
    $('#correction-note').hidden = !quick
  }
  modal.querySelector('form').onsubmit = async event => {
    event.preventDefault()
    const form = event.currentTarget
    const fields = Object.fromEntries(new FormData(form))
    event.submitter.disabled = true
    try {
      if (forget) await api('forget', {memory_id:id})
      else if (edit) await api('review', {proposal_id:id,action,content:fields.content})
      else {
        const data = {memory_id:id,revision_id:Number(article.dataset.revision),content:fields.content,
                      memory_type:fields.memory_type,mode:fields.mode}
        if (fields.mode === 'revision' && (fields.episode || fields.quote)) {
          data.sources = [{episode_id:fields.episode.trim(),quote:fields.quote}]
        }
        await api('memories/edit',data)
      }
      modal.close()
      await render()
      notice(forget ? 'Memory forgotten. Episodes preserved.' : fields.mode === 'correction' ? 'Correction saved.' : 'Revision saved.')
    } catch (err) {
      form.querySelector('.error').textContent = err.message
    } finally { event.submitter.disabled = false }
  }
  modal.showModal()
}

view.onclick = async event => {
  const target = event.target.closest('button[data-action]')
  if (!target) return
  const action = target.dataset.action
  const article = target.closest('article')
  const id = Number(article?.dataset.id)
  target.disabled = true
  try {
    if (action === 'import') {
      await navigate('Episodes')
      if ($('#importer')) $('#importer').open = true
      return
    }
    if (action === 'clear-file') {
      const input = $('#import input[type=file]')
      input.value = ''
      input.dispatchEvent(new Event('change'))
      return
    }
    if (['enable','disable'].includes(action)) {
      const enabled = action === 'enable'
      await api('recall_state',{memory_id:id,enabled})
      notice(enabled ? 'Recall enabled.' : 'Recall off. The memory is still in All retained.')
    }
    if (['edit_approve','forget','edit'].includes(action)) return confirmAction(action, article, id)
    if (action === 'history') return await historyFor(article, id)
    if (['approve','reject'].includes(action)) {
      await api('review',{proposal_id:id,action})
      notice(action === 'approve' ? 'Proposal approved.' : 'Proposal rejected.')
    }
    if (['pin','unpin'].includes(action)) {
      await api('pin',{memory_id:id,pinned:action === 'pin'})
      notice(action === 'pin' ? 'Memory pinned.' : 'Pin removed.')
    }
    if (action === 'clear') filters = {}
    if (['previous','next'].includes(action)) {
      filters.offset = (filters.offset || 0) + (action === 'next' ? 40 : -40)
      window.scrollTo(0,0)
    }
    await render()
  } catch (err) { notice(err.message) }
  finally { target.disabled = false }
}

view.onsubmit = async event => {
  event.preventDefault()
  const form = event.target
  const fields = Object.fromEntries(new FormData(form))
  event.submitter.disabled = true
  try {
    if (form.id === 'search') filters = fields
    if (form.id === 'import') {
      const transcript = fields.file.name ? await fields.file.text() : fields.transcript
      const data = await api('import',{session_id:fields.session_id,transcript})
      filters = {session_id:fields.session_id}
      notice(`${data.imported} imported · ${count(data.duplicates,'duplicate')}`)
    }
    if (form.id === 'settings') {
      for (const el of form.querySelectorAll('[type=number]')) fields[el.name] = el.valueAsNumber
      await api('sentinel/config',fields)
      notice('Sentinel settings saved.')
    }
    if (form.id === 'test') {
      const result = await api('sentinel/check',fields)
      const entries = await api('recall-log')
      if (!form.isConnected) return
      $('#test-result').textContent = [result.reason, result.injected?.warning, result.injected?.content].filter(Boolean).join('\n')
      $('#entries').innerHTML = entries.map(logCard).join('')
      return
    }
    await render()
  } catch (err) { notice(err.message) }
  finally { event.submitter.disabled = false }
}

if (sessionStorage.getItem(storageKey)) login(sessionStorage.getItem(storageKey))
