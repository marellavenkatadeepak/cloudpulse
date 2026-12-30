import { useEffect, useState } from 'react';
import Passkeys from './Passkeys';
import GithubIcon from './GithubIcon';

const names = {google: 'Google', github: 'GitHub'};
type Provider = keyof typeof names;
const notices: Record<string, string> = {
  existing: 'Sign in with your original method, then open Sign-in methods to connect this account.',
  conflict: 'That sign-in method is already linked. Use the original account.',
  expired: 'Your sign-in request expired. Please try again.',
  disabled: 'Account access is restricted. Contact the workspace administrator.',
  cancelled: 'Sign-in cancelled. You can try again.',
  unavailable: 'This provider is unavailable. Please use email.',
  failed: 'Could not verify your account. Check your primary email and try again.',
  linked: 'Sign-in method connected.',
};

function Mark({provider}:{provider:Provider}) {
  if(provider==='github') return <GithubIcon size={18}/>;
  return <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true">
    <path fill="#4285f4" d="M23 12.3q0-1.2-.2-2.3H12v4.4h6.2a5.3 5.3 0 0 1-2.3 3.5l3.7 2.8Q23 17.5 23 12.3"/>
    <path fill="#34a853" d="M12 23.5q4.6 0 7.6-2.8l-3.7-2.8a7 7 0 0 1-10.4-3.7l-3.8 3A11.5 11.5 0 0 0 12 23.5"/>
    <path fill="#fbbc05" d="M5.5 14.2a7 7 0 0 1 0-4.4l-3.8-3a11.5 11.5 0 0 0 0 10.4z"/>
    <path fill="#ea4335" d="M12 5.1q2.7 0 4.6 1.8l3.4-3.3A11.5 11.5 0 0 0 1.7 6.8l3.8 3A7 7 0 0 1 12 5.1"/>
  </svg>;
}

export default function SocialAuth({account=false}:{account?:boolean}) {
  const [providers,setProviders]=useState<Provider[]>([]);
  const [google,setGoogle]=useState<() => Promise<string>>();
  const [linked,setLinked]=useState<string[]>([]);
  const [notice,setNotice]=useState('');
  const [busy,setBusy]=useState(false);
  useEffect(()=>{
    const query=new URL(location.href);
    const status=query.searchParams.get('signin');
    if(status){
      setNotice(Object.prototype.hasOwnProperty.call(notices,status)?notices[status]:'');
      query.searchParams.delete('signin');
      history.replaceState(history.state,'',query);
    }
    let alive=true;
    async function list(path:string) {
      const response=await fetch('/api/auth/'+path,{cache:'no-store'});
      if(!response.ok) return [];
      const entries=await response.json();
      return Array.isArray(entries)?entries:[];
    }
    list('providers').then(async items=>{
      if(alive && items.includes('google')) {
        setProviders(items.includes('github')?['github']:[]);
        const response=await fetch('/api/auth/firebase',{cache:'no-store'});
        if(!response.ok) return;
        const config=await response.json();
        if(config) {
          const {prepareGoogle}=await import('./googleLogin');
          if(!alive) return;
          const login=prepareGoogle(config);
          setGoogle(()=>login);
        }
      }
      if(alive) setProviders((['google','github'] as const).filter(key=>items.includes(key)));
    }).catch(()=>{});
    if(account) list('connections').then(items=>{if(alive)setLinked(items)}).catch(()=>{});
    return ()=>{alive=false};
  },[account]);

  async function link(provider:Provider) {
    setBusy(true);
    try {
      const cookie=document.cookie.split('; ').find(c=>c.startsWith('cloudpulse_csrf='));
      if(provider==='google' && google) {
        const idToken=await google();
        const response=await fetch('/api/auth/firebase',{
          method:'POST',
          headers:{'Content-Type':'application/json','X-CSRF-Token':decodeURIComponent(cookie?.split('=')[1]||'')},
          body:JSON.stringify({idToken,link:account}),
        });
        if(!response.ok) throw Error();
        const {status}=await response.json();
        if(status==='success'||status==='linked') location.assign('/?signin='+status);
        else { setBusy(false); setNotice(notices[status]||notices.failed); }
        return;
      }
      const response=await fetch('/api/auth/'+provider+'/link',{
        method:'POST',headers:{'X-CSRF-Token':decodeURIComponent(cookie?.split('=')[1]||'')},
      });
      if(!response.ok) throw Error();
      location.assign((await response.json()).url);
    } catch (error) {
      setBusy(false);
      if(provider==='google' && google) {
        const code=(error as {code?:string}).code;
        setNotice(code==='auth/popup-closed-by-user'?notices.cancelled:
          code==='auth/popup-blocked'?'Allow pop-ups for this site and try again.':notices.failed);
        return;
      }
      setNotice('Could not connect your account. Sign in again and retry.');
    }
  }

  const message=notice && <p role="status" className="oauth-notice">{notice}</p>;
  if(account) return <div className="oauth-account">
    <details open={!!notice}><summary>Sign-in methods</summary>
      <Passkeys account/>
      <div className="oauth-actions">{providers.map(p=>
        <button type="button" key={p} disabled={busy||linked.includes(p)} onClick={()=>link(p)}>
          <Mark provider={p}/>{linked.includes(p)?names[p]+' connected':'Connect '+names[p]}
        </button>)}</div>
      {message}
    </details>
  </div>;
  return <div className="oauth-actions">
    <Passkeys account={false}/>
    {providers.map(p=>p==='google' && google ?
      <button key={p} type="button" disabled={busy} onClick={()=>link(p)}><Mark provider={p}/>Continue with Google</button>
      : <a key={p} href={'/api/auth/'+p+'/start'}><Mark provider={p}/>Continue with {names[p]}</a>)}
    {message}
    <div className="oauth-separator">or use email</div>
  </div>;
}
