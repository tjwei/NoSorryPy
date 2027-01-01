/* Runtime functions the IR may call (ir.RT).  A function that can raise returns
 * its result with an error flag; hot operations are not here but in the IR. */
#define Py_BUILD_CORE_MODULE 1
#include "rt.h"
#include "internal/pycore_frame.h"
#include "internal/pycore_interpframe.h"
#include "internal/pycore_ceval.h"
#include "internal/pycore_object.h"
#include "internal/pycore_dict.h"
#include "internal/pycore_code.h"
#include "internal/pycore_pyerrors.h"
#include "internal/pycore_unicodeobject.h"
#include "internal/pycore_tuple.h"
#include "internal/pycore_long.h"
#include "frameobject.h"
#include <elf.h>
#include <malloc.h>
#include <sys/mman.h>
#include "internal/pycore_global_objects.h"
#include "internal/pycore_runtime.h"
#include "internal/pycore_list.h"
#include "internal/pycore_range.h"
#include "internal/pycore_setobject.h"
#include "internal/pycore_function.h"
#include "internal/pycore_typeobject.h"
typedef uint32_t u32; static RTApi *RT;
typedef struct { i64 e; i64 v; } Ri; typedef struct { i64 e; uint8_t v; } Rb; typedef struct { i64 e; f64 v; } Rf; typedef struct { i64 e; PyObject *v; } Ro;
#define BAD(T) ((T){1,0})
/* The part of the stack that may be used, and its size, of the thread that entered compiled code last.  Python may have gone on with another thread meanwhile: then
   the address of a frame is not in there, and too_deep looks for the stack of this one. */
uintptr_t fpc_stack[2];
static void stack_here(void){ if(UNLIKELY(!fp_stack_lo)) fp_stack_init(); fpc_stack[0]=fp_stack_lo; fpc_stack[1]=fp_stack_size; }
static i64 c_too_deep(i64 at){ stack_here(); return (uintptr_t)at<fp_stack_lo; }
i64 fpc_ticks;                                       /* how often code ran that nobody knows, as far as once.py has to know */
i64 fpc_moves;                                       /* how many objects have moved from the stack to the heap in a function that they were lent to (stack.py) */
extern void _PyTraceback_Add(const char*,const char*,int);

static PyObject **exc_of(i64 k){
    static PyObject **t[19];
    if(!t[0]){ PyObject **x[]={&PyExc_OverflowError,&PyExc_ZeroDivisionError,&PyExc_IndexError,&PyExc_RecursionError,&PyExc_ValueError,&PyExc_UnboundLocalError,
        &PyExc_AssertionError,&PyExc_TypeError,&PyExc_RuntimeError,&PyExc_KeyError,&PyExc_ArithmeticError,&PyExc_Exception,&PyExc_AttributeError,&PyExc_NotImplementedError,&PyExc_LookupError,&PyExc_StopIteration,&PyExc_OSError,&PyExc_BufferError,&PyExc_NameError}; memcpy(t,x,sizeof t); }
    return t[k]; }
static void c_raise(i64 k,const char*msg){ if(!k&&!strcmp(msg,"native int overflow")) fp_unfit=1; if(*msg) PyErr_SetString(*exc_of(k),msg); else PyErr_SetNone(*exc_of(k)); }
static int fp_bare;     /* `raise` without anything to raise: only then its line is shown */
extern unsigned __int128 __udivti3(unsigned __int128,unsigned __int128),__umodti3(unsigned __int128,unsigned __int128);
extern __int128 __divti3(__int128,__int128),__modti3(__int128,__int128);
static __int128 muloti4(__int128 a,__int128 b,int*over){ __int128 r; *over=__builtin_mul_overflow(a,b,&r); return r; }
static void c_traceback(const char*fn,const char*file,i64 line){ if(line<-1){ if(!fp_bare) return; line=-2-line; } fp_bare=0; if(line>=0) _PyTraceback_Add(fn,file,(int)line); }

static Ro pl_new(i64 cap); static int pl_grow(PyListObject*l);
static Ro c_list_new(i64 kind,i64 cap){ if(kind=='O'&&(u64)cap<=(u64)PY_SSIZE_T_MAX/8) return pl_new(cap); 
    if((u64)cap>(u64)PY_SSIZE_T_MAX/8){ PyErr_NoMemory(); return BAD(Ro); }
    PyObject*l=(PyObject*)RT->nl_make((int)kind,cap); return (Ro){!l,l}; }
