package com.lanveriq.server.security;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.List;
import java.util.UUID;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;
import org.junit.jupiter.api.AfterEach;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;
import tools.jackson.databind.json.JsonMapper;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.testcontainers.service.connection.ServiceConnection;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.access.AccessDeniedException;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.context.SecurityContextHolder;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.postgresql.PostgreSQLContainer;

/** Explicit V37 disposable database only; synthetic Servlet commands only, no real accounts or host migration. */
@Testcontainers
@AutoConfigureMockMvc
@SpringBootTest(webEnvironment=SpringBootTest.WebEnvironment.MOCK, properties={
        "lanveriq.bootstrap.enabled=false", "lanveriq.console.auth.enabled=true",
        "lanveriq.console.auth.origin=https://console.lanveriq.internal",
        "lanveriq.device-directory.enabled=true","lanveriq.device-directory.http-enabled=true",
        "lanveriq.admin-management.http-enabled=true","lanveriq.admin-management.member-admission-http-enabled=true",
        "lanveriq.admin-management.member-admission-enabled=true", "spring.flyway.target=37"
})
class PostgreSqlMemberAdmissionIT {
    @Container @ServiceConnection
    static PostgreSQLContainer postgres = new PostgreSQLContainer("postgres:18.7")
            .withDatabaseName("lanveriq_member_admission_synthetic")
            .withUsername("lanveriq_test").withPassword("synthetic-test-only");

    @Autowired AdminMemberAdmissionService admission;
    @Autowired JdbcTemplate db;
    @Autowired MockMvc mvc;
    @Autowired JsonMapper mapper;
    @Autowired PlatformTransactionManager transactions;

    record Fixture(UUID group, UUID requester, UUID approver, UUID target) {}

    @AfterEach void clearContext() { SecurityContextHolder.clearContext(); }

    private UUID user() {
        return db.queryForObject("""
                INSERT INTO users(normalized_login,password_hash)
                VALUES (?,'synthetic-not-a-login-hash') RETURNING id
                """, UUID.class, "synthetic."+UUID.randomUUID());
    }
    private Fixture fixture() {
        UUID group=db.queryForObject("INSERT INTO device_groups(name) VALUES (?) RETURNING id",
                UUID.class, "Synthetic-"+UUID.randomUUID());
        UUID requester=user(), approver=user(), target=user();
        for (UUID owner: List.of(requester,approver)) {
            assertEquals(1, db.update("""
                    INSERT INTO user_role_scopes(user_id,role_id,device_group_id)
                    SELECT ?,id,? FROM roles WHERE code='owner_security_admin'
                    """, owner,group));
        }
        return new Fixture(group,requester,approver,target);
    }
    private void as(UUID actor) {
        var principal=new AdminPrincipal(actor,"synthetic","synthetic-test-only",true,0);
        SecurityContextHolder.getContext().setAuthentication(
                UsernamePasswordAuthenticationToken.authenticated(principal,null,List.of()));
    }
    private AdminMemberAdmissionService.Binding request(Fixture f) {
        as(f.requester());
        return admission.request(f.group(),f.target(),"it_operator");
    }
    private AdminMemberAdmissionService.Binding approved(Fixture f) {
        var request=request(f);
        as(f.approver());
        admission.approve(request);
        return request;
    }
    private long roles(Fixture f) {
        return db.queryForObject("SELECT count(*) FROM user_role_scopes WHERE user_id=? AND device_group_id=?",
                Long.class,f.target(),f.group());
    }
    private String state(AdminMemberAdmissionService.Binding request) {
        return db.queryForObject("SELECT state FROM admin_member_admission WHERE id=?",String.class,request.id());
    }
    private long audits(AdminMemberAdmissionService.Binding request) {
        return db.queryForObject("SELECT count(*) FROM admin_access_log WHERE resource_id=? AND action LIKE 'admin.member.admission.%'",
                Long.class,request.id());
    }

    @Test void threePartiesCommitExactRoleOnceWithoutRevivingGrant() {
        var f=fixture();
        db.update("""
                INSERT INTO user_data_grants(user_id,device_group_id,classification,granted_by,revoked_at)
                VALUES (?,?,'internal_operational',?,clock_timestamp())
                """,f.target(),f.group(),f.requester());
        var request=approved(f);
        as(f.target());
        admission.accept(request,f.approver());
        assertEquals("consumed",state(request));
        assertEquals(1L,roles(f));
        assertEquals(3L,audits(request));
        assertEquals("it_operator",db.queryForObject("""
                SELECT r.code FROM user_role_scopes s JOIN roles r ON r.id=s.role_id
                WHERE s.user_id=? AND s.device_group_id=?
                """,String.class,f.target(),f.group()));
        assertEquals(0L,db.queryForObject("""
                SELECT count(*) FROM user_data_grants WHERE user_id=? AND device_group_id=? AND revoked_at IS NULL
                """,Long.class,f.target(),f.group()));
        assertThrows(AccessDeniedException.class,()->admission.accept(request,f.approver()));
        as(f.requester());
        assertThrows(AccessDeniedException.class,()->admission.request(f.group(),f.target(),"it_operator"));
        assertEquals(3L,audits(request));
    }

