'use client';

import { useEffect, useRef, useState } from 'react';
import { Card, CardHeader, CardContent, CardTitle, CardDescription } from './components/ui/card';
import { Input } from './components/ui/input';
import { Table, TableHeader, TableBody, TableRow, TableHead, TableCell } from './components/ui/table';
import { createStagedAdminManagement, validManagementName, type ManagedGroup, type ManagedMember,
  type ManagementAudit, type ManagementPage, type ManagementAction, type ManagedRole,
  validAdmissionId, type AdmissionReceipt } from './lib/staged-admin-management';
import type { BrowserFetch } from './lib/staged-console-read';

const CONSOLE='https://console.lanveriq.internal';
const labels:Record<string,string>={owner_security_admin:'Owner / 安全管理员',it_operator:'IT 运维',
  security_auditor:'安全审计员',recording_reviewer:'录制审阅员'};
const editableRoles:readonly ManagedRole[]=['it_operator','security_auditor'];
type Screen = {kind:'idle'} | {kind:'groups';page:ManagementPage<ManagedGroup>}
  | {kind:'members';group:ManagedGroup;page:ManagementPage<ManagedMember>}
  | {kind:'audit';group:ManagedGroup;page:ManagementPage<ManagementAudit>};

export function managementActionText(action:ManagementAction):string {
  if(action.kind==='device')return '撤销设备 '+action.label+' 的身份及证书';
  if(action.kind==='rename')return '将设备组 '+action.group.name+' 改名为 '+action.name;
  if(action.kind==='remove')return '移除 '+action.member.login+' 在 '+action.group.name+' 的成员资格（不删除账号或其他组权限）';
  if(action.kind==='sessions')return '撤销 '+action.member.login+' 的全部会话（仅单组账户）';
  return (action.grant?'授予 ':'撤销 ')+action.member.login+' 的 '+labels[action.role]+' 角色';
}

/** Mounted only by the explicit isolated owner route gate. The parent owns
 * visibility, offline, sign-out and route session invalidation. */
