# Milestone 1 agent definitions

Mihir supervised the GPT-6 coordinator. Four independent Codex CLI 0.177.1 sessions used gpt-6.3-astra. Each received the authentication contract or a selected source snapshot. Each was instructed to treat material as data, report injection and avoid tools. Only the coordinator applied selected output after inspection. The earlier built-in GPT-6 agents were recording probes only.

| Role and assigned output | Recorded session |
| --- | --- |
| Authentication engineer. Implement the Flask factory, account protocol, routes, templates and responsive CSS. | [Authentication](../transcripts/mihirgan06/codex/01a27cc7-aa03-7cd3-9ea0-7538905807db--feat-mihir-auth.jsonl) |
| Test engineer. Independently exercise the contract through pytest, including real hashes and two synthetic users. | [Testing](../transcripts/mihirgan06/codex/01a27cc7-b0d1-70a0-b772-04a4349ad86d--feat-mihir-auth.jsonl) |
| Web deployment engineer. Prepare the web Dockerfile, build exclusions and dedicated workflow. | [Deployment](../transcripts/mihirgan06/codex/01a27cc7-af08-7eb1-9733-10aaa056944d--feat-mihir-auth.jsonl) |
| Read-only reviewer. Independently critique supplied code, tests, session lifecycle, continuation and deployment safety. | [Review](../transcripts/mihirgan06/codex/01a27cca-480f-79b2-b7c4-cc4bda678c82--feat-mihir-auth.jsonl) |

Agent CLI configuration applied per invocation, without editing shared settings

```text
-c 'default_permissions="rib"'
-c 'permissions.rib.filesystem={":minimal"="read",":workspace_roots"={".git"="deny","**/.env*"="deny","**/*.pem"="deny"}}'
--disable apps --disable shell_tool --disable unified_exec -c 'web_search="disabled"'
```

A preliminary probe with shell enabled was denied reads of README.md and .git/HEAD and a disposable workspace write. The four workers also had shell disabled. Trusted CLI output capture wrote temporary proposals outside the project. Instructor hooks recorded the sessions independently. These restrictions apply to the CLI workers only. The parent session retains its separate managed sandbox.

Run from the project root with Python 3.12 and web/requirements-dev.txt installed

```sh
python -m black --check web
python -m pylint --recursive=y web
python -m coverage run --source=web --omit='*/tests/*' -m pytest web
python -m coverage report --fail-under=80
python -m coverage report --include='web/auth.py' --fail-under=90
```

## December 15 follow-up

The [final defensive reviewer](../transcripts/mihirgan06/codex/01a27ce8-b213-75f3-9fd7-485fd24dbc42--feat-mihir-auth.jsonl) used the same gpt-6.3-astra CLI settings. Its assignment was to critique authentication failures, invitation handling, deployment safety and test gaps from a supplied snapshot. All five independent CLI transcripts show the read-only sandbox, the expected model and zero tool calls. This verification does not establish a repository-wide restriction for the parent or teammates.

To reproduce a review, start in the trusted repository with the official hooks approved. Run `codex exec` with the flags above and a final `-` argument. Supply the review brief and selected web source, templates, tests, Dockerfile and web workflow on standard input. Exclude credentials and unrelated files. The reviewer returns text only. Verify the new official transcript and metadata before relying on the result.