    @Test void wrongActorBindingWithdrawalAndRotatedOwnerFailClosed() {
        var f=fixture();
        var request=request(f);
        assertThrows(AccessDeniedException.class,()->admission.approve(request));
        assertThrows(AccessDeniedException.class,()->admission.request(f.group(),f.target(),"it_operator"));
        as(f.target());
        assertThrows(AccessDeniedException.class,()->admission.accept(request,f.approver()));
        as(user());
        assertThrows(AccessDeniedException.class,()->admission.approve(request));
        as(f.approver());
        var wrong=new AdminMemberAdmissionService.Binding(request.id(),f.group(),f.requester(),f.target(),"security_auditor");
        assertThrows(AccessDeniedException.class,()->admission.approve(wrong));
        admission.approve(request);
        db.update("UPDATE users SET session_version=1 WHERE id=?",f.requester());
        as(f.target());
        assertThrows(AccessDeniedException.class,()->admission.accept(request,f.approver()));
        admission.revoke(request);
        assertThrows(AccessDeniedException.class,()->admission.accept(request,f.approver()));
        assertEquals("revoked",state(request));
        assertEquals(0L,roles(f));
        assertEquals(3L,audits(request));
    }

    @Test void expiredAndActiveGrantRequestsCannotCommitMembership() {
        var f=fixture();
        // This specific expired fixture deliberately backdates the immutable
        // invitation by eleven minutes. Its synthetic target must already
        // exist at that time; the separate late-account test stays unchanged.
        assertEquals(1,db.update("UPDATE users SET created_at=clock_timestamp()-interval '12 minutes' WHERE id=?",f.target()));

        var expired=new AdminMemberAdmissionService.Binding(UUID.randomUUID(),f.group(),f.requester(),f.target(),"it_operator");
        db.update("""
                INSERT INTO admin_member_admission(id,device_group_id,requested_by,requester_epoch,target_id,role_code,requested_at,expires_at)
                VALUES (?,?,?,0,?,'it_operator',clock_timestamp()-interval '11 minutes',clock_timestamp()-interval '2 minutes')
                """,expired.id(),f.group(),f.requester(),f.target());
        as(f.approver());
        assertThrows(AccessDeniedException.class,()->admission.approve(expired));
        as(f.target());
        admission.revoke(expired);
        var request=approved(f);
        db.update("""
                INSERT INTO user_data_grants(user_id,device_group_id,classification,granted_by)
                VALUES (?,?,'internal_operational',?)
                """,f.target(),f.group(),f.requester());
        as(f.target());
        assertThrows(AccessDeniedException.class,()->admission.accept(request,f.approver()));
        assertEquals("approved",state(request));
        assertEquals(0L,roles(f));
        assertEquals(2L,audits(request));
    }

    @Test void suppressedAuditRollsBackConsumptionAndRole() {
        var f=fixture();
        var request=approved(f);
        db.execute("""
                CREATE FUNCTION synthetic_admission_audit_suppress() RETURNS trigger LANGUAGE plpgsql AS $$
                BEGIN
                    IF NEW.action='admin.member.admission.accept' THEN RETURN NULL; END IF;
                    RETURN NEW;
                END;
                $$
                """);
        try {
            db.execute("""
                    CREATE TRIGGER synthetic_admission_audit_suppress BEFORE INSERT ON admin_access_log
                    FOR EACH ROW EXECUTE FUNCTION synthetic_admission_audit_suppress()
                    """);
            as(f.target());
            assertThrows(AccessDeniedException.class,()->admission.accept(request,f.approver()));
            assertEquals("approved",state(request));
            assertEquals(0L,roles(f));
            assertEquals(2L,audits(request));
        } finally {
            db.execute("DROP TRIGGER IF EXISTS synthetic_admission_audit_suppress ON admin_access_log");
            db.execute("DROP FUNCTION IF EXISTS synthetic_admission_audit_suppress()");
        }
        admission.accept(request,f.approver());
        assertEquals(1L,roles(f));
        assertEquals(3L,audits(request));
    }

