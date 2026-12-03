# When something fails

| Failure | What happens | What you do |
|---|---|---|
| `dataown` MCP server not configured or fails to start | No MCP tools | Use the CLI with `--json`; the commands mirror the tools |
| A tool returns `isError` with a reason | Nothing was written for that call | Fix the argument (path inside a root, valid run id) and retry once |
| A tool returns `Error executing tool <name>` | Unexpected crash, logged on the server | Do not loop. Tell the user, then try the CLI equivalent once |
| A file is listed in `quarantined` | Its profiler failed or its result failed checks; the rest of the run completed | Report it. Do not open the raw file to work around it |
| `verify` says `ok: false` | Report altered or sources changed | Do not use the old results; offer a fresh `analyze` |
| Result has `truncated` | Output exceeded 24,000 bytes | Page with `cursor`/`offset`, or narrow (`min_severity`, `max_depth`) |
| `execute_action` refuses: no elicitation | Client cannot ask the human | Tell the user to run `dataown approve` in their terminal |
| A file is quarantined as legacy `.xls` | DataOwn reads `.xlsx` only | Ask the user to save it as `.xlsx` |
| A PDF is flagged as possibly scanned | Little extractable text; OCR is not supported | Say so; do not guess its content |
| `execute_action` refuses: policy | Owner has not enabled actions for that target | Tell the user; never edit the policy file |

CLI equivalents:

```shell
dataown analyze "<folder>" --output-root "<workspace>" --json
dataown verify "<run_dir>" --json
dataown watch "<folder>" --output-root "<workspace>" --interval 60
dataown propose "<run_dir>" --kind export_csv --target "<file>" --finding <id> --json
```
