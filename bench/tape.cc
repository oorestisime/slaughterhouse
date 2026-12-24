// Records one client session with a real server, then plays the server's side back from memory.
//   tape record LISTEN_PORT SERVER_PORT FILE
//   tape replay LISTEN_PORT FILE
//   tape fuzz   LISTEN_PORT FILE SEED      (each connection gets its own damaged copy)
// A tape is a list of segments: direction (0 client, 1 server), u64 length, bytes.
#include <arpa/inet.h>
#include <netinet/tcp.h>
#include <poll.h>
#include <signal.h>
#include <sys/socket.h>
#include <unistd.h>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <random>
#include <string>
#include <thread>
#include <vector>
using namespace std;
struct Seg { char dir; string data; };
static sockaddr_in at(int port) { sockaddr_in a{}; a.sin_family = AF_INET; a.sin_port = htons(port); a.sin_addr.s_addr = htonl(INADDR_LOOPBACK); return a; }
static bool send_all(int fd, const char* p, size_t n) { while (n) { ssize_t k = send(fd, p, n, MSG_NOSIGNAL); if (k <= 0) return false; p += k; n -= k; } return true; }
static int listen_on(int port) {
  int s = socket(AF_INET, SOCK_STREAM, 0), one = 1; setsockopt(s, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
  auto a = at(port); if (::bind(s, (sockaddr*)&a, sizeof a) || listen(s, 128)) { perror("listen"); exit(1); } return s;
}
static void serve(int c, const vector<Seg>& tape) {
  vector<char> junk(1 << 20); size_t need = 0, got = 0; int one = 1; setsockopt(c, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one);
  for (auto& s : tape) {
    if (s.dir == 0) { need += s.data.size(); while (got < need) { ssize_t k = recv(c, junk.data(), junk.size(), 0); if (k <= 0) { close(c); return; } got += k; } }
    else if (!send_all(c, s.data.data(), s.data.size())) break;
  }
  shutdown(c, SHUT_WR); while (recv(c, junk.data(), junk.size(), 0) > 0) {} close(c);
}
int main(int argc, char** argv) {
  signal(SIGPIPE, SIG_IGN); string mode = argv[1]; int ls = listen_on(atoi(argv[2]));
  if (mode == "record") {
    int c = accept(ls, 0, 0), u = socket(AF_INET, SOCK_STREAM, 0); auto a = at(atoi(argv[3])); if (connect(u, (sockaddr*)&a, sizeof a)) return perror("connect"), 1;
    vector<Seg> tape; vector<char> b(1 << 20); pollfd p[2] = {{c, POLLIN, 0}, {u, POLLIN, 0}};
    for (bool on = true; on;) { poll(p, 2, -1); for (int i = 0; i < 2 && on; i++) if (p[i].revents) {
      ssize_t k = recv(p[i].fd, b.data(), b.size(), 0); if (k <= 0) { on = false; break; }
      if (tape.empty() || tape.back().dir != i) tape.push_back({(char)i, ""}); tape.back().data.append(b.data(), k); send_all(p[1 - i].fd, b.data(), k); } }
    FILE* f = fopen(argv[4], "wb"); for (auto& s : tape) { uint64_t n = s.data.size(); fwrite(&s.dir, 1, 1, f); fwrite(&n, 8, 1, f); fwrite(s.data.data(), 1, n, f); } fclose(f); return 0;
  }
  vector<Seg> tape; FILE* f = fopen(argv[3], "rb"); char d; uint64_t n;
  while (f && fread(&d, 1, 1, f) == 1 && fread(&n, 8, 1, f) == 1) { string s(n, 0); if (fread(&s[0], 1, n, f) != n) return 1; tape.push_back({d, move(s)}); }
  mt19937_64 rng(argc > 4 ? atoll(argv[4]) : 0);
  for (;;) {
    int c = accept(ls, 0, 0); if (c < 0) return 1;
    if (mode == "replay") { serve(c, tape); continue; }
    auto bad = tape; vector<size_t> server; for (size_t i = 0; i < bad.size(); i++) if (bad[i].dir) server.push_back(i);
    auto& s = bad[server[rng() % 8 ? server.size() - 1 : rng() % server.size()]].data;
    switch (rng() % 4) {
      case 0: s.resize(rng() % s.size()); break;
      case 1: s[rng() % s.size()] ^= 1 << (rng() % 8); break;
      case 2: s[rng() % min<size_t>(s.size(), 400)] = (char)rng(); break;
      default: { size_t at = rng() % s.size(); for (size_t i = 0; i < 9 && at + i < s.size(); i++) s[at + i] = (char)0xff; }
    }
    thread(serve, c, move(bad)).detach();
  }
}
