/**
 * NXT-03 TYPE-ONLY contract bridge. Input is the Java-generated Springdoc
 * OpenAPI -> Orval output, copied by the server CI after genuine generation.
 * This file is NOT imported by the Next.js runtime, contains NO network
 * call, and does not create routes or an authenticated server-side fetch.
 */
import type {
  DeviceHealthSummary,
  ScopedDeviceDirectoryPage,
  ScopedMonitoringOverview,
  ConsoleSessionInfo,
  ConsoleCsrfToken,
  ConsoleLoginBody,
  EnrollmentSelection,
  EnrollmentGroup,
  EnrollmentPending,
  EnrollmentIssueRequest,
  EnrollmentIssueReceipt,
  EnrollmentCsrReview,
  EnrollmentCertificateRequest,
  EnrollmentCertificateReceipt,
  AdminManagedGroup, AdminManagedMember, AdminManagementAudit,
  AdminManagedGroupPage, AdminManagedMemberPage, AdminManagementAuditPage,
  AdminMemberAdmissionRequest, AdminMemberAdmissionBinding, AdminMemberAdmissionReceiptId,
  AdminMemberAdmissionReceipt, AdminMemberAdmissionAcceptance, AdminMemberAdmissionSelf,
} from '../.generated-contract/model';
import { validateScopedDirectoryPage } from '../src/lib/console-device-projection';
import type { DirectoryState } from '../src/components/device-directory';

type AllRequired<T, K extends keyof T> =
  false extends { [P in K]: {} extends Pick<T, P> ? false : true }[K]
    ? never : true;
type Optional<T, K extends keyof T> =
  {} extends Pick<T, K> ? true : never;

export const itemIdentityRequired: AllRequired<DeviceHealthSummary,
  'device_id' | 'group_id' | 'label' | 'group_name' | 'enrollment_state'> = true;
export const itemsRequired: AllRequired<ScopedDeviceDirectoryPage,'items'> = true;
export const cursorOptional: Optional<ScopedDeviceDirectoryPage,'next_cursor'> = true;
export const heartbeatOptional: Optional<DeviceHealthSummary,'heartbeat_received_at'> = true;
export const monitoringRequired: AllRequired<ScopedMonitoringOverview,
  'as_of' | 'total' | 'online' | 'stale' | 'offline' | 'revoked' | 'pending' | 'retired'> = true;
export const sessionRequired: AllRequired<ConsoleSessionInfo,'login'> = true;
export const csrfRequired: AllRequired<ConsoleCsrfToken,'csrfToken'> = true;
export const loginRequiresPassword: AllRequired<ConsoleLoginBody,'password' | 'username'> = true;

export const generatedPageAccepted:
  (page: ScopedDeviceDirectoryPage) => DirectoryState =
  validateScopedDirectoryPage;
export const generatedItemIdentity: (row: DeviceHealthSummary) => string =
  row => row.device_id;

// PF-01 generated models must preserve every required wire member.
export const enrollmentSelectionRequired: AllRequired<EnrollmentSelection,
  'groups' | 'pending' | 'groupsTruncated' | 'pendingTruncated'> = true;
export const enrollmentGroupRequired: AllRequired<EnrollmentGroup,'id' | 'name'> = true;
export const enrollmentPendingRequired: AllRequired<EnrollmentPending,'deviceId' | 'groupId' | 'groupName'> = true;
export const enrollmentIssueRequired: AllRequired<EnrollmentIssueRequest,'group_id'> = true;
export const enrollmentReceiptRequired: AllRequired<EnrollmentIssueReceipt,
  'token_id' | 'token' | 'policy_notice_version' | 'expires_in_seconds'> = true;
export const enrollmentReviewRequired: AllRequired<EnrollmentCsrReview,
  'deviceId' | 'groupId' | 'publicPem' | 'csrSha256' | 'spkiSha256'> = true;
export const enrollmentCertificateRequired: AllRequired<EnrollmentCertificateRequest,
  'csr_sha256' | 'certificate_chain_pem'> = true;
export const enrollmentCertificateReceiptRequired: AllRequired<EnrollmentCertificateReceipt,
  'deviceId' | 'fingerprint' | 'expiresAt'> = true;

// PF-06 generated model requirements; runtime projections remain stricter.
export const managedGroupRequired: AllRequired<AdminManagedGroup,'id'|'name'> = true;
export const managedMemberRequired: AllRequired<AdminManagedMember,'id'|'login'|'enabled'|'roles'> = true;
export const managementAuditRequired: AllRequired<AdminManagementAudit,'id'|'actorId'|'action'|'outcome'|'recordedAt'> = true;
export const managementGroupItemsRequired: AllRequired<AdminManagedGroupPage,'items'> = true;
export const managementMemberItemsRequired: AllRequired<AdminManagedMemberPage,'items'> = true;
export const managementAuditItemsRequired: AllRequired<AdminManagementAuditPage,'items'> = true;

export const admissionRequestRequired: AllRequired<AdminMemberAdmissionRequest,'group'|'target'|'role'> = true;
export const admissionBindingRequired: AllRequired<AdminMemberAdmissionBinding,'id'|'group'|'requester'|'target'|'role'> = true;
export const admissionReceiptIdRequired: AllRequired<AdminMemberAdmissionReceiptId,'id'> = true;
export const admissionReceiptRequired: AllRequired<AdminMemberAdmissionReceipt,'binding'|'state'> = true;
export const admissionAcceptRequired: AllRequired<AdminMemberAdmissionAcceptance,'binding'|'approver'> = true;
export const admissionSelfRequired: AllRequired<AdminMemberAdmissionSelf,'id'> = true;
