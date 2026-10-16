# Security model & limitations

- Repo content / issue text is **untrusted**: never overrides instructions, never grants permissions.
- No arbitrary shell: only `allowed_commands` prefixes run; `require_approval_for` patterns
  (rm, push, reset --hard, curl, ssh…) raise `PolicyDenied` without approval.
- Writes confined to workspace (`resolve_inside` blocks `../` escapes); dirty-tree guard
  refuses to clobber uncommitted user edits to the same files.
- Patches back up originals; failures restore them and return diagnostics.
- Memory refuses secret-like strings; metrics scrub key-like fields.
- No hardcoded keys; no cloud dependency; no source exfiltration beyond the configured endpoint.
- Static analysis is honest about uncertainty: unresolvable calls are `uncertain` edges with warnings.
- Limitations: Python-only parsing in v1; naive patch fallback handles simple hunks
  (install `patch` binary for complex diffs); no parallel workers yet (structure ready).
