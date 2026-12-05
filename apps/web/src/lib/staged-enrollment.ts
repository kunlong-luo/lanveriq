import { canonicalConsoleOrigin, type BrowserFetch } from './staged-console-read';
import { createStagedNextConsoleAuth } from './staged-console-auth';
import { isCanonicalUuid } from './uuid';

type Group = { id: string; name: string };
type Pending = { deviceId: string; groupId: string; groupName: string };
export type EnrollmentSelection = { groups: Group[]; pending: Pending[];
  groupsTruncated: boolean; pendingTruncated: boolean; developmentApprovalRequired?: true };
export type EnrollmentReview = { deviceId: string; groupId: string; publicPem: string;
  csrSha256: string; spkiSha256: string };
export type EnrollmentReceipt = { token: string; policy_notice_version: number;
  expires_in_seconds: number; token_id: string };
export type PreparedEnrollment = {
  adminId:string; groupId:string; sessionVersion:number; serverUid:number;
  baselineNotBefore:number; baselineExpires:number; noticeVersion:number;
  lifetimeSeconds:300; preparedAt:number; expiresAt:number; verifierSha256:string;
};
type CertificateReceipt = { deviceId: string; fingerprint: string; expiresAt: string };
export type PublicLeafHandoff = { fingerprint: string; pem: string };

// The ordinary Agent importer accepts one canonical public leaf, not a chain.
// Shape and digest checks are not PKIX, approval, or authorization.
function parsePublicLeaf(pem:string): {pem:string;bytes:Uint8Array<ArrayBuffer>}|null {
  if (pem.length>32768 || pem.includes('PRIVATE KEY')) return null;
  const normalized=pem.replace(/\r\n/g,'\n').trimEnd()+'\n';
  if (normalized.length>16384) return null;
  const match=/^-----BEGIN CERTIFICATE-----\n([A-Za-z0-9+/=\n]+)\n-----END CERTIFICATE-----\n$/.exec(normalized);
  if (!match) return null;
  try {
    const encoded=match[1].replace(/\n/g,'');
    const decoded=atob(encoded);
    if (!decoded.length || btoa(decoded)!==encoded) return null;
    return {pem:normalized,bytes:Uint8Array.from(decoded,c=>c.charCodeAt(0))};
  } catch { return null; }
}

export function isPublicLeafHandoffInput(pem:string):boolean {
  return parsePublicLeaf(pem)!==null;
}

// Bind the exact public bytes to a confirmed server receipt; never infer issuer
// trust or silently discard intermediates to create a usable-looking handoff.
export async function publicLeafHandoff(pem:string,fingerprint:string):Promise<PublicLeafHandoff|null> {
  if (!digest(fingerprint)) return null;
  const leaf=parsePublicLeaf(pem);
  if (!leaf) return null;
  try {
    const actual=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',leaf.bytes)),
      b=>b.toString(16).padStart(2,'0')).join('');
    return actual===fingerprint?{fingerprint,pem:leaf.pem}:null;
  } catch { return null; }
}

function object(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('Invalid enrollment response');
  return value as Record<string, unknown>;
}
const id = (v: unknown): v is string => isCanonicalUuid(v) && v !== '00000000-0000-0000-0000-000000000000';
const digest = (v: unknown): v is string => typeof v === 'string' && /^[a-f0-9]{64}$/.test(v);
const name = (v: unknown): v is string => typeof v === 'string' && v.length > 0 && v.length <= 120;
export type EnrollmentCursor = { groupsAfter?: string; pendingAfter?: string };
function parseSelection(value: unknown, cursor: EnrollmentCursor): EnrollmentSelection {
  const v = object(value);
  if (!Array.isArray(v.groups) || !Array.isArray(v.pending) || v.groups.length > 100 ||
      v.pending.length > 100 || typeof v.groupsTruncated !== 'boolean' ||
      typeof v.pendingTruncated !== 'boolean') throw new Error('Invalid selection');
  const groups: Group[] = v.groups.map(item => {
    const g = object(item);
    if (!id(g.id) || !name(g.name)) throw new Error('Invalid group');
    return {id:g.id,name:g.name};
  });
  const allowed = new Map(groups.map(g => [g.id,g.name]));
  if (allowed.size !== groups.length) throw new Error('Duplicate group');
  const pending: Pending[] = v.pending.map(item => {
    const p = object(item);
    if (!id(p.deviceId) || !id(p.groupId) || !name(p.groupName) ||
        allowed.get(p.groupId) !== p.groupName) throw new Error('Invalid pending device');
    return {deviceId:p.deviceId,groupId:p.groupId,groupName:p.groupName};
  });
  if (new Set(pending.map(p => p.deviceId)).size !== pending.length) throw new Error('Duplicate device');
  const increasing = (values: string[], after?: string) =>
    values.every((value,index)=>(index===0 ? !after||value>after : value>values[index-1]));
  if(!increasing(groups.map(g=>g.id),cursor.groupsAfter) ||
     !increasing(pending.map(p=>p.deviceId),cursor.pendingAfter) ||
     (v.groupsTruncated&&groups.length!==100) || (v.pendingTruncated&&pending.length!==100))
    throw new Error('Invalid page order or truncation');
  return {groups,pending,groupsTruncated:v.groupsTruncated,pendingTruncated:v.pendingTruncated,
    ...(v.developmentApprovalRequired===true?{developmentApprovalRequired:true as const}:{})};
}

