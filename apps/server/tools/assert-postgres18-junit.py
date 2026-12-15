#!/usr/bin/env python3
"""Fail-closed evidence gate for manually or automatically run synthetic PG18.

Use Gradle's own JUnit XML, not source-file counts or a zero-exit code alone.
This script never starts PostgreSQL or runs a test; it validates what Gradle
actually reported after the explicit manual integrationTest execution.
"""

import re
import sys
from collections import defaultdict
from pathlib import Path
from xml.etree import ElementTree


# Bind evidence to fourteen PG18 and one Redis Testcontainers classes and Gradle XML paths.
# A duplicate simple class name in another package is not database evidence.
PACKAGES = {
    "RedisSharedAclIT": "com.lanveriq.server",
    "PostgreSqlEventIngestionIT": "com.lanveriq.server.events",
    "PostgreSqlDeviceActivationIT": "com.lanveriq.server.events",
    "PostgreSqlDeviceInventoryIT": "com.lanveriq.server.events",
    "PostgreSqlCertificateRegistrationIT": "com.lanveriq.server.enrollment",
    "PostgreSqlFirstPinDoubleReviewIT": "com.lanveriq.server.enrollment",
    "PostgreSqlDeviceRevocationIT": "com.lanveriq.server.events",
    "PostgreSqlDeviceDirectoryIT": "com.lanveriq.server.devices",
    "PostgreSqlAdminAuditAtomicityIT": "com.lanveriq.server.security",
    "PostgreSqlMemberAdmissionIT": "com.lanveriq.server.security",
    "PostgreSqlDeviceTransferIT": "com.lanveriq.server.security",
    "PostgreSqlTransferEventIsolationIT": "com.lanveriq.server.events",
    "PostgreSqlConsoleSecurityWiringIT": "com.lanveriq.server.security",
    "PostgreSqlRoleSeparationIT": "com.lanveriq.server.security",
    "PostgreSqlFidoMdsAcquisitionReceiptIT": "com.lanveriq.server.security",
}

# Minimum discovered tests in independent PG18 and Redis Testcontainers classes.
# Review increases when acceptance cases are added; never lower to hide skips.
MIN_COUNTS = {
    "RedisSharedAclIT": 1,
    "PostgreSqlEventIngestionIT": 25,
    "PostgreSqlDeviceActivationIT": 5,
    "PostgreSqlDeviceInventoryIT": 11,
    "PostgreSqlCertificateRegistrationIT": 5,
    "PostgreSqlFirstPinDoubleReviewIT": 14,
    "PostgreSqlDeviceRevocationIT": 7,
    "PostgreSqlDeviceDirectoryIT": 5,
    "PostgreSqlAdminAuditAtomicityIT": 17,
    "PostgreSqlMemberAdmissionIT": 14,
    "PostgreSqlDeviceTransferIT": 6,
    "PostgreSqlTransferEventIsolationIT": 2,
    "PostgreSqlConsoleSecurityWiringIT": 65,
    "PostgreSqlRoleSeparationIT": 6,
    "PostgreSqlFidoMdsAcquisitionReceiptIT": 8,
}

