"""Cross-fit privacy and speaker-coverage review for a dual-chart plan.

A camera uses two independently fitted targets from one batch.  Every selected
fit is checked against the protected seat zones.  The speaker rule is then
evaluated for every cross-camera pairing of the two fits.
"""
from core.errors import DomainError
from domain import calibration, geometry


COVERAGE_THRESHOLD = 0.92
PROTECTED_BASE_PADDING = 0.012
OVERLAP_EPS = 1e-8


def dedupe_ids(values):
    result = []
    for value in values or []:
        if value is not None and value not in result:
            result.append(value)
    return result


def payload_fit_ids(data):
    """Accept the canonical ``fit_ids`` field and common aliases."""
    if isinstance(data, dict):
        values = []
        if data.get("fit") is not None:
            values.append(data["fit"])
        for key in ("fit_ids", "fits"):
            value = data.get(key)
            if isinstance(value, list):
                values.extend(value)
        return dedupe_ids(values)
    return dedupe_ids(getattr(data, "fit_ids", None) or getattr(data, "fits", None) or
                      ([getattr(data, "fit")] if getattr(data, "fit", None) else []))


def stored_fit_ids(crop):
    ids = payload_fit_ids(crop)
    if not ids and isinstance(crop, dict):
        # Compatibility with plans created by the original one-fit API.
        legacy = crop.get("fit")
        if legacy is not None:
            ids = [legacy]
    return ids


def zone_area(zone):
    return max(0.0, (zone["x1"] - zone["x0"]) * (zone["y1"] - zone["y0"]))


def fit_summary(row):
    analysis = row["analysis"] or {}
    return {
        "id": row["id"],
        "board": row["board"],
        "camera": row["camera"],
        "chart_code": row["chart_code"],
        "max_inlier_error": analysis.get("max_inlier_error"),
        "inliers": analysis.get("inliers"),
        "outliers": analysis.get("outliers"),
        "transform": analysis.get("transform"),
    }


def require_fit_set(conn, camera, fit_ids):
    ids = dedupe_ids(fit_ids)
    if not ids:
        raise DomainError(409, f"{camera} must reference at least one completed calibration fit")
    if len(ids) > 2:
        raise DomainError(409, f"{camera} may use at most the two batch target fits")
    rows = []
    boards = set()
    for fit_id in ids:
        row = calibration.fit(conn, fit_id)
        if row["camera"] != camera:
            raise DomainError(409, f"Fit {fit_id} belongs to another camera")
        if row["board"] in boards:
            raise DomainError(409, "The two camera fits must come from distinct target boards")
        boards.add(row["board"])
        rows.append(row)
    return ids, rows


def assess_fit(conn, camera, fit_id, rectangle, zones):
    row = calibration.fit(conn, fit_id)
    if row["camera"] != camera:
        raise DomainError(409, f"Fit {fit_id} belongs to another camera")
    analysis = row["analysis"] or {}
    transform = analysis.get("transform")
    if not transform or len(transform) != 2 or any(len(row_transform) != 3 for row_transform in transform):
        raise DomainError(409, f"Fit {fit_id} has no usable affine transform")

    footprint = geometry.footprint(rectangle, transform)
    protected = []
    speaker_coverage = {}
    for zone in zones:
        area = zone_area(zone)
        if zone["category"] == "no_record":
            padding = PROTECTED_BASE_PADDING + float(analysis.get("max_inlier_error", 0.0) or 0.0)
            inflated = geometry.inflated(zone, padding)
            overlap = geometry.intersection_area(footprint, inflated)
            protected.append({
                "zone": zone["code"],
                "padding": round(padding, 9),
                "overlap_area": overlap,
                "safe": overlap <= OVERLAP_EPS,
            })
        elif zone["category"] == "speaker":
            overlap = geometry.intersection_area(footprint, zone)
            speaker_coverage[zone["code"]] = overlap / area if area > 0 else 0.0

    return {
        "fit": fit_summary(row),
        "footprint": footprint,
        "protected": protected,
        "speaker_coverage": speaker_coverage,
    }


def assess_camera(conn, camera, fit_ids, rectangle, zones):
    ids = dedupe_ids(fit_ids)
    if not ids:
        raise DomainError(409, f"{camera} has no selected calibration fits")
    assessments = [assess_fit(conn, camera, fit_id, rectangle, zones) for fit_id in ids]
    violations = [
        (assessment["fit"]["id"], check)
        for assessment in assessments
        for check in assessment["protected"]
        if not check["safe"]
    ]
    return {
        "camera": camera,
        "rectangle": rectangle,
        "fit_ids": ids,
        "fits": [assessment["fit"] for assessment in assessments],
        "assessments": assessments,
        "violations": violations,
    }


def assert_camera_safe(review):
    for fit_id, check in review["violations"]:
        raise DomainError(
            409,
            f"{review['camera']} fit {fit_id} overlaps protected seat {check['zone']}",
        )


