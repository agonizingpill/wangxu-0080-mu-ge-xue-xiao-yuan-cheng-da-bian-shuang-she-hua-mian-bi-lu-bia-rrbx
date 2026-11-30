CREATE TABLE recording_plans (
    code text PRIMARY KEY, defense text NOT NULL REFERENCES defenses(code),
    ranges jsonb NOT NULL, prepared_by text NOT NULL,
    status text NOT NULL DEFAULT 'prepared' CHECK(status IN('prepared','approved'))
);
CREATE TABLE witnessed_frames (
    plan text NOT NULL REFERENCES recording_plans(code), camera text NOT NULL REFERENCES cameras(code),
    exact_frame jsonb NOT NULL, shield_only boolean NOT NULL, capture_ref text NOT NULL UNIQUE, witnessed_by text NOT NULL,
    PRIMARY KEY(plan,camera)
);
CREATE TABLE recording_instructions (
    plan text PRIMARY KEY REFERENCES recording_plans(code), work_order text NOT NULL UNIQUE,
    approved_by text NOT NULL, official_fields jsonb NOT NULL, sha256 char(64) NOT NULL,
    signed_at timestamptz NOT NULL DEFAULT now()
);
