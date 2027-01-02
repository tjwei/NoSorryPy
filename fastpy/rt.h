/* fastpy runtime: value representations and inline fast paths.
 * Shared by _rt.c (which owns the types) and every JIT-generated unit. */
#pragma once
#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <stdint.h>
#include <stddef.h>
#include <math.h>
#include <string.h>

typedef int64_t i64; typedef uint64_t u64; typedef double f64;
/* Tagged int: low bit 0 -> 63-bit small int (v<<1); low bit 1 -> owned PyLong*|1.
 * Canonical: the pointer form is used only when the value does not fit 63 bits. */
typedef int64_t tint;
#define LIKELY(x) __builtin_expect(!!(x),1)
#define UNLIKELY(x) __builtin_expect(!!(x),0)
#define INL static inline __attribute__((always_inline,unused))
#define Q_CLEAR(x) Py_CLEAR(x)      /* same thing, for objects whose destruction cannot run Python code */
#define Q_XDECREF(x) Py_XDECREF(x)
#define COLD __attribute__((cold,noinline,unused)) static
#define ERR_I64 ((i64)-113)
#define ERR_F64 (-113.0)
#define ERR_TINT ((tint)1)

typedef union { i64 i; u64 u; f64 d; PyObject *o; } cell;
typedef struct { PyObject_HEAD Py_ssize_t n, cap; void *data; char dt, pin; } NList;       /* pin: compiled code knows this object, so its storage has to stay as it is */
typedef struct { u64 h; cell k, v; } NEnt;           /* h==NDEAD: deleted */
typedef struct { PyObject_HEAD Py_ssize_t used, nent, cap; NEnt *ent; int32_t *idx; u64 mask; char kt, vt, pin; } NDict;
#define NDEAD (~(u64)0)
typedef struct { PyHeapTypeObject ht; u64 objmask, tintmask; Py_ssize_t nslots; PyObject*freelist; int nfree, depth; PyTypeObject*anc[8]; } StructType;
typedef struct { PyObject_HEAD cell f[1]; } StructObj;

typedef struct JitFunc JitFunc;
typedef PyObject *(*jit_entry)(PyObject *const *args, Py_ssize_t nargs);
/* how call arguments map to parameters: positional ones first, then keyword-only, *args, **kwargs */
typedef struct { PyObject_HEAD PyObject *names; int argc, posonly, kwonly, varargs, varkw, nfull; PyObject *info; } Sig;
struct JitFunc { PyObject_HEAD vectorcallfunc vc; jit_entry entry; Py_ssize_t nparams;       /* nparams: exact count of a plain call, or -1 */
    PyObject *func, *hook, *dict, *weak; Sig *sig;
    Py_ssize_t restarts; /* calls that Python did from the start after all: explain.py */ };
/* a function object made inside compiled code; `caps` are the values and cells it closes over */
typedef struct { PyObject_VAR_HEAD vectorcallfunc vc; jit_entry entry; Sig *sig; PyObject *defaults, *kwdefaults, *dict, *weak; PyObject *caps[1]; } Closure;
/* a variable shared between functions, stored with its own C type */
typedef struct { PyObject_HEAD char kind; int set; union { i64 align; char raw[64]; } u; } FpCell;
#define CELLV(T,c) (*(T*)(((FpCell*)(c))->u.raw))
#define CELLSET(c) (((FpCell*)(c))->set)

/* generators: `next` returns 1 with *out set, 0 at the end, -1 on error. state: >=0 suspended, -1 running, -2 finished */
typedef struct Gen { PyObject_VAR_HEAD int (*next)(struct Gen*,void*); PyObject*(*boxed)(struct Gen*); void (*clear)(struct Gen*); int (*trav)(struct Gen*,visitproc,void*);
    PyObject *retval, *thrown, *sent, *name; int state; unsigned tc; int fin; } Gen;

