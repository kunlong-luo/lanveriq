import { NextResponse, type NextRequest } from 'next/server';
import { acceptsDailyEdge } from './local-dev-proof';

export const config = {matcher: ['/login/:path*', '/devices/:path*']};
export function proxy(request: NextRequest) {
  if (!['/login', '/devices'].includes(request.nextUrl.pathname) ||
      !acceptsDailyEdge(request.headers.get('x-lanveriq-local-probe-edge'))) {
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
