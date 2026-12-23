#!/bin/sh
# Starts or stops the private test server: localhost 19000, and 19440 with TLS. Usage: server.sh start|stop
here=$(cd "$(dirname "$0")" && pwd); dir=$(dirname "$here")/.tmp/ch
# A private CA and a certificate for `localhost` only.
certs() {
  openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 3650 -subj "/CN=slaughterhouse test CA" -keyout ca.key -out ca.pem
  openssl req -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -subj /CN=localhost -keyout server.key -out server.csr
  printf 'subjectAltName=DNS:localhost\nbasicConstraints=CA:FALSE\nkeyUsage=digitalSignature\nextendedKeyUsage=serverAuth\n' > server.ext
  openssl x509 -req -in server.csr -CA ca.pem -CAkey ca.key -CAcreateserial -days 825 -extfile server.ext -out server.pem
}
case "$1" in
start) mkdir -p "$dir" && cd "$dir" && sed "s|@DIR@|$dir|g" "$here/server.xml" > config.xml || exit 1
  [ -f server.pem ] || certs > certs.log 2>&1 || exit 1
  { setsid clickhouse server --config-file=config.xml > out.log 2>&1 & echo $! > pid; }
  for _ in 1 2 3 4 5 6 7 8 9 10; do clickhouse client --port 19000 -q 'SELECT 1' >/dev/null 2>&1 && exit 0; sleep 1; done; exit 1 ;;
stop) [ -f "$dir/pid" ] && kill "$(cat "$dir/pid")" && rm "$dir/pid" ;;
esac
