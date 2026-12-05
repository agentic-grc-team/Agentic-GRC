-- Read-only summary of an agentic_grc database, used to compare a restored backup with the live one.
-- Run as postgres: psql -d <database> -XAt -F ' | ' -f restore-check.sql
-- Every table is counted, so tables added by later migrations are covered without editing this file.
WITH app_tables AS (
    SELECT c.oid, n.nspname AS schema_name, c.relname AS table_name, c.relrowsecurity,
           pg_get_userbyid(c.relowner) AS owner_name
    FROM pg_class c
    JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE c.relkind IN ('r', 'p') AND n.nspname IN ('public', 'auth', 'agentic_grc_private')
)
SELECT 'alembic version' AS item, version_num AS value FROM alembic_version
UNION ALL
SELECT * FROM (
    SELECT 'tables in ' || schema_name, count(*)::text FROM app_tables GROUP BY schema_name ORDER BY schema_name
) table_counts
UNION ALL
SELECT 'user triggers', count(*)::text FROM pg_trigger WHERE NOT tgisinternal
UNION ALL
-- Access controls: these must match the live database after a restore.
SELECT 'tables with RLS enabled', count(*) FILTER (WHERE relrowsecurity)::text FROM app_tables
UNION ALL
SELECT 'RLS policies', count(*)::text FROM pg_policies
UNION ALL
SELECT 'table owners', string_agg(DISTINCT owner_name, ', ') FROM app_tables
UNION ALL
SELECT 'grants on tables (fingerprint)', count(*) || ' grants, md5 ' || left(md5(string_agg(
           grantee || ':' || table_schema || '.' || table_name || ':' || privilege_type, ','
           ORDER BY grantee, table_schema, table_name, privilege_type)), 12)
FROM information_schema.role_table_grants
WHERE table_schema IN ('public', 'auth', 'agentic_grc_private')
UNION ALL
SELECT 'database ACL', coalesce(datacl::text, '(default: PUBLIC may connect)')
FROM pg_database WHERE datname = current_database()
UNION ALL
SELECT * FROM (
    SELECT 'rows ' || schema_name || '.' || table_name,
           (xpath('/row/c/text()', query_to_xml(
               format('SELECT count(*) AS c FROM %I.%I', schema_name, table_name), false, true, '')))[1]::text
    FROM app_tables
    ORDER BY schema_name, table_name
) row_counts
UNION ALL SELECT 'newest assessment', coalesce(max(created_at)::text, '-') FROM public.assessments
UNION ALL SELECT 'newest control result', coalesce(max(created_at)::text, '-') FROM public.control_results
UNION ALL SELECT 'newest interview turn', coalesce(max(created_at)::text, '-') FROM public.interview_turns
UNION ALL SELECT 'newest evidence file', coalesce(max(created_at)::text, '-') FROM public.evidence_files;