/* does the list o, of a class below list, have an attribute of its own with the name of a method? */
static i64 c_own_attr(PyObject*o,PyObject*name){ unsigned long f=Py_TYPE(o)->tp_flags; if(!(f&Py_TPFLAGS_MANAGED_DICT)) return 0;
    if(LIKELY(!_PyObject_GetManagedDict(o)&&(!(f&Py_TPFLAGS_INLINE_VALUES)||!_PyObject_InlineValues(o)->size))) return 0;
    PyObject*d=PyObject_GenericGetDict(o,NULL); if(!d){ PyErr_Clear(); return 1; } int r=PyDict_Contains(d,name)!=0; Py_DECREF(d); return r; }
static Ro c_list_repeat(PyObject*l,i64 n){ PyObject*r=Py_TYPE(l)->tp_as_sequence->sq_repeat(l,n); return (Ro){!r,r}; }
static Ro c_list_sub(PyTypeObject*t){ PyObject*o=t->tp_alloc(t,0); return (Ro){!o,o}; }          /* an empty one of a class that is list in all but the name */
static i64 c_list_grow(NList*l){ if(PyList_Check(l)) return pl_grow((PyListObject*)l)!=0; return RT->nlist_grow(l)!=0; }
static void c_dealloc(PyObject*o){ _Py_Dealloc(o); }
static Ri c_pop(NList*l){ if(!l->n){ PyErr_SetString(PyExc_IndexError,"pop from empty list"); return BAD(Ri); } return (Ri){0,--l->n}; }
static Ri c_pow_i(i64 b,i64 e){ i64 r; if(powi_i64(b,e,&r)){ raise_ovf(); return BAD(Ri); } return (Ri){0,r}; }
static Rf c_obj_f(PyObject*r){ if(!r) return BAD(Rf); if(!PyFloat_Check(r)){ Py_DECREF(r); PyErr_SetString(PyExc_TypeError,"the result is complex, not float"); return BAD(Rf); } f64 v=PyFloat_AS_DOUBLE(r); Py_DECREF(r); return (Rf){0,v}; }
static Rf c_pow_f(f64 a,f64 b){ if(a>0&&isfinite(a)&&isfinite(b)){ f64 r=pow(a,b); if(isfinite(r)) return (Rf){0,r}; }
    PyObject*x=box_f64(a),*y=box_f64(b),*r=(x&&y)?PyNumber_Power(x,y,Py_None):NULL; Py_XDECREF(x);Py_XDECREF(y); return c_obj_f(r); }
static Ri c_shl(i64 a,i64 n){ if(!a) return (Ri){0,0}; raise_ovf(); return BAD(Ri); (void)n; }
static Rf c_fdiv_floor(f64 a,f64 b){ return (Rf){0,ffloordiv_py(a,b)}; }
static Rf c_fmod(f64 a,f64 b){ return (Rf){0,fmod_py(a,b)}; }
static Rf c_truediv(i64 a,i64 b){ f64 r=truediv_i64(a,b); if(PyErr_Occurred()) return BAD(Rf); return (Rf){0,r}; }
static Ri c_f2i(f64 x){ if(x>=-0x1p63&&x<0x1p63) return (Ri){0,(i64)x};
    if(isnan(x)) PyErr_SetString(PyExc_ValueError,"cannot convert float NaN to integer"); else if(isinf(x)) PyErr_SetString(PyExc_OverflowError,"cannot convert float infinity to integer"); else raise_ovf();
    return BAD(Ri); }
static i64 c_cmp_if(i64 a,f64 b){ if(isnan(b)) return 2; if(b>=0x1p63) return -1; if(b<-0x1p63) return 1; f64 t=trunc(b); i64 k=(i64)t; return a<k?-1:a>k?1:b>t?-1:b<t?1:0; }
static Rf c_math(i64 k,f64 x){ static PyObject*fn[13]; static const char*nm[13]={"sin","cos","tan","exp","log","atan","asin","acos","sinh","cosh","tanh","log2","log10"};
    f64 r; if(isfinite(x)) switch(k){ case 0:return (Rf){0,sin(x)}; case 1:return (Rf){0,cos(x)}; case 5:return (Rf){0,atan(x)}; case 10:return (Rf){0,tanh(x)};
        case 3:r=exp(x); if(isfinite(r)) return (Rf){0,r}; break; case 4:if(x>0) return (Rf){0,log(x)}; break; }
    if(!fn[k]){ PyObject*m=PyImport_ImportModule("math"); if(!m) return BAD(Rf); fn[k]=PyObject_GetAttrString(m,nm[k]); Py_DECREF(m); if(!fn[k]) return BAD(Rf); }
    PyObject*a=box_f64(x),*o=a?PyObject_CallOneArg(fn[k],a):NULL; Py_XDECREF(a); return c_obj_f(o); }

