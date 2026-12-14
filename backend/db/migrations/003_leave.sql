CREATE TABLE leave_types (
    id UUID CONSTRAINT pk_leave_types PRIMARY KEY NOT NULL,
    label VARCHAR(128) NOT NULL,
    active BOOLEAN DEFAULT TRUE NOT NULL,
    CONSTRAINT ck_leave_types_label CHECK (length(trim(label)) BETWEEN 1 AND 128)
);

CREATE TABLE leave_requests (
    id UUID CONSTRAINT pk_leave_requests PRIMARY KEY NOT NULL,
    employee_id UUID NOT NULL,
    leave_type_id UUID NOT NULL,
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    note TEXT,
    status VARCHAR(16) DEFAULT 'Pending' NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP NOT NULL,
    source VARCHAR(16) DEFAULT 'native' NOT NULL,
    CONSTRAINT fk_leave_requests_employee_id_account
        FOREIGN KEY (employee_id) REFERENCES account (id),
    CONSTRAINT fk_leave_requests_leave_type_id_leave_types
        FOREIGN KEY (leave_type_id) REFERENCES leave_types (id),
    CONSTRAINT ck_leave_requests_dates CHECK (
        start_date >= '0001-01-01' AND end_date <= '9999-12-31'
        AND start_date <= end_date
    ),
    /* sqlite_calendar_date_constraint */
    CONSTRAINT ck_leave_requests_status
        CHECK (status IN ('Pending', 'Approved', 'Declined', 'Withdrawn')),
    CONSTRAINT ck_leave_requests_source CHECK (source IN ('native', 'legacy'))
);

CREATE INDEX ix_leave_requests_employee_history
    ON leave_requests (employee_id, created_at DESC, id DESC);

CREATE INDEX ix_leave_requests_pending
    ON leave_requests (created_at, id) WHERE status = 'Pending';

CREATE INDEX ix_leave_requests_leave_type_id ON leave_requests (leave_type_id);
