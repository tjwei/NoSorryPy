/* Runtime for ordinary Python code: the meaning of each operation on objects,
 * as CPython's evaluation loop defines it.  Arguments are borrowed, results are
 * new references.  Included by rt_core.c. */
typedef PyObject *O;
#define TS PyThreadState_GetUnchecked()
#define ROBJ(x) ({ O r_=(x); (Ro){r_==NULL,r_}; })
#define RINT(x) ({ i64 r_=(x); (Ri){r_<0,r_}; })
#define TAGGED(m) ((uintptr_t)(m)&1)
#define UNTAG(m) ((O)((uintptr_t)(m)&~(uintptr_t)1))

/* ---- ints and floats come from CPython's own free lists, and go back there, without a call */
static inline struct _Py_freelists*freelists(void){ PyInterpreterState*h=_PyRuntime.interpreters.head; return &(LIKELY(!h->next)?h:TS->interp)->object_state.freelists; }
#define WATCHED UNLIKELY(_PyRuntime.ref_tracer.tracer_func!=NULL)               /* somebody wants to hear of every object */
static inline O reuse(struct _Py_freelist*l){ O v=l->freelist; if(UNLIKELY(!v||WATCHED)) return NULL; l->freelist=*(void**)v; l->size--; v->ob_refcnt_full=1; return v; }
static inline O new_int(i64 x){
    if((u64)(x+_PY_NSMALLNEGINTS)<_PY_NSMALLNEGINTS+_PY_NSMALLPOSINTS) return (O)&_PyLong_SMALL_INTS[_PY_NSMALLNEGINTS+x];
    if(LIKELY(x<(i64)PyLong_BASE&&x>-(i64)PyLong_BASE)){ PyLongObject*v=(PyLongObject*)reuse(&freelists()->ints); if(LIKELY(v!=NULL)){ _PyLong_SetSignAndDigitCount(v,x<0?-1:1,1); v->long_value.ob_digit[0]=(digit)(x<0?-x:x); return (O)v; } }
    return PyLong_FromLongLong(x); }
/* the value of an int of at most two digits (60 bits) */
static inline int middling(O a,i64*x){ if(!PyLong_CheckExact(a)) return 0; uintptr_t t=((PyLongObject*)a)->long_value.lv_tag; if(t>=(uintptr_t)3<<NON_SIZE_BITS) return 0;
    digit*d=((PyLongObject*)a)->long_value.ob_digit; i64 v=t>=(uintptr_t)2<<NON_SIZE_BITS?(i64)d[1]<<PyLong_SHIFT|d[0]:(i64)d[0]; *x=(1-(i64)(t&SIGN_MASK))*v; return 1; }
static inline O new_float(f64 x){ PyFloatObject*v=(PyFloatObject*)reuse(&freelists()->floats); if(LIKELY(v!=NULL)){ v->ob_fval=x; return (O)v; } return PyFloat_FromDouble(x); }
static inline void free_object(O v){ struct _Py_freelist*l; int most;
    if(Py_IS_TYPE(v,&PyLong_Type)&&_PyLong_IsCompact((PyLongObject*)v)&&!_PyLong_IsSmallInt((PyLongObject*)v)) l=&freelists()->ints, most=Py_ints_MAXFREELIST;
    else if(Py_IS_TYPE(v,&PyFloat_Type)) l=&freelists()->floats, most=Py_floats_MAXFREELIST;
    else { _Py_Dealloc(v); return; }
    if(UNLIKELY(l->size>=most||l->size<0||WATCHED)){ _Py_Dealloc(v); return; }
    *(void**)v=l->freelist; l->freelist=v; l->size++; }

/* ---- attributes.  A cache belongs to one place in the program. */
typedef struct { unsigned tag, aux; O v; i64 off; i64 kind; } Cache;
enum { A_NONE, A_SLOT, A_INLINE, A_TYPE, A_METHOD, A_PROP, A_CLASS, A_FAIL };   /* A_CLASS: o itself is a class; off is its address, tag its own */
#define VALID(tp,c) LIKELY((tp)->tp_version_tag==(c)->tag&&(c)->tag)
typedef struct { PyObject_HEAD O get; } PropHead;       /* the start of CPython's propertyobject; checked in py_init */
#define CLASS_HIT(c,o) (c->kind==A_CLASS&&c->off==(i64)(uintptr_t)o&&((PyTypeObject*)o)->tp_version_tag==c->tag)
static O call_prop(O get,O o);
/* position of a name among the shared keys of a type's instances, or -1 */
static Py_ssize_t shared_pos(PyTypeObject*tp,O name){ PyDictKeysObject*k=((PyHeapTypeObject*)tp)->ht_cached_keys; if(!k||!DK_IS_UNICODE(k)) return -1;
    PyDictUnicodeEntry*e=DK_UNICODE_ENTRIES(k); for(Py_ssize_t i=0;i<k->dk_nentries;i++) if(e[i].me_key==name) return i; return -1; }
/* Remember how `name` was found on objects of this type; only plain cases. */
static void attr_learn(Cache*c,O o,O name){
    PyTypeObject*tp=Py_TYPE(o); c->kind=A_NONE; c->tag=0;
    if(++c->aux>64) { c->kind=A_FAIL; return; }
    if(tp==&PyType_Type){                           /* C.name: found in the class, nothing that has to be bound, not a name of `type` */
        PyTypeObject*cls=(PyTypeObject*)o; if(_PyType_Lookup(tp,name)) return;
        O d=_PyType_Lookup(cls,name); unsigned tag=cls->tp_version_tag; if(!d||!tag||(Py_TYPE(d)->tp_descr_get&&!PyFunction_Check(d))) return;
        c->v=d; c->off=(i64)(uintptr_t)o; c->tag=tag; c->kind=A_CLASS; return; }
    if(tp->tp_getattro!=PyObject_GenericGetAttr) return;
    O d=_PyType_Lookup(tp,name);                    /* borrowed; assigns a version tag */
    unsigned tag=tp->tp_version_tag; if(!tag) return;
    int managed=(tp->tp_flags&Py_TPFLAGS_MANAGED_DICT)!=0;
    if(d){ descrgetfunc g=Py_TYPE(d)->tp_descr_get;
        if(Py_IS_TYPE(d,&PyMemberDescr_Type)){ PyMemberDef*m=((PyMemberDescrObject*)d)->d_member; if(m->type==Py_T_OBJECT_EX&&!(m->flags&Py_AUDIT_READ)&&PyType_IsSubtype(tp,PyDescr_TYPE(d))){ c->off=m->offset; c->kind=A_SLOT; c->tag=tag; } return; }
        if(Py_IS_TYPE(d,&PyProperty_Type)){ O get=((PropHead*)d)->get; if(get&&PyFunction_Check(get)){ c->v=get; c->tag=tag; c->kind=A_PROP; } return; }
        if(g&&Py_TYPE(d)->tp_descr_set) return;
        if(!managed&&tp->tp_dictoffset) return;
        if(g&&!(Py_TYPE(d)->tp_flags&Py_TPFLAGS_METHOD_DESCRIPTOR)) return;
        c->v=d; c->tag=tag; c->kind=g?A_METHOD:A_TYPE; c->off=managed?-1:-2; return; }
    if(tp->tp_flags&Py_TPFLAGS_INLINE_VALUES){ Py_ssize_t i=shared_pos(tp,name); if(i<0) return; c->off=i; c->kind=A_INLINE; c->tag=tag; } }
/* Is the class attribute not hidden by one of the instance?  off: -2 no instance dictionary, else the number of shared keys known not to hold the name */
static int shadow_free(Cache*c,PyTypeObject*tp,O o,O name){
    if(c->off==-2) return 1;
    PyDictObject*d=_PyObject_GetManagedDict(o);
    if(d){ if(!d->ma_used) return 1; int r=PyDict_Contains((O)d,name); if(r<0) PyErr_Clear(); return r==0; }
    if(!(tp->tp_flags&Py_TPFLAGS_INLINE_VALUES)) return 1;
    PyDictKeysObject*k=((PyHeapTypeObject*)tp)->ht_cached_keys; if(!k) return 0; if(k->dk_nentries==c->off) return 1;
    if(shared_pos(tp,name)>=0) return 0; c->off=k->dk_nentries; return 1; }
static O attr_fast(Cache*c,O o,O name){
    PyTypeObject*tp=Py_TYPE(o);
    if(VALID(tp,c)) switch(c->kind){
        case A_SLOT:{ O v=*(O*)((char*)o+c->off); if(v) return Py_NewRef(v); break; }
        case A_INLINE:{ PyDictValues*vs=_PyObject_InlineValues(o); if(vs->valid){ O v=vs->values[c->off]; if(v) return Py_NewRef(v); } break; }
        case A_TYPE: if(shadow_free(c,tp,o,name)) return Py_NewRef(c->v); break; }
    return NULL; }
static Ro c_getattr(Cache*c,O o,O name){ O v=attr_fast(c,o,name); if(LIKELY(v!=NULL)) return (Ro){0,v};
    if(CLASS_HIT(c,o)) return (Ro){0,Py_NewRef(c->v)};
    if(c->kind==A_PROP&&VALID(Py_TYPE(o),c)) return ROBJ(call_prop(c->v,o));
    v=PyObject_GetAttr(o,name); if(v&&c->kind!=A_FAIL&&!VALID(Py_TYPE(o),c)) attr_learn(c,o,name); return (Ro){!v,v}; }
