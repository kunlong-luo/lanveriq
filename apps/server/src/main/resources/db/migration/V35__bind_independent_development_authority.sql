-- PF-01 trusted receipt authority, additive to V34. Source only until
-- separately approved deployment. No LOGIN, GRANT, role or business-data changes.
-- Ordinary roles/scopes retain V31-V34 compatibility; the independent runtime
-- is not ready until a trusted administrator provisions the exact scope,
-- restricted roles, RLS/ACL and independent NOLOGIN function owner.
-- This migration is intentionally restricted to the canonical application
-- schema; never modify public tables from a custom-schema Flyway rehearsal.
DO $pf01_schema$
BEGIN
    IF current_schema() IS DISTINCT FROM 'public' THEN
        RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='trusted authority requires canonical public schema';
    END IF;
END;
$pf01_schema$;
CREATE SCHEMA pf01_authority;
REVOKE ALL ON SCHEMA pf01_authority FROM PUBLIC;

CREATE TABLE pf01_authority.scope (
    runtime_role oid PRIMARY KEY,
    approver_role oid NOT NULL UNIQUE,
    admin_id uuid NOT NULL UNIQUE REFERENCES public.users(id),
    group_id uuid NOT NULL UNIQUE REFERENCES public.device_groups(id),
    CHECK (runtime_role<>approver_role)
);
CREATE TABLE pf01_authority.approval (
    approval_id uuid PRIMARY KEY CHECK (uuid_extract_version(approval_id) IS NOT DISTINCT FROM 7),
    runtime_role oid NOT NULL REFERENCES pf01_authority.scope(runtime_role),
    action text NOT NULL CHECK (action IN ('issue','pair','review','register','activate','close')),
    binding jsonb NOT NULL CHECK (jsonb_typeof(binding)='object'),
    action_not_before timestamptz NOT NULL,
    action_expires timestamptz NOT NULL,
    CHECK (action_expires>action_not_before AND action_expires-action_not_before<=interval '120 seconds')
);
CREATE TABLE pf01_authority.revocation (
    approval_id uuid PRIMARY KEY REFERENCES pf01_authority.approval(approval_id)
);
CREATE TABLE pf01_authority.terminal (
    approval_id uuid PRIMARY KEY REFERENCES pf01_authority.approval(approval_id),
    decision text NOT NULL CHECK (decision IN ('consume','revoke')),
    transaction_id xid8 NOT NULL DEFAULT pg_current_xact_id(),
    resource_id uuid,
    CHECK ((decision='consume')=(resource_id IS NOT NULL))
);
REVOKE ALL ON ALL TABLES IN SCHEMA pf01_authority FROM PUBLIC;

CREATE FUNCTION pf01_authority.reject_mutation() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
    RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='independent approval history is immutable';
END;
$$;
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['scope','approval','revocation','terminal'] LOOP
        EXECUTE format('CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON pf01_authority.%I FOR EACH ROW EXECUTE FUNCTION pf01_authority.reject_mutation()',t);
        EXECUTE format('CREATE TRIGGER no_truncate BEFORE TRUNCATE ON pf01_authority.%I FOR EACH STATEMENT EXECUTE FUNCTION pf01_authority.reject_mutation()',t);
    END LOOP;
END;
$$;

-- The role OID is from the actual authenticated session, not a GUC, header
-- or caller-provided value. Role provisioning remains a separate approval.
CREATE FUNCTION pf01_authority.safe_role(p_role oid,p_login boolean) RETURNS boolean
LANGUAGE sql STABLE SET search_path=pg_catalog AS $$
    SELECT EXISTS(SELECT 1 FROM pg_roles r WHERE r.oid=p_role
      AND r.rolcanlogin=p_login AND NOT r.rolsuper AND NOT r.rolinherit
      AND NOT r.rolcreaterole AND NOT r.rolcreatedb AND NOT r.rolreplication
      AND NOT r.rolbypassrls
      AND NOT EXISTS(SELECT 1 FROM pg_auth_members m WHERE m.member=r.oid OR m.roleid=r.oid))
$$;

