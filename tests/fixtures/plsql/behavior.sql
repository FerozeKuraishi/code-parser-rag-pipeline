CREATE OR REPLACE PACKAGE "OwnerApi" AS
  PROCEDURE touch(p_id NUMBER);
  PROCEDURE touch(p_name VARCHAR2);
  PROCEDURE run_all;
END "OwnerApi";
/
CREATE OR REPLACE PACKAGE BODY "OwnerApi" AS
  PROCEDURE touch(p_id NUMBER) IS
  BEGIN
    UPDATE "Owners" SET "Name" = 'café  東京' WHERE "Id" = p_id;
  END touch;
  PROCEDURE touch(p_name VARCHAR2) IS
  BEGIN
    INSERT INTO audit_log(message) VALUES (p_name);
  END touch;
  PROCEDURE run_all IS
    n NUMBER;
  BEGIN
    SELECT COUNT(*) INTO n FROM owners;
    DELETE FROM old_owners WHERE id = n;
    helper;
    touch(n);
    EXECUTE IMMEDIATE 'DELETE FROM invisible_dynamic';
  END run_all;
  PROCEDURE helper IS
  BEGIN
    NULL;
  END helper;
END "OwnerApi";
/
CREATE OR REPLACE FUNCTION standalone RETURN NUMBER IS
BEGIN
  RETURN 1;
END;
/
CREATE OR REPLACE TRIGGER owner_audit
AFTER UPDATE ON owners
BEGIN
  INSERT INTO audit_log(message) VALUES ('audit');
END;
/
