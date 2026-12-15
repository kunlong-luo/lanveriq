import { canonicalConsoleOrigin, type BrowserFetch } from './staged-console-read';
import { createStagedNextConsoleAuth } from './staged-console-auth';
import { isCanonicalUuid } from './uuid';

export type ManagedGroup = Readonly<{id:string;name:string}>;
export type ManagedMember = Readonly<{id:string;login:string;enabled:boolean;roles:readonly string[]}>;
export type ManagementAudit = Readonly<{id:string;actorId:string;resourceId:string|null;
  action:string;outcome:'allowed'|'denied';recordedAt:string}>;
export type ManagementPage<T> = Readonly<{items:readonly T[];nextCursor:string|null}>;
export type ManagedRole = 'it_operator'|'security_auditor';
export type AdmissionBinding = Readonly<{id:string;group:string;requester:string;target:string;role:ManagedRole}>;
export type AdmissionReceipt = Readonly<{binding:AdmissionBinding;approver:string|null;
  state:'pending'|'approved'|'consumed'|'revoked'|'expired'}>;
export const validAdmissionId = (value:string) => id(value);
export type ManagementAction =
  | {kind:'rename';group:ManagedGroup;name:string}
  | {kind:'role';group:ManagedGroup;member:ManagedMember;role:ManagedRole;grant:boolean}
  | {kind:'sessions';group:ManagedGroup;member:ManagedMember}
  | {kind:'remove';group:ManagedGroup;member:ManagedMember}
  | {kind:'device';id:string;label:string};

const id = (v:unknown):v is string => isCanonicalUuid(v) && v===v.toLowerCase() &&
  v!=='00000000-0000-0000-0000-000000000000';
const bounded = (v:unknown,max:number):v is string => typeof v==='string' &&
  v.length>0 && Array.from(v).length<=max && !/[\p{Cc}\p{Cf}\p{Cs}]/u.test(v);
function object(v:unknown):Record<string,unknown> {
  if(!v||typeof v!=='object'||Array.isArray(v))throw new Error('Invalid management response');
  return v as Record<string,unknown>;
}
function exact(v:Record<string,unknown>,keys:readonly string[]) {
  if(Object.keys(v).length!==keys.length||keys.some(k=>!Object.hasOwn(v,k)))
    throw new Error('Unexpected management projection');
}
export function validManagementName(name:string) {
  return bounded(name,120)&&name===name.trim()&&name!=='local-test-devices';
}
function group(v:unknown):ManagedGroup {
  const x=object(v);exact(x,['id','name']);
  if(!id(x.id)||!bounded(x.name,120))throw new Error('Invalid group');
  return {id:x.id,name:x.name};
}
const roles=new Set(['owner_security_admin','it_operator','security_auditor','recording_reviewer']);
function member(v:unknown):ManagedMember {
  const x=object(v);exact(x,['id','login','enabled','roles']);
  if(!id(x.id)||!bounded(x.login,190)||typeof x.enabled!=='boolean'||!Array.isArray(x.roles)||
    x.roles.length<1||x.roles.length>4||new Set(x.roles).size!==x.roles.length||
    !x.roles.every(r=>typeof r==='string'&&roles.has(r)))throw new Error('Invalid member');
  return {id:x.id,login:x.login,enabled:x.enabled,roles:[...x.roles]};
}
function audit(v:unknown):ManagementAudit {
  const x=object(v);exact(x,['id','actorId','resourceId','action','outcome','recordedAt']);
  if(!id(x.id)||!id(x.actorId)||(x.resourceId!==null&&!id(x.resourceId))||
    !bounded(x.action,120)||(x.outcome!=='allowed'&&x.outcome!=='denied')||
    typeof x.recordedAt!=='string'||!/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{6}Z$/.test(x.recordedAt)||
    !Number.isFinite(Date.parse(x.recordedAt)))throw new Error('Invalid audit');
  return {id:x.id,actorId:x.actorId,resourceId:x.resourceId,action:x.action,outcome:x.outcome,recordedAt:x.recordedAt};
}
function page<T extends {id:string}>(value:unknown,project:(v:unknown)=>T,cursor:string|undefined,descending=false):ManagementPage<T> {
  const x=object(value);exact(x,['items','nextCursor']);
  if(!Array.isArray(x.items)||x.items.length>50||(x.nextCursor!==null&&!id(x.nextCursor)))
    throw new Error('Invalid management page');
  const items=x.items.map(project);
  let previous=cursor;
  for(const row of items){
    if(previous!==undefined&&(descending?row.id>=previous:row.id<=previous))throw new Error('Invalid management order');
    previous=row.id;
  }
  if(x.nextCursor!==null&&(items.length!==50||x.nextCursor!==items.at(-1)?.id))
    throw new Error('Invalid management cursor');
  return {items,nextCursor:x.nextCursor};
}
function admissionRole(value:unknown):value is ManagedRole {
  return value==='it_operator'||value==='security_auditor';
}
function admissionBinding(value:unknown):AdmissionBinding {
  const x=object(value);exact(x,['id','group','requester','target','role']);
  if(!id(x.id)||!id(x.group)||!id(x.requester)||!id(x.target)||x.requester===x.target||!admissionRole(x.role))
    throw new Error('Invalid admission binding');
  return {id:x.id,group:x.group,requester:x.requester,target:x.target,role:x.role};
}
function admissionReceipt(value:unknown):AdmissionReceipt {
  const x=object(value);exact(x,['binding','approver','state']);
  const binding=admissionBinding(x.binding);
  const approver=x.approver;
  const state=x.state;
  if((approver!==null&&(!id(approver)||approver===binding.requester||approver===binding.target))||
    (state!=='pending'&&state!=='approved'&&state!=='consumed'&&state!=='revoked'&&state!=='expired')||
    (state==='pending'&&approver!==null)||((state==='approved'||state==='consumed')&&approver===null))
    throw new Error('Invalid admission receipt');
  return {binding,approver,state};
}
function scopeId(value:string) {
  if(!id(value))throw new Error('Invalid management scope');
  return value;
}
function query(cursor?:string){
  const params=new URLSearchParams({limit:'50'});
  if(cursor!==undefined)params.set('cursor',scopeId(cursor));
  return '?'+params;
}

