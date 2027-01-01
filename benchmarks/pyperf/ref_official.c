/* The 21 official pyperformance programs written in C, as the yardstick for "how fast can this be".
 * Same algorithm and same data as the Python program, but the data structures a C programmer would choose:
 * structs instead of objects, values instead of short-lived objects, a 64-bit mask for a set of small numbers, GMP for big integers.
 * Every answer is compared with Python's by against_c.py.
 *   gcc -O3 -march=native -ffp-contract=off -fno-math-errno ref_official.c -o ref_official -lgmp -lm ; ./ref_official [seconds [name...]] */
#include <gmp.h>
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
typedef int64_t i64;
typedef uint64_t u64;
typedef uint32_t u32;
typedef double f64;
#define PI 3.141592653589793
static f64 now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec * 1e-9; }
static char out[8192];
#define SAY(...) snprintf(out, sizeof out, __VA_ARGS__)
static u64 fnv(const void *p, size_t n) { const unsigned char *s = p; u64 h = 0xcbf29ce484222325ull; while (n--) h = (h ^ *s++) * 0x100000001b3ull; return h; }

/* memory that lives for one run: malloc for every object, all freed at the end of the run (which is timed) */
typedef struct Block { struct Block *next; f64 align; } Block;
static Block *blocks;
static void *get(size_t n) { Block *b = malloc(sizeof(Block) + n); b->next = blocks; blocks = b; return b + 1; }
static void drop_all(void) { while (blocks) { Block *b = blocks->next; free(blocks); blocks = b; } }

/* Python's random: MT19937 */
static u32 mt[624]; static int mti;
static void mt_init(u32 s) { mt[0] = s; for (mti = 1; mti < 624; mti++) mt[mti] = 1812433253u * (mt[mti - 1] ^ (mt[mti - 1] >> 30)) + mti; }
static void seed(u32 key) {
    mt_init(19650218u); int i = 1;
    for (int k = 624; k; k--) { mt[i] = (mt[i] ^ ((mt[i - 1] ^ (mt[i - 1] >> 30)) * 1664525u)) + key; if (++i >= 624) { mt[0] = mt[623]; i = 1; } }
    for (int k = 623; k; k--) { mt[i] = (mt[i] ^ ((mt[i - 1] ^ (mt[i - 1] >> 30)) * 1566083941u)) - i; if (++i >= 624) { mt[0] = mt[623]; i = 1; } }
    mt[0] = 0x80000000u;
}
static u32 mt_next(void) {
    if (mti >= 624) {
        for (int k = 0; k < 624; k++) { u32 y = (mt[k] & 0x80000000u) | (mt[(k + 1) % 624] & 0x7fffffffu); mt[k] = mt[(k + 397) % 624] ^ (y >> 1) ^ (y & 1 ? 0x9908b0dfu : 0); }
        mti = 0;
    }
    u32 y = mt[mti++]; y ^= y >> 11; y ^= (y << 7) & 0x9d2c5680u; y ^= (y << 15) & 0xefc60000u; return y ^ (y >> 18);
}
static f64 rnd(void) { u32 a = mt_next() >> 5, b = mt_next() >> 6; return (a * 67108864.0 + b) * (1.0 / 9007199254740992.0); }
static u64 bits(int k) { if (k <= 32) return mt_next() >> (32 - k); u64 lo = mt_next(); return lo | (u64)(mt_next() >> (64 - k)) << 32; }
static u64 randrange(u64 n) { int k = 64 - __builtin_clzll(n); u64 r; do r = bits(k); while (r >= n); return r; }

/* ---------------------------------------------------------------- pidigits: the same formulas on GMP */
typedef struct { mpz_t q, r, s, t; } Z;
static mpz_t t1, t2;
static void zinit(Z *z) { mpz_init(z->q); mpz_init(z->r); mpz_init(z->s); mpz_init(z->t); }
static void zclear(Z *z) { mpz_clear(z->q); mpz_clear(z->r); mpz_clear(z->s); mpz_clear(z->t); }
static void compose(Z *o, const Z *a, const Z *b) {
    mpz_mul(o->q, a->q, b->q);
    mpz_mul(o->r, a->q, b->r); mpz_addmul(o->r, a->r, b->t);
    mpz_mul(o->s, a->s, b->q); mpz_addmul(o->s, a->t, b->s);
    mpz_mul(o->t, a->s, b->r); mpz_addmul(o->t, a->t, b->t);
}
static i64 extract(const Z *z, unsigned j) {
    mpz_mul_ui(t1, z->q, j); mpz_add(t1, t1, z->r);
    mpz_mul_ui(t2, z->s, j); mpz_add(t2, t2, z->t);
    mpz_fdiv_q(t1, t1, t2); return mpz_get_si(t1);
}
static f64 b_pidigits(void) {
    f64 t0 = now(); enum { N = 2000 }; static char d[N + 1];
    Z a, b, c, *z = &a, *w = &b; zinit(&a); zinit(&b); zinit(&c); mpz_init(t1); mpz_init(t2);
    mpz_set_si(z->q, 1); mpz_set_si(z->t, 1);
    for (i64 k = 0, n = 0; n < N; n++) {
        i64 y;
        while ((y = extract(z, 3)) != extract(z, 4)) {
            k++; mpz_set_si(c.q, k); mpz_set_si(c.r, 4 * k + 2); mpz_set_si(c.s, 0); mpz_set_si(c.t, 2 * k + 1);
            compose(w, z, &c); Z *x = z; z = w; w = x;
        }
        d[n] = '0' + y;
        mpz_set_si(c.q, 10); mpz_set_si(c.r, -10 * y); mpz_set_si(c.s, 0); mpz_set_si(c.t, 1);
        compose(w, &c, z); Z *x = z; z = w; w = x;
    }
    zclear(&a); zclear(&b); zclear(&c); mpz_clear(t1); mpz_clear(t2);
    f64 t = now() - t0; SAY("%s", d); return t;
}

/* ---------------------------------------------------------------- meteor_contest: sets of cells are 64-bit masks */
enum { E_ = 2, SE_ = 51, SW_ = 49, W_ = -2, NW_ = -51, NE_ = -49 };
static struct { int n; u64 m[64]; } fps[50][10];
static u64 se_nh[50];
static char sol[64][51]; static int nsol;
static int rot(int o) { return o == E_ ? NE_ : o == NE_ ? NW_ : o == NW_ ? W_ : o == W_ ? SW_ : o == SW_ ? SE_ : E_; }
static int flp(int o) { return o == E_ ? E_ : o == NE_ ? SE_ : o == NW_ ? SW_ : o == W_ ? W_ : o == SW_ ? NW_ : NE_; }
static int cell(int c) { int y = c < 0 ? -1 : c / 50, x = c - 50 * y - (y & 1); return y >= 0 && y < 10 && x >= 0 && x < 10 && !(x & 1) ? y * 5 + x / 2 : -1; }
static void meteor_setup(void) {
    static const int ido[10][5] = {{E_, E_, E_, SE_}, {SE_, SW_, W_, SW_}, {W_, W_, SW_, SE_}, {E_, E_, SW_, SE_}, {NW_, W_, NW_, SE_, SW_}, {E_, E_, NE_, W_}, {NW_, NE_, NE_, W_}, {NE_, SE_, E_, NE_}, {SE_, SE_, E_, SE_}, {E_, NW_, NW_, NW_}};
    memset(fps, 0, sizeof fps); memset(se_nh, 0, sizeof se_nh);
    for (int i = 0; i < 50; i++) {
        int c = 2 * (i % 5) + 50 * (i / 5) + i / 5 % 2;
        for (int p = 0; p < 10; p++) {
            int ps[12][5], n = p == 3 ? 3 : 6;
            memcpy(ps[0], ido[p], sizeof ps[0]);
            for (int r = 1; r < n; r++) for (int k = 0; k < 5; k++) ps[r][k] = ps[r - 1][k] ? rot(ps[r - 1][k]) : 0;
            for (int r = 0; r < n; r++) for (int k = 0; k < 5; k++) ps[n + r][k] = ps[r][k] ? flp(ps[r][k]) : 0;
            for (int r = 0; r < 2 * n; r++) {
                u64 m = 0; int at = c;
                for (int k = 0; ; k++) { int q = cell(at); if (q >= 0) m |= 1ull << q; if (k == 5 || !ps[r][k]) break; at += ps[r][k]; }
                if (__builtin_popcountll(m) == 5) { int f = __builtin_ctzll(m); fps[f][p].m[fps[f][p].n++] = m; }
            }
        }
        int nh[3] = {E_, SW_, SE_};
        for (int k = 0; k < 3; k++) { int q = cell(c + nh[k]); if (q >= 0) se_nh[i] |= 1ull << q; }
    }
}
static void add_solution(const char *s) {
    int lo = 0, hi = nsol;
    while (lo < hi) { int k = (lo + hi) / 2; if (strcmp(s, sol[k]) < 0) hi = k; else lo = k + 1; }
    memmove(sol + lo + 1, sol + lo, (nsol - lo) * sizeof sol[0]); strcpy(sol[lo], s); nsol++;
}
static void solve(int n, int i_min, u64 free_, const char *board, const char *left, int nleft) {
    for (int a = 0; a < nleft; a++) {
        int p = left[a];
        for (int f = 0; f < fps[i_min][p].n; f++) {
            u64 fp = fps[i_min][p].m[f];
            if (fp & ~free_) continue;
            char nb[51]; memcpy(nb, board, 51);
            for (u64 m = fp; m; m &= m - 1) nb[__builtin_ctzll(m)] = '0' + p;
            if (nleft > 1) {
                u64 nf = free_ & ~fp; int ni = __builtin_ctzll(nf);
                if (nf & se_nh[ni]) { char nl[10]; memcpy(nl, left, a); memcpy(nl + a, left + a + 1, nleft - a - 1); solve(n, ni, nf, nb, nl, nleft - 1); }
            } else {
                char rs[51]; for (int i = 0; i < 50; i++) rs[i] = nb[49 - i]; rs[50] = 0;
                add_solution(nb); add_solution(rs);
                if (nsol >= n) return;
            }
        }
        if (nsol >= n) return;
    }
}
static f64 b_meteor_contest(void) {
    meteor_setup();
    f64 t0 = now(); char board[51] = {0}, left[10] = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9}; nsol = 0;
    solve(60, 0, (1ull << 50) - 1, board, left, 10);
    f64 t = now() - t0; int n = 0; for (int i = 0; i < nsol; i++) n += sprintf(out + n, "%s", sol[i]); return t;
}

