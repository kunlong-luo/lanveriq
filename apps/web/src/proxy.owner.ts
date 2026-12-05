import { NextResponse, type NextRequest } from 'next/server';
import { acceptsDailyEdge, acceptsDevelopmentEnrollmentPage } from './local-dev-proof';

export const config = {matcher: ['/login/:path*', '/devices/:path*', '/enrollment/:path*']};
export function proxy(request: NextRequest) {
  const independent=process.env.LANVERIQ_LOCAL_DEV_ENROLLMENT==='1';
  const allowed=independent?['/login','/enrollment']:['/login','/devices'];
  const proof=request.headers.get('x-lanveriq-local-probe-edge');
  if (!allowed.includes(request.nextUrl.pathname) ||
      !(independent?acceptsDevelopmentEnrollmentPage(proof):acceptsDailyEdge(proof))) {
    return new NextResponse('Not found', {status:404, headers:{
      'Cache-Control':'no-store', 'Content-Type':'text/plain; charset=utf-8',
      'X-Content-Type-Options':'nosniff',
    }});
  }
  const response = NextResponse.next();
  response.headers.set('Cache-Control', 'private, no-store');
  response.headers.set('Referrer-Policy', 'no-referrer');
  return response;
}