/** Same-origin isolated candidate only; explicit request, fresh principal before/after,
 * bounded projections, no automatic retry, no persisted data or CSRF token. */
export function createStagedAdminManagement(expected:string,browser:string,principal:string,fetcher:BrowserFetch) {
  const origin=canonicalConsoleOrigin(expected);
  if(canonicalConsoleOrigin(browser)!==origin||!principal)throw new Error('Untrusted management session');
  const auth=createStagedNextConsoleAuth(origin,browser,fetcher,async()=>{});
  async function session(){
    const s=await auth.session();
    if(s.kind!=='authenticated'||s.login!==principal)throw new Error('Management session unconfirmed');
  }
  async function request(path:string,method:'GET'|'POST',headers:Record<string,string>={},body?:string,expectedStatus=method==='GET'?200:204) {
    await session();
    if(method==='POST'){
      const token=await auth.freshCsrf();
      if(!token)throw new Error('Management CSRF unavailable');
      headers={...headers,'X-CSRF-TOKEN':token};
    }
    const response=await fetcher(new URL(path,origin),{method,headers,body,credentials:'same-origin',
      mode:'same-origin',cache:'no-store',redirect:'error',referrerPolicy:'no-referrer'});
    if(response.redirected||response.status!==expectedStatus||
      !response.headers.get('cache-control')?.toLowerCase().split(',').some(v=>v.trim()==='no-store'))
      throw new Error('Management operation unconfirmed');
    let value:unknown=null;
    if(expectedStatus===200){
      if(!response.headers.get('content-type')?.toLowerCase().startsWith('application/json'))
        throw new Error('Invalid management response');
      value=await response.json();
    }else if(path.startsWith('/api/v1/admin/member-admissions/')){
      // Fetch exposes a null-body HTTP 204 as empty text. Validate at the
      // actual transport boundary before the final session recheck.
      if(await response.text()!=='')throw new Error('Unexpected admission response body');
    }
    await session();
    return value;
  }
  const base='/api/v1/admin/groups';
  async function admissionCommand(action:'self'|'request'|'inspect'|'approve'|'accept'|'revoke',body?:unknown,returnsJson=false) {
    const headers:Record<string,string>={'X-Lanveriq-Confirm-Member-Admission':action};
    if(body!==undefined)headers['Content-Type']='application/json';
    return request('/api/v1/admin/member-admissions/'+action,'POST',headers,
      body===undefined?undefined:JSON.stringify(body),returnsJson?200:204);
  }
  return {
    async admissionSelf(){
      const x=object(await admissionCommand('self',undefined,true));exact(x,['id']);
      if(!id(x.id))throw new Error('Invalid account identity');
      return x.id;
    },
    async requestAdmission(groupId:string,targetId:string,role:ManagedRole){
      if(!admissionRole(role))throw new Error('Invalid admission role');
      const group=scopeId(groupId),target=scopeId(targetId);
      const b=admissionBinding(await admissionCommand('request',{group,target,role},true));
      if(b.group!==group||b.target!==target||b.role!==role)throw new Error('Mismatched invitation');
      return b;
    },
    async inspectAdmission(receiptId:string){
      const id=scopeId(receiptId);
      const view=admissionReceipt(await admissionCommand('inspect',{id},true));
      if(view.binding.id!==id)throw new Error('Mismatched invitation receipt');
      return view;
    },
    async applyAdmission(action:'approve'|'accept'|'revoke',receipt:AdmissionReceipt){
      const view=admissionReceipt(receipt);
      if(action==='approve'&&view.state!=='pending'||action==='accept'&&view.state!=='approved'||
        action==='revoke'&&view.state!=='pending'&&view.state!=='approved'&&view.state!=='expired')
        throw new Error('Invalid invitation state');
      await admissionCommand(action,action==='accept'?{binding:view.binding,approver:scopeId(view.approver??'')}:view.binding);
    },
    async groups(cursor?:string){return page(await request(base+query(cursor),'GET'),group,cursor);},
    async members(groupId:string,cursor?:string){
      return page(await request(base+'/'+scopeId(groupId)+'/members'+query(cursor),'GET'),member,cursor);
    },
    async audit(groupId:string,cursor?:string){
      return page(await request(base+'/'+scopeId(groupId)+'/audit'+query(cursor),'GET',
        {'X-Lanveriq-Audit-Read':'management'}),audit,cursor,true);
    },
    async apply(action:ManagementAction){
      if(action.kind==='device'){
        const device=scopeId(action.id);
        await request('/api/v1/devices/'+device+'/revoke','POST',{'X-Lanveriq-Confirm-Device':device});
        return;
      }
      const groupId=scopeId(action.group.id);
      const path=base+'/'+groupId;
      if(action.kind==='rename'){
        if(!validManagementName(action.name)||!bounded(action.group.name,120))throw new Error('Invalid group name');
        const digest=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',
          new TextEncoder().encode(action.group.name))),b=>b.toString(16).padStart(2,'0')).join('');
        await request(path+'/rename','POST',{'Content-Type':'text/plain;charset=UTF-8',
          'X-Lanveriq-Confirm-Group':groupId,'X-Lanveriq-Expected-Name-Sha256':digest},action.name);
        return;
      }
      const target=scopeId(action.member.id);
      if(action.kind==='remove'){
        await request(path+'/members/'+target+'/remove','POST',
          {'X-Lanveriq-Confirm-Member-Removal':groupId+'/'+target});
        return;
      }
      if(action.kind==='sessions'){
        await request(path+'/members/'+target+'/revoke-sessions','POST',
          {'X-Lanveriq-Confirm-Sessions':groupId+'/'+target});
        return;
      }
      if(action.role!=='it_operator'&&action.role!=='security_auditor')throw new Error('Invalid role');
      const operation=action.grant?'grant':'revoke';
      await request(path+'/members/'+target+'/roles/'+action.role+'/'+operation,'POST',
        {'X-Lanveriq-Confirm-Role':[groupId,target,action.role,operation].join('/')});
    },
  };
}
