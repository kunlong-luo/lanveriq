package com.lanveriq.server.enrollment;

import jakarta.servlet.http.HttpServletRequest;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.security.cert.X509Certificate;
import java.time.Instant;
import java.util.HexFormat;
import java.util.List;
import java.util.Optional;
import org.springframework.core.env.Environment;
import org.springframework.security.access.AccessDeniedException;

/**
 * Select existing HTTP adapters without trusting a browser or Agent to choose
 * the write authority. Default OFF preserves the hosted synthetic contract.
 * A separate root-owned transport observation pins the actual upstream peer
 * and registrar trust anchor. It is NOT an action approval or a proof of
 * Caddy frontend trust custody. No configuration is installed here.
 */
public final class DevelopmentEnrollmentHttpMode {
    private static final Path TRANSPORT=Path.of("/etc/lanveriq-server/enrollment-development-transport.properties");
    // Public metadata only: never read the private Web launch/proof record.
    private static final Path EDGE=Path.of("/etc/lanveriq-web/enrollment-development-edge.properties");
    private static final String FLAG="lanveriq.enrollment.development-http-enabled";
    public static final String HEADER="X-Lanveriq-Enrollment-Mode";
    private DevelopmentEnrollmentHttpMode() {}

    public enum Route { CONSOLE, PAIR, ACTIVATE }

    record Transport(long uid,String consoleOrigin,String consolePin,String enrollmentHost,
            String enrollmentPin,String agentHost,String agentPin,String issuerPin,String runtimeRole,String edgeDigest,long start,long end) {}

    public static boolean enabled(Environment env) {
        return env.getProperty(FLAG,Boolean.class,false);
    }

    static Optional<Transport> parse(byte[] bytes,long uid,long now) {
        if (!DevelopmentEnrollmentApproval.canonicalAscii(bytes) || uid<=0 || uid>=0xffffffffL) return Optional.empty();
        try {
            String[] l=new String(bytes,StandardCharsets.US_ASCII).split("\\n",-1);
            if(l.length!=15 || !l[14].isEmpty() || !l[0].equals("schema_version=2")
                    || !l[1].equals("purpose=development-transport")) return Optional.empty();
            var t=new Transport(number(l[2],"server_uid"),field(l[3],"console_origin"),field(l[4],"console_proxy_sha256"),
                    field(l[5],"enrollment_host"),field(l[6],"enrollment_proxy_sha256"),field(l[7],"agent_host"),
                    field(l[8],"agent_proxy_sha256"),field(l[9],"issuer_sha256"),field(l[10],"runtime_role"),
                    field(l[11],"web_edge_sha256"),number(l[12],"not_before_unix"),number(l[13],"expires_unix"));
            if(t.uid()!=uid || !t.consoleOrigin().matches("https://console\\.[a-z0-9][a-z0-9.-]{1,240}[a-z0-9]")
                    || !t.enrollmentHost().matches("enroll\\.[a-z0-9][a-z0-9.-]{1,240}[a-z0-9]")
                    || !t.agentHost().matches("agent\\.[a-z0-9][a-z0-9.-]{1,240}[a-z0-9]")
                    || List.of(t.consoleOrigin(),t.enrollmentHost(),t.agentHost()).stream().anyMatch(x->x.contains(".."))
                    || List.of(t.consolePin(),t.enrollmentPin(),t.agentPin(),t.issuerPin()).stream().anyMatch(x->!digest(x))
                    || new java.util.HashSet<>(List.of(t.consolePin(),t.enrollmentPin(),t.agentPin(),t.issuerPin())).size()!=4
                    || !digest(t.edgeDigest()) || !t.runtimeRole().matches("[a-z][a-z0-9_]{1,62}") || List.of("lanveriq","postgres").contains(t.runtimeRole())
                    || t.start()>now || t.end()<=now || t.end()<=t.start() || t.end()-t.start()>900) return Optional.empty();
            return Optional.of(t);
        } catch(RuntimeException invalid) {return Optional.empty();}
    }