# Independent mandatory negative/transaction evidence. A future suite may
# contain additional tests, but none of these gates may disappear silently.
REQUIRED_CASES = {
    "PostgreSqlTransferEventIsolationIT": {
        "retirementPreservesCommittedSourceHistoryAndRejectsReplayOrRetag",
        "inFlightEventWaitsForRetirementCommitAndCannotObtainAck",
    },
    "PostgreSqlDeviceTransferIT": {
        "targetOpaqueHandoffCannotExposeSourceOrAuthorizeEnrollment",
        "disablingTransferWriteFlagCannotRestoreRetiredRealtimeScope",
        "duplicateTransferDoesNotWaitForLockedReceipt",
        "dualOwnersRetireOnlySourceIdentityAndFenceRealtimeScope",
        "wrongOwnerExactBindingEpochAndWithdrawalReject",
        "targetAuditFailureRollsBackSourceCredentialsAndConsumption",
    },
    "PostgreSqlMemberAdmissionIT": {
        "accountCreatedAfterOpaqueRequestCannotReadConsumeOrWithdrawIt",
        "httpBusinessDenialAuditsOnlyCurrentActorAndConstantAction",
        "selfIdentityIsCurrentAuthenticatedAccountOnly",
        "exactReceiptHandoffRequiresParticipantAndCurrentOwnerAndAuditsRead",
        "admissionRateBudgetRejectsExcessRequestsWithoutBusinessWrites",
        "actualServletChainRequiresCsrfOriginAndThreeExactParticipants",
        "duplicateRequestDoesNotWaitForLockedInvitation",
        "concurrentWithdrawalAndAcceptanceSerializeOneTerminalDecision",
        "unrelatedActorAndMisboundInvitationCannotAlterHistory",
        "threePartiesCommitExactRoleOnceWithoutRevivingGrant",
        "wrongActorBindingWithdrawalAndRotatedOwnerFailClosed",
        "expiredAndActiveGrantRequestsCannotCommitMembership",
        "suppressedAuditRollsBackConsumptionAndRole",
        "concurrentAcceptanceHasOneCommittedWinner",
    },
    "RedisSharedAclIT": {"restrictedUserCanOnlyUseExpiringHintsAndDeniedCredentialsDegrade"},
    "PostgreSqlFidoMdsAcquisitionReceiptIT": {
        "v30SourceBoundAcquisitionPersistsDbHashesAndExactlyOneAudit",
        "v30RejectsReplaySkippedSequenceSwappedSourceAndMutatedOrTruncatedHistory",
        "v30SuppressedAcquisitionAuditRollsBackThenRetryAndAuditCannotBeRebound",
        "c16DetachedWitnessMatchesExactPostgresTailAndRejectsOldForgedOrForeign",
        "c17AnchoredWitnessHistoryRejectsTruncationForgeryAndStaleDatabaseTail",
        "c18DbOwnerRewindRejectsSurvivingHostRetainedWitnessHighWater",
        "c18bActualPgDumpRestoreRejectsStaleBackupAndAcceptsFreshBackup",
        "c18fCloudNeutralArchiveClaimBindsToCurrentPostgresTail",
    },
    "PostgreSqlEventIngestionIT": {
        "postgres18ExecutesAllEightFlywayMigrationsAndNativeUuidv7",
        "eventBatchStatementBaselineKeepsExactAckAndReplay",
        "mixedFullBatchReplayAndAppendRejectsLateConflictAndRecovers",
        "independentDeviceBurstsKeepExactAckAndExposePoolAndPlan",
        "verificationWorkIsComparedAtSparseAndLongDeviceHistory",
        "splitIdentityCollisionAcrossTwoRowsIsRejectedWithoutMutation",
        "reusedEventIdLateInBatchRollsBackEarlierNewRow",
        "concurrentIdenticalBatchesSerializeAndDoNotDuplicateEvidence",
        "hostMetricsAreLatestOnlyRateLimitedAndIndependentOfHeartbeatAndInventory",
        "reusedSequenceWithChangedContentRollsBackEarlierNewEventInSameBatch",
        "forbiddenMutationFailsAgainstRealPostgresqlTrigger",
        "concurrentCredentialRevocationWinsBeforeEventWriteWithoutAnAck",
        "anotherActiveDeviceCannotUseTheFirstDevicesCertificateForEventsOrHeartbeat",
        "revokedCertificateCannotAcknowledgeCommittedEventReplayOrRefreshHeartbeat",
    },
    "PostgreSqlDeviceActivationIT": {
        "validActivationCommitsBothRowsAndExactSameCertificateRetryIsIdempotent",
        "pendingCredentialCannotSendHeartbeatBeforeActivation",
        "expiredPendingEnrollmentAndRevokedCertificateRemainDenied",
        "twoConcurrentSameCertificateActivationsSerializeAndConverge",
        "v9ToV13UpgradeKeepsLegacyLedgerAndBindsNewRequestsToEpoch",
        "realHeartbeatTransactionPersistsServerOwnedCredentialEpoch",
        "internalEpochInspectionUsesLiveCredentialAndDoesNotReleaseReplayOrModifyState",
        "serverIssuesImmutableCredentialEpochAndAllowsRevocation",
    },
    "PostgreSqlDeviceInventoryIT": {
        "v8StoresMultipleNicsAndIpv4Ipv6ThenReplacesCompleteChildren",
        "postgresNicInsertFailurePreservesLastCommittedCompleteInventory",
        "postgresAddressInsertFailurePreservesLastCommittedCompleteInventory",
        "postgresVolumeInsertFailurePreservesLastCommittedCompleteInventory",
        "competingHigherAndLowerRevisionsCannotRegressCurrentInventory",
        "certificateRegisteredToOneDeviceCannotWriteAnotherActiveDevicesInventory",
    },
    "PostgreSqlFirstPinDoubleReviewIT": {
        "twoDistinctReviewersCommitWithRequestAndAuditWithoutSigning",
        "selfReviewWrongGroupAndReplayAreRejectedWithoutAudit",
        "revokedFirstReviewerOrApplicantSessionRotationBlocksSecond",
        "silentlySuppressedReviewAuditRollsBackVoteThenAllowsRetry",
        "postgresConstraintsRejectSkippedSecondStepAndHistoryMutation",
        "twoConcurrentSecondReviewsSerializeWithOnlyOneCommittedWinner",
        "unverifiedOrMisboundStepUpNeverWritesAnApprovalOrAudit",
        "expiredFutureOrWrongMethodStepUpIsRejectedAndDoesNotConsumeVote",
        "oneStepUpProofCannotBeReplayedByAnotherIndependentReviewer",
        "sqlCannotInsertEvidenceLessVoteEvenWithGroupPrivilege",
        "challengeIsServerRandomHashedAndProductionVerifierCannotConsume",
        "syntheticVerifiedChallengeIsOneUseAndBoundToActorSessionRequestAndAction",
        "staleOrExpiredChallengeCannotBeSpentOrHistoryRewritten",
        "expiredChallengeCannotBeConsumedEvenWithSyntheticVerifier",
    },
    "PostgreSqlCertificateRegistrationIT": {
        "emptyDevelopmentScopeRequiresExactExclusiveLiveActorAndEmptyGroup",
        "lockedDevelopmentScopeRequiresWritableReadCommittedOuterTransaction",
        "lockedDevelopmentScopeRechecksAfterRealConcurrentGroupLockWait",
        "developmentIssueBudgetPreservesStricterLimitsAndRejectsExpiredWindow",
        "developmentIssueBudgetCancelsRealLockWaitAndRollsBack",
        "developmentIssueBudgetRejectsAlreadyArmedLongerTimer",
        "developmentIssueBudgetTerminatesWholeTransactionAndRecoversPool",
        "developmentIssueWindowUsesFreshDatabaseClockAfterLock",
        "approvedDevelopmentIssueCommitsExactReceiptAuditAndRejectsCrossScopeReplay",
        "approvedDevelopmentIssueAuditSuppressionRollsBackAndAllowsSameApprovalRetry",
        "approvedDevelopmentIssueCannotEraseRebindOrCommitWithoutReceipt",
        "approvedDevelopmentIssueRejectsUnknownTimerAndMissingIndependentRecord",
        "approvedDevelopmentPairBindsTokenCsrDeviceAuditAndDeniesLegacyReview",
        "approvedDevelopmentPairAuditFailureRollsBackAllRowsAndRetainsToken",
        "approvedDevelopmentPairRejectsRotatedSessionAndCrossScopeToken",
        "approvedDevelopmentLifecycleCommitsReviewPkixRegistrationAndActivationInOrder",
        "approvedDevelopmentLifecycleAuditFailureRollsBackEveryStage",
        "approvedDevelopmentLifecycleRejectsExpiredRotatedAndCrossDeviceScope",
        "approvedDevelopmentClosureBlocksUnpairedTokenWithoutErasingHistory",
        "approvedDevelopmentClosureRevokesExactActiveCredentialAndRollsBackAuditFailure",
        "approvedDevelopmentConcurrentReviewOnlyOneCommitsAndCloseIsTerminal",
        "independentDevelopmentRegistrationBurstsKeepExactLifecycleAndAudit",
        "approvedDevelopmentLifecycleUsesIndependentRestrictedJpaLogin",
        "approvedDevelopmentProductServiceEntrypointsUseIndependentRestrictedJpaLogin",
        "independentRolePoliciesIsolateAccountDeviceCredentialAndAuthAudit",
        "independentHistoryReadPoliciesHideForeignLineageAndDenyDirectAppend",
        "independentIssuerAuthorizationMustComeFromSeparateDatabasePrincipal",
        "localExpiredRenewalIsScopedAtomicAndIssuesNewEpochWithoutRebindingHistory",
        "realPasswordManifestOpenSslAndPostgresCommitInstallSameIdentity",
        "scopedTokenCsrAndReviewFormOnePostgresPendingIdentityLifecycle",
        "scopedOwnerReviewsAndRegistersOnlyPendingCredentialWithAudit",
        "unscopedAdminCannotReviewOrCreateCertificate",
        "failedTransactionRevertsReviewCertificateAndAuditTogether",
        "silentlyDroppedAuditInsertRollsBackCertificateAndReview",
        "disablingAdminDuringDeviceLockWaitRejectsStaleReviewAndAudit",
    },
    "PostgreSqlDeviceRevocationIT": {
        "scopedOwnerRevokesActiveIdentityAndCredentialsOnceAndDeniesHeartbeat",
        "wrongGroupAndDisabledSecurityAdminCannotRevokeOrAudit",
        "failedAuditInsertRollsBackBothCredentialAndDeviceRevocation",
        "silentlyDroppedAuditInsertRollsBackRevocationAndPermitsRetry",
        "disablingAdminWhileRevocationWaitsForDeviceLockDeniesWithoutMutation",
        "rotatingSessionWhileRevocationWaitsForDeviceLockDeniesWithoutMutation",
    },
    "PostgreSqlDeviceDirectoryIT": {
        "groupScopedKeysetAndDetailDoNotLeakOtherGroupOrPrivateNetwork",
        "scopedDirectoryReadUsesOneSqlStatementAcrossPageSizes",
        "hostMetricDetailRequiresLiveOperationalGrantAndNeverEntersList",
        "restrictedNetworkReadRequiresLiveGrantAndCommittedMetadataAudit",
        "scopedInventoryReadBaselineAtRepresentativeCardinalities",
        "transactionLocalStatementTimeoutRollsBackAndDoesNotLeak",
        "persistenceSafetyConfigurationIsEffective",
        "disabledAdministratorLosesAllHealthScopeDespiteStalePrincipal",
        "monitoringOverviewCountsOnlyCurrentGroupsAndExcludesPendingFromOffline",
        "monitoringOverviewDisablesAllCountsAfterCurrentGrantIsRemoved",
    },
    "PostgreSqlConsoleSecurityWiringIT": {
        "bootDiscoversConditionalConsoleChainsAndBlocksAnonymousReads",
        "actuatorOnlyDiscoversReadOnlyHealth",
        "postgresPoolBaselinePreservesSafeDefaults",
        "isolatedPoolSaturationTimesOutAndRecovers",
        "realPostgresGroupsAreIsolatedAtActualServletEndpoints",
        "fullBootPostgresNeverAutoMountsPasskeyRoutesFromDependency",
        "passkeyUserHandleIsStableGloballyUniqueAndReadThroughJpa",
        "passkeyIdIsGloballyUniqueAndOwnerPublicKeyAndRpAreImmutable",
        "passkeyCountersAndRevocationCannotRollBackOrResurrect",
        "officialWebAuthnUserAdapterReadsOnlyActivePg18UserHandles",
        "completeSpringWebAuthnCredentialAdapterIsStillFailClosedWithPg18Rows",
        "stagedCredentialRecordEnforcesOwnerHandleAndRpWithoutEnablingAuthentication",
        "latestStoredPasskeyCounterCasRejectsStaleReplaysAndWrongOwners",
        "counterlessCredentialProvidesNoAuthorizationAndDisabledOrRevokedOwnerDenies",
        "silentlySuppressedCounterAuditRollsBackSignatureUpdate",
        "realPostgresBootCannotAutoInstallStagedWebAuthn4JVerifierOrTrustSource",
        "registrationNonceIsCSPRNGHashOnlyAndProductionHasNoTrustedPromotion",
        "registrationNonceCannotCrossActorsOrReplayEvenWithSyntheticTestVerifier",
        "registrationRotatedSessionAndImmutableNonceHistoryFailClosed",
        "revocationFreezesAllSubsequentPasskeyCredentialStateInV19",
        "untrustedCandidateRequiresConsumedChallengeAndNeverGrantsAuthentication",
        "candidateCannotBeReboundToOtherOwnerCredentialOrRotatedSession",
        "candidateReceiptCannotReplayDeleteOrUpgradeUntrustedAssurance",
        "failedUntrustedCandidateInsertRollsBackChallengeAndBothAudits",
        "attestationRejectionRequiresV20CandidateAndRecordsOnlyNotTrusted",
        "attestationRejectionCannotReplayUpgradeOrEraseHistory",
        "attestationRejectionDeniesForeignActorAndRotatedSession",
        "suppressedAttestationRejectionAuditRollsBackReceiptThenAllowsRetry",
        "attestationRootProposalPersistsOnlyUntrustedCanonicalDerAndSha256",
        "attestationRootProposalCannotReplayUpgradeOrDelete",
        "attestationRootProposalRejectsRotatedDisabledAndUnscopedActor",
        "suppressedAttestationRootProposalAuditRollsBackInsert",
        "independentRootScreeningsStayUntrustedAndBoundToCertificate",
        "rootScreeningRejectsSelfReviewForeignScopeSkippedAndRepeatedSteps",
        "rootScreeningDeniesRotatedProposerAndRevokedFirstReviewer",
        "rootScreeningSqlCannotForgeDigestUpgradeOrErase",
        "suppressedRootScreeningAuditRollsBackStepAndAllowsRetry",
        "rootDisqualificationStopsNewOrSecondScreeningWithoutRewritingHistory",
        "rootDisqualificationRejectsUnscopedRotatedAndDisabledActors",
        "rootDisqualificationCannotForgeFingerprintReplayOrErase",
        "suppressedRootDisqualificationAuditRollsBackAndAllowsRetry",
        "concurrentRootScreeningWaitsForDisqualificationAndRejects",
        "offlineSignedMdsInspectorIsNotInstalledOrTrustedByRealPgBoot",
        "offlinePkixMdsSigningInspectorNeverBecomesApprovedSpringTrustSource",
        "syntheticMdsObservationsMaintainImmutableDigestChainAndAudit",
        "syntheticMdsObservationsRejectReplayedSkippedAndForgedPredecessor",
        "syntheticMdsObservationsDenyUnscopedDisabledAndRotatedSessions",
        "syntheticMdsSqlCannotEraseOrPromoteUntrustedHistory",
        "syntheticMdsObservationSwallowedAuditRollsBackThenRetries",
        "syntheticMdsConcurrentFirstObservationHasOneCommittedWinner",
        "syntheticSourceReceiptsBindRootTimeCrlBlobAndPredecessorAtomically",
        "syntheticSourceReceiptsRejectReplayTimeRollbackAnchorSwapAndForgedPredecessor",
        "syntheticSourceReceiptHistoryNeverPromotesMutatesOrDeletes",
        "syntheticSourceReceiptRejectsRotatedOwnerSessionWithoutSideEffect",
        "v27DirectSqlSourceReceiptMustHaveDbOwnedAudit",
        "v27SuppressedAuditAbortsDirectSqlAndLedgerThenAllowsSafeRetry",
        "v27SourceAuditCannotBeUpdatedDeletedOrTruncated",
        "v27SourceAuditAndReceiptRollbackTogetherOnTransactionFailure",
        "v28CrossStreamFenceLinksReceiptsAndDbAudits",
        "v28FenceRejectsFreshStreamReplayAndTimeRollbackWithoutOrphans",
        "v28FenceCannotForgePredecessorMutateHistoryOrEraseAudit",
        "v28SuppressedCheckpointAuditRollsBackSourceReceiptAndAllowsRetry",
        "v28FenceCannotCrossOwnerOrRotatedSession",
        "v28ConcurrentCrossStreamFirstCheckpointHasOneCommittedWinner",
        "v29HistoricalSourceHistoryCannotTruncateOrCascade",
        "v29SameOwnerCannotResetFenceWithNewPinsOrDirectSql",
        "v29ConcurrentSameOwnerFenceGenesisCommitsExactlyOne",
        "v29DisposableReaderRoleCannotDmlTruncateOrDisableSecurityTriggers",
    },
    "PostgreSqlRoleSeparationIT": {
        "migratorOwnsAllFlywayMigrationsAndRuntimeHasNarrowAppWrite",
        "runtimeCannotInheritOrSetMigratorAndCannotUseDdlOrTruncate",
        "runtimeCannotMutateUntrustedHistoryAuditOrFlywayDespiteLimitedDml",
        "futureMigratorObjectsNeverImplicitlyGrantRuntimeAccess",
        "realSpringJpaSessionRevocationRollsBackIfRuntimeCannotWriteAudit",
        "realSpringJpaRevocationCannotCommitWithoutSessionVersionUpdateGrant",
    },
    "PostgreSqlAdminAuditAtomicityIT": {
        "suppressedBootstrapGrantRollsBackUserAndGroupWithoutAudit",
        "suppressedBootstrapAuditRollsBackUserGroupAndGrant",
        "successfulBootstrapHasOneScopedOwnerAndNoImplicitDataGrant",
        "suppressedSessionAuditRollsBackVersionAndAllowsRetry",
        "wrongGroupAndDisabledIssuerCannotChangeSessionVersionOrAudit",
        "groupScopedRevocationRejectsMultiGroupTargetWithoutMutationOrAudit",
        "ordinaryManagementScopesPagesAndAuditAndRejectsCrossGroup",
        "managementAuditSuppressionRollsBackRoleAndRefusesAuditRead",
        "managementRoleChangeDeniesRotatedOwnerAfterActualUserLockWait",
        "managementRoleGrantDeniesTargetDisabledDuringActualUserLockWait",
        "managementRoleGrantUsesLockedTargetStateAndBoundedStatements",
        "ordinaryGroupRenameRequiresCurrentNameScopeAndCommittedAudit",
        "memberOffboardingIsScopedAndAtomicWithoutGlobalAccountMutation",
        "managementStatementBudgetAndScopedAuditIndexExperiment",
        "sessionRevocationRejectsRotatedIssuerAfterActualIssuerLockWait",
        "successfulSessionRevocationCommitsExactlyOneAuditPerIncrement",
        "revokedOwnerGrantDuringTargetLockWaitDeniesWithoutSessionMutation",
    },
}


