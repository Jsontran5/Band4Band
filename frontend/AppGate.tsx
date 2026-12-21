import {useEffect,useRef,useState,type FormEvent,type ReactNode} from 'react'
import {trapDialogFocus} from './dialogFocus'
import {Icon} from './icons'

type Status={enabled:boolean;locked:boolean;unavailable:boolean;retry_after:number}
export type LockControls={enabled:boolean;lock:()=>void;settings:()=>void}
const eventKey='finance-app-lock-event'

async function access(path:string,body?:object,signal?:AbortSignal):Promise<Status> {
  const response=await fetch('/api/app-lock/'+path,{signal,method:body?'POST':'GET',cache:'no-store',headers:body?{'Content-Type':'application/json','X-Finance-Request':'1'}:{},body:body?JSON.stringify(body):undefined})
  const data=await response.json()
  if(!response.ok) {
    if(data.code==='app_locked')window.dispatchEvent(new Event('finance-app-locked'))
    const wait=response.headers.get('Retry-After')
    throw new Error(response.status===429&&wait?'Too many attempts. Try again in '+wait+' seconds.':typeof data.detail==='string'?data.detail:'Could not update app lock. Try again.')
  }
  return data
}

function PinSettings({enabled,close,saved}:{enabled:boolean;close:()=>void;saved:(status:Status)=>void}) {
  const dialog=useRef<HTMLDialogElement>(null)
  const [current,setCurrent]=useState('')
  const [pin,setPin]=useState('')
  const [confirmation,setConfirmation]=useState('')
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  useEffect(()=>{dialog.current?.showModal();dialog.current?.querySelector<HTMLInputElement>('input')?.focus()},[])
  useEffect(()=>{if(error&&!busy)dialog.current?.querySelector<HTMLInputElement>('input')?.focus()},[error,busy])
  async function save(event:FormEvent) {
    event.preventDefault()
    if(pin!==confirmation){setError('The new PINs do not match.');return}
    setBusy(true);setError('')
    try {saved(await access('configure',{pin,confirmation,current_pin:current}))}
    catch(failure){setError((failure as Error).message)}
    finally{setCurrent('');setPin('');setConfirmation('');setBusy(false)}
  }
  async function disable() {
    setBusy(true);setError('')
    try{saved(await access('disable',{current_pin:current}))}
    catch(failure){setError((failure as Error).message)}
    finally{setCurrent('');setBusy(false)}
  }
  return <dialog className="pin-settings" ref={dialog} aria-labelledby="pin-settings-title" onKeyDown={trapDialogFocus} onCancel={event=>{event.preventDefault();if(!busy)close()}}>
    <div className="dialog-heading"><h2 id="pin-settings-title">{enabled?'PIN settings':'Set up app PIN'}</h2><button type="button" className="icon" aria-label="Close PIN settings" disabled={busy} onClick={close}>×</button></div>
    <p className="muted">Lock Finance on startup or whenever you press Lock app. There is no automatic inactivity lock.</p>
    <form onSubmit={event=>void save(event)}><fieldset disabled={busy}>
      {enabled&&<label>Current PIN<input type="password" inputMode="numeric" autoComplete="current-password" pattern="[0-9]{6,12}" minLength={6} maxLength={12} value={current} onChange={event=>setCurrent(event.target.value)} required/></label>}
      <label>{enabled?'New PIN':'PIN'}<input type="password" inputMode="numeric" autoComplete="new-password" pattern="[0-9]{6,12}" minLength={6} maxLength={12} value={pin} onChange={event=>setPin(event.target.value)} required/></label>
      <label>Confirm new PIN<input type="password" inputMode="numeric" autoComplete="new-password" pattern="[0-9]{6,12}" minLength={6} maxLength={12} value={confirmation} onChange={event=>setConfirmation(event.target.value)} required/></label>
      <small>Use 6–12 digits. This hides the app and blocks its API while locked; it does not encrypt databases or backups. The PIN is local to this installation.</small>
      {error&&<p role="alert">{error}</p>}
      <div className="form-actions">{enabled&&<button type="button" className="secondary" disabled={!/^[0-9]{6,12}$/.test(current)} onClick={()=>void disable()}>Remove PIN</button>}<button type="button" className="secondary" onClick={close}>Cancel</button><button type="submit" className="primary">{busy?'Saving…':enabled?'Change PIN':'Enable PIN'}</button></div>
    </fieldset></form>
  </dialog>
}