    private static String field(String line,String key) {return DevelopmentEnrollmentApproval.value(line,key);}
    private static long number(String line,String key) {return DevelopmentEnrollmentApproval.decimal(field(line,key));}
    private static boolean digest(String value) {
        return value.matches("[0-9a-f]{64}") && !value.equals("0".repeat(64))
                && !value.equals("e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855");
    }

    // Bind the same independently protected, public session edge observed
    // by the Web launcher. Do not grant Server access to Web's private proof.
    static boolean matchesEdge(Transport t,byte[] bytes,long now) {
        if (!DevelopmentEnrollmentApproval.canonicalAscii(bytes)) return false;
        try {
            String[] l=new String(bytes,StandardCharsets.US_ASCII).split("\\n",-1);
            if(l.length!=12 || !l[11].isEmpty() || !l[0].equals("schema_version=2")
                    || !l[1].equals("purpose=development-web-edge")) return false;
            long operator=number(l[2],"operator_uid"), web=number(l[3],"web_uid"),
                    group=number(l[4],"web_gid"), start=number(l[9],"not_before_unix"),
                    end=number(l[10],"expires_unix");
            if(operator<=0 || operator>=0xffffffffL || web<=0 || web>=0xffffffffL
                    || group<=0 || group>=0xffffffffL || operator==web
                    || t.uid()==operator || t.uid()==web
                    || !digest(field(l[5],"container_id")) || !digest(field(l[6],"baseline_sha256"))
                    || !digest(field(l[7],"console_ca_sha256")) || !digest(field(l[8],"materials_sha256"))
                    || start>now || end<=now || end<=start || end-start>900
                    || t.start()<start || t.end()>end || t.start()>now || t.end()<=now) return false;
            return MessageDigest.isEqual(HexFormat.of().parseHex(t.edgeDigest()),
                    MessageDigest.getInstance("SHA-256").digest(bytes));
        } catch(java.security.GeneralSecurityException | RuntimeException invalid) {return false;}
    }

    private static Optional<Transport> current() {
        return DevelopmentEnrollmentApproval.serverUid().flatMap(uid ->
                DevelopmentEnrollmentApproval.readProtected(TRANSPORT).flatMap(bytes -> {
                    var t=parse(bytes,uid,Instant.now().getEpochSecond());
                    if(t.isEmpty()) return Optional.empty();
                    return DevelopmentEnrollmentApproval.readProtected(EDGE).filter(edge ->
                            matchesEdge(t.get(),edge,Instant.now().getEpochSecond()))
                            .flatMap(edge -> DevelopmentEnrollmentApproval.readProtected(TRANSPORT)
                                    .filter(again -> MessageDigest.isEqual(bytes,again))
                                    // Both protected records are live authority observations.
                                    // An edge withdrawn/replaced while transport was being
                                    // reobserved must not admit the runtime role.
                                    .flatMap(again -> DevelopmentEnrollmentApproval.readProtected(EDGE))
                                    .filter(again -> MessageDigest.isEqual(edge,again))
                                    .filter(again -> matchesEdge(t.get(),again,Instant.now().getEpochSecond()))
                                    .map(again -> t.get()));
                }));
    }

    /** Reobserve the independently pinned role inside the actual JPA transaction. */
    static String approvedRuntimeRole() {
        return current().map(Transport::runtimeRole).orElseThrow(DevelopmentEnrollmentHttpMode::denied);
    }

