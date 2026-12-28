# quakewatch
Resilient async Python data pipeline (CLI + local web dashboard) that fetches live USGS earthquake feeds, retries transient errors with exponential backoff, validates records individually with Pydantic, and exports Markdown/CSV reports with automated CI testing.
Data source: the USGS earthquake GeoJSON feed (no API key needed).

## Usage
```bash
python -m venv .venv
source .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
quakewatch --window day --output report.md
quakewatch --gui                  # launch local web dashboard (http://127.0.0.1:8765)
pytest
```

## Design decisions
- Retries 429, 5xx and network errors with exponential backoff, honouring `Retry-After` in seconds (capped at 60).
- Validates records one at a time, so a bad record is counted and skipped.
- Optional local web dashboard (`quakewatch --gui`) uses only the Python standard library and displays all valid records with live search, magnitude/time filters, saved preferences, and Markdown/CSV export.
- Tests use `httpx.MockTransport` and never call the live API.
