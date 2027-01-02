/* Threads for loops whose iterations do not depend on each other (parallel.py).  The thread that calls holds the GIL all the time; the others run code that
   touches no Python object, so that they need nothing of the interpreter.  What the loop writes is copied before; if an iteration fails, all of it is put back
   and the caller runs the ordinary loop, which then raises the exception (or lets Python go on) where it should. */
#include <pthread.h>
#include <sched.h>
#include <signal.h>
#include <time.h>
typedef i64 (*par_fn)(void*env,i64 lo,i64 hi,i64*out);
/* What a loop touches.  kind 0: n items of `size` bytes from `base`; 1: the same for each of the n lists in the list `base`, whose storage is of kind `size`.
   write: an iteration v writes the item (or in the list) number v+off; else any item may be read.
   write 2: nothing in the loop can fail, so that nothing has to be put back */
typedef struct { i64 kind,write,base,n,size,off; } ParSpan;
typedef struct { char*lo,*hi; } ParMem;
typedef struct { char*to; i64*start; } ParSave;
enum { PAR_SPANS=32, PAR_OUTS=16 };
static struct {
    pthread_mutex_t m; pthread_cond_t wake,done; int threads,ready; u64 job; int open,inside;
    par_fn f; void*env; ParSpan*w; int nw,nout; ParSave*save; const char*op; i64 lo,hi; i64 next,first; int failed; i64 chunk; i64 out[PAR_OUTS];
    i64 (*saved)[2]; i64 nsaved,maxsaved;
} P={.m=PTHREAD_MUTEX_INITIALIZER,.wake=PTHREAD_COND_INITIALIZER,.done=PTHREAD_COND_INITIALIZER};
static int par_eager;                                /* FASTPY_THREADS=n!: share everything, however short, and the last iterations first, for tests */
static i64 par_runs;                                 /* how often a loop was shared: for tests */
static i64 par_now(void){ struct timespec t; clock_gettime(CLOCK_MONOTONIC,&t); return t.tv_sec*1000000000ll+t.tv_nsec; }
static char*par_row(ParSpan*s,i64 k,i64*bytes){ NList*l=((NList**)((PyListObject*)s->base)->ob_item)[k]; *bytes=l->n*(s->size=='?'?1:8); return (char*)l->data; }
/* the part of a that the iterations a..b write, clipped */
static int par_clip(ParSpan*s,i64*a,i64*b){ *a+=s->off; *b+=s->off; if(*a<0) *a=0; if(*b>s->n) *b=s->n; return *a<*b; }
static void par_copy(int back,i64 a,i64 b){
    for(int k=0;k<P.nw;k++){ ParSpan*s=P.w+k; i64 x=a,y=b,z=P.lo+s->off; if(z<0) z=0; if(!par_clip(s,&x,&y)) continue;
        if(!s->kind){ char*p=(char*)s->base+x*s->size,*q=P.save[k].to+(x-z)*s->size; if(back) memcpy(p,q,(y-x)*s->size); else memcpy(q,p,(y-x)*s->size); }
        else for(i64 r=x;r<y;r++){ i64 n; char*p=par_row(s,r,&n),*q=P.save[k].to+P.save[k].start[r-z]; if(back) memcpy(p,q,n); else memcpy(q,p,n); } } }
static int par_add(i64*to,const i64*v){ int bad=0; for(int k=0;k<P.nout;k++) if(P.op[k]=='+') bad|=__builtin_add_overflow(to[k],v[k],to+k); else if(P.op[k]=='^') to[k]^=v[k]; else to[k]|=v[k]; return bad; }
static int par_chunk(i64 a,i64 b,i64*sum){ i64 o[PAR_OUTS];
    if(P.maxsaved){ i64 k=__atomic_fetch_add(&P.nsaved,1,__ATOMIC_RELAXED); if(k>=P.maxsaved) return 1; P.saved[k][0]=a; P.saved[k][1]=b; par_copy(0,a,b); }
    return P.f(P.env,a,b,o)||par_add(sum,o); }