/* ---------------------------------------------------------------- nqueens */
static f64 b_nqueens(void) {
    enum { N = 8 }; f64 t0 = now(); int ix[N], cy[N], n = 0; static signed char got[128][N];
    for (int i = 0; i < N; i++) { ix[i] = i; cy[i] = N - i; }
    for (;;) {
        u32 a = 0, b = 0;
        for (int i = 0; i < N; i++) { a |= 1u << (ix[i] + i); b |= 1u << (ix[i] - i + N); }
        if (__builtin_popcount(a) == N && __builtin_popcount(b) == N) { for (int i = 0; i < N; i++) got[n][i] = ix[i]; n++; }
        int i = N - 1;
        for (; i >= 0; i--) {
            if (--cy[i] == 0) { int x = ix[i]; for (int k = i; k < N - 1; k++) ix[k] = ix[k + 1]; ix[N - 1] = x; cy[i] = N - i; }
            else { int j = N - cy[i], x = ix[i]; ix[i] = ix[j]; ix[j] = x; break; }
        }
        if (i < 0) break;
    }
    f64 t = now() - t0; SAY("%d %llu", n, (unsigned long long)fnv(got, n * N)); return t;
}

/* ---------------------------------------------------------------- go */
#ifndef GO_SIZE                                     /* (larger problems: benchmarks/big.py) */
#define GO_SIZE 9
#endif
#ifndef GO_GAMES
#define GO_GAMES 200
#endif
enum { SIZE = GO_SIZE, CELLS = SIZE * SIZE, EMPTY = 0, WHITE = 1, BLACK = 2, PASS = -1, MAXMOVES = CELLS * 3, SLOTS = SIZE > 9 ? 4096 : 1024 };
typedef struct Square { struct Board *board; struct Square *near_[4], *reference; int nnear, pos, color, ledges, temp_ledges; bool used; i64 timestamp, removestamp; u64 zob[3]; } Square;
typedef struct Board { Square sq[CELLS]; int empties[CELLS + 1], empty_pos[CELLS], nempty; u64 hash, seen[SLOTS]; bool seen0; int color, lastmove; bool finished; int history[6 * CELLS], nhist; } Board;
static i64 stamp, moves_;
static void seen_add(Board *b, u64 h) { if (!h) { b->seen0 = true; return; } u64 i = h & (SLOTS - 1); while (b->seen[i] && b->seen[i] != h) i = (i + 1) & (SLOTS - 1); b->seen[i] = h; }
static bool seen_has(Board *b, u64 h) { if (!h) return b->seen0; u64 i = h & (SLOTS - 1); while (b->seen[i]) { if (b->seen[i] == h) return true; i = (i + 1) & (SLOTS - 1); } return false; }
static void zupdate(Square *s, int color) { s->board->hash ^= s->zob[s->color] ^ s->zob[color]; }
static Square *find(Square *s, bool update) {
    Square *r = s->reference;
    if (r->pos != s->pos) { r = find(r, update); if (update) s->reference = r; }
    return r;
}
static void sq_remove(Square *s, Square *ref, bool update) {
    zupdate(s, EMPTY); s->removestamp = stamp;
    if (update) { Board *b = s->board; s->color = EMPTY; b->empty_pos[s->pos] = b->nempty; b->empties[b->nempty++] = s->pos; }
    for (int i = 0; i < s->nnear; i++) {
        Square *n = s->near_[i];
        if (n->color != EMPTY && n->removestamp != stamp) { Square *r = find(n, update); if (r->pos == ref->pos) sq_remove(n, ref, update); else if (update) r->ledges++; }
    }
}
static void sq_move(Square *s, int color) {
    stamp++; moves_++; zupdate(s, color); s->color = color; s->reference = s; s->ledges = 0; s->used = true;
    for (int i = 0; i < s->nnear; i++) {
        Square *n = s->near_[i]; int nc = n->color;
        if (nc == EMPTY) { s->ledges++; continue; }
        Square *r = find(n, true);
        if (nc == color) { if (r->reference->pos != s->pos) { s->ledges += r->ledges; r->reference = s; } s->ledges--; }
        else if (--r->ledges == 0) sq_remove(n, r, true);
    }
    seen_add(s->board, s->board->hash);
}
static void reset(Board *b) {
    b->hash = 0; memset(b->seen, 0, sizeof b->seen); b->seen0 = false;
    for (int i = 0; i < CELLS; i++) { b->sq[i].color = EMPTY; b->sq[i].used = false; b->empties[i] = b->empty_pos[i] = i; b->hash ^= b->sq[i].zob[EMPTY]; }
    b->nempty = CELLS; seen_add(b, b->hash); b->color = BLACK; b->finished = false; b->lastmove = -2; b->nhist = 0;
}
static Board *new_board(void) {
    Board *b = get(sizeof *b);
    for (int i = 0; i < CELLS; i++) { Square *s = &b->sq[i]; s->board = b; s->pos = i; s->timestamp = s->removestamp = stamp; for (int k = 0; k < 3; k++) s->zob[k] = randrange(9223372036854775807ull); }
    static const int dx[] = {-1, 1, 0, 0}, dy[] = {0, 0, -1, 1};
    for (int i = 0; i < CELLS; i++) { Square *s = &b->sq[i]; s->nnear = 0; for (int k = 0; k < 4; k++) { int x = i % SIZE + dx[k], y = i / SIZE + dy[k]; if (0 <= x && x < SIZE && 0 <= y && y < SIZE) s->near_[s->nnear++] = &b->sq[y * SIZE + x]; } }
    reset(b); return b;
}
static void eset(Board *b, int i, int pos) { b->empties[i] = pos; b->empty_pos[pos] = i; }
static void bmove(Board *b, int pos) {
    if (pos != PASS) { Square *s = &b->sq[pos]; sq_move(s, b->color); eset(b, b->empty_pos[pos], b->empties[b->nempty - 1]); b->nempty--; }
    else if (b->lastmove == PASS) b->finished = true;
    b->color = b->color == BLACK ? WHITE : BLACK; b->lastmove = pos; b->history[b->nhist++] = pos;
}
static bool useful(Board *b, int pos) {
    stamp++; Square *s = &b->sq[pos];
    if (!s->used) for (int i = 0; i < s->nnear; i++) if (s->near_[i]->color == EMPTY) return true;
    u64 old = b->hash; zupdate(s, b->color);
    int empties = 0, opps = 0, weak_opps = 0, neighs = 0, weak_neighs = 0;
    for (int i = 0; i < s->nnear; i++) {
        Square *n = s->near_[i]; int nc = n->color;
        if (nc == EMPTY) { empties++; continue; }
        Square *r = find(n, false);
        if (r->timestamp != stamp) { if (nc == b->color) neighs++; else opps++; r->timestamp = stamp; r->temp_ledges = r->ledges; }
        if (--r->temp_ledges == 0) { if (nc == b->color) weak_neighs++; else { weak_opps++; sq_remove(r, r, false); } }
    }
    bool dupe = seen_has(b, b->hash); b->hash = old;
    return !dupe && (empties || weak_opps || (neighs - weak_neighs && (opps - weak_opps || weak_neighs)));
}
static int random_move(Board *b) {
    int c = b->nempty;
    while (c) { int i = (int)(rnd() * c), pos = b->empties[i]; if (useful(b, pos)) return pos; c--; eset(b, i, b->empties[c]); eset(b, c, pos); }
    return PASS;
}
static f64 bscore(Board *b, int color) {
    f64 count = color == WHITE ? 7.5 : 0;
    for (int i = 0; i < CELLS; i++) {
        Square *s = &b->sq[i];
        if (s->color == color) count++;
        else if (s->color == EMPTY) { int k = 0; for (int j = 0; j < s->nnear; j++) k += s->near_[j]->color == color; if (k == s->nnear) count++; }
    }
    return count;
}
typedef struct Node { struct Node *best, *child[CELLS], *parent; int pos, wins, losses, left[CELLS], nleft; } Node;
static Node *new_node(Board *b) { Node *n = get(sizeof *n); memset(n, 0, sizeof *n); n->pos = -1; for (int i = 0; i < b->nempty; i++) if (useful(b, b->empties[i])) n->left[n->nleft++] = b->empties[i]; return n; }
static f64 nscore(Node *n) {
    int v = n->wins + n->losses, pv = n->parent->wins + n->parent->losses; f64 w = n->wins / (f64)v;
    return pv ? w + sqrt(log(pv) / (5 * v)) : w;
}
static void play(Node *node, Board *b) {
    int color = b->color, len = 1; Node *path[MAXMOVES + CELLS]; path[0] = node;
    for (;;) {
        int pos = PASS;
        if (node->nleft) { int i = randrange(node->nleft); pos = node->left[i]; node->left[i] = node->left[--node->nleft]; }
        else if (node->best) pos = node->best->pos;
        if (pos == PASS) break;
        bmove(b, pos); Node *c = node->child[pos];
        if (!c) { c = node->child[pos] = new_node(b); c->pos = pos; c->parent = node; path[len++] = c; break; }
        path[len++] = c; node = c;
    }
    for (int x = 0; x < MAXMOVES && !b->finished; x++) bmove(b, random_move(b));
    bool wins = bscore(b, BLACK) >= bscore(b, WHITE);
    for (int i = 0; i < len; i++) {
        Node *n = path[i]; color = color == BLACK ? WHITE : BLACK;
        if (wins == (color == BLACK)) n->wins++; else n->losses++;
        if (n->parent) { f64 m = -1; Node *best = 0; for (int k = 0; k < CELLS; k++) { Node *c = n->parent->child[k]; if (c) { f64 s = nscore(c); if (s > m) { best = c; m = s; } } } n->parent->best = best; }
    }
}
static f64 b_go(void) {
    f64 t0 = now(); stamp = moves_ = 0; seed(1);
    Board *b = new_board(); int pos = random_move(b);
    if (pos != PASS) {
        Node *tree = new_node(b); Board *nb = new_board();
        for (int g = 0; g < GO_GAMES; g++) { reset(nb); for (int i = 0; i < b->nhist; i++) bmove(nb, b->history[i]); play(tree, nb); }
        int m = -1; for (int k = 0; k < CELLS; k++) { Node *c = tree->child[k]; if (c && c->wins + c->losses > m) { m = c->wins + c->losses; pos = c->pos; } }
    }
    drop_all(); f64 t = now() - t0; SAY("%d %lld %lld", pos, (long long)moves_, (long long)stamp); return t;
}

