package com.lanveriq.server.enrollment;

import java.io.Console;
import java.util.List;
import java.util.UUID;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.core.env.Environment;
import org.springframework.stereotype.Component;

/** Explicit local terminal closure only. No HTTP endpoint or new grant. */
@Component
@ConditionalOnProperty(prefix="lanveriq.enrollment",name="development-close-enabled",havingValue="true")
public final class DevelopmentEnrollmentCloseRunner implements ApplicationRunner {
    public static final String FLAG="lanveriq.enrollment.development-close-enabled";
    private static final String ISSUE="lanveriq.enrollment.development-close-issue";
    private static final String URL="jdbc:postgresql://127.0.0.1:5432/lanveriq";
    private final EnrollmentSelectionService selection;
    private final Environment environment;
    private final Confirmation confirmation;

    @Autowired
    DevelopmentEnrollmentCloseRunner(EnrollmentSelectionService selection,Environment environment) {
        this(selection,environment,()->{
            Console console=System.console();
            return console!=null && "CLOSE".equals(console.readLine(
                    "Close only the independently approved development enrollment? Type CLOSE: "));
        });
    }

    DevelopmentEnrollmentCloseRunner(EnrollmentSelectionService selection,Environment environment,
                                     Confirmation confirmation) {
        this.selection=selection;
        this.environment=environment;
        this.confirmation=confirmation;
    }

    @FunctionalInterface
    interface Confirmation { boolean accepted(); }

    public static boolean enabled(Environment env) {
        return env.getProperty(FLAG,Boolean.class,false);
    }

    /** Invoked before context refresh, before Flyway, SQL initialization or any runner. */
    public static void requireOfflineConfiguration(Environment env) {
        if (!enabled(env)) return;
        String role=env.getProperty("spring.datasource.username","");
        if (!"none".equals(env.getProperty("spring.main.web-application-type"))
                || !Boolean.FALSE.equals(env.getProperty("spring.flyway.enabled",Boolean.class))
                || !"never".equals(env.getProperty("spring.sql.init.mode"))
                || !"validate".equals(env.getProperty("spring.jpa.hibernate.ddl-auto"))
                || !URL.equals(env.getProperty("spring.datasource.url"))
                || !URL.equals(env.getProperty("spring.datasource.hikari.jdbc-url",URL))
                || !role.matches("[a-z][a-z0-9_]{1,62}")
                || List.of("lanveriq","postgres").contains(role)
                || !role.equals(env.getProperty("spring.datasource.hikari.username",role))
                || !env.getProperty("spring.datasource.jndi-name","").isBlank()
                || !env.getProperty("spring.flyway.url","").isBlank()
                || !env.getProperty("spring.jpa.properties.hibernate.hbm2ddl.auto","").isBlank()
                || !env.getProperty("spring.jpa.properties.jakarta.persistence.schema-generation.database.action","").isBlank()) {
            throw denied();
        }
        for (String flag:List.of("lanveriq.bootstrap.enabled","lanveriq.local-enrollment.enabled",
                "lanveriq.enrollment.development-http-enabled","lanveriq.enrollment.console-http-enabled",
                "lanveriq.enrollment.pairing-http-enabled","lanveriq.console.auth.enabled",
                "lanveriq.agent.activation.http-enabled","lanveriq.agent.heartbeat.http-enabled",
                "lanveriq.agent.inventory.http-enabled","lanveriq.agent.credential-epoch.http-enabled",
                "lanveriq.agent.ingress.assertions-enabled","lanveriq.device-directory.enabled",
                "lanveriq.device-directory.http-enabled","lanveriq.monitoring.overview-http-enabled",
                "lanveriq.client-cert-registration.enabled","lanveriq.device-revocation.enabled",
                "lanveriq.redis.enabled","lanveriq.remote.enabled")) {
            if (env.getProperty(flag,Boolean.class,false)) throw denied();
        }
        issue(env);
    }

    /** Main-entry guard: no datasource is initialized for an unapproved close. */
    public static void requireApprovedOfflineStart(Environment env) {
        requireOfflineConfiguration(env);
        if (enabled(env) && DevelopmentEnrollmentApproval.currentClose(issue(env)).isEmpty()) {
            throw denied();
        }
    }

    private static UUID issue(Environment env) {
        try {
            String value=env.getProperty(ISSUE,"");
            UUID id=UUID.fromString(value);
            if (id.version()!=7 || id.variant()!=2 || !id.toString().equals(value)) throw denied();
            return id;
        } catch(IllegalArgumentException invalid) {
            throw denied();
        }
    }

    @Override
    public void run(ApplicationArguments args) {
        requireOfflineConfiguration(environment);
        if (!enabled(environment)) throw denied();
        UUID id=issue(environment);
        // Deny before prompting if independent root approval is absent.
        var approved=DevelopmentEnrollmentApproval.currentClose(id).orElseThrow(DevelopmentEnrollmentCloseRunner::denied);
        if (!confirmation.accepted() || DevelopmentEnrollmentApproval.currentClose(id).filter(approved::equals).isEmpty())
            throw denied();
        selection.closeApprovedDevelopment(approved,environment.getRequiredProperty("spring.datasource.username"));
        System.out.println("PASS: independently approved development enrollment closed; history retained");
    }

    private static IllegalStateException denied() {
        return new IllegalStateException("Offline development closure not authorized");
    }
}
