'use client';

import { useEffect, useRef, useState } from 'react';
import { Card, CardHeader, CardContent, CardTitle, CardDescription } from './components/ui/card';
import { Input } from './components/ui/input';
import { Table, TableHeader, TableBody, TableRow, TableHead, TableCell } from './components/ui/table';
import { createStagedAdminManagement, validManagementName, type ManagedGroup, type ManagedMember,
  type ManagementAudit, type ManagementPage, type ManagementAction, type ManagedRole } from './lib/staged-admin-management';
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
