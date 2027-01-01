#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <stdbool.h>
#include <time.h>
typedef double f64; typedef struct { f64 x,y,z; } V;
#define PI 3.14159265358979323846
static f64 now(){struct timespec t;clock_gettime(CLOCK_MONOTONIC,&t);return t.tv_sec+t.tv_nsec*1e-9;}
static V add(V a, V b) { return (V){a.x + b.x, a.y + b.y, a.z + b.z}; }
static V sub(V a, V b) { return (V){a.x - b.x, a.y - b.y, a.z - b.z}; }
static V scl(V a, f64 k) { return (V){k * a.x, k * a.y, k * a.z}; }
static f64 dot(V a, V b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
static V cross(V a, V b) { return (V){a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x}; }
static V norm(V a) { return scl(a, 1.0 / sqrt(dot(a, a))); }
typedef struct { V p, v; } Ray;
#ifdef BOX      /* every vector and object is its own heap object with a header, things are reached through pointers */
typedef struct { long rc; void *ty; V v; } Bx;
typedef struct { long rc; void *ty; Bx *c, *n; f64 r; } Obj;
typedef struct { long rc; void *ty; Bx base; bool checks; } Surf;
typedef struct { Obj *o; Surf *s; } Pair; typedef struct { long rc; void *ty; long n; Pair *it; } List;
static int SPH, PLA;
static struct { List *o; V light[2]; long depth; } scene;
static Bx *bx(V v){ malloc(48); Bx*b=malloc(sizeof*b); *b=(Bx){1,0,v}; return b; }
#define N scene.o->n
#define O(i) scene.o->it[i].o
#define PLANE(o) ((o)->ty==&PLA)
#define C_(o) (o)->c->v
#define N_(o) (o)->n->v
#define THING Obj
#else
typedef struct { bool plane, checks; V c, n; f64 r; V base; } Thing;
static struct { Thing o[8]; int n; V light[2]; int depth; } scene;
#define N scene.n
#define O(i) (&scene.o[i])
#define PLANE(o) (o)->plane
#define C_(o) (o)->c
#define N_(o) (o)->n
#define THING Thing
#endif
#ifdef RC
#define INC(p) do{ int*r_=(int*)(p); if(*r_>=0) ++*r_; asm volatile("":::"memory"); }while(0)
#define DEC(p) do{ int*r_=(int*)(p); if(*r_>=0 && --*r_==0) abort(); }while(0)
#else
#define INC(p)
#define DEC(p)
#endif
#ifdef CALL     /* the test is a function that is not inlined, with the ray in memory */
#define HIT __attribute__((noinline)) static
#else
#define HIT static inline
#endif
static Ray ray(V p, V v) { return (Ray){p, norm(v)}; }
HIT bool hit(const THING *o, const Ray *r, f64 *t) {
    if (PLANE(o)) { f64 v = dot(r->v, N_(o)); if (v == 0) return false; *t = 1 / -v; return true; }
    V cp = sub(C_(o), r->p); f64 v = dot(cp, r->v), d = o->r * o->r - (dot(cp, cp) - v * v); if (d < 0) return false; *t = v - sqrt(d); return true;
}
static V addc(V a, f64 k, V b) { return (V){a.x + k * b.x, a.y + k * b.y, a.z + k * b.z}; }
static V colour(Ray r) {
    if (scene.depth > 3) return (V){0};
    scene.depth++; const THING *o = 0; int at = 0; f64 t = 0, u; V c = {0};
    for (int i = 0; i < N; i++) { THING *q = O(i); INC(q); if (hit(q, &r, &u) && u > -1e-05 && (!o || u < t)) { o = q; t = u; at = i; } DEC(q); }
    if (o) {
#ifdef BOX
        Surf *sf = scene.o->it[at].s; V b = sf->base.v; bool checks = sf->checks;
#else
        V b = o->base; bool checks = o->checks;
#endif
        V p = add(r.p, scl(r.v, t)), n = PLANE(o) ? N_(o) : norm(sub(p, C_(o)));
        if (checks && ((int)(fabs(p.x) + 0.5) + (int)(fabs(p.y) + 0.5) + (int)(fabs(p.z) + 0.5)) % 2) b = (V){0};
        c = addc(c, 0.2, colour(ray(p, sub(r.v, scl(scl(n, dot(r.v, n)), 2)))));
        f64 l = 0;
        for (int i = 0; i < 2; i++) {
            V li = scene.light[i], d = sub(li, p); Ray s = ray(p, d); bool seen = true;
            for (int k = 0; k < N; k++) {
#ifdef INLOOP   /* as the Python program says it: a new ray for each object */
                asm volatile("" : "+x"(li.x), "+x"(li.y), "+x"(li.z)); s = ray(p, sub(li, p));
#endif
                THING *q = O(k); INC(q); bool h = hit(q, &s, &u) && u > 1e-05; DEC(q); if (h) { seen = false; break; } }
            if (seen) { f64 a = dot(norm(d), n); if (a > 0) l += a; }
        }
        c = addc(c, 0.6 * (l < 1 ? l : 1), b); c = addc(c, 1.0 - 0.2 - 0.6, b);
    }
    scene.depth--; return c;
}
static unsigned char byte(f64 x) { int i = (int)(x * 255); return i < 0 ? 0 : i > 255 ? 255 : i; }
static void put(int i, bool plane, bool checks, V c, V n, f64 r, V base) {
#ifdef BOX
    if (!i) { scene.o = malloc(sizeof(List)); *scene.o = (List){1,0,8,malloc(8*sizeof(Pair))}; }
    Obj *o = malloc(sizeof *o); *o = (Obj){1, plane ? &PLA : &SPH, bx(c), bx(n), r}; Surf *s = malloc(sizeof *s); s->base.v = base; s->checks = checks; scene.o->it[i] = (Pair){o, s};
#else
    scene.o[i] = (Thing){plane, checks, c, n, r, base}; scene.n = i + 1;
#endif
}
static unsigned char im[30000];
static f64 run(void) {
    enum { W = 100 }; f64 t0 = now(); scene.depth = 0;
    scene.light[0] = (V){30, 30, 10}; scene.light[1] = (V){-10, 100, 30};
    f64 hw = tan(PI * (45 / 2.0) / 180.0), hh = 0.75 * hw, pw = hw * 2 / (W - 1), ph = hh * 2 / (W - 1); V eye = {0, 1.8, 10};
    Ray e = ray(eye, sub((V){0, 3, 0}, eye)); V right = norm(cross(e.v, (V){0, 1, 0})), up = norm(cross(right, e.v));
    for (int y = 0; y < W; y++) for (int x = 0; x < W; x++) {
        V c = colour(ray(e.p, add(add(e.v, scl(right, x * pw - hw)), scl(up, y * ph - hh)))); unsigned char *q = im + ((W - y - 1) * W + x) * 3;
        q[0] = byte(c.x); q[1] = byte(c.y); q[2] = byte(c.z);
    }
    return now() - t0;
}
int main(void) {
    put(0, 0, 0, (V){1,3,-10}, (V){0}, 2, (V){1,1,0});
    for (int y = 0; y < 6; y++) put(y+1, 0, 0, (V){-3 - y * 0.4, 2.3, -5}, (V){0}, .4, (V){y / 6.0, 1 - y / 6.0, 0.5});
    put(7, 1, 1, (V){0}, norm((V){0, 1, 0}), 0, (V){1,1,1});
    f64 b = 1, t0 = now(); while (now() - t0 < .5) { f64 t = run(); if (t < b) b = t; }
    unsigned h = 0; for (int i = 0; i < 30000; i++) h = h * 31 + im[i]; printf("%.3f ms  %u\n", b * 1e3, h); return 0;
}
