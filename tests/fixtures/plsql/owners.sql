CREATE OR REPLACE PACKAGE owner_api AS
  PROCEDURE touch_owner(p_id NUMBER);
  FUNCTION count_owners RETURN NUMBER;
END owner_api;
/
CREATE OR REPLACE PACKAGE BODY owner_api AS
  PROCEDURE touch_owner(p_id NUMBER) IS
  BEGIN
    UPDATE owners SET name = 'Owner' WHERE id = p_id;
  END touch_owner;
  FUNCTION count_owners RETURN NUMBER IS
    result NUMBER;
  BEGIN
    SELECT COUNT(*) INTO result FROM owners;
    RETURN result;
  END count_owners;
END owner_api;
/
CREATE OR REPLACE TRIGGER owner_audit
AFTER UPDATE ON owners
BEGIN
  INSERT INTO audit_log(owner_id) VALUES (:NEW.id);
END;
/
