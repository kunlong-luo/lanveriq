import { headers } from 'next/headers';
import { notFound } from 'next/navigation';
import { acceptsDailyEdge } from './local-dev-proof';
import { StagedConsoleRouteBoundary } from './staged-console-route-boundary';

export async function LocalDevPage({view}: {view: 'login' | 'devices'}) {
  if (!acceptsDailyEdge((await headers()).get('x-lanveriq-local-probe-edge'))) notFound();
  return <StagedConsoleRouteBoundary view={view} localOwner/>;
}
