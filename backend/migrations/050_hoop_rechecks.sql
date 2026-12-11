CREATE TABLE hoop_rechecks (
    test_ref text PRIMARY KEY REFERENCES ring_soaks(test_ref),
    claim_ref text NOT NULL UNIQUE,
    barrel_code text NOT NULL,
    comparison text NOT NULL CHECK (comparison IN ('lead', 'tie', 'dry')),
    stronger_seam text,
    dispatch_seam text,
    dispatch_reason text CHECK (dispatch_reason IN ('heavier-water', 'easier-on-tie')),
    claimed_by text NOT NULL,
    claimed_at timestamptz NOT NULL DEFAULT now(),
    CHECK ((stronger_seam IS NOT NULL) = (comparison = 'lead')),
    CHECK ((dispatch_seam IS NULL) = (comparison = 'dry')),
    CHECK ((dispatch_reason IS NULL) = (comparison = 'dry'))
);

CREATE TABLE hoop_recheck_candidates (
    test_ref text NOT NULL REFERENCES hoop_rechecks(test_ref),
    seam_tag text NOT NULL,
    barrel_code text NOT NULL,
    ease text NOT NULL CHECK (ease IN ('easy', 'hard')),
    support double precision NOT NULL CHECK (support >= 0),
    PRIMARY KEY (test_ref, seam_tag),
    FOREIGN KEY (barrel_code, seam_tag) REFERENCES barrel_seams(barrel_code, tag)
);
