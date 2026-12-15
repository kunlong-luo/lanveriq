/**
 * NXT-03B build-only bridge: Java 25 + Springdoc -> Orval-generated
 * Fetch/React Query hooks, using the ACTUAL Next.js package dependency
 * graph. Not imported into any runtime page, component, Route Handler,
 * Server Action or deployed server entrypoint.
 *
 * These values are never invoked. A type-level regression must fail CI
 * rather than silently substituting handwritten DTOs.
 */
import {
  csrf, consoleLogin, consoleLogout, current, list, find, overview,
  getCsrfUrl, getConsoleLoginUrl, getConsoleLogoutUrl,
  useConsoleLogin, useConsoleLogout, useList, useCurrent,
  useAdminRequestMemberAdmission, useAdminInspectMemberAdmission, useAdminApproveMemberAdmission,
  useAdminAcceptMemberAdmission, useAdminRevokeMemberAdmission, useAdminMemberAdmissionSelf,
} from '../.generated-contract/lanveriq';
import type {
  ConsoleCsrfToken, ConsoleLoginBody, ConsoleSessionInfo,
  DeviceHealthSummary, ScopedDeviceDirectoryPage, ScopedMonitoringOverview,
} from '../.generated-contract/model';
// Shared DTO assertions live in the existing model bridge, not a second copy.
export {
  generatedPageAccepted as generatedModelToNextDisplay,
  csrfRequired as csrfIsRequired,
  sessionRequired as sessionIsRequired,
  itemIdentityRequired as identityIsRequired,
  itemsRequired as pageItemsAreRequired,
  heartbeatOptional as heartbeatMayBeAbsent,
  cursorOptional as cursorMayBeAbsent,
  monitoringRequired as monitoringCountsAreRequired,
  loginRequiresPassword,
} from './typecheck';

export type NextGeneratedClient = {
  csrf: typeof csrf;
  login: typeof consoleLogin;
  logout: typeof consoleLogout;
  session: typeof current;
  list: typeof list;
  detail: typeof find;
  overview: typeof overview;
  csrfUrl: typeof getCsrfUrl;
  loginUrl: typeof getConsoleLoginUrl;
  logoutUrl: typeof getConsoleLogoutUrl;
  csrfResponse: ConsoleCsrfToken;
  credentials: ConsoleLoginBody;
  currentSession: ConsoleSessionInfo;
  device: DeviceHealthSummary;
  devicePage: ScopedDeviceDirectoryPage;
  monitoringCounts: ScopedMonitoringOverview;
};

// Assert the actual generated hook exports and return shapes without invoking
// hooks or requests. Auth writes must not be regenerated as query hooks.
type MutationOnly<T> =
  'mutate' extends keyof T ? ('refetch' extends keyof T ? never : true) : never;
type QueryOnly<T> =
  'refetch' extends keyof T ? ('mutate' extends keyof T ? never : true) : never;

export const loginIsMutation: MutationOnly<ReturnType<typeof useConsoleLogin>> = true;
export const logoutIsMutation: MutationOnly<ReturnType<typeof useConsoleLogout>> = true;
export const directoryIsQuery: QueryOnly<ReturnType<typeof useList>> = true;
export const sessionIsQuery: QueryOnly<ReturnType<typeof useCurrent>> = true;

export const admissionRequestIsMutation: MutationOnly<ReturnType<typeof useAdminRequestMemberAdmission>> = true;
export const admissionInspectIsMutation: MutationOnly<ReturnType<typeof useAdminInspectMemberAdmission>> = true;
export const admissionApproveIsMutation: MutationOnly<ReturnType<typeof useAdminApproveMemberAdmission>> = true;
export const admissionAcceptIsMutation: MutationOnly<ReturnType<typeof useAdminAcceptMemberAdmission>> = true;
export const admissionRevokeIsMutation: MutationOnly<ReturnType<typeof useAdminRevokeMemberAdmission>> = true;
export const admissionSelfIsMutation: MutationOnly<ReturnType<typeof useAdminMemberAdmissionSelf>> = true;