-- This is a necessary activation gate, not an assertion that deployment RLS
-- policies are correct. No default EXECUTE grant is made.
CREATE FUNCTION pf01_authority.ready() RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog AS $$
    SELECT EXISTS (
      SELECT 1 FROM pf01_authority.scope s
      WHERE s.runtime_role=to_regrole(quote_ident(session_user))::oid
        AND pf01_authority.safe_role(s.runtime_role,true)
        AND pf01_authority.safe_role(s.approver_role,true)
        AND pf01_authority.safe_role(to_regrole(quote_ident(current_user))::oid,false)
        AND current_setting('row_security')='on'
        AND NOT has_database_privilege(s.runtime_role,current_database(),'CREATE')
        AND NOT has_schema_privilege(s.runtime_role,'public','CREATE')
        AND (SELECT count(*)=16 AND bool_and(c.relrowsecurity AND c.relowner<>s.runtime_role
                 AND EXISTS (SELECT 1 FROM pg_policy p WHERE p.polrelid=c.oid
                   AND p.polname='pf01_runtime_'||s.runtime_role::text||
                       CASE WHEN c.relname='admin_auth_log' THEN '_insert'
                            WHEN c.relname IN ('users','roles','device_groups','user_role_scopes','user_data_grants')
                            THEN '_scope' ELSE '_read' END
                   AND p.polroles=ARRAY[s.runtime_role]))
             FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
             WHERE n.nspname='public' AND c.relkind IN ('r','p') AND c.relname IN (
               'users','roles','device_groups','user_role_scopes','user_data_grants',
               'enrollment_tokens','devices','device_enrollment_csrs','device_credentials','admin_auth_log',
               'development_enrollment_approval_claims','development_enrollment_issue_receipts',
               'development_enrollment_pair_receipts','development_enrollment_lifecycle_receipts',
               'development_enrollment_close_receipts','admin_access_log'))
        AND NOT has_schema_privilege(session_user,'pf01_authority','CREATE')
        AND NOT has_database_privilege(s.approver_role,current_database(),'CREATE')
        AND NOT has_database_privilege(current_user,current_database(),'CREATE')
        AND NOT EXISTS (SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
          WHERE n.nspname='pf01_authority' AND c.relkind='r'
          AND (c.relowner=s.runtime_role OR has_table_privilege(session_user,c.oid,'INSERT,UPDATE,DELETE,TRUNCATE,TRIGGER')
            OR has_any_column_privilege(session_user,c.oid,'INSERT,UPDATE')))
        AND NOT EXISTS (
          SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
          WHERE n.nspname IN ('pf01_authority','public') AND c.relkind IN ('r','p')
            AND (c.relowner IN (s.approver_role,to_regrole(quote_ident(current_user))::oid)
              OR has_table_privilege(s.approver_role,c.oid,'UPDATE,DELETE,TRUNCATE,TRIGGER')
              OR has_any_column_privilege(s.approver_role,c.oid,'UPDATE')
              OR has_table_privilege(current_user,c.oid,'UPDATE,DELETE,TRUNCATE,TRIGGER')
              OR has_any_column_privilege(current_user,c.oid,'UPDATE')
              OR has_any_column_privilege(s.approver_role,c.oid,'INSERT')
              OR ((n.nspname,c.relname) NOT IN (('pf01_authority','approval'),
                    ('pf01_authority','revocation'),('pf01_authority','terminal'))
                AND has_any_column_privilege(current_user,c.oid,'INSERT'))))
        AND NOT EXISTS (SELECT 1 FROM pg_namespace n
          WHERE n.nspname IN ('public','pf01_authority')
          AND (n.nspowner IN (s.runtime_role,s.approver_role,to_regrole(quote_ident(current_user))::oid)
            OR has_schema_privilege(s.approver_role,n.oid,'CREATE')
            OR has_schema_privilege(current_user,n.oid,'CREATE')))
        AND (SELECT count(*)=8 AND bool_and(t.tgenabled IN ('O','A'))
          FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid
          JOIN pg_namespace n ON n.oid=c.relnamespace
          JOIN pg_proc p ON p.oid=t.tgfoid
          JOIN pg_namespace f ON f.oid=p.pronamespace
          WHERE n.nspname='public' AND f.nspname='pf01_authority'
            AND t.tgname IN ('zz_pf01_authority_consume','pf01_authority_claim',
              'pf01_authority_audit','pf01_authority_token','pf01_authority_device'))
        AND NOT EXISTS (SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
          WHERE n.nspname='pf01_authority' AND p.prosecdef
          AND p.proowner<>to_regrole(quote_ident(current_user))::oid)
        AND (SELECT count(*)=2 AND bool_and(
                 has_function_privilege(s.approver_role,p.oid,'EXECUTE')
                 AND NOT has_function_privilege(s.runtime_role,p.oid,'EXECUTE'))
             FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
             WHERE n.nspname='pf01_authority'
               AND p.proname IN ('publish_approval','revoke_approval'))
    )
$$;