/* for a call o.name(...): a function that wants o as first argument comes back tagged */
static Ro c_method(Cache*c,O o,O name){ PyTypeObject*tp=Py_TYPE(o);
    if(VALID(tp,c)&&c->kind==A_METHOD&&shadow_free(c,tp,o,name)) return (Ro){0,(O)((uintptr_t)Py_NewRef(c->v)|1)};
    O v=attr_fast(c,o,name); if(v) return (Ro){0,v};
    if(CLASS_HIT(c,o)) return (Ro){0,Py_NewRef(c->v)};
    O m=NULL; int un=_PyObject_GetMethod(o,name,&m); if(!m) return BAD(Ro);
    if(c->kind!=A_FAIL&&!VALID(tp,c)) attr_learn(c,o,name);
    return (Ro){0,un?(O)((uintptr_t)m|1):m}; }
static void setattr_learn(Cache*c,O o,O name){ PyTypeObject*tp=Py_TYPE(o); c->kind=A_NONE; c->tag=0;
    if(++c->aux>64){ c->kind=A_FAIL; return; }
    if(tp->tp_setattro!=PyObject_GenericSetAttr) return;
    O d=_PyType_Lookup(tp,name); unsigned tag=tp->tp_version_tag; if(!tag) return;
    if(d){ if(Py_IS_TYPE(d,&PyMemberDescr_Type)){ PyMemberDef*m=((PyMemberDescrObject*)d)->d_member; if(m->type==Py_T_OBJECT_EX&&!m->flags&&PyType_IsSubtype(tp,PyDescr_TYPE(d))){ c->off=m->offset; c->kind=A_SLOT; c->tag=tag; } return; }
        if(Py_TYPE(d)->tp_descr_set) return; }
    if(tp->tp_flags&Py_TPFLAGS_INLINE_VALUES){ Py_ssize_t i=shared_pos(tp,name); if(i<0) return; c->off=i; c->kind=A_INLINE; c->tag=tag; } }
static i64 c_setattr(Cache*c,O o,O name,O v){ PyTypeObject*tp=Py_TYPE(o);
    if(VALID(tp,c)){
        if(c->kind==A_INLINE){ PyDictValues*vs=_PyObject_InlineValues(o); if(vs->valid&&!_PyObject_GetManagedDict(o)){ O old=vs->values[c->off]; vs->values[c->off]=Py_NewRef(v); if(!old) _PyDictValues_AddToInsertionOrder(vs,c->off); else Py_DECREF(old); return 0; } }
        else if(c->kind==A_SLOT){ O*p=(O*)((char*)o+c->off),old=*p; *p=Py_NewRef(v); Py_XDECREF(old); return 0; } }
    if(PyObject_SetAttr(o,name,v)<0) return 1; if(c->kind!=A_FAIL&&!VALID(tp,c)&&Py_TYPE(o)==tp) setattr_learn(c,o,name); return 0; }
static i64 c_delattr(O o,O name){ return PyObject_DelAttr(o,name)<0; }

/* ---- cells */
static Ro c_cell_new(O v){ return ROBJ(PyCell_New(v)); }
static i64 unbound(O name,i64 isfree){ PyErr_Format(isfree?PyExc_NameError:PyExc_UnboundLocalError,isfree?"cannot access free variable '%U' where it is not associated with a value in enclosing scope":"cannot access local variable '%U' where it is not associated with a value",name); return 1; }
static Ro c_cell_load(O c,O name,i64 isfree){ O v=((PyCellObject*)c)->ob_ref; if(UNLIKELY(!v)){ unbound(name,isfree); return BAD(Ro); } return (Ro){0,Py_NewRef(v)}; }
static void c_cell_store(O c,O v){ O old=((PyCellObject*)c)->ob_ref; ((PyCellObject*)c)->ob_ref=Py_XNewRef(v); Py_XDECREF(old); }
static i64 c_cell_del(O c,O name,i64 isfree){ if(!((PyCellObject*)c)->ob_ref) return unbound(name,isfree); c_cell_store(c,NULL); return 0; }

/* ---- operators, numbered as the interpreter numbers them */
enum { ADD,AND,FDIV,SHL,MATMUL,MUL,MOD,OR,POW,SHR,SUB,DIV,XOR };
static binaryfunc BINOP[]={z_add,PyNumber_And,z_div,PyNumber_Lshift,PyNumber_MatrixMultiply,z_mul,z_mod,PyNumber_Or,z_pow,PyNumber_Rshift,z_sub,PyNumber_TrueDivide,PyNumber_Xor};
static binaryfunc IOP[]={z_iadd,PyNumber_InPlaceAnd,z_idiv,PyNumber_InPlaceLshift,PyNumber_InPlaceMatrixMultiply,z_imul,z_imod,PyNumber_InPlaceOr,z_ipow,PyNumber_InPlaceRshift,z_isub,PyNumber_InPlaceTrueDivide,PyNumber_InPlaceXor};
/* small ints and floats at once; compact ints have at most 30 bits, so nothing here overflows */
static inline O arith(i64 op,O a,O b,binaryfunc*slow){
    if(CLONG(a)&&CLONG(b)){ i64 x=CV(a),y=CV(b); switch(op){ case ADD:return new_int(x+y); case SUB:return new_int(x-y); case MUL:return new_int(x*y); case AND:return new_int(x&y); case OR:return new_int(x|y); case XOR:return new_int(x^y);
        case FDIV:if(y) return new_int(fdiv_raw(x,y)); break; case MOD:if(y) return new_int(fmod_raw(x,y)); break; case SHR:if(y>=0) return new_int(x>>(y>63?63:y)); break; case SHL:if((u64)y<32) return new_int(x*((i64)1<<y)); break; case DIV:if(y) return new_float((f64)x/(f64)y); } }
    else if(PyFloat_CheckExact(a)&&PyFloat_CheckExact(b)){ f64 x=FV(a),y=FV(b); switch(op){ case ADD:return new_float(x+y); case SUB:return new_float(x-y); case MUL:return new_float(x*y); case DIV:if(y!=0) return new_float(x/y); } }
    else if(op==ADD||op==SUB||op==AND||op==OR||op==XOR){ i64 x,y; if(middling(a,&x)&&middling(b,&y)) return new_int(op==ADD?x+y:op==SUB?x-y:op==AND?x&y:op==OR?x|y:x^y); }
    return slow[op](a,b); }
static Ro c_op0(O a,O b){ return ROBJ(arith(ADD,a,b,BINOP)); }
static Ro c_iop0(O a,O b){ return ROBJ(arith(ADD,a,b,IOP)); }
static Ro c_op1(O a,O b){ return ROBJ(arith(AND,a,b,BINOP)); }
static Ro c_iop1(O a,O b){ return ROBJ(arith(AND,a,b,IOP)); }
static Ro c_op2(O a,O b){ return ROBJ(arith(FDIV,a,b,BINOP)); }
static Ro c_iop2(O a,O b){ return ROBJ(arith(FDIV,a,b,IOP)); }
static Ro c_op3(O a,O b){ return ROBJ(arith(SHL,a,b,BINOP)); }
static Ro c_iop3(O a,O b){ return ROBJ(arith(SHL,a,b,IOP)); }
static Ro c_op4(O a,O b){ return ROBJ(arith(MATMUL,a,b,BINOP)); }
static Ro c_iop4(O a,O b){ return ROBJ(arith(MATMUL,a,b,IOP)); }
static Ro c_op5(O a,O b){ return ROBJ(arith(MUL,a,b,BINOP)); }
static Ro c_iop5(O a,O b){ return ROBJ(arith(MUL,a,b,IOP)); }
static Ro c_op6(O a,O b){ return ROBJ(arith(MOD,a,b,BINOP)); }
static Ro c_iop6(O a,O b){ return ROBJ(arith(MOD,a,b,IOP)); }
static Ro c_op7(O a,O b){ return ROBJ(arith(OR,a,b,BINOP)); }
static Ro c_iop7(O a,O b){ return ROBJ(arith(OR,a,b,IOP)); }
static Ro c_op8(O a,O b){ return ROBJ(arith(POW,a,b,BINOP)); }
static Ro c_iop8(O a,O b){ return ROBJ(arith(POW,a,b,IOP)); }
static Ro c_op9(O a,O b){ return ROBJ(arith(SHR,a,b,BINOP)); }
static Ro c_iop9(O a,O b){ return ROBJ(arith(SHR,a,b,IOP)); }
static Ro c_op10(O a,O b){ return ROBJ(arith(SUB,a,b,BINOP)); }
static Ro c_iop10(O a,O b){ return ROBJ(arith(SUB,a,b,IOP)); }
static Ro c_op11(O a,O b){ return ROBJ(arith(DIV,a,b,BINOP)); }
static Ro c_iop11(O a,O b){ return ROBJ(arith(DIV,a,b,IOP)); }
static Ro c_op12(O a,O b){ return ROBJ(arith(XOR,a,b,BINOP)); }
static Ro c_iop12(O a,O b){ return ROBJ(arith(XOR,a,b,IOP)); }
/* x = x + y for the variable at `slot`: a string that only the variable holds grows in place */
static Ro c_concat(O*slot,i64 inplace,O a,O b){
    if(PyUnicode_CheckExact(a)&&PyUnicode_CheckExact(b)&&*slot==a){ *slot=(O)1; PyUnicode_Append(&a,b); return (Ro){!a,a}; }
    return ROBJ(arith(ADD,a,b,inplace?IOP:BINOP)); }
