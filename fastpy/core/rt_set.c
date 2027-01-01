/* frozenset[int].  The values are Python's own frozensets.  If all items are ints of 0 .. 63, a 64-bit mask says all that <=, -, &, len, min ... need;
 * it is kept in `finger`, which only the pop() of ordinary sets uses (0: not known yet; the number of bits is not the number of items: it has other items).
 * The result of an operator is such a mask alone at first, a `Later`: whether anybody will ever want its table is not known.  fs_fill makes the table, by letting Python
 * do the operator, so that the order of the items is Python's, and turns the object into an ordinary frozenset in place.  Nothing but the functions here and
 * compiled functions ever see a Later: passes.fill_sets. */
static void later_free(PyObject*);
static PyTypeObject Later={ PyVarObject_HEAD_INIT(NULL,0) .tp_name="fastpy.later",.tp_basicsize=sizeof(PySetObject),.tp_dealloc=later_free,.tp_flags=Py_TPFLAGS_DEFAULT };
#define PSET(o) ((PySetObject*)(o))
#define IS_LATER(o) (Py_TYPE(o)==&Later)
#define L_LEFT(o) (PSET(o)->smalltable[0].key)       /* the operands, the operator, and how many Laters are below */
#define L_RIGHT(o) (PSET(o)->smalltable[1].key)
#define L_OP(o) (PSET(o)->smalltable[0].hash)
#define L_DEPTH(o) (PSET(o)->smalltable[1].hash)
enum { LATER_DEPTH=24, LATER_POOL=256 };
static PyObject*later_pool[LATER_POOL]; static int later_n;

static void later_free(PyObject*o){ PyObject*a=L_LEFT(o),*b=L_RIGHT(o); L_LEFT(o)=L_RIGHT(o)=NULL; if(later_n<LATER_POOL) later_pool[later_n++]=o; else PyObject_GC_Del(o); Py_DECREF(a); Py_DECREF(b); }

static __attribute__((noinline)) int fs_scan(PyObject*o,u64*m){ PySetObject*s=PSET(o); if(!s->used){ *m=0; return 1; }
    if(s->finger) return 0; u64 v=0; if(s->used<=64) for(Py_ssize_t i=0;i<=s->mask;i++){ PyObject*k=s->table[i].key; if(!k||s->table[i].hash==-1) continue;
        if(!PyLong_CheckExact(k)||!_PyLong_IsCompact((PyLongObject*)k)) goto other; i64 x=_PyLong_CompactValue((PyLongObject*)k); if((u64)x>63) goto other; v|=1ull<<x; }
    if(__builtin_popcountll(v)==s->used){ s->finger=(Py_ssize_t)v; *m=v; return 1; }
other: s->finger=s->used==1?3:1; return 0; }
static inline int fs_mask(PyObject*o,u64*m){ u64 f=(u64)PSET(o)->finger; if(IS_LATER(o)||f&&__builtin_popcountll(f)==PSET(o)->used){ *m=f; return 1; } return fs_scan(o,m); }

static PyObject*set_op(i64 k,PyObject*a,PyObject*b){ return k==1?PyNumber_Subtract(a,b):k==4?PyNumber_And(a,b):k==5?PyNumber_Or(a,b):PyNumber_Xor(a,b); }
static void n_fs_fill(PyObject*o){ if(!o||LIKELY(!IS_LATER(o))) return; PyObject*a=L_LEFT(o),*b=L_RIGHT(o),*x=PyErr_GetRaisedException(); n_fs_fill(a); n_fs_fill(b);
    PySetObject*s=PSET(o),*r=PSET(set_op(L_OP(o),a,b)); if(!r||Py_REFCNT(r)!=1||!PyFrozenSet_CheckExact(r)) Py_FatalError("fastpy: no memory for a set");
    s->fill=r->fill; s->used=r->used; s->mask=r->mask; memcpy(s->smalltable,r->smalltable,sizeof s->smalltable); s->table=r->table==r->smalltable?s->smalltable:r->table;
    r->fill=r->used=0; r->mask=PySet_MINSIZE-1; r->table=r->smalltable; memset(r->smalltable,0,sizeof r->smalltable); Py_DECREF(r);
    Py_SET_TYPE(o,&PyFrozenSet_Type); PyObject_GC_Track(o); Py_DECREF(a); Py_DECREF(b); PyErr_SetRaisedException(x); }