static void par_share(void){ i64 sum[PAR_OUTS]={0}; int bad=0;
    while(!bad&&!__atomic_load_n(&P.failed,__ATOMIC_RELAXED)){ i64 a=__atomic_fetch_add(&P.next,P.chunk,__ATOMIC_RELAXED); if(a>=P.hi) break; if(par_eager) a=P.first+P.hi-1-a; bad=par_chunk(a,a+P.chunk<P.hi?a+P.chunk:P.hi,sum); }
    pthread_mutex_lock(&P.m); if(bad||par_add(P.out,sum)) __atomic_store_n(&P.failed,1,__ATOMIC_RELAXED); pthread_mutex_unlock(&P.m); }
static void*par_thread(void*_){ u64 seen=0; pthread_mutex_lock(&P.m);
    for(;;){ while(!P.open||P.job==seen) pthread_cond_wait(&P.wake,&P.m); seen=P.job; P.inside++; pthread_mutex_unlock(&P.m); par_share(); pthread_mutex_lock(&P.m); if(!--P.inside) pthread_cond_signal(&P.done); } return NULL; }
static void par_forked(void){ pthread_mutex_init(&P.m,NULL); pthread_cond_init(&P.wake,NULL); pthread_cond_init(&P.done,NULL); P.ready=P.inside=P.open=0; }
static int par_start(void){                          /* -> how many threads there are, with this one */
    static int once; if(!once){ once=1; pthread_atfork(NULL,NULL,par_forked); }
    if(!P.threads){ const char*e=getenv("FASTPY_THREADS"); cpu_set_t c; int n=e?atoi(e):sched_getaffinity(0,sizeof c,&c)?1:CPU_COUNT(&c); P.threads=n<1?1:n>256?256:n; par_eager=e&&strchr(e,'!'); }
    if(!P.ready){ sigset_t all,old; sigfillset(&all); pthread_sigmask(SIG_SETMASK,&all,&old); int n=1; pthread_attr_t a; pthread_attr_init(&a); pthread_attr_setdetachstate(&a,PTHREAD_CREATE_DETACHED);
        while(n<P.threads){ pthread_t t; if(pthread_create(&t,&a,par_thread,NULL)) break; n++; } pthread_attr_destroy(&a); pthread_sigmask(SIG_SETMASK,&old,NULL); P.threads=n; P.ready=1; }
    return P.threads; }
static int par_order(const void*a,const void*b){ const char*x=((ParMem*)a)->lo,*y=((ParMem*)b)->lo; return x<y?-1:x>y; }
/* Is no memory that is written used in another way too?  (`Apart` in theorems/library/parallel.lean) */
static int par_apart(ParSpan*s,int n){ i64 nw=0,nr=0; int ok=0;
    for(int k=0;k<n;k++){ i64 c=s[k].kind?s[k].n:1; if(s[k].write) nw+=c; else nr+=c; }
    if(!nw) return 1;
    ParMem*w=malloc((nw+nr)*sizeof*w),*r=w+nw; if(!w) return 0; i64 a=0,b=0;
    for(int k=0;k<n;k++){ ParSpan*x=s+k; ParMem*to=x->write?w+a:r+b; i64 m=0;
        if(!x->kind) to[m++]=(ParMem){(char*)x->base,(char*)x->base+x->n*x->size};
        else for(i64 i=0;i<x->n;i++){ PyObject*l=((PyListObject*)x->base)->ob_item[i]; if(!l||Py_TYPE(l)!=RT->nlist[x->size]) goto out; i64 z; char*p=par_row(x,i,&z); if(z) to[m++]=(ParMem){p,p+z}; }
        if(x->write) a+=m; else b+=m; }
    qsort(w,a,sizeof*w,par_order); for(i64 i=1;i<a;i++) if(w[i].lo<w[i-1].hi) goto out;
    for(i64 i=0;i<b;i++){ i64 l=0,h=a; while(l<h){ i64 m=(l+h)/2; if(w[m].hi<=r[i].lo) l=m+1; else h=m; } if(l<a&&w[l].lo<r[i].hi) goto out; }
    ok=1;
out: free(w); return ok; }
/* 1: all iterations lo..hi-1 are done, and out has what they add up to; 0: nothing has changed.  site: [how many calls to leave out, how many the last time, how many iterations that one had]:
   a call with many more iterations is worth another look */
