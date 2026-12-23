#!/bin/sh
# Builds the example against this checkout instead of the published library, into bin/example.
cd "$(dirname "$0")/.." && here=$PWD && dir=.tmp/example && rm -rf $dir && mkdir -p $dir/slaughter $dir/example bin || exit 1
cp ./*.blood $dir/slaughter && rm $dir/slaughter/workspace.blood $dir/slaughter/*_tests.blood && cp example/*.blood $dir/example || exit 1
sed '/^    grants: \[/,/^    \]/d; s|source: .Git {[^}]*}, ||' example/package.blood > $dir/example/package.blood
echo 'Workspace { members: ["example", "slaughter"], grants: [Grant { via: ["http", "schedule"], caps: [.Clock] }] }' > $dir/workspace.blood
cd $dir && blood pkg lock && blood check && blood build example.main -o "$here/bin/example"