CREATE FUNCTION pf01_authority.publish() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE s pf01_authority.scope%ROWTYPE;
BEGIN
    SELECT * INTO s FROM pf01_authority.scope WHERE runtime_role=NEW.runtime_role;
    IF s.runtime_role IS NULL OR s.approver_role<>to_regrole(quote_ident(session_user))::oid
       OR NOT pf01_authority.safe_role(s.approver_role,true)
       OR NOT pf01_authority.safe_role(s.runtime_role,true)
       OR NOT pf01_authority.safe_role(to_regrole(quote_ident(current_user))::oid,false)
       OR NEW.binding->>'admin_id' IS DISTINCT FROM s.admin_id::text
       OR NEW.binding->>'group_id' IS DISTINCT FROM s.group_id::text
       OR NEW.action_expires<=clock_timestamp() THEN
        RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='independent approval publication denied';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER publish BEFORE INSERT ON pf01_authority.approval
FOR EACH ROW EXECUTE FUNCTION pf01_authority.publish();

CREATE FUNCTION pf01_authority.revoke() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
BEGIN
    IF NOT pf01_authority.safe_role(to_regrole(quote_ident(current_user))::oid,false)
       OR NOT EXISTS (
          SELECT 1 FROM pf01_authority.approval a JOIN pf01_authority.scope s USING(runtime_role)
          WHERE a.approval_id=NEW.approval_id AND s.approver_role=to_regrole(quote_ident(session_user))::oid
            AND pf01_authority.safe_role(s.approver_role,true)) THEN
        RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='independent revocation denied';
    END IF;
    INSERT INTO pf01_authority.terminal(approval_id,decision) VALUES(NEW.approval_id,'revoke');
    RETURN NEW;
END;
$$;
CREATE TRIGGER revoke BEFORE INSERT ON pf01_authority.revocation
FOR EACH ROW EXECUTE FUNCTION pf01_authority.revoke();

-- Reuse the V31-V34 guards, generated IDs, claims and atomic business/audit
-- triggers. This last BEFORE guard observes their normalized receipt, binds
-- the independent approval and contends for the same unique terminal key.
CREATE FUNCTION pf01_authority.consume() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE
    i public.development_enrollment_issue_receipts%ROWTYPE;
    s pf01_authority.scope%ROWTYPE;
    code text;
    resource uuid;
    expected_binding jsonb;
    detail jsonb;
BEGIN
    CASE TG_TABLE_NAME
      WHEN 'development_enrollment_issue_receipts' THEN
        i:=NEW; code:='issue'; resource:=NEW.token_id;
        SELECT jsonb_build_object('token_verifier',encode(t.token_sha256,'hex'))
          INTO detail FROM public.enrollment_tokens t WHERE t.id=NEW.token_id;
      WHEN 'development_enrollment_pair_receipts' THEN
        SELECT * INTO i FROM public.development_enrollment_issue_receipts WHERE approval_id=NEW.issue_approval_id;
        code:='pair'; resource:=NEW.device_id;
        detail:=jsonb_build_object('issue_approval_id',NEW.issue_approval_id,'token_id',NEW.token_id,
          'csr_sha256',NEW.csr_sha256,'spki_sha256',NEW.spki_sha256);
      WHEN 'development_enrollment_lifecycle_receipts' THEN
        SELECT issue.* INTO i FROM public.development_enrollment_pair_receipts p
          JOIN public.development_enrollment_issue_receipts issue ON issue.approval_id=p.issue_approval_id
          WHERE p.approval_id=NEW.pair_approval_id;
        code:=NEW.action; resource:=NEW.device_id;
        detail:=jsonb_build_object('issue_approval_id',i.approval_id,
          'parent_approval_id',NEW.parent_approval_id,'pair_approval_id',NEW.pair_approval_id,
          'device_id',NEW.device_id,'csr_sha256',NEW.csr_sha256,'spki_sha256',NEW.spki_sha256,
          'fingerprint',NEW.fingerprint,'issuer_id',NEW.issuer_id,'serial_number',NEW.serial_number,
          'issued_at',extract(epoch FROM NEW.issued_at),'expires_at',extract(epoch FROM NEW.expires_at),
          'credential_id',CASE WHEN code='activate' THEN NEW.credential_id ELSE NULL END);
      WHEN 'development_enrollment_close_receipts' THEN
        SELECT * INTO i FROM public.development_enrollment_issue_receipts WHERE approval_id=NEW.issue_approval_id;
        code:='close'; resource:=NEW.token_id;
        detail:=jsonb_build_object('issue_approval_id',NEW.issue_approval_id,'token_id',NEW.token_id,
          'pair_approval_id',NEW.pair_approval_id,'device_id',NEW.device_id,
          'credential_id',NEW.credential_id,'fingerprint',NEW.fingerprint);
      ELSE
        RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='unexpected independent receipt source';
    END CASE;
    -- Missing lineage is never evidence of an unreserved scope (including
    -- when an incorrectly provisioned arbiter cannot see the parent).
    IF i.approval_id IS NULL OR detail IS NULL OR resource IS NULL THEN
        RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='independent receipt lineage not visible';
    END IF;
    SELECT * INTO s FROM pf01_authority.scope
      WHERE runtime_role=to_regrole(quote_ident(session_user))::oid OR approver_role=to_regrole(quote_ident(session_user))::oid
         OR admin_id=i.admin_id OR group_id=i.group_id
      ORDER BY runtime_role LIMIT 1;
    IF s.runtime_role IS NULL THEN RETURN NEW; END IF;
    IF i.approval_id IS NULL OR detail IS NULL OR resource IS NULL
       OR s.runtime_role<>to_regrole(quote_ident(session_user))::oid
       OR s.admin_id IS DISTINCT FROM i.admin_id OR s.group_id IS DISTINCT FROM i.group_id
       OR NOT pf01_authority.ready() THEN
        RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='independent receipt scope denied';
    END IF;
    expected_binding:=jsonb_build_object('admin_id',i.admin_id,'group_id',i.group_id,
      'server_uid',i.server_uid,'session_version',i.session_version,
      'notice_version',i.notice_version,'lifetime_seconds',i.lifetime_seconds,
      'baseline_not_before',extract(epoch FROM i.baseline_not_before),
      'baseline_expires',extract(epoch FROM i.baseline_expires)) || detail;
    IF NOT EXISTS (
       SELECT 1 FROM pf01_authority.approval a WHERE a.approval_id=NEW.approval_id
         AND a.runtime_role=s.runtime_role AND a.action=code AND a.binding=expected_binding
         AND a.action_not_before=NEW.action_not_before AND a.action_expires=NEW.action_expires
         AND a.action_not_before<=clock_timestamp() AND a.action_expires>clock_timestamp()
    ) THEN
       RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='independent approval absent or mismatched';
    END IF;
    INSERT INTO pf01_authority.terminal(approval_id,decision,resource_id)
      VALUES(NEW.approval_id,'consume',resource) ON CONFLICT DO NOTHING;
    IF NOT FOUND OR NEW.action_expires<=clock_timestamp()
       OR (code<>'close' AND i.baseline_expires<=clock_timestamp()) THEN
       RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='independent approval spent, revoked or expired';
    END IF;
    RETURN NEW;
