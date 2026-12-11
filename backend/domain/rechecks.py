"""Hoop-opening recheck: weigh sealed water traces between two covered seams."""

from math import exp, fsum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from core.errors import DomainError
from domain.barrels import seams
from domain.drops import points
from domain.kernel import BANDWIDTH_DEG
from domain.soaks import soak


class RecheckCandidate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    seam_tag: str = Field(pattern=r"^[A-Z][A-Z0-9-]{1,19}$")
    ease: Literal["easy", "hard"]


class RecheckClaim(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    claim_ref: str = Field(pattern=r"^[A-Z][A-Z0-9-]{2,29}$")
    candidates: list[RecheckCandidate] = Field(min_length=2, max_length=2)

    @model_validator(mode="after")
    def two_distinct_seams(self):
        if self.candidates[0].seam_tag == self.candidates[1].seam_tag:
            raise ValueError("A recheck weighs two distinct covered seams")
        return self


def water_support(angle, observations):
    """Kernel-weighted water volume pointing at a seam angle, in mL."""
    return fsum(
        weight
        * sum(
            exp(-0.5 * ((angle - sample + shift) / BANDWIDTH_DEG) ** 2)
            for shift in (-360, 0, 360)
        )
        for sample, weight in observations
    )


def weigh(candidates, observations):
    """Compare both candidates; return (comparison, stronger, dispatch, reason, supports)."""
    supports = [water_support(angle, observations) for angle, _ in candidates]
    if fsum(weight for _, weight in observations) <= 0:
        return "dry", None, None, None, supports
    first, second = supports
    if first != second:
        stronger = 0 if first > second else 1
        return "lead", stronger, stronger, "heavier-water", supports
    easier = min(
        range(len(candidates)),
        key=lambda i: (candidates[i][1] != "easy", candidates[i][0]),
    )
    return "tie", None, easier, "easier-on-tie", supports


def compose(row, candidates):
    dispatch = None
    if row["dispatch_seam"] is not None:
        dispatch = {"seam_tag": row["dispatch_seam"], "reason": row["dispatch_reason"]}
    return {
        "test_ref": row["test_ref"],
        "barrel_code": row["barrel_code"],
        "claim_ref": row["claim_ref"],
        "comparison": row["comparison"],
        "stronger_seam": row["stronger_seam"],
        "candidates": candidates,
        "dispatch": dispatch,
        "claimed_by": row["claimed_by"],
        "claimed_at": row["claimed_at"],
    }


def detail(conn, ref):
    row = conn.execute(
        "SELECT * FROM hoop_rechecks WHERE test_ref=%s", (ref,)
    ).fetchone()
    if row is None:
        raise DomainError(404, "No hoop recheck recorded for this ring soak")
    candidates = conn.execute(
        """SELECT c.seam_tag,b.angle_deg,c.ease,c.support
           FROM hoop_recheck_candidates c
           JOIN barrel_seams b ON (c.barrel_code,c.seam_tag)=(b.barrel_code,b.tag)
           WHERE c.test_ref=%s ORDER BY b.angle_deg,c.seam_tag""",
        (ref,),
    ).fetchall()
    return compose(row, candidates)


def replay(conn, ref, form):
    existing = detail(conn, ref)
    stored = {(item["seam_tag"], item["ease"]) for item in existing["candidates"]}
    requested = {(item.seam_tag, item.ease) for item in form.candidates}
    if stored != requested:
        raise DomainError(409, "A different recheck claim already holds this soak")
    return existing, False


def claim(conn, ref, form, actor):
    trial = soak(conn, ref, lock=True)
    if trial["phase"] != "sealed":
        raise DomainError(409, "Hoop recheck weighs a sealed ring soak")
    code = trial["barrel_code"]
    marks = {row["tag"]: float(row["angle_deg"]) for row in seams(conn, code)}
    for candidate in form.candidates:
        if candidate.seam_tag not in marks:
            raise DomainError(409, "A candidate seam is not mapped on the datum ring")
    ordered = sorted(
        form.candidates, key=lambda item: (marks[item.seam_tag], item.seam_tag)
    )
    angled = [(marks[item.seam_tag], item.ease) for item in ordered]
    observations = [
        (float(row["angle_deg"]), float(row["recovered_ml"]))
        for row in points(conn, ref)
    ]
    comparison, stronger, dispatched, reason, supports = weigh(angled, observations)
    inserted = conn.execute(
        """INSERT INTO hoop_rechecks
           (test_ref,claim_ref,barrel_code,comparison,stronger_seam,dispatch_seam,dispatch_reason,claimed_by)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
           ON CONFLICT (test_ref) DO NOTHING RETURNING *""",
        (
            ref,
            form.claim_ref,
            code,
            comparison,
            ordered[stronger].seam_tag if stronger is not None else None,
            ordered[dispatched].seam_tag if dispatched is not None else None,
            reason,
            actor,
        ),
    ).fetchone()
    if inserted is None:
        return replay(conn, ref, form)
    with conn.cursor() as cursor:
        cursor.executemany(
            """INSERT INTO hoop_recheck_candidates (test_ref,seam_tag,barrel_code,ease,support)
               VALUES (%s,%s,%s,%s,%s)""",
            [
                (ref, item.seam_tag, code, item.ease, supports[index])
                for index, item in enumerate(ordered)
            ],
        )
    candidates = [
        {
            "seam_tag": item.seam_tag,
            "angle_deg": marks[item.seam_tag],
            "ease": item.ease,
            "support": supports[index],
        }
        for index, item in enumerate(ordered)
    ]
    return compose(inserted, candidates), True
