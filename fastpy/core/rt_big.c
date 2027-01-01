/* Big integers.  Python's own are the values everywhere; only the work is done differently:
 *   lin      a*b + c*d with b and d of one digit, in one pass (also + and - of big numbers), several digits at a time
 *   small_q  a // b whose result has one digit, from the leading digits alone
 *   GMP, if the system has it, where both numbers are long
 * Everything here gives null for "not my case"; then Python does it. */
#include "internal/pycore_long.h"
#include <dlfcn.h>
#define DM ((digit)PyLong_MASK)
#define ND(o) _PyLong_DigitCount((PyLongObject*)(o))
#define DG(o) (((PyLongObject*)(o))->long_value.ob_digit)
#define NEG(o) _PyLong_IsNegative((PyLongObject*)(o))
#define LONGS(a,b) (PyLong_CheckExact(a)&&PyLong_CheckExact(b))
#define ONE(o) (_PyLong_IsCompact((PyLongObject*)(o)))
#define ONEV(o) ((i64)_PyLong_CompactValue((PyLongObject*)(o)))
enum { ADD_MIN=48, MUL_MIN=32, GMP_MUL=20, GMP_DIV=14 };      /* digits from which it is worth it, measured */
_Static_assert(PyLong_SHIFT==30&&sizeof(digit)==4,"digits");

static PyObject*big_done(PyLongObject*z,Py_ssize_t n,int neg){
    while(n&&!z->long_value.ob_digit[n-1]) n--;
    if(n<=1){ i64 v=n?z->long_value.ob_digit[0]:0; Py_DECREF(z); return PyLong_FromLongLong(neg?-v:v); }
    _PyLong_SetSignAndDigitCount(z,neg?-1:1,n); return (PyObject*)z; }

/* z = a*b + c*d (n digits, two more than a and c have); the result is what remains above them: 0, or -1 for a negative sum.
 * The products are split into digit and carry three times, which leaves numbers of -1 .. 2^30; carries that then still run on are rare. */
static i64 lin_carry(digit*z,Py_ssize_t from,Py_ssize_t n,i64 r){ for(Py_ssize_t i=from;i<n;i++){ r+=(int32_t)z[i]; z[i]=(digit)(r&DM); r>>=30; } return r; }
static i64 lin_plain(digit*restrict z,const digit*a,Py_ssize_t na,i64 b,const digit*c,Py_ssize_t nc,i64 d,Py_ssize_t n){
    i64 t=0; for(Py_ssize_t i=0;i<n;i++){ t+=(i<na?(i64)a[i]*b:0)+(i<nc?(i64)c[i]*d:0); z[i]=(digit)(t&DM); t>>=30; } return t; }
#if defined(__x86_64__)
#include <immintrin.h>
static const digit none[8];
/* the loop, for W digits at a time; what is behind the end of a and c counts as zero, and the last vector is written through a buffer */
#define LIN_LOOP(W,V,LOAD,MUL,ADD,AND,SAR,SHIFTIN,STORE,ANY) \
    V bb=SET1(b),dd=SET1(d),m=SET1(DM),p0=SET1(0),q0=p0,s0=p0,odd=p0; digit bx[W],by[W],bz[W]; Py_ssize_t at=0; \
    for(;at<n;at+=W){ const digit*x=a+at,*y=c+at; \
        if(at+W>na){ if(at>=na) x=none; else{ for(int i=0;i<W;i++) bx[i]=at+i<na?a[at+i]:0; x=bx; } } if(at+W>nc){ if(at>=nc) y=none; else{ for(int i=0;i<W;i++) by[i]=at+i<nc?c[at+i]:0; y=by; } } \
        V p=ADD(MUL(LOAD(x),bb),MUL(LOAD(y),dd)),q=ADD(AND(p,m),SAR(SHIFTIN(p,p0))),s=ADD(AND(q,m),SAR(SHIFTIN(q,q0))),t=ADD(AND(s,m),SAR(SHIFTIN(s,s0))); p0=p; q0=q; s0=s; \
        if(UNLIKELY(at+W>n)){ STORE(bz,t); int k=(int)(n-at); memcpy(z+at,bz,(size_t)k*4); digit w=0; for(int i=0;i<k;i++) w|=bz[i]; i64 top=(int32_t)bz[k]; if(ANY(odd)||w>>30) top+=lin_carry(z,0,n,0); return top<0?-1:0; } \
        STORE(z+at,t); odd=OR(odd,t); } \
    i64 v[W]; memcpy(v,&s0,sizeof v); i64 top=v[W-1]>>30; if(ANY(odd)) top+=lin_carry(z,0,n,0); return top<0?-1:0;