END;
$$;
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['development_enrollment_issue_receipts','development_enrollment_pair_receipts',
      'development_enrollment_lifecycle_receipts','development_enrollment_close_receipts'] LOOP
        EXECUTE format('CREATE TRIGGER zz_pf01_authority_consume BEFORE INSERT ON public.%I FOR EACH ROW EXECUTE FUNCTION pf01_authority.consume()',t);
    END LOOP;
END;
$$;

-- A V32-V34 BEFORE receipt trigger inserts the claim before the receipt
-- exists. A deferred check therefore requires the same transaction's
-- independent terminal row rather than trusting trigger depth.
CREATE FUNCTION pf01_authority.check_claim() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM pf01_authority.scope s WHERE
        to_regrole(quote_ident(session_user))::oid IN (s.runtime_role,s.approver_role))
       OR EXISTS (SELECT 1 FROM pf01_authority.approval a WHERE a.approval_id=NEW.approval_id) THEN
        IF NOT EXISTS (SELECT 1 FROM pf01_authority.terminal t
          JOIN pf01_authority.approval a USING(approval_id)
          WHERE t.approval_id=NEW.approval_id AND t.decision='consume'
            AND t.transaction_id=pg_current_xact_id() AND a.action=NEW.action
            AND a.runtime_role=to_regrole(quote_ident(session_user))::oid) THEN
            RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='independent claim has no trusted receipt';
        END IF;
    END IF;
    RETURN NULL;
END;
$$;
CREATE CONSTRAINT TRIGGER pf01_authority_claim AFTER INSERT ON public.development_enrollment_approval_claims
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION pf01_authority.check_claim();

CREATE FUNCTION pf01_authority.check_audit() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM pf01_authority.scope s WHERE
       to_regrole(quote_ident(session_user))::oid IN (s.runtime_role,s.approver_role)
       OR s.admin_id=NEW.principal_id OR s.group_id=NEW.device_group_id) THEN
        IF NOT EXISTS (SELECT 1 FROM pf01_authority.terminal t
          JOIN pf01_authority.approval a USING(approval_id)
          JOIN pf01_authority.scope s USING(runtime_role)
          WHERE t.decision='consume' AND t.transaction_id=pg_current_xact_id()
            AND s.runtime_role=to_regrole(quote_ident(session_user))::oid
            AND s.admin_id=NEW.principal_id AND s.group_id=NEW.device_group_id
            AND t.resource_id=NEW.resource_id AND NEW.outcome='allowed'
            AND NEW.action=CASE a.action WHEN 'issue' THEN 'development_enrollment_token.issue'
              WHEN 'pair' THEN 'development_enrollment_token.pair'
              WHEN 'close' THEN 'development_enrollment_scope.close'
              ELSE 'development_enrollment_device.'||a.action END
            AND a.action_expires>clock_timestamp()) THEN
            RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='independent audit has no trusted receipt';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER pf01_authority_audit BEFORE INSERT ON public.admin_access_log
