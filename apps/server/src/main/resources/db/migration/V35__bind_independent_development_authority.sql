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
              OR ((n.nspname,c.relname) NOT IN (('pf01_authority','approval'),('pf01_authority','revocation'))
                AND has_any_column_privilege(s.approver_role,c.oid,'INSERT'))
              OR ((n.nspname,c.relname)<>('pf01_authority','terminal')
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

REVOKE ALL ON ALL FUNCTIONS IN SCHEMA pf01_authority FROM PUBLIC;
-- No role provisioning or grants are included. Actual independent mode must
-- explicitly transfer the SECURITY DEFINER functions to a constrained,
-- independently controlled NOLOGIN arbiter and review its RLS/ACL.