typedef struct {
    PyTypeObject *nlist[128];            /* by dtype char */
    PyTypeObject *ndict[128][128];
    PyTypeObject *structmeta, *jitfunc;
    PyObject *mismatch;
    int (*nlist_grow)(NList *);
    int (*ndict_grow)(NDict *);
    NEnt *(*ndict_find_obj)(NDict *, PyObject *, u64 *, int *);
    PyObject *(*struct_alloc)(PyTypeObject *);
    PyObject *(*nl_slice)(NList *, i64, i64, i64, int);
    int (*nl_setslice)(NList *, NList *, i64, i64, int);
    int (*nl_copyslice)(NList *, i64, i64, int, NList *, i64, i64, i64, int);
    NList *(*nl_make)(int, Py_ssize_t);
    PyObject *(*nl_two)(NList *, i64, i64, int, NList *, i64, i64, int);                    /* a[..] + b[..] */
    int (*nl_settwo)(NList *, i64, i64, int, NList *, i64, i64, int, NList *, i64, i64, int);
    i64 (*nl_gap)(NList *, i64);         /* make room for one item at i; returns the clamped index */
    void (*nl_close)(NList *, i64);      /* drop item i */
    PyTypeObject *gentype, *arraytype;
    void *(*gen_new)(size_t, int coro);
    void (*gen_failed)(void);            /* StopIteration leaving a generator becomes RuntimeError */
    int (*gen_delegate)(Gen *, PyObject *, PyObject **);
    PyObject *(*gen_result)(PyObject *);
    PyObject *(*glob)(PyObject **, PyObject *, PyObject *);
    PyObject *(*cell_new)(int kind);
    PyObject *(*closure_new)(PyObject *sig, jit_entry, int n, PyObject **caps, PyObject *defaults, PyObject *kwdefaults);
    int (*kw_merge)(PyObject *d, PyObject *m);                       /* f(**m) */
    int (*dict_update)(PyObject *d, PyObject *m);                    /* {**m} */
    int (*list_extend)(PyObject *l, PyObject *it, int call);         /* [*it]; call: the message of f(*it) */
    int (*set_update)(PyObject *s, PyObject *it);
    int (*unpack_ex)(PyObject *v, int before, int after, PyObject **out);
    int (*yf_step)(Gen *, PyObject *it, PyObject **out);             /* yield from: 1 yields *out, 0 finished with *out, -1 error */
    PyObject *(*await_iter)(PyObject *);
    PyTypeObject *corotype;
    void (*raise_from)(PyObject *exc, PyObject *cause);
    /* Python does the rest of a compiled function (core/resume.py) and may put numbers of any size into native lists and dicts, which then get another type,
     * as long as no compiled code goes on that knows them: */
    int blocked;                         /* compiled functions called from Python that wait for something else than such a rest */
    int resuming, promoted;              /* such rests that may do that; has one done so since the present function was called from Python? */
    u64 epoch;                           /* counts how often compiled code became out of date: a generator that waits must not go on with it */
} RTApi;
/* A module variable: `now` is the object in the dictionary d (borrowed; NULL: look), `own` the same if it was made for this cell, with room for any number of 64 bits:
 * then it may get another number as long as only the dictionary has it.  The dictionary watcher in _rt.c clears both.  fixed: compiled code counts on the value. */
typedef struct GCell { PyObject_HEAD PyObject*now,*own,*d,*k; int fixed; struct GCell*next; } GCell;
#define RT_IS_NLIST(o) (Py_TYPE(o)==RT->nlist['i']||Py_TYPE(o)==RT->nlist['d']||Py_TYPE(o)==RT->nlist['?']||Py_TYPE(o)==RT->nlist['O'])

/* a module variable (borrowed), remembered until a dict watcher sees it change */
INL PyObject*fp_glob(RTApi*RT,PyObject**c,PyObject*g,PyObject*k){ PyObject*v=*c; return LIKELY(v!=NULL)?v:RT->glob(c,g,k); }

/* is o an instance of struct class T, which has d struct ancestors? */
#define fp_isa(o,T,d) ({ PyTypeObject*t_=Py_TYPE(o); t_==(T)||(Py_TYPE(t_)==RT->structmeta&&((StructType*)t_)->anc[d]==(T)); })

/* ---------- boxing ---------- */
#define T_ISPTR(t) ((t)&1)
#define T_PTR(t) ((PyObject*)((t)-1))
#define TSH(v) ((tint)((u64)(v)<<1))
INL tint T_INC(tint t){ if(UNLIKELY(T_ISPTR(t))) Py_INCREF(T_PTR(t)); return t; }
#define T_CLEAR(t) do{ if(UNLIKELY(T_ISPTR(t))&&(t)!=ERR_TINT) Py_DECREF(T_PTR(t)); (t)=0; }while(0)

