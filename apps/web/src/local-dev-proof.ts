import { timingSafeEqual } from 'node:crypto';

export function acceptsDailyEdge(supplied: string | null) {
  const expected = process.env.LANVERIQ_LOCAL_DEV_PROOF;
  return process.env.NODE_ENV === 'development' &&
    process.env.LANVERIQ_LOCAL_DEV === '1' &&
    !!expected && /^[a-f0-9]{64}$/.test(expected) &&
    !!supplied && /^[a-f0-9]{64}$/.test(supplied) &&
    timingSafeEqual(Buffer.from(supplied), Buffer.from(expected));
}

/** Separate UI mount switch; never a business approval or a trust grant.
 * The ordinary read-only local launcher cannot inherit this switch.
 */
export function acceptsDevelopmentEnrollmentPage(supplied: string | null) {
  const expires=Number(process.env.LANVERIQ_LOCAL_DEV_ENROLLMENT_EXPIRES);
  return acceptsDailyEdge(supplied) && process.env.LANVERIQ_LOCAL_DEV_ENROLLMENT === '1' &&
    Number.isSafeInteger(expires)&&Date.now()<expires*1000;
}