/* ---------------------------------------------------------------- fannkuch */
static f64 b_fannkuch(void) {
    enum { N = 9 }; f64 t0 = now(); int count[N], p1[N], p[N], max = 0, r = N; for (int i = 0; i < N; i++) { count[i] = i + 1; p1[i] = i; }
    for (;;) {
        for (; r != 1; r--) count[r - 1] = r;
        if (p1[0] != 0 && p1[N - 1] != N - 1) {
            memcpy(p, p1, sizeof p); int flips = 0, k = p[0];
            while (k) { for (int i = 0, j = k; i < j; i++, j--) { int x = p[i]; p[i] = p[j]; p[j] = x; } flips++; k = p[0]; }
            if (flips > max) max = flips;
        }
        for (; r != N; r++) { int x = p1[0]; memmove(p1, p1 + 1, r * sizeof *p1); p1[r] = x; if (--count[r] > 0) break; }
        if (r == N) break;
    }
    f64 t = now() - t0; SAY("%d", max); return t;
}

/* ---------------------------------------------------------------- generators: walking a binary tree in order */
typedef struct Tree { struct Tree *left, *right; i64 value; } Tree;
static Tree *mktree(i64 lo, i64 hi) { if (lo == hi) return 0; i64 i = lo + (hi - lo) / 2; Tree *t = get(sizeof *t); t->left = mktree(lo, i); t->value = i; t->right = mktree(i + 1, hi); return t; }
static i64 walk_h;
static void walk(const Tree *t) { if (t->left) walk(t->left); walk_h = walk_h * 31 + t->value; if (t->right) walk(t->right); }
static f64 b_generators(void) { Tree *r = mktree(0, 100000); f64 t0 = now(); walk_h = 0; walk(r); f64 t = now() - t0; SAY("%lld", (long long)(walk_h & 0xffffffff)); drop_all(); return t; }

/* ---------------------------------------------------------------- float */
typedef struct { f64 x, y, z; } V;
static f64 b_float(void) {
    enum { N = 100000 }; f64 t0 = now(); V *p = malloc(N * sizeof *p);
    for (int i = 0; i < N; i++) { f64 x = sin(i); p[i] = (V){x, cos(i) * 3, x * x / 2}; }
    for (int i = 0; i < N; i++) { V *q = p + i; f64 n = sqrt(q->x * q->x + q->y * q->y + q->z * q->z); q->x /= n; q->y /= n; q->z /= n; }
    V m = p[0]; for (int i = 1; i < N; i++) { m.x = m.x > p[i].x ? m.x : p[i].x; m.y = m.y > p[i].y ? m.y : p[i].y; m.z = m.z > p[i].z ? m.z : p[i].z; }
    free(p); f64 t = now() - t0; SAY("%.17g %.17g %.17g", m.x, m.y, m.z); return t;
}

/* ---------------------------------------------------------------- nbody */
typedef struct { f64 r[3], v[3], m; } Body;
static f64 energy(const Body *b) {
    f64 e = 0;
    for (int i = 0; i < 5; i++) for (int j = i + 1; j < 5; j++) { f64 dx = b[i].r[0] - b[j].r[0], dy = b[i].r[1] - b[j].r[1], dz = b[i].r[2] - b[j].r[2]; e -= b[i].m * b[j].m / pow(dx * dx + dy * dy + dz * dz, 0.5); }
    for (int i = 0; i < 5; i++) e += b[i].m * (b[i].v[0] * b[i].v[0] + b[i].v[1] * b[i].v[1] + b[i].v[2] * b[i].v[2]) / 2.0;
    return e;
}
static f64 b_nbody(void) {
    const f64 S = 4 * PI * PI, D = 365.24, dt = 0.01;
    Body b[5] = {{{0}, {0}, S},
        {{4.841431442464721, -1.1603200440274284, -0.10362204447112311}, {0.001660076642744037 * D, 0.007699011184197404 * D, -6.90460016972063e-05 * D}, 0.0009547919384243266 * S},
        {{8.34336671824458, 4.124798564124305, -0.4035234171143214}, {-0.002767425107268624 * D, 0.004998528012349172 * D, 2.3041729757376393e-05 * D}, 0.0002858859806661308 * S},
        {{12.894369562139131, -15.111151401698631, -0.22330757889265573}, {0.002964601375647616 * D, 0.0023784717395948095 * D, -2.9658956854023756e-05 * D}, 4.366244043351563e-05 * S},
        {{15.379697114850917, -25.919314609987964, 0.17925877295037118}, {0.0026806777249038932 * D, 0.001628241700382423 * D, -9.515922545197159e-05 * D}, 5.1513890204661145e-05 * S}};
    f64 p[3] = {0}; for (int i = 0; i < 5; i++) for (int k = 0; k < 3; k++) p[k] -= b[i].v[k] * b[i].m;
    for (int k = 0; k < 3; k++) b[0].v[k] = p[k] / b[0].m;
    f64 t0 = now(), e0 = energy(b);
    for (int n = 0; n < 20000; n++) {
        for (int i = 0; i < 5; i++) for (int j = i + 1; j < 5; j++) {
            f64 dx = b[i].r[0] - b[j].r[0], dy = b[i].r[1] - b[j].r[1], dz = b[i].r[2] - b[j].r[2];
            f64 mag = dt * pow(dx * dx + dy * dy + dz * dz, -1.5), b1 = b[i].m * mag, b2 = b[j].m * mag;
            b[i].v[0] -= dx * b2; b[i].v[1] -= dy * b2; b[i].v[2] -= dz * b2;
            b[j].v[0] += dx * b1; b[j].v[1] += dy * b1; b[j].v[2] += dz * b1;
        }
        for (int i = 0; i < 5; i++) for (int k = 0; k < 3; k++) b[i].r[k] += dt * b[i].v[k];
    }
    f64 e = energy(b), t = now() - t0; SAY("%.17g %.17g", e0, e); return t;
}

