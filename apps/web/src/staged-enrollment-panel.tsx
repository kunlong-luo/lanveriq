'use client';

import {useEffect,useRef,useState} from 'react';
import {Card,CardHeader,CardTitle,CardDescription,CardContent} from './components/ui/card';
import {ConsoleSelect} from './components/ui/console-select';
import {createStagedEnrollment,type EnrollmentSelection,type EnrollmentCursor,type EnrollmentReview,type EnrollmentReceipt,type PreparedEnrollment,isPublicLeafHandoffInput,publicLeafHandoff,type PublicLeafHandoff} from './lib/staged-enrollment';

const ORIGIN='https://console.lanveriq.internal';

/** Mounted only by the explicitly authorized isolated or independent development
 * console. The ordinary disconnected preview and read-only console remain inert.
 */
export function StagedEnrollmentPanel({principal,requireDevelopment=false,singleOwner=false}:{
  principal:string;requireDevelopment?:boolean;singleOwner?:boolean;
}) {
  const [selection,setSelection]=useState<EnrollmentSelection|null>(null);
  const [cursor,setCursor]=useState<EnrollmentCursor>({});
  const [group,setGroup]=useState('');
  const selectedGroup=selection?.groups.find(g=>g.id===group);
  const [device,setDevice]=useState('');
  const [review,setReview]=useState<EnrollmentReview|null>(null);
  const [receipt,setReceipt]=useState<EnrollmentReceipt|null>(null);
  const [prepared,setPrepared]=useState<PreparedEnrollment|null>(null);
  const preparationExpiry=useRef<ReturnType<typeof setTimeout>|null>(null);
  const [handoff,setHandoff]=useState<PublicLeafHandoff|null>(null);
  const [message,setMessage]=useState('尚未加载授权注册数据。');
  const [busy,setBusy]=useState(false);
  const controller=useRef<AbortController|null>(null);
  const epoch=useRef(0);
  const expiry=useRef<ReturnType<typeof setTimeout>|null>(null);
  const handoffExpiry=useRef<ReturnType<typeof setTimeout>|null>(null);
  const pem=useRef<HTMLTextAreaElement>(null);
  function clearPreparation(){
    if(preparationExpiry.current!==null)clearTimeout(preparationExpiry.current);
    preparationExpiry.current=null;
    setPrepared(null);
  }
  function clearToken(){
    if(expiry.current!==null)clearTimeout(expiry.current);
    expiry.current=null;
    setReceipt(null);
  }
  function clearHandoff(){
    if(handoffExpiry.current!==null)clearTimeout(handoffExpiry.current);
    handoffExpiry.current=null;
    setHandoff(null);
  }
  function clearReview(){
    setReview(null);
    if(pem.current)pem.current.value='';
  }
  function reset(){
    epoch.current++;
    controller.current?.abort();
    controller.current=null;
    clearPreparation();clearToken();clearHandoff();clearReview();setSelection(null);setCursor({});setGroup('');setDevice('');setBusy(false);
  }
  useEffect(()=>{
    const lock=()=>{reset();setMessage('会话或连接已变化，已清除注册数据。请重新确认。');};
    const hidden=()=>{if(document.visibilityState==='hidden')lock();};
    document.addEventListener('visibilitychange',hidden);
    window.addEventListener('pagehide',lock);window.addEventListener('offline',lock);
    return ()=>{
      document.removeEventListener('visibilitychange',hidden);
      window.removeEventListener('pagehide',lock);window.removeEventListener('offline',lock);
      epoch.current++;controller.current?.abort();
      if(preparationExpiry.current!==null)clearTimeout(preparationExpiry.current);
      if(expiry.current!==null)clearTimeout(expiry.current);
      if(handoffExpiry.current!==null)clearTimeout(handoffExpiry.current);
    };
  // Parent unmounts this panel whenever its authorized session changes.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  },[principal]);
  async function run<T>(action:(client:ReturnType<typeof createStagedEnrollment>)=>Promise<T>,
      accept:(value:T,started:number)=>void){
    if(controller.current)return;
    const c=new AbortController();controller.current=c;const e=++epoch.current;
    setBusy(true);setMessage('正在确认服务器响应…');clearPreparation();clearToken();clearHandoff();
    const started=Date.now();
    try{
      const client=createStagedEnrollment(ORIGIN,window.location.origin,principal,
        (input,init)=>window.fetch(input,{...init,signal:AbortSignal.any([c.signal,AbortSignal.timeout(10000)])}));
      const value=await action(client);
      if(e===epoch.current&&!c.signal.aborted)accept(value,started);
    }catch{
      if(e===epoch.current){reset();setMessage('操作未确认或被拒绝。不会自动重试；请重新加载并核对服务器状态。');}
    }finally{
      if(e===epoch.current){controller.current=null;setBusy(false);}
    }
  }
  function load(next:EnrollmentCursor={}){
    if(controller.current)return;
    clearReview();setSelection(null);setGroup('');setDevice('');
    void run(async c=>{
      const data=await c.selection(next,requireDevelopment);
      if(singleOwner&&data.developmentApprovalRequired)throw new Error('Wrong enrollment session');
      return data;
    },data=>{
      setCursor(next);setSelection(data);
      setMessage(data.groups.length?'已获取当前授权分页。':
        next.groupsAfter?'本页已无授权设备组，可返回首页核对。':'没有可发起注册的授权设备组。');
    });
  }
  function prepare(){
    if(!selectedGroup||controller.current||receipt||prepared||!selection?.developmentApprovalRequired)return;
    clearReview();
    void run(c=>c.prepare(selectedGroup.id),value=>{
      const remaining=value.expiresAt*1000-Date.now();
      if(remaining<=0){setMessage('准备已过期，请重新确认服务器状态。');return;}
      setPrepared(value);
      setMessage('已生成待批准的 verifier 摘要；尚未签发。请由独立批准者核对并发布限时批准。');
      preparationExpiry.current=setTimeout(()=>{
        setPrepared(null);
        setMessage('准备窗口已到期；未签发新凭据。请重新加载确认。');
      },remaining);
    });
  }
  function issue(){
    if(!selectedGroup||controller.current||receipt||(requireDevelopment&&!selection?.developmentApprovalRequired))return;
    const development=selection?.developmentApprovalRequired===true;
    if(development&&(!prepared||prepared.groupId!==selectedGroup.id||prepared.expiresAt*1000<=Date.now()))return;
    const descriptor=prepared??undefined;
    clearReview();
    void run(c=>c.issue(selectedGroup.id,development,descriptor),(value,started)=>{
      const remaining=started+value.expires_in_seconds*1000-Date.now();
      if(remaining<=0){setMessage('凭据已过期，请重新发起。');return;}
      setReceipt(value);setMessage('已签发一次性凭据，设备尚未注册。');
      expiry.current=setTimeout(()=>{setReceipt(null);setMessage('凭据显示已到期。');},remaining);
    });
  }
  function read(){
    const selected=selection?.pending.find(p=>p.deviceId===device);
    if(!selected||(requireDevelopment&&!selection?.developmentApprovalRequired))return;
    clearReview();
    void run(c=>c.review(selected,selection?.developmentApprovalRequired===true),value=>{setReview(value);setMessage('已获取公有 CSR，须由独立审核方签名。');});
  }
  function register(){
    if(controller.current||!review||!pem.current||(requireDevelopment&&!selection?.developmentApprovalRequired))return;
    const reviewed=review;const publicLeaf=pem.current.value.trim();
    if((singleOwner||selection?.developmentApprovalRequired)&&!isPublicLeafHandoffInput(publicLeaf)){
      setMessage('需要单张规范编码的公有叶证书；不能包含证书链或私钥。未发送登记请求，请修正材料。');
      return;
    }
    clearReview();
    void run(async c=>{
      const receipt=await c.register(reviewed,publicLeaf,selection?.developmentApprovalRequired===true);
      const material=await publicLeafHandoff(publicLeaf,receipt.fingerprint);
      return {receipt,material};
    },({receipt:value,material})=>{
      setSelection(null);setDevice('');setGroup('');
      const remaining=Math.min(300000,Date.parse(value.expiresAt)-Date.now());
      setMessage(material&&remaining>0?'证书已登记，等待设备 mTLS 激活。指纹：'+value.fingerprint:
        '服务器已确认登记，但当前无法生成有效交付材料。请核对登记与独立批准状态，不要重复登记。指纹：'+value.fingerprint);
      if(material&&remaining>0){
        setHandoff(material);
        handoffExpiry.current=setTimeout(clearHandoff,remaining);
      }
    });
  }
  return <Card><CardHeader><CardTitle>{requireDevelopment?'设备注册 · 独立开发会话':'设备注册 · 隔离候选'}</CardTitle>
    <CardDescription>{requireDevelopment?'只接收独立开发模式和精确授权范围；每项写入仍由服务器验证独立限时批准。':'仅合成测试。不会签发 CA 证书或启动 Agent。'}</CardDescription></CardHeader>
    <CardContent>
      <button type="button" className="secondary-action" disabled={busy} onClick={()=>load()}>加载授权设备组与待审核设备</button>
      <p role="status">{message}</p>
      {selection&&<div className="login-fields" aria-label="注册分页">
        <p>{selection.developmentApprovalRequired?'独立开发会话：签发、配对、审核、登记、激活和关闭均须各自独立限时批准；关闭由独立离线入口执行。无批准不会回退到普通注册。':'每页最多 100 个授权组及当前组页内 100 台待审设备。实时授权与到期状态可能变化；翻页清除原选择、凭据与审核结果。'}</p>
        {selection.groupsTruncated&&<button type="button" className="secondary-action" disabled={busy}
          onClick={()=>load({groupsAfter:selection.groups[selection.groups.length-1].id})}>下一页设备组</button>}
        {selection.pendingTruncated&&<button type="button" className="secondary-action" disabled={busy}
          onClick={()=>load({groupsAfter:cursor.groupsAfter,pendingAfter:selection.pending[selection.pending.length-1].deviceId})}>本组页更多待审核设备</button>}
        {(cursor.groupsAfter||cursor.pendingAfter)&&<button type="button" className="secondary-action" disabled={busy}
          onClick={()=>load()}>返回首页</button>}
      </div>}
      {selection&&selection.groups.length>0&&<section className="login-fields" aria-label="发起注册">
        <ConsoleSelect label="授权设备组" value={group} disabled={busy}
          options={[{value:'',label:'请选择授权设备组'},...selection.groups.map(g=>({value:g.id,label:g.name}))]}
          onChange={value=>{clearPreparation();clearToken();setGroup(value);}}/>
        <p>{selectedGroup?'签发目标：'+selectedGroup.name+' · '+selectedGroup.id:'请明确选择目标设备组后再发起注册。'}</p>
        {selection.developmentApprovalRequired?<>
          <button type="button" className="primary-action" disabled={busy||!selectedGroup||!!receipt||!!prepared} onClick={prepare}>准备独立签发审批</button>
          {prepared&&<div className="login-fields"><p>此摘要不是批准，也不是注册凭据。请独立批准者核对以下范围；不要将任何私钥或凭据交给本页。</p>
            <label htmlFor="pf01-prepare">待批准范围与 verifier（JSON）</label>
            <textarea id="pf01-prepare" readOnly rows={8} value={JSON.stringify(prepared,null,2)} autoComplete="off"/>
            <p>仅在独立批准完成后显式请求签发。取消显示不撤回数据库批准。</p>
            <button type="button" className="primary-action" disabled={busy} onClick={issue}>独立批准完成，确认签发</button>
            <button type="button" className="secondary-action" disabled={busy} onClick={()=>{clearPreparation();setMessage('已清除准备摘要；未撤回服务器批准。');}}>清除准备摘要</button>
          </div>}
        </>:<button type="button" className="primary-action" disabled={busy||!selectedGroup||!!receipt} onClick={issue}>生成五分钟一次性注册凭据</button>}
        {receipt&&<div><p>告知版本：{receipt.policy_notice_version}；凭据仅显示一次，不会保存。</p>
          {requireDevelopment&&<p>令牌编号（用于独立配对审批）：{receipt.token_id}</p>}
          <output aria-label="一次性注册凭据">{receipt.token}</output>
          <button type="button" className="secondary-action" onClick={clearToken}>清除显示</button></div>}
      </section>}
      {selection&&selection.pending.length>0&&<section className="login-fields" aria-label="审核设备">
        <ConsoleSelect label="待审核设备" value={device} disabled={busy}
          options={[{value:'',label:'请选择待审核设备'},...selection.pending.map(p=>({value:p.deviceId,label:p.groupName+' · '+p.deviceId}))]}
          onChange={value=>{clearPreparation();clearReview();clearToken();setDevice(value);}}/>
        <button type="button" className="secondary-action" disabled={busy||!device} onClick={read}>{selection.developmentApprovalRequired?'确认独立审核并读取 CSR':'读取公有 CSR'}</button>
        {review&&<><p>CSR SHA-256：{review.csrSha256}</p>
          {requireDevelopment&&<p>SPKI SHA-256：{review.spkiSha256}</p>}
          <label htmlFor="pf01-public-csr">公有 CSR</label>
          <textarea id="pf01-public-csr" readOnly value={review.publicPem} rows={5}/>
          {!selection.developmentApprovalRequired&&<>
            <label htmlFor="so01-public-review">离线签发用公开 CSR 复核记录（JSON）</label>
            <textarea id="so01-public-review" readOnly value={JSON.stringify(review)} rows={5} autoComplete="off"/>
          </>}
          <label htmlFor="pf01-public-leaf">{(singleOwner||selection.developmentApprovalRequired)?'独立审核后签名的单张公有叶证书（不含私钥）':'独立审核后签名的公有证书链（不含私钥）'}</label>
          <textarea id="pf01-public-leaf" ref={pem} rows={5} maxLength={32768} autoComplete="off"/>
          <button type="button" className="primary-action" disabled={busy} onClick={register}>登记已审核证书</button></>}
      </section>}
      {handoff&&<section className="login-fields" aria-label="公有证书交付">
        <p>服务器登记指纹已与单张公有证书字节核对。仅供独立审核方交付；不能用本页同时提供的指纹替代独立可信核验。尚未激活设备。</p>
        <label htmlFor="pf01-public-handoff">公有证书交付材料（JSON，无私钥）</label>
        <textarea id="pf01-public-handoff" readOnly rows={6}
          value={JSON.stringify(handoff)} autoComplete="off"/>
        <p>最多保留五分钟，离页、断网、取消或下一次操作即清除。</p>
        <button type="button" className="secondary-action" onClick={clearHandoff}>清除交付材料</button>
      </section>}
      <button type="button" className="secondary-action" onClick={()=>{reset();setMessage('已清除本页数据；未撤销服务器已提交的操作。');}}>清除并取消</button>
    </CardContent></Card>;
}