    @Test void concurrentAcceptanceHasOneCommittedWinner() throws Exception {
        var f=fixture();
        var request=approved(f);
        var ready=new CountDownLatch(2);
        var start=new CountDownLatch(1);
        try (var pool=Executors.newFixedThreadPool(2)) {
            java.util.concurrent.Callable<Boolean> attempt=()->{
                as(f.target());
                try {
                    ready.countDown();
                    assertTrue(start.await(5,TimeUnit.SECONDS));
                    admission.accept(request,f.approver());
                    return true;
                } catch (AccessDeniedException denied) { return false; }
                finally { SecurityContextHolder.clearContext(); }
            };
            var first=pool.submit(attempt);
            var second=pool.submit(attempt);
            assertTrue(ready.await(5,TimeUnit.SECONDS));
            start.countDown();
            assertTrue(first.get(10,TimeUnit.SECONDS) ^ second.get(10,TimeUnit.SECONDS));
        }
        assertEquals("consumed",state(request));
        assertEquals(1L,roles(f));
        assertEquals(3L,audits(request));
    }

    @Test void concurrentWithdrawalAndAcceptanceSerializeOneTerminalDecision() throws Exception {
        var f=fixture();
        var request=approved(f);
        var ready=new CountDownLatch(2);
        var start=new CountDownLatch(1);
        try (var pool=Executors.newFixedThreadPool(2)) {
            java.util.concurrent.Callable<Boolean> accept=()->{
                as(f.target());
                try {
                    ready.countDown();
                    assertTrue(start.await(5,TimeUnit.SECONDS));
                    admission.accept(request,f.approver());
                    return true;
                } catch (AccessDeniedException denied) { return false; }
                finally { SecurityContextHolder.clearContext(); }
            };
            java.util.concurrent.Callable<Boolean> withdraw=()->{
                as(f.requester());
                try {
                    ready.countDown();
                    assertTrue(start.await(5,TimeUnit.SECONDS));
                    admission.revoke(request);
                    return true;
                } catch (AccessDeniedException denied) { return false; }
                finally { SecurityContextHolder.clearContext(); }
            };
            var a=pool.submit(accept);
            var r=pool.submit(withdraw);
            assertTrue(ready.await(5,TimeUnit.SECONDS));
            start.countDown();
            boolean accepted=a.get(10,TimeUnit.SECONDS);
            boolean revoked=r.get(10,TimeUnit.SECONDS);
            assertTrue(accepted ^ revoked);
            assertEquals(accepted?"consumed":"revoked",state(request));
            assertEquals(accepted?1L:0L,roles(f));
        }
        assertEquals(3L,audits(request));
    }

    @Test void unrelatedActorAndMisboundInvitationCannotAlterHistory() {
        var f=fixture();
        var request=approved(f);
        as(user());
        assertThrows(AccessDeniedException.class,()->admission.revoke(request));
        as(f.target());
        var wrong=new AdminMemberAdmissionService.Binding(request.id(),f.group(),f.requester(),f.target(),"security_auditor");
        assertThrows(AccessDeniedException.class,()->admission.accept(wrong,f.approver()));
        assertThrows(org.springframework.dao.DataAccessException.class,()->db.update(
                "UPDATE admin_member_admission SET role_code='security_auditor' WHERE id=?",request.id()));
        assertEquals("approved",state(request));
        assertEquals(0L,roles(f));
        assertEquals(2L,audits(request));
    }

    @Test void duplicateRequestDoesNotWaitForLockedInvitation() throws Exception {
        var f=fixture();
        var b=approved(f);
        var locked=new CountDownLatch(1);
        var release=new CountDownLatch(1);
        try (var pool=Executors.newFixedThreadPool(2)) {
            var holder=pool.submit(()->new TransactionTemplate(transactions).executeWithoutResult(tx->{
                db.queryForObject("SELECT id FROM admin_member_admission WHERE id=? FOR UPDATE",UUID.class,b.id());
                locked.countDown();
                try { assertTrue(release.await(15,TimeUnit.SECONDS)); }
                catch (InterruptedException error) { Thread.currentThread().interrupt(); throw new AssertionError(error); }
            }));
            try {
                assertTrue(locked.await(5,TimeUnit.SECONDS));
                var attempt=pool.submit(()->{
                    as(f.requester());
                    try { assertThrows(AccessDeniedException.class,()->admission.request(f.group(),f.target(),"it_operator")); }
                    finally { SecurityContextHolder.clearContext(); }
                });
                attempt.get(3,TimeUnit.SECONDS);
            } finally { release.countDown(); }
            holder.get(10,TimeUnit.SECONDS);
        }
        assertEquals("approved",state(b));
        assertEquals(0L,roles(f));
        assertEquals(2L,audits(b));
    }

