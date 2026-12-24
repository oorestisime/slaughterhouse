[← Slaughterhouse](../README.md)

# Connections

```sh
slaughter --url "clickhouse://me@abc.clickhouse.cloud/shop"
slaughter --host db.local:9000 -u me -d shop
```

The environment works too: `CLICKHOUSE_URL`, or `CLICKHOUSE_HOST`, `CLICKHOUSE_PORT`, `CLICKHOUSE_USER`, `CLICKHOUSE_PASSWORD` and `CLICKHOUSE_DATABASE`. Keep the password there, as other users of the computer can read command lines. TLS is on for port 9440 and ClickHouse Cloud, or with `--tls`.

## Saved connections

Give a server a name in `~/.config/slaughter/connections.toml`, and what queries on it may do:

```toml
[prod]
url = "clickhouse://watcher@abc.eu-west-1.aws.clickhouse.cloud:9440/shop"
password_command = "op read op://ops/clickhouse/password"
read_only = true
max_memory = "2GB"
max_time = "30s"
max_rows_read = 1_000_000_000
```

```sh
slaughter prod                      # the prompt, which says prod (read-only)
slaughter prod "SELECT 1"
slaughter prod top
slaughter connections               # what there is
```

ClickHouse enforces the limits, for every query. With `read_only`, nothing in the SQL or `--set` can change them, and `SET` takes only a `ROLE` or `param_` values. **Without `read_only`, a query can raise them**, with `SET` or `SETTINGS`. A misspelt key or a value that makes no sense is an error, and so is a file that others can change, so a limit is never off by accident.

This guards against mistakes. Someone who can read the file or run the command can also connect without it, so for people and agents you do not trust, set the same limits on the user in ClickHouse.

<details>
<summary>All the keys</summary>

| Key | |
| --- | --- |
| `url`, or `host`, `port`, `user`, `database`, `tls` | where to connect and as whom |
| `http_port`, `ca` | as `--http-port` and `--ca` |
| `password_command` | a shell command that prints the password |
| `password` | the password itself; then the file has to be yours alone, with `chmod 600` |
| `read_only` | nothing that writes, no change of settings in SQL, no `KILL` or `BACKUP` |
| `max_memory` | `"500MB"`, `"2GB"` |
| `max_time` | `"30s"`, `"5m"`, `"1h"` |
| `max_rows_read` | how many rows a query may read |

</details>

<details>
<summary>Good to know</summary>

- A saved connection takes nothing from the `CLICKHOUSE_*` variables. `-d` and the like still work; `--host`, `--port`, `--user` and `--url` do not go with it.
- `SLAUGHTER_CONNECTIONS` names another file for saved connections.
- `password_command` can ask you for something in the terminal. It does not get what you pipe into `slaughter`.
- A user with `readonly = 1` in ClickHouse cannot be sent limits, and one with `readonly = 2` can change them in SQL also on a `read_only` connection. `slaughter` then stops and says so: set the limits on the user instead. `read_only` alone works with both.
- On a `read_only` connection, SQL with `= DEFAULT` for a setting is refused, as ClickHouse would let it turn `readonly` off. If your query looks for such a text, pass that with `--param`.
- Rows that you insert from a file or pipe do not count for `max_time` and `max_rows_read`.

</details>