/* ---- entry functions */
static i64 c_argc(const char*f,i64 n,i64 want){ stack_here();
    if(n!=want) PyErr_Format(PyExc_TypeError,"%s() takes %lld positional argument%s but %lld %s given",f,(long long)want,want==1?"":"s",(long long)n,n==1?"was":"were"); return n!=want; }
/* CPython has one object for each small int, for ever: no call is needed to get these */
enum { LEAST=-5, SMALLS=1030 };
static PyObject*small[SMALLS]; static u64 smalls;
static void find_small(void){ for(int k=0;k<SMALLS;k++){ PyObject*x=PyLong_FromLong(k+LEAST),*y=PyLong_FromLong(k+LEAST); int same=x&&x==y&&PyUnstable_IsImmortal(x); Py_XDECREF(x); Py_XDECREF(y); if(!same) break; small[k]=x; smalls=(u64)k+1; } PyErr_Clear(); }
INL PyObject*int_object(i64 v){ u64 k=(u64)v-(u64)LEAST; return LIKELY(k<smalls)?small[k]:PyLong_FromLongLong(v); }
static Ri c_unbox_int(PyObject*o){ if(LIKELY(PyLong_CheckExact(o)&&PyUnstable_Long_IsCompact((PyLongObject*)o))) return (Ri){0,PyUnstable_Long_CompactValue((PyLongObject*)o)};
    i64 v=unbox_i64_slow(o); return (Ri){v==ERR_I64&&PyErr_Occurred(),v}; }
static i64 c_fits(PyObject*o){ return PyLong_CheckExact(o)&&!PyUnstable_Long_IsCompact((PyLongObject*)o)&&c_unbox_int(o).e; }      /* else: an int that needs more than 64 bits */
static Rf c_unbox_float(PyObject*o){ if(LIKELY(PyFloat_CheckExact(o))) return (Rf){0,PyFloat_AS_DOUBLE(o)};
    if(PyLong_CheckExact(o)&&PyUnstable_Long_IsCompact((PyLongObject*)o)) return (Rf){0,(f64)PyUnstable_Long_CompactValue((PyLongObject*)o)};
    if(!PyFloat_Check(o)&&!PyLong_Check(o)){ raise_type("float",o); return BAD(Rf); } f64 v=PyFloat_AsDouble(o); return (Rf){v==-1.0&&PyErr_Occurred(),v}; }
static Ri c_unbox_bool(PyObject*o){ int v=unbox_bool(o); return (Ri){v==2,v}; }
/* the same, where another type is no error but something for Python */
static Ri c_want_int(PyObject*o){ if(LIKELY(PyLong_CheckExact(o))) return c_unbox_int(o); raise_ovf(); return BAD(Ri); }
static Rf c_want_float(PyObject*o){ if(LIKELY(PyFloat_CheckExact(o)||PyLong_CheckExact(o))) return c_unbox_float(o); raise_ovf(); return BAD(Rf); }
static Ri c_want_bool(PyObject*o){ if(LIKELY(PyBool_Check(o))) return (Ri){0,o==Py_True}; raise_ovf(); return BAD(Ri); }
/* Buffers: the record starts with what the compiled code reads (address, lengths, distances in items), as wide as the wanted number of dimensions. */
typedef struct { char*data; i64 dims[8]; Py_buffer v; } BufRec;
static PyObject*NotContiguous;                      /* the items have gaps: another version of the code is needed */
static const struct { char k; char size; } elems[]={{'i',1},{'u',1},{'i',2},{'u',2},{'i',4},{'u',4},{'i',8},{'u',8},{'f',4},{'f',8},{'?',1}};
static const char*const elem_names[]={"i8","u8","i16","u16","i32","u32","i64","u64","f32","f64","bool"};
static char format_kind(const char*f){ if(!f) return 'u'; int one=0;
    if(*f=='@'||*f=='='||*f=='<') f++; else if(*f=='>'||*f=='!'){ f++; one=1; }
    if(!*f||f[1]) return 0;
    if(one&&!strchr("bB?",*f)) return 0;               /* the other byte order */
    return strchr("bhilqn",*f)?'i':strchr("BHILQN",*f)?'u':*f=='f'||*f=='d'?'f':*f=='?'?'?':0; }