static int fp_unfit;     /* the last exception was set because a number does not fit in 64 bits */
COLD i64 ovf_i64(const char*what){ fp_unfit=1; PyErr_Format(PyExc_OverflowError,"%s does not fit the native int type",what); return ERR_I64; }
COLD i64 unbox_i64_slow(PyObject*o){
    if(!PyLong_Check(o)){ PyErr_Format(PyExc_TypeError,"expected int for i64, got %.100s",Py_TYPE(o)->tp_name); return ERR_I64; }
    int ov; i64 v=PyLong_AsLongLongAndOverflow(o,&ov);
    if(ov) return ovf_i64("value");
    return v; }
INL i64 unbox_i64(PyObject*o){
    if(LIKELY(PyLong_CheckExact(o)&&PyUnstable_Long_IsCompact((PyLongObject*)o))) return PyUnstable_Long_CompactValue((PyLongObject*)o);
    return unbox_i64_slow(o); }
static __attribute__((unused)) u64 unbox_u64(PyObject*o){
    if(!PyLong_Check(o)){ PyErr_Format(PyExc_TypeError,"expected int for u64, got %.100s",Py_TYPE(o)->tp_name); return (u64)ERR_I64; }
    return PyLong_AsUnsignedLongLong(o); }
INL f64 unbox_f64(PyObject*o){ if(LIKELY(PyFloat_CheckExact(o))) return PyFloat_AS_DOUBLE(o);
    f64 v=PyFloat_AsDouble(o); return (v==-1.0&&PyErr_Occurred())?ERR_F64:v; }
INL int unbox_bool(PyObject*o){ if(o==Py_True)return 1; if(o==Py_False)return 0;
    PyErr_Format(PyExc_TypeError,"expected bool, got %.100s",Py_TYPE(o)->tp_name); return 2; }
#define box_i64(v) PyLong_FromLongLong(v)
#define box_u64(v) PyLong_FromUnsignedLongLong(v)
#define box_f64(v) PyFloat_FromDouble(v)
#define box_bool(v) Py_NewRef((v)?Py_True:Py_False)
COLD tint tint_big_i64(i64 v){ PyObject*o=PyLong_FromLongLong(v); return (tint)o+1; }
INL tint tint_i64(i64 v){ tint r; if(UNLIKELY(__builtin_add_overflow(v,v,&r))) return tint_big_i64(v); return r; }
/* steals o (NULL -> error) */
static __attribute__((unused)) tint tint_steal(PyObject*o){
    if(!o) return ERR_TINT;
    if(LIKELY(PyUnstable_Long_IsCompact((PyLongObject*)o))){ i64 v=PyUnstable_Long_CompactValue((PyLongObject*)o); Py_DECREF(o); return TSH(v); }
    int ov; i64 v=PyLong_AsLongLongAndOverflow(o,&ov); tint r;
    if(!ov&&!__builtin_add_overflow(v,v,&r)){ Py_DECREF(o); return r; }
    return (tint)o+1; }
INL tint tint_obj(PyObject*o){
    if(UNLIKELY(!PyLong_CheckExact(o))){
        if(!PyLong_Check(o)){ PyErr_Format(PyExc_TypeError,"expected int, got %.100s",Py_TYPE(o)->tp_name); return ERR_TINT; }
        return tint_steal(PyNumber_Long(o)); }
    if(LIKELY(PyUnstable_Long_IsCompact((PyLongObject*)o))) return TSH(PyUnstable_Long_CompactValue((PyLongObject*)o));
    return tint_steal(Py_NewRef(o)); }
INL tint tint_u64(u64 v){ if(LIKELY(v<((u64)1<<62))) return TSH(v); return tint_steal(PyLong_FromUnsignedLongLong(v)); }
INL PyObject*box_tint(tint t){ return UNLIKELY(T_ISPTR(t))?Py_NewRef(T_PTR(t)):PyLong_FromLongLong(t>>1); }
INL i64 i64_tint(tint t){ return UNLIKELY(T_ISPTR(t))?unbox_i64_slow(T_PTR(t)):(t>>1); }
INL u64 u64_tint(tint t){ if(UNLIKELY(T_ISPTR(t))) return PyLong_AsUnsignedLongLong(T_PTR(t));
    if(UNLIKELY(t<0)) return (u64)ovf_i64("negative value"); return (u64)(t>>1); }