static Ro c_unary(i64 op,O a){ return ROBJ(op==0?PyNumber_Negative(a):op==1?PyNumber_Positive(a):PyNumber_Invert(a)); }
static Ri c_truth(O o){ if(o==Py_True) return (Ri){0,1}; if(o==Py_False||o==Py_None) return (Ri){0,0}; return RINT(PyObject_IsTrue(o)); }
static Ro c_compare(i64 op,O a,O b){ return ROBJ(PyObject_RichCompare(a,b,(int)op)); }
#define CMPOP(x,y) (op==Py_LT?x<y:op==Py_LE?x<=y:op==Py_EQ?x==y:op==Py_NE?x!=y:op==Py_GT?x>y:x>=y)
static inline __attribute__((always_inline)) Ri test(i64 op,O a,O b){                  /* the truth of a comparison */
    if(CLONG(a)&&CLONG(b)){ i64 x=CV(a),y=CV(b); return (Ri){0,CMPOP(x,y)}; }
    if(PyFloat_CheckExact(a)&&PyFloat_CheckExact(b)){ f64 x=FV(a),y=FV(b); return (Ri){0,CMPOP(x,y)}; }
    { i64 x,y; if(middling(a,&x)&&middling(b,&y)) return (Ri){0,CMPOP(x,y)}; }
    if(a==b&&PyUnicode_CheckExact(a)&&(op==Py_EQ||op==Py_NE)) return (Ri){0,op==Py_EQ};
    O r=PyObject_RichCompare(a,b,(int)op); if(!r) return BAD(Ri); if(r==Py_True) return (Ri){0,1}; if(r==Py_False) return (Ri){0,0}; int t=PyObject_IsTrue(r); Py_DECREF(r); return RINT(t); }
static Ri c_test0(O a,O b){ return test(Py_LT,a,b); }
static Ri c_test1(O a,O b){ return test(Py_LE,a,b); }
static Ri c_test2(O a,O b){ return test(Py_EQ,a,b); }
static Ri c_test3(O a,O b){ return test(Py_NE,a,b); }
static Ri c_test4(O a,O b){ return test(Py_GT,a,b); }
static Ri c_test5(O a,O b){ return test(Py_GE,a,b); }
static Ri c_contains(O x,O c){ return RINT(PySequence_Contains(c,x)); }

/* ---- items */
static O chars[256];                                /* strings of one character */
static Ro c_getitem(O o,O k){
    if(CLONG(k)){ i64 i=CV(k);
        if(PyList_CheckExact(o)){ Py_ssize_t n=PyList_GET_SIZE(o); if(i<0) i+=n; if((u64)i<(u64)n) return (Ro){0,Py_NewRef(PyList_GET_ITEM(o,i))}; }
        else if(PyTuple_CheckExact(o)){ Py_ssize_t n=PyTuple_GET_SIZE(o); if(i<0) i+=n; if((u64)i<(u64)n) return (Ro){0,Py_NewRef(PyTuple_GET_ITEM(o,i))}; }
        else if(PyUnicode_CheckExact(o)){ Py_ssize_t n=PyUnicode_GET_LENGTH(o); if(i<0) i+=n; if((u64)i<(u64)n){ Py_UCS4 ch=PyUnicode_READ_CHAR(o,i); if(ch<256) return (Ro){0,Py_NewRef(chars[ch])}; } } }
    if(PyDict_CheckExact(o)){ O v; int r=PyDict_GetItemRef(o,k,&v); if(r>0) return (Ro){0,v}; if(!r) _PyErr_SetKeyError(k); return BAD(Ro); }
    return ROBJ(PyObject_GetItem(o,k)); }
static i64 c_setitem(O o,O k,O v){
    if(PyList_CheckExact(o)&&CLONG(k)){ i64 i=CV(k),n=PyList_GET_SIZE(o); if(i<0) i+=n; if((u64)i<(u64)n){ O old=PyList_GET_ITEM(o,i); PyList_SET_ITEM(o,i,Py_NewRef(v)); Py_DECREF(old); return 0; } }
    return PyObject_SetItem(o,k,v)<0; }
static i64 c_delitem(O o,O k){ return PyObject_DelItem(o,k)<0; }
static Ro c_slice(O a,O b,O c){ return ROBJ(PySlice_New(a,b,c)); }
static Ro c_get_slice(O c,O a,O b){ O s=PySlice_New(a,b,Py_None); if(!s) return BAD(Ro); O r=PyObject_GetItem(c,s); Py_DECREF(s); return (Ro){!r,r}; }
static i64 c_set_slice(O c,O a,O b,O v){ O s=PySlice_New(a,b,Py_None); if(!s) return 1; int r=PyObject_SetItem(c,s,v); Py_DECREF(s); return r<0; }
static Ro c_len(O o){ Py_ssize_t n=PyObject_Length(o); if(n<0) return BAD(Ro); return ROBJ(PyLong_FromSsize_t(n)); }

/* ---- calls.  a[0] is the callable, the arguments follow */
/* Python functions are called without the checks PyObject_Vectorcall makes for C functions.  Making an object whose class
 * has a plain __init__ skips type.__call__. */
static initproc py_init_slot; static newfunc object_new_;
/* Someone starts to watch (sys.settrace, sys.setprofile, sys.monitoring, pdb) while compiled functions are running: at the next return of a call, or
 * the next round of a loop, the interpreter takes over (c_resume) with the frame as it is.  The upper bits of eval_breaker change whenever what is
 * watched changes, so one comparison after a call finds this, and pending signals too.
 * The frame says what is to be done: HAS a result of a call (kept in its first free place), RAISED, or JUST go on. */
enum { HAS=0xfff1, RAISED, JUST };
static uintptr_t quiet;                             /* eval_breaker as it is when nothing happens */
static int tools(PyThreadState*ts){ _Static_assert(sizeof(ts->interp->monitors)==16,"monitors"); const char*m=(const char*)&ts->interp->monitors; return ts->c_tracefunc||ts->c_profilefunc||(*(u64*)m|*(u64*)(m+8))||ts->interp->eval_frame; }
static int watched(PyThreadState*ts){
    if(tools(ts)||_PyFrame_GetCode(ts->current_frame)->_co_monitoring) return 1;
    quiet=ts->eval_breaker&~(uintptr_t)_PY_EVAL_EVENTS_MASK; return 0; }
static __attribute__((noinline)) O after(PyThreadState*ts,O r,int c){      /* c: it was a call into C, after which the interpreter looks for signals */
    if(c&&r&&(ts->eval_breaker&_PY_EVAL_EVENTS_MASK)&&_Py_HandlePending(ts)<0) Py_CLEAR(r);
    if(ts->tracing||!watched(ts)) return r;
    _PyInterpreterFrame*f=ts->current_frame;
    if(r){ f->localsplus[_PyFrame_GetCode(f)->co_nlocalsplus].bits=(uintptr_t)r; f->return_offset=HAS; return NULL; }
#ifdef FASTPY_PATCHES
    f->return_offset=RAISED;
#endif
    return NULL; }
#define AFTER(ts,r,c) (LIKELY((ts)->eval_breaker==quiet)?(r):after(ts,r,c))
static O py_len,py_append,py_isinstance;
/* The thread state, for the function called next (it would have to look it up).  Valid from here to that function's first instruction: the GIL is held. */
static struct { O func; PyThreadState*ts; } next_call;
static vectorcallfunc interpret;                    /* what CPython runs for a Python function */
static O call_prop(O get,O o){ O a[2]={NULL,o}; vectorcallfunc v=((PyFunctionObject*)get)->vectorcall; Py_INCREF(get); if(LIKELY(v!=interpret)){ next_call.func=get; next_call.ts=TS; }
    O r=v(get,a+1,1|PY_VECTORCALL_ARGUMENTS_OFFSET,NULL); Py_DECREF(get); return r; }
static inline __attribute__((always_inline)) O call_(PyThreadState*ts,O f,O*a,size_t nf,O kw){
    if(PyFunction_Check(f)){ if(LIKELY(((PyFunctionObject*)f)->vectorcall!=interpret)){ next_call.func=f; next_call.ts=ts; } return ((PyFunctionObject*)f)->vectorcall(f,a,nf,kw); }
    if(f==py_len&&!kw&&PyVectorcall_NARGS(nf)==1){ O o=a[0]; Py_ssize_t n; if(PyList_CheckExact(o)) n=PyList_GET_SIZE(o); else if(PyTuple_CheckExact(o)) n=PyTuple_GET_SIZE(o); else if(PyUnicode_CheckExact(o)) n=PyUnicode_GET_LENGTH(o); else if(PyDict_CheckExact(o)) n=PyDict_GET_SIZE(o); else goto other; return PyLong_FromSsize_t(n); }
    if(f==py_isinstance&&!kw&&PyVectorcall_NARGS(nf)==2){ if((O)Py_TYPE(a[0])==a[1]) return Py_True; int k=PyObject_IsInstance(a[0],a[1]); return k<0?NULL:k?Py_True:Py_False; }
    if(f==py_append&&!kw&&PyVectorcall_NARGS(nf)==2&&PyList_CheckExact(a[0])) return _PyList_AppendTakeRef((PyListObject*)a[0],Py_NewRef(a[1]))<0?NULL:Py_None;
other:
    if(Py_IS_TYPE(f,&PyType_Type)){ PyTypeObject*tp=(PyTypeObject*)f;
        if(tp->tp_init==py_init_slot&&py_init_slot&&tp->tp_new==object_new_&&tp->tp_alloc==PyType_GenericAlloc&&!(tp->tp_flags&Py_TPFLAGS_IS_ABSTRACT)&&(nf&PY_VECTORCALL_ARGUMENTS_OFFSET)){
            O init=_PyType_Lookup(tp,&_Py_ID(__init__));
            if(init&&PyFunction_Check(init)){ O self=PyType_GenericAlloc(tp,0); if(!self) return NULL; O keep=a[-1]; a[-1]=self; Py_INCREF(init);
                O r=((PyFunctionObject*)init)->vectorcall(init,a-1,PyVectorcall_NARGS(nf)+1,kw); Py_DECREF(init); a[-1]=keep;
                if(r!=Py_None){ if(r){ PyErr_Format(PyExc_TypeError,"__init__() should return None, not '%.200s'",Py_TYPE(r)->tp_name); Py_DECREF(r); } Py_DECREF(self); return NULL; }
                return self; } } }
    return PyObject_Vectorcall(f,a,nf,kw); }
