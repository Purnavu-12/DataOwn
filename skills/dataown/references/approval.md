# Irreversible actions and approval

DataOwn's analysis only ever writes inside `Report-DataOwn/`. These actions leave
it and cannot be taken back:

| Kind | Effect |
|---|---|
| `export_csv` | Creates a new CSV of selected findings outside DataOwn. Refuses to overwrite. |
| `sqlite_apply` | Inserts selected findings into table `escalations` of the user's SQLite database. A backup goes into the run annex first. |

## What you, the agent, do

1. Only when the user asks for one: `propose_action(run_id, kind, finding_ids, target)`
   or `dataown propose "<run_dir>" --kind ... --target ... --finding <id> --json`.
2. Tell the user the proposal id, the effect and the row count. Stop.
3. Never run `dataown approve`. Never fill in an approval form yourself.

## Where it pauses for the human

1. **Owner policy.** `~/.dataown/policy.toml` must set `actions.enabled = true` and list the
   target under `allowed_targets`. Otherwise every action is refused. DataOwn never writes
   this file.
2. **Freshness.** The run is re-verified at execution time; a changed source or report
   refuses the action.
3. **Human confirmation.** Either:
   - `dataown approve "<run_dir>" <proposal_id>` in the human's own terminal. It refuses to run
     without an interactive terminal and requires typing the random code it shows; or
   - MCP `execute_action`, marked destructive so the client asks for tool approval, which then
     shows the human an elicitation form asking for the same code. Clients without elicitation
     are refused.
4. **Record.** Executions, rejections and refusals are appended to the run annex
   (hash-chained) and to memory. A rejected action is flagged `previously_rejected` the next
   time it is proposed, and MCP refuses to execute it.
