import sqlite3


def initialize(connection: sqlite3.Connection):
    connection.executescript("""
CREATE TABLE IF NOT EXISTS owners (
    id INTEGER PRIMARY KEY,
    label TEXT DEFAULT 'first; last'
);
CREATE TABLE pets (
    owner_id INTEGER REFERENCES owners(id)
);
""")