static Ro c_call(PyThreadState*ts,O*a,i64 n,O kw){ i64 k=kw?PyTuple_GET_SIZE(kw):0; O f=a[0],r=call_(ts,f,a+1,(size_t)(n-1-k)|PY_VECTORCALL_ARGUMENTS_OFFSET,kw); return ROBJ(AFTER(ts,r,!PyFunction_Check(f))); }
static Ro c_mcall(PyThreadState*ts,O*a,i64 n,O kw){                 /* a[0] from c_method, a[1] the object */
    i64 k=kw?PyTuple_GET_SIZE(kw):0; O f=a[0];
    O r; if(TAGGED(f)){ f=UNTAG(f); r=call_(ts,f,a+1,(size_t)(n-1-k)|PY_VECTORCALL_ARGUMENTS_OFFSET,kw); }
    else { a[1]=f; r=call_(ts,f,a+2,(size_t)(n-2-k)|PY_VECTORCALL_ARGUMENTS_OFFSET,kw); }
    return ROBJ(AFTER(ts,r,!PyFunction_Check(f))); }
static Ro c_super(O f,O cls,O self,O name,i64 method,i64 two){ O v;
    if(f==(O)&PySuper_Type&&PyType_Check(cls)){ int un=0; v=_PySuper_Lookup((PyTypeObject*)cls,self,name,method&&Py_TYPE(self)->tp_getattro==PyObject_GenericGetAttr?&un:NULL); if(!v) return BAD(Ro); return (Ro){0,un?(O)((uintptr_t)v|1):v}; }
    O a[3]={NULL,cls,self},s=PyObject_Vectorcall(f,a+1,(two?2:0)|PY_VECTORCALL_ARGUMENTS_OFFSET,NULL); if(!s) return BAD(Ro); v=PyObject_GetAttr(s,name); Py_DECREF(s); return (Ro){!v,v}; }
static Ro c_call_ex(PyThreadState*ts,O f,O args,O kw){ O t=NULL,r=NULL;
    if(kw&&!PyDict_CheckExact(kw)){ O d=PyDict_New(); if(!d) return BAD(Ro); if(_PyDict_MergeEx(d,kw,2)<0){ _PyEval_FormatKwargsError(ts,f,kw); Py_DECREF(d); return BAD(Ro); } kw=d; } else Py_XINCREF(kw);
    if(PyTuple_CheckExact(args)) t=Py_NewRef(args); else { if(!Py_TYPE(args)->tp_iter&&!PySequence_Check(args)) PyErr_Format(PyExc_TypeError,"Value after * must be an iterable, not %.200s",Py_TYPE(args)->tp_name); else t=PySequence_Tuple(args); }
    if(t){ r=PyObject_Call(f,t,kw); r=AFTER(ts,r,1); } Py_XDECREF(t); Py_XDECREF(kw); return (Ro){!r,r}; }
static i64 c_kw_merge(PyThreadState*ts,O d,O v,O f){ if(_PyDict_MergeEx(d,v,2)<0){ _PyEval_FormatKwargsError(ts,f,v); return 1; } return 0; }

/* ---- containers */
static Ro c_tuple(O*a,i64 n){ return ROBJ(_PyTuple_FromArray(a,n)); }
static Ro c_list(O*a,i64 n){ O l=PyList_New(n); if(l) for(i64 i=0;i<n;i++) PyList_SET_ITEM(l,i,Py_NewRef(a[i])); return (Ro){!l,l}; }
static Ro c_set(O*a,i64 n){ O s=PySet_New(NULL); if(s) for(i64 i=0;i<n;i++) if(PySet_Add(s,a[i])){ Py_CLEAR(s); break; } return (Ro){!s,s}; }
static Ro c_dict(O*a,i64 n){ O d=PyDict_New(); if(d) for(i64 i=0;i<n;i+=2) if(PyDict_SetItem(d,a[i],a[i+1])){ Py_CLEAR(d); break; } return (Ro){!d,d}; }
static Ro c_join(O*a,i64 n){ O e=PyUnicode_FromStringAndSize(NULL,0),r=_PyUnicode_JoinArray(e,a,n); Py_DECREF(e); return (Ro){!r,r}; }
static i64 c_list_append(O l,O v){ return PyList_Append(l,v)<0; }
static i64 c_set_add(O s,O v){ if(!PySet_CheckExact(s)){ PyErr_Format(PyExc_TypeError,"'%T' object is not a set",s); return 1; } return PySet_Add(s,v)<0; }        /* (a program can give __conditional_annotations__ another value) */
static i64 c_dict_set(O d,O k,O v){ return PyDict_SetItem(d,k,v)<0; }
static i64 c_list_extend(O l,O v){ O r=_PyList_Extend((PyListObject*)l,v); if(r){ Py_DECREF(r); return 0; }
    if(PyErr_ExceptionMatches(PyExc_TypeError)&&!Py_TYPE(v)->tp_iter&&!PySequence_Check(v)){ PyErr_Clear(); PyErr_Format(PyExc_TypeError,"Value after * must be an iterable, not %.200s",Py_TYPE(v)->tp_name); } return 1; }
static i64 c_set_update(O s,O v){ return _PySet_Update(s,v)<0; }
static i64 c_dict_update(O d,O v){ if(PyDict_Update(d,v)<0){ if(PyErr_ExceptionMatches(PyExc_AttributeError)){ PyErr_Clear(); PyErr_Format(PyExc_TypeError,"'%.200s' object is not a mapping",Py_TYPE(v)->tp_name); } return 1; } return 0; }
static Ro c_list_to_tuple(O l){ return ROBJ(PyList_AsTuple(l)); }
static Ro c_convert(O v,i64 how){ return ROBJ(how==1?PyObject_Str(v):how==2?PyObject_Repr(v):PyObject_ASCII(v)); }
static Ro c_format(O v,O spec){ if(!spec&&PyUnicode_CheckExact(v)) return (Ro){0,Py_NewRef(v)}; return ROBJ(PyObject_Format(v,spec)); }

/* ---- iteration */
static Ro c_iter(O o){ return ROBJ(PyObject_GetIter(o)); }
static Ro c_next(O it){
    if(Py_IS_TYPE(it,&PyListIter_Type)){ _PyListIterObject*l=(_PyListIterObject*)it; if(l->it_seq&&(size_t)l->it_index<(size_t)PyList_GET_SIZE(l->it_seq)) return (Ro){0,Py_NewRef(PyList_GET_ITEM(l->it_seq,l->it_index++))}; }
    if(Py_IS_TYPE(it,&PyTupleIter_Type)){ _PyTupleIterObject*l=(_PyTupleIterObject*)it; if(l->it_seq&&(size_t)l->it_index<(size_t)PyTuple_GET_SIZE(l->it_seq)) return (Ro){0,Py_NewRef(PyTuple_GET_ITEM(l->it_seq,l->it_index++))}; }
    if(Py_IS_TYPE(it,&PyRangeIter_Type)){ _PyRangeIterObject*r=(_PyRangeIterObject*)it; if(r->len<=0) return (Ro){0,NULL}; long k=r->start; O x=new_int(k); if(!x) return BAD(Ro); r->start=k+r->step; r->len--; return (Ro){0,x}; }
    O v=Py_TYPE(it)->tp_iternext(it); if(LIKELY(v!=NULL)) return (Ro){0,v};
    if(PyErr_Occurred()){ if(!PyErr_ExceptionMatches(PyExc_StopIteration)) return BAD(Ro); PyErr_Clear(); } return (Ro){0,NULL}; }
/* a, b = o : the items end up in out[0..n-1] */
static i64 c_unpack(O*out,i64 n,O o){ O s;
    if(PyTuple_CheckExact(o)||PyList_CheckExact(o)){ s=o; Py_ssize_t m=PySequence_Fast_GET_SIZE(s); if(m==n){ for(i64 i=0;i<n;i++) out[i]=Py_NewRef(PySequence_Fast_GET_ITEM(s,i)); return 0; }
        if(m<n) PyErr_Format(PyExc_ValueError,"not enough values to unpack (expected %zd, got %zd)",n,m); else PyErr_Format(PyExc_ValueError,"too many values to unpack (expected %zd, got %zd)",n,m); return 1; }
    O it=PyObject_GetIter(o); i64 i=0;
    if(!it){ if(PyErr_ExceptionMatches(PyExc_TypeError)&&!Py_TYPE(o)->tp_iter&&!PySequence_Check(o)) PyErr_Format(PyExc_TypeError,"cannot unpack non-iterable %.200s object",Py_TYPE(o)->tp_name); return 1; }
    for(;i<n;i++) if(!(out[i]=PyIter_Next(it))){ if(!PyErr_Occurred()) PyErr_Format(PyExc_ValueError,"not enough values to unpack (expected %zd, got %zd)",n,i); goto bad; }
    s=PyIter_Next(it); if(!s&&!PyErr_Occurred()){ Py_DECREF(it); return 0; }
    if(s){ Py_DECREF(s); if(PyDict_CheckExact(o)&&PyDict_GET_SIZE(o)>n) PyErr_Format(PyExc_ValueError,"too many values to unpack (expected %zd, got %zd)",n,PyDict_GET_SIZE(o)); else PyErr_Format(PyExc_ValueError,"too many values to unpack (expected %zd)",n); }
bad: while(i--) Py_DECREF(out[i]); Py_DECREF(it); return 1; }
static i64 c_unpack_ex(O*out,i64 before,i64 after,O o){ return RT->unpack_ex(o,(int)before,(int)after,out)<0; }