static i64 c_par(par_fn f,void*env,i64 lo,i64 hi,ParSpan*s,i64 n,i64*out,i64 nout,const char*op,i64*site){
    if(hi-lo<2) return 0;
    if(site[0]>0&&!par_eager&&(hi-lo)/2<=site[2]){ site[0]--; return 0; }
    if(par_start()<2) return 0;
    if(P.open||!par_apart(s,(int)n)) return 0;
    ParSpan w[PAR_SPANS]; ParSave save[PAR_SPANS]; int nw=0,keep=0; i64 ok=0; for(int k=0;k<n;k++) if(s[k].write){ keep|=s[k].write==1; w[nw++]=s[k]; }
    memset(save,0,sizeof save); P.f=f; P.env=env; P.w=w; P.nw=nw; P.save=save; P.op=op; P.nout=(int)nout; P.lo=lo; P.hi=hi; P.failed=0; P.nsaved=0; P.saved=NULL; memcpy(P.out,out,nout*8);
    for(int k=0;k<nw&&keep;k++){ i64 a=lo,b=hi,z=0; if(!par_clip(w+k,&a,&b)) continue;
        if(!w[k].kind) z=(b-a)*w[k].size; else { if(!(save[k].start=malloc((b-a)*8))) goto out; for(i64 r=a;r<b;r++){ i64 y; par_row(w+k,r,&y); save[k].start[r-a]=z; z+=y; } }
        if(!(save[k].to=malloc(z+1))) goto out; }
    if(!keep) P.maxsaved=0; else P.maxsaved=(hi-lo<4096?hi-lo:4096)+64; if(keep&&!(P.saved=malloc(P.maxsaved*16))) goto out;
    { i64 t0=par_now(),t=0,a=lo,c=1,sum[PAR_OUTS]={0}; int bad=0;          /* some iterations here, to see how long they take */
      while(a<hi&&t<20000&&!bad&&!par_eager){ i64 b=a+c<hi?a+c:hi; bad=par_chunk(a,b,sum); a=b; c*=2; t=par_now()-t0; }
      bad|=par_add(P.out,sum);
      if(bad) P.failed=1;
      else if(a<hi&&!par_eager&&(double)t/(a-lo)*(hi-a)<40000){ if(par_chunk(a,hi,P.out)) P.failed=1; a=hi; }
      if(!P.failed&&a<hi){
        P.next=P.first=a; P.chunk=(hi-a)/(P.threads*8); if(P.chunk<1||par_eager) P.chunk=1; par_runs++;
        pthread_mutex_lock(&P.m); P.job++; P.open=1; pthread_cond_broadcast(&P.wake); pthread_mutex_unlock(&P.m);
        par_share();
        pthread_mutex_lock(&P.m); P.open=0; while(P.inside) pthread_cond_wait(&P.done,&P.m); pthread_mutex_unlock(&P.m); site[1]=0; }
      else { site[2]=hi-lo; site[1]=site[1]?site[1]*2<1024?site[1]*2:1024:1; site[0]=site[1]; }                  /* not worth it, or an exception: the next calls are likely the same */
      if(P.failed){ if(keep) for(i64 k=P.nsaved<P.maxsaved?P.nsaved:P.maxsaved;k--;) par_copy(1,P.saved[k][0],P.saved[k][1]); }
      else { memcpy(out,P.out,nout*8); ok=1; } }
out: for(int k=0;k<nw;k++){ free(save[k].to); free(save[k].start); } free(P.saved); return ok; }
static PyObject*par_count(PyObject*_,PyObject*a){ return PyLong_FromLongLong(par_runs); }
/* The functions of rt_core.c without exceptions: they fail, and nothing else */
static Rf c_q_pow_f(f64 a,f64 b){ if(a>0&&isfinite(a)&&isfinite(b)){ f64 r=pow(a,b); if(isfinite(r)) return (Rf){0,r}; } return BAD(Rf); }
static Rf c_q_math(i64 k,f64 x){ f64 r; if(isfinite(x)) switch(k){ case 0:return (Rf){0,sin(x)}; case 1:return (Rf){0,cos(x)}; case 5:return (Rf){0,atan(x)}; case 10:return (Rf){0,tanh(x)};
    case 3:r=exp(x); if(isfinite(r)) return (Rf){0,r}; break; case 4:if(x>0) return (Rf){0,log(x)}; break; } return BAD(Rf); }