def verify_reports(directory: Path) -> list[str]:
    """Return concise public-safe failure messages; never emit test payloads."""
    reports = sorted(directory.glob("TEST-*.xml"))
    if not reports:
        return ["No Gradle integration JUnit XML reports found"]
    errors: list[str] = []
    observed: dict[str, set[str]] = defaultdict(set)
    total = 0

    expected_reports = {
        f"TEST-{package}.{class_name}.xml": (package, class_name)
        for class_name, package in PACKAGES.items()
    }
    for report in reports:
        expected = expected_reports.get(report.name)
        if expected is None:
            errors.append(f"Unknown integration test report: {report.name}")
            continue
        package, class_name = expected
        expected_qualified = f"{package}.{class_name}"
        try:
            root = ElementTree.parse(report).getroot()
        except (ElementTree.ParseError, OSError):
            errors.append(f"Unreadable integration JUnit XML: {report.name}")
            continue
        if root.tag != "testsuite" or root.get("name") != expected_qualified:
            errors.append(f"Wrong JUnit suite identity: {report.name}")
            continue

        cases = list(root.iter("testcase"))
        declared_tests = root.get("tests")
        if declared_tests is not None and (
                not declared_tests.isdecimal() or int(declared_tests) != len(cases)):
            errors.append(f"Inconsistent JUnit test count: {report.name}")
        for status in ("failures", "errors", "skipped"):
            value = root.get(status)
            if value is not None and (not value.isdecimal() or int(value) != 0):
                errors.append(f"Nonzero or invalid JUnit {status}: {report.name}")

        for case in cases:
            total += 1
            qualified = case.get("classname", "")
            method_name = case.get("name", "").split("(", 1)[0]
            if qualified != expected_qualified:
                errors.append(f"Wrong JUnit testcase class: {report.name}")
                continue
            if not method_name:
                errors.append(f"JUnit testcase without identity: {report.name}")
                continue
            if any(case.find(status) is not None
                   for status in ("failure", "error", "skipped")):
                errors.append(f"Failed, errored or skipped: {class_name}.{method_name}")
                continue
            if method_name in observed[class_name]:
                errors.append(f"Duplicate test result: {class_name}.{method_name}")
                continue
            observed[class_name].add(method_name)

    for class_name, minimum in MIN_COUNTS.items():
        count = len(observed[class_name])
        if count < minimum:
            errors.append(f"{class_name}: only {count} passing tests; require >= {minimum}")
        missing = REQUIRED_CASES[class_name] - observed[class_name]
        for name in sorted(missing):
            errors.append(f"Missing mandatory test: {class_name}.{name}")

    if total == 0:
        errors.append("JUnit reports contained no executed testcases")
    return errors