    /** Fail closed before a dedicated controller calls any business method. */
    public static String require(Environment env,HttpServletRequest request,Route route) {
        var t=current().orElseThrow(DevelopmentEnrollmentHttpMode::denied);
        if (!enabled(env) || !env.getProperty("server.ssl.enabled",Boolean.class,false)
                || !"need".equalsIgnoreCase(env.getProperty("server.ssl.client-auth"))
                || env.getProperty("server.ssl.key-store","").isBlank()
                || env.getProperty("server.ssl.trust-store","").isBlank()
                || !"TLSv1.3".equals(env.getProperty("server.ssl.enabled-protocols"))
                || !"127.0.0.1".equals(env.getProperty("server.address"))
                || !Integer.valueOf(8443).equals(env.getProperty("server.port",Integer.class))
                || env.containsProperty("server.forward-headers-strategy")
                || !"none".equalsIgnoreCase(env.getProperty("server.request.header.forwarded.strategy",""))
                || !t.consoleOrigin().equals(env.getProperty("lanveriq.console.auth.origin"))
                || !t.enrollmentHost().equals(env.getProperty("lanveriq.enrollment.expected-host"))
                || !t.enrollmentPin().equals(env.getProperty("lanveriq.enrollment.trusted-proxy-cert-sha256"))
                || !t.agentHost().equals(env.getProperty("lanveriq.agent.ingress.expected-host"))
                || !t.agentPin().equals(env.getProperty("lanveriq.agent.ingress.trusted-proxy-cert-sha256"))
                || !Boolean.FALSE.equals(env.getProperty("spring.flyway.enabled",Boolean.class))
                || !"validate".equals(env.getProperty("spring.jpa.hibernate.ddl-auto"))
                || !"never".equals(env.getProperty("spring.sql.init.mode"))
                || !"jdbc:postgresql://127.0.0.1:5432/lanveriq".equals(env.getProperty("spring.datasource.url"))
                || !t.runtimeRole().equals(env.getProperty("spring.datasource.username"))
                || !t.runtimeRole().equals(env.getProperty("spring.datasource.hikari.username",t.runtimeRole()))
                || !"jdbc:postgresql://127.0.0.1:5432/lanveriq".equals(env.getProperty("spring.datasource.hikari.jdbc-url",
                       "jdbc:postgresql://127.0.0.1:5432/lanveriq"))
                || !env.getProperty("spring.datasource.jndi-name","").isBlank()) throw denied();
        for(String flag:List.of("lanveriq.bootstrap.enabled","lanveriq.local-enrollment.enabled",
                "lanveriq.agent.heartbeat.http-enabled","lanveriq.agent.inventory.http-enabled",
                "lanveriq.agent.credential-epoch.http-enabled","lanveriq.device-revocation.enabled","lanveriq.remote.enabled")) {
            if(env.getProperty(flag,Boolean.class,false)) throw denied();
        }
        String pin=switch(route){case CONSOLE->t.consolePin();case PAIR->t.enrollmentPin();case ACTIVATE->t.agentPin();};
        if (!trustedPeer(request,pin) || current().filter(t::equals).isEmpty()) throw denied();
        return t.issuerPin();
    }

    /** The request header can only veto a stale console mode, never select it. */
    public static void requireConsoleMode(Environment env,HttpServletRequest request) {
        var headers=java.util.Collections.list(request.getHeaders(HEADER));
        boolean development=enabled(env);
        if (development ? headers.size()!=1 || !"development".equals(headers.getFirst())
                : !headers.isEmpty()) throw denied();
    }

    static boolean trustedPeer(HttpServletRequest request,String pin) {
        if(request==null || !request.isSecure() || !"https".equals(request.getScheme())
                || !"127.0.0.1".equals(request.getRemoteAddr()) || request.getQueryString()!=null) return false;
        Object proof=request.getAttribute("jakarta.servlet.request.X509Certificate");
        if(!(proof instanceof X509Certificate[] chain) || chain.length<1 || chain.length>3 || chain[0]==null) return false;
        try {
            chain[0].checkValidity();
            return MessageDigest.isEqual(HexFormat.of().parseHex(pin),
                    MessageDigest.getInstance("SHA-256").digest(chain[0].getEncoded()));
        } catch(java.security.GeneralSecurityException | IllegalArgumentException invalid) {return false;}
    }

    private static AccessDeniedException denied() {
        return new AccessDeniedException("Development enrollment transport not authorized");
    }
}