/* ---- match */
static i64 c_has_flag(O o,i64 seq){ return (Py_TYPE(o)->tp_flags&(seq?Py_TPFLAGS_SEQUENCE:Py_TPFLAGS_MAPPING))!=0; }
static Ro c_match_class(PyThreadState*ts,O o,O t,i64 n,O names){ O r=_PyEval_MatchClass(ts,o,t,n,names); if(!r){ if(PyErr_Occurred()) return BAD(Ro); r=Py_NewRef(Py_None); } return (Ro){0,r}; }
static Ro c_match_keys(PyThreadState*ts,O o,O keys){ return ROBJ(_PyEval_MatchKeys(ts,o,keys)); }

/* ---- the frame: the same structure the interpreter uses, so tracebacks, sys._getframe(), warnings ... see an ordinary function */
typedef _PyInterpreterFrame Fr;
_Static_assert(offsetof(Fr,instr_ptr)==56&&offsetof(Fr,localsplus)==80&&offsetof(PyThreadState,eval_breaker)==24,"frame layout");
typedef struct { PyThreadState*ts; Fr*f; } Rfr;     /* f NULL: nothing left to do, ts is what the call returns */
static int too_deep(PyThreadState*ts){
    if(ts->recursion_headroom){ if(ts->py_recursion_remaining<-50) Py_FatalError("Cannot recover from Python stack overflow."); return 0; }
    if(ts->py_recursion_remaining>0) return 0;
    ts->recursion_headroom++; PyErr_SetString(PyExc_RecursionError,"maximum recursion depth exceeded"); ts->recursion_headroom--; return 1; }
/* Does the interpreter itself make this call?  Then the function and its arguments are on top of its stack, and stay there until we return. */
static int on_stack(PyThreadState*ts,O func,O*args,Py_ssize_t n,O kwn){
    Fr*c=ts->current_frame; if(!c||c->owner>FRAME_OWNED_BY_GENERATOR||!c->stackpointer) return 0;
    if(kwn) n+=PyTuple_GET_SIZE(kwn);
    _PyStackRef*base=c->localsplus+_PyFrame_GetCode(c)->co_nlocalsplus,*sp=c->stackpointer-(kwn!=NULL)-n;
    if(sp-base<1) return 0;
    if((sp[-1].bits&~(uintptr_t)1)!=(uintptr_t)func&&!(sp[-1].bits==1&&sp-base>1&&(sp[-2].bits&~(uintptr_t)1)==(uintptr_t)func)) return 0;
    for(Py_ssize_t i=0;i<n;i++) if((sp[i].bits&~(uintptr_t)1)!=(uintptr_t)args[i]) return 0;
    return 1; }
static Rfr c_push(O func,O*args,i64 nf,O kwn){
    /* Compiled callers lend their arguments, as the interpreter does between Python functions: the reference counts a program sees are the same. */
    PyThreadState*ts; uintptr_t lent=0; if(LIKELY(next_call.func==func)){ ts=next_call.ts; lent=1; } else { ts=TS; lent=on_stack(ts,func,args,PyVectorcall_NARGS(nf),kwn); } next_call.func=NULL; PyFunctionObject*fn=(PyFunctionObject*)func; PyCodeObject*co=(PyCodeObject*)fn->func_code; Py_ssize_t n=PyVectorcall_NARGS(nf); Fr*f;
    if(UNLIKELY(tools(ts)||co->_co_monitoring)) return (Rfr){(void*)interpret(func,args,(size_t)nf,kwn),NULL};   /* a debugger or profiler watches: the interpreter reports to it; or somebody has put a function in place of the interpreter (PEP 523: torch.compile, perf) */
#if FASTPY_PATCHES>=5
    if(UNLIKELY(_Py_CStackLow(ts))) return (Rfr){(void*)interpret(func,args,(size_t)nf,kwn),NULL};       /* the interpreter goes on without taking C stack */
#endif
    if(UNLIKELY(ts->py_recursion_remaining--<=0)&&too_deep(ts)) goto no;
#if FASTPY_PATCHES<5
    if(UNLIKELY(_Py_EnterRecursiveCallTstate(ts,""))) goto no;
#endif
    Py_ssize_t pos=co->co_argcount,nd=pos-n;
    if(LIKELY(!kwn&&!(co->co_flags&(CO_VARARGS|CO_VARKEYWORDS))&&!co->co_kwonlyargcount&&nd>=0&&(!nd||(fn->func_defaults&&PyTuple_GET_SIZE(fn->func_defaults)>=nd))&&_PyThreadState_HasStackSpace(ts,co->co_framesize))){
        f=(Fr*)ts->datastack_top; ts->datastack_top+=co->co_framesize;
        f->f_funcobj=(_PyStackRef){(uintptr_t)Py_NewRef(func)}; f->f_executable=(_PyStackRef){(uintptr_t)Py_NewRef(co)};
        f->f_builtins=fn->func_builtins; f->f_globals=fn->func_globals; f->f_locals=NULL; f->stackpointer=f->localsplus+co->co_nlocalsplus; f->frame_obj=NULL; f->instr_ptr=_PyCode_CODE(co); f->return_offset=0; f->owner=FRAME_OWNED_BY_THREAD; f->visited=0;
        Py_ssize_t i=0; if(LIKELY(lent)) for(;i<n;i++) f->localsplus[i].bits=(uintptr_t)args[i]|1; else for(;i<n;i++) f->localsplus[i].bits=(uintptr_t)Py_NewRef(args[i]);
        if(nd){ Py_ssize_t k=PyTuple_GET_SIZE(fn->func_defaults)-nd; for(;i<pos;i++) f->localsplus[i].bits=(uintptr_t)Py_NewRef(PyTuple_GET_ITEM(fn->func_defaults,k+i-n)); }
        for(;i<co->co_nlocalsplus;i++) f->localsplus[i]=PyStackRef_NULL;
    } else {
        Py_ssize_t tot=n+(kwn?PyTuple_GET_SIZE(kwn):0); _PyStackRef small[8],*a=small;
        if(tot>8&&!(a=PyMem_Malloc(tot*sizeof*a))){ PyErr_NoMemory(); goto no; }
        for(Py_ssize_t i=0;i<tot;i++) a[i]=lent?(_PyStackRef){(uintptr_t)args[i]|1}:PyStackRef_FromPyObjectNew(args[i]);
        f=_PyEvalFramePushAndInit(ts,PyStackRef_FromPyObjectNew(func),NULL,a,n,kwn,NULL);
        if(a!=small) PyMem_Free(a);
        if(!f) goto no; }
    f->previous=ts->current_frame; ts->current_frame=f; return (Rfr){ts,f};
no: ts->py_recursion_remaining++; return (Rfr){NULL,NULL}; }
/* as _PyThreadState_PopFrame, which is a call into the interpreter */
static inline void pop_frame(PyThreadState*ts,Fr*f){ if(UNLIKELY((O*)f==&ts->datastack_chunk->data[0])) _PyThreadState_PopFrame(ts,f); else ts->datastack_top=(O*)f; }
static void c_leave(PyThreadState*ts,Fr*f){ PyCodeObject*co=(PyCodeObject*)PyStackRef_AsPyObjectBorrow(f->f_executable);
    PyFrameObject*o=f->frame_obj; ts->current_frame=f->previous; ts->py_recursion_remaining++;
    if(UNLIKELY(o!=NULL)){ f->frame_obj=NULL;
        if(Py_REFCNT(o)>1){                         /* someone keeps the frame object: it takes over the variables */
            Fr*g=(Fr*)o->_f_frame_data; _PyFrame_Copy(f,g); o->f_frame=g; g->owner=FRAME_OWNED_BY_FRAME_OBJECT;
            O exc=PyErr_GetRaisedException(); if(_PyFrame_GetFirstComplete(f->previous)) o->f_back=PyThreadState_GetFrame(ts); if(exc) PyErr_SetRaisedException(exc); else PyErr_Clear();
            if(!PyObject_GC_IsTracked((O)o)) PyObject_GC_Track(o);
            Py_DECREF(o); _PyThreadState_PopFrame(ts,f); return; }
        Py_DECREF(o); }
    f->stackpointer=f->localsplus; for(int i=co->co_nlocalsplus;i--;){ uintptr_t v=f->localsplus[i].bits; if(!(v&1)&&v) Py_DECREF((O)v); }      /* (the last one first, as in _PyFrame_ClearLocals) */
    int own=!(f->f_executable.bits&1); O fn=PyStackRef_AsPyObjectSteal(f->f_funcobj); pop_frame(ts,f); Py_DECREF(fn); if(own) Py_DECREF(co); }
