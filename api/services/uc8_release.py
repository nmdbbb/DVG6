"""Compare UC8 holdouts before an explicit, audited release."""

import hashlib
from pathlib import Path

TARGET = "UC8 · Có cờ kết cục nghiêm trọng trong báo cáo VAERS"


def artifact_digest(directory: Path, version: str) -> str:
    digest = hashlib.sha256()
    for suffix in (".json", ".npz"):
        with (directory / f"{version}{suffix}").open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
    return digest.hexdigest()


def same_holdout(current, candidate) -> bool:
    import numpy as np

    if current.metadata["outcomes"] != candidate.metadata["outcomes"]:
        return False
    for key in ("first_received", "last_received"):
        if current.metadata["splits"]["test"][key] != candidate.metadata["splits"]["test"][key]:
            return False
    test = current.metadata["splits"]["test"]

    def cohort(artifact):
        days = artifact.arrays["day"]
        active = (days >= np.datetime64(test["first_received"])) & (
            days <= np.datetime64(test["last_received"])
        )
        return artifact.keys[active], days[active], artifact.arrays["outcome_mask"][active]

    return all(
        np.array_equal(left, right)
        for left, right in zip(cohort(current), cohort(candidate), strict=True)
    )