    private MockHttpServletRequestBuilder command(String action,Object body,UUID actor) {
        return post("/api/v1/admin/member-admissions/"+action)
                .secure(true).header("Host","console.lanveriq.internal")
                .header("Origin","https://console.lanveriq.internal")
                .header("Sec-Fetch-Site","same-origin")
                .header("X-Lanveriq-Confirm-Member-Admission",action)
                .contentType("application/json").content(mapper.writeValueAsBytes(body))
                .with(authentication(UsernamePasswordAuthenticationToken.authenticated(
                        new AdminPrincipal(actor,"synthetic","synthetic-test-only",true,0),null,List.of())));
    }

    @Test void actualServletChainRequiresCsrfOriginAndThreeExactParticipants() throws Exception {
        var f=fixture();
        var body=new AdminMemberAdmissionRestController.Request(f.group(),f.target(),"it_operator");
        mvc.perform(command("request",body,f.requester())).andExpect(status().isForbidden());
        mvc.perform(command("request",body,f.requester()).with(csrf().asHeader())
                .header("Origin","https://untrusted.example.test")).andExpect(status().isForbidden());
        mvc.perform(command("request",body,f.requester()).with(csrf().asHeader())
                .header("X-Lanveriq-Confirm-Member-Admission","request")).andExpect(status().isBadRequest());
        assertEquals(0L,db.queryForObject("SELECT count(*) FROM admin_member_admission WHERE device_group_id=?",Long.class,f.group()));
        var reply=mvc.perform(command("request",body,f.requester()).with(csrf().asHeader()))
                .andExpect(status().isOk()).andReturn().getResponse().getContentAsByteArray();
        var binding=mapper.readValue(reply,AdminMemberAdmissionService.Binding.class);
        assertEquals(f.target(),binding.target());
        assertEquals(f.requester(),binding.requester());
        mvc.perform(command("approve",binding,f.requester()).with(csrf().asHeader())).andExpect(status().isForbidden());
        mvc.perform(command("approve",binding,f.approver()).with(csrf().asHeader())).andExpect(status().isNoContent());
        var accept=new AdminMemberAdmissionRestController.Acceptance(binding,f.approver());
        mvc.perform(command("accept",accept,f.approver()).with(csrf().asHeader())).andExpect(status().isForbidden());
        mvc.perform(command("accept",accept,f.target()).with(csrf().asHeader())).andExpect(status().isNoContent());
        mvc.perform(command("accept",accept,f.target()).with(csrf().asHeader())).andExpect(status().isForbidden());
        assertEquals("consumed",state(binding));
        assertEquals(1L,roles(f));
        assertEquals(3L,audits(binding));
    }

    @Test void exactReceiptHandoffRequiresParticipantAndCurrentOwnerAndAuditsRead() throws Exception {
        var f=fixture();
        var binding=request(f);
        var receipt=new AdminMemberAdmissionRestController.Receipt(binding.id());
        UUID unrelated=user();
        mvc.perform(command("inspect",receipt,unrelated).with(csrf().asHeader())).andExpect(status().isForbidden());
        mvc.perform(command("inspect",new AdminMemberAdmissionRestController.Receipt(UUID.randomUUID()),f.target())
                .with(csrf().asHeader())).andExpect(status().isForbidden());
        var pending=mvc.perform(command("inspect",receipt,f.approver()).with(csrf().asHeader()))
                .andExpect(status().isOk()).andReturn().getResponse().getContentAsByteArray();
        var projection=mapper.readTree(pending);
        assertEquals(3,projection.size());
        assertTrue(projection.has("approver") && projection.get("approver").isNull());
        var view=mapper.readValue(pending,AdminMemberAdmissionService.ReceiptView.class);
        assertEquals(binding,view.binding());
        assertEquals("pending",view.state());
        assertEquals(null,view.approver());
        as(f.approver());
        admission.approve(binding);
        var approved=mvc.perform(command("inspect",receipt,f.target()).with(csrf().asHeader()))
                .andExpect(status().isOk()).andReturn().getResponse().getContentAsByteArray();
        view=mapper.readValue(approved,AdminMemberAdmissionService.ReceiptView.class);
        assertEquals(binding,view.binding());
        assertEquals(f.approver(),view.approver());
        assertEquals("approved",view.state());
        assertEquals(4L,audits(binding));
        assertEquals(0L,roles(f));
        db.update("DELETE FROM user_role_scopes WHERE user_id=? AND device_group_id=?",f.requester(),f.group());
        mvc.perform(command("inspect",receipt,f.requester()).with(csrf().asHeader())).andExpect(status().isForbidden());
        assertEquals(4L,audits(binding));
    }