INL f64 f64_tint(tint t){ if(UNLIKELY(T_ISPTR(t))){ f64 v=PyLong_AsDouble(T_PTR(t)); return (v==-1.0&&PyErr_Occurred())?ERR_F64:v; } return (f64)(t>>1); }

/* ---------- tagged arithmetic ---------- */
COLD tint tint_slow(tint a,tint b,int op){
    PyObject*x=box_tint(a),*y=box_tint(b),*r=NULL;
    if(x&&y) switch(op){
        case 0:r=PyNumber_Add(x,y);break; case 1:r=PyNumber_Subtract(x,y);break; case 2:r=PyNumber_Multiply(x,y);break;
        case 3:r=PyNumber_FloorDivide(x,y);break; case 4:r=PyNumber_Remainder(x,y);break;
        case 5:r=PyNumber_And(x,y);break; case 6:r=PyNumber_Or(x,y);break; case 7:r=PyNumber_Xor(x,y);break;
        case 8:r=PyNumber_Lshift(x,y);break; case 9:r=PyNumber_Rshift(x,y);break; }
    Py_XDECREF(x);Py_XDECREF(y); return tint_steal(r); }
#define BOTH_SHORT(a,b) LIKELY(!(((a)|(b))&1))
INL tint tint_add(tint a,tint b){ tint r; if(BOTH_SHORT(a,b)&&LIKELY(!__builtin_add_overflow(a,b,&r))) return r; return tint_slow(a,b,0); }
INL tint tint_sub(tint a,tint b){ tint r; if(BOTH_SHORT(a,b)&&LIKELY(!__builtin_sub_overflow(a,b,&r))) return r; return tint_slow(a,b,1); }
INL tint tint_mul(tint a,tint b){ tint r; if(BOTH_SHORT(a,b)&&LIKELY(!__builtin_mul_overflow(a>>1,b,&r))) return r; return tint_slow(a,b,2); }
INL i64 fdiv_raw(i64 a,i64 b){ i64 q=a/b,r=a%b; return q-((r!=0)&((r^b)<0)); }
INL i64 fmod_raw(i64 a,i64 b){ i64 r=a%b; return (r!=0&&((r^b)<0))?r+b:r; }
INL tint tint_fdiv(tint a,tint b){ if(BOTH_SHORT(a,b)&&LIKELY(b!=0&&b!=TSH(-1))) return TSH(fdiv_raw(a>>1,b>>1)); return tint_slow(a,b,3); }
INL tint tint_mod(tint a,tint b){ if(BOTH_SHORT(a,b)&&LIKELY(b!=0&&b!=TSH(-1))) return TSH(fmod_raw(a>>1,b>>1)); return tint_slow(a,b,4); }
INL tint tint_and(tint a,tint b){ if(BOTH_SHORT(a,b)) return a&b; return tint_slow(a,b,5); }
INL tint tint_or(tint a,tint b){ if(BOTH_SHORT(a,b)) return a|b; return tint_slow(a,b,6); }
INL tint tint_xor(tint a,tint b){ if(BOTH_SHORT(a,b)) return a^b; return tint_slow(a,b,7); }
INL tint tint_shl(tint a,tint b){ if(BOTH_SHORT(a,b)&&LIKELY((u64)b<126)){ int s=(int)(b>>1); tint r=(tint)((u64)a<<s); if(LIKELY((r>>s)==a)) return r; } return tint_slow(a,b,8); }
INL tint tint_shr(tint a,tint b){ if(BOTH_SHORT(a,b)&&LIKELY(b>=0)){ i64 s=b>>1; return ((a>>1)>>(s>63?63:s))*2; } return tint_slow(a,b,9); }
COLD int tint_cmp_slow(tint a,tint b,int op){ PyObject*x=box_tint(a),*y=box_tint(b); int r=(x&&y)?PyObject_RichCompareBool(x,y,op):-1; Py_XDECREF(x);Py_XDECREF(y); return r; }
#define TCMP(name,op,cop) INL int tint_##name(tint a,tint b){ if(BOTH_SHORT(a,b)) return a cop b; return tint_cmp_slow(a,b,op); }
TCMP(lt,Py_LT,<) TCMP(le,Py_LE,<=) TCMP(eq,Py_EQ,==) TCMP(ne,Py_NE,!=) TCMP(gt,Py_GT,>) TCMP(ge,Py_GE,>=)

