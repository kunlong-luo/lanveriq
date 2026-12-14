"""Synthetic-only unit tests for strict PG18 JUnit evidence gate."""

import runpy
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree

gate = runpy.run_path(str(Path(__file__).with_name("assert-postgres18-junit.py")))
verify_reports = gate["verify_reports"]
minimums = gate["MIN_COUNTS"]
mandatory = gate["REQUIRED_CASES"]
packages = gate["PACKAGES"]


def synthetic_reports(directory: Path, *, omit=None, skipped=None,
                      failure=None, duplicate=None):
    """Generate wholly invented Gradle-shaped results, not DB evidence."""
    for cls, minimum in minimums.items():
        qualified = f"{packages[cls]}.{cls}"
        suite = ElementTree.Element("testsuite", name=qualified)
        methods = sorted(mandatory[cls])
        methods += [f"syntheticExtra{i}" for i in range(minimum - len(methods))]
        for name in methods:
            if (cls, name) == omit:
                continue
            case = ElementTree.SubElement(suite, "testcase", {
                "classname": qualified,
                "name": f"{name}()",
            })
            if (cls, name) == skipped:
                ElementTree.SubElement(case, "skipped")
            if (cls, name) == failure:
                ElementTree.SubElement(case, "failure")
            if (cls, name) == duplicate:
                ElementTree.SubElement(suite, "testcase", {
                    "classname": qualified,
                    "name": f"{name}()",
                })
        ElementTree.ElementTree(suite).write(
            directory / f"TEST-{qualified}.xml",
            encoding="utf-8", xml_declaration=True)