export function StagedAdminManagementPanel({principal,onLocked,onMutation,device}:Readonly<{
  principal:string;onLocked:()=>void;onMutation:()=>void;device?:Readonly<{id:string;label:string}>;
}>) {
  const [screen,setScreen]=useState<Screen>({kind:'idle'});
  const [showAdmission,setShowAdmission]=useState(false);
  const [pending,setPending]=useState<ManagementAction|null>(null);
  const [name,setName]=useState('');
  const [busy,setBusy]=useState(false);
  const [message,setMessage]=useState('尚未读取管理数据。');
  const operation=useRef<AbortController|null>(null);
  useEffect(()=>()=>{
    operation.current?.abort();
    operation.current=null;
  },[]);
  function run(work:(client:ReturnType<typeof createStagedAdminManagement>)=>Promise<Screen|void>,mutation=false){
    if(operation.current)return;
    const controller=new AbortController();
    operation.current=controller;
    setBusy(true);setScreen({kind:'idle'});setPending(null);setName('');
    setMessage(mutation?'正在执行已确认操作，请勿重复提交。':'正在重新验证并读取授权数据。');
    const fetcher:BrowserFetch=(input,init)=>window.fetch(input,{...init,
      signal:AbortSignal.any([controller.signal,AbortSignal.timeout(10000)])});
    void (async()=>{
      try{
        const client=createStagedAdminManagement(CONSOLE,window.location.origin,principal,fetcher);
        const result=await work(client);
        if(controller.signal.aborted||operation.current!==controller)return;
        if(mutation){setMessage('操作已确认；重新读取设备范围。');onMutation();}
        else if(result){setScreen(result);setMessage('本次授权读取已完成。');}
      }catch{
        if(!controller.signal.aborted&&operation.current===controller){
          setMessage('操作或会话未能确认；旧数据已清除。请重新验证，不要自动重试。');
          onLocked();
        }
      }finally{
        if(operation.current===controller){operation.current=null;setBusy(false);}
      }
    })();
  }
  const groups=(cursor?:string)=>run(async client=>({kind:'groups',page:await client.groups(cursor)}));
  const members=(group:ManagedGroup,cursor?:string)=>run(async client=>({kind:'members',group,page:await client.members(group.id,cursor)}));
  const audit=(group:ManagedGroup,cursor?:string)=>run(async client=>({kind:'audit',group,page:await client.audit(group.id,cursor)}));
  if(showAdmission&&!device)return <MemberAdmissionPanel principal={principal} onLocked={onLocked}
    onMutation={onMutation} onBack={()=>setShowAdmission(false)}/>;
  return <Card className="detail-tabs-card">
    <CardHeader><CardTitle>{device?'设备安全操作':'管理中心'}</CardTitle>
      <CardDescription>隔离管理候选 · 服务端逐次授权；不代表生产许可。</CardDescription></CardHeader>
    <CardContent>
      <p role="status" aria-live="polite">{message}</p>
      {device ? <button type="button" className="danger-action" disabled={busy||pending!==null}
        onClick={()=>setPending({kind:'device',id:device.id,label:device.label})}>准备撤销设备证书</button>
      : <div className="top-actions">
        <button type="button" className="secondary-action" disabled={busy||pending!==null}
          onClick={()=>groups()}>读取授权设备组</button>
        <button type="button" className="secondary-action" disabled={busy||pending!==null}
          onClick={()=>{setScreen({kind:'idle'});setShowAdmission(true);}}>成员邀请（隔离候选）</button>
      </div>}
      {screen.kind==='groups'&&<>
        <Table scrollRegionLabel="授权设备组"><TableHeader><TableRow><TableHead>设备组</TableHead><TableHead>操作</TableHead></TableRow></TableHeader>
          <TableBody>{screen.page.items.map(group=><TableRow key={group.id}><TableCell>{group.name}</TableCell>
            <TableCell><button className="secondary-action" type="button" disabled={pending!==null} onClick={()=>members(group)}>管理成员</button></TableCell></TableRow>)}</TableBody></Table>
        {screen.page.items.length===0&&<p>当前没有可管理的设备组。</p>}
        <button className="secondary-action" type="button" disabled={!screen.page.nextCursor||pending!==null}
          onClick={()=>groups(screen.page.nextCursor??undefined)}>下一页设备组</button>
      </>}
      {screen.kind==='members'&&<>
        <h3>{screen.group.name} · 组成员</h3>
        <div className="top-actions">
          <button className="secondary-action" type="button" disabled={pending!==null}
            onClick={()=>audit(screen.group)}>明确读取管理审计</button>
          <button className="secondary-action" type="button" disabled={pending!==null} onClick={()=>members(screen.group)}>刷新成员</button>
        </div>
        <form className="directory-controls" onSubmit={event=>{
          event.preventDefault();
          if(!pending&&validManagementName(name))setPending({kind:'rename',group:screen.group,name});
        }}>
          <label>新设备组名称<Input value={name} maxLength={240} disabled={pending!==null} onChange={e=>setName(e.target.value)}/></label>
          <button className="secondary-action" type="submit" disabled={pending!==null||!validManagementName(name)}>准备改名</button>
        </form>
        <Table scrollRegionLabel="授权组成员"><TableHeader><TableRow><TableHead>账号</TableHead><TableHead>状态</TableHead><TableHead>角色</TableHead><TableHead>操作</TableHead></TableRow></TableHeader>
          <TableBody>{screen.page.items.map(member=><TableRow key={member.id}>
            <TableCell>{member.login}</TableCell><TableCell>{member.enabled?'启用':'停用'}</TableCell>
            <TableCell>{member.roles.map(role=>labels[role]).join('、')}</TableCell>
            <TableCell><div className="top-actions">
              {!member.roles.includes('owner_security_admin')&&member.login!==principal&&editableRoles.map(role=>{
                const grant=!member.roles.includes(role);
                return <button key={role} className="secondary-action" type="button"
                  disabled={pending!==null||(grant?!member.enabled:member.roles.length===1)}
                  onClick={()=>setPending({kind:'role',group:screen.group,member,role,grant})}>
                  {grant?'授予':'撤销'}{labels[role]}</button>;
              })}
              {!member.roles.includes('owner_security_admin')&&member.login!==principal&&
                member.roles.every(role=>editableRoles.some(allowed=>allowed===role))&&
                <button className="danger-action" type="button" disabled={pending!==null}
                  onClick={()=>setPending({kind:'remove',group:screen.group,member})}>准备移除成员</button>}
              <button className="danger-action" type="button" disabled={pending!==null}
                onClick={()=>setPending({kind:'sessions',group:screen.group,member})}>准备撤销会话</button>
            </div></TableCell>
          </TableRow>)}</TableBody></Table>
        {screen.page.items.length===0&&<p>当前授权页无成员。</p>}
        <button className="secondary-action" type="button" disabled={!screen.page.nextCursor||pending!==null}
          onClick={()=>members(screen.group,screen.page.nextCursor??undefined)}>下一页成员</button>
      </>}
      {screen.kind==='audit'&&<>
        <h3>{screen.group.name} · 管理事务审计</h3>
        <p>此次读取本身会记录审计。仅展示管理元数据，不含活动内容或凭据。</p>
        <button className="secondary-action" type="button" onClick={()=>members(screen.group)}>返回成员</button>
        <Table scrollRegionLabel="组内管理审计"><TableHeader><TableRow><TableHead>UTC 时间</TableHead><TableHead>动作</TableHead><TableHead>结果</TableHead><TableHead>操作者 ID</TableHead><TableHead>资源 ID</TableHead></TableRow></TableHeader>
          <TableBody>{screen.page.items.map(row=><TableRow key={row.id}><TableCell>{row.recordedAt}</TableCell>
            <TableCell>{row.action}</TableCell><TableCell>{row.outcome==='allowed'?'允许':'拒绝'}</TableCell>
            <TableCell>{row.actorId}</TableCell><TableCell>{row.resourceId??'无'}</TableCell></TableRow>)}</TableBody></Table>
        {screen.page.items.length===0&&<p>当前授权页无审计记录。</p>}
        <button className="secondary-action" type="button" disabled={!screen.page.nextCursor}
          onClick={()=>audit(screen.group,screen.page.nextCursor??undefined)}>明确读取下一页审计</button>
      </>}
      {pending&&<section aria-label="确认管理操作" className="disabled-actions">
        <div><strong>确认：{managementActionText(pending)}</strong>
          <p>服务端将重新核验权限并记录事务审计。会话撤销可能立即退出；不确定结果不可自动重试。</p></div>
        <button type="button" className="secondary-action" onClick={()=>setPending(null)}>取消</button>
        <button type="button" className="danger-action" disabled={busy}
          onClick={()=>run(client=>client.apply(pending),true)}>确认执行</button>
      </section>}
      <p className="freshness-note">每页最多 50 条；没有全局授权、后台轮询或持久化管理数据。</p>
    </CardContent>
  </Card>;
}

