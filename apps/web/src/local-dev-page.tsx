import { headers } from 'next/headers';
import { notFound } from 'next/navigation';
import { acceptsDailyEdge, acceptsDevelopmentEnrollmentPage } from './local-dev-proof';
import { StagedConsoleRouteBoundary } from './staged-console-route-boundary';

export async function LocalDevPage({view}: {view: 'login' | 'devices' | 'enrollment'}) {
  const proof=(await headers()).get('x-lanveriq-local-probe-edge');
  if (!acceptsDailyEdge(proof)) notFound();
  const independent=process.env.LANVERIQ_LOCAL_DEV_ENROLLMENT==='1';
  const developmentEnrollment=acceptsDevelopmentEnrollmentPage(proof);
  // Expiry must never downgrade the isolated UI to the old owner session.
  if(independent&&!developmentEnrollment || view==='enrollment'&&!developmentEnrollment ||
      view==='devices'&&independent) notFound();
  // UI mount only, never a business approval. Existing launchers do not set
  // this switch; the explicit edge proof above and ordinary mode are mandatory.
  const ownerManagement=view==='devices'&&!independent&&process.env.LANVERIQ_LOCAL_DEV_ADMIN_MANAGEMENT==='1';
  return <StagedConsoleRouteBoundary view={view} localOwner developmentEnrollment={developmentEnrollment} ownerManagement={ownerManagement}/>;
}