static Ro c_buf_get(PyObject*o,i64 want,const char*who){ int e=want&255,nd=(want>>8)&255,wr=(want>>16)&1,strided=(want>>17)&1;
    if(!PyObject_CheckBuffer(o)){ PyErr_Format(PyExc_TypeError,"%s must be a buffer of %s, not '%.100s'",who,elem_names[e],Py_TYPE(o)->tp_name); return BAD(Ro); }
    BufRec*r=PyMem_Malloc(sizeof*r); if(!r){ PyErr_NoMemory(); return BAD(Ro); }
    if(PyObject_GetBuffer(o,&r->v,PyBUF_FORMAT|PyBUF_STRIDES|(wr?PyBUF_WRITABLE:0))){
        if(wr){ Py_buffer t; PyObject*x=PyErr_GetRaisedException();
            if(!PyObject_GetBuffer(o,&t,PyBUF_FORMAT|PyBUF_STRIDES)){ int ro=t.readonly; PyBuffer_Release(&t);
                if(ro){ Py_XDECREF(x); x=NULL; PyErr_Format(PyExc_TypeError,"%s is changed by the function, but this '%.100s' is read-only",who,Py_TYPE(o)->tp_name); } }
            else PyErr_Clear();
            if(x) PyErr_SetRaisedException(x); }
        PyMem_Free(r); return BAD(Ro); }
    Py_buffer*v=&r->v;
    if(format_kind(v->format)!=elems[e].k||v->itemsize!=elems[e].size){ PyErr_Format(PyExc_TypeError,"%s must be a buffer of %s, but the items of this '%.100s' have format '%s' (%zd bytes)",who,elem_names[e],Py_TYPE(o)->tp_name,v->format?v->format:"B",v->itemsize); goto bad; }
    if(v->ndim!=nd){ PyErr_Format(PyExc_ValueError,"%s must have %d dimension%s, not %d",who,nd,nd==1?"":"s",v->ndim); goto bad; }
    if(!strided&&!PyBuffer_IsContiguous(v,'C')){ PyErr_Format(NotContiguous,"%s is not contiguous",who); goto bad; }
    r->data=v->buf;
    i64 dist=1;                                        /* some exporters (ctypes) leave out strides, or even the shape */
    for(int k=nd-1;k>=0;k--){ i64 n=r->dims[k]=v->shape?v->shape[k]:v->len/v->itemsize;
        if(v->strides){ dist=v->strides[k]/v->itemsize; if(strided&&n>1&&v->strides[k]%v->itemsize){ PyErr_Format(PyExc_ValueError,"%s: the distance between items is not a multiple of their size",who); goto bad; } }
        r->dims[nd+k]=dist; dist*=n; }
    return (Ro){0,(PyObject*)r};
bad: PyBuffer_Release(v); PyMem_Free(r); return BAD(Ro); }
static void c_buf_put(PyObject*p){ if(!p) return; PyObject*x=PyErr_GetRaisedException(); PyBuffer_Release(&((BufRec*)p)->v); PyMem_Free(p); PyErr_SetRaisedException(x); }
static Ro c_box_int(i64 v){ PyObject*o=int_object(v); return (Ro){!o,o}; }
static Ro c_maybe_float(i64 c,f64 v){ if(c<0) return (Ro){0,NULL}; PyObject*o=c?box_f64(v):Py_NewRef(Py_None); return (Ro){!o,o}; }
static f64 c_float_or(PyObject*o){ return PyFloat_Check(o)?PyFloat_AS_DOUBLE(o):PyLong_Check(o)?PyLong_AsDouble(o):0.0; }
static Ro c_box_float(f64 v){ PyObject*o=box_f64(v); return (Ro){!o,o}; }
static PyObject*c_box_bool(i64 v){ return box_bool(v); }
static PyObject*c_box_none(void){ Py_RETURN_NONE; }

#include "rt_obj.c"
#include "rt_py.c"

#include "rt_own.c"
#include "rt_par.c"