#define SET1(v) _mm512_set1_epi64(v)
#define OR(a,b) _mm512_or_si512(a,b)
#define LOAD8(p) _mm512_cvtepu32_epi64(_mm256_loadu_si256((const __m256i*)(p)))
#define SAR8(a) _mm512_srai_epi64(a,30)
#define IN8(a,b) _mm512_alignr_epi64(a,b,7)
#define PUT8(p,a) _mm256_storeu_si256((__m256i*)(p),_mm512_cvtepi64_epi32(a))
#define ANY8(a) _mm512_test_epi64_mask(a,_mm512_set1_epi64(~(i64)DM))
__attribute__((target("avx512f,avx2"))) static i64 lin_512(digit*restrict z,const digit*a,Py_ssize_t na,i64 b,const digit*c,Py_ssize_t nc,i64 d,Py_ssize_t n){
    LIN_LOOP(8,__m512i,LOAD8,_mm512_mul_epi32,_mm512_add_epi64,_mm512_and_si512,SAR8,IN8,PUT8,ANY8) }
#undef SET1
#undef OR
#define SET1(v) _mm256_set1_epi64x(v)
#define OR(a,b) _mm256_or_si256(a,b)
#define LOAD4(p) _mm256_cvtepu32_epi64(_mm_loadu_si128((const __m128i*)(p)))
#define SAR4(a) _mm256_sub_epi64(_mm256_srli_epi64(_mm256_add_epi64(a,_mm256_set1_epi64x(1LL<<62)),30),_mm256_set1_epi64x(1LL<<32))
#define IN4(a,b) _mm256_alignr_epi8(a,_mm256_permute2x128_si256(b,a,0x21),8)
#define PUT4(p,a) _mm_storeu_si128((__m128i*)(p),_mm256_castsi256_si128(_mm256_permutevar8x32_epi32(a,_mm256_setr_epi32(0,2,4,6,0,0,0,0))))
#define ANY4(a) !_mm256_testz_si256(a,_mm256_set1_epi64x(~(i64)DM))
__attribute__((target("avx2"))) static i64 lin_256(digit*restrict z,const digit*a,Py_ssize_t na,i64 b,const digit*c,Py_ssize_t nc,i64 d,Py_ssize_t n){
    LIN_LOOP(4,__m256i,LOAD4,_mm256_mul_epi32,_mm256_add_epi64,_mm256_and_si256,SAR4,IN4,PUT4,ANY4) }
#undef SET1
#undef OR
#endif
static i64 (*lin_digits)(digit*restrict,const digit*,Py_ssize_t,i64,const digit*,Py_ssize_t,i64,Py_ssize_t);
static void lin_choose(void){ lin_digits=lin_plain;
#if defined(__x86_64__)
    const char*e=getenv("FASTPY_SIMD"); int w=e?atoi(e):512; if(w>=512&&__builtin_cpu_supports("avx512f")) lin_digits=lin_512; else if(w>=256&&__builtin_cpu_supports("avx2")) lin_digits=lin_256;
#endif
}

