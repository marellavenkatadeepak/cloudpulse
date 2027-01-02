import {useEffect,useState} from 'react'
import {Activity,Network,ArrowRight,GitPullRequest,BookOpen,FileDown} from 'lucide-react'
import {draft,github,type Proposal} from './rollback'
import './reliability.css'

type Service={id:number;name:string;status:string}
type Event={id:number;monitor_id:number;monitor:string|null;status:string;started_at:string}
type Config={repo:string;path:string;depends:number[]}
type Summary={id:number;monitor:number;name:string;approved:boolean;label:string;generated:string}
type Data={maps:Record<number,Config>;books:Summary[];labels:string[]}
type Book=Summary & {
  samples:{time:string;ok:boolean;code:number|null;ms:number|null}[]
  report:string;runbook:string;evidence:string[];prior:null|{id:number;runbook:string}
  change:{repo:string;commits:{sha:string;when:string;title:string}[];gaps:string[];proposal:Proposal|null;
    review:null|{lines:number;total:number;findings:{title:string;severity:string;path:string;line:number;advice:string}[]}}
}
type Props={monitors:Service[];incidents:Event[];request:<T>(path:string,init?:RequestInit)=>Promise<T>}
const empty:Config={repo:'',path:'',depends:[]}
const post=(body?:unknown)=>({method:'POST',body:JSON.stringify(body)})
const message=(e:unknown)=>e instanceof Error?e.message:'Request failed. Please retry.'

function Rollback({proposal:p,replay}:{proposal:Proposal;replay:boolean}){
  const [accepted,setAccepted]=useState(false),[token,setToken]=useState(''),[busy,setBusy]=useState(false)
  const [url,setUrl]=useState(''),[err,setErr]=useState('')
  async function submit(){
    if(!accepted||!token.trim()||busy)return
    setBusy(true);setErr('')
    const git=github(token.trim())
    setToken('')
    try{setUrl(await draft(p,git,true))}
    catch(e){setErr(message(e))}
    finally{setBusy(false)}
  }
  return <details className="rb">
    <summary><GitPullRequest size={16}/> Review rollback · {p.sha.slice(0,8)}</summary>
    <p>Restore {p.repo} to {p.parent.slice(0,8)} on a new branch. This reverses every file in this commit. Check deployment history first.</p>
    {p.files.map(file=><div key={file.path}><strong>{file.path}</strong>
      <pre>{file.diff.split('\n').map((line,i)=>{
        const sign=line[0]==='+'?'-':line[0]==='-'?'+':''
        return <span key={i} className={sign==='+'?'plus':sign==='-'?'minus':''}>{sign?sign+line.slice(1):line.replace(/^@@ -(\S+) \+(\S+) @@/,'@@ -$2 +$1 @@')}{'\n'}</span>
      })}</pre></div>)}
    {replay?<a href="https://github.com/marellavenkatadeepak/cloudpulse-sre-demo/pull/1" target="_blank" rel="noreferrer">View the synthetic draft PR ↗</a>:url?<a href={url} target="_blank" rel="noreferrer">View draft pull request ↗</a>:<>
      <label className="ck"><input type="checkbox" checked={accepted} disabled={busy} onChange={e=>{setAccepted(e.target.checked);setToken('')}}/>I reviewed this entire rollback and approve a new branch and draft PR only.</label>
      {accepted&&<><p>Use a short-lived, fine-grained GitHub token limited to this repository with Contents and Pull requests read/write. It goes directly to GitHub and is cleared on submission. Branch creation can trigger repository workflows.</p>
        <input type="password" placeholder="GitHub token for this repository" aria-label="GitHub token" autoComplete="off" value={token} disabled={busy} onChange={e=>setToken(e.target.value)}/>
        <button className="btn primary" disabled={busy||!token.trim()} onClick={submit}>{busy?'Checking GitHub…':'Create draft PR'}</button></>}
      {err&&<p role="alert">{err}</p>}
    </>}
  </details>
}

