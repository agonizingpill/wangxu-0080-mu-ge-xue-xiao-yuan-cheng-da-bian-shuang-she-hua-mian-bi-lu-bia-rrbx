CREATE TABLE calibration_boards (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    camera text NOT NULL REFERENCES cameras(code), chart_code text NOT NULL UNIQUE,
    markers jsonb NOT NULL, mapped_by text NOT NULL,
    captured_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE camera_fits (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    board bigint NOT NULL REFERENCES calibration_boards(id), analysis jsonb NOT NULL,
    input_sha256 char(64) NOT NULL
);
