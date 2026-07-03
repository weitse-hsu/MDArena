# Verifier Notes

The planned process judge uses Codex on a trusted local machine. That currently
depends on making the host Codex subscription auth available to the verifier,
for example by mounting or copying `~/.codex/auth.json` into the verifier
container, or by mounting a `CODEX_HOME` that contains it.

This is a deliberate shortcut for local benchmarking, not a portable Harbor
configuration. Revisit this before running the task in CI, on shared runners, or
on machines where Codex auth should not be exposed to the verifier.
