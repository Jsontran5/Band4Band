// Included only by the installed demo shell. No dependency on a particular React build.
(() => {
  const token = new URLSearchParams(location.hash.slice(1)).get('preview')
  if (!token) return
  let active = false, version = 0, busy = false
  const panel = document.createElement('p')
  const button = document.createElement('button')
  button.className = 'secondary small'
  button.type = 'button'
  const label = document.createElement('span')
  panel.append(button, label)
  const attach = () => {
    const target = document.querySelector('.workspace-info')
    if (target && panel.parentElement !== target) target.append(panel)
  }
  new MutationObserver(attach).observe(document.body, {childList: true, subtree: true})
  attach()
  async function control(action) {
    if (busy) return
    busy = true
    try {
      const response = await fetch('/api/ios-preview/control?action=' + action, {
        method: 'POST', headers: {'X-Finance-Request':'1', 'X-Preview-Token':token}
      })
      if (response.status === 409) {
        label.textContent = '  USB preview requires a demo without a PIN.'
        return
      }
      if (!response.ok) throw new Error()
      const state = await response.json()
      if (action === 'stop' || (active && state.version !== version)) {
        location.reload()
        return
      }
      version = state.version
      active = !!state.code
      button.textContent = active ? 'Stop live reload' : 'Start USB live reload'
      label.textContent = active ? '  Pairing code ' + state.code : ''
    } catch {
      button.textContent = active ? 'Stop live reload' : 'Start USB live reload'
      label.textContent = '  Waiting for the app'
    } finally {
      busy = false
    }
  }
  button.onclick = () => control(active ? 'stop' : 'start')
  button.textContent = 'Start USB live reload'
  control('status')
  setInterval(() => {
    if (active && !document.hidden) control('status')
  }, 900)
})()