/* ---------- native helpers ---------- */
COLD void raise_ovf(void){ fp_unfit=1; PyErr_SetString(PyExc_OverflowError,"native int overflow"); }
COLD void raise_zdiv(void){ PyErr_SetString(PyExc_ZeroDivisionError,"division by zero"); }
COLD void raise_index(void){ PyErr_SetString(PyExc_IndexError,"list index out of range"); }
COLD void raise_unbound(const char*n){ PyErr_Format(PyExc_UnboundLocalError,"cannot access local variable '%s' where it is not associated with a value",n); }
COLD void raise_none(const char*n){ PyErr_Format(PyExc_AttributeError,"'NoneType' object has no attribute '%s'",n); }
COLD void raise_type(const char*w,PyObject*o);
COLD PyObject*as_nlist(PyObject*o,PyTypeObject*t,char d){                /* new reference: o itself, or the elements of an ordinary list that only the caller holds */
    if(Py_TYPE(o)==t) return Py_NewRef(o);
    int ok=PyList_CheckExact(o)&&Py_REFCNT(o)==1; if(ok) for(Py_ssize_t i=0;i<PyList_GET_SIZE(o)&&ok;i++){ PyObject*x=PyList_GET_ITEM(o,i); ok=d=='i'?PyLong_CheckExact(x):d=='d'?PyFloat_CheckExact(x):PyBool_Check(x); }
    if(ok) return PyObject_CallOneArg((PyObject*)t,o);
    raise_type(d=='i'?"nlist[i64]":d=='d'?"nlist[f64]":"nlist[bool]",o); return NULL; }
COLD void raise_type(const char*w,PyObject*o){ PyErr_Format(PyExc_TypeError,"expected %s, got %.100s",w,Py_TYPE(o)->tp_name); }
INL f64 fmod_py(f64 a,f64 b){ f64 m=fmod(a,b); if(m){ if((b<0)!=(m<0)) m+=b; } else m=copysign(0.0,b); return m; }
static __attribute__((unused)) f64 ffloordiv_py(f64 a,f64 b){ f64 m=fmod(a,b),d=(a-m)/b; if(m&&((b<0)!=(m<0))) d-=1.0;
    if(d){ f64 fl=floor(d); if(d-fl>0.5) fl+=1.0; return fl; } return copysign(0.0,a/b); }
#define EXACT53(a) ((u64)((a)+((i64)1<<53))<=((u64)1<<54))
static __attribute__((unused)) f64 truediv_i64(i64 a,i64 b){       /* b != 0; correctly rounded like CPython */
    if(LIKELY(EXACT53(a)&&EXACT53(b))) return (f64)a/(f64)b;
    PyObject*x=box_i64(a),*y=box_i64(b),*r=(x&&y)?PyNumber_TrueDivide(x,y):NULL; Py_XDECREF(x);Py_XDECREF(y);
    if(!r) return ERR_F64;
    f64 v=PyFloat_AS_DOUBLE(r); Py_DECREF(r); return v; }
static __attribute__((unused)) int powi_i64(i64 b,i64 e,i64*out){   /* e>=0; 1 on overflow */
    i64 r=1; while(e){ if(e&1){ if(__builtin_mul_overflow(r,b,&r)) return 1; } e>>=1; if(e&&__builtin_mul_overflow(b,b,&b)) return 1; } *out=r; return 0; }

/* ---------- object fast paths (type-guarded, result boxed) ---------- */
#define CLONG(o) (PyLong_CheckExact(o)&&PyUnstable_Long_IsCompact((PyLongObject*)(o)))
#define CV(o) ((i64)PyUnstable_Long_CompactValue((PyLongObject*)(o)))
#define FV(o) PyFloat_AS_DOUBLE(o)
#ifdef FP_INLINE_OBJ
#define OARITH(name,cop,slow) INL PyObject*o_##name(PyObject*a,PyObject*b){ \
    if(PyFloat_CheckExact(a)&&PyFloat_CheckExact(b)) return PyFloat_FromDouble(FV(a) cop FV(b)); \
    if(CLONG(a)&&CLONG(b)) return PyLong_FromLongLong(CV(a) cop CV(b)); return slow(a,b); }