/** Isolated staged transport only. Revalidate the same principal before and after every operation.
 * No background requests, automatic retries, persistent tokens or arbitrary paths.
 */
export function createStagedEnrollment(expectedOrigin: string, browserOrigin: string,
    principal: string, fetcher: BrowserFetch) {
  const origin = canonicalConsoleOrigin(expectedOrigin);
  if (canonicalConsoleOrigin(browserOrigin) !== origin || !principal) throw new Error('Untrusted enrollment origin/session');
  const auth = createStagedNextConsoleAuth(origin,browserOrigin,fetcher,async()=>{});
  async function checkSession() {
    const session = await auth.session();
    if (session.kind !== 'authenticated' || session.login !== principal) throw new Error('Session changed');
  }
  async function request(path: string, status: number, body?: object, cursor?: EnrollmentCursor, development?: boolean, preparation=false): Promise<unknown> {
    await checkSession();
    const headers: Record<string,string> = {Accept:'application/json'};
    if(cursor){
      if(path!=='/api/v1/enrollments/selection'||body) throw new Error('Invalid cursor operation');
      if(cursor.groupsAfter!==undefined)headers['X-Enrollment-Groups-After']=cursor.groupsAfter;
      if(cursor.pendingAfter!==undefined)headers['X-Enrollment-Pending-After']=cursor.pendingAfter;
    }
    if(preparation){
      if(!development||!body||path!=='/api/v1/enrollments')throw new Error('Invalid preparation operation');
      headers['X-Lanveriq-Enrollment-Prepare']='1';
    }
    if (body) {
      if(development)headers['X-Lanveriq-Enrollment-Mode']='development';
      const csrf = await auth.freshCsrf();
      if (!csrf) throw new Error('Missing CSRF');
      headers['X-CSRF-TOKEN'] = csrf;
      headers['Content-Type'] = 'application/json';
    }
    const response = await fetcher(new URL(path,origin),{
      method:body?'POST':'GET',headers,body:body?JSON.stringify(body):undefined,
      credentials:'same-origin',mode:'same-origin',cache:'no-store',redirect:'error',referrerPolicy:'no-referrer',
    });
    if (response.status !== status || response.redirected ||
        !response.headers.get('content-type')?.toLowerCase().includes('application/json') ||
        !response.headers.get('cache-control')?.toLowerCase().split(',').some(x=>x.trim()==='no-store'))
      throw new Error('Enrollment operation unconfirmed');
    const mode=response.headers.get('X-Lanveriq-Enrollment-Mode');
    if(mode!==null&&mode!=='development')throw new Error('Untrusted enrollment mode');
    if(body&&((mode==='development')!==!!development))throw new Error('Enrollment mode changed');
    const data: unknown = await response.json();
    await checkSession();
    if(path==='/api/v1/enrollments/selection'){
      const projection=object(data);
      // Only the transport response header, not a JSON field, observes mode.
      if(Object.hasOwn(projection,'developmentApprovalRequired'))throw new Error('Unexpected selection authority field');
      return mode==='development'?{...projection,developmentApprovalRequired:true}:projection;
    }
    return data;
  }
  return {
    async selection(cursor: EnrollmentCursor = {}, requireDevelopment=false): Promise<EnrollmentSelection> {
      if((cursor.groupsAfter!==undefined&&!id(cursor.groupsAfter))||
         (cursor.pendingAfter!==undefined&&!id(cursor.pendingAfter)))throw new Error('Invalid cursor');
      const selection=parseSelection(await request('/api/v1/enrollments/selection',200,undefined,cursor),cursor);
      if(requireDevelopment&&(!selection.developmentApprovalRequired||selection.groups.length!==1||
          selection.pending.length>1||selection.groupsTruncated||selection.pendingTruncated))
        throw new Error('Independent development scope not confirmed');
      return selection;
    },
    async prepare(groupId:string):Promise<PreparedEnrollment> {
      if(!id(groupId))throw new Error('Invalid group');
      const r=object(await request('/api/v1/enrollments',200,{group_id:groupId},undefined,true,true));
      const fields=['adminId','groupId','sessionVersion','serverUid','baselineNotBefore','baselineExpires',
        'noticeVersion','lifetimeSeconds','preparedAt','expiresAt','verifierSha256'];
      const integer=(v:unknown):v is number=>typeof v==='number'&&Number.isSafeInteger(v)&&v>=0;
      const now=Math.floor(Date.now()/1000);
      if(Object.keys(r).length!==fields.length||fields.some(k=>!Object.hasOwn(r,k))||
          !id(r.adminId)||r.groupId!==groupId||!integer(r.sessionVersion)||
          !integer(r.serverUid)||r.serverUid<1||r.serverUid>=4294967295||
          !integer(r.baselineNotBefore)||!integer(r.baselineExpires)||
          !integer(r.noticeVersion)||r.noticeVersion<1||r.lifetimeSeconds!==300||
          !integer(r.preparedAt)||!integer(r.expiresAt)||!digest(r.verifierSha256)||
          r.baselineNotBefore>r.preparedAt||r.baselineExpires-r.baselineNotBefore>900||
          r.preparedAt>now||r.expiresAt<=now||r.expiresAt<=r.preparedAt||
          r.expiresAt-r.preparedAt>120||r.expiresAt+300>r.baselineExpires)
        throw new Error('Invalid preparation descriptor');
      return {adminId:r.adminId,groupId,sessionVersion:r.sessionVersion,serverUid:r.serverUid,
        baselineNotBefore:r.baselineNotBefore,baselineExpires:r.baselineExpires,noticeVersion:r.noticeVersion,
        lifetimeSeconds:300,preparedAt:r.preparedAt,expiresAt:r.expiresAt,verifierSha256:r.verifierSha256};
    },
    async issue(groupId: string,development=false,prepared?:PreparedEnrollment): Promise<EnrollmentReceipt> {
      if (!id(groupId)) throw new Error('Invalid group');
      if(development?(!prepared||prepared.groupId!==groupId||prepared.expiresAt*1000<=Date.now()||
          !digest(prepared.verifierSha256)):prepared!==undefined)throw new Error('Preparation not confirmed');
      const r = object(await request('/api/v1/enrollments',201,{group_id:groupId},undefined,development));
      if (!id(r.token_id) || typeof r.token !== 'string' || !/^[A-Za-z0-9_-]{42}[AEIMQUYcgkosw048]$/.test(r.token) ||
          typeof r.policy_notice_version !== 'number' || !Number.isSafeInteger(r.policy_notice_version) ||
          r.policy_notice_version < 1 || r.expires_in_seconds !== 300) throw new Error('Invalid token receipt');
      if(prepared){
        const raw=Uint8Array.from(atob(r.token.replace(/-/g,'+').replace(/_/g,'/')+'='),c=>c.charCodeAt(0));
        try{
          const verifier=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',raw)),
            b=>b.toString(16).padStart(2,'0')).join('');
          if(verifier!==prepared.verifierSha256||r.policy_notice_version!==prepared.noticeVersion||
              Date.now()>=prepared.expiresAt*1000)throw new Error('Prepared verifier mismatch or expired');
        }finally{raw.fill(0);}
      }
      return {token:r.token,token_id:r.token_id,policy_notice_version:r.policy_notice_version,expires_in_seconds:300};
    },
    async review(device: Pending,development=false): Promise<EnrollmentReview> {
      if (!id(device.deviceId) || !id(device.groupId)) throw new Error('Invalid device');
      const r = object(await request('/api/v1/devices/'+device.deviceId+'/enrollment-csr',200,development?{}:undefined,undefined,development));
      if (r.deviceId!==device.deviceId || r.groupId!==device.groupId ||
          typeof r.publicPem!=='string' || r.publicPem.length>16384 ||
          !r.publicPem.startsWith('-----BEGIN CERTIFICATE REQUEST-----') ||
          !r.publicPem.trimEnd().endsWith('-----END CERTIFICATE REQUEST-----') ||
          !digest(r.csrSha256) || !digest(r.spkiSha256)) throw new Error('Invalid review');
      return {deviceId:device.deviceId,groupId:device.groupId,publicPem:r.publicPem,
        csrSha256:r.csrSha256,spkiSha256:r.spkiSha256};
    },
    async register(review: EnrollmentReview, pem: string,development=false): Promise<CertificateReceipt> {
      if (!id(review.deviceId) || !digest(review.csrSha256) || pem.length>32768 ||
          !pem.startsWith('-----BEGIN CERTIFICATE-----') ||
          !pem.trimEnd().endsWith('-----END CERTIFICATE-----') || pem.includes('PRIVATE KEY'))
        throw new Error('Invalid public certificate');
      if (development&&!isPublicLeafHandoffInput(pem))
        throw new Error('Independent Agent requires one canonical public leaf');
      const r = object(await request('/api/v1/devices/'+review.deviceId+'/client-certificates',201,
        {csr_sha256:review.csrSha256,certificate_chain_pem:pem},undefined,development));
      if (r.deviceId!==review.deviceId || !digest(r.fingerprint) ||
          typeof r.expiresAt!=='string' || !Number.isFinite(Date.parse(r.expiresAt)))
        throw new Error('Invalid registration receipt');
      return {deviceId:review.deviceId,fingerprint:r.fingerprint,expiresAt:r.expiresAt};
    },
  };
}
