package com.lanveriq.server.enrollment;

import java.util.List;
import org.junit.jupiter.api.Test;
import org.springframework.boot.DefaultApplicationArguments;
import org.springframework.mock.env.MockEnvironment;
import static org.junit.jupiter.api.Assertions.assertDoesNotThrow;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.mockito.Mockito.mock;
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