#define OCMP(name,cop,op) INL int o_##name(PyObject*a,PyObject*b){ \
    if(CLONG(a)&&CLONG(b)) return CV(a) cop CV(b); \
    if(PyFloat_CheckExact(a)&&PyFloat_CheckExact(b)) return FV(a) cop FV(b); \
    PyObject*r=PyObject_RichCompare(a,b,op); if(!r) return -1; int t=PyObject_IsTrue(r); Py_DECREF(r); return t; }
#else
#define OARITH(name,cop,slow) INL PyObject*o_##name(PyObject*a,PyObject*b){ return slow(a,b); }
#define OCMP(name,cop,op) INL int o_##name(PyObject*a,PyObject*b){ \
    PyObject*r=PyObject_RichCompare(a,b,op); if(!r) return -1; int t=PyObject_IsTrue(r); Py_DECREF(r); return t; }
#endif
OARITH(add,+,PyNumber_Add) OARITH(sub,-,PyNumber_Subtract) OARITH(mul,*,PyNumber_Multiply)
OCMP(lt,<,Py_LT) OCMP(le,<=,Py_LE) OCMP(eq,==,Py_EQ) OCMP(ne,!=,Py_NE) OCMP(gt,>,Py_GT) OCMP(ge,>=,Py_GE)
INL PyObject*o_getitem_i(PyObject*o,i64 i){     /* index known native */
    if(LIKELY(PyList_CheckExact(o))){ Py_ssize_t n=PyList_GET_SIZE(o); if(i<0)i+=n; if(LIKELY((u64)i<(u64)n)) return Py_NewRef(PyList_GET_ITEM(o,i)); raise_index(); return NULL; }
    if(PyTuple_CheckExact(o)){ Py_ssize_t n=PyTuple_GET_SIZE(o); if(i<0)i+=n; if(LIKELY((u64)i<(u64)n)) return Py_NewRef(PyTuple_GET_ITEM(o,i)); PyErr_SetString(PyExc_IndexError,"tuple index out of range"); return NULL; }
    PyObject*k=box_i64(i); if(!k) return NULL; PyObject*r=PyObject_GetItem(o,k); Py_DECREF(k); return r; }
INL int o_setitem_i(PyObject*o,i64 i,PyObject*v){
    if(LIKELY(PyList_CheckExact(o))){ Py_ssize_t n=PyList_GET_SIZE(o); if(i<0)i+=n; if(LIKELY((u64)i<(u64)n)){ PyObject*old=PyList_GET_ITEM(o,i); PyList_SET_ITEM(o,i,Py_NewRef(v)); Py_DECREF(old); return 0; }
        PyErr_SetString(PyExc_IndexError,"list assignment index out of range"); return -1; }
    PyObject*k=box_i64(i); if(!k) return -1; int r=PyObject_SetItem(o,k,v); Py_DECREF(k); return r; }
static __attribute__((unused)) PyObject*o_getitem(PyObject*o,PyObject*k){
#ifdef FP_INLINE_OBJ
    if(CLONG(k)) return o_getitem_i(o,CV(k));
#endif
    return PyObject_GetItem(o,k); }
static __attribute__((unused)) int o_setitem(PyObject*o,PyObject*k,PyObject*v){
#ifdef FP_INLINE_OBJ
    if(CLONG(k)&&PyList_CheckExact(o)) return o_setitem_i(o,CV(k),v);
#endif
    return PyObject_SetItem(o,k,v); }
/* unpack exactly n items into new refs */
static __attribute__((unused)) int o_unpack(PyObject*o,Py_ssize_t n,PyObject**out){
    PyObject*s=(PyTuple_CheckExact(o)||PyList_CheckExact(o))?Py_NewRef(o):PySequence_Tuple(o); if(!s) return -1;
    Py_ssize_t m=PySequence_Fast_GET_SIZE(s);
    if(m!=n){ PyErr_Format(PyExc_ValueError,m>n?"too many values to unpack (expected %zd, got %zd)":"not enough values to unpack (expected %zd, got %zd)",n,m); Py_DECREF(s); return -1; }
    for(Py_ssize_t i=0;i<n;i++) out[i]=Py_NewRef(PySequence_Fast_GET_ITEM(s,i));
    Py_DECREF(s); return 0; }
