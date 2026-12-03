// Disposable hosted Linux only: mount the existing shared candidate.
import {existsSync,mkdirSync,writeFileSync} from 'node:fs';
import {basename,join,resolve} from 'node:path';
const gates=['LANVERIQ_SYNTHETIC_PF01_PAIRING','LANVERIQ_SYNTHETIC_PF01_BROWSER',
  'LANVERIQ_SYNTHETIC_CADDY_BRIDGE','LANVERIQ_SYNTHETIC_CONSOLE_SESSION',
  'LANVERIQ_SYNTHETIC_BROWSER_PROBE','LANVERIQ_SYNTHETIC_NEXTJS_PROBE'];
if(process.env.GITHUB_ACTIONS!=='true'||process.env.RUNNER_ENVIRONMENT!=='github-hosted'||
    process.env.RUNNER_OS!=='Linux'||gates.some(k=>process.env[k]!=='1')||
    basename(process.cwd())!=='web')throw new Error('isolated PF-01 only');
const root=resolve(process.cwd()),dir=join(root,'src/app/synthetic-pf01-enrollment');
if(!existsSync(join(root,'src/staged-enrollment-panel.tsx'))||existsSync(dir))
  throw new Error('unexpected fixture path');
mkdirSync(dir,{mode:0o700});
writeFileSync(join(dir,'page.tsx'),`// Disposable CI only; never commit this route.
import {StagedConsoleWorkspace} from '@/staged-console-workspace';
export const dynamic='force-dynamic';
export default function Page(){return <StagedConsoleWorkspace enrollment={true}/>;}
`,{encoding:'utf8',mode:0o600,flag:'wx'});
console.log('PF-01 temporary browser route installed');
