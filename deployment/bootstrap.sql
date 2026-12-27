-- Run once as DBA on a dedicated skillshare database, before setting passwords.
BEGIN;
CREATE ROLE skillshare_owner LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE skillshare_runtime LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
REVOKE ALL ON DATABASE skillshare FROM PUBLIC;
GRANT CONNECT ON DATABASE skillshare TO skillshare_owner, skillshare_runtime;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO skillshare_owner;
GRANT USAGE ON SCHEMA public TO skillshare_runtime;
-- On upgrades only, transfer tables in this dedicated application schema.
-- ALTER TABLE also transfers owned identity sequences. Do not transfer
-- ownership of the database, other schemas or shared objects.
\if :{?legacy_owner}
SELECT format('ALTER TABLE public.%I OWNER TO skillshare_owner', tablename)
FROM pg_tables WHERE schemaname = 'public' AND tableowner = :'legacy_owner'
\gexec
\endif
COMMIT;