/* ---- frames for machine code with native types (frames.py): the variables are elsewhere, all else is as above */
static i64 n_code_at(O fn){ return (i64)(uintptr_t)_PyCode_CODE((PyCodeObject*)((PyFunctionObject*)fn)->func_code); }
_Static_assert(offsetof(Fr,instr_ptr)==56&&sizeof(_Py_CODEUNIT)==2,"FRAME_AT in be_llvm.py");
static Fr gone;                  /* what a function has after its frame is gone, when Python does the rest: places are noted here, where nobody looks */
enum { OWN=0x7ffe };             /* f->return_offset of a frame that is not on the stack for frames, because that is full: the interpreter does not export what adds to it */
/* the frame, if there is none yet (old: 0).  This never fails: a function that calls itself has looked at the depth before, and all the others that run now do so themselves.
   The references to the function and its code are not counted: what the compiler has pinned stays. */
static i64 n_enter(O func,i64 old){ if(old) return old; PyThreadState*ts=TS; PyFunctionObject*fn=(PyFunctionObject*)func; PyCodeObject*co=(PyCodeObject*)fn->func_code; Fr*f; int own=0;
    if(LIKELY(_PyThreadState_HasStackSpace(ts,co->co_framesize))){ f=(Fr*)ts->datastack_top; ts->datastack_top+=co->co_framesize; }
    else if(own=OWN,!(f=PyMem_Malloc((size_t)co->co_framesize*sizeof(O)))) return (i64)(uintptr_t)&gone;
    ts->py_recursion_remaining--;
    f->f_funcobj=(_PyStackRef){(uintptr_t)func|Py_TAG_REFCNT}; f->f_executable=(_PyStackRef){(uintptr_t)co|Py_TAG_REFCNT};
    f->f_builtins=fn->func_builtins; f->f_globals=fn->func_globals; f->f_locals=NULL; f->stackpointer=f->localsplus+co->co_nlocalsplus; f->frame_obj=NULL; f->instr_ptr=_PyCode_CODE(co)+co->_co_firsttraceable; f->return_offset=own; f->owner=FRAME_OWNED_BY_THREAD; f->visited=0;
    for(int i=0;i<co->co_nlocalsplus;i++) f->localsplus[i]=PyStackRef_NULL;
    f->previous=ts->current_frame; ts->current_frame=f; return (i64)(uintptr_t)f; }
static i64 n_leave(i64 at){ Fr*f=(Fr*)(uintptr_t)at; if(!f||f==&gone) return at; PyThreadState*ts=TS;
    if(LIKELY(!f->frame_obj&&f->return_offset!=OWN)){ ts->current_frame=f->previous; ts->py_recursion_remaining++; pop_frame(ts,f); return (i64)(uintptr_t)&gone; }      /* (nobody has looked at it, and it holds nothing) */
    if(f->return_offset!=OWN){ c_leave(ts,f); return (i64)(uintptr_t)&gone; }
    O*top=ts->datastack_top; c_leave(ts,f); ts->datastack_top=top; PyMem_Free(f); return (i64)(uintptr_t)&gone; }
/* as c_traceback, but with the frame itself, which stands at the instruction that failed, or at least at one of its line */
static void n_traceback_at(const char*name,const char*file,i64 line,i64 at){ if(!at||at==(i64)(uintptr_t)&gone){ c_traceback(name,file,line); return; }
    if(line<-1){ if(!fp_bare) return; line=-2-line; } fp_bare=0; if(line<0) return;
    Fr*f=(Fr*)(uintptr_t)at; PyCodeObject*co=(PyCodeObject*)PyStackRef_AsPyObjectBorrow(f->f_executable); int k=(int)(f->instr_ptr-_PyCode_CODE(co));
    if(PyCode_Addr2Line(co,k*2)!=line) for(int j=co->_co_firsttraceable;j<Py_SIZE(co);j++) if(PyCode_Addr2Line(co,j*2)==line){ f->instr_ptr=_PyCode_CODE(co)+j; break; }
    O e=PyErr_GetRaisedException(); PyFrameObject*o=PyThreadState_GetFrame(TS); if(!o) PyErr_Clear(); PyErr_SetRaisedException(e); if(o){ PyTraceBack_Here(o); Py_DECREF(o); } }
static i64 c_pending(PyThreadState*ts){ if(_Py_HandlePending(ts)<0) return 1; if(ts->eval_breaker!=quiet&&!ts->tracing&&watched(ts)){ ts->current_frame->return_offset=JUST; return 1; } return 0; }
/* before an exception goes on: that is told too */
static i64 c_look(PyThreadState*ts){ if(UNLIKELY(ts->eval_breaker!=quiet)&&!ts->tracing&&watched(ts)){ ts->current_frame->return_offset=JUST; return 1; } return 0; }
static i64 c_handed(Fr*f){ return f->return_offset!=0; }
/* The interpreter does the rest of the function.  a: the value stack; what: 3 bits for each entry: ours to give away | from c_method | the place of an exception;
 * 6: an operand of the call, to be released; these come last. */
static void c_drop(O v);
static O c_resume(PyThreadState*ts,Fr*f,O*a,i64 n,i64 what,i64 more,i64 at){
    int how=f->return_offset,nl=_PyFrame_GetCode(f)->co_nlocalsplus; _PyStackRef*s=f->localsplus+nl; uintptr_t r=s->bits; int bound=0; i64 rest=n; f->return_offset=0;
#define HOLD(v) ((uintptr_t)(v)|(_Py_IsImmortal((O)(v))?1:0))
    for(int i=0;i<nl;i++){ uintptr_t v=f->localsplus[i].bits; if(!(v&1)) f->localsplus[i].bits=v?HOLD(v):1; }
    for(i64 i=0;i<n;i++,what>>=3,s++){ if(i==20) what=more; O v=a[i]; int own=what&1; if((what&7)==6){ rest=i; break; }
        if(what&2){ bound=!TAGGED(v); v=UNTAG(v); if(!own) Py_INCREF(v); s->bits=HOLD(v); continue; }
        if(bound){ bound=0; if(own) Py_XDECREF(v); *s=PyStackRef_NULL; continue; }                         /* the callable has the object */
        if(!v) *s=PyStackRef_NULL;
        else if(what&4){ *s=PyStackRef_TagInt(PyLong_AsLong(v)); if(own) Py_DECREF(v); }
        else { if(!own) Py_INCREF(v); s->bits=HOLD(v); } }
    if(how==HAS) (s++)->bits=HOLD(r);
    if(how!=RAISED) f->instr_ptr=_PyFrame_GetBytecode(f)+at;
    f->stackpointer=s; for(;rest<n;rest++) c_drop(a[rest]);
    ts->current_frame=f->previous; ts->py_recursion_remaining++;
    return _PyEval_EvalFrame(ts,f,how==RAISED?2:0); }
/* one traceback entry for this function.  -> 1: somebody watches since an attribute, an operator... of this function: the interpreter does this and the rest */
static i64 c_error(PyThreadState*ts){
#ifdef FASTPY_PATCHES
    if(UNLIKELY(ts->eval_breaker!=quiet)&&!ts->tracing&&watched(ts)){ ts->current_frame->return_offset=RAISED; return 1; }
#endif
    O e=PyErr_GetRaisedException(); PyFrameObject*o=PyThreadState_GetFrame(ts); if(!o) PyErr_Clear(); PyErr_SetRaisedException(e); if(o){ PyTraceBack_Here(o); Py_DECREF(o); } return 0; }

/* ---- exceptions */
static O c_catch(void){ return PyErr_GetRaisedException(); }
static O c_handle(PyThreadState*ts,O e){ _PyErr_StackItem*x=ts->exc_info; O old=x->exc_value; x->exc_value=Py_NewRef(e); return old?old:Py_NewRef(Py_None); }   /* e becomes sys.exception() */
static void c_unhandle(PyThreadState*ts,O old){ _PyErr_StackItem*x=ts->exc_info; O v=x->exc_value; x->exc_value=old==Py_None?NULL:Py_NewRef(old); Py_XDECREF(v); }
static void c_reraise(O e){ PyErr_SetRaisedException(Py_NewRef(e)); }
static void c_setlasti(Fr*f,O i){ f->instr_ptr=_PyFrame_GetBytecode(f)+PyLong_AsLong(i); }
static O c_lasti(Fr*f){ return PyLong_FromLong(_PyInterpreterFrame_LASTI(f)); }
static Ri c_match(PyThreadState*ts,O e,O t){ if(_PyEval_CheckExceptTypeValid(ts,t)<0) return BAD(Ri); return (Ri){0,PyErr_GivenExceptionMatches(e,t)}; }
/* -> 1 when an exception goes on as it was, without a new traceback entry */
static i64 c_raise_exc(O e,O cause){               /* raise e [from cause]; e NULL: the one being handled */
    O v=NULL,k=NULL;
    if(!e){ v=PyErr_GetHandledException(); if(!v){ PyErr_SetString(PyExc_RuntimeError,"No active exception to reraise"); return 0; } PyErr_SetRaisedException(v); return 1; }
    if(PyExceptionClass_Check(e)){ v=PyObject_CallNoArgs(e); if(!v) return 0; if(!PyExceptionInstance_Check(v)){ PyErr_Format(PyExc_TypeError,"calling %R should have returned an instance of BaseException, not %R",e,Py_TYPE(v)); Py_DECREF(v); return 0; } }
    else if(PyExceptionInstance_Check(e)) v=Py_NewRef(e);
    else { PyErr_SetString(PyExc_TypeError,"exceptions must derive from BaseException"); return 0; }
    if(cause){
        if(PyExceptionClass_Check(cause)){ k=PyObject_CallNoArgs(cause); if(!k){ Py_DECREF(v); return 0; } if(!PyExceptionInstance_Check(k)){ PyErr_Format(PyExc_TypeError,"calling %R should have returned an instance of BaseException, not %R",cause,Py_TYPE(k)); Py_DECREF(v); Py_DECREF(k); return 0; } }
        else if(PyExceptionInstance_Check(cause)) k=Py_NewRef(cause);
        else if(cause!=Py_None){ PyErr_SetString(PyExc_TypeError,"exception causes must derive from BaseException"); Py_DECREF(v); return 0; }
        PyException_SetCause(v,k); }
    PyErr_SetObject((O)Py_TYPE(v),v); Py_DECREF(v); return 0; }