static Ro n_fs_op(i64 k,PyObject*a,PyObject*b){ u64 x,y; if(!fs_mask(a,&x)||!fs_mask(b,&y)){ n_fs_fill(a); n_fs_fill(b); return ro(set_op(k,a,b)); }
    i64 d=IS_LATER(a)?L_DEPTH(a):0; if(IS_LATER(b)&&L_DEPTH(b)>d) d=L_DEPTH(b); if(d>=LATER_DEPTH){ n_fs_fill(a); n_fs_fill(b); d=0; }
    PyObject*o; if(later_n){ o=later_pool[--later_n]; Py_SET_REFCNT(o,1); Py_SET_TYPE(o,&Later); } else{ o=(PyObject*)PyObject_GC_New(PySetObject,&PyFrozenSet_Type); if(!o) return BAD(Ro); Py_SET_TYPE(o,&Later); memset((char*)o+sizeof(PyObject),0,sizeof(PySetObject)-sizeof(PyObject)); PSET(o)->hash=-1; }
    PSET(o)->finger=(Py_ssize_t)(k==1?x&~y:k==4?x&y:k==5?x|y:x^y); L_LEFT(o)=Py_NewRef(a); L_RIGHT(o)=Py_NewRef(b); L_OP(o)=k; L_DEPTH(o)=d+1; return (Ro){0,o}; }
static Rb n_fs_cmp(PyObject*a,PyObject*b,i64 op){ u64 x,y; if(!fs_mask(a,&x)||!fs_mask(b,&y)){ n_fs_fill(a); n_fs_fill(b); return n_rich(a,b,op); }
    switch(op){ case Py_LT: return (Rb){0,!(x&~y)&&x!=y}; case Py_LE: return (Rb){0,!(x&~y)}; case Py_EQ: return (Rb){0,x==y}; case Py_NE: return (Rb){0,x!=y}; case Py_GT: return (Rb){0,!(y&~x)&&x!=y}; default: return (Rb){0,!(y&~x)}; } }
static i64 n_fs_len(PyObject*o){ return IS_LATER(o)?__builtin_popcountll((u64)PSET(o)->finger):PSET(o)->used; }
static Rb n_fs_has(PyObject*o,i64 v){ u64 x; if(fs_mask(o,&x)) return (Rb){0,(u64)v<64&&x>>v&1}; PyObject*k=box_i64(v); if(!k) return BAD(Rb); int r=PySet_Contains(o,k); Py_DECREF(k); return rb(r); }
static Ri n_fs_least(PyObject*o,i64 max){ u64 x; if(fs_mask(o,&x)&&x) return (Ri){0,max?63-__builtin_clzll(x):__builtin_ctzll(x)};
    PySetObject*s=PSET(o); if(IS_LATER(o)||!s->used){ PyErr_SetString(PyExc_ValueError,max?"max() iterable argument is empty":"min() iterable argument is empty"); return BAD(Ri); }
    i64 best=0; int any=0; for(Py_ssize_t i=0;i<=s->mask;i++){ PyObject*k=s->table[i].key; if(!k||s->table[i].hash==-1) continue; Ri v=c_unbox_int(k); if(v.e) return v; if(!any||(max?v.v>best:v.v<best)) best=v.v; any=1; } return (Ri){0,best}; }
static i64 n_fs_next(PyObject*o,i64 i){ n_fs_fill(o); return n_set_next(o,i); }
/* A set of the keys of a dict with native storage: room for all of them at once, as Python makes it for a dict, and as they are all different each goes to the first free place (Objects/setobject.c, set_update_dict, set_insert_clean) */
static void keys_place(setentry*to,u64 mask,PyObject*k,Py_hash_t h){ u64 p=(u64)h,i=p&mask; for(;;){ setentry*t=&to[i]; int n=i+9<=mask?9:0; do{ if(!t->key){ t->key=k; t->hash=h; return; } t++; }while(n--); p>>=5; i=(i*5+1+p)&mask; } }
static Ro set_of_keys(NDict*d,int frozen){ PyObject*o=frozen?PyFrozenSet_New(NULL):PySet_New(NULL); if(!o) return BAD(Ro); PySetObject*s=PSET(o); i64 n=8;
    if(d->used*5>=7*3){ while(n<=d->used*2) n<<=1; setentry*t=PyMem_Calloc((size_t)n,sizeof(setentry)); if(!t){ Py_DECREF(o); PyErr_NoMemory(); return BAD(Ro); } s->table=t; s->mask=n-1; }
    for(i64 i=0;i<d->nent;i++) if(d->ent[i].h!=NDEAD){ PyObject*k=d->kt=='O'?Py_NewRef(d->ent[i].k.o):box_i64(d->ent[i].k.i); Py_hash_t h=k?PyObject_Hash(k):-1; if(h==-1){ Py_XDECREF(k); Py_DECREF(o); return BAD(Ro); } keys_place(s->table,(u64)s->mask,k,h); s->fill++; s->used++; }
    return (Ro){0,o}; }
#define KEYS(it) (!PyDict_CheckExact(it)&&!PyAnySet_Check(it))
static Ro n_frozen_new(PyObject*it){ if(it&&KEYS(it)) return set_of_keys((NDict*)it,1);  return it&&PyFrozenSet_CheckExact(it)?(Ro){0,Py_NewRef(it)}:ro(PyFrozenSet_New(it)); }
static Ro n_set_copy(PyObject*it){ if(KEYS(it)) return set_of_keys((NDict*)it,0); return ro(PySet_New(it)); }
