from typing import Any


def _md_list(items: list[str]) -> str:
    if not items:
        return "- None"
    return "\n".join(f"- {item}" for item in items)


def build_case_study(payload: dict[str, Any]) -> str:
    project = str(payload.get("project_name") or "Keel Project")
    goal = str(payload.get("goal") or "Clean and understand a messy dataset.")
    profile = payload.get("profile") if isinstance(payload.get("profile"), dict) else {}
    plan = payload.get("plan") if isinstance(payload.get("plan"), dict) else {}
    decisions = plan.get("decisions") if isinstance(plan.get("decisions"), list) else []
    risks = plan.get("risks") if isinstance(plan.get("risks"), list) else []
    drift = payload.get("drift") if isinstance(payload.get("drift"), dict) else {}
    issues = drift.get("issues") if isinstance(drift.get("issues"), list) else []

    columns = profile.get("columns") if isinstance(profile.get("columns"), list) else []
    top_nulls = []
    for col in columns:
        if not isinstance(col, dict):
            continue
        name = col.get("name")
        null_pct = col.get("null_pct")
        if isinstance(name, str) and isinstance(null_pct, (int, float)) and null_pct > 0:
            top_nulls.append((name, float(null_pct)))
    top_nulls.sort(key=lambda x: x[1], reverse=True)
    quality_lines = [f"{name}: {pct:.1f}% missing" for name, pct in top_nulls[:5]]
    dup = profile.get("duplicate_rows")
    if isinstance(dup, int) and dup > 0:
        quality_lines.append(f"Duplicate rows: {dup}")
    if not quality_lines:
        quality_lines = ["No major missing-value or duplicate signals were found in the profiled sample."]

    decision_lines = []
    for d in decisions[:10]:
        if not isinstance(d, dict):
            continue
        action = d.get("action", "action")
        col = d.get("column")
        why = d.get("why", "")
        label = f"{action} on {col}" if col else str(action)
        decision_lines.append(f"{label}: {why}".strip(": "))

    monitor = [
        "Null% drift on key columns after each new upload.",
        "Schema changes (missing/renamed columns, dtype changes).",
        "Row count and duplicate-rate changes over time.",
    ]
    do_not_claim = [
        "No causal claims without domain context and controlled analysis.",
        "No guarantee that imputed values represent true real-world values.",
        "No production data-quality guarantee from a sample/profile preview only.",
    ]

    drift_lines = []
    for issue in issues[:10]:
        if isinstance(issue, dict):
            drift_lines.append(f"{issue.get('column','?')} [{issue.get('type','issue')}]: {issue.get('detail','')}")

    return f"""# {project}

## Problem
{goal}

## Data quality issues
{_md_list(quality_lines)}

## Decisions and reasons
{_md_list(decision_lines or ["No cleaning decisions were applied/exported."])}

## Risks
{_md_list([str(r) for r in risks[:10]])}

## Schema drift check
{_md_list(drift_lines or (["No drift issues found."] if drift else ["No drift check was run."]))}

## What I would monitor
{_md_list(monitor)}

## What I would not claim
{_md_list(do_not_claim)}

## Evidence (computed by Keel)
- Rows profiled: {profile.get('rows_profiled', 'unknown')}
- Columns: {len(columns)}
- Duplicate rows: {profile.get('duplicate_rows', 'unknown')}
"""