FOR EACH ROW EXECUTE FUNCTION pf01_authority.check_audit();

-- Reserve the scope against unmarked legacy token/device insertion, even
-- if another role has broader historic grants. The existing deferred
-- receipt FKs and transition guards remain responsible for marked rows.
CREATE FUNCTION pf01_authority.check_new_business() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE actor uuid; mark uuid; s pf01_authority.scope%ROWTYPE;
BEGIN
    IF TG_TABLE_NAME='enrollment_tokens' THEN
        actor:=NEW.created_by; mark:=NEW.development_approval_id;
    ELSE
        actor:=NULL; mark:=NEW.development_pair_approval_id;
    END IF;
    SELECT * INTO s FROM pf01_authority.scope WHERE
       runtime_role=to_regrole(quote_ident(session_user))::oid OR approver_role=to_regrole(quote_ident(session_user))::oid
       OR admin_id=actor OR group_id=NEW.group_id ORDER BY runtime_role LIMIT 1;
    IF s.runtime_role IS NOT NULL AND (
        s.runtime_role<>to_regrole(quote_ident(session_user))::oid OR s.group_id IS DISTINCT FROM NEW.group_id
        OR (actor IS NOT NULL AND actor IS DISTINCT FROM s.admin_id) OR mark IS NULL
        OR NOT pf01_authority.ready()) THEN
        RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='independent scope legacy insertion denied';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER pf01_authority_token BEFORE INSERT ON public.enrollment_tokens
FOR EACH ROW EXECUTE FUNCTION pf01_authority.check_new_business();
CREATE TRIGGER pf01_authority_device BEFORE INSERT ON public.devices
FOR EACH ROW EXECUTE FUNCTION pf01_authority.check_new_business();


-- Policy installation is an explicit migration-owner operation, not part of
-- migration execution. The operator must review every existing role; no
-- implicit PUBLIC compatibility policy and no runtime provisioning privilege.
-- Existing roles keep their ACLs; named legacy compatibility applies only to
-- approved existing roles and does not confer additional table privileges.
CREATE FUNCTION pf01_authority.claim_admitted(p_id uuid,p_action text) RETURNS boolean
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path=pg_catalog AS $pf01_claim$
    SELECT EXISTS(SELECT 1 FROM pf01_authority.approval a
      WHERE a.approval_id=p_id AND a.action=p_action
        AND a.runtime_role=to_regrole(quote_ident(session_user))::oid
        AND a.action_not_before<=clock_timestamp() AND a.action_expires>clock_timestamp()
        AND NOT EXISTS(SELECT 1 FROM pf01_authority.terminal t
            WHERE t.approval_id=a.approval_id AND t.decision='revoke'))
$pf01_claim$;

CREATE FUNCTION pf01_authority.install_scope_policies(p_runtime name,p_arbiter name,p_legacy name[])
RETURNS void LANGUAGE plpgsql SECURITY INVOKER SET search_path=pg_catalog AS $pf01_policies$
DECLARE
    s pf01_authority.scope%ROWTYPE;
    runtime_oid oid:=to_regrole(quote_ident(p_runtime))::oid;
    arbiter_oid oid:=to_regrole(quote_ident(p_arbiter))::oid;
    tables text[]:=ARRAY['users','roles','device_groups','user_role_scopes','user_data_grants',
      'enrollment_tokens','devices','device_enrollment_csrs','device_credentials','admin_auth_log',
      'development_enrollment_approval_claims','development_enrollment_issue_receipts',
      'development_enrollment_pair_receipts','development_enrollment_lifecycle_receipts',
      'development_enrollment_close_receipts','admin_access_log'];
    lock_tables text[]:=ARRAY['users','roles','device_groups','user_role_scopes','user_data_grants'];
    t text; predicate text; writable text; legacy name; legacy_oid oid;
    issue constant text:='public.development_enrollment_issue_receipts';
    pair constant text:='public.development_enrollment_pair_receipts';
    lifecycle constant text:='public.development_enrollment_lifecycle_receipts';
    closure constant text:='public.development_enrollment_close_receipts';
    pfx text:='pf01_runtime_'||runtime_oid::text;
    actor text; grp text;
