// Runs a command and prints "wall cpu rss_kb" to stderr. Small, so it doesn't hide the child's memory.
#define _GNU_SOURCE
#include <stdio.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
int main(int c, char **v) {
  struct timespec a, b; struct rusage u; int s; clock_gettime(CLOCK_MONOTONIC, &a);
  pid_t p = vfork(); if (!p) { execv(v[1], v + 1); _exit(127); }
  wait4(p, &s, 0, &u); clock_gettime(CLOCK_MONOTONIC, &b);
  fprintf(stderr, "%.6f %.6f %ld\n", (b.tv_sec - a.tv_sec) + (b.tv_nsec - a.tv_nsec) / 1e9,
    u.ru_utime.tv_sec + u.ru_stime.tv_sec + (u.ru_utime.tv_usec + u.ru_stime.tv_usec) / 1e6, u.ru_maxrss);
  return WIFEXITED(s) ? WEXITSTATUS(s) : 1;
}