static PyObject*lin(PyObject*a,i64 b,PyObject*c,i64 d){
    Py_ssize_t na=ND(a),nc=c?ND(c):0,n=(na>nc?na:nc)+2; if(NEG(a)) b=-b; if(c&&NEG(c)) d=-d;
    PyLongObject*z=_PyLong_New(n); if(!z) return NULL; digit*r=DG(z); const digit*x=DG(a),*y=c?DG(c):x; i64 top;
    if(n<16) top=lin_plain(r,x,na,b,y,nc,d,n); else{ if(UNLIKELY(!lin_digits)) lin_choose(); top=c?lin_digits(r,x,na,b,y,nc,d,n):lin_digits(r,x,na,b,x,na,0,n); }
    if(top<0){ i64 t=1; for(Py_ssize_t i=0;i<n;i++){ t+=(~r[i])&DM; r[i]=(digit)(t&DM); t>>=30; } }
    return big_done(z,n,top<0); }

/* the quotient |a| // |b|, if it has one digit and the leading digits show it; then something is left over, too: an exact quotient is just what they cannot show */
static int small_q(PyObject*a,PyObject*b,i64*q){
    Py_ssize_t na=ND(a),nb=ND(b); if(nb<4||na<nb||na>nb+1) return 0;
    const digit*x=DG(a)+nb-3,*y=DG(b)+nb-3; typedef unsigned __int128 u128;
    u128 A=((u128)(((u64)x[2]<<30)|x[1])<<30)|x[0],B=((u128)(((u64)y[2]<<30)|y[1])<<30)|y[0]; if(na>nb) A|=(u128)x[3]<<90;
    u128 lo=A/(B+1); if(lo>=(1u<<30)-1||(lo+1)*B<=A) return 0;                       /* (A+1)/B < lo+1 is needed, that is A+1 <= (lo+1)*B: see below */
    *q=(i64)lo; return 1; }

static PyObject*floordiv_small(PyObject*a,PyObject*b,int mod){
    i64 q; if(!small_q(a,b,&q)) return NULL; if(NEG(a)!=NEG(b)) q=-q-1;
    return mod?lin(a,1,b,-q):PyLong_FromLongLong(q); }

/* ---- GMP: 64-bit limbs */
typedef unsigned long limb; static limb (*g_mul)(limb*,const limb*,long,const limb*,long); static void (*g_sqr)(limb*,const limb*,long); static void (*g_div)(limb*,limb*,long,const limb*,long,const limb*,long);
static int gmp_state;                                /* 0: not looked for yet, 1: there, -1: not */
static int gmp(void){ if(LIKELY(gmp_state)) return gmp_state>0; const char*e=getenv("FASTPY_GMP"); void*h=e&&*e=='0'?NULL:dlopen("libgmp.so.10",RTLD_LAZY|RTLD_LOCAL);
    if(h){ g_mul=dlsym(h,"__gmpn_mul"); g_sqr=dlsym(h,"__gmpn_sqr"); g_div=dlsym(h,"__gmpn_tdiv_qr"); int*bits=dlsym(h,"__gmp_bits_per_limb"); gmp_state=g_mul&&g_sqr&&g_div&&bits&&*bits==64?1:-1; } else gmp_state=-1;
    return gmp_state>0; }
static inline long limbs_for(Py_ssize_t n){ return (long)((n*30+63)/64); }
static void to_limbs(limb*o,const digit*d,Py_ssize_t n){ unsigned __int128 w=0; int have=0; for(Py_ssize_t i=0;i<n;i++){ w|=(unsigned __int128)d[i]<<have; have+=30; if(have>=64){ *o++=(limb)w; w>>=64; have-=64; } } if(have>0) *o=(limb)w; }
static void from_limbs(digit*d,Py_ssize_t n,const limb*l,long nl){ unsigned __int128 w=0; int have=0; const limb*end=l+nl; for(Py_ssize_t i=0;i<n;i++){ if(have<30&&l<end){ w|=(unsigned __int128)*l++<<have; have+=64; } d[i]=(digit)(w&DM); w>>=30; have-=30; if(have<0) have=0; } }