/* make(address, name) -> callable; the entry has the METH_FASTCALL signature */
static PyObject*make(PyObject*_,PyObject*a){ unsigned long long p; const char*n; if(!PyArg_ParseTuple(a,"Ks",&p,&n)) return NULL;
    PyMethodDef*d=PyMem_Calloc(1,sizeof*d); if(!d) return PyErr_NoMemory(); d->ml_name=strdup(n); d->ml_meth=(PyCFunction)(uintptr_t)p; d->ml_flags=METH_FASTCALL; return PyCFunction_New(d,NULL); }
static PyObject*init(PyObject*_,PyObject*a){ O p,f; if(!PyArg_ParseTuple(a,"OO!",&p,&PyFunction_Type,&f)) return NULL; RT=PyLong_AsVoidPtr(p); if(!RT||py_init(f)) return NULL; Py_RETURN_NONE; }
static PyObject*big_test(PyObject*,PyObject*);
static PyMethodDef mm[]={{"par_count",par_count,METH_NOARGS},{"gil_count",gil_count,METH_NOARGS},{"gil_lost",gil_lost,METH_NOARGS},{"solo_count",solo_count,METH_NOARGS},{"back_count",back_count,METH_NOARGS},{"text_fixed",text_fixed,METH_O},{"text_call",(PyCFunction)(void*)text_call,METH_FASTCALL},{"own_count",own_count,METH_NOARGS},{"big",big_test,METH_VARARGS},{"set_tested",set_tested,METH_NOARGS},{"make",make,METH_VARARGS},{"init",init,METH_VARARGS},{"module",module_,METH_VARARGS},{"attach",attach,METH_VARARGS},{"often",often,METH_VARARGS},{"adopt",adopt,METH_O},{"make_inner",(PyCFunction)(void*)make_inner,METH_FASTCALL},{"cell_value",(PyCFunction)(void*)cell_value_,METH_FASTCALL},{"unseen",(PyCFunction)(void*)unseen,METH_FASTCALL},{"into",(PyCFunction)(void*)into,METH_FASTCALL},{"quietly",(PyCFunction)(void*)quietly,METH_FASTCALL},{"image",image,METH_VARARGS},{"poke_addresses",poke_addresses,METH_VARARGS},{"init2",init2,METH_O},{"poke",poke,METH_VARARGS},{"is_compiled",is_compiled,METH_O},{"attached",attached,METH_NOARGS},{0}};
static struct PyModuleDef md={PyModuleDef_HEAD_INIT,"_rtcore",NULL,-1,mm};
PyMODINIT_FUNC PyInit__rtcore(void){
    find_small(); find_short(); find_bytes(); set_test(); rand_test();
    PyObject*m=PyModule_Create(&md),*d=PyDict_New(); if(!m||!d) return NULL;
    struct { const char*n; void*p; } t[]={
#define F(x) {#x,(void*)c_##x},
        F(too_deep) F(par) F(gil_drop) F(gil_ask) F(gil_go) F(gil_undo) F(gil_take) F(gil_kept) F(gil_put) F(gil_got) F(q_pow_f) F(q_math) F(q_pow_i) F(q_shl) F(q_truediv) F(q_f2i)
        F(raise) F(traceback) F(list_new) F(list_repeat) F(list_grow) F(list_sub) F(own_attr) F(dealloc) F(pop) F(pow_i) F(pow_f) F(shl) F(fdiv_floor) F(fmod) F(truediv) F(f2i) F(cmp_if) F(math)
        F(argc) F(unbox_int) F(fits) F(unbox_float) F(unbox_bool) F(want_int) F(want_float) F(want_bool) F(box_int) F(box_float) F(maybe_float) F(float_or) F(box_bool) F(box_none) F(buf_get) F(buf_put) F(build_class) F(call) F(call_ex) F(catch) F(cell_del) F(cell_load) F(cell_new) F(cell_store) F(compare) F(concat) F(contains) F(convert) F(copy_free) F(del_global) F(delattr) F(delitem) F(dict) F(dict_or_cell) F(dict_or_global) F(dict_set) F(dict_update) F(drop) F(error) F(exit_error) F(look) F(format) F(func_attr) F(function) F(get_slice) F(getattr) F(getitem) F(global) F(gone) F(handed) F(handle) F(has_flag) F(import) F(import_from) F(incref0) F(iop0) F(iop1) F(iop10) F(iop11) F(iop12) F(iop2) F(iop3) F(iop4) F(iop5) F(iop6) F(iop7) F(iop8) F(iop9) F(iter) F(join) F(kw_merge) F(lasti) F(leave) F(len) F(list) F(list_append) F(list_extend) F(list_to_tuple) F(match) F(match_class) F(match_keys) F(mcall) F(method) F(next) F(op0) F(op1) F(op10) F(op11) F(op12) F(op2) F(op3) F(op4) F(op5) F(op6) F(op7) F(op8) F(op9) F(pending) F(push) F(raise_exc) F(reraise) F(resume) F(set) F(set_add) F(set_global) F(set_slice) F(set_update) F(setattr) F(setitem) F(setlasti) F(slice) F(special) F(super) F(test0) F(test1) F(test2) F(test3) F(test4) F(test5) F(truth) F(tuple) F(unary) F(unbound) F(unhandle) F(unpack) F(unpack_ex) {"cells_at",&cells_at},{"stack_lo",fpc_stack},{"moves",&fpc_moves},{"ticks",&fpc_ticks} };
    for(size_t i=0;i<sizeof t/sizeof*t;i++){ PyObject*v=PyLong_FromVoidPtr(t[i].p); if(!v||PyDict_SetItemString(d,t[i].n,v)) return NULL; Py_DECREF(v); }
    PyObject*od=PyDict_New(); if(!od) return NULL;
    struct { const char*n; void*p; } u[]={
#define G(x) {#x,(void*)n_##x},
        OBJECTS(G) };
    for(size_t i=0;i<sizeof u/sizeof*u;i++){ PyObject*v=PyLong_FromVoidPtr(u[i].p); if(!v||PyDict_SetItemString(od,u[i].n,v)) return NULL; Py_DECREF(v); }
    PyModule_AddObject(m,"objects",od);
    PyObject*hd=PyDict_New(); if(!hd) return NULL;                 /* what the compiler of the machine code itself calls for numbers of 128 bits, which a program gets from the library of its C compiler */
    struct { const char*n; void*p; } h[]={{"__udivti3",(void*)__udivti3},{"__umodti3",(void*)__umodti3},{"__divti3",(void*)__divti3},{"__modti3",(void*)__modti3},{"__muloti4",(void*)muloti4}};
    for(size_t i=0;i<sizeof h/sizeof*h;i++){ PyObject*v=PyLong_FromVoidPtr(h[i].p); if(!v||PyDict_SetItemString(hd,h[i].n,v)) return NULL; Py_DECREF(v); }
    PyModule_AddObject(m,"helpers",hd);
    { union { PyASCIIObject o; char b[sizeof(PyASCIIObject)]; } x; u32 a,k; memset(&x,0,sizeof x); x.o.state.ascii=1; memcpy(&a,x.b+offsetof(PyASCIIObject,state),4); memset(&x,0,sizeof x); x.o.state.kind=1; memcpy(&k,x.b+offsetof(PyASCIIObject,state),4);
      PyObject*l=Py_BuildValue("{s:i,s:i,s:i,s:I,s:i,s:i,s:i,s:i,s:i}","epoch",(int)offsetof(RTApi,epoch),"anc",(int)offsetof(StructType,anc),"str_state",(int)offsetof(PyASCIIObject,state),"str_ascii",a,"str_kind",__builtin_ctz(k),"str_data1",(int)sizeof(PyASCIIObject),"str_data",(int)sizeof(PyCompactUnicodeObject),
        "bytes_data",(int)offsetof(PyBytesObject,ob_sval),"tuple_items",(int)offsetof(PyTupleObject,ob_item)); if(!l) return NULL; PyModule_AddObject(m,"layout",l);
      _Static_assert(offsetof(PyDictObject,ma_used)==16&&offsetof(PyListObject,ob_item)==24&&offsetof(PyListObject,allocated)==32&&offsetof(NList,cap)==24&&offsetof(NDict,used)==16&&offsetof(NDict,mask)==56&&sizeof(NEnt)==24&&offsetof(PyASCIIObject,length)==16&&offsetof(PyLongObject,long_value.lv_tag)==16&&offsetof(PyLongObject,long_value.ob_digit)==24&&sizeof(digit)==4,"layout"); }
    if(!(NotContiguous=PyErr_NewException("fastpy.NotContiguous",PyExc_BufferError,NULL))||PyModule_AddObjectRef(m,"NotContiguous",NotContiguous)) return NULL;
    PyModule_AddObject(m,"addresses",d); return m; }