static void c_unbound(O name){ unbound(name,0); }

/* ---- with */
static Ro c_special(O m,O name,i64 exit){ O f=_PyObject_LookupSpecial(m,name);
    if(f) return (Ro){0,f}; if(PyErr_Occurred()) return BAD(Ro);
    O a=_PyType_Lookup(Py_TYPE(m),&_Py_ID(__aenter__)),b=_PyType_Lookup(Py_TYPE(m),&_Py_ID(__aexit__));
    PyErr_Format(PyExc_TypeError,"'%T' object does not support the context manager protocol (missed %U method)%s",m,name,a&&b?" but it supports the asynchronous context manager protocol. Did you mean to use 'async with'?":"");
    return BAD(Ro); }
static Ro c_exit_error(PyThreadState*ts,O x,O e){ O tb=PyException_GetTraceback(e),a[4]={NULL,(O)Py_TYPE(e),e,tb?tb:Py_None}; O r=PyObject_Vectorcall(x,a+1,3|PY_VECTORCALL_ARGUMENTS_OFFSET,NULL); Py_XDECREF(tb); r=AFTER(ts,r,0); return (Ro){!r,r}; }

/* ---- what needs the frame */
static Ro c_import(PyThreadState*ts,Fr*f,O name,O from,O level){ return ROBJ(_PyEval_ImportName(ts,f,name,from,level)); }
static Ro c_import_from(PyThreadState*ts,O m,O name){ return ROBJ(_PyEval_ImportFrom(ts,m,name)); }
static Ro c_function(Fr*f,O code){ PyFunctionObject*fn=(PyFunctionObject*)PyFunction_New(code,f->f_globals); if(!fn) return BAD(Ro); if(fn->vectorcall==interpret) _PyFunction_SetVersion(fn,((PyCodeObject*)code)->co_version); return (Ro){0,(O)fn}; }
static void c_func_attr(O v,O func,i64 which){ PyFunctionObject*f=(PyFunctionObject*)func; O*p=which==1?&f->func_defaults:which==2?&f->func_kwdefaults:which==4?&f->func_annotations:which==8?&f->func_closure:&f->func_annotate; *p=Py_NewRef(v);
#if PY_VERSION_HEX>=0x030E0500
    if(which==16&&PyFunction_Check(v)){ O q=PyUnicode_FromFormat("%U.__annotate__",f->func_qualname); if(q){ Py_SETREF(((PyFunctionObject*)v)->func_qualname,q); } else PyErr_Clear(); }
#endif
}
static Ro c_build_class(Fr*f){ O r; if(PyMapping_GetOptionalItem(f->f_builtins,&_Py_ID(__build_class__),&r)<0) return BAD(Ro); if(!r) PyErr_SetString(PyExc_NameError,"__build_class__ not found"); return (Ro){!r,r}; }
static void c_copy_free(Fr*f){ O cl=_PyFrame_GetFunction(f)->func_closure; Py_ssize_t n=PyTuple_GET_SIZE(cl); int at=_PyFrame_GetCode(f)->co_nlocalsplus-(int)n; for(Py_ssize_t i=0;i<n;i++) f->localsplus[at+i].bits=(uintptr_t)Py_NewRef(PyTuple_GET_ITEM(cl,i)); }
static i64 c_set_global(Fr*f,O name,O v){ return PyDict_SetItem(f->f_globals,name,v)<0; }
static i64 c_del_global(Fr*f,O name){ int r=PyDict_Pop(f->f_globals,name,NULL); if(!r) PyErr_Format(PyExc_NameError,"name '%U' is not defined",name); return r!=1; }
static Ro name_error(O name){ PyErr_Format(PyExc_NameError,"name '%U' is not defined",name); O e=PyErr_GetRaisedException(); if(PyObject_SetAttr(e,&_Py_ID(name),name)) PyErr_Clear(); PyErr_SetRaisedException(e); return BAD(Ro); }
static Ro c_dict_or_global(Fr*f,O d,O name){ O v; if(PyMapping_GetOptionalItem(d,name,&v)<0) return BAD(Ro); if(v) return (Ro){0,v};
    if(PyDict_GetItemRef(f->f_globals,name,&v)<0) return BAD(Ro); if(v) return (Ro){0,v}; if(PyMapping_GetOptionalItem(f->f_builtins,name,&v)<0) return BAD(Ro); if(v) return (Ro){0,v}; return name_error(name); }
static Ro c_dict_or_cell(O d,O cell,O name){ O v; if(PyMapping_GetOptionalItem(d,name,&v)<0) return BAD(Ro); if(v) return (Ro){0,v}; return c_cell_load(cell,name,1); }

/* ---- Global variables.  Each module has a table of the names its code reads; a cell holds the current value
 * (borrowed from the dictionary) or NULL.  Dictionary watchers keep the cells right. */
typedef struct GMod { O globals,index; O*cells; i64 n; struct GMod*next; } GMod;
static GMod*mods; static O main_builtins,mod_of; static int gw=-1,builtins_watched;   /* mod_of: dictionary address -> GMod address */
static GMod*find_mod(O d){ O k=PyLong_FromVoidPtr(d); if(!k){ PyErr_Clear(); return NULL; } O v=PyDict_GetItemWithError(mod_of,k); Py_DECREF(k); return v?PyLong_AsVoidPtr(v):NULL; }
static O*find_cell(GMod*m,O key){ O i=PyDict_GetItemWithError(m->index,key); return i?m->cells+PyLong_AsLong(i):NULL; }
static int on_dict(PyDict_WatchEvent ev,O d,O key,O nv){ O exc=PyErr_GetRaisedException(); O*c; int one=ev==PyDict_EVENT_ADDED||ev==PyDict_EVENT_MODIFIED||ev==PyDict_EVENT_DELETED;
    if(d==main_builtins){ for(GMod*m=mods;m;m=m->next){ if(!one) memset(m->cells,0,m->n*sizeof(O)); else if((c=find_cell(m,key))) *c=NULL; } }
    else { GMod*m=find_mod(d); if(m){ if(one){ if((c=find_cell(m,key))) *c=ev==PyDict_EVENT_DELETED?NULL:nv; }
        else { memset(m->cells,0,m->n*sizeof(O)); if(ev==PyDict_EVENT_DEALLOCATED){ m->globals=NULL; O k=PyLong_FromVoidPtr(d); if(k){ PyDict_Pop(mod_of,k,NULL); Py_DECREF(k); } } } } }
    PyErr_Clear(); if(exc) PyErr_SetRaisedException(exc); return 0; }
/* module(globals, {name: number of its cell}, address of cells) */
static PyObject*module_(PyObject*_,PyObject*a){ O g,names; unsigned long long p; if(!PyArg_ParseTuple(a,"O!O!K",&PyDict_Type,&g,&PyDict_Type,&names,&p)) return NULL;
    if(gw<0){ mod_of=PyDict_New(); gw=PyDict_AddWatcher(on_dict); if(gw<0||!mod_of) return NULL; }
    if(find_mod(g)){ PyErr_SetString(PyExc_ValueError,"module already compiled"); return NULL; }
    GMod*m=PyMem_Calloc(1,sizeof*m); if(!m) return PyErr_NoMemory(); m->globals=g; m->index=Py_NewRef(names); m->cells=(O*)(uintptr_t)p; m->n=PyDict_GET_SIZE(names); m->next=mods; mods=m;
    O k=PyLong_FromVoidPtr(g),v=PyLong_FromVoidPtr(m); if(!k||!v||PyDict_SetItem(mod_of,k,v)||PyDict_Watch(gw,g)) return NULL; Py_DECREF(k); Py_DECREF(v); Py_RETURN_NONE; }
static Ro c_global(O*cell,Fr*f,O name){ O v; int r=PyDict_GetItemRef(f->f_globals,name,&v); if(r<0) return BAD(Ro);
    if(r){ *cell=v; return (Ro){0,v}; }
    if(PyMapping_GetOptionalItem(f->f_builtins,name,&v)<0) return BAD(Ro); if(!v) return name_error(name);
    if(f->f_builtins==main_builtins){ if(!builtins_watched){ builtins_watched=1; PyDict_Watch(gw,main_builtins); } *cell=v; } return (Ro){0,v}; }

/* an object goes away at this place of the function: its destructor may ask where that was */
static void c_gone(O v,Fr*f,i64 at){ if(at>=0) f->instr_ptr=_PyFrame_GetBytecode(f)+at/2; free_object(v); }
static void c_drop(O v){ if(v) Py_DECREF(UNTAG(v)); }         /* releases a method, or a value that may be missing */

static void c_incref0(O v){ if(v) Py_INCREF(UNTAG(v)); }

/* ---- attaching compiled code to functions as they are created */
typedef struct { vectorcallfunc entry; O globals; } Target;
static Py_ssize_t slot=-1; static i64 n_attached;
static Target*target(O code){ void*x=NULL; if(PyUnstable_Code_GetExtra(code,slot,&x)){ PyErr_Clear(); return NULL; } return x; }
static int watch(PyFunction_WatchEvent ev,PyFunctionObject*f,PyObject*nv){ Target*t;
    if(ev==PyFunction_EVENT_CREATE){ if((t=target(f->func_code))&&t->globals==f->func_globals){ PyFunction_SetVectorcall(f,t->entry); n_attached++; } }
    else if(ev==PyFunction_EVENT_MODIFY_CODE&&f->vectorcall!=interpret&&(t=target(f->func_code))&&f->vectorcall==t->entry) PyFunction_SetVectorcall(f,interpret);
    return 0; }
