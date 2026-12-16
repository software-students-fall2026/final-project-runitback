# Offline web release verification

Compare a synthetic DigitalOcean web deployment summary with independently
chosen release values. The CLI uses only the Python 3 standard library.
It reads one local file, makes no network requests and performs no deployment
or rollback. A pass establishes consistency only. It cannot authenticate the
observations or establish that the supplied known-good commit was healthy.

## Try a release

Run from `tools/web_release` with the included synthetic [example](example.json).

```sh
python3 verify.py example.json --repository example/web --service web \
  --sha aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa \
  --rollback-sha bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
```

Expect `PASS: release evidence matches`. Both SHAs must be 40 hexadecimal
characters, cannot be all zeroes and must differ even when compared
case-insensitively. Image tags
must match the supplied spelling exactly. Use a lowercase Docker Hub
`namespace/name` without a registry host, scheme, tag or digest.

## Summary schema

Supply a **sanitized UTF-8 JSON summary** containing exactly these six
unique fields. Never supply raw DigitalOcean API responses, credentials,
environment files or request headers.

| Field | Required JSON value |
| --- | --- |
| `service` | String matching `--service` exactly, using lowercase letters, digits and internal hyphens |
| `image` | Observed deployed image string `namespace/name:SHA` for the selected target |
| `rollback_image` | Known-good image string using the expected repository and `--rollback-sha` |
| `phase` | String `"ACTIVE"` |
| `status` | Readiness HTTP status as integer `200` |
| `ready` | JSON boolean `true`. Both `1` and `"true"` fail |

## Verify a rollback

Keep both expected SHAs in their original roles. Add `--target rollback`
and use a fresh summary of the restored deployment. This checks the active
image against the known-good SHA and repeats the service, phase and readiness
checks. For a synthetic success case, copy the example and set `image` equal
to `rollback_image`. The unchanged release example fails in rollback mode.

Exit code 0 means a match, 1 means a schema or evidence mismatch, and 2
means invalid arguments or unreadable, malformed or duplicate-key JSON.

## Local checks

With pytest, Black and Pylint available in your Python environment, run

```sh
python3 -m pytest -q test_verify.py
python3 -m black --check verify.py test_verify.py
python3 -m pylint verify.py test_verify.py
```