static __attribute__((unused)) i64 str_ord(PyObject*s,i64 i){
    Py_ssize_t n=PyUnicode_GET_LENGTH(s); if(i<0)i+=n; if(UNLIKELY((u64)i>=(u64)n)){ PyErr_SetString(PyExc_IndexError,"string index out of range"); return ERR_I64; }
    return PyUnicode_READ_CHAR(s,i); }
static __attribute__((unused)) i64 bytes_at(PyObject*s,i64 i){
    Py_ssize_t n=PyBytes_GET_SIZE(s); if(i<0)i+=n; if(UNLIKELY((u64)i>=(u64)n)){ PyErr_SetString(PyExc_IndexError,"index out of range"); return ERR_I64; }
    return (unsigned char)PyBytes_AS_STRING(s)[i]; }

INL i64 nl_index_i(NList*l,i64 v){ i64*d=(i64*)l->data; Py_ssize_t n=l->n; for(Py_ssize_t i=0;i<n;i++) if(d[i]==v) return i; return -1; }
/* mask: 1 lower bound given, 2 upper, 4 step */
INL void slice_fix(Py_ssize_t n,i64*a,i64*b,int m){ if(!(m&1))*a=0; else if(*a<0){*a+=n; if(*a<0)*a=0;} if(!(m&2))*b=n; else if(*b<0){*b+=n; if(*b<0)*b=0;} if(*a>n)*a=n; if(*b>n)*b=n; if(*b<*a)*b=*a; }
static __attribute__((unused)) PyObject*o_list_slice(PyObject*o,i64 a,i64 b,int m){ slice_fix(PyList_GET_SIZE(o),&a,&b,m); return PyList_GetSlice(o,a,b); }
/* i may be negative; NULL with IndexError */
INL PyObject*o_list_pop(PyObject*o,i64 i){ Py_ssize_t n=PyList_GET_SIZE(o); if(UNLIKELY(!n)){ PyErr_SetString(PyExc_IndexError,"pop from empty list"); return NULL; }
    if(i<0) i+=n; if(UNLIKELY((u64)i>=(u64)n)){ PyErr_SetString(PyExc_IndexError,"pop index out of range"); return NULL; }
    PyObject**d=((PyListObject*)o)->ob_item,*r=d[i]; if(i<n-1) memmove(d+i,d+i+1,(size_t)(n-1-i)*sizeof*d); Py_SET_SIZE((PyVarObject*)o,n-1); return r; }
/* does a list d levels deep contain an ordinary list at the bottom, where native storage is expected? */
static __attribute__((unused)) int fp_plain(PyObject*o,int d){ if(!PyList_CheckExact(o)) return 0; if(d==1) return 1; for(Py_ssize_t i=0;i<PyList_GET_SIZE(o);i++) if(fp_plain(PyList_GET_ITEM(o,i),d-1)) return 1; return 0; }

/* join strings and decimal ints: obj, or n when obj is NULL */
typedef struct { PyObject*o; i64 n; } FmtPart;
static __attribute__((unused)) PyObject*fp_format(int k,const FmtPart*p){
    char dig[k][20]; int len[k]; Py_ssize_t tot=0; Py_UCS4 mx=127;
    for(int i=0;i<k;i++){ if(p[i].o){ tot+=PyUnicode_GET_LENGTH(p[i].o); if(!PyUnicode_IS_ASCII(p[i].o)){ Py_UCS4 m=PyUnicode_MAX_CHAR_VALUE(p[i].o); if(m>mx) mx=m; } }
        else { u64 v=p[i].n<0?-(u64)p[i].n:(u64)p[i].n; int q=20; do{ dig[i][--q]=(char)('0'+v%10); v/=10; }while(v); if(p[i].n<0) dig[i][--q]='-'; len[i]=q; tot+=20-q; } }
    PyObject*r=PyUnicode_New(tot,mx); if(!r) return NULL;
    Py_ssize_t at=0; int kind=PyUnicode_KIND(r); char*d=(char*)PyUnicode_DATA(r);
    for(int i=0;i<k;i++){
        if(p[i].o){ Py_ssize_t n=PyUnicode_GET_LENGTH(p[i].o); int kd=PyUnicode_KIND(p[i].o);
            if(kd==kind) memcpy(d+at*kind,PyUnicode_DATA(p[i].o),(size_t)(n*kind)); else for(Py_ssize_t j=0;j<n;j++) PyUnicode_WRITE(kind,d,at+j,PyUnicode_READ(kd,PyUnicode_DATA(p[i].o),j));
            at+=n; }
        else for(int q=len[i];q<20;q++) PyUnicode_WRITE(kind,d,at++,dig[i][q]); }
    return r; }

