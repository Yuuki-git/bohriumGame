# Local Bib synchronization helper — BUCT-27

No manuscript body or `.bib` file is supplied in the authoring workspace. This helper audits only literal LaTeX citation keys and BibTeX entry keys from caller-provided text, reporting undefined, unused and duplicate keys. It never performs bibliographic lookup, invents missing entries, renumbers keys or rewrites source. Exact source evidence and the real output contract are required for any actual correction.

Run `PYTHONDONTWRITEBYTECODE=1 python -u -B src/audit_bib.py --input <actual-local-json> [--output <new-report.json>]`. No official case, score, ARM schema or native trace is claimed.
