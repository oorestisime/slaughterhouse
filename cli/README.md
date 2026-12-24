# slaughter

A ClickHouse client for the terminal, built on [Slaughterhouse](..). [What it does, and why you'd want it](..)

## Install

On Linux, and on Macs with Apple silicon and macOS 15 or newer:

```sh
curl -fsSL https://raw.githubusercontent.com/oorestisime/slaughterhouse/main/install.sh | sh
```

[The script](../install.sh) checks the download and puts one file in `~/.local/bin`, without `sudo`. `slaughter update` gets the newest version later, and `slaughter update 0.8.1` a certain one. The files are also on the [releases page](https://github.com/oorestisime/slaughterhouse/releases/latest).

Or build it with [Blood 0.0.20](https://github.com/anomalyco/blood):

```sh
git clone https://github.com/oorestisime/slaughterhouse && cd slaughterhouse
blood build terminal_client.main -o ~/.local/bin/slaughter
```

## Use

- [Connections](../docs/connections.md): log in, save servers, set limits
- [Queries, inserts and formats](../docs/queries.md), and the prompt
- [Tables and columns](../docs/tables.md), and how two servers differ
- [Watch the server](../docs/top.md): what runs, what ran, what's broken
- [Find the cause](../docs/diagnose.md): `drain` and `autopsy`
- [Agents](../docs/agents.md)