static Ri c_q_pow_i(i64 b,i64 e){ i64 r; return e<0||powi_i64(b,e,&r)?BAD(Ri):(Ri){0,r}; }
static Ri c_q_shl(i64 a,i64 n){ return a?BAD(Ri):(Ri){0,0}; }
static Rf c_q_truediv(i64 a,i64 b){ i64 m=1ll<<53; return b&&a>=-m&&a<=m&&b>=-m&&b<=m?(Rf){0,(f64)a/(f64)b}:BAD(Rf); }
static Ri c_q_f2i(f64 x){ return x>=-0x1p63&&x<0x1p63?(Ri){0,(i64)x}:BAD(Ri); }

/* Functions of numbers only, which run without the GIL if Python has other threads (free.py).  Another thread may then keep it for 5 ms, so that it must be worth it:
   gil_last has how long each function took lately (0: it has not run). */
enum { GIL_SITES=4096, GIL_WORTH=100000, GIL_PUTS=16 };
static i64 gil_last[GIL_SITES],gil_runs; static __thread PyThreadState*gil_state; static __thread i64 gil_since;
static int gil_alone(void){ PyThreadState*t=PyInterpreterState_ThreadHead(PyInterpreterState_Get()); return !t||!PyThreadState_Next(t); }
/* -> 0: it keeps the GIL; or when it let go of it */
static i64 gil_again; static __thread int gil_done;      /* gil_again: how often a call failed without the GIL and ran again */
static unsigned char gil_fails[GIL_SITES]; static int gil_skip[GIL_SITES];      /* a function that often fails without the GIL is tried less and less often */
/* The copy that needs no Python has another use: memory of its own is cheaper than that of Python, and parts of it go back at once (region.py).  So a function that makes objects
   (SOLO) may run that copy while it keeps the GIL, also when there are no other threads.  Which of the two is faster is measured: solo_ns, plain_ns. */
enum { SOLO=1<<20, SOLO_LONG=100000000, SOLO_SHORT=3000, SOLO_AGAIN=256 };
static i64 solo_ns[GIL_SITES],plain_ns[GIL_SITES],solo_runs; static u32 solo_tick[GIL_SITES]; static __thread int solo; static __thread i64 solo_site; static __thread i64 solo_at;
static int solo_wins(i64 k){ static int how=-1; if(how<0){ const char*e=getenv("FASTPY_SOLO"); how=e&&!strcmp(e,"off")?0:e&&!strcmp(e,"always")?2:1; } if(how!=1) return how;
    i64 a=solo_ns[k],b=plain_ns[k]; if(!a) return 1; if(!b) return a>SOLO_LONG; int again=++solo_tick[k]%SOLO_AGAIN==0; return (a<=b)^(again&&(a<b?b<3*a:a<3*b)); }
static void time_note(i64*at,i64 t){ i64 old=*at; t=old?(3*old+t)/4:t; *at=t>0?t:1; }
static void solo_over(i64 k){ if(solo) time_note(&solo_ns[k],par_now()-solo_at); else PyEval_RestoreThread(gil_state); }
static i64 c_gil_may(i64 k){ int own=k>=SOLO; k&=GIL_SITES-1; static int off=-1; if(off<0){ const char*e=getenv("FASTPY_FREE"); off=e&&!strcmp(e,"off")?1:e&&!strcmp(e,"always")?2:0; gil_always=off==2; }
    stack_here(); cells_here(); gil_since=0; gil_done=0; solo=0; if(off==1) return 0; int alone=off!=2&&gil_alone(); if(alone&&!own) return 0;
    if(off!=2&&gil_skip[k]>0){ gil_skip[k]--; return 0; }
    if(own&&alone&&plain_ns[k]&&plain_ns[k]<SOLO_SHORT&&++solo_tick[k]%SOLO_AGAIN) return 0;      /* (over at once: not even worth looking at the clock) */
    i64 t=par_now(); if(alone||(off!=2&&gil_last[k]&&gil_last[k]<GIL_WORTH)){ if(own&&solo_wins(k)){ solo=1; solo_at=t; solo_site=k; return t; } gil_since=t; return 0; } return t; }
