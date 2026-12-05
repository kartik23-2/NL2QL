-- Least-privilege read-only role for AI2BI SQL execution

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ai2bi_reader') THEN
        CREATE ROLE ai2bi_reader LOGIN PASSWORD 'reader_password';
    END IF;
END
$$;

REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON SCHEMA analytics FROM PUBLIC;

GRANT CONNECT ON DATABASE ai2bi TO ai2bi_reader;
GRANT USAGE ON SCHEMA analytics TO ai2bi_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA analytics TO ai2bi_reader;

ALTER DEFAULT PRIVILEGES IN SCHEMA analytics
GRANT SELECT ON TABLES TO ai2bi_reader;

ALTER ROLE ai2bi_reader SET search_path = analytics, public;
ALTER ROLE ai2bi_reader SET default_transaction_read_only = on;
ALTER ROLE ai2bi_reader SET statement_timeout = '5s';
