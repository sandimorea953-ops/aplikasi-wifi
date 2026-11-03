-- TEST-ONLY recipe. Render identifiers only after validation in grant_test_executor.
-- Run as migration owner inside an isolated test transaction; never provision login roles.
GRANT USAGE ON SCHEMA "{schema}" TO "{role}";
GRANT SELECT, UPDATE (consumed,attempts) ON "{schema}".ruijie_offline_permits TO "{role}";
GRANT SELECT, UPDATE (reserved,window_end,cooldown_until) ON "{schema}".ruijie_offline_scope_budget TO "{role}";
GRANT SELECT, UPDATE (owner,fence,lease_until,cache_until,mock_generation) ON "{schema}".ruijie_offline_refresh_lease TO "{role}";
GRANT INSERT (scope,lease_until,cache_until) ON "{schema}".ruijie_offline_refresh_lease TO "{role}";
GRANT SELECT ON "{schema}".ruijie_offline_security_audit TO "{role}";
GRANT INSERT (permit_id,actor,action,outcome,scope,correlation_id) ON "{schema}".ruijie_offline_security_audit TO "{role}";
GRANT USAGE ON SEQUENCE "{schema}".ruijie_offline_security_audit_id_seq TO "{role}";
GRANT SELECT, INSERT, UPDATE ON "{schema}".ruijie_offline_token_cache TO "{role}";
REVOKE ALL ON FUNCTION "{schema}".ruijie_offline_audit_digest(integer,text,timestamp with time zone,text,text,text,text,text,text) FROM PUBLIC;
REVOKE ALL ON FUNCTION "{schema}".ruijie_offline_audit_chain() FROM PUBLIC;
REVOKE ALL ON FUNCTION "{schema}".ruijie_offline_audit_no_mutation() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION "{schema}".ruijie_offline_audit_digest(integer,text,timestamp with time zone,text,text,text,text,text,text) TO "{role}";
GRANT EXECUTE ON FUNCTION "{schema}".ruijie_offline_audit_chain() TO "{role}";
GRANT EXECUTE ON FUNCTION "{schema}".ruijie_offline_audit_no_mutation() TO "{role}";
-- No grants to identity/password/session/approval tables. No audit UPDATE/DELETE/TRUNCATE.