function Report({book:b,labels,save,busy}:{book:Book;labels:string[];save:(body:unknown)=>void;busy:boolean}){
  const [text,setText]=useState(b.runbook),[label,setLabel]=useState(b.label)
  const {review,commits,repo,gaps,proposal}=b.change
  function download(){
    const link=document.createElement('a')
    const file=new Blob([b.report,'\n\n## '+(b.approved?'Approved':'Draft')+' runbook · '+b.label+'\n'+b.runbook],{type:'text/markdown'})
    link.href=URL.createObjectURL(file);link.download='incident-'+(b.id||'replay')+'.md';link.click()
    setTimeout(()=>URL.revokeObjectURL(link.href),1000)
  }
  return <article className="casefile">
    <div className="srrow"><small>{b.id?'INCIDENT #'+b.id:'SYNTHETIC REPLAY'} / {b.name}</small>
      <button className="btn ghost" onClick={download}><FileDown size={14}/> Export report</button></div>
    <h2>{b.label}</h2><p>{b.approved?'Human-reviewed diagnosis':'Local ML hypothesis · verify against deployment history'} · {new Date(b.generated).toLocaleString()}</p>
    <div className="signals">{b.samples.map((s,i)=><span key={i} title={s.time+' · '+(s.ms??'—')+' ms'} className={s.ok?'ok':'fail'}>{s.code??'ERR'}</span>)}</div>
    <p>{b.evidence[0]}</p><p>{b.evidence[1]}</p>
    {b.evidence.slice(2).filter(s=>s.startsWith('Dependencies')).map(s=><p key={s}>{s}</p>)}
    <div className="sreCols">
      <section><h3>Change history</h3><p>{repo||'No repository'} · 24 hours before onset · up to 5 commits</p>
        {commits.map((c,i)=><a key={c.sha} className="commitRow" href={'https://github.com/'+repo+'/commit/'+c.sha} target="_blank" rel="noreferrer">
          <small>{i===0?'LATEST CHANGE · ':''}{c.sha.slice(0,8)} · {new Date(c.when).toLocaleString()}</small>{c.title} ↗</a>)}
        {gaps.map(g=><p className="gap" key={g}>{g}</p>)}
      </section>
      <section><h3>CodeLens review</h3>
        {review?<><p>{review.lines} added lines scanned · {review.total} findings</p>
          {review.findings.map((f,i)=><div className="finding" key={i}><small>{f.severity} / {f.path}:{f.line}</small><b>{f.title}</b><p>{f.advice}</p></div>)}</>:<p>No patch analysis available.</p>}
      </section>
    </div>
    {proposal&&<Rollback proposal={proposal} replay={!b.id}/>}
    <details><summary>Incident report</summary><pre>{b.report}</pre></details>
    <details open><summary><BookOpen size={16}/> Recovery runbook · {b.approved?'Approved':'Draft'}</summary>
      {b.prior&&<details><summary>Previous approved steps · #{b.prior.id}</summary><pre>{b.prior.runbook}</pre></details>}
      {b.id?<><label>Reviewed cause<select value={label} onChange={e=>setLabel(e.target.value)}>
        {Array.from(new Set([b.label,...labels])).map(l=><option key={l}>{l}</option>)}</select></label>
        <textarea aria-label="Recovery steps" rows={8} value={text} maxLength={3000} onChange={e=>setText(e.target.value)}/>
        <button className="btn primary" disabled={busy||text.trim().length<5||!labels.includes(label)} onClick={()=>save({label,instructions:text})}>Approve and save runbook</button>
        <p>Approved cases inform future diagnoses for this monitor. Keep secrets out of recovery steps.</p></>:<pre>{text}</pre>}
    </details>
  </article>
}

export default function Reliability({monitors,incidents,request}:Props){
  const [open,setOpen]=useState(false),[mid,setMid]=useState(0),[data,setData]=useState<Data>({maps:{},books:[],labels:[]})
  const [book,setBook]=useState<Book|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[ok,setOk]=useState('')
  const [config,setConfig]=useState<Config>(empty),[revision,refresh]=useState(0)
  const current=monitors.find(m=>m.id===mid)??monitors[0]
  const id=current?.id
  useEffect(()=>{
    if(!open)return
    let alive=true
    request<Data>('/api/sre').then(info=>{if(alive)setData(info)}).catch(e=>{if(alive)setError(message(e))})
    return ()=>{alive=false}
  },[open,revision,monitors.length])
  useEffect(()=>{setConfig(data.maps[id]??empty)},[id,data.maps])
  useEffect(()=>{setBook(null);setOk('');setError('')},[id])
  async function run(path:string,init?:RequestInit){
    setBusy(true);setError('');setOk('')
    try{
      if(path.startsWith('map/')){
        await request('/api/sre/'+path,init)
        setOk('Service mapping saved.');setBook(null)
      } else {
        const result=await request<Book>('/api/sre/'+path,init)
        setBook(result)
        if(path.startsWith('books/')&&init)setOk('Approved runbook saved.')
      }
      refresh(v=>v+1)
    }catch(e){setError(message(e))}
    finally{setBusy(false)}
  }
  const nearby=monitors.filter(m=>m.id!==id)
  const callers=nearby.filter(m=>data.maps[m.id]?.depends.includes(id))
  const targets=nearby.filter(m=>config.depends.includes(m.id))
  const node=(m:Service)=><button type="button" key={m.id} className={'node '+m.status} onClick={()=>setMid(m.id)} disabled={busy||m.id===id}><i/>{m.name}<small>{m.status}</small></button>
  const events=incidents.filter(e=>e.monitor_id===id)
  return <section className="sre">
    <button className="srTop" aria-expanded={open} onClick={()=>setOpen(!open)}><Network size={19}/><b>Incident workbench</b>
      <span>Service map · Diagnosis · CodeLens</span><strong>{open?'Close −':'Explore +'}</strong></button>
    {open&&<div className="srBody">
      <div className="srrow"><h2>Service dependencies</h2>
        <button className="btn ghost" onClick={()=>run('demo',post())} disabled={busy}>Replay sample outage <ArrowRight size={15}/></button></div>
      <p><a href="https://marellavenkatadeepak.github.io/marella-portfolio/cloudpulse.mp4" target="_blank" rel="noopener noreferrer">Watch the one-minute checkout replay ↗</a> · <a href="https://github.com/marellavenkatadeepak/cloudpulse/blob/main/INCIDENT_WORKBENCH.md" target="_blank" rel="noopener noreferrer">Transcript</a></p>
      {current?<><label>Focus service<select disabled={busy} value={id} onChange={e=>setMid(Number(e.target.value))}>
        {monitors.map(m=><option value={m.id} key={m.id}>{m.name}</option>)}</select></label>
        <div className="srGraph">
          <div><small>CALLERS</small>{callers.length?callers.map(node):<p>None mapped</p>}</div>
          <ArrowRight/><div><small>SELECTED</small>{node(current)}</div>
          <ArrowRight/><div><small>DEPENDS ON</small>{targets.length?targets.map(node):<p>None mapped</p>}</div>
        </div>
        <details><summary>Map dependencies and GitHub repository</summary>
          <fieldset disabled={busy}>
            <div className="sreCols"><label>Public GitHub repository<input placeholder="owner/repository" value={config.repo} onChange={e=>setConfig({...config,repo:e.target.value})}/></label>
            <label>Service path (optional)<input placeholder="services/checkout" value={config.path} onChange={e=>setConfig({...config,path:e.target.value})}/></label></div>
            <p>Which services does {current.name} call? Select dependencies, then save. Investigating sends the most recent matching public commit’s patch to CodeLens.</p>
            {nearby.map(m=><label className="ck" key={m.id}><input type="checkbox" checked={config.depends.includes(m.id)} onChange={e=>setConfig({...config,depends:e.target.checked?[...config.depends,m.id]:config.depends.filter(k=>k!==m.id)})}/>{m.name}</label>)}
            <button className="btn primary" onClick={()=>run('map/'+id,post(config))}>Save mapping</button>
          </fieldset>
        </details>
        <div className="sreCols">
          <section><h3>Recent incidents</h3>{events.length?events.map(i=><button className="srLink" key={i.id} disabled={busy} onClick={()=>run('investigate/'+i.id,post())}>
            <Activity size={15}/> #{i.id} · {i.status} · {i.started_at.slice(0,16).replace('T',' ')} UTC <b>Investigate →</b></button>):<p>No recent incidents for this monitor.</p>}</section>
          <section><h3>Reports & runbooks</h3>{data.books.some(r=>r.monitor===id)?data.books.filter(r=>r.monitor===id).map(r=><button className="srLink" key={r.id} disabled={busy} onClick={()=>run('books/'+r.id)}>
            #{r.id} · {r.label}<b>{r.approved?'Approved':'Draft'} →</b></button>):<p>Investigate a failure to generate a report.</p>}</section>
        </div>
      </>:<p>Add a monitor to map services, or replay a synthetic checkout failure with a real public GitHub diff.</p>}
      {busy&&<p role="status">Working…</p>}{error&&<p role="alert">{error}</p>}{ok&&<p role="status">{ok}</p>}
      {book&&<Report key={book.id+'-'+book.generated+'-'+revision} book={book} labels={data.labels} save={body=>run('books/'+book.id,post(body))} busy={busy}/>}
    </div>}
  </section>
}
