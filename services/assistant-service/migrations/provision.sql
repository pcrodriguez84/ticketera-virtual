-- Una sola vez, como administrador de la BD destino. Ejecutar en transacción.
CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public;
CREATE ROLE assistant_migrator LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
CREATE ROLE assistant_runtime LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
CREATE SCHEMA assistant AUTHORIZATION assistant_migrator;
REVOKE ALL ON SCHEMA assistant FROM PUBLIC;
GRANT USAGE ON SCHEMA assistant TO assistant_runtime;
ALTER ROLE assistant_runtime SET search_path = pg_catalog, assistant;
ALTER ROLE assistant_migrator SET search_path = pg_catalog, assistant;
