import { timingSafeEqual } from 'node:crypto';

export function acceptsDailyEdge(supplied: string | null) {
  const expected = process.env.LANVERIQ_LOCAL_DEV_PROOF;
  return process.env.NODE_ENV === 'development' &&
    process.env.LANVERIQ_LOCAL_DEV === '1' &&
    !!expected && /^[a-f0-9]{64}$/.test(expected) &&
    !!supplied && /^[a-f0-9]{64}$/.test(supplied) &&
    timingSafeEqual(Buffer.from(supplied), Buffer.from(expected));
}