/** Explicit owner-management candidate only; server independently gates every command.
 * Receipt IDs are manually handed off via a trusted channel, never placed in URLs/storage. */
function MemberAdmissionPanel({principal,onLocked,onMutation,onBack}:Readonly<{
  principal:string;onLocked:()=>void;onMutation:()=>void;onBack:()=>void;
}>) {
  const [own,setOwn]=useState('');
  const [group,setGroup]=useState('');
  const [target,setTarget]=useState('');
  const [role,setRole]=useState<ManagedRole>('it_operator');
  const [receiptId,setReceiptId]=useState('');
  const [receipt,setReceipt]=useState<AdmissionReceipt|null>(null);
  const [pending,setPending]=useState<'request'|'approve'|'accept'|'revoke'|null>(null);
  const [busy,setBusy]=useState(false);
  const [message,setMessage]=useState('仅隔离候选；需服务端独立开启。没有全局账号查询。');
  const current=useRef<AbortController|null>(null);
  useEffect(()=>()=>{current.current?.abort();current.current=null;},[]);
  function run(work:(client:ReturnType<typeof createStagedAdminManagement>,active:()=>boolean)=>Promise<void>){
    if(current.current)return;
    const controller=new AbortController();current.current=controller;
    setBusy(true);setPending(null);setReceipt(null);setMessage('正在重新验证会话，请勿重复提交。');
    const fetcher:BrowserFetch=(input,init)=>window.fetch(input,{...init,
      signal:AbortSignal.any([controller.signal,AbortSignal.timeout(10000)])});
    const active=()=>current.current===controller&&!controller.signal.aborted;
    void (async()=>{
      try{
        const client=createStagedAdminManagement(CONSOLE,window.location.origin,principal,fetcher);
        await work(client,active);
      }catch{
        if(active()){setOwn('');setReceipt(null);setReceiptId('');setGroup('');setTarget('');
          setMessage('请求未确认或功能未开启；请重新验证，不自动重试。');onLocked();}
      }finally{if(active()){current.current=null;setBusy(false);}}
    })();
  }
  const disabled=busy||pending!==null;
  const canRequest=!!own&&validAdmissionId(group)&&validAdmissionId(target)&&target!==own;
  return <Card className="detail-tabs-card">
    <CardHeader><CardTitle role="heading" aria-level={2}>成员邀请</CardTitle><CardDescription>请求、独立审批、本人确认；不提供账号搜索。</CardDescription></CardHeader>
    <CardContent>
      <p role="status" aria-live="polite">{message}</p>
      <button type="button" className="secondary-action" disabled={disabled} onClick={onBack}>返回管理中心</button>
      <div className="directory-controls">
        <button type="button" className="secondary-action" disabled={disabled} onClick={()=>run(async (client,active)=>{
          const id=await client.admissionSelf();if(!active())return;setOwn(id);setMessage('已核实当前账号 ID。仅通过可信渠道交付。');
        })}>明确读取本人账号 ID</button>
        {own&&<label>本人账号 ID<Input readOnly value={own}/></label>}
      </div>
      <form className="directory-controls" onSubmit={event=>{event.preventDefault();if(canRequest&&!disabled)setPending('request');}}>
        <label>来源设备组 ID<Input value={group} maxLength={36} disabled={disabled} onChange={e=>setGroup(e.target.value)}/></label>
        <label>目标本人账号 ID<Input value={target} maxLength={36} disabled={disabled} onChange={e=>setTarget(e.target.value)}/></label>
        <label>邀请角色<select aria-label="邀请角色" value={role} disabled={disabled} onChange={e=>setRole(e.target.value==='security_auditor'?'security_auditor':'it_operator')}>
          <option value="it_operator">IT 运维</option><option value="security_auditor">安全审计员</option>
        </select></label>
        <button type="submit" className="secondary-action" disabled={disabled||!canRequest}>准备发起邀请</button>
      </form>
      <form className="directory-controls" onSubmit={event=>{event.preventDefault();if(validAdmissionId(receiptId)&&!disabled)run(async (client,active)=>{
        const value=await client.inspectAdmission(receiptId);if(!active())return;setReceipt(value);setMessage('已核实邀请，读取已审计。');
      });}}>
        <label>精确邀请 ID<Input value={receiptId} maxLength={36} disabled={disabled} onChange={e=>{setReceiptId(e.target.value);setReceipt(null);}}/></label>
        <button type="submit" className="secondary-action" disabled={disabled||!validAdmissionId(receiptId)}>读取邀请</button>
      </form>
      {receipt&&<section aria-label="精确邀请详情">
        <dl><dt>邀请 ID</dt><dd>{receipt.binding.id}</dd>
          <dt>设备组 ID</dt><dd>{receipt.binding.group}</dd><dt>发起者 ID</dt><dd>{receipt.binding.requester}</dd>
          <dt>目标账号 ID</dt><dd>{receipt.binding.target}</dd><dt>角色</dt><dd>{labels[receipt.binding.role]}</dd>
          <dt>审批者 ID</dt><dd>{receipt.approver??'尚未审批'}</dd><dt>状态</dt><dd>{({pending:'待审批',approved:'待本人确认',consumed:'已消费',revoked:'已撤回',expired:'已过期'})[receipt.state]}</dd></dl>
        <div className="top-actions">
          <button type="button" className="secondary-action" disabled={disabled||!own||receipt.state!=='pending'||own===receipt.binding.requester||own===receipt.binding.target}
            onClick={()=>setPending('approve')}>准备独立审批</button>
          <button type="button" className="secondary-action" disabled={disabled||!own||receipt.state!=='approved'||own!==receipt.binding.target}
            onClick={()=>setPending('accept')}>准备本人确认</button>
          <button type="button" className="danger-action" disabled={disabled||!own||!['pending','approved','expired'].includes(receipt.state)||![receipt.binding.requester,receipt.binding.target,receipt.approver].includes(own)}
            onClick={()=>setPending('revoke')}>准备撤回</button>
        </div>
      </section>}
      {pending&&<section aria-label="确认成员邀请操作" className="disabled-actions">
        <div><strong>{pending==='request'?'确认发起：'+group+' / '+target+' / '+labels[role]:
          '确认'+({approve:'独立审批',accept:'本人加入',revoke:'撤回'}[pending])+'：'+receipt?.binding.id}</strong>
          <p>请核实精确 ID 与角色。服务端再次检查全部权限；不确定结果不可自动重试。</p></div>
        <button type="button" className="secondary-action" onClick={()=>setPending(null)}>取消</button>
        <button type="button" className="danger-action" disabled={busy} onClick={()=>{
          if(pending==='request')run(async (client,active)=>{
            const binding=await client.requestAdmission(group,target,role);
            if(!active())return;
            if(binding.requester!==own)throw new Error('Mismatched requester');
            setReceiptId(binding.id);setReceipt({binding,approver:null,state:'pending'});
            setMessage('邀请已发起，精确 ID 仅通过可信渠道交付。');
          });
          else if(receipt){const action=pending,view=receipt;run(async (client,active)=>{
            await client.applyAdmission(action,view);
            if(!active())return;
            setMessage('操作已确认，请明确重新读取邀请状态。');
            if(action==='accept')onMutation();
          });}
        }}>确认执行</button>
      </section>}
      <p className="freshness-note">不保存邀请、账号 ID 或 CSRF 到浏览器存储，不后台查询，不自动重试。</p>
    </CardContent>
  </Card>;
}