class PostgresEvidenceGateTest(unittest.TestCase):
    def test_redis_acl_actual_integration_case_is_mandatory(self):
        cls = "RedisSharedAclIT"
        method = "restrictedUserCanOnlyUseExpiringHintsAndDeniedCredentialsDegrade"
        for kind in ("omit", "skipped", "failure"):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as tmp:
                synthetic_reports(Path(tmp), **{kind: (cls, method)})
                self.assertIn("Missing mandatory test: " + cls + "." + method,
                              verify_reports(Path(tmp)))

    def test_v30_acquisition_ledger_mandatory_pg18_evidence(self):
        cls = "PostgreSqlFidoMdsAcquisitionReceiptIT"
        self.assertEqual(8, minimums[cls])
        for method in sorted(mandatory[cls]):
            with self.subTest(method=method), tempfile.TemporaryDirectory() as tmp:
                synthetic_reports(Path(tmp), omit=(cls, method))
                self.assertIn(
                    "Missing mandatory test: " + cls + "." + method,
                    verify_reports(Path(tmp)),
                )

    def test_pool_and_query_budget_cases_cannot_disappear(self):
        for cls, method in (
            ("PostgreSqlDeviceDirectoryIT", "scopedDirectoryReadUsesOneSqlStatementAcrossPageSizes"),
            ("PostgreSqlDeviceDirectoryIT", "transactionLocalStatementTimeoutRollsBackAndDoesNotLeak"),
            ("PostgreSqlDeviceDirectoryIT", "persistenceSafetyConfigurationIsEffective"),
            ("PostgreSqlConsoleSecurityWiringIT", "actuatorOnlyDiscoversReadOnlyHealth"),
            ("PostgreSqlConsoleSecurityWiringIT", "postgresPoolBaselinePreservesSafeDefaults"),
            ("PostgreSqlConsoleSecurityWiringIT", "isolatedPoolSaturationTimesOutAndRecovers"),
        ):
            with self.subTest(method=method), tempfile.TemporaryDirectory() as tmp:
                synthetic_reports(Path(tmp), omit=(cls, method))
                self.assertIn("Missing mandatory test: " + cls + "." + method,
                              verify_reports(Path(tmp)))

    def test_pool_baseline_only_emits_one_allowlisted_numeric_record(self):
        read = gate["read_pool_baseline"]
        good = ("POOL_BASELINE max=10 minIdle=10 acquireTimeoutMs=30000 "
                "validationTimeoutMs=5000 idleTimeoutMs=600000 maxLifetimeMs=1800000 "
                "active=1 idle=9 waiting=0 sampleAcquireUs=25")
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            path = directory / "TEST-com.lanveriq.server.security.PostgreSqlConsoleSecurityWiringIT.xml"
            def write(value):
                root = ElementTree.Element("testsuite")
                ElementTree.SubElement(root, "system-out").text = value
                ElementTree.ElementTree(root).write(path, encoding="utf-8")
            write("unrelated synthetic log\n" + good)
            self.assertEqual(good, read(directory))
            for bad in ("", good + "\n" + good, good + " private-extra",
                        good.replace("max=10", "max=0"),
                        good.replace("active=1", "active=10"),
                        good.replace("sampleAcquireUs=25", "sampleAcquireUs=not-a-number")):
                with self.subTest(value=bad):
                    write(bad)
                    with self.assertRaises(ValueError):
                        read(directory)

    def test_pool_saturation_rejects_missing_duplicate_and_unbounded_trials(self):
        read = gate["read_pool_saturation"]
        good = [
            f"POOL_SATURATION attempt={i} capacity=2 timeoutMs=1000 elapsedMs=1002 recovered=1"
            for i in (1, 2, 3)
        ]
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            path = directory / "TEST-com.lanveriq.server.security.PostgreSqlConsoleSecurityWiringIT.xml"

            def write(lines):
                root = ElementTree.Element("testsuite")
                ElementTree.SubElement(root, "system-out").text = "\n".join(lines)
                ElementTree.ElementTree(root).write(path, encoding="utf-8")

            write(["unrelated log"] + good)
            self.assertEqual(good, read(directory))
            for bad in (good[:2], good + [good[0]], [good[0], good[0], good[2]],
                        [good[0].replace("elapsedMs=1002", "elapsedMs=899"), *good[1:]],
                        [good[0].replace("elapsedMs=1002", "elapsedMs=3501"), *good[1:]],
                        [good[0].replace("recovered=1", "recovered=0"), *good[1:]],
                        [good[0] + " private-extra", *good[1:]]):
                with self.subTest(lines=bad):
                    write(bad)
                    with self.assertRaises(ValueError):
                        read(directory)

    def test_complete_synthetic_junit_matrix_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            synthetic_reports(Path(tmp))
            self.assertEqual([], verify_reports(Path(tmp)))

    def test_db_role_split_mandatory_real_pg18_cases_cannot_disappear(self):
        role = "PostgreSqlRoleSeparationIT"
        self.assertEqual(6, minimums[role])
        self.assertEqual(6, len(mandatory[role]))
        for method in sorted(mandatory[role]):
            with self.subTest(method=method), tempfile.TemporaryDirectory() as tmp:
                synthetic_reports(Path(tmp), omit=(role, method))
                self.assertIn(
                    "Missing mandatory test: " + role + "." + method,
                    verify_reports(Path(tmp)),
                )

    def test_no_reports_cannot_claim_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIn("No Gradle integration JUnit XML reports found",
                          verify_reports(Path(tmp)))

    def test_v25_untrusted_metadata_monotonic_evidence_cannot_disappear(self):
        for method in (
            "syntheticMdsObservationsMaintainImmutableDigestChainAndAudit",
            "syntheticMdsObservationsRejectReplayedSkippedAndForgedPredecessor",
            "syntheticMdsObservationsDenyUnscopedDisabledAndRotatedSessions",
            "syntheticMdsSqlCannotEraseOrPromoteUntrustedHistory",
            "syntheticMdsObservationSwallowedAuditRollsBackThenRetries",
            "syntheticMdsConcurrentFirstObservationHasOneCommittedWinner",
        ):
            with self.subTest(method=method), tempfile.TemporaryDirectory() as tmp:
                synthetic_reports(Path(tmp),
                                  omit=("PostgreSqlConsoleSecurityWiringIT", method))
                self.assertIn(
                    "Missing mandatory test: PostgreSqlConsoleSecurityWiringIT." + method,
                    verify_reports(Path(tmp)),
                )

    def test_offline_pkix_signer_never_becomes_a_trust_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            synthetic_reports(Path(tmp),
                              omit=("PostgreSqlConsoleSecurityWiringIT",
                                    "offlinePkixMdsSigningInspectorNeverBecomesApprovedSpringTrustSource"))
            self.assertIn(
                "Missing mandatory test: PostgreSqlConsoleSecurityWiringIT.offlinePkixMdsSigningInspectorNeverBecomesApprovedSpringTrustSource",
                verify_reports(Path(tmp)),
            )

    def test_offline_signed_mds_inspector_cannot_be_automounted(self):
        with tempfile.TemporaryDirectory() as tmp:
            synthetic_reports(Path(tmp),
                              omit=("PostgreSqlConsoleSecurityWiringIT",
                                    "offlineSignedMdsInspectorIsNotInstalledOrTrustedByRealPgBoot"))
            self.assertIn(
                "Missing mandatory test: PostgreSqlConsoleSecurityWiringIT.offlineSignedMdsInspectorIsNotInstalledOrTrustedByRealPgBoot",
                verify_reports(Path(tmp)),
            )

    def test_v24_terminal_disqualification_tests_cannot_disappear(self):
        for method in (
            "rootDisqualificationStopsNewOrSecondScreeningWithoutRewritingHistory",
            "rootDisqualificationRejectsUnscopedRotatedAndDisabledActors",
            "rootDisqualificationCannotForgeFingerprintReplayOrErase",
            "suppressedRootDisqualificationAuditRollsBackAndAllowsRetry",
            "concurrentRootScreeningWaitsForDisqualificationAndRejects",
        ):
            with self.subTest(method=method), tempfile.TemporaryDirectory() as tmp:
                synthetic_reports(Path(tmp),
                                  omit=("PostgreSqlConsoleSecurityWiringIT", method))
                self.assertIn(
                    "Missing mandatory test: PostgreSqlConsoleSecurityWiringIT." + method,
                    verify_reports(Path(tmp)),
                )

    def test_v23_two_independent_screenings_remain_mandatory(self):
        for method in (
            "independentRootScreeningsStayUntrustedAndBoundToCertificate",
            "rootScreeningRejectsSelfReviewForeignScopeSkippedAndRepeatedSteps",
            "rootScreeningDeniesRotatedProposerAndRevokedFirstReviewer",
            "rootScreeningSqlCannotForgeDigestUpgradeOrErase",
            "suppressedRootScreeningAuditRollsBackStepAndAllowsRetry",
        ):
            with self.subTest(method=method), tempfile.TemporaryDirectory() as tmp:
                synthetic_reports(Path(tmp),
                                  omit=("PostgreSqlConsoleSecurityWiringIT", method))
                self.assertIn(
                    "Missing mandatory test: PostgreSqlConsoleSecurityWiringIT." + method,
                    verify_reports(Path(tmp)),
                )

    def test_v22_untrusted_root_intake_evidence_cannot_disappear(self):
        for method in (
            "attestationRootProposalPersistsOnlyUntrustedCanonicalDerAndSha256",
            "attestationRootProposalCannotReplayUpgradeOrDelete",
            "attestationRootProposalRejectsRotatedDisabledAndUnscopedActor",
            "suppressedAttestationRootProposalAuditRollsBackInsert",
        ):
            with self.subTest(method=method), tempfile.TemporaryDirectory() as tmp:
                synthetic_reports(Path(tmp),
                                  omit=("PostgreSqlConsoleSecurityWiringIT", method))
                self.assertIn(
                    "Missing mandatory test: PostgreSqlConsoleSecurityWiringIT." + method,
                    verify_reports(Path(tmp)),
                )

    def test_v21_attestation_rejection_security_gates_are_mandatory(self):
        for method in (
            "attestationRejectionRequiresV20CandidateAndRecordsOnlyNotTrusted",
            "attestationRejectionCannotReplayUpgradeOrEraseHistory",
            "attestationRejectionDeniesForeignActorAndRotatedSession",
            "suppressedAttestationRejectionAuditRollsBackReceiptThenAllowsRetry",
        ):
            with self.subTest(method=method), tempfile.TemporaryDirectory() as tmp:
                synthetic_reports(Path(tmp),
                                  omit=("PostgreSqlConsoleSecurityWiringIT", method))
                self.assertIn(
                    "Missing mandatory test: PostgreSqlConsoleSecurityWiringIT." + method,
                    verify_reports(Path(tmp)),
                )

    def test_v20_atomic_rollback_must_have_real_pg18_junit_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            synthetic_reports(Path(tmp),
                              omit=("PostgreSqlConsoleSecurityWiringIT",
                                    "failedUntrustedCandidateInsertRollsBackChallengeAndBothAudits"))
            self.assertIn(
                "Missing mandatory test: PostgreSqlConsoleSecurityWiringIT.failedUntrustedCandidateInsertRollsBackChallengeAndBothAudits",
                verify_reports(Path(tmp)),
            )

    def test_v20_untrusted_candidate_never_disappears_from_pg_evidence(self):
        for method in (
            "untrustedCandidateRequiresConsumedChallengeAndNeverGrantsAuthentication",
            "candidateCannotBeReboundToOtherOwnerCredentialOrRotatedSession",
            "candidateReceiptCannotReplayDeleteOrUpgradeUntrustedAssurance",
        ):
            with self.subTest(method=method), tempfile.TemporaryDirectory() as tmp:
                synthetic_reports(Path(tmp),
                                  omit=("PostgreSqlConsoleSecurityWiringIT", method))
                self.assertIn(
                    "Missing mandatory test: PostgreSqlConsoleSecurityWiringIT." + method,
                    verify_reports(Path(tmp)),
                )

    def test_v19_registration_nonce_and_revocation_freeze_are_mandatory(self):
        mandatory = (
            "registrationNonceIsCSPRNGHashOnlyAndProductionHasNoTrustedPromotion",
            "registrationNonceCannotCrossActorsOrReplayEvenWithSyntheticTestVerifier",
            "registrationRotatedSessionAndImmutableNonceHistoryFailClosed",
            "revocationFreezesAllSubsequentPasskeyCredentialStateInV19",
        )
        for method in mandatory:
            with self.subTest(method=method), tempfile.TemporaryDirectory() as tmp:
                synthetic_reports(Path(tmp),
                                  omit=("PostgreSqlConsoleSecurityWiringIT", method))
                self.assertIn(
                    "Missing mandatory test: PostgreSqlConsoleSecurityWiringIT." + method,
                    verify_reports(Path(tmp)),
                )

    def test_untrusted_webauthn4j_cannot_autowire_into_real_boot_context(self):
        method = "realPostgresBootCannotAutoInstallStagedWebAuthn4JVerifierOrTrustSource"
        with tempfile.TemporaryDirectory() as tmp:
            synthetic_reports(Path(tmp), omit=("PostgreSqlConsoleSecurityWiringIT", method))
            self.assertIn(
                "Missing mandatory test: PostgreSqlConsoleSecurityWiringIT." + method,
                verify_reports(Path(tmp)),
            )

    def test_v18_full_record_and_latest_counter_evidence_cannot_disappear(self):
        required = (
            "stagedCredentialRecordEnforcesOwnerHandleAndRpWithoutEnablingAuthentication",
            "latestStoredPasskeyCounterCasRejectsStaleReplaysAndWrongOwners",
            "counterlessCredentialProvidesNoAuthorizationAndDisabledOrRevokedOwnerDenies",
            "silentlySuppressedCounterAuditRollsBackSignatureUpdate",
        )
        for method in required:
            with self.subTest(method=method), tempfile.TemporaryDirectory() as tmp:
                synthetic_reports(Path(tmp),
                                  omit=("PostgreSqlConsoleSecurityWiringIT", method))
                self.assertIn(
                    "Missing mandatory test: PostgreSqlConsoleSecurityWiringIT." + method,
                    verify_reports(Path(tmp)),
                )

    def test_v17_challenge_evidence_cannot_disappear(self):
        required = (
            "challengeIsServerRandomHashedAndProductionVerifierCannotConsume",
            "syntheticVerifiedChallengeIsOneUseAndBoundToActorSessionRequestAndAction",
            "staleOrExpiredChallengeCannotBeSpentOrHistoryRewritten",
            "expiredChallengeCannotBeConsumedEvenWithSyntheticVerifier",
        )
        for method in required:
            with self.subTest(method=method), tempfile.TemporaryDirectory() as tmp:
                synthetic_reports(Path(tmp), omit=("PostgreSqlFirstPinDoubleReviewIT", method))
                errors = verify_reports(Path(tmp))
                self.assertIn(
                    "Missing mandatory test: PostgreSqlFirstPinDoubleReviewIT." + method,
                    errors,
                )

    def test_missing_required_case_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = ("PostgreSqlDeviceRevocationIT",
                       "silentlyDroppedAuditInsertRollsBackRevocationAndPermitsRetry")
            synthetic_reports(Path(tmp), omit=missing)
            self.assertTrue(any("Missing mandatory test" in error
                                for error in verify_reports(Path(tmp))))

    def test_new_certificate_audit_and_lock_negatives_cannot_be_omitted(self):
        for required in (
                "silentlyDroppedAuditInsertRollsBackCertificateAndReview",
                "disablingAdminDuringDeviceLockWaitRejectsStaleReviewAndAudit"):
            with tempfile.TemporaryDirectory() as tmp:
                synthetic_reports(Path(tmp), omit=("PostgreSqlCertificateRegistrationIT", required))
                self.assertTrue(any(
                    "Missing mandatory test: PostgreSqlCertificateRegistrationIT." + required
                    in error for error in verify_reports(Path(tmp))))

    def test_eq02_registration_burst_evidence_is_mandatory(self):
        required = "independentDevelopmentRegistrationBurstsKeepExactLifecycleAndAudit"
        with tempfile.TemporaryDirectory() as tmp:
            synthetic_reports(Path(tmp), omit=("PostgreSqlCertificateRegistrationIT", required))
            self.assertIn("Missing mandatory test: PostgreSqlCertificateRegistrationIT." + required,
                          verify_reports(Path(tmp)))

    def test_new_admin_audit_atomicity_suite_is_mandatory(self):
        required = (
            "suppressedBootstrapGrantRollsBackUserAndGroupWithoutAudit",
            "suppressedBootstrapAuditRollsBackUserGroupAndGrant",
            "suppressedSessionAuditRollsBackVersionAndAllowsRetry",
            "wrongGroupAndDisabledIssuerCannotChangeSessionVersionOrAudit",
            "successfulSessionRevocationCommitsExactlyOneAuditPerIncrement",
            "revokedOwnerGrantDuringTargetLockWaitDeniesWithoutSessionMutation",
            "managementRoleGrantDeniesTargetDisabledDuringActualUserLockWait",
            "managementRoleGrantUsesLockedTargetStateAndBoundedStatements",
        )
        for method in required:
            with self.subTest(method=method), tempfile.TemporaryDirectory() as tmp:
                synthetic_reports(Path(tmp), omit=("PostgreSqlAdminAuditAtomicityIT", method))
                self.assertTrue(any(
                    "Missing mandatory test: PostgreSqlAdminAuditAtomicityIT." + method
                    in error for error in verify_reports(Path(tmp))))

    def test_all_five_historical_pg18_failures_are_mandatory(self):
        """Omitting a previously failing negative/rollback case must block acceptance."""
        historical_failures = (
            ("PostgreSqlDeviceActivationIT",
             "expiredPendingEnrollmentAndRevokedCertificateRemainDenied"),
            ("PostgreSqlAdminAuditAtomicityIT",
             "suppressedBootstrapGrantRollsBackUserAndGroupWithoutAudit"),
            ("PostgreSqlAdminAuditAtomicityIT",
             "suppressedBootstrapAuditRollsBackUserGroupAndGrant"),
            ("PostgreSqlAdminAuditAtomicityIT",
             "successfulBootstrapHasOneScopedOwnerAndNoImplicitDataGrant"),
            ("PostgreSqlAdminAuditAtomicityIT",
             "suppressedSessionAuditRollsBackVersionAndAllowsRetry"),
        )
        for cls, method in historical_failures:
            with self.subTest(klass=cls, method=method), tempfile.TemporaryDirectory() as tmp:
                synthetic_reports(Path(tmp), omit=(cls, method))
                errors = verify_reports(Path(tmp))
                self.assertIn(f"Missing mandatory test: {cls}.{method}", errors)

    def test_seventh_suite_cannot_be_replaced_by_six_old_suites(self):
        with tempfile.TemporaryDirectory() as tmp:
            synthetic_reports(Path(tmp))
            (Path(tmp) / ("TEST-" + packages["PostgreSqlAdminAuditAtomicityIT"]
                          + ".PostgreSqlAdminAuditAtomicityIT.xml")).unlink()
            errors = verify_reports(Path(tmp))
            self.assertTrue(any("PostgreSqlAdminAuditAtomicityIT: only 0 passing tests"
                                in error for error in errors))

    def test_eighth_console_security_wiring_suite_is_mandatory(self):
        cls = "PostgreSqlConsoleSecurityWiringIT"
        required = (
            "bootDiscoversConditionalConsoleChainsAndBlocksAnonymousReads",
            "realPostgresGroupsAreIsolatedAtActualServletEndpoints",
            "fullBootPostgresNeverAutoMountsPasskeyRoutesFromDependency",
            "passkeyUserHandleIsStableGloballyUniqueAndReadThroughJpa",
            "passkeyIdIsGloballyUniqueAndOwnerPublicKeyAndRpAreImmutable",
            "passkeyCountersAndRevocationCannotRollBackOrResurrect",
            "officialWebAuthnUserAdapterReadsOnlyActivePg18UserHandles",
            "completeSpringWebAuthnCredentialAdapterIsStillFailClosedWithPg18Rows",
        )
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            synthetic_reports(directory)
            path = directory / f"TEST-{packages[cls]}.{cls}.xml"
            path.unlink()
            errors = verify_reports(directory)
            self.assertTrue(any(f"{cls}: only 0 passing tests" in error
                                for error in errors))
        for method in required:
            with self.subTest(method=method), tempfile.TemporaryDirectory() as tmp:
                synthetic_reports(Path(tmp), omit=(cls, method))
                errors = verify_reports(Path(tmp))
                self.assertIn(f"Missing mandatory test: {cls}.{method}", errors)

    def test_ninth_a11_double_review_suite_and_security_negatives_are_mandatory(self):
        cls = "PostgreSqlFirstPinDoubleReviewIT"
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            synthetic_reports(directory)
            (directory / f"TEST-{packages[cls]}.{cls}.xml").unlink()
            errors = verify_reports(directory)
            self.assertTrue(any(f"{cls}: only 0 passing tests" in error
                                for error in errors))
        for name in sorted(mandatory[cls]):
            with self.subTest(method=name), tempfile.TemporaryDirectory() as tmp:
                synthetic_reports(Path(tmp), omit=(cls, name))
                self.assertIn(f"Missing mandatory test: {cls}.{name}",
                              verify_reports(Path(tmp)))

    def test_mismatched_gradle_suite_and_case_class_are_rejected(self):
        cls = "PostgreSqlAdminAuditAtomicityIT"
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            synthetic_reports(directory)
            path = directory / f"TEST-{packages[cls]}.{cls}.xml"
            tree = ElementTree.parse(path)
            tree.getroot().set("name", f"com.lanveriq.server.events.{cls}")
            tree.write(path, encoding="utf-8")
            self.assertTrue(any("Wrong JUnit suite identity" in error
                                for error in verify_reports(directory)))
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            synthetic_reports(directory)
            path = directory / f"TEST-{packages[cls]}.{cls}.xml"
            tree = ElementTree.parse(path)
            tree.getroot().find("testcase").set(
                "classname", f"com.lanveriq.server.events.{cls}")
            tree.write(path, encoding="utf-8")
            self.assertTrue(any("Wrong JUnit testcase class" in error
                                for error in verify_reports(directory)))

    def test_unknown_report_and_inconsistent_suite_metadata_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            synthetic_reports(directory)
            (directory / "TEST-unknown.Spoof.xml").write_text(
                '<testsuite name="unknown.Spoof"><testcase name="other" '
                'classname="unknown.Spoof"/></testsuite>')
            self.assertTrue(any("Unknown integration test report" in error
                                for error in verify_reports(directory)))
        cls = "PostgreSqlEventIngestionIT"
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            synthetic_reports(directory)
            path = directory / f"TEST-{packages[cls]}.{cls}.xml"
            tree = ElementTree.parse(path)
            tree.getroot().set("tests", "999")
            tree.getroot().set("skipped", "1")
            tree.write(path, encoding="utf-8")
            errors = verify_reports(directory)
            self.assertTrue(any("Inconsistent JUnit test count" in error
                                for error in errors))
            self.assertTrue(any("Nonzero or invalid JUnit skipped" in error
                                for error in errors))

    def test_skipped_and_failed_tests_fail_even_when_counts_present(self):
        with tempfile.TemporaryDirectory() as tmp:
            key = ("PostgreSqlDeviceRevocationIT",
                   "scopedOwnerRevokesActiveIdentityAndCredentialsOnceAndDeniesHeartbeat")
            synthetic_reports(Path(tmp), skipped=key)
            self.assertTrue(any("skipped" in error for error in verify_reports(Path(tmp))))
        with tempfile.TemporaryDirectory() as tmp:
            key = ("PostgreSqlDeviceInventoryIT",
                   "postgresNicInsertFailurePreservesLastCommittedCompleteInventory")
            synthetic_reports(Path(tmp), failure=key)
            self.assertTrue(any("Failed, errored" in error
                                for error in verify_reports(Path(tmp))))

    def test_duplicate_case_and_corrupt_junit_xml_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            key = ("PostgreSqlDeviceActivationIT",
                   "pendingCredentialCannotSendHeartbeatBeforeActivation")
            synthetic_reports(Path(tmp), duplicate=key)
            self.assertTrue(any("Duplicate test result" in error
                                for error in verify_reports(Path(tmp))))
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            synthetic_reports(directory)
            cls = "PostgreSqlEventIngestionIT"
            (directory / f"TEST-{packages[cls]}.{cls}.xml").write_text(
                "<testsuite><testcase")
            self.assertTrue(any("Unreadable integration JUnit XML" in error
                                for error in verify_reports(directory)))


if __name__ == "__main__":
    unittest.main()
