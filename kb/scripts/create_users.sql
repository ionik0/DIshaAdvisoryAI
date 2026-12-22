-- Creates the KB's database users and roles. Run ONCE as ADMIN on the kb Autonomous Database
-- (Database Actions > SQL, or SQLcl). You type each password when asked; none is stored here.
-- Then run the migrations as KB_OWNER, and again as KB_TEST for the test schema.
--
--   KB_OWNER  owns the tables; used only by migrations
--   KB_READ   read-only; used by /retrieve and /ask
--   KB_WRITE  insert, update and (for the backend's DPDP job) delete; ingestion, uploads, privacy
--   KB_TEST   separate schema; the only place tests and restores may write (K17)

ACCEPT owner_pw CHAR PROMPT 'Password for KB_OWNER: ' HIDE
ACCEPT read_pw  CHAR PROMPT 'Password for KB_READ: '  HIDE
ACCEPT write_pw CHAR PROMPT 'Password for KB_WRITE: ' HIDE
ACCEPT test_pw  CHAR PROMPT 'Password for KB_TEST: '  HIDE

CREATE ROLE KB_READ_ROLE;
CREATE ROLE KB_WRITE_ROLE;

-- CREATE PROCEDURE and DBMS_RLS: migration 0002 creates the privacy lock (VPD). If this script
-- was already run before 2026-12-19, run only the two GRANT ... DBMS_RLS / CREATE PROCEDURE
-- lines below for KB_OWNER and KB_TEST.
CREATE USER KB_OWNER IDENTIFIED BY "&owner_pw" QUOTA 15G ON DATA;
GRANT CREATE SESSION, CREATE TABLE, CREATE SEQUENCE, CREATE PROCEDURE, CTXAPP TO KB_OWNER;
GRANT EXECUTE ON DBMS_RLS TO KB_OWNER;

CREATE USER KB_TEST IDENTIFIED BY "&test_pw" QUOTA 2G ON DATA;
GRANT CREATE SESSION, CREATE TABLE, CREATE SEQUENCE, CREATE PROCEDURE, CTXAPP TO KB_TEST;
GRANT EXECUTE ON DBMS_RLS TO KB_TEST;

CREATE USER KB_READ IDENTIFIED BY "&read_pw";
GRANT CREATE SESSION, KB_READ_ROLE TO KB_READ;

CREATE USER KB_WRITE IDENTIFIED BY "&write_pw";
GRANT CREATE SESSION, KB_WRITE_ROLE TO KB_WRITE;

UNDEFINE owner_pw read_pw write_pw test_pw
