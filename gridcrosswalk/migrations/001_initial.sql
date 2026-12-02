CREATE TABLE source (
    sha256 TEXT PRIMARY KEY,
    url TEXT NOT NULL,
    revision TEXT NOT NULL,
    byte_count INTEGER NOT NULL CHECK (byte_count > 0)
) STRICT;

CREATE TABLE legacy_row (
    id TEXT PRIMARY KEY,
    source_sha256 TEXT NOT NULL REFERENCES source(sha256),
    csv_record INTEGER NOT NULL,
    schedule TEXT NOT NULL,
    report_year INTEGER NOT NULL,
    row_number INTEGER NOT NULL,
    literal TEXT NOT NULL,
    normalized TEXT NOT NULL,
    UNIQUE (schedule, report_year, row_number)
) STRICT;
CREATE INDEX legacy_schedule ON legacy_row(schedule, report_year);

CREATE TABLE concept (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    normalized TEXT NOT NULL
) STRICT;
CREATE INDEX concept_normalized ON concept(normalized);

CREATE TABLE concept_occurrence (
    id INTEGER PRIMARY KEY,
    concept_id INTEGER NOT NULL REFERENCES concept(id),
    source_sha256 TEXT NOT NULL REFERENCES source(sha256),
    native_group TEXT NOT NULL,
    account TEXT,
    json_pointer TEXT NOT NULL UNIQUE
) STRICT;
CREATE INDEX occurrence_concept ON concept_occurrence(concept_id);
CREATE INDEX occurrence_account ON concept_occurrence(account);
CREATE INDEX occurrence_group ON concept_occurrence(native_group);

CREATE TABLE concept_location (
    occurrence_id INTEGER NOT NULL REFERENCES concept_occurrence(id),
    json_pointer TEXT PRIMARY KEY,
    form TEXT,
    schedule TEXT,
    fields TEXT NOT NULL
) STRICT;
CREATE INDEX location_occurrence ON concept_location(occurrence_id);
CREATE INDEX location_schedule ON concept_location(schedule);

CREATE VIRTUAL TABLE concept_fts USING fts5(normalized, tokenize='unicode61');

CREATE TABLE concept_trigram (
    gram TEXT NOT NULL,
    concept_id INTEGER NOT NULL REFERENCES concept(id),
    PRIMARY KEY (gram, concept_id)
) WITHOUT ROWID, STRICT;

PRAGMA user_version = 1;
