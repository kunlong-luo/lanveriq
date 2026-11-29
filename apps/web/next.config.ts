import type { NextConfig } from 'next';
import { PHASE_DEVELOPMENT_SERVER } from 'next/constants';

// GitHub Pages hosts ONLY a build-time static, disconnected public preview.
// The ordinary private Node runtime keeps its standalone build and NXT-11
// private-origin security header; never enable this for real authenticated UI.
const pagesPreview = process.env.LANVERIQ_PAGES_STATIC_EXPORT === '1';

const nextConfig: NextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  // No API rewrites, authentication proxy, remote image hosts or live data.
  output: pagesPreview ? 'export' : 'standalone',
  ...(pagesPreview ? {
    basePath: '/lanveriq',
    trailingSlash: true,
    images: { unoptimized: true },
  } : {
    // Immutable public assets must be nosniff even on the private origin.
    async headers() {
      return [{
        source: '/_next/static/:path*',
        headers: [{ key: 'X-Content-Type-Options', value: 'nosniff' }],
      }];
    },
  }),
};

export default function config(phase: string): NextConfig {
  if (process.env.LANVERIQ_LOCAL_DEV !== '1') return nextConfig;
  // Custom file suffixes are recognized ONLY in explicit next dev.
  // A build/start/export with the opt-in present must fail closed.
  if (phase !== PHASE_DEVELOPMENT_SERVER || pagesPreview ||
      !/^[a-f0-9]{64}$/.test(process.env.LANVERIQ_LOCAL_DEV_PROOF ?? '')) {
    throw new Error('Local owner routes require explicit development server and private edge proof');
  }
  return {
    ...nextConfig,
    output: undefined,
    pageExtensions: ['owner.tsx', 'owner.ts'],
    allowedDevOrigins: ['console.lanveriq.internal'],
  };
}
