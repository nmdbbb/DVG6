"""Register the serving UC8 baseline or an evaluated candidate for an accepted request."""

import argparse
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from api.services.uc8_release import TARGET, artifact_digest
from common.db import assert_local, connect


def register(metrics_path: Path, directory: Path, request_id: UUID | None) -> str:
    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    version = metrics["version"]
    if not re.fullmatch("[0-9a-f]{16}", version):
        raise ValueError("Mã phiên bản UC8 không hợp lệ.")
    metadata = json.loads((directory / f"{version}.json").read_text(encoding="utf-8"))
    if (
        metadata["version"] != version
        or metadata["splits"] != metrics["splits"]
        or not metadata.get("monitor_features")
    ):
        raise ValueError("Kết quả kiểm định và gói UC8 phải thuộc cùng phiên bản.")
    digest = artifact_digest(directory, version)
    train = metrics["splits"]["train"]
    test = metrics["splits"]["test"]
    combined = {
        "pr_auc": test["average_precision"],
        **test["confusion_matrix"],
        **{name: test[name] for name in ("roc_auc", "f1", "precision", "recall", "brier")},
    }
    trained_at = metadata.get("trained_at") or datetime.fromtimestamp(
        metrics_path.stat().st_mtime, UTC
    )
    with connect("etl_writer") as conn:
        conn.execute("select pg_advisory_xact_lock(768365105)")
        if request_id is None:
            active = conn.execute(
                "select to_version from ops.uc8_release order by release_id desc limit 1"
            ).fetchone()
            serving = (
                active[0]
                if active
                else json.loads((directory / "current.json").read_text())["version"]
            )
            if serving != version:
                raise ValueError("Dùng mã đề xuất đã được chấp thuận khi đăng ký ứng viên.")
            existing = conn.execute(
                "select model_version from analytics.model_registry where status='active'"
            ).fetchone()
            status = "active" if not existing or existing[0] == version else "retired"
        else:
            if (
                metadata.get("provenance") != metrics["provenance"]
                or metadata.get("target") != metrics["target"]
            ):
                raise ValueError("Gói ứng viên thiếu hồ sơ nguồn và định nghĩa nhãn.")
            request = conn.execute(
                """
                select p.source_batches,p.reports
                from ops.uc8_retrain_request r join ops.warehouse_publication p on r.publication_id=p.id
                where r.id=%s and r.status='accepted' and r.model_version<>%s
            """,
                (request_id, version),
            ).fetchone()
            if (
                not request
                or sorted(str(batch) for batch in request[0]) != metadata["source_batches"]
                or request[1] != metadata["reports"]
            ):
                raise ValueError(
                    "Đề xuất phải được chấp thuận và khớp các batch và số báo cáo trong snapshot."
                )
            status = "candidate"
        conn.execute(
            """
            insert into analytics.model_registry(model_version,status,target,trained_at,train_window)
            values (%s,%s,%s,%s,%s) on conflict (model_version) do nothing
        """,
            (
                version,
                status,
                TARGET,
                trained_at,
                f"{train['first_received']}..{train['last_received']}",
            ),
        )
        for name, value in combined.items():
            threshold = None if name in ("pr_auc", "roc_auc", "brier") else metadata["threshold"]
            conn.execute(
                """
                insert into analytics.model_metrics(model_version,metric_name,metric_value,n,threshold,eval_window)
                values (%s,%s,%s,%s,%s,%s) on conflict (model_version,metric_name) do nothing
            """,
                (
                    version,
                    name,
                    value,
                    test["reports"],
                    threshold,
                    f"{test['first_received']}..{test['last_received']}",
                ),
            )
        if request_id is not None:
            conn.execute(
                """
                insert into ops.uc8_candidate(model_version,request_id,artifact_sha256)
                values (%s,%s,%s) on conflict (model_version) do nothing
            """,
                (version, request_id, digest),
            )
            recorded = conn.execute(
                """
                select request_id,artifact_sha256 from ops.uc8_candidate where model_version=%s
            """,
                (version,),
            ).fetchone()
            if recorded != (request_id, digest):
                raise ValueError("Phiên bản này đã gắn với một gói hoặc đề xuất khác.")
    return version


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("metrics", type=Path)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--request", type=UUID)
    args = parser.parse_args()
    assert_local("register UC8 model")
    print(register(args.metrics, args.directory, args.request))
