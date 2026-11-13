REM Windows path literal (authored regression fixture)
CREATE TABLE first_table (location VARCHAR2(30) DEFAULT 'C:\');
PROMPT Creating second table
CREATE TABLE second_table (id NUMBER);