/* ---------------------------------------------------------------- spectral_norm */
enum { SN = 130 };
static inline f64 eval_A(i64 i, i64 j) { return 1.0 / ((i + j) * (i + j + 1) / 2 + i + 1); }
static void AtAu(const f64 *u, f64 *o) {
    f64 w[SN];
    for (int i = 0; i < SN; i++) { f64 s = 0; for (int j = 0; j < SN; j++) s += eval_A(i, j) * u[j]; w[i] = s; }
    for (int i = 0; i < SN; i++) { f64 s = 0; for (int j = 0; j < SN; j++) s += eval_A(j, i) * w[j]; o[i] = s; }
}
static f64 b_spectral_norm(void) {
    f64 t0 = now(), u[SN], v[SN], a = 0, b = 0; for (int i = 0; i < SN; i++) u[i] = 1;
    for (int k = 0; k < 10; k++) { AtAu(u, v); AtAu(v, u); }
    for (int i = 0; i < SN; i++) { a += u[i] * v[i]; b += v[i] * v[i]; }
    f64 t = now() - t0; SAY("%.17g %.17g", a, b); return t;
}

/* ---------------------------------------------------------------- barnes_hut */
typedef struct { f64 x, y; } P2;
typedef struct { P2 pos, vel, acc; f64 mass; } Part;
typedef struct Quad { f64 x, y, w, h; int n; bool divided; Part *part[4]; P2 com; f64 total; struct Quad *kid[4]; } Quad;
static Quad *new_quad(f64 x, f64 y, f64 w, f64 h) { Quad *q = get(sizeof *q); memset(q, 0, sizeof *q); q->x = x; q->y = y; q->w = w; q->h = h; return q; }
static bool insert(Quad *q, Part *p) {
    if (!(p->pos.x >= q->x - q->w && p->pos.x < q->x + q->w && p->pos.y >= q->y - q->h && p->pos.y < q->y + q->h)) return false;
    if (q->n < 4 && !q->divided) {
        q->part[q->n++] = p; f64 t = q->total + p->mass;
        if (t > 0) { q->com.x = (q->com.x * q->total + p->pos.x * p->mass) / t; q->com.y = (q->com.y * q->total + p->pos.y * p->mass) / t; }
        q->total = t; return true;
    }
    if (!q->divided) {
        f64 w = q->w / 2, h = q->h / 2;
        q->kid[0] = new_quad(q->x + w, q->y - h, w, h); q->kid[1] = new_quad(q->x - w, q->y - h, w, h); q->kid[2] = new_quad(q->x + w, q->y + h, w, h); q->kid[3] = new_quad(q->x - w, q->y + h, w, h);
        q->divided = true;
        for (int i = 0; i < q->n; i++) for (int k = 0; k < 4; k++) insert(q->kid[k], q->part[i]);
        q->n = 0;
    }
    for (int k = 0; k < 4; k++) if (insert(q->kid[k], p)) return true;
    return false;
}
#define BG 6.6743e-11
static P2 force(const Quad *q, const Part *p) {
    if (q->total == 0 || (q->n == 1 && q->part[0] == p)) return (P2){0, 0};
    f64 dx = q->com.x - p->pos.x, dy = q->com.y - p->pos.y, d = sqrt(dx * dx + dy * dy);
    if (!q->divided || q->w * 2 / d < 0.5) { if (d < 5.0) d = 5.0; f64 f = BG * p->mass * q->total / (d * d); return (P2){f * dx / d, f * dy / d}; }
    P2 s = {0, 0}; for (int k = 0; k < 4; k++) { P2 f = force(q->kid[k], p); s.x += f.x; s.y += f.y; } return s;
}
static f64 benergy(const Part *p, int n) {
    f64 e = 0;
    for (int i = 0; i < n; i++) for (int j = i + 1; j < n; j++) { f64 dx = p[i].pos.x - p[j].pos.x, dy = p[i].pos.y - p[j].pos.y, d = sqrt(dx * dx + dy * dy); if (d < 5.0) d = 5.0; e -= BG * p[i].mass * p[j].mass / d; }
    for (int i = 0; i < n; i++) e += 0.5 * p[i].mass * (p[i].vel.x * p[i].vel.x + p[i].vel.y * p[i].vel.y);
    return e;
}
static f64 b_barnes_hut(void) {
    enum { N = 200, BULGE = 60, ARM = 70 }; static Part p[N]; memset(p, 0, sizeof p); int n = 0; const f64 cx = 500, cy = 400;
    for (int i = 0; i < BULGE; i++) { f64 f = (f64)i / BULGE, r = 300.0 / 5 * f, a = 2 * PI * i / BULGE * 7; p[n++] = (Part){.pos = {cx + r * cos(a), cy + r * sin(a)}, .mass = 50 + 50 * (1 - f)}; }
    for (int arm = 0; arm < 2; arm++) for (int i = 0; i < ARM; i++) {
        f64 base = 2 * PI * arm / 2, f = (f64)i / ARM, d = 300 * (0.2 + 0.8 * f), a = base + 0.1 * d; a += 0.2 * sin(i * 0.1);
        p[n++] = (Part){.pos = {cx + d * cos(a), cy + d * sin(a)}, .mass = 1 + 9 * (1 - f)};
    }
    for (int i = 0; i < N; i++) { f64 dx = p[i].pos.x - cx, dy = p[i].pos.y - cy, d = sqrt(dx * dx + dy * dy); if (d > 0) { f64 v = sqrt(0.1 * (d + 100)) * 0.3; p[i].vel = (P2){-dy / d * v, dx / d * v}; } }
    f64 e0 = benergy(p, N), t0 = now(), dt = 0.1;
    for (int s = 0; s < 100; s++) {
        Quad *q = new_quad(500, 400, 500, 400);
        for (int i = 0; i < N; i++) insert(q, p + i);
        for (int i = 0; i < N; i++) { P2 f = force(q, p + i); p[i].acc.x += f.x / p[i].mass; p[i].acc.y += f.y / p[i].mass; }
        for (int i = 0; i < N; i++) { Part *a = p + i; a->vel.x += a->acc.x * dt; a->vel.y += a->acc.y * dt; a->pos.x += a->vel.x * dt; a->pos.y += a->vel.y * dt; a->acc = (P2){0, 0}; }
        drop_all();
    }
    f64 e = benergy(p, N), t = now() - t0; SAY("%.17g %.17g", e0, e); return t;
}

