CREATE TABLE account (
    id UUID CONSTRAINT pk_account PRIMARY KEY NOT NULL,
    employee_identifier VARCHAR(128) NOT NULL,
    display_name VARCHAR(128) NOT NULL,
    role VARCHAR(16) DEFAULT 'employee' NOT NULL,
    active BOOLEAN DEFAULT TRUE NOT NULL,
    password_hash VARCHAR(256),
    CONSTRAINT uq_account_employee_identifier UNIQUE (employee_identifier),
    CONSTRAINT ck_account_role CHECK (role IN ('admin', 'employee'))
);

CREATE UNIQUE INDEX uq_account_designated_admin ON account (role)
    WHERE role = 'admin';

CREATE TABLE password_setup_token (
    digest VARCHAR(64) CONSTRAINT pk_password_setup_token PRIMARY KEY NOT NULL,
    account_id UUID NOT NULL,
    expires_at BIGINT NOT NULL,
    CONSTRAINT uq_password_setup_token_account_id UNIQUE (account_id),
    CONSTRAINT fk_password_setup_token_account_id_account
        FOREIGN KEY (account_id) REFERENCES account (id)
);

CREATE TABLE auth_session (
    digest VARCHAR(64) CONSTRAINT pk_auth_session PRIMARY KEY NOT NULL,
    account_id UUID NOT NULL,
    csrf_token VARCHAR(64) NOT NULL,
    expires_at BIGINT NOT NULL,
    CONSTRAINT fk_auth_session_account_id_account
        FOREIGN KEY (account_id) REFERENCES account (id)
);

CREATE INDEX ix_auth_session_account_id ON auth_session (account_id);

CREATE TABLE auth_rate_limit (
    bucket VARCHAR(64) CONSTRAINT pk_auth_rate_limit PRIMARY KEY NOT NULL,
    attempts INTEGER NOT NULL,
    expires_at BIGINT NOT NULL
);
