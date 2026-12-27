-- Run once on a dedicated bundled database (new or legacy).
BEGIN;
ALTER ROLE postgres PASSWORD NULL;
CREATE ROLE skillshare_owner LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
REVOKE ALL ON DATABASE skillshare FROM PUBLIC;
GRANT CONNECT ON DATABASE skillshare TO skillshare_owner;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO skillshare_owner;
-- Legacy bundled tables (including identity sequences) belong to postgres.
-- Never REASSIGN OWNED BY postgres, which would include shared objects.
DO $$
DECLARE t record;
BEGIN
    FOR t IN SELECT tablename FROM pg_tables
             WHERE schemaname = 'public' AND tableowner = 'postgres'
    LOOP
        EXECUTE format('ALTER TABLE public.%I OWNER TO skillshare_owner', t.tablename);
    END LOOP;
END
$$;
COMMIT;
