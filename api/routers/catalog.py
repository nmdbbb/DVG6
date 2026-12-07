"""Data dictionary sinh từ COMMENT ON trong Postgres (migration + persist_docs của dbt).

Chỉ đọc pg_catalog (metadata) và meta.*_profile; không SELECT dữ liệu của raw/staging/core.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import Connection, text

from api.deps import CATALOG_SCHEMAS, get_conn, require_role
from api.schemas.catalog import Column, Table
from api.schemas.common import Envelope, envelope
from common.ci_fixture import CI_FIXTURE_TABLES, is_ci_fixture

router = APIRouter(
    prefix="/catalog", tags=["catalog"], dependencies=[Depends(require_role("admin"))]
)

LATEST_TABLE_PROFILE = """
    select * from meta.table_profile
    where run_id = (select run_id from meta.table_profile order by profiled_at desc limit 1)
"""


def _manifest_relation(node: dict) -> tuple[str, str] | None:
    relation = node.get("relation_name")
    if relation:
        parts = [part.strip().strip('"') for part in relation.split(".")]
        if len(parts) >= 2:
            return parts[-2], parts[-1]
    schema = node.get("schema")
    identifier = node.get("alias") or node.get("identifier") or node.get("name")
    return (schema, identifier) if schema and identifier else None


def _lineage_node(node_id: str, node: dict) -> dict:
    relation = _manifest_relation(node)
    schema, name = relation if relation else (node.get("schema"), node.get("name"))
    return {
        "unique_id": node_id,
        "name": f"{schema}.{name}" if schema and name else node.get("name", node_id),
        "schema_name": schema,
        "table_name": name,
        "resource_type": node.get("resource_type", "source"),
        "description": node.get("description"),
    }


@router.get("/tables", response_model=Envelope[list[Table]])
def tables(
    schema: str | None = Query(None, description="raw | staging | core | analytics | meta"),
    conn: Connection = Depends(get_conn),
):
    rows = (
        conn.execute(
            text(
                f"""
            with p as ({LATEST_TABLE_PROFILE})
            select n.nspname as schema_name, c.relname as table_name,
                   case c.relkind when 'v' then 'view' when 'm' then 'materialized view'
                                  else 'table' end as kind,
                   obj_description(c.oid, 'pg_class') as comment,
                   (select count(*) from pg_attribute a
                    where a.attrelid = c.oid and a.attnum > 0 and not a.attisdropped) as column_count,
                   p.row_count, p.profiled_at
            from pg_class c
            join pg_namespace n on n.oid = c.relnamespace
            left join p on p.schema_name = n.nspname and p.table_name = c.relname
            where n.nspname = any(:schemas)
              and c.relkind in ('r', 'v', 'm', 'p')
              and (cast(:schema as text) is null or n.nspname = :schema)
              and n.nspname || '.' || c.relname <> all(:hidden)
            order by array_position(cast(:schemas as text[]), n.nspname::text), c.relname
            """
            ),
            {
                "schemas": list(CATALOG_SCHEMAS),
                "schema": schema,
                "hidden": sorted(CI_FIXTURE_TABLES),
            },
        )
        .mappings()
        .all()
    )
    as_of = max((r["profiled_at"] for r in rows if r["profiled_at"]), default=None)
    return envelope([dict(r) for r in rows], "pg_catalog, meta.table_profile", as_of)


@router.get("/tables/{name}/columns", response_model=Envelope[list[Column]])
def columns(name: str, conn: Connection = Depends(get_conn)):
    """`name` dạng `schema.table`, ví dụ `core.fct_report`."""
    schema, _, table = name.partition(".")
    if schema not in CATALOG_SCHEMAS or not table or is_ci_fixture(schema, table):
        raise HTTPException(404, f"Không có bảng {name}")

    rows = (
        conn.execute(
            text(
                """
            with cp as (
                select * from meta.column_profile
                where schema_name = :schema and table_name = :table
                  and run_id = (select run_id from meta.column_profile
                                where schema_name = :schema and table_name = :table
                                order by profiled_at desc limit 1)
            )
            select a.attnum as position, a.attname as column_name,
                   format_type(a.atttypid, a.atttypmod) as data_type,
                   not a.attnotnull as nullable,
                   coalesce(keys.key_types, array[]::text[]) as key_types,
                   col_description(c.oid, a.attnum) as comment,
                   cp.null_count, cp.null_rate, cp.profiled_at
            from pg_class c
            join pg_namespace n on n.oid = c.relnamespace
            join pg_attribute a on a.attrelid = c.oid and a.attnum > 0 and not a.attisdropped
            left join cp on cp.column_name = a.attname
            left join lateral (
                select array_agg(distinct case con.contype
                    when 'p' then 'Primary key'
                    when 'f' then 'Foreign key'
                    when 'u' then 'Unique'
                end) as key_types
                from pg_constraint con
                where con.conrelid = c.oid
                  and a.attnum = any(con.conkey)
                  and con.contype in ('p', 'f', 'u')
            ) keys on true
            where n.nspname = :schema and c.relname = :table and c.relkind in ('r', 'v', 'm', 'p')
            order by a.attnum
            """
            ),
            {"schema": schema, "table": table},
        )
        .mappings()
        .all()
    )
    if not rows:
        raise HTTPException(404, f"Không có bảng {name}")
    as_of = next((r["profiled_at"] for r in rows if r["profiled_at"]), None)
    return envelope([dict(r) for r in rows], "pg_catalog, meta.column_profile", as_of)


@router.get("/tables/{name}/lineage")
def lineage(name: str):
    """Return direct dbt upstream/downstream dependencies from the latest manifest artifact."""
    schema, _, table = name.partition(".")
    if schema not in CATALOG_SCHEMAS or not table or is_ci_fixture(schema, table):
        raise HTTPException(404, f"Không có bảng {name}")

    default_project_dir = Path(__file__).resolve().parents[2] / "transform"
    project_dir = Path(os.environ.get("DBT_PROJECT_DIR", str(default_project_dir)))
    manifest_path = project_dir / "target" / "manifest.json"
    if not manifest_path.is_file():
        return envelope(
            {
                "available": False,
                "reason": "Chưa có manifest dbt. Hãy chạy transform để tạo metadata lineage.",
                "upstream": [],
                "downstream": [],
            },
            "dbt target/manifest.json",
        )
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return envelope(
            {
                "available": False,
                "reason": f"Không đọc được manifest dbt: {exc}",
                "upstream": [],
                "downstream": [],
            },
            "dbt target/manifest.json",
        )

    nodes = {**manifest.get("nodes", {}), **manifest.get("sources", {})}
    selected_ids = {
        node_id for node_id, node in nodes.items() if _manifest_relation(node) == (schema, table)
    }
    if not selected_ids:
        return envelope(
            {
                "available": False,
                "reason": "Không tìm thấy bảng này trong manifest dbt.",
                "upstream": [],
                "downstream": [],
            },
            "dbt target/manifest.json",
        )

    data_node_types = {"model", "source", "seed", "snapshot"}
    parent_ids = {
        parent_id
        for node_id in selected_ids
        for parent_id in nodes[node_id].get("depends_on", {}).get("nodes", [])
        if parent_id in nodes and nodes[parent_id].get("resource_type") in data_node_types
    }
    downstream_ids = {
        node_id
        for node_id, node in nodes.items()
        if node.get("resource_type") in data_node_types
        if set(node.get("depends_on", {}).get("nodes", [])) & selected_ids
    }
    upstream = [
        _lineage_node(node_id, nodes[node_id]) for node_id in sorted(parent_ids) if node_id in nodes
    ]
    downstream = [_lineage_node(node_id, nodes[node_id]) for node_id in sorted(downstream_ids)]
    metadata = manifest.get("metadata", {})
    return envelope(
        {
            "available": True,
            "reason": None,
            "current": {"schema_name": schema, "table_name": table},
            "upstream": upstream,
            "downstream": downstream,
            "generated_at": metadata.get("generated_at"),
        },
        "dbt target/manifest.json",
        metadata.get("generated_at"),
    )
