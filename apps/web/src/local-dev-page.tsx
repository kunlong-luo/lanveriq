import { headers } from 'next/headers';
import { notFound } from 'next/navigation';
import { acceptsDailyEdge, acceptsDevelopmentEnrollmentPage } from './local-dev-proof';
import { StagedConsoleRouteBoundary } from './staged-console-route-boundary';

export async function LocalDevPage({view}: {view: 'login' | 'devices' | 'enrollment'}) {
  const proof=(await headers()).get('x-lanveriq-local-probe-edge');
  if (!acceptsDailyEdge(proof)) notFound();
  const developmentEnrollment=acceptsDevelopmentEnrollmentPage(proof);
  if(view==='enrollment'&&!developmentEnrollment || view==='devices'&&developmentEnrollment) notFound();
  return <StagedConsoleRouteBoundary view={view} localOwner developmentEnrollment={developmentEnrollment}/>;
}
