"""Safe Key Rotation & Partial-Migration Recovery without Corrupting Existing Records."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from kms.base import BaseKMS, WrappedDEK


class DEKRotationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rotated_users: list[str]
    skipped_users: list[str]
    failed_users: list[str]
    target_kek_version: int


def rotate_wrapped_deks(
    kms: BaseKMS,
    wrapped_deks: dict[str, WrappedDEK],
    fail_on_user: str | None = None,
) -> tuple[dict[str, WrappedDEK], DEKRotationResult]:
    """Re-wrap DEKs to the active KEK version; supports partial migration recovery on retry."""
    target_ver = kms.current_kek_version()
    updated = dict(wrapped_deks)
    rotated, skipped, failed = [], [], []

    for uid, w in wrapped_deks.items():
        if w.status == "REVOKED":
            skipped.append(uid)
            continue
        if w.kek_version == target_ver:
            skipped.append(uid)
            continue
        try:
            if fail_on_user == uid:
                raise RuntimeError(f"Simulated partial rotation failure for {uid}")
            plaintext_dek = kms.unwrap_dek(w)
            new_w = kms.wrap_dek(uid, plaintext_dek)
            updated[uid] = new_w
            rotated.append(uid)
        except Exception:
            failed.append(uid)

    return updated, DEKRotationResult(
        rotated_users=rotated,
        skipped_users=skipped,
        failed_users=failed,
        target_kek_version=target_ver,
    )
