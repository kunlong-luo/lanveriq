import { createHash, timingSafeEqual } from 'node:crypto';
import { closeSync, constants, fstatSync, lstatSync, openSync, readSync } from 'node:fs';
import { dirname } from 'node:path';

const authority = '/etc/lanveriq-web';
const sha256 = /^[a-f0-9]{64}$/;

// Do not trust inherited environment values alone. The fixed records must
// still be root-managed, bounded, readable and identical to the launch
// observation. No caller-selected paths or persistent in-process cache.
function recordMatches(name: string, limit: number, expected: string | undefined, privateGid?: number) {
  if (!expected || !sha256.test(expected)) return false;
  const path = authority + '/' + name;
  let fd: number | undefined;
  try {
    for (let parent = dirname(path); ; parent = dirname(parent)) {
      const st = lstatSync(parent);
      if (!st.isDirectory() || st.uid !== 0 || (st.mode & 0o022) !== 0) return false;
      if (parent === '/') break;
    }
    fd = openSync(path, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK);
    const before = fstatSync(fd, { bigint: true });
    const mode = Number(before.mode & 0o7777n);
    if (!before.isFile() || before.uid !== 0n || before.nlink !== 1n ||
        before.size <= 0n || before.size > BigInt(limit) ||
        (privateGid === undefined ? ![0o444,0o644].includes(mode) :
         before.gid !== BigInt(privateGid) || ![0o440,0o640].includes(mode))) return false;
    const data = Buffer.alloc(limit + 1);
    let count = 0;
    while (count < data.length) {
      const n = readSync(fd, data, count, data.length - count, null);
      if (!n) break;
      count += n;
    }
    const after = fstatSync(fd, { bigint: true });
    const current = lstatSync(path, { bigint: true });
    const same = (st: typeof before) => st.dev === before.dev && st.ino === before.ino &&
      st.size === before.size && st.mtimeNs === before.mtimeNs && st.ctimeNs === before.ctimeNs;
    return BigInt(count) === before.size && same(after) && same(current) &&
      timingSafeEqual(Buffer.from(createHash('sha256').update(data.subarray(0,count)).digest('hex')),
        Buffer.from(expected));
  } catch { return false; }
  finally { if (fd !== undefined) closeSync(fd); }
}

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
  const uid=process.getuid?.(), gid=process.getgid?.();
  const env=process.env;
  if (!acceptsDailyEdge(supplied) || env.LANVERIQ_LOCAL_DEV_ENROLLMENT !== '1' ||
      !Number.isSafeInteger(expires) || Date.now()>=expires*1000 ||
      uid===undefined || gid===undefined || uid<=0 || gid<=0 ||
      String(uid)!==env.LANVERIQ_LOCAL_DEV_WEB_UID || String(gid)!==env.LANVERIQ_LOCAL_DEV_WEB_GID)
    return false;
  return recordMatches('enrollment-development-edge.properties',1024,env.LANVERIQ_LOCAL_DEV_EDGE_SHA256) &&
    recordMatches('enrollment-development-launch.properties',1024,env.LANVERIQ_LOCAL_DEV_LAUNCH_SHA256,gid) &&
    recordMatches('enrollment-development-console-ca.crt',16384,env.LANVERIQ_LOCAL_DEV_CA_SHA256) &&
    Date.now()<expires*1000;
}