# Emit only the exact allowlisted numeric record from the real suite XML.
_POOL_LINE = re.compile(
    r"POOL_BASELINE max=([0-9]{1,9}) minIdle=([0-9]{1,9}) "
    r"acquireTimeoutMs=([0-9]{1,12}) validationTimeoutMs=([0-9]{1,12}) "
    r"idleTimeoutMs=([0-9]{1,12}) maxLifetimeMs=([0-9]{1,12}) "
    r"active=([0-9]{1,9}) idle=([0-9]{1,9}) waiting=([0-9]{1,9}) "
    r"sampleAcquireUs=([0-9]{1,12})"
)


def read_pool_baseline(directory: Path) -> str:
    """Require one bounded numeric sample; never print arbitrary test stdout."""
    path = directory / "TEST-com.lanveriq.server.security.PostgreSqlConsoleSecurityWiringIT.xml"
    try:
        root = ElementTree.parse(path).getroot()
        lines = [
            line.strip()
            for node in root.iter("system-out")
            for line in (node.text or "").splitlines()
            if line.strip().startswith("POOL_BASELINE")
        ]
    except (ElementTree.ParseError, OSError):
        raise ValueError("Pool baseline report unreadable") from None
    if len(lines) != 1:
        raise ValueError("Require exactly one pool baseline sample")
    match = _POOL_LINE.fullmatch(lines[0])
    if not match:
        raise ValueError("Invalid pool baseline sample format")
    maximum, minimum, acquire, validation, _, _, active, idle, _, _ = map(int, match.groups())
    if not (maximum >= 1 and 0 <= minimum <= maximum
            and acquire > 0 and validation > 0 and 1 <= active <= maximum
            and active + idle <= maximum):
        raise ValueError("Inconsistent pool baseline sample")
    return match.group(0)


