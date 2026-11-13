CREATE TABLE owners (
  id INTEGER PRIMARY KEY,
  name VARCHAR(100) NOT NULL,
  label VARCHAR(100) DEFAULT 'keep  two spaces'
);

CREATE TABLE pets (
  id INTEGER PRIMARY KEY,
  owner_id INTEGER NOT NULL,
  CONSTRAINT fk_pets_owner FOREIGN KEY (owner_id) REFERENCES owners(id)
);
CREATE INDEX idx_pets_owner ON pets(owner_id);
