#!/bin/sh
# Starts or stops the private test server: localhost 19000, and 19440 with TLS. Usage: server.sh start|stop
here=$(cd "$(dirname "$0")" && pwd); dir=$(dirname "$here")/.tmp/ch
# A private CA and a certificate for `localhost` only. Every extension is spelled out, and SHA-256 too:
# the LibreSSL of macOS adds no extensions, which makes the CA a version 1 certificate,
# writes the curve out in full instead of naming it, and signs with SHA-1.
certs() {
  openssl req -new -newkey ec -pkeyopt ec_paramgen_curve:P-256 -pkeyopt ec_param_enc:named_curve -nodes -subj "/CN=slaughterhouse test CA" -keyout ca.key -out ca.csr
  printf 'basicConstraints=critical,CA:TRUE\nkeyUsage=critical,keyCertSign,cRLSign\nsubjectKeyIdentifier=hash\n' > ca.ext
  openssl x509 -req -sha256 -in ca.csr -signkey ca.key -days 3650 -extfile ca.ext -out ca.pem
  openssl req -new -newkey ec -pkeyopt ec_paramgen_curve:P-256 -pkeyopt ec_param_enc:named_curve -nodes -subj /CN=localhost -keyout server.key -out server.csr
  printf 'subjectAltName=DNS:localhost\nbasicConstraints=CA:FALSE\nkeyUsage=digitalSignature\nextendedKeyUsage=serverAuth\nsubjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid\n' > server.ext
  openssl x509 -req -sha256 -in server.csr -CA ca.pem -CAkey ca.key -CAcreateserial -days 825 -extfile server.ext -out server.pem
}
# The server leaves the terminal's session, so that Ctrl-C there does not stop it. macOS has no setsid.
detach() { if command -v setsid >/dev/null 2>&1; then exec setsid "$@"; else exec perl -MPOSIX -e 'POSIX::setsid(); exec @ARGV or die' "$@"; fi; }
case "$1" in
start) mkdir -p "$dir" && cd "$dir" && sed "s|@DIR@|$dir|g" "$here/server.xml" > config.xml || exit 1
  [ -f server.pem ] || certs > certs.log 2>&1 || exit 1
  # No watchdog process: the pid is the server's, and chaos.py's kill -9 takes it down on macOS too,
  # where the server would outlive its watchdog.
  { detach env CLICKHOUSE_WATCHDOG_ENABLE=0 clickhouse server --config-file=config.xml > out.log 2>&1 & echo $! > pid; }
  # A Mac that has not seen this binary before can take long to start it.
  i=0; while [ $i -lt 60 ] && kill -0 "$(cat pid)" 2>/dev/null; do clickhouse client --port 19000 -q 'SELECT 1' >/dev/null 2>&1 && exit 0; sleep 1; i=$((i + 1)); done
  echo "the server did not start within $i tries"; tail -n 20 out.log err.log; exit 1 ;;
stop) [ -f "$dir/pid" ] && kill "$(cat "$dir/pid")" && rm "$dir/pid" ;;
esac