static void gil_note(i64 k,i64 t){ i64 old=gil_last[k]; t=old&&t<old?(t+old)/2:t; gil_last[k]=t>0?t:1; }      /* (a short call after a long one: the next may be long again) */
static void gil_leave(void){ if(solo){ solo_runs++; return; } gil_runs++; gil_state=PyEval_SaveThread(); }
static i64 c_gil_drop(i64 k){ i64 t=c_gil_may(k); if(t) gil_leave(); return t; }
/* The same in two steps, for a call that needs copies of what it is given: what is to be made between them must not take long compared to what the call does. */
static i64 c_gil_ask(i64 k){ i64 t=c_gil_may(k); if(t) gil_since=t; return t; }
static int gil_dear(i64 k,i64 ns){ k&=GIL_SITES-1; return !gil_always&&gil_last[k]&&4*ns>gil_last[k]; }
static i64 c_gil_go(void){ gil_since=0; gil_leave(); return par_now(); }
static void c_gil_take(i64 k,i64 since){ k&=GIL_SITES-1; i64 t=par_now()-since; own_end(); solo_over(k); gil_done=1; gil_note(k,t); stack_here(); if(gil_fails[k]) gil_fails[k]--; }
static void gil_rarely(i64 k){ if(gil_fails[k]<12) gil_fails[k]+=2; gil_skip[k]=1<<gil_fails[k]; }
static void c_gil_undo(void){ own_end(); if(solo) gil_rarely(solo_site); gil_since=par_now(); }      /* (it would cost too much to copy what it is given) */
/* like gil_take, when the call has made an object: -> the same as an object of Python.  An argument itself, which the caller still has, is that and no copy */
/* (several results: gil_put says all but the last before, and gil_got has what became of them.  Made together, an object that is in two of them is one afterwards, too) */
static __thread PyObject*gil_puts[GIL_PUTS]; static __thread int gil_nputs;
static void c_gil_put(i64 i,PyObject*o){ gil_puts[i]=o; gil_nputs=(int)i+1; }
static PyObject*c_gil_got(i64 i){ return gil_puts[i]; }
static PyObject*gil_make(PyObject*o){ for(int i=0;i<own_tops;i++) if(own_top[i].copy==o) return Py_NewRef(own_top[i].of); return own_give(o,0); }
static Ro n_gil_give(i64 k,i64 since,PyObject*o){ k&=GIL_SITES-1; i64 t=par_now()-since; if(!solo) PyEval_RestoreThread(gil_state); gil_done=1; gil_note(k,t); stack_here(); PyObject*r=NULL;
    i64 at=par_now(); own_forget(); int n=0,all=gil_nputs; gil_nputs=0; while(n<all&&(r=gil_make(gil_puts[n]))) gil_puts[n++]=r;
    r=n==all?gil_make(o):NULL; if(!r) while(n) Py_DECREF(gil_puts[--n]); own_end(); if(!r) PyErr_Clear(); if(solo) solo_over(k);
    if(!gil_always&&!solo&&5*(par_now()-at)>t) gil_rarely(k); else if(gil_fails[k]) gil_fails[k]--;      /* (most of the work is to make the objects, for which the threads wait for each other: then it had better keep the GIL) */
    return (Ro){!r,r}; }
static void c_gil_kept(i64 k){ int own=k>=SOLO; k&=GIL_SITES-1; if(gil_done){ gil_done=0; gil_again++; gil_rarely(k); } if(gil_since){ i64 t=par_now()-gil_since; gil_note(k,t); if(own) time_note(&plain_ns[k],t); } }
static PyObject*gil_count(PyObject*_,PyObject*a){ return PyLong_FromLongLong(gil_runs); }
static PyObject*back_count(PyObject*_,PyObject*a){ return PyLong_FromLongLong(own_backs); }
static PyObject*solo_count(PyObject*_,PyObject*a){ return PyLong_FromLongLong(solo_runs); }
static PyObject*gil_lost(PyObject*_,PyObject*a){ return PyLong_FromLongLong(gil_again); }
static PyObject*own_count(PyObject*_,PyObject*a){ return PyLong_FromLongLong(own_left); }