/* ---------------------------------------------------------------- chaos */
typedef struct { V p[8]; int np, k[12], nk; } Spline;
static V *spline(Spline *s, f64 u, V *tmp) {      /* at the ends it gives the control point itself, as the Python program does */
    enum { DEG = 3 }; int d0 = s->k[DEG - 1], d1 = s->k[s->nk - DEG], I = d1 - 1;
    if (u == d0) return &s->p[0];
    if (u == d1) return &s->p[s->np - 1];
    for (int i = DEG - 1; i < s->nk - DEG; i++) if (u >= s->k[i] && u < s->k[i + 1]) { I = i; break; }
    V d[DEG + 1]; for (int i = 0; i <= DEG; i++) d[i] = s->p[I - DEG + 1 + i < s->np ? I - DEG + 1 + i : 0];
    for (int ik = 1; ik <= DEG; ik++) for (int ii = I - DEG + ik + 1; ii < I + 2; ii++) {
        int ua = s->k[ii + DEG - ik], ub = s->k[ii - 1], x = ii - I + DEG - ik - 1; f64 a = (ua - u) / (ua - ub), b = (u - ub) / (ua - ub);
        d[x] = (V){d[x].x * a + d[x + 1].x * b, d[x].y * a + d[x + 1].y * b, d[x].z * a + d[x + 1].z * b};
    }
    *tmp = d[0]; return tmp;
}
static f64 b_chaos(void) {
    Spline sp[3] = {{{{1.59735, 3.30446}, {1.57581, 4.12326}, {1.31321, 5.28835}, {1.6189, 5.32991}, {2.88994, 5.5027}, {2.37306, 4.38183}, {1.662, 4.36028}}, 7, {0, 0, 0, 1, 1, 1, 2, 2, 2}, 9},
        {{{2.8045, 4.01735}, {2.5505, 3.52523}, {1.97901, 2.62036}, {1.97901, 2.62036}}, 4, {0, 0, 0, 1, 1, 1}, 6}, {{{2.00167, 4.01132}, {2.33504, 3.31283}, {2.3668, 3.23346}, {2.3668, 3.23346}}, 4, {0, 0, 0, 1, 1, 1}, 6}};
    f64 x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9; const f64 thick = 0.25;
    for (int s = 0; s < 3; s++) for (int i = 0; i < sp[s].np; i++) { V *p = &sp[s].p[i]; x0 = fmin(x0, p->x); y0 = fmin(y0, p->y); x1 = fmax(x1, p->x); y1 = fmax(y1, p->y); }
    f64 height = y1 - y0, width = x1 - x0, maxlen = thick * width / height; int nt[3], total = 0;
    for (int s = 0; s < 3; s++) {
        f64 len = 0; V t, cur = *spline(&sp[s], 0, &t);
        for (int i = 1; i < 1000; i++) { V last = cur; cur = *spline(&sp[s], 1.0 / 999 * i, &t); f64 a = cur.x - last.x, b = cur.y - last.y, c = cur.z - last.z; len += sqrt(a * a + b * b + c * c); }
        nt[s] = (int)(len / maxlen * 1.5); if (nt[s] < 1) nt[s] = 1; total += nt[s];
    }
    f64 t0 = now(); enum { W = 256 }; static unsigned char im[W][W]; seed(1234); memset(im, 1, sizeof im);
    V point = {(x1 + x0) / 2, (y1 + y0) / 2, 0};
    for (int n = 0; n < 5000; n++) {
        f64 x = (point.x - x0) / width, y = (point.y - y0) / height;
        int r = randrange(total + 1), l = 0, s = 2, k = -1;
        for (int i = 0; i < 3; i++) { if (r >= l && r < l + nt[i]) { s = i; k = randrange(nt[i]); break; } l += nt[i]; }
        if (k < 0) k = randrange(nt[2]);
        int a = sp[s].k[2], b = sp[s].k[sp[s].nk - 3]; f64 seg = (f64)(b - a) / nt[s], t = a + seg * k + seg * x; V v1, v2, *base = spline(&sp[s], t, &v1), d;
        if (t + 1.0 / 50000 > b) { V *q = spline(&sp[s], t - 1.0 / 50000, &v2); d = (V){q->x - base->x, q->y - base->y, q->z - base->z}; }
        else { V *q = spline(&sp[s], t + 1.0 / 50000, &v2); d = (V){base->x - q->x, base->y - q->y, base->z - q->z}; }
        f64 mag = sqrt(d.x * d.x + d.y * d.y + d.z * d.z);
        if (mag != 0) { base->x += d.y / mag * (y - 0.5) * thick; base->y += -d.x / mag * (y - 0.5) * thick; }
        if (base->x >= x1) base->x = x1;
        if (base->y >= y1) base->y = y1;
        if (base->x < x0) base->x = x0;
        if (base->y < y0) base->y = y0;
        point = *base;
        int px = (int)((point.x - x0) / width * W), py = (int)((point.y - y0) / height * W); px -= px == W; py -= py == W; im[px][W - py - 1] = 0;
    }
    f64 t = now() - t0; int black = 0; for (int i = 0; i < W * W; i++) black += !((unsigned char *)im)[i]; SAY("%d %llu", black, (unsigned long long)fnv(im, sizeof im)); return t;
}

/* ---------------------------------------------------------------- hexiom */
enum { HC = 19, HEMPTY = 7, OPEN = 0, SOLVED = 1, IMPOSSIBLE = -1 };
typedef struct { signed char n, v[8]; } Cell;
typedef struct { Cell c[HC]; } Done;
static struct { int n, link[6]; } hx[HC];
static int tiles[8], hid[8][8], hn;
static bool chas(const Cell *c, int v) { for (int i = 0; i < c->n; i++) if (c->v[i] == v) return true; return false; }
static bool cremove(Cell *c, int v) { for (int i = 0; i < c->n; i++) if (c->v[i] == v) { for (c->n--; i < c->n; i++) c->v[i] = c->v[i + 1]; return true; } return false; }
static void cset(Cell *c, int v) { c->n = 1; c->v[0] = v; }
static bool constraint_pass(Done *d, int last) {
    bool changed = false; int left[8]; memcpy(left, tiles, sizeof left); static const int all[HC] = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18};
    const int *fc = last < 0 ? all : hx[last].link; int nf = last < 0 ? HC : hx[last].n;
    for (int a = 0; a < nf; a++) {
        int i = fc[a], vmin = 0, vmax = 0; if (d->c[i].n == 1) continue;
        for (int k = 0; k < hx[i].n; k++) { const Cell *c = &d->c[hx[i].link[k]]; if (c->n == 1) { if (c->v[0] != HEMPTY) { vmin++; vmax++; } } else vmax++; }
        for (int v = 0; v < 7; v++) if (v < vmin || v > vmax) changed |= cremove(&d->c[i], v);
    }
    for (int i = 0; i < HC; i++) if (d->c[i].n == 1) left[d->c[i].v[0]]--;
    for (int v = 0; v < 8; v++) {
        if (tiles[v] > 0 && left[v] == 0) { for (int i = 0; i < HC; i++) if (d->c[i].n != 1) changed |= cremove(&d->c[i], v); }
        else { int k = 0; for (int i = 0; i < HC; i++) k += chas(&d->c[i], v); if (tiles[v] == k) for (int i = 0; i < HC; i++) if (d->c[i].n != 1 && chas(&d->c[i], v)) { cset(&d->c[i], v); changed = true; } }
    }
    const int *fl = last < 0 ? all : &last; int nl = last < 0 ? HC : 1;
    for (int a = 0; a < nl; a++) {
        int i = fl[a]; if (d->c[i].n != 1) continue;
        int num = d->c[i].v[0], filled = 0, un[6], nu = 0;
        for (int k = 0; k < hx[i].n; k++) { int q = hx[i].link[k]; if (d->c[q].n == 1) filled += d->c[q].v[0] != HEMPTY; else un[nu++] = q; }
        if (!nu) continue;
        if (num == filled) { for (int k = 0; k < nu; k++) if (chas(&d->c[un[k]], HEMPTY)) { cset(&d->c[un[k]], HEMPTY); changed = true; } }
        else if (num == filled + nu) for (int k = 0; k < nu; k++) changed |= cremove(&d->c[un[k]], HEMPTY);
    }
    return changed;
}
static void hprint(const Done *d) {
    char *o = out;
    for (int y = 0; y < 5; y++) { for (int k = 0; k < abs(2 - y); k++) *o++ = ' '; for (int x = y > 2 ? y - 2 : 0; x < (y > 2 ? 5 : 3 + y); x++) { const Cell *c = &d->c[hid[y][x]]; *o++ = c->n == 1 ? c->v[0] != HEMPTY ? '0' + c->v[0] : '.' : '?'; *o++ = ' '; } *o++ = '|'; }
    *o = 0;
}
static int solved(const Done *d) {
    int t[8]; memcpy(t, tiles, sizeof t); bool exact = true, all = true;
    for (int i = 0; i < HC; i++) {
        const Cell *c = &d->c[i]; if (!c->n) return IMPOSSIBLE;
        if (c->n != 1) { all = false; continue; }
        int num = c->v[0], vmin = 0, vmax = 0; if (--t[num] < 0) return IMPOSSIBLE;
        if (num == HEMPTY) continue;
        for (int k = 0; k < hx[i].n; k++) { const Cell *q = &d->c[hx[i].link[k]]; if (q->n == 1) { if (q->v[0] != HEMPTY) { vmin++; vmax++; } } else vmax++; }
        if (num < vmin || num > vmax) return IMPOSSIBLE;
        if (num != vmin) exact = false;
    }
    if (!all || !exact) return OPEN;
    hprint(d); return SOLVED;
}
static int solve_step(const Done *d) {
    int id = -1; for (int i = 0; i < HC; i++) if (d->c[i].n != 1) { id = i; break; }
    if (id < 0) return solved(d);
    int mv[8], n = 0; const Cell *c = &d->c[id];
    for (int i = c->n - 1; i >= 0; i--) if (c->v[i] != HEMPTY) mv[n++] = c->v[i];
    if (chas(c, HEMPTY)) mv[n++] = HEMPTY;
    if (!n) return solved(d);
    for (int k = 0; k < n; k++) { Done e = *d; cset(&e.c[id], mv[k]); while (constraint_pass(&e, id)); int r = solved(&e); if (r == OPEN) r = solve_step(&e); if (r == SOLVED) return SOLVED; }
    return IMPOSSIBLE;
}
static f64 b_hexiom(void) {
    f64 t0 = now(); static const char *board = "3\n   4 . .\n  . . 2 .\n 4 3 2 . 4\n  2 2 3 .\n   4 2 4";
    Done d; hn = 0; memset(tiles, 0, sizeof tiles); memset(hid, -1, sizeof hid); const char *p = strchr(board, '\n') + 1;
    for (int i = 0; i < HC; i++) { d.c[i].n = 8; for (int v = 0; v < 8; v++) d.c[i].v[v] = v; }
    for (int y = 0; y < 5; y++) {
        const char *q = p + abs(2 - y);
        for (int x = y > 2 ? y - 2 : 0; x < (y > 2 ? 5 : 3 + y); x++, q += 2) { hid[y][x] = hn; int v = q[1] == '.' ? HEMPTY : q[1] - '0'; tiles[v]++; if (q[0] == '+') cset(&d.c[hn], v); hn++; }
        p = strchr(p, '\n'); if (p) p++;
    }
    static const int dx[] = {1, -1, 0, 0, 1, -1}, dy[] = {0, 0, 1, -1, 1, -1};
    for (int y = 0; y < 5; y++) for (int x = 0; x < 5; x++) if (hid[y][x] >= 0) { int i = hid[y][x]; hx[i].n = 0; for (int k = 0; k < 6; k++) { int a = x + dx[k], b = y + dy[k]; if (a >= 0 && b >= 0 && a < 5 && b < 5 && hid[b][a] >= 0) hx[i].link[hx[i].n++] = hid[b][a]; } }
    for (int v = 0; v < 8; v++) if (!tiles[v]) for (int i = 0; i < HC; i++) cremove(&d.c[i], v);
    while (constraint_pass(&d, -1));
    solve_step(&d); return now() - t0;
}

