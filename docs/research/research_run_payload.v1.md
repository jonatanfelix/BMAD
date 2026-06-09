# BMAD Research Ingest Payload Contract (v1)

This document defines the contract between OpenClaw research output and BMAD research governance ingest.

## Files

- Schema: `docs/research/research_run_payload.v1.schema.json`
- Example payload: `docs/research/research_run_payload.v1.example.json`
- Sample dataset artifacts:
  - `docs/research/sample_data/summary.json`
  - `docs/research/sample_data/features.parquet`

## CLI Usage

Ingest from file:

```powershell
python D:\BMAD\bmad_cli.py research ingest --payload_file D:\BMAD\docs\research\research_run_payload.v1.example.json
```

Ingest from inline JSON:

```powershell
python D:\BMAD\bmad_cli.py research ingest --payload_json "{...}"
```

Explicit override for locked proposals (`APPROVED`/`APPLIED`):

```powershell
python D:\BMAD\bmad_cli.py research ingest --payload_file D:\path\payload.json --force_update
```

## Idempotency Rules

- Natural key: `research_run_id`
- If run file exists and hash is identical:
  - ingest returns `status = ALREADY_INGESTED`
  - exit code remains success
- If run file exists and hash differs:
  - ingest is blocked
  - caller must use a new `research_run_id`

## Quality Gate Semantics

Per proposal, governance computes status from sample/confidence thresholds:

- `sample_size < min_samples` OR `confidence < min_confidence` => `DRAFT`
- Otherwise => `PENDING_APPROVAL`

When `PENDING_APPROVAL` is created, Telegram summary notification is sent according to governance Telegram settings (fail-open behavior).

## **NO AUTO-APPLY**

Research ingest only creates/updates proposals.

- Ingest does **not** apply configuration changes.
- Apply is blocked unless proposal status is `APPROVED`.
- Apply is an explicit separate action (`research apply <proposal_id>`).

## Allowed vs Blocked Change Paths

`changes[]` is validated against governance allowlist/blocked-path rules during ingest.

Typical allowed prefixes:

- `config/app_config.yaml:settings.smart_v2.`
- `config/app_config.yaml:settings.hook_policy.`
- `config/app_config.yaml:settings.upload_gate.`
- `config/niches_indonesia.yaml:<niche>.`

Typical blocked prefixes:

- `config/app_config.yaml:telegram.`
- `config/app_config.yaml:paths.`
- `config/app_config.yaml:youtube.credentials_path`
- `config/app_config.yaml:youtube.client_secret_path`
- `config/app_config.yaml:youtube.upload_schedule.`
- `config/app_config.yaml:settings.youtube_autotrigger.`
- `config/app_config.yaml:settings.tiktok_autotrigger.`
- `config/app_config.yaml:settings.research_governance.telegram.`

If any change violates these rules, ingest fails.

## Proposal Lifecycle

- `DRAFT`
- `PENDING_APPROVAL`
- `APPROVED`
- `REJECTED`
- `APPLIED`
- `ROLLED_BACK`
- `EXPIRED`
- `FAILED_APPLY`

## Payload Requirements (v1)

Required root fields:

- `schema_version` must be `research_run_payload.v1`
- `created_at` (ISO datetime string)
- `generated_by` (string OR object `{agent_id, machine_id}`)
- `research_run_id`
- `run_params` (object)
- `dataset_paths` (object map `string -> string`)
- `model_contract` with:
  - `generator`: `{provider, model, tier}`
  - `grader`: `{provider, model, tier}`
- `proposals` (array, min 1)

`changes[]` item format (aligned with governance `_validate_change_item`):

- required: `path` (string)
- optional: `file` (string, default interpreted as `config/app_config.yaml`)
- optional metadata: `from`, `to`

Note: semantic allow/block checks are enforced by runtime governance rules, not only schema shape.