static PyObject*gmp_mul(PyObject*a,PyObject*b){
    if(ND(a)<ND(b)){ PyObject*t=a; a=b; b=t; } Py_ssize_t na=ND(a),nb=ND(b); long la=limbs_for(na),lb=limbs_for(nb); int same=a==b;
    limb*m=PyMem_Malloc((size_t)(2*(la+lb))*8); if(!m) return PyErr_NoMemory(); limb*x=m,*y=x+la,*r=y+lb; to_limbs(x,DG(a),na);
    if(same) g_sqr(r,x,la); else{ to_limbs(y,DG(b),nb); g_mul(r,x,la,y,lb); }
    PyLongObject*z=_PyLong_New(na+nb); if(z) from_limbs(DG(z),na+nb,r,la+lb); PyMem_Free(m); return z?big_done(z,na+nb,NEG(a)!=NEG(b)):NULL; }

static PyObject*gmp_div(PyObject*a,PyObject*b,int mod){
    Py_ssize_t na=ND(a),nb=ND(b); long la=limbs_for(na),lb=limbs_for(nb);
    limb*m=PyMem_Malloc((size_t)(2*la+2*lb+2)*8); if(!m) return PyErr_NoMemory(); limb*x=m,*y=x+la,*q=y+lb,*r=q+la+1; to_limbs(x,DG(a),na); to_limbs(y,DG(b),nb);
    while(!x[la-1]) la--; while(!y[lb-1]) lb--; int odd=NEG(a)!=NEG(b); PyLongObject*z;
    if(la<lb){ PyMem_Free(m); return NULL; }
    g_div(q,r,0,x,la,y,lb); long lq=la-lb+1; int rest=0; for(long i=0;i<lb;i++) rest|=r[i]!=0;
    if(mod){ if(odd&&rest){ unsigned __int128 t=0; limb bor=0; for(long i=0;i<lb;i++){ t=(unsigned __int128)y[i]-r[i]-bor; r[i]=(limb)t; bor=(limb)(t>>64)&1; } }
        z=_PyLong_New(nb); if(z) from_limbs(DG(z),nb,r,lb); PyMem_Free(m); return z?big_done(z,nb,NEG(b)):NULL; }
    if(odd&&rest){ long i=0; q[lq]=0; while(!++q[i]) i++; if(i>=lq) lq=i+1; }                  /* (there is room for one more limb) */
    Py_ssize_t n=(lq*64+29)/30; z=_PyLong_New(n); if(z) from_limbs(DG(z),n,q,lq); PyMem_Free(m); return z?big_done(z,n,odd):NULL; }

/* ---- the operators */
static PyObject*big_add(PyObject*a,PyObject*b,i64 sign){ return ND(a)>=ADD_MIN||ND(b)>=ADD_MIN?lin(a,1,b,sign):NULL; }
static PyObject*big_mul(PyObject*a,PyObject*b){
    if(ONE(b)&&ND(a)>=MUL_MIN) return lin(a,ONEV(b),NULL,0); if(ONE(a)&&ND(b)>=MUL_MIN) return lin(b,ONEV(a),NULL,0);
    return ND(a)>=GMP_MUL&&ND(b)>=GMP_MUL&&gmp()?gmp_mul(a,b):NULL; }
static PyObject*big_div(PyObject*a,PyObject*b,int mod){
    PyObject*r=floordiv_small(a,b,mod); if(r||PyErr_Occurred()) return r; Py_ssize_t na=ND(a),nb=ND(b);
    return nb>=GMP_DIV&&na-nb>=GMP_DIV&&gmp()?gmp_div(a,b,mod):NULL; }
static PyObject*big_pow(PyObject*a,PyObject*b){      /* by squaring, from the top bit down */
    if(!ONE(b)||ONEV(b)<2||ONE(a)&&(u64)(ONEV(a)+1)<3) return NULL; i64 n=ONEV(b); size_t bits=_PyLong_NumBits(a); if((double)bits*n<3000||(double)bits*n>1e12||!gmp()) return NULL;
    PyObject*r=Py_NewRef(a); for(int k=62-__builtin_clzll((u64)n);k>=0;k--) for(int j=0;j<=(n>>k&1);j++){ PyObject*w=j?a:r,*t=big_mul(r,w); if(!t&&!PyErr_Occurred()) t=PyNumber_Multiply(r,w); Py_DECREF(r); if(!t) return NULL; r=t; } return r; }

