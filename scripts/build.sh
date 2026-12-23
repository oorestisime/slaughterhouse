#!/bin/sh
# Builds the terminal client, bin/slaughter, and the tools the other scripts use.
cd "$(dirname "$0")/.." && mkdir -p bin && blood build terminal_client.main -o bin/slaughter && blood build dev.main -o bin/dev && blood build dev.bench.main -o bin/bench-blood && blood build dev.load.main -o bin/load
