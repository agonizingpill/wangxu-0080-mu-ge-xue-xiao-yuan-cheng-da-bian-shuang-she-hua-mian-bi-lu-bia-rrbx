CREATE TABLE defenses (
    code text PRIMARY KEY, hall text NOT NULL,
    work_start timestamptz NOT NULL, work_end timestamptz NOT NULL CHECK (work_end>work_start)
);
CREATE TABLE cameras (
    code text PRIMARY KEY, defense text NOT NULL REFERENCES defenses(code), serial text NOT NULL,
    slot text NOT NULL CHECK(slot IN('front','side')),
    UNIQUE(defense,slot)
);
CREATE TABLE seats (
    defense text NOT NULL REFERENCES defenses(code), code text NOT NULL,
    category text NOT NULL CHECK(category IN('speaker','no_record')),
    x0 real NOT NULL, y0 real NOT NULL, x1 real NOT NULL, y1 real NOT NULL,
    PRIMARY KEY(defense,code), CHECK(x1>x0 AND y1>y0)
);