_SATURATION_LINE = re.compile(
    r"POOL_SATURATION attempt=([1-3]) capacity=2 timeoutMs=1000 "
    r"elapsedMs=([0-9]{1,4}) recovered=1"
)


def read_pool_saturation(directory: Path) -> list[str]:
    """Read three successful bounded synthetic trials, never raw stdout."""
    path = directory / "TEST-com.lanveriq.server.security.PostgreSqlConsoleSecurityWiringIT.xml"
    try:
        root = ElementTree.parse(path).getroot()
        lines = [
            line.strip()
            for node in root.iter("system-out")
            for line in (node.text or "").splitlines()
            if line.strip().startswith("POOL_SATURATION")
        ]
    except (ElementTree.ParseError, OSError):
        raise ValueError("Pool saturation report unreadable") from None
    if len(lines) != 3:
        raise ValueError("Require exactly three pool saturation trials")
    seen = {}
    for line in lines:
        match = _SATURATION_LINE.fullmatch(line)
        if not match:
            raise ValueError("Invalid pool saturation sample format")
        attempt, elapsed = map(int, match.groups())
        if attempt in seen or not 900 <= elapsed <= 3500:
            raise ValueError("Duplicate or out-of-range pool saturation trial")
        seen[attempt] = match.group(0)
    return [seen[attempt] for attempt in (1, 2, 3)]


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: assert-postgres18-junit.py <Gradle integrationTest XML directory>",
              file=sys.stderr)
        return 2
    directory = Path(sys.argv[1])
    errors = verify_reports(directory)
    if errors:
        for error in errors:
            print("PG18 EVIDENCE BLOCKED: " + error, file=sys.stderr)
        return 1
    try:
        baseline = read_pool_baseline(directory)
        saturation = read_pool_saturation(directory)
        print(baseline)
        for line in saturation:
            print(line)
    except ValueError as error:
        print("PG18 EVIDENCE BLOCKED: " + str(error), file=sys.stderr)
        return 1
    print(f"PG18/Redis synthetic JUnit evidence verified: all {len(PACKAGES)} "
          f"Testcontainers classes, at least {sum(MIN_COUNTS.values())} "
          "passing tests including separate migrator/runtime PG18 privileges; "
          "no failed, errored or skipped cases.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
