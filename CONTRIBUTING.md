# Contributing to `rahuljaiswal11-max`

Thank you for contributing to this developer dashboard!

## Workflow

1. **Fork & Clone** the repository:
   ```bash
   git clone https://github.com/<your-username>/rahuljaiswal11-max.git
   cd rahuljaiswal11-max
   ```
2. **Create a Branch** using a clear prefix:
   - `feat/<short-name>` — new SVG visuals, dashboard modules, or automation features
   - `fix/<short-name>` — bug fixes in telemetry fetching, deduplication, or SVG layout
   - `docs/<short-name>` — documentation, roadmap, or README copy updates
   - `chore/<short-name>` — GitHub Actions or repository maintenance
3. **Follow Conventional Commits**:
   - Examples: `feat(svg): refine radar sweep animation`, `fix(stats): handle missing README difficulty badge`
4. **Validate Locally** before opening a Pull Request:
   ```bash
   python3 -m py_compile scripts/update_readme.py
   python3 scripts/update_readme.py --offline
   python3 scripts/update_readme.py --validate-only
   ```
5. **Open a Pull Request** targeting `main` and complete the PR checklist.

## Design Guidelines

- Keep all SVG assets adaptive for **both** GitHub Dark (`#09090B` / `#0D1117`) and Light (`#FFFFFF` / `#F8FAFC`) modes.
- Accent palette: Electric Blue (`#38BDF8`), Cyan (`#22D3EE`), Muted Violet (`#818CF8`).
- Never fabricate metrics, streaks, stars, or problem counts — everything must derive from live GitHub API data or committed repo files.
- Keep `scripts/update_readme.py` zero-dependency (Python 3 standard library only).
