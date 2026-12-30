import { useEffect, useState } from 'react';
import { Fingerprint, KeyRound } from 'lucide-react';
import { browserSupportsWebAuthn, startAuthentication, startRegistration } from '@simplewebauthn/browser';

type SavedKey = {id:number; label:string; created:number; lastUsed:number|null};
const date = (seconds:number) => new Date(seconds*1000).toLocaleDateString();
const endpoint = '/api/auth/passkeys';

async function api(path:string, method='POST', data?:unknown) {
  const cookie = document.cookie.split('; ').find(item=>item.startsWith('cloudpulse_csrf='));
  const headers = new Headers();
  if (cookie && method!=='GET') headers.set('X-CSRF-Token', decodeURIComponent(cookie.split('=')[1]));
  if (data) headers.set('Content-Type','application/json');
  const response = await fetch(endpoint+path, {
    method, headers, cache:'no-store', credentials:'same-origin',
    body: data ? JSON.stringify(data) : undefined,
  });
  const payload = await response.json().catch(()=>null);
  if (!response.ok || !payload) {
    throw new Error(typeof payload?.detail==='string' ? payload.detail : 'Passkeys are unavailable. Try again later.');
  }
  return payload;
}

function explain(error:unknown) {
  if (!(error instanceof Error)) return 'Passkey request failed. Try again.';
  if (error.name==='NotAllowedError' || error.name==='AbortError') {
    return 'No passkey selected. Try again or use another sign-in method.';
  }
  if (error.name==='InvalidStateError') return 'This device already has a passkey for this account.';
  if (error.name==='Error') return error.message;
  return 'Could not use a passkey here. Try another browser or sign-in method.';
}

export default function Passkeys({account}:{account:boolean}) {
  const [supported,setSupported]=useState(false);
  const [keys,setKeys]=useState<SavedKey[]>([]);
  const [busy,setBusy]=useState(false);
  const [label,setLabel]=useState('');
  const [notice,setNotice]=useState('');
  const [confirm,setConfirm]=useState<number|null>(null);

  useEffect(()=>{
    setSupported(window.isSecureContext && browserSupportsWebAuthn());
    if (!account) return;
    let active=true;
    api('','GET').then(items=>{if(active) setKeys(items)})
      .catch(()=>{if(active) setNotice('Unable to load saved passkeys. Refresh to try again.')});
    return ()=>{active=false};
  },[account]);

  async function perform(remove?:number) {
    setNotice('');
    setBusy(true);
    try {
      if (!account) {
        const optionsJSON=await api('/login/options');
        const assertion=await startAuthentication({optionsJSON});
        await api('/login/verify','POST',assertion);
        window.location.reload();
        return;
      }
      if (remove!==undefined) {
        await api('/'+remove,'DELETE');
        setConfirm(null);
        setKeys(items=>items.filter(k=>k.id!==remove));
        setNotice('Passkey removed from this account. You can also remove it from your password manager.');
      } else {
        const optionsJSON=await api('/register/options');
        const credential=await startRegistration({optionsJSON});
        await api('/register/verify','POST',{credential,label:label.trim() || 'My passkey'});
        setLabel('');
        setNotice('Passkey added. You can use it the next time you sign in.');
        setKeys(await api('','GET'));
      }
    } catch(error) {
      setNotice(explain(error));
    } finally {
      setBusy(false);
    }
  }

  const message=notice && <p className="oauth-notice" role="status">{notice}</p>;
  if (!account) return supported ? <>
    <button type="button" disabled={busy} onClick={()=>perform()}>
      <Fingerprint size={18} aria-hidden="true"/>{busy?'Waiting for your device…':'Sign in with a passkey'}
    </button>
    {message}
  </> : null;

  return <section className="passkey-manager" aria-label="Passkeys">
    <h3><KeyRound size={17} aria-hidden="true"/>Passkeys</h3>
    <p>Use your screen lock, fingerprint or security key to sign in.</p>
    {keys.map(key=><div className="passkey-row" key={key.id}>
      <div><b>{key.label}</b><small>{key.lastUsed?'Last used '+date(key.lastUsed):'Added '+date(key.created)}</small></div>
      {confirm===key.id ? <div className="passkey-confirm">
        <span>Remove this passkey?</span>
        <button type="button" disabled={busy} onClick={()=>setConfirm(null)}>Cancel</button>
        <button type="button" disabled={busy} onClick={()=>perform(key.id)}>Confirm removal</button>
      </div> : <button type="button" disabled={busy} onClick={()=>setConfirm(key.id)}>Remove</button>}
    </div>)}
    {supported ? <div className="passkey-new">
      <label>Passkey name (optional)
        <input value={label} maxLength={60} placeholder="My laptop" onChange={e=>setLabel(e.target.value)}/>
      </label>
      <button type="button" disabled={busy} onClick={()=>perform()}>
        <Fingerprint size={18} aria-hidden="true"/>{busy?'Please wait…':'Add passkey'}
      </button>
    </div> : <p>This browser does not support passkeys.</p>}
    {message}
  </section>;
}