BEGIN
    SELECT * INTO s FROM pf01_authority.scope WHERE runtime_role=runtime_oid;
    IF s.runtime_role IS NULL OR NOT pf01_authority.safe_role(runtime_oid,true)
       OR NOT pf01_authority.safe_role(s.approver_role,true)
       OR NOT pf01_authority.safe_role(arbiter_oid,false)
       OR p_legacy IS NULL
       OR NOT EXISTS (SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
             WHERE n.nspname='pf01_authority' AND p.proname='consume' AND p.proowner=arbiter_oid) THEN
        RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='independent policy installation denied';
    END IF;
    -- Do not silently replace preexisting policies or convert an existing
    -- RLS deployment. Review/merge such a deployment separately.
    IF EXISTS (SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
               WHERE n.nspname='public' AND c.relname=ANY(tables)
                 AND (c.relrowsecurity OR EXISTS (SELECT 1 FROM pg_policy p WHERE p.polrelid=c.oid))) THEN
        RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='existing row policies require explicit review';
    END IF;
    FOREACH legacy IN ARRAY p_legacy LOOP
        legacy_oid:=to_regrole(quote_ident(legacy))::oid;
        IF legacy_oid IS NULL OR legacy_oid=arbiter_oid OR EXISTS (
            SELECT 1 FROM pf01_authority.scope x WHERE legacy_oid IN(x.runtime_role,x.approver_role)) THEN
            RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='invalid legacy policy role';
        END IF;
    END LOOP;
    actor:=quote_literal(s.admin_id)||'::uuid'; grp:=quote_literal(s.group_id)||'::uuid';
    FOREACH t IN ARRAY tables LOOP
        EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY',t);
        FOREACH legacy IN ARRAY p_legacy LOOP
            EXECUTE format('CREATE POLICY %I ON public.%I FOR ALL TO %I USING (true) WITH CHECK (true)',
               'pf01_legacy_'||to_regrole(quote_ident(legacy))::oid::text,t,legacy);
        END LOOP;
        predicate:=CASE t
            WHEN 'users' THEN 'id='||actor
            WHEN 'roles' THEN 'code=''owner_security_admin'''
            WHEN 'device_groups' THEN 'id='||grp
            WHEN 'user_role_scopes' THEN 'user_id='||actor||' OR device_group_id='||grp
            WHEN 'user_data_grants' THEN 'user_id='||actor||' OR device_group_id='||grp
            WHEN 'enrollment_tokens' THEN 'created_by='||actor||' OR group_id='||grp
            WHEN 'devices' THEN 'group_id='||grp
            WHEN 'device_enrollment_csrs' THEN 'EXISTS (SELECT 1 FROM public.devices d WHERE d.id=device_id AND d.group_id='||grp||')'
            WHEN 'device_credentials' THEN 'EXISTS (SELECT 1 FROM public.devices d WHERE d.id=device_id AND d.group_id='||grp||')'
            WHEN 'development_enrollment_issue_receipts' THEN 'admin_id='||actor||' AND group_id='||grp
            WHEN 'development_enrollment_pair_receipts' THEN 'EXISTS (SELECT 1 FROM '||issue||' i WHERE i.approval_id=issue_approval_id)'
            WHEN 'development_enrollment_lifecycle_receipts' THEN 'EXISTS (SELECT 1 FROM '||pair||' p WHERE p.approval_id=pair_approval_id AND p.device_id=development_enrollment_lifecycle_receipts.device_id)'
            WHEN 'development_enrollment_close_receipts' THEN 'EXISTS (SELECT 1 FROM '||issue||' i WHERE i.approval_id=issue_approval_id AND i.token_id=development_enrollment_close_receipts.token_id)'
            WHEN 'development_enrollment_approval_claims' THEN
                'EXISTS (SELECT 1 FROM '||issue||' i WHERE i.approval_id=development_enrollment_approval_claims.approval_id AND development_enrollment_approval_claims.action=''issue'')'
                ||' OR EXISTS (SELECT 1 FROM '||pair||' p WHERE p.approval_id=development_enrollment_approval_claims.approval_id AND development_enrollment_approval_claims.action=''pair'')'
                ||' OR EXISTS (SELECT 1 FROM '||lifecycle||' l WHERE l.approval_id=development_enrollment_approval_claims.approval_id AND l.action=development_enrollment_approval_claims.action)'
                ||' OR EXISTS (SELECT 1 FROM '||closure||' c WHERE c.approval_id=development_enrollment_approval_claims.approval_id AND development_enrollment_approval_claims.action=''close'')'
            WHEN 'admin_access_log' THEN 'principal_id='||actor||' AND device_group_id='||grp||' AND outcome=''allowed'' AND ('
                ||'(action=''development_enrollment_token.issue'' AND EXISTS (SELECT 1 FROM '||issue||' i WHERE i.token_id=resource_id))'
                ||' OR (action=''development_enrollment_token.pair'' AND EXISTS (SELECT 1 FROM '||pair||' p WHERE p.device_id=resource_id))'
                ||' OR EXISTS (SELECT 1 FROM '||lifecycle||' l WHERE l.device_id=resource_id AND admin_access_log.action=''development_enrollment_device.''||l.action)'
                ||' OR (action=''development_enrollment_scope.close'' AND EXISTS (SELECT 1 FROM '||closure||' c WHERE c.token_id=resource_id)))'
            ELSE NULL END;
        IF t=ANY(lock_tables) THEN
            EXECUTE format('CREATE POLICY %I ON public.%I FOR ALL TO %I USING (%s)',pfx||'_scope',t,p_runtime,predicate);
            EXECUTE format('CREATE POLICY %I ON public.%I AS RESTRICTIVE FOR UPDATE TO %I USING (true) WITH CHECK (false)',pfx||'_lock',t,p_runtime);
        ELSE
            IF predicate IS NOT NULL THEN
                EXECUTE format('CREATE POLICY %I ON public.%I FOR SELECT TO %I USING (%s)',pfx||'_read',t,p_runtime,predicate);
            END IF;
            writable:=CASE t
                WHEN 'enrollment_tokens' THEN 'created_by='||actor||' AND group_id='||grp||' AND development_approval_id IS NOT NULL'
                WHEN 'devices' THEN 'group_id='||grp||' AND development_pair_approval_id IS NOT NULL AND replaces_device_id IS NULL'
                WHEN 'device_enrollment_csrs' THEN 'EXISTS (SELECT 1 FROM public.devices d WHERE d.id=device_id AND d.group_id='||grp||' AND d.development_pair_approval_id IS NOT NULL AND d.replaces_device_id IS NULL)'
                WHEN 'device_credentials' THEN 'EXISTS (SELECT 1 FROM public.devices d WHERE d.id=device_id AND d.group_id='||grp||' AND d.development_pair_approval_id IS NOT NULL AND d.replaces_device_id IS NULL)'
                WHEN 'admin_auth_log' THEN '(principal_id='||actor||' AND outcome=''allowed'') OR (principal_id IS NULL AND outcome IN (''denied'',''rate_limited''))'
                WHEN 'development_enrollment_approval_claims' THEN 'pf01_authority.claim_admitted(approval_id,action)'
                ELSE predicate END;
            EXECUTE format('CREATE POLICY %I ON public.%I FOR INSERT TO %I WITH CHECK (%s)',pfx||'_insert',t,p_runtime,writable);
            IF t IN ('enrollment_tokens','devices','device_enrollment_csrs','device_credentials') THEN
                EXECUTE format('CREATE POLICY %I ON public.%I FOR UPDATE TO %I USING (%s) WITH CHECK (%s)',
                    pfx||'_update',t,p_runtime,writable,
                    CASE WHEN t='device_enrollment_csrs' THEN writable||' AND reviewed_by='||actor||' AND reviewed_at IS NOT NULL' ELSE writable END);
            END IF;
        END IF;
        -- The NOLOGIN arbiter must distinguish legacy lineage from hidden
        -- lineage. Only these three existing SELECT grants are necessary;
        -- the arbiter has no business DML and no exposed arbitrary query.
        IF t IN ('enrollment_tokens','development_enrollment_issue_receipts','development_enrollment_pair_receipts') THEN
            EXECUTE format('CREATE POLICY pf01_arbiter_read ON public.%I FOR SELECT TO %I USING (true)',t,p_arbiter);
        END IF;
    END LOOP;
