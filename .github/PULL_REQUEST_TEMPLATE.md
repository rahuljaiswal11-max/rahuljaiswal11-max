## Summary
Briefly describe the changes and why they are needed.

## Type of Change
- [ ] `feat`: New visual, dashboard section, or automation feature
- [ ] `fix`: Bug fix, SVG alignment fix, or telemetry calculation fix
- [ ] `docs`: README, roadmap, or template update
- [ ] `chore`: CI/CD workflow or maintenance

## Checklist
- [ ] All SVGs pass strict XML validation (`python3 scripts/update_readme.py --validate-only`)
- [ ] Both **Dark** and **Light** theme variants updated consistently
- [ ] No fabricated metrics or broken relative links
- [ ] Python script uses only the standard library (`python3 -m py_compile scripts/update_readme.py`)
