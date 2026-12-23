#!/bin/sh
# Builds the tools the other scripts use into bin/.
cd "$(dirname "$0")/.." && mkdir -p bin && blood build dev.main -o bin/slaughter && blood build dev.bench.main -o bin/bench-blood && blood build dev.load.main -o bin/load
