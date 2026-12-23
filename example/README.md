# What do our LLM calls cost?

Your services post every LLM call they make. This stores them in ClickHouse and shows the spend, live.

You need ClickHouse on port 9000. From this folder:

```sh
blood pkg lock
blood run example.main -- 8080 demo
```

Then open http://localhost:8080. `demo` makes up some traffic. Without it, send your own:

```sh
curl localhost:8080/calls -d '{"team": "search", "model": "large", "input_tokens": 900, "output_tokens": 120, "cost": 0.0225, "ms": 1840}'
```

A list of calls works too. `at` (milliseconds since 1970) and `error` are optional.

To see the batcher at work, stop ClickHouse while it runs. The page says how many calls are waiting, and they go in once ClickHouse is back.

`CH_HOST`, `CH_PORT`, `CH_USER`, `CH_PASSWORD` and `CH_TLS=1` point it at another server. It has no login, so it only listens on localhost.
