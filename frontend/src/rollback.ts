// GitHub only receives the repository and Git objects. No incident details leave the workspace.
export type Proposal = {repo:string;sha:string;parent:string;files:{path:string;diff:string}[]}
export type Git = (path:string, data?:Record<string,unknown>)=>Promise<any>

export function github(token:string):Git {
  return async(path,data)=>{
    const response=await fetch('https://api.github.com/'+path,{
      method:data?'POST':'GET',redirect:'error',cache:'no-store',credentials:'omit',
      headers:{Authorization:'Bearer '+token,Accept:'application/vnd.github+json','Content-Type':'application/json'},
      body:data?JSON.stringify(data):undefined
    })
    if(!response.ok) throw Error('GitHub '+response.status+'. Check repository access and existing draft PRs.')
    return response.json()
  }
}

export async function draft(p:Proposal,git:Git,approved:boolean):Promise<string> {
  if(!approved) throw Error('Review and approve the rollback first.')
  if(!/^[\w-]+\/[\w.-]+$/.test(p.repo)||p.repo.endsWith('/..')||p.repo.endsWith('/.')||
      ![p.sha,p.parent].every(s=>/^[a-f0-9]{40}$/.test(s))) throw Error('Invalid change.')
  const base='repos/'+p.repo
  const meta=await git(base)
  if(meta.private||meta.full_name.toLowerCase()!==p.repo.toLowerCase()) throw Error('Repository mismatch.')
  const branch=meta.default_branch
  const latest=async()=> (await git(base+'/commits/'+encodeURIComponent(branch))).sha
  const change=await git(base+'/commits/'+p.sha)
  if(change.parents.length!==1||change.parents[0].sha!==p.parent||
      !p.files.length||p.files.length>8||change.files.length!==p.files.length||
      change.files.some((f:any,i:number)=>f.status!=='modified'||f.filename.startsWith('.github/')||
        f.filename!==p.files[i].path||!f.patch||f.patch!==p.files[i].diff||
        f.patch.split('\n').filter((l:string)=>/^[+-]/.test(l)).length!==f.changes))
    throw Error('The complete change could not be verified. Review it manually.')
  if(await latest()!==p.sha) throw Error('The default branch has moved. Review the newer changes manually.')
  const head='cloudpulse/revert-'+p.sha.slice(0,12)
  const prev=await git(base+'/git/commits/'+p.parent)
  const existing=await git(base+'/pulls?state=open&head='+encodeURIComponent(meta.owner.login+':'+head))
  if(existing.length) throw Error('A pull request already exists for this rollback.')
  const commit=await git(base+'/git/commits',{message:'Restore the tree before '+p.sha,tree:prev.tree.sha,parents:[p.sha]})
  if(await latest()!==p.sha) throw Error('The default branch has moved. No branch was created.')
  await git(base+'/git/refs',{ref:'refs/heads/'+head,sha:commit.sha})
  try {
    if(await latest()!==p.sha) throw Error()
    const result=await git(base+'/pulls',{title:'Restore state before '+p.sha.slice(0,8),base:branch,head,draft:true,
      body:'CloudPulse rollback candidate reviewed with CodeLens. Reverts '+p.sha+'. Confirm the deployed revision and check service health in staging before merging. Correlation alone does not establish cause.'})
    return 'https://github.com/'+p.repo+'/pull/'+Number(result.number)
  } catch {
    throw Error('Branch '+head+' was created. Check it on GitHub before opening a PR manually.')
  }
}