/* ---------- native dict ---------- */
INL u64 hash_i64(i64 k){ u64 h=(u64)k*0x9E3779B97F4A7C15ULL; return (h^(h>>32))&0x7fffffffffffffffULL; }
INL NEnt*nd_find_i(NDict*d,i64 k,u64 h){ if(!d->idx) return NULL; u64 i=h&d->mask;
    for(;;){ int32_t e=d->idx[i]; if(e==-1) return NULL; if(e>=0&&d->ent[e].h==h&&d->ent[e].k.i==k) return &d->ent[e]; i=(i+1)&d->mask; } }
INL u64 hash_obj(Py_hash_t h0){ u64 h=(u64)h0*0x9E3779B97F4A7C15ULL; return (h^(h>>32))&0x7fffffffffffffffULL; }
/* exact str key; entries may still hold any object */
INL NEnt*nd_find_s(RTApi*RT,NDict*d,PyObject*k,u64*ph,int*er){ Py_hash_t h0=((PyASCIIObject*)k)->hash; if(UNLIKELY(h0==-1)) h0=PyObject_Hash(k);
    u64 h=hash_obj(h0); *ph=h; if(!d->idx) return NULL; u64 i=h&d->mask;
    for(;;){ int32_t e=d->idx[i]; if(e==-1) return NULL;
        if(e>=0&&d->ent[e].h==h){ PyObject*q=d->ent[e].k.o; if(q==k) return &d->ent[e];
            if(UNLIKELY(!PyUnicode_CheckExact(q))) return RT->ndict_find_obj(d,k,ph,er);
            if(PyUnicode_GET_LENGTH(q)==PyUnicode_GET_LENGTH(k)&&PyUnicode_KIND(q)==PyUnicode_KIND(k)
               &&!memcmp(PyUnicode_DATA(q),PyUnicode_DATA(k),(size_t)(PyUnicode_GET_LENGTH(k)*PyUnicode_KIND(k)))) return &d->ent[e]; }
        i=(i+1)&d->mask; } }
/* key must be absent; returns fresh entry (value uninitialised) */
INL NEnt*nd_insert(RTApi*RT,NDict*d,u64 h){ if(UNLIKELY(d->nent==d->cap)&&RT->ndict_grow(d)) return NULL;
    u64 i=h&d->mask; while(d->idx[i]>=0) i=(i+1)&d->mask;
    d->idx[i]=(int32_t)d->nent; NEnt*e=&d->ent[d->nent++]; e->h=h; d->used++; return e; }

/* ---------- recursion guard ---------- */
#include <pthread.h>
static __thread uintptr_t fp_stack_lo __attribute__((tls_model("initial-exec"),unused)),fp_stack_size __attribute__((tls_model("initial-exec"),unused));
COLD void fp_stack_init(void){ pthread_attr_t a; void*lo; size_t sz; pthread_getattr_np(pthread_self(),&a); pthread_attr_getstack(&a,&lo,&sz); pthread_attr_destroy(&a);
    size_t use=sz>(8u<<20)?(8u<<20):sz; fp_stack_lo=(uintptr_t)lo+sz-use+(use>(1u<<20)?(512u<<10):(use/4)); fp_stack_size=(uintptr_t)lo+sz-fp_stack_lo; }
INL int fp_stack_bad(void){ return UNLIKELY((uintptr_t)__builtin_frame_address(0)<fp_stack_lo); }
COLD void raise_rec(void){ PyErr_SetString(PyExc_RecursionError,"maximum recursion depth exceeded"); }