static void target_free(void*p){ PyMem_Free(p); }
/* attach(code, address of the entry, globals): functions made from this code in this module run compiled */
static PyObject*attach(PyObject*_,PyObject*a){ O code,g; unsigned long long p; if(!PyArg_ParseTuple(a,"O!KO!",&PyCode_Type,&code,&p,&PyDict_Type,&g)) return NULL;
    Target*t=PyMem_Malloc(sizeof*t); if(!t) return PyErr_NoMemory(); t->entry=(vectorcallfunc)(uintptr_t)p; t->globals=g; if(PyUnstable_Code_SetExtra(code,slot,t)) return NULL; Py_RETURN_NONE; }
/* adopt(function): the same for a function that already exists */
static PyObject*adopt(PyObject*_,PyObject*o){ if(!PyFunction_Check(o)) Py_RETURN_FALSE; PyFunctionObject*f=(PyFunctionObject*)o; Target*t=target(f->func_code); if(!t||t->globals!=f->func_globals||f->vectorcall!=interpret) Py_RETURN_FALSE; PyFunction_SetVectorcall(f,t->entry); n_attached++; Py_RETURN_TRUE; }
/* quietly(f, ...) = f(...), of which debuggers, profilers and monitoring are told nothing */
static PyObject*quietly(PyObject*_,PyObject*const*a,Py_ssize_t n){ PyThreadState*ts=PyThreadState_GET(); PyThreadState_EnterTracing(ts); O r=PyObject_Vectorcall(a[0],a+1,n-1,NULL); PyThreadState_LeaveTracing(ts); return r; }
static PyObject*is_compiled(PyObject*_,PyObject*f){ return PyBool_FromLong(PyFunction_Check(f)&&((PyFunctionObject*)f)->vectorcall!=interpret); }
static PyObject*attached(PyObject*_,PyObject*__){ return PyLong_FromLongLong(n_attached); }
/* poke(address, objects): fill a table of constants */
static PyObject*poke(PyObject*_,PyObject*a){ unsigned long long p; O l; if(!PyArg_ParseTuple(a,"KO!",&p,&PyList_Type,&l)) return NULL; O*t=(O*)(uintptr_t)p; for(Py_ssize_t i=0;i<PyList_GET_SIZE(l);i++) t[i]=Py_NewRef(PyList_GET_ITEM(l,i)); Py_RETURN_NONE; }
/* init2(class with a Python __init__): learn the slot functions */
static PyObject*init2(PyObject*_,PyObject*t){ py_init_slot=((PyTypeObject*)t)->tp_init; object_new_=PyBaseObject_Type.tp_new; Py_RETURN_NONE; }
/* ---- A loader for object files that refer to nothing outside themselves.
 * image(bytes) -> {name: address}; the code stays in memory for the life of the process. */
static PyObject*image(PyObject*_,PyObject*args){ Py_buffer b; if(!PyArg_ParseTuple(args,"y*",&b)) return NULL;
    const char*d=b.buf,*why="not an x86-64 object file"; const Elf64_Ehdr*h=(void*)d; char*base=MAP_FAILED; O out=NULL; size_t total=0,code=0; u64*at=NULL;
    if((size_t)b.len<sizeof*h||memcmp(h->e_ident,ELFMAG,4)||h->e_machine!=EM_X86_64||h->e_type!=ET_REL) goto bad;
    const Elf64_Shdr*sh=(void*)(d+h->e_shoff); int n=h->e_shnum; at=PyMem_Calloc(n,sizeof*at); if(!at){ why="out of memory"; goto bad; }
    for(int w=0;w<2;w++){                           /* what is only read or run first, then what is written, on its own pages */
        for(int i=0;i<n;i++) if((sh[i].sh_flags&SHF_ALLOC)&&!!(sh[i].sh_flags&SHF_WRITE)==w){ u64 a=sh[i].sh_addralign?sh[i].sh_addralign:1; total=(total+a-1)&~(a-1); at[i]=total; total+=sh[i].sh_size; }
        total=(total+4095)&~(size_t)4095; if(!w) code=total; }
    base=mmap(NULL,total?total:4096,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0); if(base==MAP_FAILED){ why="out of memory"; goto bad; }
    for(int i=0;i<n;i++) if((sh[i].sh_flags&SHF_ALLOC)&&sh[i].sh_type!=SHT_NOBITS) memcpy(base+at[i],d+sh[i].sh_offset,sh[i].sh_size);
    if(!(out=PyDict_New())) goto bad;
    for(int i=0;i<n;i++){
        if(sh[i].sh_type==SHT_RELA&&(sh[sh[i].sh_info].sh_flags&SHF_ALLOC)){ const Elf64_Rela*r=(void*)(d+sh[i].sh_offset); const Elf64_Sym*sy=(void*)(d+sh[sh[i].sh_link].sh_offset); char*to=base+at[sh[i].sh_info];
            for(size_t k=0;k<sh[i].sh_size/sizeof*r;k++){ const Elf64_Sym*q=sy+ELF64_R_SYM(r[k].r_info); if(q->st_shndx==SHN_UNDEF||q->st_shndx>=n){ why="undefined symbol"; goto bad; }
                char*p=to+r[k].r_offset; i64 v=(i64)(base+at[q->st_shndx]+q->st_value)+r[k].r_addend;
                switch(ELF64_R_TYPE(r[k].r_info)){ case R_X86_64_64: memcpy(p,&v,8); break; case R_X86_64_PC64: v-=(i64)p; memcpy(p,&v,8); break;
                    case R_X86_64_PC32: case R_X86_64_PLT32:{ v-=(i64)p; int x=(int)v; if(x!=v){ why="out of range"; goto bad; } memcpy(p,&x,4); break; }
                    default: why="unknown relocation"; goto bad; } } }
        else if(sh[i].sh_type==SHT_SYMTAB){ const Elf64_Sym*sy=(void*)(d+sh[i].sh_offset); const char*st=d+sh[sh[i].sh_link].sh_offset;
            for(size_t k=0;k<sh[i].sh_size/sizeof*sy;k++) if(sy[k].st_shndx&&sy[k].st_shndx<n&&ELF64_ST_BIND(sy[k].st_info)!=STB_LOCAL){ O v=PyLong_FromVoidPtr(base+at[sy[k].st_shndx]+sy[k].st_value); if(!v||PyDict_SetItemString(out,st+sy[k].st_name,v)){ Py_XDECREF(v); goto bad; } Py_DECREF(v); } } }
    if(code&&mprotect(base,code,PROT_READ|PROT_EXEC)){ why="mprotect failed"; goto bad; }
    PyMem_Free(at); PyBuffer_Release(&b); return out;
bad: if(!PyErr_Occurred()) PyErr_SetString(PyExc_ValueError,why);
    Py_XDECREF(out); if(base!=MAP_FAILED) munmap(base,total?total:4096); PyMem_Free(at); PyBuffer_Release(&b); return NULL; }
/* often(address, n, limit): the positions of the counters that have got that far */
static PyObject*often(PyObject*_,PyObject*a){ unsigned long long p; Py_ssize_t n; long long lim; if(!PyArg_ParseTuple(a,"KnL",&p,&n,&lim)) return NULL; O l=PyList_New(0); i64*t=(i64*)(uintptr_t)p;
    if(l) for(Py_ssize_t i=0;i<n;i++) if(t[i]>=lim){ O x=PyLong_FromSsize_t(i); if(!x||PyList_Append(l,x)){ Py_XDECREF(x); Py_DECREF(l); return NULL; } Py_DECREF(x); } return l; }
/* poke_addresses(address, integers): fill the table of runtime functions */
static PyObject*poke_addresses(PyObject*_,PyObject*a){ unsigned long long p; O l; if(!PyArg_ParseTuple(a,"KO!",&p,&PyList_Type,&l)) return NULL; void**t=(void**)(uintptr_t)p; for(Py_ssize_t i=0;i<PyList_GET_SIZE(l);i++) t[i]=PyLong_AsVoidPtr(PyList_GET_ITEM(l,i)); if(PyErr_Occurred()) return NULL; Py_RETURN_NONE; }
static int py_init(O sample){ interpret=((PyFunctionObject*)sample)->vectorcall; main_builtins=((PyFunctionObject*)sample)->func_builtins; 
    for(int i=0;i<256;i++) if(!(chars[i]=PyUnicode_FromOrdinal(i))) return -1;
    py_len=PyDict_GetItemString(main_builtins,"len"); if(!py_len||!PyCFunction_Check(py_len)) py_len=NULL; Py_XINCREF(py_len); py_isinstance=PyDict_GetItemString(main_builtins,"isinstance"); if(!py_isinstance||!PyCFunction_Check(py_isinstance)) py_isinstance=NULL; Py_XINCREF(py_isinstance); py_append=Py_XNewRef(_PyType_Lookup(&PyList_Type,PyUnicode_InternFromString("append")));
    O pr=PyObject_CallOneArg((O)&PyProperty_Type,sample); if(!pr||((PropHead*)pr)->get!=sample){ PyErr_SetString(PyExc_SystemError,"layout of property"); return -1; } Py_DECREF(pr);
    slot=PyUnstable_Eval_RequestCodeExtraIndex(target_free); return slot<0||PyFunction_AddWatcher(watch)<0?-1:0; }