export function AppGate({children}:{children:(controls:LockControls)=>ReactNode}) {
  const [status,setStatus]=useState<Status>()
  const [error,setError]=useState('')
  const [pin,setPin]=useState('')
  const [busy,setBusy]=useState(false)
  const [settings,setSettings]=useState(false)
  const [notice,setNotice]=useState('')
  const unlockInput=useRef<HTMLInputElement>(null)
  const pendingLock=useRef(false)
  const channel=useRef<BroadcastChannel|null>(null)
  const statusVersion=useRef(0)
  function announce(kind:'locking'|'locked'|'settings') {
    channel.current?.postMessage(kind)
    try{localStorage.setItem(eventKey,JSON.stringify({kind,nonce:Math.random()}))}catch{/* BroadcastChannel still works when storage is unavailable. */}
  }
  function hide() {
    statusVersion.current++
    setSettings(false);setPin('');setNotice('')
    setStatus(previous=>({...previous,enabled:true,locked:true,unavailable:previous?.unavailable??false,retry_after:0}))
  }
  async function check() {
    if(pendingLock.current)return
    const version=++statusVersion.current
    // WebKit may invalidate idle loopback connections during suspension.
    // Only retry the read. Never replay a lock, PIN attempt or financial write.
    const delays=document.querySelector('meta[name="band4band-ios"]')?[0,200,500,1000,1800]:[0]
    for(const delay of delays) {
      if(delay)await new Promise(resolve=>window.setTimeout(resolve,delay))
      if(version!==statusVersion.current||pendingLock.current)return
      try {
        const next=await access('status',undefined,delays.length>1?AbortSignal.timeout(2500):undefined)
        if(version===statusVersion.current){setStatus(next);setError('')}
        return
      } catch {
        if(version!==statusVersion.current)return
        setStatus(undefined)
        setError('')
      }
    }
    setError('Could not check app lock. Retry to continue.')
  }
  async function lock() {
    pendingLock.current=true;hide();setError('');announce('locking')
    try{const next=await access('lock',{});pendingLock.current=false;setStatus(next);announce('locked')}
    catch{setError('The screen is hidden, but the server lock was not confirmed. Retry locking before leaving this computer.')}
  }
  useEffect(()=>{
    void check()
    void fetch('/api/appearance',{cache:'no-store'}).then(response=>response.json()).then(value=>{if(['light','dark'].includes(value.theme))document.documentElement.dataset.theme=value.theme}).catch(()=>{})
    function receive(kind:string) {
      if(kind==='locking'){pendingLock.current=true;hide()}
      else if(kind==='locked'){pendingLock.current=false;hide()}
      else if(kind==='settings')void check()
    }
    if(typeof BroadcastChannel!=='undefined'){
      channel.current=new BroadcastChannel(eventKey)
      channel.current.onmessage=event=>receive(String(event.data))
    }
    function storage(event:StorageEvent){if(event.key===eventKey&&event.newValue){try{receive(JSON.parse(event.newValue).kind)}catch{/* Ignore unrelated/malformed browser events. */}}}
    function denied(){hide();if(!pendingLock.current)void check()}
    function visible(){if(document.visibilityState==='visible')void check()}
    function restored(event:PageTransitionEvent){if(event.persisted){setStatus(undefined);void check()}}
    window.addEventListener('storage',storage)
    window.addEventListener('finance-app-locked',denied)
    window.addEventListener('band4band-resumed',visible)
    window.addEventListener('focus',visible)
    document.addEventListener('visibilitychange',visible)
    window.addEventListener('pageshow',restored)
    return()=>{statusVersion.current++;channel.current?.close();channel.current=null;window.removeEventListener('storage',storage);window.removeEventListener('finance-app-locked',denied);window.removeEventListener('band4band-resumed',visible);window.removeEventListener('focus',visible);document.removeEventListener('visibilitychange',visible);window.removeEventListener('pageshow',restored)}
  },[])
  useEffect(()=>{if(status?.locked&&!busy)unlockInput.current?.focus()},[status?.locked,busy])
  async function unlock(event:FormEvent) {
    event.preventDefault();setBusy(true);setError('')
    try{const next=await access('unlock',{pin});setStatus(next)}catch(failure){setError((failure as Error).message)}
    finally{setPin('');setBusy(false)}
  }
  if(!status||status.locked)return <main className="app-lock-screen"><section className="app-lock-card" aria-labelledby="app-lock-title"><span className="app-lock-symbol"><Icon name="lock"/></span><p className="app-lock-brand">Personal Finance</p><h1 id="app-lock-title">{status?'Finance is locked':'Opening Finance'}</h1>
    <p className="muted">{status?'Enter your PIN to view your finances.':'Checking access before loading your data.'}</p>
    {error&&<p role="alert">{error}</p>}
    {pendingLock.current?<button className="primary" onClick={()=>void lock()}>Retry locking</button>:!status?<button className="secondary" onClick={()=>void check()}>Retry</button>:status.unavailable?<p className="muted">Stop the app and use the local PIN reset command to repair the lock settings. Your financial data is unchanged.</p>:<form onSubmit={event=>void unlock(event)}><label>PIN<input ref={unlockInput} key="unlock-pin" type="password" inputMode="numeric" autoComplete="current-password" autoFocus pattern="[0-9]{6,12}" minLength={6} maxLength={12} value={pin} onChange={event=>setPin(event.target.value)} required disabled={busy}/></label><button type="submit" className="primary" disabled={busy}>{busy?'Unlocking…':'Unlock Finance'}</button></form>}
    {status&&<small>Forgot your PIN? Stop Finance, then follow the PIN reset instructions in the README. Your data stays on this computer.</small>}
  </section></main>
  return <>{children({enabled:status.enabled,lock:()=>void lock(),settings:()=>setSettings(true)})}{notice&&<p className="app-lock-notice" role="status">{notice}<button aria-label="Dismiss PIN notice" onClick={()=>setNotice('')}>×</button></p>}{settings&&<PinSettings enabled={status.enabled} close={()=>setSettings(false)} saved={next=>{setStatus(next);setSettings(false);setNotice(next.enabled?'PIN saved. Finance will lock on startup; use Lock app when you step away.':'PIN removed. Finance will open without a lock.');announce('settings')}}/>}</>
}
