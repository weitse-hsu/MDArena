# TODOs

Low-priority items worth revisiting. Not blocking anything; captured with context
so they don't need to be re-investigated from scratch.

## 1. Collapse per-task boilerplate Dockerfiles via `[environment].docker_image`

**Status:** investigated 2026-07-10, not implemented. Low priority - the actual
runtime cost of the current approach is small (measured `environment_setup` for
`tasks/2_conc_diff_sys_traj` was 2.7s in a real Harbor run, once `mdarena:latest`
is cached). This is about reducing file duplication, not speed.

**Background:** 30 of the 31 current tasks have a byte-for-byte identical
4-line `environment/Dockerfile`:

```dockerfile
FROM mdarena:latest
WORKDIR /app
COPY inputs/ /app/inputs/
RUN mkdir -p /app/outputs && chmod -R 777 /app
```

(The one exception is `24_ligand_parameterization_smirnoff_openfe`, which layers
an extra micromamba env for OpenFF/SMIRNOFF on top.)

**What I found:** Harbor's own docs confirm a `[environment].docker_image` field
in `task.toml` that points directly at a pre-built image tag, skipping any
Dockerfile/`docker-compose.yaml` build step for that task entirely. Critically,
Harbor docs state: "If you omit both `environment/Dockerfile` and
`environment/docker-compose.yaml`, any other files in `environment/` are
uploaded into the container workdir when the environment starts." That means
`environment/inputs/` staging - the one thing the boilerplate Dockerfile
actually does beyond `FROM` - has a Dockerfile-free equivalent already built
into Harbor.

So in principle, the ~30 boilerplate tasks could drop their `environment/Dockerfile`
entirely and instead set, in `task.toml`:

```toml
[environment]
docker_image = "mdarena:latest"
```

**What's NOT verified yet, and needs a real experiment before rolling this out:**
- Whether Harbor's auto-upload places `environment/inputs/foo.pdb` at exactly
  `/app/inputs/foo.pdb` (matching what every `instruction.md`/`checks.py`
  currently assumes) or somewhere else relative to the container's workdir.
- Whether `/app/outputs` ends up writable without the boilerplate's explicit
  `mkdir -p /app/outputs && chmod -R 777 /app` step. `mdarena:latest`'s own
  final build step already does `RUN mkdir -p /app && chmod 777 /app`, so `/app`
  itself is already world-writable - `outputs/` may just get created lazily by
  whatever writes the first file there (the agent, or Reward Kit), but this is
  an inference, not something I've confirmed with a real run.
- Whether `docker_image` mode changes anything about how the *verifier* phase
  stages `tests/` into the container (separate from `environment/inputs/`).

**Suggested next step:** pick one simple, low-stakes task (e.g.
`tasks/3_id_bp_resid`), convert it to `docker_image = "mdarena:latest"` with no
`environment/Dockerfile`, and run `harbor run -p tasks/3_id_bp_resid -a oracle`
to confirm inputs/outputs land where expected before converting the rest.

## 2. Bump `schema_version` from `"1.2"` to `"1.3"` in every `task.toml`

**Status:** noted 2026-07-10, not implemented.

All 31 tasks currently pin `schema_version = "1.2"`, uniformly, with zero
variation. Harbor's own current documentation examples use `schema_version =
"1.3"` - meaning every task in this repo is one schema revision behind what
Harbor itself currently documents. This isn't urgent (Harbor almost certainly
still parses 1.2 tasks fine, that's the point of versioning the schema), but
it's worth closing the gap deliberately rather than by accident.

**Before bumping:** check Harbor's changelog/release notes for what actually
changed between schema 1.2 and 1.3 - there may be new required fields, renamed
fields, or changed defaults that `scripts/validate_tasks.py` and/or existing
`task.toml` files would need to account for. Don't just find-and-replace the
version string without confirming nothing else needs to change alongside it.