/* ---------------------------------------------------------------- deltablue */
enum { REQUIRED, STRONG_PREFERRED, PREFERRED, STRONG_DEFAULT, NORMAL, WEAK_DEFAULT, WEAKEST };
enum { STAY, EDIT, EQUAL, SCALE };
typedef struct Con Con;
typedef struct { Con **a; int n, cap, head; } List;
typedef struct Var { char name[12]; f64 value; List cons; Con *by; int mark, walk; bool stay; } Var;
struct Con { int kind, strength; Var *v1, *v2, *scale, *offset; int dir; bool sat; };
static int cur_mark;
static void push(List *l, Con *c) { if (l->n == l->cap) { l->cap = l->cap ? 2 * l->cap : 4; Con **a = get(l->cap * sizeof *a); if (l->n) memcpy(a, l->a, l->n * sizeof *a); l->a = a; } l->a[l->n++] = c; }
static void vremove(Var *v, Con *c) { List *l = &v->cons; for (int i = 0; i < l->n; i++) if (l->a[i] == c) { memmove(l->a + i, l->a + i + 1, (l->n - i - 1) * sizeof *l->a); l->n--; break; } if (v->by == c) v->by = 0; }
static Var *cin(Con *c) { return c->dir == 1 ? c->v1 : c->v2; }
static Var *cout_(Con *c) { return c->kind <= EDIT ? c->v1 : c->dir == 1 ? c->v2 : c->v1; }
static bool is_sat(Con *c) { return c->kind <= EDIT ? c->sat : c->dir != 0; }
static void unsat(Con *c) { c->sat = false; c->dir = 0; }
static void execute(Con *c) {
    if (c->kind == EQUAL) cout_(c)->value = cin(c)->value;
    else if (c->kind == SCALE) { if (c->dir == 1) c->v2->value = c->v1->value * c->scale->value + c->offset->value; else c->v1->value = (c->v2->value - c->offset->value) / c->scale->value; }
}
static void recalc(Con *c) {
    Var *o = cout_(c);
    if (c->kind <= EDIT) { o->walk = c->strength; o->stay = c->kind != EDIT; }
    else { Var *i = cin(c); o->walk = c->strength > i->walk ? c->strength : i->walk; o->stay = i->stay && (c->kind != SCALE || (c->scale->stay && c->offset->stay)); }
    if (o->stay) execute(c);
}
static void consuming(Var *v, List *l) { for (int i = 0; i < v->cons.n; i++) { Con *c = v->cons.a[i]; if (c != v->by && is_sat(c)) push(l, c); } }
static void choose(Con *c, int mark) {
    int s = c->strength;
    if (c->kind <= EDIT) { c->sat = c->v1->mark != mark && s < c->v1->walk; return; }
    if (c->v1->mark == mark) c->dir = c->v2->mark != mark && s < c->v2->walk ? 1 : -1;
    if (c->v2->mark == mark) c->dir = c->v1->mark != mark && s < c->v1->walk ? -1 : 0;
    if (c->v1->walk > c->v2->walk) c->dir = s < c->v1->walk ? -1 : 0; else c->dir = s < c->v2->walk ? 1 : -1;
}
static void incremental_remove(Con *c);
static Con *satisfy(Con *c, int mark) {
    choose(c, mark); if (!is_sat(c)) { if (c->strength == REQUIRED) puts("Could not satisfy a required constraint!"); return 0; }
    if (c->kind > EDIT) cin(c)->mark = mark;
    if (c->kind == SCALE) c->scale->mark = c->offset->mark = mark;
    Var *o = cout_(c); Con *over = o->by; if (over) unsat(over); o->by = c;
    List todo = {0}; push(&todo, c);
    while (todo.head < todo.n) { Con *d = todo.a[todo.head++]; if (cout_(d)->mark == mark) { incremental_remove(c); puts("Cycle encountered"); break; } recalc(d); consuming(cout_(d), &todo); }
    o->mark = mark; return over;
}
static void incremental_add(Con *c) { int mark = ++cur_mark; for (Con *o = satisfy(c, mark); o; ) o = satisfy(o, mark); }
static void incremental_remove(Con *c) {
    Var *o = cout_(c); unsat(c); vremove(c->v1, c); if (c->kind > EDIT) vremove(c->v2, c); if (c->kind == SCALE) { vremove(c->scale, c); vremove(c->offset, c); }
    o->by = 0; o->walk = WEAKEST; o->stay = true;
    List un = {0}; int cap = 16, n = 1, h = 0; Var **todo = malloc(cap * sizeof *todo); todo[0] = o;
    while (h < n) {
        Var *v = todo[h++]; for (int i = 0; i < v->cons.n; i++) if (!is_sat(v->cons.a[i])) push(&un, v->cons.a[i]);
        for (int i = 0; i < v->cons.n; i++) { Con *d = v->cons.a[i]; if (d != v->by && is_sat(d)) { recalc(d); if (n == cap) todo = realloc(todo, (cap *= 2) * sizeof *todo); todo[n++] = cout_(d); } }
    }
    free(todo); static const int weaker[] = {WEAKEST, WEAK_DEFAULT, NORMAL, STRONG_DEFAULT, PREFERRED, REQUIRED, -99}; int s = REQUIRED;
    do for (int i = 0; i < un.n; i++) { if (un.a[i]->strength == s) incremental_add(un.a[i]); s = weaker[s]; } while (s != WEAKEST);
}
static Var *var(const char *f, int i, f64 v) { Var *x = get(sizeof *x); memset(x, 0, sizeof *x); snprintf(x->name, sizeof x->name, f, i); x->value = v; x->walk = WEAKEST; x->stay = true; return x; }
static Con *con(int kind, Var *a, Var *b, Var *scale, Var *offset, int strength) {
    Con *c = get(sizeof *c); *c = (Con){kind, strength, a, b, scale, offset, 0, false}; push(&a->cons, c); if (b) push(&b->cons, c); if (scale) { push(&scale->cons, c); push(&offset->cons, c); }
    incremental_add(c); return c;
}
static List make_plan(Con *edit) {
    List todo = {0}, plan = {0}; if (is_sat(edit)) push(&todo, edit);
    int mark = ++cur_mark;
    while (todo.head < todo.n) {
        Con *c = todo.a[todo.head++]; Var *o = cout_(c), *i = cin(c);
        if (o->mark != mark && (c->kind <= EDIT || i->mark == mark || i->stay || !i->by)) { push(&plan, c); o->mark = mark; consuming(o, &todo); }
    }
    return plan;
}
static void change(Var *v, f64 x) { Con *e = con(EDIT, v, 0, 0, 0, PREFERRED); List p = make_plan(e); for (int i = 0; i < 10; i++) { v->value = x; for (int k = 0; k < p.n; k++) execute(p.a[k]); } if (is_sat(e)) incremental_remove(e); else vremove(v, e); }
static f64 b_deltablue(void) {
    enum { N = 100 }; f64 t0 = now(); cur_mark = 0; Var *prev = 0, *first = 0, *last = 0;
    for (int i = 0; i <= N; i++) { Var *v = var("v%d", i, 0); if (prev) con(EQUAL, prev, v, 0, 0, REQUIRED); if (!i) first = v; if (i == N) last = v; prev = v; }
    con(STAY, last, 0, 0, 0, STRONG_DEFAULT); Con *e = con(EDIT, first, 0, 0, 0, PREFERRED); List p = make_plan(e);
    for (int i = 0; i < 100; i++) { first->value = i; for (int k = 0; k < p.n; k++) execute(p.a[k]); if (last->value != i) puts("Chain test failed."); }
    int m1 = cur_mark; cur_mark = 0; Var *scale = var("scale", 0, 10), *offset = var("offset", 0, 1000), *src = 0, *dst = 0, *dests[N];
    for (int i = 0; i < N; i++) { src = var("src%d", i, i); dst = dests[i] = var("dst%d", i, i); con(STAY, src, 0, 0, 0, NORMAL); con(SCALE, src, dst, scale, offset, REQUIRED); }
    change(src, 17); if (dst->value != 1170) puts("Projection 1 failed");
    change(dst, 1050); if (src->value != 5) puts("Projection 2 failed");
    change(scale, 5); for (int i = 0; i < N - 1; i++) if (dests[i]->value != i * 5 + 1000) puts("Projection 3 failed");
    change(offset, 2000); for (int i = 0; i < N - 1; i++) if (dests[i]->value != i * 5 + 2000) puts("Projection 4 failed");
    drop_all(); f64 t = now() - t0; SAY("%d %d", m1, cur_mark); return t;
}