#define BIG_OP(name,what,plain) static PyObject*name(PyObject*a,PyObject*b){ if(LONGS(a,b)&&!(ONE(a)&&ONE(b))){ PyObject*r=what; if(r||PyErr_Occurred()) return r; } return plain; }
BIG_OP(z_add,big_add(a,b,1),PyNumber_Add(a,b))
BIG_OP(z_sub,big_add(a,b,-1),PyNumber_Subtract(a,b))
BIG_OP(z_mul,big_mul(a,b),PyNumber_Multiply(a,b))
BIG_OP(z_mod,big_div(a,b,1),PyNumber_Remainder(a,b))
BIG_OP(z_div,big_div(a,b,0),PyNumber_FloorDivide(a,b))
BIG_OP(z_iadd,big_add(a,b,1),PyNumber_InPlaceAdd(a,b))
BIG_OP(z_isub,big_add(a,b,-1),PyNumber_InPlaceSubtract(a,b))
BIG_OP(z_imul,big_mul(a,b),PyNumber_InPlaceMultiply(a,b))
BIG_OP(z_imod,big_div(a,b,1),PyNumber_InPlaceRemainder(a,b))
BIG_OP(z_idiv,big_div(a,b,0),PyNumber_InPlaceFloorDivide(a,b))
static PyObject*z_pow(PyObject*a,PyObject*b){ if(LONGS(a,b)){ PyObject*r=big_pow(a,b); if(r||PyErr_Occurred()) return r; } return PyNumber_Power(a,b,Py_None); }
static PyObject*z_ipow(PyObject*a,PyObject*b){ if(LONGS(a,b)){ PyObject*r=big_pow(a,b); if(r||PyErr_Occurred()) return r; } return PyNumber_InPlacePower(a,b,Py_None); }

/* a*b + c*d, or - ; b, d null: 1.  First is the order in which Python does it: a*b, c*d, then the sum */
static PyObject*z_lin(PyObject*a,PyObject*b,PyObject*c,PyObject*d,int minus){
    if(PyLong_CheckExact(a)&&PyLong_CheckExact(c)&&(!b||PyLong_CheckExact(b))&&(!d||PyLong_CheckExact(d))){
        PyObject*x=a,*y=c; i64 m=1,n=1;
        if(b){ if(ONE(b)) m=ONEV(b); else if(ONE(a)){ m=ONEV(a); x=b; } else goto plain; }
        if(d){ if(ONE(d)) n=ONEV(d); else if(ONE(c)){ n=ONEV(c); y=d; } else goto plain; }
        if(ONE(x)&&ONE(y)) return PyLong_FromLongLong(minus?ONEV(x)*m-ONEV(y)*n:ONEV(x)*m+ONEV(y)*n);
        if(minus) n=-n; if(!m||ONE(x)&&!ONEV(x)) return n&&!(ONE(y)&&!ONEV(y))?lin(y,n,NULL,0):PyLong_FromLong(0); return n&&!(ONE(y)&&!ONEV(y))?lin(x,m,y,n):lin(x,m,NULL,0); }
plain:; PyObject*p=b?z_mul(a,b):Py_NewRef(a); if(!p) return NULL; PyObject*q=d?z_mul(c,d):Py_NewRef(c),*r=q?(minus?z_sub(p,q):z_add(p,q)):NULL; Py_DECREF(p); Py_XDECREF(q); return r; }

/* for tests/test_big.py */
static PyObject*big_test(PyObject*_,PyObject*args){ int k; PyObject*a,*b,*c=NULL,*d=NULL; if(!PyArg_ParseTuple(args,"iOO|OO",&k,&a,&b,&c,&d)) return NULL;
    static binaryfunc f[]={z_add,z_sub,z_mul,z_mod,z_div,z_pow}; if(k<6) return f[k](a,b); return z_lin(a,b==Py_None?NULL:b,c,d==Py_None?NULL:d,k==7); }