def speaker_matrix(camera_reviews, zone_code):
    """Return all cross-camera fit pairings for one consented speaker seat."""
    ordered = sorted(camera_reviews, key=lambda item: item["camera"])
    if len(ordered) != 2:
        raise DomainError(409, "Both fixed cameras are required for the speaker pairing check")

    left, right = ordered
    combinations = []
    all_passed = True
    for _left_index, left_review in enumerate(left["assessments"]):
        left_ratio = left_review["speaker_coverage"].get(zone_code, 0.0)
        for _right_index, right_review in enumerate(right["assessments"]):
            right_ratio = right_review["speaker_coverage"].get(zone_code, 0.0)
            left_covers = left_ratio >= COVERAGE_THRESHOLD
            right_covers = right_ratio >= COVERAGE_THRESHOLD
            passed = left_covers or right_covers
            all_passed = all_passed and passed
            combinations.append({
                "left_camera": left["camera"],
                "left_fit": left_review["fit"]["id"],
                "left_ratio": round(left_ratio, 9),
                "left_ratio_raw": left_ratio,
                "left_covers": left_covers,
                "right_camera": right["camera"],
                "right_fit": right_review["fit"]["id"],
                "right_ratio": round(right_ratio, 9),
                "right_ratio_raw": right_ratio,
                "right_covers": right_covers,
                "passed": passed,
                "covered_by": (left["camera"] if left_covers else right["camera"] if right_covers else None),
            })

    covering_cameras = []
    for review in ordered:
        ratios = [item["speaker_coverage"].get(zone_code, 0.0) for item in review["assessments"]]
        if ratios and all(ratio >= COVERAGE_THRESHOLD for ratio in ratios):
            covering_cameras.append(review["camera"])

    return {
        "zone": zone_code,
        "required_ratio": COVERAGE_THRESHOLD,
        "combinations": combinations,
        "passed": all_passed,
        "covering_cameras": covering_cameras,
    }


def review_plan(conn, plan, room, frames_by_camera):
    """Run all four-fit safety and combinatorial speaker checks."""
    zones = room["zones"]
    camera_reviews = []
    for crop in sorted(plan["ranges"], key=lambda item: item["camera"]):
        camera = crop["camera"]
        rectangle = crop["rectangle"]
        frame = frames_by_camera.get(camera)
        if frame is None:
            raise DomainError(409, f"Both cameras need an actual witnessed privacy frame; missing {camera}")
        if frame["exact_frame"] != rectangle or not frame["shield_only"]:
            raise DomainError(409, f"{camera} witness must match the exact planned framing and privacy shield")
        review = assess_camera(conn, camera, stored_fit_ids(crop), rectangle, zones)
        assert_camera_safe(review)
        camera_reviews.append(review)

    matrices = []
    allowed_speakers = []
    for zone in zones:
        if zone["category"] != "speaker":
            continue
        matrix = speaker_matrix(camera_reviews, zone["code"])
        matrices.append(matrix)
        if matrix["passed"]:
            allowed_speakers.append(zone["code"])

    if not allowed_speakers:
        raise DomainError(
            409,
            "No consented speaker seat has one covering camera in every fit pairing",
        )

    fit_records = [fit for review in camera_reviews for fit in review["fits"]]
    protected_checks = [
        {"camera": review["camera"], "fit_id": assessment["fit"]["id"], "checks": assessment["protected"]}
        for review in camera_reviews for assessment in review["assessments"]
    ]
    views = []
    witnesses = []
    for review in camera_reviews:
        frame = frames_by_camera[review["camera"]]
        witnesses.append({
            "plan": frame["plan"],
            "camera": frame["camera"],
            "exact_frame": frame["exact_frame"],
            "shield_only": frame["shield_only"],
            "capture_ref": frame["capture_ref"],
            "witnessed_by": frame["witnessed_by"],
        })
        views.append({
            "camera": review["camera"],
            "rectangle": review["rectangle"],
            "fit_ids": review["fit_ids"],
            "fits": review["fits"],
            # Backward-compatible single-fit pointer for older clients.
            "fit": review["fit_ids"][0],
            "boards": [fit["board"] for fit in review["fits"]],
            "board": review["fits"][0]["board"],
            "actual_frame": frame["capture_ref"],
            "witness": witnesses[-1],
        })

    return {
        "defense": plan["defense"],
        "camera_count": len(camera_reviews),
        "fit_count": len(fit_records),
        "fit_ids": [fit["id"] for fit in fit_records],
        "fits": fit_records,
        "witness_count": len(witnesses),
        "witnesses": witnesses,
        "permitted_views": views,
        "covered_speakers": sorted(allowed_speakers),
        "speaker_matrices": matrices,
        "protected_checks": protected_checks,
    }