/* ---------------------------------------------------------------- raytrace */
static V add(V a, V b) { return (V){a.x + b.x, a.y + b.y, a.z + b.z}; }
static V sub(V a, V b) { return (V){a.x - b.x, a.y - b.y, a.z - b.z}; }
static V scl(V a, f64 k) { return (V){k * a.x, k * a.y, k * a.z}; }
static f64 dot(V a, V b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
static V cross(V a, V b) { return (V){a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x}; }
static V norm(V a) { return scl(a, 1.0 / sqrt(dot(a, a))); }
typedef struct { V p, v; } Ray;
typedef struct { bool plane, checks; V c, n; f64 r; V base; } Thing;
static struct { Thing o[8]; int n; V light[2]; int depth; } scene;
static Ray ray(V p, V v) { return (Ray){p, norm(v)}; }
static bool hit(const Thing *o, Ray r, f64 *t) {
    if (o->plane) { f64 v = dot(r.v, o->n); if (v == 0) return false; *t = 1 / -v; return true; }
    V cp = sub(o->c, r.p); f64 v = dot(cp, r.v), d = o->r * o->r - (dot(cp, cp) - v * v); if (d < 0) return false; *t = v - sqrt(d); return true;
}
static V addc(V a, f64 k, V b) { return (V){a.x + k * b.x, a.y + k * b.y, a.z + k * b.z}; }
static V colour(Ray r) {
    if (scene.depth > 3) return (V){0};
    scene.depth++; const Thing *o = 0; f64 t = 0, u; V c = {0};
    for (int i = 0; i < scene.n; i++) if (hit(&scene.o[i], r, &u) && u > -1e-05 && (!o || u < t)) { o = &scene.o[i]; t = u; }
    if (o) {
        V p = add(r.p, scl(r.v, t)), n = o->plane ? o->n : norm(sub(p, o->c)), b = o->base;
        if (o->checks && ((int)(fabs(p.x) + 0.5) + (int)(fabs(p.y) + 0.5) + (int)(fabs(p.z) + 0.5)) % 2) b = (V){0};
        c = addc(c, 0.2, colour(ray(p, sub(r.v, scl(scl(n, dot(r.v, n)), 2)))));
        f64 l = 0;
        for (int i = 0; i < 2; i++) {
            V d = sub(scene.light[i], p); Ray s = ray(p, d); bool seen = true;
            for (int k = 0; k < scene.n; k++) if (hit(&scene.o[k], s, &u) && u > 1e-05) { seen = false; break; }
            if (seen) { f64 a = dot(norm(d), n); if (a > 0) l += a; }
        }
        c = addc(c, 0.6 * (l < 1 ? l : 1), b); c = addc(c, 1.0 - 0.2 - 0.6, b);
    }
    scene.depth--; return c;
}
static unsigned char byte(f64 x) { int i = (int)(x * 255); return i < 0 ? 0 : i > 255 ? 255 : i; }
#ifndef RAY_WIDTH
#define RAY_WIDTH 100
#endif
static f64 b_raytrace(void) {
    enum { W = RAY_WIDTH }; f64 t0 = now(); static unsigned char im[W * W * 3]; memset(im, 0, sizeof im); scene.n = scene.depth = 0;
    scene.light[0] = (V){30, 30, 10}; scene.light[1] = (V){-10, 100, 30}; scene.o[scene.n++] = (Thing){.c = {1, 3, -10}, .r = 2, .base = {1, 1, 0}};
    for (int y = 0; y < 6; y++) scene.o[scene.n++] = (Thing){.c = {-3 - y * 0.4, 2.3, -5}, .r = 0.4, .base = {y / 6.0, 1 - y / 6.0, 0.5}};
    scene.o[scene.n++] = (Thing){.plane = true, .checks = true, .n = norm((V){0, 1, 0}), .base = {1, 1, 1}};
    f64 hw = tan(PI * (45 / 2.0) / 180.0), hh = 0.75 * hw, pw = hw * 2 / (W - 1), ph = hh * 2 / (W - 1); V eye = {0, 1.8, 10};
    Ray e = ray(eye, sub((V){0, 3, 0}, eye)); V right = norm(cross(e.v, (V){0, 1, 0})), up = norm(cross(right, e.v));
    for (int y = 0; y < W; y++) for (int x = 0; x < W; x++) {
        V c = colour(ray(e.p, add(add(e.v, scl(right, x * pw - hw)), scl(up, y * ph - hh)))); unsigned char *q = im + ((W - y - 1) * W + x) * 3;
        q[0] = byte(c.x); q[1] = byte(c.y); q[2] = byte(c.z);
    }
    f64 t = now() - t0; SAY("%llu", (unsigned long long)fnv(im, sizeof im)); return t;
}

/* ---------------------------------------------------------------- richards */
enum { I_IDLE = 1, I_WORK, I_HANDLERA, I_HANDLERB, I_DEVA, I_DEVB, K_DEV = 1000, K_WORK };
typedef struct Packet { struct Packet *link; int ident, kind, datum, data[4]; } Packet;
typedef struct Task { struct Task *link; int ident, priority; Packet *input; bool pending, waiting, holding; struct Task *(*fn)(struct Task *, Packet *); Packet *a, *b, *last; int x, count; } Task;
static struct { Task *tab[10], *list; int hold, qpkt; } wa;
static bool super_;
static Packet *packet(Packet *l, int i, int k) { Packet *p = get(sizeof *p); *p = (Packet){l, i, k, 0, {0}}; return p; }
static Packet *append(Packet *p, Packet *l) { p->link = 0; if (!l) return p; Packet *q = l; while (q->link) q = q->link; q->link = p; return l; }
static Task *wait_(Task *t) { t->waiting = true; return t; }
static Task *hold(Task *t) { wa.hold++; t->holding = true; return t->link; }
static Task *release(Task *s, int i) { Task *t = wa.tab[i]; t->holding = false; return t->priority > s->priority ? t : s; }
static Task *qpkt(Task *s, Packet *p) {
    Task *t = wa.tab[p->ident]; wa.qpkt++; p->link = 0; p->ident = s->ident;
    if (!t->input) { t->input = p; t->pending = true; if (t->priority > s->priority) return t; } else append(p, t->input);
    return s;
}
static Task *dev_fn(Task *t, Packet *p) { if (super_) t->last = p; if (!p) { p = t->a; if (!p) return wait_(t); t->a = 0; return qpkt(t, p); } t->a = p; return hold(t); }
static Task *handler_fn(Task *t, Packet *p) {
    if (super_) t->last = p;
    if (p) { if (p->kind == K_WORK) t->a = append(p, t->a); else t->b = append(p, t->b); }
    Packet *w = t->a; if (!w) return wait_(t);
    int c = w->datum; if (c >= 4) { t->a = w->link; return qpkt(t, w); }
    Packet *d = t->b; if (!d) return wait_(t);
    t->b = d->link; d->datum = w->data[c]; w->datum = c + 1; return qpkt(t, d);
}
static Task *idle_fn(Task *t, Packet *p) { if (super_) t->last = p; if (--t->count == 0) return hold(t); if (!(t->x & 1)) { t->x /= 2; return release(t, I_DEVA); } t->x = t->x / 2 ^ 0xd008; return release(t, I_DEVB); }
static Task *work_fn(Task *t, Packet *p) {
    if (super_) t->last = p;
    if (!p) return wait_(t);
    t->x = t->x == I_HANDLERA ? I_HANDLERB : I_HANDLERA; p->ident = t->x; p->datum = 0;
    for (int i = 0; i < 4; i++) { if (++t->count > 26) t->count = 1; p->data[i] = 'A' + t->count - 1; }
    return qpkt(t, p);
}
static void task(int i, int pr, Packet *in, bool pending, bool waiting, Task *(*fn)(Task *, Packet *), int x, int count) {
    Task *t = get(sizeof *t); *t = (Task){.link = wa.list, .ident = i, .priority = pr, .input = in, .pending = pending, .waiting = waiting, .fn = fn, .x = x, .count = count}; wa.list = wa.tab[i] = t;
}
static f64 richards(bool s) {
    f64 t0 = now(); super_ = s; memset(&wa, 0, sizeof wa); task(I_IDLE, 0, 0, false, false, idle_fn, 1, 10000);
    task(I_WORK, 1000, packet(packet(0, 0, K_WORK), 0, K_WORK), true, true, work_fn, I_HANDLERA, 0);
    task(I_HANDLERA, 2000, packet(packet(packet(0, I_DEVA, K_DEV), I_DEVA, K_DEV), I_DEVA, K_DEV), true, true, handler_fn, 0, 0);
    task(I_HANDLERB, 3000, packet(packet(packet(0, I_DEVB, K_DEV), I_DEVB, K_DEV), I_DEVB, K_DEV), true, true, handler_fn, 0, 0);
    task(I_DEVA, 4000, 0, false, true, dev_fn, 0, 0); task(I_DEVB, 5000, 0, false, true, dev_fn, 0, 0);
    for (Task *t = wa.list; t; ) {
        if (t->holding || (!t->pending && t->waiting)) { t = t->link; continue; }
        Packet *m = 0; if (t->pending && t->waiting) { m = t->input; t->input = m->link; t->pending = t->input != 0; t->waiting = t->holding = false; }
        t = t->fn(t, m);
    }
    drop_all(); f64 t = now() - t0; SAY("%d %d", wa.hold, wa.qpkt); return t;
}
static f64 b_richards(void) { return richards(false); }
static f64 b_richards_super(void) { return richards(true); }

/* ---------------------------------------------------------------- scimark */
typedef struct { f64 m[17]; int i, j; } Rnd;
static void rinit(Rnd *r, int s) { f64 j0 = s % 65536, j1 = s / 65536.0, k0 = 9069, k1 = 9069 / 65536.0; for (int i = 0; i < 17; i++) { f64 js = j0 * k0; j1 = fmod(js / 65536 + j0 * k1 + j1 * k0, 32768); j0 = fmod(js, 65536); r->m[i] = j0 + 65536 * j1; } r->i = 4; r->j = 16; }
static f64 rnext(Rnd *r) { f64 k = r->m[r->i] - r->m[r->j]; if (k < 0) k += 2147483647; r->m[r->j] = k; r->i = r->i ? r->i - 1 : 16; r->j = r->j ? r->j - 1 : 16; return 1.0 / 2147483647.0 * k; }
static f64 b_sor(void) {
    enum { N = 100 }; f64 t0 = now(), *G = calloc(N * N, sizeof *G);
    for (int p = 0; p < 10; p++) for (int y = 1; y < N - 1; y++) for (int x = 1; x < N - 1; x++) G[y * N + x] = 1.25 * 0.25 * (G[(y - 1) * N + x] + G[(y + 1) * N + x] + G[y * N + x - 1] + G[y * N + x + 1]) + (1.0 - 1.25) * G[y * N + x];
    f64 t = now() - t0, s = 0; for (int i = 0; i < N * N; i++) s += G[i]; free(G); SAY("%.17g", s); return t;
}
static f64 b_sparse_mat_mult(void) {
    enum { N = 1000, NR = 50 }; f64 *x = calloc(N, 8), *y = calloc(N, 8), *val = calloc(N * NR, 8); int *col = calloc(N * NR, 4), *row = calloc(N + 1, 4);
    for (int r = 0; r < N; r++) { int step = r / NR; row[r + 1] = row[r] + NR; if (step < 1) step = 1; for (int i = 0; i < NR; i++) col[row[r] + i] = i * step; }
    f64 t0 = now(); for (int r = 0; r < N; r++) { f64 s = 0; for (int i = row[r]; i < row[r + 1]; i++) s += x[col[i]] * val[i]; y[r] = s; }
    f64 t = now() - t0, s = 0; for (int i = 0; i < N; i++) s += y[i]; free(x); free(y); free(val); free(col); free(row); SAY("%.17g", s); return t;
}
static f64 b_monte_carlo(void) { f64 t0 = now(); Rnd r; rinit(&r, 113); int n = 0; for (int i = 0; i < 100000; i++) { f64 x = rnext(&r), y = rnext(&r); if (x * x + y * y <= 1.0) n++; } f64 v = (f64)n / 100000 * 4.0, t = now() - t0; SAY("%.17g", v); return t; }
static f64 b_lu(void) {
    enum { N = 100 }; static f64 A[N][N], B[N][N], *a[N]; int piv[N]; Rnd r; rinit(&r, 7); for (int y = 0; y < N; y++) for (int x = 0; x < N; x++) A[y][x] = rnext(&r);
    f64 t0 = now(); memcpy(B, A, sizeof B); for (int i = 0; i < N; i++) a[i] = B[i];
    for (int j = 0; j < N; j++) {
        int jp = j; f64 t = fabs(a[j][j]); for (int i = j + 1; i < N; i++) { f64 ab = fabs(a[i][j]); if (ab > t) { jp = i; t = ab; } }
        piv[j] = jp; if (a[jp][j] == 0) { SAY("zero pivot"); return 1; }
        if (jp != j) { f64 *q = a[j]; a[j] = a[jp]; a[jp] = q; }
        f64 rec = 1.0 / a[j][j]; for (int k = j + 1; k < N; k++) a[k][j] *= rec;
        for (int i = j + 1; i < N; i++) for (int k = j + 1; k < N; k++) a[i][k] -= a[i][j] * a[j][k];
    }
    f64 t = now() - t0, s = 0; int ps = 0; for (int i = 0; i < N; i++) { ps = (ps * 31 + piv[i]) % 1000003; for (int k = 0; k < N; k++) s += a[i][k] * (i - k); } SAY("%.17g %d", s, ps); return t;
}
static void fft(int N, f64 *d, int dir) {
    int n = N / 2, logn = 0; while (1 << logn < n) logn++;
    for (int i = 0, j = 0; i < n - 1; i++) { int k = n >> 1; if (i < j) { f64 a = d[2 * i], b = d[2 * i + 1]; d[2 * i] = d[2 * j]; d[2 * i + 1] = d[2 * j + 1]; d[2 * j] = a; d[2 * j + 1] = b; } while (k <= j) { j -= k; k >>= 1; } j += k; }
    for (int bit = 0, dual = 1; bit < logn; bit++, dual *= 2) {
        f64 wr = 1, wi = 0, th = 2.0 * dir * PI / (2.0 * dual), s = sin(th), t = sin(th / 2.0), s2 = 2.0 * t * t;
        for (int b = 0; b < n; b += 2 * dual) { int i = 2 * b, j = 2 * (b + dual); f64 a = d[j], c = d[j + 1]; d[j] = d[i] - a; d[j + 1] = d[i + 1] - c; d[i] += a; d[i + 1] += c; }
        for (int a = 1; a < dual; a++) {
            f64 r = wr - s * wi - s2 * wr, q = wi + s * wr - s2 * wi; wr = r; wi = q;
            for (int b = 0; b < n; b += 2 * dual) { int i = 2 * (b + a), j = 2 * (b + a + dual); f64 x = d[j], y = d[j + 1], u = wr * x - wi * y, v = wr * y + wi * x; d[j] = d[i] - u; d[j + 1] = d[i + 1] - v; d[i] += u; d[i + 1] += v; }
        }
    }
}
static f64 b_fft(void) {
    enum { N = 2048 }; static f64 v[N], x[N]; Rnd r; rinit(&r, 7); for (int i = 0; i < N; i++) v[i] = rnext(&r);
    f64 t0 = now(); memcpy(x, v, sizeof x); for (int c = 0; c < 50; c++) { fft(N, x, -1); fft(N, x, 1); f64 k = 1 / (N / 2.0); for (int i = 0; i < N; i++) x[i] *= k; }
    f64 t = now() - t0, s = 0; for (int i = 0; i < N; i++) s += x[i] * i; SAY("%.17g", s); return t;
}

int main(int argc, char **argv) {
#define B(n) {#n, b_##n}
    static const struct { const char *name; f64 (*f)(void); } all[] = {B(barnes_hut), B(chaos), B(deltablue), B(fannkuch), B(float), B(generators), B(go), B(hexiom), B(meteor_contest), B(nbody), B(nqueens), B(pidigits), B(raytrace), B(richards), B(richards_super), B(sor), B(sparse_mat_mult), B(monte_carlo), B(lu), B(fft), B(spectral_norm)};
    f64 secs = argc > 1 ? atof(argv[1]) : 0.4;
    for (size_t i = 0; i < sizeof all / sizeof *all; i++) {
        bool want = argc < 3; for (int a = 2; a < argc; a++) want |= !strcmp(argv[a], all[i].name);
        if (!want) continue;
        f64 best = 1e9, t0 = now(); do { f64 t = all[i].f(); if (t < best) best = t; } while (now() - t0 < secs);
        printf("%s\t%.6f\t%s\n", all[i].name, best * 1000, out); fflush(stdout);
    }
}
