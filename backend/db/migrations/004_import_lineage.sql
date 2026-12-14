CREATE TABLE import_lineage (
    source_namespace VARCHAR(255) NOT NULL,
    source_key VARCHAR(255) NOT NULL,
    request_id UUID NOT NULL,
    source_digest VARCHAR(64) NOT NULL,
    CONSTRAINT pk_import_lineage PRIMARY KEY (source_namespace, source_key),
    CONSTRAINT uq_import_lineage_request_id UNIQUE (request_id),
    CONSTRAINT fk_import_lineage_request_id_leave_requests
        FOREIGN KEY (request_id) REFERENCES leave_requests (id),
    CONSTRAINT ck_import_lineage_source_namespace
        CHECK (length(trim(source_namespace)) BETWEEN 1 AND 255),
    CONSTRAINT ck_import_lineage_source_key
        CHECK (length(trim(source_key)) BETWEEN 1 AND 255),
    CONSTRAINT ck_import_lineage_source_digest CHECK (length(source_digest) = 64)
);