END;
$pf01_policies$;


-- The two bounded database publication operations are the independent
-- approver's only write interface. No role identifier or SQL is supplied
-- by a caller. The NOLOGIN arbiter needs INSERT on just the three authority
-- tables; the approver has EXECUTE only, no direct table write privilege.
-- Existing publication/revocation triggers still authenticate session_user.
CREATE FUNCTION pf01_authority.publish_approval(p_id uuid,p_action text,p_binding jsonb,
    p_start timestamptz,p_end timestamptz) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $pf01_publish$
DECLARE
    s pf01_authority.scope%ROWTYPE;
    keys text[]:=ARRAY['admin_id','group_id','server_uid','session_version','notice_version',
                        'lifetime_seconds','baseline_not_before','baseline_expires'];
    detail text[];
    k text;
    baseline_start numeric;
    baseline_end numeric;
    observed timestamptz:=clock_timestamp();
BEGIN
    SELECT * INTO s FROM pf01_authority.scope
       WHERE approver_role=to_regrole(quote_ident(session_user))::oid;
    IF s.runtime_role IS NULL OR NOT pf01_authority.safe_role(s.approver_role,true)
       OR NOT pf01_authority.safe_role(s.runtime_role,true)
       OR NOT pf01_authority.safe_role(to_regrole(quote_ident(current_user))::oid,false)
       OR uuid_extract_version(p_id) IS DISTINCT FROM 7
       OR jsonb_typeof(p_binding) IS DISTINCT FROM 'object'
       OR pg_column_size(p_binding)>8192
       OR p_start IS NULL OR p_end IS NULL
       OR NOT isfinite(p_start) OR NOT isfinite(p_end)
       OR p_start>observed OR p_end<=observed OR p_end<=p_start
       OR p_end-p_start>interval '120 seconds' THEN
        RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='independent approval publication denied';
    END IF;
    detail:=CASE p_action
        WHEN 'issue' THEN ARRAY['token_verifier']
        WHEN 'pair' THEN ARRAY['issue_approval_id','token_id','csr_sha256','spki_sha256']
        WHEN 'review' THEN ARRAY['issue_approval_id','parent_approval_id','pair_approval_id',
           'device_id','csr_sha256','spki_sha256','fingerprint','issuer_id','serial_number',
           'issued_at','expires_at','credential_id']
        WHEN 'register' THEN ARRAY['issue_approval_id','parent_approval_id','pair_approval_id',
           'device_id','csr_sha256','spki_sha256','fingerprint','issuer_id','serial_number',
           'issued_at','expires_at','credential_id']
        WHEN 'activate' THEN ARRAY['issue_approval_id','parent_approval_id','pair_approval_id',
           'device_id','csr_sha256','spki_sha256','fingerprint','issuer_id','serial_number',
           'issued_at','expires_at','credential_id']
        WHEN 'close' THEN ARRAY['issue_approval_id','token_id','pair_approval_id','device_id','credential_id','fingerprint']
        ELSE NULL END;
    IF detail IS NULL OR NOT (p_binding ?& (keys||detail))
       OR p_binding-(keys||detail)<>'{}'::jsonb
       OR p_binding->>'admin_id' IS DISTINCT FROM s.admin_id::text
       OR p_binding->>'group_id' IS DISTINCT FROM s.group_id::text THEN
        RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='independent approval binding denied';
    END IF;
    FOREACH k IN ARRAY ARRAY['server_uid','session_version','notice_version','lifetime_seconds',
                             'baseline_not_before','baseline_expires'] LOOP
        IF jsonb_typeof(p_binding->k) IS DISTINCT FROM 'number'
           OR (p_binding->>k) !~ '^[0-9]{1,15}$' THEN
            RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='independent approval binding denied';
        END IF;
    END LOOP;
    baseline_start:=(p_binding->>'baseline_not_before')::numeric;
    baseline_end:=(p_binding->>'baseline_expires')::numeric;
    IF (p_binding->>'server_uid')::numeric NOT BETWEEN 1 AND 4294967294
       OR (p_binding->>'notice_version')::numeric<1
       OR (p_binding->>'lifetime_seconds')::numeric<>300
       OR baseline_start>extract(epoch FROM observed)
       OR baseline_end<=baseline_start OR baseline_end-baseline_start>900
       OR (p_action<>'close' AND
          (extract(epoch FROM p_start)<baseline_start OR extract(epoch FROM p_end)>baseline_end)) THEN
        RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='independent approval binding denied';
    END IF;
    -- Every action-specific value is matched again to the normalized receipt
    -- by consume(); this is a bounded publication contract, not a write grant.
    IF p_action='issue' AND (jsonb_typeof(p_binding->'token_verifier') IS DISTINCT FROM 'string'
          OR (p_binding->>'token_verifier') !~ '^[0-9a-f]{64}$') THEN
        RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='independent verifier binding denied';
    END IF;
    INSERT INTO pf01_authority.approval(approval_id,runtime_role,action,binding,action_not_before,action_expires)
        VALUES(p_id,s.runtime_role,p_action,p_binding,p_start,p_end);
    RETURN p_id;
END;
$pf01_publish$;

CREATE FUNCTION pf01_authority.revoke_approval(p_id uuid) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $pf01_revoke$
BEGIN
    IF uuid_extract_version(p_id) IS DISTINCT FROM 7
       OR NOT pf01_authority.safe_role(to_regrole(quote_ident(current_user))::oid,false)
       OR NOT EXISTS (SELECT 1 FROM pf01_authority.scope s
          WHERE s.approver_role=to_regrole(quote_ident(session_user))::oid
            AND pf01_authority.safe_role(s.approver_role,true)) THEN
        RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='independent revocation denied';
    END IF;
    INSERT INTO pf01_authority.revocation(approval_id) VALUES(p_id);
    RETURN p_id;
END;
$pf01_revoke$;

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA pf01_authority FROM PUBLIC;
-- No role provisioning or grants are included. Actual independent mode must
-- explicitly transfer the SECURITY DEFINER functions to a constrained,
-- independently controlled NOLOGIN arbiter and review its RLS/ACL.