    @Test void admissionRateBudgetRejectsExcessRequestsWithoutBusinessWrites() throws Exception {
        var f=fixture();
        var absent=new AdminMemberAdmissionRestController.Receipt(UUID.randomUUID());
        for (int i=0;i<12;i++)
            mvc.perform(command("inspect",absent,f.target()).with(csrf().asHeader())).andExpect(status().isForbidden());
        mvc.perform(command("inspect",absent,f.target()).with(csrf().asHeader()))
                .andExpect(status().isTooManyRequests())
                .andExpect(org.springframework.test.web.servlet.result.MockMvcResultMatchers.header().string("Retry-After","60"));
        assertEquals(0L,db.queryForObject("SELECT count(*) FROM admin_member_admission WHERE device_group_id=?",Long.class,f.group()));
        assertEquals(0L,roles(f));
    }

    @Test void selfIdentityIsCurrentAuthenticatedAccountOnly() throws Exception {
        var f=fixture();
        var self=post("/api/v1/admin/member-admissions/self").secure(true)
                .header("Host","console.lanveriq.internal")
                .header("Origin","https://console.lanveriq.internal")
                .header("Sec-Fetch-Site","same-origin")
                .header("X-Lanveriq-Confirm-Member-Admission","self")
                .with(authentication(UsernamePasswordAuthenticationToken.authenticated(
                        new AdminPrincipal(f.target(),"synthetic","synthetic-test-only",true,0),null,List.of())));
        mvc.perform(self).andExpect(status().isForbidden());
        var result=mvc.perform(self.with(csrf().asHeader())).andExpect(status().isOk())
                .andReturn().getResponse().getContentAsByteArray();
        var value=mapper.readTree(result);
        assertEquals(1,value.size());
        assertEquals(f.target().toString(),value.get("id").asText());
        mvc.perform(command("self",new AdminMemberAdmissionRestController.Receipt(f.requester()),f.target())
                .with(csrf().asHeader())).andExpect(status().isBadRequest());
        assertEquals(0L,roles(f));
    }

    @Test void accountCreatedAfterOpaqueRequestCannotReadConsumeOrWithdrawIt() {
        var f=fixture();
        UUID late=UUID.randomUUID();
        as(f.requester());
        var binding=admission.request(f.group(),late,"it_operator");
        as(f.approver());
        admission.approve(binding);
        assertEquals(1,db.update("""
                INSERT INTO users(id,normalized_login,password_hash,created_at)
                VALUES (?,?,'synthetic-not-a-login-hash',clock_timestamp())
                """,late,"synthetic."+UUID.randomUUID()));
        as(late);
        assertThrows(AccessDeniedException.class,()->admission.inspect(binding.id()));
        assertThrows(AccessDeniedException.class,()->admission.accept(binding,f.approver()));
        assertThrows(AccessDeniedException.class,()->admission.revoke(binding));
        assertEquals("approved",state(binding));
        assertEquals(0L,db.queryForObject("SELECT count(*) FROM user_role_scopes WHERE user_id=?",Long.class,late));
        assertEquals(2L,audits(binding));
        as(f.requester());
        admission.revoke(binding);
        assertEquals("revoked",state(binding));
    }

    @Test void httpBusinessDenialAuditsOnlyCurrentActorAndConstantAction() throws Exception {
        var f=fixture();
        var binding=approved(f);
        UUID unrelated=user();
        var known=new AdminMemberAdmissionRestController.Receipt(binding.id());
        var unknown=new AdminMemberAdmissionRestController.Receipt(UUID.randomUUID());
        for(var receipt:List.of(known,unknown)) {
            var response=mvc.perform(command("inspect",receipt,unrelated).with(csrf().asHeader()))
                    .andExpect(status().isForbidden()).andReturn().getResponse();
            assertEquals(0,response.getContentAsByteArray().length);
        }
        assertEquals(2L,db.queryForObject("""
                SELECT count(*) FROM admin_access_log
                WHERE principal_id=? AND action='admin.member.admission.denied.inspect'
                    AND outcome='denied' AND device_group_id IS NULL AND resource_id IS NULL
                """,Long.class,unrelated));
        assertEquals(2L,db.queryForObject("SELECT count(*) FROM admin_access_log WHERE principal_id=?",Long.class,unrelated));
        assertEquals(2L,audits(binding));
        assertEquals("approved",state(binding));
        assertEquals(0L,roles(f));
    }
}
