package com.lanveriq.server.enrollment;

import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.springframework.boot.DefaultApplicationArguments;
import org.springframework.mock.env.MockEnvironment;
import static org.junit.jupiter.api.Assertions.assertDoesNotThrow;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.mockStatic;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;

class DevelopmentEnrollmentCloseRunnerTest {
    private MockEnvironment offline() {
        return new MockEnvironment()
                .withProperty(DevelopmentEnrollmentCloseRunner.FLAG,"true")
                .withProperty("lanveriq.enrollment.development-close-issue","018f0000-0000-7000-8000-000000000001")
                .withProperty("spring.main.web-application-type","none")
                .withProperty("spring.flyway.enabled","false")
                .withProperty("spring.sql.init.mode","never")
                .withProperty("spring.jpa.hibernate.ddl-auto","validate")
                .withProperty("spring.datasource.url","jdbc:postgresql://127.0.0.1:5432/lanveriq")
                .withProperty("spring.datasource.username","pf01_runtime");
    }

    @Test
    void rejectsUnsafeConfigurationBeforeContextRefresh() {
        assertFalse(DevelopmentEnrollmentCloseRunner.enabled(new MockEnvironment()));
        assertDoesNotThrow(()->DevelopmentEnrollmentCloseRunner.requireOfflineConfiguration(new MockEnvironment()));
        assertDoesNotThrow(()->DevelopmentEnrollmentCloseRunner.requireOfflineConfiguration(offline()));
        for(String flag:List.of("lanveriq.bootstrap.enabled","lanveriq.enrollment.development-http-enabled",
                "lanveriq.console.auth.enabled","lanveriq.redis.enabled","lanveriq.agent.activation.http-enabled",
                "lanveriq.device-revocation.enabled","spring.flyway.enabled")) {
            assertThrows(IllegalStateException.class,()->DevelopmentEnrollmentCloseRunner.requireOfflineConfiguration(
                    offline().withProperty(flag,"true")));
        }
        for(String[] pair:List.of(new String[]{"spring.main.web-application-type","servlet"},
                new String[]{"spring.sql.init.mode","always"},
                new String[]{"spring.jpa.hibernate.ddl-auto","update"},
                new String[]{"spring.jpa.properties.hibernate.hbm2ddl.auto","create"},
                new String[]{"spring.datasource.username","lanveriq"},
                new String[]{"spring.datasource.hikari.username","postgres"},
                new String[]{"spring.datasource.hikari.jdbc-url","jdbc:postgresql://elsewhere/lanveriq"},
                new String[]{"lanveriq.enrollment.development-close-issue","not-a-uuid"})) {
            assertThrows(IllegalStateException.class,()->DevelopmentEnrollmentCloseRunner.requireOfflineConfiguration(
                    offline().withProperty(pair[0],pair[1])));
        }
    }

    @Test
    void closeConsentNeverSurvivesWithdrawalOrReplacementOfExactApproval() {
        UUID issue=UUID.fromString("018f0000-0000-7000-8000-000000000001");
        UUID admin=UUID.fromString("018f0000-0000-7000-8000-000000000002");
        UUID group=UUID.fromString("018f0000-0000-7000-8000-000000000003");
        UUID approvalId=UUID.fromString("018f0000-0000-7000-8000-000000000004");
        UUID token=UUID.fromString("018f0000-0000-7000-8000-000000000005");
        var baseline=new DevelopmentEnrollmentApproval.Baseline(1000,admin,group,3,100,1000);
        var approved=new DevelopmentEnrollmentApproval.CloseApproval(baseline,approvalId,issue,token,
                null,null,null,"-",1100,1220);
        var replaced=new DevelopmentEnrollmentApproval.CloseApproval(baseline,
                UUID.fromString("018f0000-0000-7000-8000-000000000006"),issue,token,
                null,null,null,"-",1100,1220);
        try(var root=mockStatic(DevelopmentEnrollmentApproval.class)) {
            for(Optional<DevelopmentEnrollmentApproval.CloseApproval> after:
                    List.of(Optional.<DevelopmentEnrollmentApproval.CloseApproval>empty(),Optional.of(replaced))) {
                var selection=mock(EnrollmentSelectionService.class);
                root.when(()->DevelopmentEnrollmentApproval.currentClose(issue))
                        .thenReturn(Optional.of(approved),after);
                var runner=new DevelopmentEnrollmentCloseRunner(selection,offline(),()->true);
                assertThrows(IllegalStateException.class,()->runner.run(new DefaultApplicationArguments()));
                verifyNoInteractions(selection);
            }
            root.when(()->DevelopmentEnrollmentApproval.currentClose(issue)).thenReturn(Optional.of(approved));
            var cancelled=mock(EnrollmentSelectionService.class);
            assertThrows(IllegalStateException.class,()->new DevelopmentEnrollmentCloseRunner(
                    cancelled,offline(),()->false).run(new DefaultApplicationArguments()));
            verifyNoInteractions(cancelled);
            var confirmed=mock(EnrollmentSelectionService.class);
            assertDoesNotThrow(()->new DevelopmentEnrollmentCloseRunner(
                    confirmed,offline(),()->true).run(new DefaultApplicationArguments()));
            verify(confirmed).closeApprovedDevelopment(approved,"pf01_runtime");
        }
    }

    @Test
    void missingIndependentApprovalNeverPromptsOrCallsBusinessService() {
        assertThrows(IllegalStateException.class,()->DevelopmentEnrollmentCloseRunner.requireApprovedOfflineStart(offline()));
        var selection=mock(EnrollmentSelectionService.class);
        var runner=new DevelopmentEnrollmentCloseRunner(selection,offline(),()->{
            throw new AssertionError("Must not prompt without approval");
        });
        assertThrows(IllegalStateException.class,()->runner.run(new DefaultApplicationArguments()));
        verifyNoInteractions(selection);
    }
}
