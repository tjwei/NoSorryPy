/* Runtime functions for str, bytes, dict, set, tuple and class: ir.RT and ir.VRT from "objects" on.
 * Arguments are borrowed and results are new references, unless ir.py says otherwise. */
#define IS_PL(o) PyList_Check(o)              /* also of a class below list */
static inline Ro ro(PyObject*o){ return (Ro){!o,o}; }
static inline Rb rb(int r){ return (Rb){r<0,r>0}; }

static PyObject*n_char(i64 c){ return PyUnicode_FromOrdinal((int)c); }
static Ro n_chr(i64 c){ if(c<0||c>0x10ffff){ PyErr_SetString(PyExc_ValueError,"chr() arg not in range(0x110000)"); return BAD(Ro); } return ro(PyUnicode_FromOrdinal((int)c)); }
static Ro n_str_int(i64 v){ FmtPart p={NULL,v}; return ro(fp_format(1,&p)); }
static Ro n_str_float(f64 v){ char*s=PyOS_double_to_string(v,'r',0,Py_DTSF_ADD_DOT_0,NULL); if(!s) return BAD(Ro); PyObject*r=PyUnicode_FromString(s); PyMem_Free(s); return ro(r); }
static Ro n_str_obj(PyObject*o){ return ro(PyObject_Str(o)); }
static Ro n_repr(PyObject*o){ return ro(PyObject_Repr(o)); }
static Ro n_str_cat(PyObject*a,PyObject*b){ PyUnicode_Append(&a,b); return ro(a); }
static _Bool n_str_eq(PyObject*a,PyObject*b){ if(a==b) return 1; Py_ssize_t n=PyUnicode_GET_LENGTH(a); if(n!=PyUnicode_GET_LENGTH(b)||PyUnicode_KIND(a)!=PyUnicode_KIND(b)) return 0;
    return !memcmp(PyUnicode_DATA(a),PyUnicode_DATA(b),(size_t)n*PyUnicode_KIND(a)); }
static i64 n_str_cmp(PyObject*a,PyObject*b){ return a==b?0:PyUnicode_Compare(a,b); }
static i64 n_bytes_cmp(PyObject*a,PyObject*b){ Py_ssize_t n=PyBytes_GET_SIZE(a),m=PyBytes_GET_SIZE(b); int c=memcmp(PyBytes_AS_STRING(a),PyBytes_AS_STRING(b),(size_t)(n<m?n:m)); return c?c:(n>m)-(n<m); }
static Rb n_bytes_has(PyObject*s,PyObject*x){ return rb(PySequence_Contains(s,x)); }
static Rb n_byte_in(PyObject*s,i64 c){ if(c<0||c>255){ PyErr_SetString(PyExc_ValueError,"byte must be in range(0, 256)"); return BAD(Rb); } return (Rb){0,memchr(PyBytes_AS_STRING(s),(int)c,(size_t)PyBytes_GET_SIZE(s))!=NULL}; }
static Ro n_bytes_of(PyObject*l){ NList*o=(NList*)l; i64 n=Py_SIZE(l),*p=(i64*)o->data; for(i64 i=0;i<n;i++) if((u64)p[i]>255){ PyErr_SetString(PyExc_ValueError,"bytes must be in range(0, 256)"); return BAD(Ro); } PyObject*r=PyBytes_FromStringAndSize(NULL,n); if(!r) return BAD(Ro); if(n==1){ Py_DECREF(r); char c=(char)p[0]; r=PyBytes_FromStringAndSize(&c,1); return (Ro){!r,r}; } for(i64 i=0;i<n;i++) PyBytes_AS_STRING(r)[i]=(char)p[i]; return (Ro){0,r}; }
static Rb n_str_has(PyObject*s,PyObject*x){ return rb(PyUnicode_Contains(s,x)); }
static _Bool n_char_in(PyObject*s,i64 c){ return PyUnicode_FindChar(s,(Py_UCS4)c,0,PyUnicode_GET_LENGTH(s),1)>=0; }
static Ri unboxed(PyObject*o){ if(!o) return BAD(Ri); Ri r=c_unbox_int(o); Py_DECREF(o); return r; }
static Ri n_str_int_(PyObject*s,i64 base){ if(base&&(base<2||base>36)){ PyErr_SetString(PyExc_ValueError,"int() base must be >= 2 and <= 36, or 0"); return BAD(Ri); } return unboxed(PyLong_FromUnicodeObject(s,(int)base)); }
static Rf n_str_float_(PyObject*s){ return c_obj_f(PyFloat_FromString(s)); }
static Ri n_ord(PyObject*s){ if(PyUnicode_GET_LENGTH(s)==1) return (Ri){0,PyUnicode_READ_CHAR(s,0)};
    PyErr_Format(PyExc_TypeError,"ord() expected a character, but string of length %zd found",PyUnicode_GET_LENGTH(s)); return BAD(Ri); }

/* ---- sequences.  given: 1 lower | 2 upper | 4 step */
static PyObject*slice_obj(i64 a,i64 b,i64 st,i64 given){ PyObject*x=(given&1)?box_i64(a):Py_NewRef(Py_None),*y=(given&2)?box_i64(b):Py_NewRef(Py_None),*z=(given&4)?box_i64(st):Py_NewRef(Py_None),*r=(x&&y&&z)?PySlice_New(x,y,z):NULL;
    Py_XDECREF(x); Py_XDECREF(y); Py_XDECREF(z); return r; }
static Ro n_slice(PyObject*o,i64 a,i64 b,i64 st,i64 given){
    if(!(given&4)||st==1){ Py_ssize_t n=Py_SIZE(o);     /* the length is at the same place in all of them */
        if(IS_PL(o)){ slice_fix(n,&a,&b,(int)given); return ro(PyList_GetSlice(o,a,b)); }
        if(PyUnicode_CheckExact(o)){ slice_fix(PyUnicode_GET_LENGTH(o),&a,&b,(int)given); return ro(PyUnicode_Substring(o,a,b)); } }
    if(RT_IS_NLIST(o)) return ro(RT->nl_slice((NList*)o,a,b,st,(int)given));
    PyObject*s=slice_obj(a,b,st,given),*r=s?PyObject_GetItem(o,s):NULL; Py_XDECREF(s); return ro(r); }
static i64 n_set_slice(PyObject*o,i64 a,i64 b,i64 st,i64 given,PyObject*v){
    if(v&&!(given&4)&&RT_IS_NLIST(o)&&Py_TYPE(o)==Py_TYPE(v)) return RT->nl_setslice((NList*)o,(NList*)v,a,b,(int)given)!=0;
    PyObject*s=slice_obj(a,b,st,given); if(!s) return 1; int r=v?PyObject_SetItem(o,s,v):PyObject_DelItem(o,s); Py_DECREF(s); return r!=0; }
static Ro n_slice_two(PyObject*x,i64 a,i64 b,i64 m,PyObject*y,i64 c,i64 d,i64 k){ return ro(RT->nl_two((NList*)x,a,b,(int)m,(NList*)y,c,d,(int)k)); }
static i64 n_set_two(PyObject*o,i64 i,i64 j,i64 g,PyObject*x,i64 a,i64 b,i64 m,PyObject*y,i64 c,i64 d,i64 k){ return RT->nl_settwo((NList*)o,i,j,(int)g,(NList*)x,a,b,(int)m,(NList*)y,c,d,(int)k)!=0; }
static i64 n_set_part(PyObject*o,i64 i,i64 j,i64 g,PyObject*x,i64 a,i64 b,i64 st,i64 m){ return RT->nl_copyslice((NList*)o,i,j,(int)g,(NList*)x,a,b,st,(int)m)!=0; }
static Ro n_binop(i64 k,PyObject*a,PyObject*b){ static binaryfunc f[]={PyNumber_Add,PyNumber_Subtract,PyNumber_Multiply,PyNumber_Remainder,PyNumber_And,PyNumber_Or,PyNumber_Xor,
    PyNumber_InPlaceAdd,PyNumber_InPlaceSubtract,PyNumber_InPlaceMultiply,PyNumber_InPlaceRemainder,PyNumber_InPlaceAnd,PyNumber_InPlaceOr,PyNumber_InPlaceXor}; return ro(f[k](a,b)); }
/* (Where neither class has an __eq__ or __ne__ of its own, only the address counts) */
static Rb n_rich(PyObject*a,PyObject*b,i64 op){ if((op==Py_EQ||op==Py_NE)&&Py_TYPE(a)->tp_richcompare==PyBaseObject_Type.tp_richcompare&&Py_TYPE(b)->tp_richcompare==PyBaseObject_Type.tp_richcompare) return (Rb){0,(a==b)==(op==Py_EQ)};
    PyObject*r=PyObject_RichCompare(a,b,(int)op); if(!r) return BAD(Rb); int t=PyObject_IsTrue(r); Py_DECREF(r); return rb(t); }
static Rb n_contains(PyObject*o,PyObject*k){ return rb(PySequence_Contains(o,k)); }
static Rb n_truth(PyObject*o){ if(o==Py_True) return (Rb){0,1}; if(o==Py_False||o==Py_None) return (Rb){0,0}; if(PyLong_CheckExact(o)) return (Rb){0,!_PyLong_IsZero((PyLongObject*)o)}; return rb(PyObject_IsTrue(o)); }
static Ro n_format(PyObject*o,PyObject*spec){ return ro(PyObject_Format(o,spec)); }
static i64 n_extend(PyObject*l,PyObject*it){ return RT->list_extend(l,it,0)!=0; }
static int pl_grow(PyListObject*l){ Py_ssize_t c=l->allocated<4?8:l->allocated+(l->allocated>>1); PyObject**p=PyMem_Realloc(l->ob_item,(size_t)c*sizeof*p); if(!p){ PyErr_NoMemory(); return -1; } l->ob_item=p; l->allocated=c; return 0; }
static Ro pl_new(i64 cap){ PyObject*l=PyList_New(0); if(l&&cap){ PyObject**p=PyMem_Malloc((size_t)cap*sizeof*p); if(!p){ Py_DECREF(l); PyErr_NoMemory(); return BAD(Ro); } ((PyListObject*)l)->ob_item=p; ((PyListObject*)l)->allocated=cap; } return ro(l); }
/* the item i, of which there is always one, goes: see queues.py */
static i64 n_list_gone(PyObject*l,i64 i){ PyObject**p=&((PyListObject*)l)->ob_item[i],*o=*p; *p=Py_None; Py_XDECREF(o); return 0; }
/* the first n items go, of which there are so many */
static i64 n_list_front(PyObject*o,i64 n){ NList*l=(NList*)o; if(IS_PL(o)||l->dt!='i'&&l->dt!='d') return PySequence_DelSlice(o,0,n)!=0;
    memmove(l->data,(char*)l->data+8*n,(size_t)(l->n-n)*8); l->n-=n; return 0; }
static i64 n_list_del(PyObject*l,i64 i){ if(IS_PL(l)) return PyList_SetSlice(l,i,i+1,NULL)!=0; RT->nl_close((NList*)l,i); return 0; }
/* makes room for an item and returns its place, which the caller fills at once */
static Ri n_list_insert(PyObject*o,i64 i){ if(!IS_PL(o)){ i=RT->nl_gap((NList*)o,i); return (Ri){i<0,i}; }
    PyListObject*l=(PyListObject*)o; Py_ssize_t n=Py_SIZE(l); if(i<0){ i+=n; if(i<0) i=0; } if(i>n) i=n; if(n==l->allocated&&pl_grow(l)) return BAD(Ri);
    memmove(l->ob_item+i+1,l->ob_item+i,(size_t)(n-i)*sizeof*l->ob_item); Py_SET_SIZE(l,n+1); return (Ri){0,i}; }
static Ri n_list_find(PyObject*l,PyObject*x,i64 how){ for(Py_ssize_t i=0;i<Py_SIZE(l);i++){ PyObject*q=Py_NewRef(PyList_GET_ITEM(l,i)); int r=PyObject_RichCompareBool(q,x,Py_EQ); Py_DECREF(q); if(r<0) return BAD(Ri); if(r) return (Ri){0,i}; }
    if(!how) return (Ri){0,-1}; PyErr_SetString(PyExc_ValueError,how==1?"list.index(x): x not in list":"list.remove(x): x not in list"); return BAD(Ri); }
static Ri n_list_count(PyObject*l,PyObject*x){ i64 n=0; for(Py_ssize_t i=0;i<Py_SIZE(l);i++){ PyObject*q=Py_NewRef(PyList_GET_ITEM(l,i)); int r=PyObject_RichCompareBool(q,x,Py_EQ); Py_DECREF(q); if(r<0) return BAD(Ri); n+=r; } return (Ri){0,n}; }
static i64 n_find_int(NList*l,i64 v){ if(l->dt=='?'){ for(Py_ssize_t i=0;i<l->n;i++) if(((uint8_t*)l->data)[i]==v) return i; return -1; } return nl_index_i(l,v); }
static i64 n_find_float(NList*l,f64 v){ f64*d=l->data; for(Py_ssize_t i=0;i<l->n;i++) if(d[i]==v) return i; return -1; }
static int own_listed(PyObject**,i64,int); static int own_ints(i64*,i64); static int own_floats(f64*,i64,int);
static i64 n_sort(PyObject*o,i64 rev){
    if(!IS_PL(o)&&((NList*)o)->dt=='i'){ NList*l=(NList*)o; i64*d=l->data; Py_ssize_t n=l->n; int up=1,down=1; for(Py_ssize_t i=1;i<n&&(up|down);i++){ up&=d[i-1]<=d[i]; down&=d[i-1]>=d[i]; }
        if(!up&&!down&&own_ints(d,n)){ PyErr_NoMemory(); return 1; } int asc=up||!down; if(asc==(rev!=0)) for(Py_ssize_t i=0,j=n-1;i<j;i++,j--){ i64 t=d[i]; d[i]=d[j]; d[j]=t; } return 0; }
    if(!IS_PL(o)&&((NList*)o)->dt=='d'&&!own_floats(((NList*)o)->data,((NList*)o)->n,rev!=0)) return 0;
    if(IS_PL(o)&&Py_SIZE(o)>1&&own_listed(((PyListObject*)o)->ob_item,Py_SIZE(o),rev!=0)) return 0;
    if(IS_PL(o)&&!rev) return PyList_Sort(o)!=0;
    PyObject*m=PyObject_GetAttrString(o,"sort"),*k=m?Py_BuildValue("{s:O}","reverse",rev?Py_True:Py_False):NULL,*t=k?PyTuple_New(0):NULL,*r=t?PyObject_Call(m,t,k):NULL; Py_XDECREF(m); Py_XDECREF(k); Py_XDECREF(t); if(!r) return 1; Py_DECREF(r); return 0; }
/* heapq (rt_text.c).  What that cannot compare is Python's work, on the list as it was before */
static i64 n_o_heap(PyObject*,i64);
static i64 n_heap(PyObject*l,i64 how){ if(!n_o_heap(l,how)) return 0; static PyObject*fs[16]; static const char*names[]={"heappush","heappop","heappushpop","heapify","heapreplace"};
    if(!fs[how]){ char s[32]; snprintf(s,32,"%s%s",names[how&7],how>7?"_max":""); PyObject*m=PyImport_ImportModule("_heapq"); if(!m) return 1; fs[how]=PyObject_GetAttrString(m,s); Py_DECREF(m); if(!fs[how]) return 1; }
    PyObject*x=NULL,*r; if(!(how&1)){ Py_ssize_t n=Py_SIZE(l)-1; x=PyList_GET_ITEM(l,n); Py_SET_SIZE(l,n); } r=x?PyObject_CallFunctionObjArgs(fs[how],l,x,NULL):PyObject_CallOneArg(fs[how],l); Py_XDECREF(x); if(!r) return 1;
    int e=(how&7)==0||(how&7)==3?0:PyList_Append(l,r); Py_DECREF(r); return e!=0; }
/* l in the order of the keys ks.  What own_by cannot do is Python's work, with a key function that gives one after the other */
static int own_by(PyObject*,PyObject*,int);
static PyObject*next_key(PyObject*it,PyObject*x){ (void)x; PyObject*r=PyIter_Next(it); if(!r&&!PyErr_Occurred()) PyErr_SetString(PyExc_ValueError,"list modified during sort"); return r; }
static PyMethodDef next_key_def={"key",next_key,METH_O,NULL};
static i64 n_sort_by(PyObject*l,PyObject*ks,i64 rev){ if(!own_by(l,ks,rev!=0)) return 0;
    i64 n=Py_SIZE(l); PyObject*a=NULL,*it=PyObject_GetIter(ks),*sort=NULL,*none=NULL,*key=NULL,*kw=NULL,*r=NULL; if(!it) return 1;
    if(IS_PL(l)) a=Py_NewRef(l); else if((a=PyList_New(n))) for(i64 i=0;i<n;i++){ PyObject*x=PyLong_FromLongLong(i); if(!x){ Py_CLEAR(a); break; } PyList_SET_ITEM(a,i,x); }        /* numbers: their places are sorted */
    if(a&&(sort=PyObject_GetAttrString(a,"sort"))&&(none=PyTuple_New(0))&&(key=PyCFunction_New(&next_key_def,it))&&(kw=Py_BuildValue("{s:O,s:O}","key",key,"reverse",rev?Py_True:Py_False))) r=PyObject_Call(sort,none,kw);
    if(a&&a!=l){ i64 z=((NList*)l)->dt=='?'?1:8; char*d=((NList*)l)->data,*t=PyMem_Malloc((size_t)(n*z)); if(!t){ Py_CLEAR(r); PyErr_NoMemory(); } else { for(i64 i=0;i<n;i++) memcpy(t+i*z,d+PyLong_AsLongLong(PyList_GET_ITEM(a,i))*z,(size_t)z); memcpy(d,t,(size_t)(n*z)); PyMem_Free(t); } }
    Py_XDECREF(a); Py_DECREF(it); Py_XDECREF(sort); Py_XDECREF(none); Py_XDECREF(key); Py_XDECREF(kw); if(!r) return 1; Py_DECREF(r); return 0; }
static void n_unguess(PyObject*o){ PyObject*x=PyErr_GetRaisedException(),*r=PyObject_CallNoArgs(o); if(r) Py_DECREF(r); else PyErr_WriteUnraisable(o); PyErr_SetRaisedException(x); }
/* Does o have this attribute, as far as that can be told without running other code?  strict: also getting it must not run any */
static struct { PyTypeObject*t; PyObject*name; unsigned tag; } has[64];       /* types that were found to have it (strict) */
static _Bool n_has_attr(PyObject*o,PyObject*name,i64 strict){ PyTypeObject*t=Py_TYPE(o); PyObject*d;
    unsigned k=(unsigned)(((uintptr_t)t>>6^(uintptr_t)name>>5)&63); if(has[k].t==t&&has[k].name==name&&has[k].tag==t->tp_version_tag&&has[k].tag) return 1;
    if(PyModule_CheckExact(o)) return PyDict_Contains(PyModule_GetDict(o),name)==1;
    if(PyType_Check(o)){ if(t!=&PyType_Type) return 0; d=_PyType_Lookup((PyTypeObject*)o,name); return d&&(!strict||!Py_TYPE(d)->tp_descr_get||PyFunction_Check(d)||Py_IS_TYPE(d,&PyClassMethod_Type)||Py_IS_TYPE(d,&PyStaticMethod_Type)||Py_IS_TYPE(d,&PyMethodDescr_Type)||Py_IS_TYPE(d,&PyClassMethodDescr_Type)); }
    if(t->tp_getattro!=PyObject_GenericGetAttr) return 0;
    if((d=_PyType_Lookup(t,name))){ if(!Py_TYPE(d)->tp_descr_get||Py_IS_TYPE(d,&PyMemberDescr_Type)||PyType_HasFeature(Py_TYPE(d),Py_TPFLAGS_METHOD_DESCRIPTOR)||Py_IS_TYPE(d,&PyClassMethod_Type)||Py_IS_TYPE(d,&PyStaticMethod_Type)){
            if(PyUnicode_CHECK_INTERNED(name)){ has[k].t=t; has[k].name=name; has[k].tag=t->tp_version_tag; } return 1; }
        return !strict; }
    int r=PyObject_GetOptionalAttr(o,name,&d); if(r>0) Py_DECREF(d); else if(r<0) PyErr_Clear(); return r>0; }
static Ro n_class_attr(PyObject*o,PyObject*name){ return ro(PyObject_GetAttr(o,name)); }
/* array(code, list).  Python's own way looks at each item with PyArg_Parse; for the numbers of a native list the bytes are written at once.  What does not fit is left to Python. */
static Ro n_arr_make(PyObject*type,PyObject*code,PyObject*list){ static PyObject*one[128]; int c=PyUnicode_GET_LENGTH(code)==1?(int)PyUnicode_READ_CHAR(code,0):0; NList*l=(NList*)list; i64 n=Py_TYPE(list)==RT->nlist['i']||Py_TYPE(list)==RT->nlist['d']?l->n:0;
    if(n&&c<128&&(l->dt=='i'?c&&strchr("bBhHiIlLqQfd",c):l->dt=='d'&&(c=='d'||c=='f'))){
        if(!one[c]&&!(one[c]=PyObject_CallFunction(type,"O(i)",code,0))) PyErr_Clear();
        PyObject*r=one[c]?PySequence_Repeat(one[c],n):NULL; Py_buffer b; if(!r||PyObject_GetBuffer(r,&b,PyBUF_WRITABLE)<0){ Py_XDECREF(r); return BAD(Ro); }
        i64*v=(i64*)l->data; f64*f=(f64*)l->data; u64 out=0; i64 i;
#define PUT(T) { T*p=(T*)b.buf; for(i=0;i<n;i++){ p[i]=(T)v[i]; out|=(u64)((i64)p[i]^v[i]); } break; }
        if(b.len!=n*b.itemsize) out=1; else switch(c){ case 'b': PUT(signed char) case 'B': PUT(unsigned char) case 'h': PUT(short) case 'H': PUT(unsigned short) case 'i': PUT(int) case 'I': PUT(unsigned int)
            case 'l': case 'q': memcpy(b.buf,v,(size_t)b.len); break; case 'L': case 'Q': memcpy(b.buf,v,(size_t)b.len); for(i=0;i<n;i++) out|=(u64)v[i]>>63; break;
            case 'f': { float*p=(float*)b.buf; if(l->dt=='i') for(i=0;i<n;i++) p[i]=(float)(f64)v[i]; else for(i=0;i<n;i++) p[i]=(float)f[i]; break; }
            default: { f64*p=(f64*)b.buf; if(l->dt=='i') for(i=0;i<n;i++) p[i]=(f64)v[i]; else memcpy(p,f,(size_t)b.len); } }
#undef PUT
        PyBuffer_Release(&b); if(LIKELY(!out)) return (Ro){0,r}; Py_DECREF(r); }
    return ro(PyObject_CallFunctionObjArgs(type,code,list,NULL)); }
static Ro n_tuple_of(PyObject*o){ NList*l=(NList*)o; i64 n=l->n; PyObject*t=PyTuple_New(n); if(!t) return BAD(Ro); for(i64 i=0;i<n;i++){ PyObject*x=int_object(((i64*)l->data)[i]); if(!x){ Py_DECREF(t); return BAD(Ro); } PyTuple_SET_ITEM(t,i,x); } return (Ro){0,t}; }
static Ro n_to_list(PyObject*o,i64 kind){ return ro(kind=='O'?PySequence_List(o):PyObject_CallOneArg((PyObject*)RT->nlist[kind],o)); }
static i64 n_reverse(PyObject*o){ if(IS_PL(o)) return PyList_Reverse(o)!=0; NList*l=(NList*)o; if(l->dt=='?'){ uint8_t*d=l->data; for(Py_ssize_t i=0,j=l->n-1;i<j;i++,j--){ uint8_t t=d[i]; d[i]=d[j]; d[j]=t; } }
    else { u64*d=l->data; for(Py_ssize_t i=0,j=l->n-1;i<j;i++,j--){ u64 t=d[i]; d[i]=d[j]; d[j]=t; } } return 0; }

/* ---- dicts and sets */
static Ro n_dict_new(i64 k,i64 v){ if(k=='O'&&v=='O') return ro(PyDict_New()); PyTypeObject*t=RT->ndict[k][v]; NDict*d=(NDict*)t->tp_alloc(t,0); if(d){ d->kt=(char)k; d->vt=(char)v; } return ro((PyObject*)d); }
static i64 n_dict_clear(PyObject*d){ if(PyDict_CheckExact(d)) PyDict_Clear(d); else Py_TYPE(d)->tp_clear(d); return 0; }
static Ro n_dict_copy(PyObject*o){ if(PyDict_CheckExact(o)) return ro(PyDict_Copy(o)); NDict*s=(NDict*)o; Ro r=n_dict_new(s->kt,s->vt); if(r.e||!s->used) return r; NDict*d=(NDict*)r.v;
    size_t a=(size_t)s->cap*sizeof(NEnt),b=(size_t)(s->mask+1)*4; NEnt*e=PyMem_Malloc(a); int32_t*x=PyMem_Malloc(b); if(!e||!x){ PyMem_Free(e); PyMem_Free(x); Py_DECREF(d); PyErr_NoMemory(); return BAD(Ro); }
    memcpy(e,s->ent,(size_t)s->nent*sizeof(NEnt)); memcpy(x,s->idx,b); for(Py_ssize_t i=0;i<s->nent;i++) if(e[i].h!=NDEAD){ if(s->kt=='O') Py_INCREF(e[i].k.o); if(s->vt=='O') Py_INCREF(e[i].v.o); }
    d->ent=e; d->idx=x; d->mask=s->mask; d->cap=s->cap; d->nent=s->nent; d->used=s->used; return r; }
static Ro n_nd_find(NDict*d,PyObject*k){ u64 h; int er=0; NEnt*e=PyUnicode_CheckExact(k)?nd_find_s(RT,d,k,&h,&er):RT->ndict_find_obj(d,k,&h,&er); return (Ro){er,(PyObject*)e}; }
/* the key is not in d; its value is 0 (or null) until the caller stores one */
static Ro n_nd_add_i(NDict*d,i64 k){ NEnt*e=nd_insert(RT,d,hash_i64(k)); if(!e) return BAD(Ro); e->k.i=k; e->v.i=0; return (Ro){0,(PyObject*)e}; }
static Ro n_nd_add(NDict*d,PyObject*k){ Py_hash_t h=PyObject_Hash(k); if(h==-1) return BAD(Ro); NEnt*e=nd_insert(RT,d,hash_obj(h)); if(!e) return BAD(Ro); e->k.o=Py_NewRef(k); e->v.i=0; return (Ro){0,(PyObject*)e}; }
static i64 n_nd_del_i(PyObject*d,i64 k){ PyObject*o=box_i64(k); if(!o) return 1; int r=PyObject_DelItem(d,o); Py_DECREF(o); return r!=0; }
static i64 n_dict_del(PyObject*d,PyObject*k){ return PyObject_DelItem(d,k)!=0; }
static i64 n_dict_update(PyObject*d,PyObject*s){ if(PyDict_CheckExact(d)) return PyDict_Update(d,s)!=0; if(d==s) return 0; NDict*n=(NDict*)s;
    for(Py_ssize_t i=0;i<n->nent;i++) if(n->ent[i].h!=NDEAD){ NEnt*e=&n->ent[i]; Ro f; if(n->kt=='O') f=n_nd_find((NDict*)d,e->k.o); else f=(Ro){0,(PyObject*)nd_find_i((NDict*)d,e->k.i,e->h)}; if(f.e) return 1;
        if(!f.v){ f=n->kt=='O'?n_nd_add((NDict*)d,e->k.o):n_nd_add_i((NDict*)d,e->k.i); if(f.e) return 1; }
        NEnt*t=(NEnt*)f.v; cell old=t->v; t->v=e->v; if(n->vt=='O'){ Py_INCREF(e->v.o); Py_XDECREF(old.o); } } return 0; }
/* a dict for functions of Python that only look at its keys */
static Ro n_dict_keys(PyObject*o){ if(PyDict_CheckExact(o)) return (Ro){0,Py_NewRef(o)}; NDict*s=(NDict*)o; PyObject*d=PyDict_New(); if(!d) return BAD(Ro);
    for(Py_ssize_t i=0;i<s->nent;i++) if(s->ent[i].h!=NDEAD){ PyObject*k=s->kt=='O'?Py_NewRef(s->ent[i].k.o):box_i64(s->ent[i].k.i); int e=!k||PyDict_SetItem(d,k,Py_None); Py_XDECREF(k); if(e){ Py_DECREF(d); return BAD(Ro); } } return (Ro){0,d}; }
static Ro n_pd_get(PyObject*d,PyObject*k){ PyObject*v=PyDict_GetItemWithError(d,k); return (Ro){!v&&PyErr_Occurred(),v}; }
static Ro n_gv_get(PyObject*o){ GCell*c=(GCell*)o; if(c->now) return (Ro){0,c->now}; if(!c->d) return (Ro){0,NULL}; PyObject*v=PyDict_GetItemWithError(c->d,c->k); c->now=v; return (Ro){!v&&PyErr_Occurred(),v}; }
static i64 gv_put(GCell*c,PyObject*o){ if(!o) return 1; if(!c->d){ Py_DECREF(o); return 0; } int e=PyDict_SetItem(c->d,c->k,o); if(!e){ c->now=o; if(!c->fixed) c->own=o; } Py_DECREF(o); return e!=0; }
static void put_int(PyObject*o,i64 v){ PyLongObject*l=(PyLongObject*)o; u64 u=v<0?-(u64)v:(u64)v; int n=0; l->long_value.ob_digit[0]=0; for(;u;u>>=PyLong_SHIFT) l->long_value.ob_digit[n++]=(digit)(u&PyLong_MASK); l->long_value.lv_tag=(uintptr_t)n<<3|(v<0?2:v==0); }
_Pragma("GCC diagnostic push") _Pragma("GCC diagnostic ignored \"-Wdeprecated-declarations\"")
static i64 n_gv_set_i(PyObject*o,i64 v){ GCell*c=(GCell*)o; if(c->own&&Py_REFCNT(c->own)==1){ put_int(c->own,v); return 0; } PyObject*x=(PyObject*)_PyLong_New(3); if(x) put_int(x,v); return gv_put(c,x); }
_Pragma("GCC diagnostic pop")
static i64 n_gv_set_f(PyObject*o,f64 v){ GCell*c=(GCell*)o; if(c->own&&Py_REFCNT(c->own)==1){ ((PyFloatObject*)c->own)->ob_fval=v; return 0; } return gv_put(c,PyFloat_FromDouble(v)); }
static i64 n_pd_set(PyObject*d,PyObject*k,PyObject*v){ return PyDict_SetItem(d,k,v)!=0; }
static PyObject*it_key,*it_val;                     /* what pd_next or set_next found; read at once */
static i64 n_pd_next(PyObject*d,i64 pos){ Py_ssize_t p=pos; return PyDict_Next(d,&p,&it_key,&it_val)?p:-1; }
static PyObject*n_pd_key(void){ return it_key; }
static PyObject*n_pd_val(void){ return it_val; }
static i64 n_key_error(PyObject*k){ PyObject*e=PyObject_CallOneArg(PyExc_KeyError,k); if(e){ PyErr_SetObject(PyExc_KeyError,e); Py_DECREF(e); } return 1; }
static i64 n_key_error_i(i64 k){ PyObject*o=box_i64(k); if(o){ n_key_error(o); Py_DECREF(o); } return 1; }
static Ro n_set_new(PyObject*it){ return ro(PySet_New(it)); }
static i64 n_set_add(PyObject*s,PyObject*k){ return PySet_Add(s,k)!=0; }
static Rb n_set_has(PyObject*s,PyObject*k){ return rb(PySet_Contains(s,k)); }
/* Is v in the table of the set?  1, 0, or -1: ask Python (there is something else than ints with the same hash, or this Python has other tables: set_probes) */
static int set_probes=-1;
static setentry*set_place; static u64 set_hash;                     /* after 0: the free place (null: an item was removed on the way there, Python uses its place), and the hash */
static int set_look(PyObject*o,i64 v){ PySetObject*s=(PySetObject*)o; if(UNLIKELY(set_probes<0)) return -1; u64 u=v<0?-(u64)v:(u64)v,m=(1ull<<61)-1,h=u%m; if(v<0) h=-h; if(h==-1ull) h=-2ull;
    u64 mask=(u64)s->mask,perturb=h,i=h&mask; int left=0;
    for(;;){ setentry*e=&s->table[i]; int n=i+9<=mask?9:0;
        do{ if(!e->key){ if(!e->hash){ set_place=left?NULL:e; set_hash=h; return 0; } } else if((u64)e->hash==h){ if(!PyLong_CheckExact(e->key)) return -1; int ov; if(PyLong_AsLongLongAndOverflow(e->key,&ov)==v&&!ov) return 1; } else if(e->hash==-1) left=1; e++; }while(n--);
        perturb>>=5; i=(i*5+1+perturb)&mask; } }
static Rb n_set_has_i(PyObject*s,i64 v){ int r=set_look(s,v); if(LIKELY(r>=0)) return (Rb){0,r}; PyObject*k=int_object(v); if(!k) return rb(-1); r=PySet_Contains(s,k); Py_DECREF(k); return rb(r); }
/* Puts it there, as Python's own set_add_entry does, unless the table has to grow then */
static i64 n_set_add_i(PyObject*o,i64 v){ int r=set_look(o,v); if(r==1) return 0; PyObject*k=int_object(v); if(!k) return 1; PySetObject*s=(PySetObject*)o;
    if(LIKELY(r==0&&set_place&&(u64)(s->fill+1)*5<(u64)s->mask*3)){ s->fill++; s->used++; set_place->key=k; set_place->hash=(Py_hash_t)set_hash; return 0; }
    r=PySet_Add(o,k); Py_DECREF(k); return r!=0; }
static int set_alike(PyObject*a,PyObject*b){ PySetObject*s=(PySetObject*)a,*t=(PySetObject*)b; if(s->fill!=t->fill||s->used!=t->used||s->mask!=t->mask) return 0;
    for(Py_ssize_t i=0;i<=s->mask;i++){ setentry*x=&s->table[i],*y=&t->table[i]; if(!x->key!=!y->key||x->hash!=y->hash) return 0; if(x->key&&x->hash!=-1&&PyObject_RichCompareBool(x->key,y->key,Py_EQ)!=1) return 0; } return 1; }
/* does set_look find what Python finds, and does n_set_add_i leave the table that Python leaves? */
static int set_test(void){ PyObject*s=PySet_New(NULL),*t=PySet_New(NULL); u64 x=88172645463325252ull; int ok=s&&t; set_probes=1;
    for(int k=0;ok&&k<3000;k++){ x^=x<<13; x^=x>>7; x^=x<<17; i64 v=k%3==0?(i64)x:k%3==1?(i64)(x%4096)-2048:(i64)(x%64)<<(x>>58); PyObject*o=PyLong_FromLongLong(v); if(!o){ ok=0; break; }
        int a=PySet_Contains(s,o); ok=a>=0&&set_look(s,v)==a&&(k%5==4?PySet_Discard(s,o)>=0&&PySet_Discard(t,o)>=0:k%2||PySet_Add(s,o)==0&&n_set_add_i(t,v)==0); Py_DECREF(o); if(ok&&k%16==0) ok=set_alike(s,t); }
    ok=ok&&set_alike(s,t); Py_XDECREF(s); Py_XDECREF(t); PyErr_Clear(); if(!ok) set_probes=-1; return ok; }
static int mt_known;
static PyObject*set_tested(PyObject*_,PyObject*a){ return Py_BuildValue("(ii)",set_probes>=0,mt_known); }
static i64 n_set_del(PyObject*s,PyObject*k,i64 must){ int r=PySet_Discard(s,k); if(r<0) return 1; if(!r&&must) return n_key_error(k); return 0; }
static i64 n_set_next(PyObject*o,i64 i){ PySetObject*s=(PySetObject*)o; for(;i<=s->mask;i++){ PyObject*k=s->table[i].key; if(k&&s->table[i].hash!=-1){ it_key=k; return i+1; } } return -1; }
static i64 n_rest_len(PyObject*s){ return PyTuple_GET_SIZE(s); }
#include "rt_set.c"
static i64 n_set_len(PyObject*s){ return PySet_GET_SIZE(s); }
static Ro n_set_pop(PyObject*s){ return ro(PySet_Pop(s)); }

/* ---- objects and errors */
static Ro n_new(PyTypeObject*t){ return ro(RT->struct_alloc(t)); }
/* Objects on the stack (stack.py): their count starts at BIAS, which is what is left when nobody has them any more */
#define BIAS (1<<28)
#define COUNT(o) (*(int32_t*)(o))
static void n_unstack(PyObject*o){ if(Py_TYPE(o)==&PyFloat_Type||Py_TYPE(o)==&PyLong_Type) return; StructType*t=(StructType*)Py_TYPE(o); cell*f=((StructObj*)o)->f;      /* gives up what the fields hold */
    for(u64 m=t->objmask;m;m&=m-1){ PyObject*v=f[__builtin_ctzll(m)].o; if(!v||COUNT(v)<0) continue; if(--COUNT(v)==0) _Py_Dealloc(v); else if(COUNT(v)==BIAS) n_unstack(v); } }
static void n_shared(PyObject*o){ if(!o||COUNT(o)<0) return; int32_t c=COUNT(o); if(c>=BIAS) c-=BIAS; if(c<2){ fprintf(stderr,"a borrowed object is held by nobody else (%d, %s)\n",COUNT(o),Py_TYPE(o)->tp_name); abort(); } }      /* borrow.py */
static void n_expect(int32_t c){ if(c!=BIAS){ fprintf(stderr,"an object on the stack is still used (%d)\n",c-BIAS); abort(); } }
static PyObject*from_stack(PyObject*o){ PyTypeObject*t=Py_TYPE(o); cell c=((StructObj*)o)->f[0]; return t==&PyFloat_Type?PyFloat_FromDouble(c.d):t==&PyLong_Type?PyLong_FromLongLong(c.i):RT->struct_alloc(t); }
/* Those that exist among these places move to the heap; the first field of the place then tells where.  They may hold one another. */
static i64 n_lift(i64 n,PyObject**a){ PyObject*h[64]; if(n>64){ PyErr_SetString(PyExc_SystemError,"too many objects to move"); return 1; }
    for(i64 i=0;i<n;i++){ h[i]=NULL; if(COUNT(a[i])!=BIAS&&!(h[i]=from_stack(a[i]))){ while(i-->0) Py_XDECREF(h[i]); return 1; } }
    for(i64 i=0;i<n;i++) if(h[i]&&Py_TYPE(h[i])!=&PyFloat_Type&&Py_TYPE(h[i])!=&PyLong_Type){ StructType*t=(StructType*)Py_TYPE(h[i]); cell*f=((StructObj*)h[i])->f; memcpy(f,((StructObj*)a[i])->f,(size_t)t->nslots*8);
        for(u64 m=t->objmask;m;m&=m-1) for(i64 j=0;j<n;j++) if(h[j]&&f[__builtin_ctzll(m)].o==a[j]){ f[__builtin_ctzll(m)].o=h[j]; break; } }
    for(i64 i=0;i<n;i++) if(h[i]){ if(COUNT(h[i])>=0) COUNT(h[i])=COUNT(a[i])-BIAS;       /* (else: a small int, which lives forever) */
        COUNT(a[i])=BIAS; ((StructObj*)a[i])->f[0].o=h[i]; }
    return 0; }
/* The same for objects that a function was lent, which may be on the stack of any caller: with all that they hold.  The callers find out by fpc_moves and call mend. */
static PyObject*n_now(PyObject*o){ return o&&COUNT(o)==BIAS?((StructObj*)o)->f[0].o:o; }
static PyObject*lend1(PyObject*o){ if(COUNT(o)<BIAS) return o; if(COUNT(o)==BIAS) return ((StructObj*)o)->f[0].o; PyTypeObject*t=Py_TYPE(o); int num=t==&PyFloat_Type||t==&PyLong_Type; cell*f=((StructObj*)o)->f;
    if(!num) for(u64 m=((StructType*)t)->objmask;m;m&=m-1){ cell*c=f+__builtin_ctzll(m); if(c->o){ PyObject*v=lend1(c->o); if(!v) return NULL; c->o=v; } }
    PyObject*h=from_stack(o); if(!h) return NULL; if(!num) memcpy(((StructObj*)h)->f,f,(size_t)((StructType*)t)->nslots*8);
    if(COUNT(h)>=0) COUNT(h)=COUNT(o)-BIAS; COUNT(o)=BIAS; f[0].o=h; fpc_moves++; return h; }
static i64 n_lend(i64 n,PyObject**a){ for(i64 i=0;i<n;i++) if(a[i]&&COUNT(a[i])>BIAS&&!lend1(a[i])) return 1; return 0; }
/* What the objects on the stack among these hold, and those that they hold: where it is now.  MARK: has been here */
#define MARK (1<<29)
static void mend1(PyObject*o){ if(COUNT(o)<=BIAS||COUNT(o)&MARK||Py_TYPE(o)==&PyFloat_Type||Py_TYPE(o)==&PyLong_Type) return; COUNT(o)|=MARK; cell*f=((StructObj*)o)->f;
    for(u64 m=((StructType*)Py_TYPE(o))->objmask;m;m&=m-1){ cell*c=f+__builtin_ctzll(m); if(c->o){ c->o=n_now(c->o); mend1(c->o); } } }
static void unmark(PyObject*o){ if(COUNT(o)<=BIAS||!(COUNT(o)&MARK)) return; COUNT(o)&=~MARK; cell*f=((StructObj*)o)->f;
    for(u64 m=((StructType*)Py_TYPE(o))->objmask;m;m&=m-1){ PyObject*v=f[__builtin_ctzll(m)].o; if(v) unmark(v); } }
static void n_mend(i64 n,PyObject**a){ for(i64 i=0;i<n;i++) if(a[i]) mend1(a[i]); for(i64 i=0;i<n;i++) if(a[i]) unmark(a[i]); }
static i64 n_bad_type(PyObject*o,const char*want){ if(Py_TYPE(o)==RT->nlist['b']||Py_TYPE(o)==RT->ndict['O']['O']){ raise_ovf(); return 1; }      /* numbers of any size: that is Python's */
    PyErr_Format(PyExc_TypeError,"expected %s, got %.200s",want,Py_TYPE(o)->tp_name); return 1; }
static i64 n_raise_text(i64 k,PyObject*o){ PyObject*t=*exc_of(k),*e=PyObject_CallOneArg(t,o); if(e){ PyErr_SetObject(t,e); Py_DECREF(e); } return 1; }
static _Bool n_isa(PyObject*o,PyObject*t,i64 d){ return d<8?fp_isa(o,(PyTypeObject*)t,d):PyObject_TypeCheck(o,(PyTypeObject*)t); }
/* fp_unfit: 1 the function gave up, 2 it is done, but its result (kept here) does not fit; resume.py */
static PyObject*late;
static i64 n_unfit(void){ int u=fp_unfit; fp_unfit=0; if(!u||!PyErr_ExceptionMatches(PyExc_OverflowError)) return 0; PyErr_Clear(); return u; }
static void n_defer(PyObject*o){ if(!fp_unfit&&PyErr_ExceptionMatches(PyExc_TypeError)){ PyErr_Clear(); raise_ovf(); }     /* not of the type that was announced: also that is Python's */
    if(fp_unfit) { fp_unfit=2; Py_XSETREF(late,Py_NewRef(o)); } }
static i64 n_given(void){ if(fp_unfit!=2||!PyErr_ExceptionMatches(PyExc_OverflowError)) return 0; fp_unfit=0; PyErr_Clear(); return 2; }
static void n_stuck(void){ fp_unfit=0; }          /* nobody can go on with that: an ordinary exception */
/* `return NotImplemented` where another type is announced (without `exact`): the caller, or settle, finds it there */
static i64 n_refuse(void){ raise_ovf(); fp_unfit=2; Py_XSETREF(late,Py_NewRef(Py_NotImplemented)); return 1; }
static Ro n_refused(void){ if(fp_unfit!=2||late!=Py_NotImplemented) return BAD(Ro); fp_unfit=0; PyErr_Clear(); PyObject*r=late; late=NULL; return ro(r); }
/* r is what the method of an operator has returned */
static Ro n_finish_op(PyObject*r,PyObject*op,PyObject*a,PyObject*b){ static PyObject*f; if(r!=Py_NotImplemented) return ro(Py_NewRef(r));
    if(!f){ PyObject*m=PyImport_ImportModule("fastpy.core.resume"); f=m?PyObject_GetAttrString(m,"OTHER"):NULL; Py_XDECREF(m); if(!f) return BAD(Ro); }
    return ro(PyObject_CallFunctionObjArgs(f,op,a,b,NULL)); }
static PyObject*n_late(void){ PyObject*r=late; late=NULL; return r; }
static i64 n_rank(PyObject*o,i64 pos){ i64 n=0; if(PyDict_Check(o)){ Py_ssize_t p=0; while(PyDict_Next(o,&p,NULL,NULL)&&p<=pos) n++; }
    else if(PyAnySet_Check(o)){ PySetObject*s=(PySetObject*)o; for(i64 i=0;i<pos&&i<=s->mask;i++) n+=s->table[i].key&&s->table[i].hash!=-1; }
    else { NDict*d=(NDict*)o; for(i64 i=0;i<pos&&i<d->nent;i++) n+=d->ent[i].h!=NDEAD; } return n; }
static PyObject*n_settle(i64 again){ int u=fp_unfit; fp_unfit=0; if(u==2){ PyErr_Clear(); return n_late(); } if(!again||!u||!PyErr_ExceptionMatches(PyExc_OverflowError)) return NULL; PyErr_Clear(); return Py_NewRef(RT->mismatch); }
static PyObject*n_mismatch(void){ PyErr_Clear(); fp_unfit=0; return Py_NewRef(RT->mismatch); }

/* ---- try.  An exception that is being handled is what sys.exc_info() tells, and becomes the __context__ of the next one */
static _Bool n_gave_up(void){ return fp_unfit&&PyErr_ExceptionMatches(PyExc_OverflowError); }
static PyObject*n_exc_catch(void){ fp_unfit=0; return PyErr_GetRaisedException(); }
static PyObject*n_exc_handled(void){ PyObject*e=PyErr_GetHandledException(); return e?e:Py_NewRef(Py_None); }
static void n_exc_handle(PyObject*e){ if(e){ PyObject*x=PyErr_GetRaisedException(); PyErr_SetHandledException(e); PyErr_SetRaisedException(x); } }
static int is_exc(PyObject*t){ return PyType_Check(t)&&PyType_FastSubclass((PyTypeObject*)t,Py_TPFLAGS_BASE_EXC_SUBCLASS); }
static Rb n_exc_match(PyObject*e,PyObject*t){ int ok=is_exc(t); if(PyTuple_Check(t)){ ok=1; for(Py_ssize_t i=0;i<PyTuple_GET_SIZE(t);i++) ok&=is_exc(PyTuple_GET_ITEM(t,i)); }
    if(!ok){ PyErr_SetString(PyExc_TypeError,"catching classes that do not inherit from BaseException is not allowed"); return BAD(Rb); } return rb(PyErr_GivenExceptionMatches(e,t)); }
static i64 n_exc_again(PyObject*e){ PyErr_SetRaisedException(Py_NewRef(e)); return 1; }
static i64 n_exc_same(void){ PyObject*e=PyErr_GetHandledException(); if(e) PyErr_SetRaisedException(e); else{ fp_bare=1; PyErr_SetString(PyExc_RuntimeError,"No active exception to reraise"); } return 1; }
static PyObject*an_exc(PyObject*o,const char*msg){ if(is_exc(o)){ PyObject*e=PyObject_CallNoArgs(o); if(e&&!PyExceptionInstance_Check(e)){ PyErr_Format(PyExc_TypeError,"calling %R should have returned an instance of BaseException, not %R",o,Py_TYPE(e)); Py_CLEAR(e); } return e; }
    if(PyExceptionInstance_Check(o)) return Py_NewRef(o); PyErr_SetString(PyExc_TypeError,msg); return NULL; }
/* raise o, or raise o from c */
static i64 n_exc_raise(PyObject*o,PyObject*c){ PyObject*e=an_exc(o,"exceptions must derive from BaseException"),*x=NULL; if(!e) return 1;
    if(c){ if(c!=Py_None&&!(x=an_exc(c,"exception causes must derive from BaseException"))){ Py_DECREF(e); return 1; } PyException_SetCause(e,x); }
    PyErr_SetObject((PyObject*)Py_TYPE(e),e); Py_DECREF(e); return 1; }

/* ---- operations on objects of any type.  k: Add Sub Mult Mod And Or Xor TrueDiv FloorDiv MatMult LShift RShift Pow; +13: in place */
static Ro n_obj_op(i64 k,PyObject*a,PyObject*b){ static binaryfunc f[]={z_add,z_sub,z_mul,z_mod,PyNumber_And,PyNumber_Or,PyNumber_Xor,PyNumber_TrueDivide,z_div,
    PyNumber_MatrixMultiply,PyNumber_Lshift,PyNumber_Rshift,z_pow,z_iadd,z_isub,z_imul,z_imod,PyNumber_InPlaceAnd,PyNumber_InPlaceOr,PyNumber_InPlaceXor,
    PyNumber_InPlaceTrueDivide,z_idiv,PyNumber_InPlaceMatrixMultiply,PyNumber_InPlaceLshift,PyNumber_InPlaceRshift,z_ipow};
    if(LONGS(a,b)&&ONE(a)&&ONE(b)) switch(k%13){ case 0: return ro(PyLong_FromLongLong(ONEV(a)+ONEV(b))); case 1: return ro(PyLong_FromLongLong(ONEV(a)-ONEV(b))); case 2: return ro(PyLong_FromLongLong(ONEV(a)*ONEV(b))); }
    return ro(f[k](a,b)); }
static Ro n_obj_lin(i64 minus,PyObject*a,PyObject*b,PyObject*c,PyObject*d){ return ro(z_lin(a,b,c,d,(int)minus)); }
static Ro n_obj_un(i64 k,PyObject*a){ return ro(k==0?PyNumber_Negative(a):k==1?PyNumber_Positive(a):PyNumber_Invert(a)); }
static Ro n_obj_cmp(PyObject*a,PyObject*b,i64 op){ return ro(PyObject_RichCompare(a,b,(int)op)); }
/* import: whatever __import__ the module has for a builtin.  g: the variables of the module */
extern PyObject*_PyEval_ImportFrom(PyThreadState*,PyObject*,PyObject*);
static Ro n_obj_import(PyObject*name,PyObject*from,i64 level,PyObject*g){ PyObject*b=PyDict_GetItemString(g,"__builtins__"),*f=NULL,*l,*r;
    if(b&&PyModule_Check(b)) b=PyModule_GetDict(b);
    if(!b) b=PyEval_GetBuiltins();
    if(PyMapping_GetOptionalItemString(b,"__import__",&f)<0) return ro(NULL);
    if(!f){ PyErr_SetString(PyExc_ImportError,"__import__ not found"); return ro(NULL); }
    l=PyLong_FromLongLong(level); if(!l){ Py_DECREF(f); return ro(NULL); }
    PyObject*a[5]={name,g,Py_None,from,l}; r=PyObject_Vectorcall(f,a,5,NULL); Py_DECREF(l); Py_DECREF(f); return ro(r); }
static Ro n_obj_import_from(PyObject*m,PyObject*name){ return ro(_PyEval_ImportFrom(PyThreadState_Get(),m,name)); }
/* variables that inner functions use as well (inner.py) */
static PyObject*cell_value(PyObject*c,PyObject*name){ PyObject*v=PyCell_Get(c); if(!v&&!PyErr_Occurred()) PyErr_Format(PyExc_UnboundLocalError,"cannot access local variable '%U' where it is not associated with a value",name); return v; }
/* a name of the module or a builtin, looked up as Python does */
/* A result for Python code: the lists and dicts with native storage in it become ordinary ones, the same one twice stays the same one.  Those that somebody else holds as well (a field
   of an object, a caller) stay as they are, with all that is in them: who holds them would not see the changes of the other.  To know that, the references from inside are counted. */
typedef struct { PyObject*o,*new; Py_ssize_t n; char kept; } Seen;
typedef struct { Seen*t; size_t used,mask; int native,bad; } Seens;
#define IS_NDICT(o) (Py_TYPE(o)->tp_name&&!strncmp(Py_TYPE(o)->tp_name,"fastpy.ndict",12))
static PyObject*default_type;
static int holder(PyObject*o){ return PyList_CheckExact(o)||PyTuple_Check(o)||PyDict_CheckExact(o)||(PyObject*)Py_TYPE(o)==default_type||RT_IS_NLIST(o)||IS_NDICT(o); }
static Seen*seen(Seens*s,PyObject*o,int add){
    if(add&&3*(s->used+1)>2*(s->t?s->mask+1:0)){ size_t z=s->t?4*(s->mask+1):64; Seen*t=PyMem_Calloc(z,sizeof(Seen)); if(!t){ s->bad=1; return NULL; }
        if(s->t) for(size_t i=0;i<=s->mask;i++) if(s->t[i].o){ size_t k=((uintptr_t)s->t[i].o>>4)*0x9E3779B1u&(z-1); while(t[k].o) k=(k+1)&(z-1); t[k]=s->t[i]; }
        PyMem_Free(s->t); s->t=t; s->mask=z-1; }
    if(!s->t) return NULL;
    size_t k=((uintptr_t)o>>4)*0x9E3779B1u&s->mask; while(s->t[k].o&&s->t[k].o!=o) k=(k+1)&s->mask;
    if(!s->t[k].o){ if(!add) return NULL; s->t[k].o=o; s->used++; }
    return &s->t[k]; }
static void inside(Seens*s,PyObject*o,void(*f)(Seens*,PyObject*,int),int deep){
    if(PyList_CheckExact(o)){ for(Py_ssize_t i=0;i<PyList_GET_SIZE(o);i++) f(s,PyList_GET_ITEM(o,i),deep); }
    else if(Py_TYPE(o)==RT->nlist['O']){ for(Py_ssize_t i=0;i<((NList*)o)->n;i++) f(s,((PyObject**)((NList*)o)->data)[i],deep); }
    else if(PyTuple_Check(o)){ for(Py_ssize_t i=0;i<PyTuple_GET_SIZE(o);i++) f(s,PyTuple_GET_ITEM(o,i),deep); }
    else if(PyDict_Check(o)){ Py_ssize_t i=0; PyObject*k,*v; while(PyDict_Next(o,&i,&k,&v)) f(s,v,deep); }
    else if(IS_NDICT(o)&&((NDict*)o)->vt=='O'){ NDict*d=(NDict*)o; for(Py_ssize_t i=0;i<d->nent;i++) if(d->ent[i].h!=NDEAD) f(s,d->ent[i].v.o,deep); } }
static void count_in(Seens*s,PyObject*o,int deep){
    if(!o||!holder(o)||s->bad) return;
    if(deep>2000){ s->bad=1; return; }
    if(RT_IS_NLIST(o)||IS_NDICT(o)) s->native=1;
    if(Py_REFCNT(o)>1){ Seen*e=seen(s,o,1); if(!e||e->n++) return; }
    inside(s,o,count_in,deep+1); }
static void keep_in(Seens*s,PyObject*o,int deep){
    if(!o||!holder(o)) return;
    Seen*e=seen(s,o,0); if(e){ if(e->kept) return; e->kept=1; }
    inside(s,o,keep_in,deep); }
static PyObject*plain_dict(PyObject*o){                 /* of a dict with native storage: its entries */
    NDict*d=(NDict*)o; PyObject*r=PyDict_New(); if(!r||d->kt!='i'&&d->kt!='O'||d->vt!='i'&&d->vt!='d'&&d->vt!='?'&&d->vt!='O'){ Py_XDECREF(r); return r?PyObject_CallOneArg((PyObject*)&PyDict_Type,o):NULL; }
    for(Py_ssize_t i=0;i<d->nent;i++){ NEnt e=d->ent[i]; if(e.h==NDEAD) continue;
        PyObject*k=d->kt=='i'?PyLong_FromLongLong(e.k.i):Py_NewRef(e.k.o),*v=d->vt=='i'?PyLong_FromLongLong(e.v.i):d->vt=='d'?PyFloat_FromDouble(e.v.d):d->vt=='?'?PyBool_FromLong(e.v.i!=0):Py_NewRef(e.v.o);
        int bad=!k||!v||PyDict_SetItem(r,k,v); Py_XDECREF(k); Py_XDECREF(v); if(bad){ Py_DECREF(r); return NULL; } }
    return r; }
static PyObject*plain_list(PyObject*o){                 /* of a list with native storage */
    NList*l=(NList*)o; Py_ssize_t n=l->n; char t=l->dt; if(t!='i'&&t!='d') return PySequence_List(o);
    PyObject*r=PyList_New(n),*x; if(!r) return NULL;
    for(Py_ssize_t i=0;i<n;i++){ if(!(x=t=='i'?PyLong_FromLongLong(((i64*)l->data)[i]):PyFloat_FromDouble(((f64*)l->data)[i]))){ Py_DECREF(r); return NULL; } PyList_SET_ITEM(r,i,x); }
    return r; }
static PyObject*convert(Seens*s,PyObject*o){            /* -> a new reference */
    if(!holder(o)) return Py_NewRef(o);
    Seen*e=seen(s,o,0); if(e&&e->kept) return Py_NewRef(o);
    if(e&&e->new) return Py_NewRef(e->new);
    PyObject*r=RT_IS_NLIST(o)?plain_list(o):IS_NDICT(o)?plain_dict(o):Py_NewRef(o); if(!r) return NULL;
    if(e) e->new=Py_NewRef(r);
    if(RT_IS_NLIST(o)&&Py_TYPE(o)!=RT->nlist['O']) return r;
    if(PyDict_Check(r)){ Py_ssize_t i=0; PyObject*k,*v; while(PyDict_Next(r,&i,&k,&v)){ if(!holder(v)) continue; PyObject*w=convert(s,v); if(!w||w!=v&&PyDict_SetItem(r,k,w)){ Py_XDECREF(w); Py_DECREF(r); return NULL; } Py_DECREF(w); } return r; }
    for(Py_ssize_t i=0,n=PyList_Check(r)?PyList_GET_SIZE(r):PyTuple_GET_SIZE(r);i<n;i++){ PyObject**at=PyList_Check(r)?&((PyListObject*)r)->ob_item[i]:&((PyTupleObject*)r)->ob_item[i],*v=*at,*w;
        if(!v||!holder(v)) continue;
        if(!(w=convert(s,v))){ Py_DECREF(r); return NULL; }
        *at=w; Py_DECREF(v); }
    return r; }
/* o: borrowed, `mine` of its references go away */
static PyObject*ordinary(PyObject*o,Py_ssize_t mine){
    if(!holder(o)||Py_REFCNT(o)>mine) return Py_NewRef(o);
    Seens s={0}; PyObject*r; Seen*e;
    if(Py_REFCNT(o)>1&&(e=seen(&s,o,1))) e->n=mine;
    if(RT_IS_NLIST(o)||IS_NDICT(o)) s.native=1;
    inside(&s,o,count_in,0);
    if(!s.native||s.bad) r=Py_NewRef(o);
    else{ for(size_t i=0;s.t&&i<=s.mask;i++) if(s.t[i].o&&s.t[i].n<Py_REFCNT(s.t[i].o)) keep_in(&s,s.t[i].o,0);
        r=convert(&s,o); }
    for(size_t i=0;s.t&&i<=s.mask;i++) Py_XDECREF(s.t[i].new);
    PyMem_Free(s.t); return r; }
static Ro n_ordinary(PyObject*o,i64 mine){ return ro(ordinary(o,mine)); }
/* defaultdict(how, d), see defaults.py.  Its lists may have native storage until the function has let its variables go: then made_end. */
static Ro n_made(PyObject*type,PyObject*how,PyObject*d){ if(how) default_type=type; PyObject*r=how?PyObject_CallOneArg(type,how):PyObject_CallNoArgs(type),*p=NULL; if(!r) return ro(NULL);
    if(PyDict_CheckExact(d)?PyDict_Merge(r,d,1):!(p=plain_dict(d))||PyDict_Merge(r,p,1)) Py_CLEAR(r);
    Py_XDECREF(p); return ro(r); }
static void n_made_end(PyObject*o){ if(!o) return; PyObject*e=PyErr_GetRaisedException(); Py_XDECREF(ordinary(o,Py_REFCNT(o))); PyErr_SetRaisedException(e); }
static Ro n_obj_global(PyObject*g,PyObject*name){ PyObject*v=NULL; if(PyDict_GetItemRef(g,name,&v)) return ro(v);
    PyObject*b=PyDict_GetItemString(g,"__builtins__"); if(b&&PyModule_Check(b)) b=PyModule_GetDict(b); if(!b) b=PyEval_GetBuiltins();
    if(PyMapping_GetOptionalItem(b,name,&v)==0) PyErr_Format(PyExc_NameError,"name '%U' is not defined",name);
    return ro(v); }
static Ro n_cell_new(PyObject*v){ return ro(PyCell_New(v)); }
static Ro n_cell_get(PyObject*c,PyObject*name){ return ro(cell_value(c,name)); }
static void n_cell_set(PyObject*c,PyObject*v){ PyCell_Set(c,v); }
/* make_inner(code, globals, n, n cells ..., arguments ...): calls a function that is not seen in a traceback */
static PyObject*make_inner(PyObject*_,PyObject*const*a,Py_ssize_t k){ Py_ssize_t n=k<3?-1:PyLong_AsSsize_t(a[2]); if(n<0||k<3+n||!PyCode_Check(a[0])){ if(!PyErr_Occurred()) PyErr_SetString(PyExc_TypeError,"make_inner"); return NULL; }
    PyObject*f=PyFunction_New(a[0],a[1]),*r=NULL; if(!f) return NULL;
    if(n){ PyObject*t=PyTuple_New(n); if(!t) goto done; for(Py_ssize_t i=0;i<n;i++) PyTuple_SET_ITEM(t,i,Py_NewRef(a[3+i])); int bad=PyFunction_SetClosure(f,t); Py_DECREF(t); if(bad) goto done; }
    r=PyObject_Vectorcall(f,a+3+n,k-3-n,NULL);
    if(!r){ PyObject*e=PyErr_GetRaisedException(),*tb=PyException_GetTraceback(e);
        if(tb&&PyFrame_GetCode(((PyTracebackObject*)tb)->tb_frame)==(PyCodeObject*)a[0]){ Py_DECREF(a[0]); PyObject*next=(PyObject*)((PyTracebackObject*)tb)->tb_next; PyException_SetTraceback(e,next?next:Py_None); }
        Py_XDECREF(tb); PyErr_SetRaisedException(e); }
done: Py_DECREF(f); return r; }
/* unseen(f, ...) = f(...), without the frame of f in a traceback */
static PyObject*unseen(PyObject*_,PyObject*const*a,Py_ssize_t n){ PyObject*r=PyObject_Vectorcall(a[0],a+1,n-1,NULL);
    if(!r){ PyObject*e=PyErr_GetRaisedException(),*tb=PyException_GetTraceback(e); if(tb){ PyObject*next=(PyObject*)((PyTracebackObject*)tb)->tb_next; if(next) PyException_SetTraceback(e,next); Py_DECREF(tb); } PyErr_SetRaisedException(e); }
    return r; }
/* into(d, m): d.update(m) as {**d, **m} does it; into(None, xs): a new set */
static PyObject*into(PyObject*_,PyObject*const*a,Py_ssize_t n){ if(n!=2){ PyErr_SetString(PyExc_TypeError,"into"); return NULL; }
    if(a[0]==Py_None) return PySet_New(a[1]);
    if(PyAnySet_Check(a[0])) return _PySet_Update(a[0],a[1])<0?NULL:Py_NewRef(a[0]);
    if(PyDict_Update(a[0],a[1])<0){ if(PyErr_ExceptionMatches(PyExc_AttributeError)) PyErr_Format(PyExc_TypeError,"'%.200s' object is not a mapping",Py_TYPE(a[1])->tp_name); return NULL; }
    return Py_NewRef(a[0]); }
static PyObject*cell_value_(PyObject*_,PyObject*const*a,Py_ssize_t n){ if(n!=2||!PyCell_Check(a[0])){ PyErr_SetString(PyExc_TypeError,"cell_value"); return NULL; } return cell_value(a[0],a[1]); }
static Ro n_obj_attr(PyObject*o,PyObject*name){ return ro(PyObject_GetAttr(o,name)); }
static i64 n_obj_setattr(PyObject*o,PyObject*name,PyObject*v){ return PyObject_SetAttr(o,name,v)!=0; }      /* null deletes */
static Ro n_obj_item(PyObject*o,PyObject*k){ return ro(PyObject_GetItem(o,k)); }
static i64 n_obj_setitem(PyObject*o,PyObject*k,PyObject*v){ return (v?PyObject_SetItem(o,k,v):PyObject_DelItem(o,k))!=0; }
static Ro n_obj_slice(PyObject*a,PyObject*b,PyObject*c){ return ro(PySlice_New(a,b,c)); }
static Py_ssize_t shared_pos(PyTypeObject*tp,PyObject*name);
/* random.randrange(a, b) and so on, see rand.py.  w: what rand.known() says (the last: the cell of the function in the module, late.py), m: the module, or the function itself, kind: 0 randrange, 1 randint, 2 random, 3 uniform */
static PyObject*rand_self(PyObject*w,PyObject*m,i64 kind){ static PyObject*names[6]; static unsigned tag; static Py_ssize_t keys=-1; if(PyTuple_GET_SIZE(w)!=5) return NULL;
    if(!names[0]){ const char*s[]={"randrange","randint","random","uniform","_randbelow","getrandbits"}; for(int i=5;i>=0;i--) if(!(names[i]=PyUnicode_InternFromString(s[i]))){ PyErr_Clear(); return NULL; } }
    PyObject*f=m,*o; if(PyModule_CheckExact(m)){ GCell*c=(GCell*)PyTuple_GET_ITEM(w,4); if(c->d==PyModule_GetDict(m)){ Ro r=n_gv_get((PyObject*)c); if(r.e) PyErr_Clear(); f=r.v; } else f=PyDict_GetItemWithError(PyModule_GetDict(m),names[kind]); if(!f) return NULL; }
    if(kind==2){ PyMethodDescrObject*d=(PyMethodDescrObject*)PyTuple_GET_ITEM(w,3); return PyCFunction_CheckExact(f)&&PyCFunction_GET_FUNCTION(f)==d->d_method->ml_meth&&d->d_method->ml_flags==METH_NOARGS?PyCFunction_GET_SELF(f):NULL; }
    if(!PyMethod_Check(f)||PyMethod_GET_FUNCTION(f)!=PyTuple_GET_ITEM(w,1)) return NULL; o=PyMethod_GET_SELF(f); PyTypeObject*t=Py_TYPE(o);
    if((PyObject*)t!=PyTuple_GET_ITEM(w,0)||!(t->tp_flags&Py_TPFLAGS_INLINE_VALUES)||_PyObject_GetManagedDict(o)) return NULL;
    if(!t->tp_version_tag||t->tp_version_tag!=tag){             /* (nothing in the class was replaced) */
        PyObject*b=_PyType_Lookup(t,names[4]),*g=_PyType_Lookup(t,names[5]),*r=_PyType_Lookup(t,names[2]); if(!b||!PyFunction_Check(b)||g!=PyTuple_GET_ITEM(w,2)||r!=PyTuple_GET_ITEM(w,3)) return NULL;
        PyCodeObject*c=(PyCodeObject*)PyFunction_GET_CODE(b); if(!PyUnicode_EqualToUTF8(c->co_name,"_randbelow_with_getrandbits")||((PyMethodDescrObject*)g)->d_method->ml_flags!=METH_O||((PyMethodDescrObject*)r)->d_method->ml_flags!=METH_NOARGS) return NULL;
        tag=t->tp_version_tag; keys=-1; }
    PyDictKeysObject*k=((PyHeapTypeObject*)t)->ht_cached_keys; if(!k) return NULL;
    if(k->dk_nentries!=keys){ if(shared_pos(t,names[2])>=0||shared_pos(t,names[4])>=0||shared_pos(t,names[5])>=0) return NULL; keys=k->dk_nentries; }
    return o; }
static PyObject*rand_at;                              /* the generator, from rand_ok to the obj_rand that comes right after it */
static _Bool n_rand_ok(PyObject*w,PyObject*m,i64 kind,i64 a,i64 b){ i64 n; return (kind>1||(!__builtin_sub_overflow(b,a,&n)&&n>0))&&(rand_at=rand_self(w,m,kind)); }
/* The state of _random.Random (MT19937).  rand_test: are the numbers those of Python?  If not, its functions are called. */
typedef struct { PyObject_HEAD int index; uint32_t mt[624]; } Mt;
static int mt_known;
static void mt_more(Mt*s){ uint32_t*m=s->mt; int k=0;
#define MT(a,b,c) { uint32_t y=(m[a]&0x80000000u)|(m[b]&0x7fffffffu); m[a]=m[c]^(y>>1)^(-(y&1)&0x9908b0dfu); }
    for(;k<227;k++) MT(k,k+1,k+397) for(;k<623;k++) MT(k,k+1,k-227) MT(623,0,396) s->index=0; }
static inline uint32_t mt_word(PyObject*o){ Mt*s=(Mt*)o; if(UNLIKELY(s->index>=624)) mt_more(s); uint32_t y=s->mt[s->index++]; y^=y>>11; y^=(y<<7)&0x9d2c5680u; y^=(y<<15)&0xefc60000u; return y^(y>>18); }
static inline f64 mt_float(PyObject*o){ uint32_t a=mt_word(o)>>5,b=mt_word(o)>>6; return (a*67108864.0+b)*(1.0/9007199254740992.0); }
static inline u64 mt_bits(PyObject*o,int k){ if(k<=32) return mt_word(o)>>(32-k); u64 lo=mt_word(o); return lo|(u64)(mt_word(o)>>(64-k))<<32; }
static void rand_test(void){ PyObject*mod=PyImport_ImportModule("_random"),*t=mod?PyObject_GetAttrString(mod,"Random"):NULL,*a=t?PyObject_CallFunction(t,"i",5):NULL,*b=a?PyObject_CallFunction(t,"i",5):NULL; int ok=b&&((PyTypeObject*)t)->tp_basicsize==(sizeof(Mt)+7&~7ul);
    for(int k=0;ok&&k<900;k++){ int n=k%63+1; PyObject*x=k%3?PyObject_CallMethod(a,"random",NULL):PyObject_CallMethod(a,"getrandbits","i",n); ok=x&&(k%3?PyFloat_AsDouble(x)==mt_float(b):PyLong_AsUnsignedLongLong(x)==mt_bits(b,n)); Py_XDECREF(x); }
    mt_known=ok; PyErr_Clear(); Py_XDECREF(a); Py_XDECREF(b); Py_XDECREF(t); Py_XDECREF(mod); }
static Ri n_obj_rand(PyObject*w,PyObject*m,i64 kind,i64 a,i64 b){ PyObject*o=rand_at; i64 n=b-a,r; int bits=64-__builtin_clzll((u64)n);
    if(LIKELY(mt_known)){ do r=(i64)mt_bits(o,bits); while(r>=n); return (Ri){0,a+r}; }
    PyCFunction f=((PyMethodDescrObject*)PyTuple_GET_ITEM(w,2))->d_method->ml_meth;
    PyObject*k=PyLong_FromLong(bits); do{ PyObject*x=f(o,k); if(!x) return BAD(Ri); r=PyLong_AsLongLong(x); Py_DECREF(x); }while(r>=n); return (Ri){0,a+r}; }
static Rf n_obj_randf(PyObject*w,PyObject*m,i64 kind){ if(LIKELY(mt_known)) return (Rf){0,mt_float(rand_at)}; PyObject*x=((PyMethodDescrObject*)PyTuple_GET_ITEM(w,3))->d_method->ml_meth(rand_at,NULL); if(!x) return BAD(Rf); f64 r=PyFloat_AS_DOUBLE(x); Py_DECREF(x); return (Rf){0,r}; }
/* one side of a slice, as CPython takes it: numbers of any size, None: d */
static Ri n_slice_at(PyObject*o,i64 d){ Py_ssize_t n=(Py_ssize_t)d; int ok=_PyEval_SliceIndex(o,&n); return (Ri){!ok,n}; }
static Ri n_obj_len(PyObject*o){ Py_ssize_t n=PyObject_Size(o); return (Ri){n<0,n}; }
static Ri n_obj_int(PyObject*o){ return unboxed(PyNumber_Long(o)); }
static Rf n_obj_float(PyObject*o){ return c_obj_f(PyNumber_Float(o)); }
static Ro n_obj_iter(PyObject*o){ return ro(PyObject_GetIter(o)); }
static Ro n_obj_next(PyObject*it){ PyObject*v=Py_TYPE(it)->tp_iternext(it); if(!v&&PyErr_Occurred()){ if(!PyErr_ExceptionMatches(PyExc_StopIteration)) return BAD(Ro); PyErr_Clear(); } return (Ro){0,v}; }        /* null: no more */
/* a tuple of the first b items of o, a list of those in the middle and the last a */
static Ro n_obj_unpack_rest(PyObject*o,i64 b,i64 a){ PyObject*l,*m,*t; if(!Py_TYPE(o)->tp_iter&&!PySequence_Check(o)){ PyErr_Format(PyExc_TypeError,"cannot unpack non-iterable %.200s object",Py_TYPE(o)->tp_name); return BAD(Ro); }
    if(!(l=PySequence_List(o))) return BAD(Ro);
    i64 n=PyList_GET_SIZE(l); if(n<a+b){ PyErr_Format(PyExc_ValueError,"not enough values to unpack (expected at least %lld, got %lld)",(long long)(a+b),(long long)n); Py_DECREF(l); return BAD(Ro); }
    if(!(t=PyTuple_New(a+b+1))||!(m=PyList_GetSlice(l,b,n-a))){ Py_XDECREF(t); Py_DECREF(l); return BAD(Ro); }
    for(i64 i=0;i<b;i++) PyTuple_SET_ITEM(t,i,Py_NewRef(PyList_GET_ITEM(l,i)));
    PyTuple_SET_ITEM(t,b,m); for(i64 i=0;i<a;i++) PyTuple_SET_ITEM(t,b+1+i,Py_NewRef(PyList_GET_ITEM(l,n-a+i)));
    Py_DECREF(l); return ro(t); }
/* a tuple of the n items of o */
static Ro n_obj_unpack(PyObject*o,i64 n){ if(PyTuple_CheckExact(o)&&PyTuple_GET_SIZE(o)==n) return (Ro){0,Py_NewRef(o)};
    PyObject*it=PyObject_GetIter(o),*t; if(!it){ if(PyErr_ExceptionMatches(PyExc_TypeError)&&!Py_TYPE(o)->tp_iter&&!PySequence_Check(o)) PyErr_Format(PyExc_TypeError,"cannot unpack non-iterable %.200s object",Py_TYPE(o)->tp_name); return BAD(Ro); }
    if(!(t=PyTuple_New(n))){ Py_DECREF(it); return BAD(Ro); }
    for(i64 i=0;i<=n;i++){ PyObject*v=PyIter_Next(it); if(!v&&PyErr_Occurred()) goto bad;
        if(i==n){ if(!v) break; Py_DECREF(v); if(PyList_CheckExact(o)||PyTuple_CheckExact(o)||PyDict_CheckExact(o)) PyErr_Format(PyExc_ValueError,"too many values to unpack (expected %lld, got %zd)",(long long)n,PyObject_Size(o)); else PyErr_Format(PyExc_ValueError,"too many values to unpack (expected %lld)",(long long)n); goto bad; }
        if(!v){ PyErr_Format(PyExc_ValueError,"not enough values to unpack (expected %lld, got %lld)",(long long)n,(long long)i); goto bad; }
        PyTuple_SET_ITEM(t,i,v); }
    Py_DECREF(it); return ro(t);
bad: Py_DECREF(it); Py_DECREF(t); return BAD(Ro); }
/* with: what has to be called at the end; the value of `as`; the end (e: null or the exception; is it dealt with?) */
static PyObject*of_type(PyObject*o,const char*name){ PyObject*f=PyObject_GetAttrString((PyObject*)Py_TYPE(o),name); if(!f){ PyErr_Clear(); return NULL; } Py_DECREF(f); return PyObject_GetAttrString(o,name); }
static Ro n_with_exit(PyObject*o){ PyObject*x=of_type(o,"__exit__"),*e=x?PyObject_GetAttrString((PyObject*)Py_TYPE(o),"__enter__"):NULL; Py_XDECREF(e);
    if(!e&&(!PyErr_Occurred()||PyErr_ExceptionMatches(PyExc_AttributeError))) PyErr_Format(PyExc_TypeError,"'%.200s' object does not support the context manager protocol (missed %s method)",Py_TYPE(o)->tp_name,x?"__enter__":"__exit__");
    if(!e) Py_CLEAR(x); return ro(x); }
static Ro n_with_enter(PyObject*o){ return ro(PyObject_CallMethod(o,"__enter__",NULL)); }
static Rb n_with_leave(PyObject*x,PyObject*e){ PyObject*tb=e?PyException_GetTraceback(e):NULL,*r=e?PyObject_CallFunctionObjArgs(x,(PyObject*)Py_TYPE(e),e,tb?tb:Py_None,NULL):PyObject_CallFunctionObjArgs(x,Py_None,Py_None,Py_None,NULL); Py_XDECREF(tb);
    if(!r) return BAD(Rb); int t=e?PyObject_IsTrue(r):0; Py_DECREF(r); return rb(t); }
/* calls.  names: of the last arguments.  how: for each argument 0 one value, 1 *, 2 **, or its name */
static Ro n_call_kw(PyObject*names,i64 n,PyObject**a){ return ro(PyObject_Vectorcall(a[0],a+1,(size_t)(n-1-PyTuple_GET_SIZE(names)),names)); }
static Ro n_method_kw(PyObject*names,i64 n,PyObject**a){ return ro(PyObject_VectorcallMethod(a[0],a+1,(size_t)(n-1-PyTuple_GET_SIZE(names)),names)); }
/* as _PyObject_FunctionStr: how the interpreter names what is called */
static PyObject*named(PyObject*x){ PyObject*q,*m,*r=NULL; int c=PyObject_GetOptionalAttrString(x,"__qualname__",&q); if(!q) return c<0?NULL:PyObject_Str(x);
    c=PyObject_GetOptionalAttrString(x,"__module__",&m); if(c>=0){ int b=m&&m!=Py_None?PyUnicode_Check(m)?PyUnicode_CompareWithASCIIString(m,"builtins")!=0:1:0; r=b?PyUnicode_FromFormat("%S.%S()",m,q):PyUnicode_FromFormat("%S()",q); }
    Py_DECREF(q); Py_XDECREF(m); return r; }
static void of_call(PyObject*f,const char*how,PyObject*x){ PyErr_Clear(); PyObject*n=named(f); if(n){ PyErr_Format(PyExc_TypeError,how,n,x); Py_DECREF(n); } }
static void twice_given(PyObject*f,PyObject*k){ of_call(f,"%U got multiple values for keyword argument '%S'",k); }
/* f(**x): the interpreter's own rules (_PyDict_MergeEx, _PyEval_FormatKwargsError) */
static int more_names(PyObject*f,PyObject*k,PyObject*x){ if(PyDict_CheckExact(x)){ Py_ssize_t i=0; PyObject*q,*v; while(PyDict_Next(x,&i,&q,&v)){ int c=PyDict_Contains(k,q); if(c>0) twice_given(f,q); if(c||PyDict_SetItem(k,q,v)) return 1; } return 0; }
    PyObject*ks=PyMapping_Keys(x),*it=ks?PyObject_GetIter(ks):NULL,*q; Py_XDECREF(ks);
    if(it){ while((q=PyIter_Next(it))){ int c=PyDict_Contains(k,q); if(c>0) PyErr_SetObject(PyExc_KeyError,q);
                PyObject*v=c?NULL:PyObject_GetItem(x,q); c=v?PyDict_SetItem(k,q,v):-1; Py_XDECREF(v); Py_DECREF(q); if(c) break; }
        Py_DECREF(it); if(!PyErr_Occurred()) return 0; }
    if(PyErr_ExceptionMatches(PyExc_AttributeError)){ PyErr_Clear(); PyObject*n=named(f); if(n){ PyErr_Format(PyExc_TypeError,"%U argument after ** must be a mapping, not %.200s",n,Py_TYPE(x)->tp_name); Py_DECREF(n); } }
    else if(PyErr_ExceptionMatches(PyExc_KeyError)){ PyObject*e=PyErr_GetRaisedException(),*a=PyException_GetArgs(e);
        if(PyTuple_Check(a)&&PyTuple_GET_SIZE(a)==1){ twice_given(f,PyTuple_GET_ITEM(a,0)); Py_DECREF(e); } else PyErr_SetRaisedException(e);
        Py_XDECREF(a); }
    return 1; }
/* Puts the arguments a[1..] in the list l and the dict *k.  alone: where the only * of a call goes, which the call gets as it is */
static int star_parts(PyObject*how,i64 n,PyObject**a,PyObject*l,PyObject**k,PyObject**alone){
    for(i64 i=1;i<n;i++){ PyObject*h=PyTuple_GET_ITEM(how,i-1); int one=PyUnicode_Check(h),w=one?3:(int)PyLong_AsLong(h);
        if(w==0){ if(PyList_Append(l,a[i])) return 1; continue; }
        if(w==1&&alone){ *alone=a[i]; continue; }
        if(w==1){ PyObject*z=PyObject_CallMethod(l,"extend","(O)",a[i]); Py_XDECREF(z);
            if(!z){ if(PyErr_ExceptionMatches(PyExc_TypeError)&&!Py_TYPE(a[i])->tp_iter&&!PySequence_Check(a[i])) PyErr_Format(PyExc_TypeError,"Value after * must be an iterable, not %.200s",Py_TYPE(a[i])->tp_name); return 1; } continue; }
        if(!*k&&!(*k=PyDict_New())) return 1;
        if(w==3){ int c=PyDict_Contains(*k,h); if(c>0) twice_given(a[0],h); if(c||PyDict_SetItem(*k,h,a[i])) return 1; continue; }
        if(more_names(a[0],*k,a[i])) return 1; }
    return 0; }
/* The first places, or the first names, of a call, as one list or dict: what comes after them may change what they are taken from */
static Ro n_star_part(PyObject*how,i64 n,PyObject**a){ PyObject*l=PyList_New(0),*k=NULL; if(!l) return BAD(Ro); if(star_parts(how,n,a,l,&k,NULL)){ Py_DECREF(l); Py_XDECREF(k); return BAD(Ro); } if(!k) return ro(l); Py_DECREF(l); return ro(k); }
static Ro n_call_star(PyObject*how,i64 n,PyObject**a){ PyObject*l=PyList_New(0),*k=NULL,*t=NULL,*r=NULL; if(!l) return BAD(Ro);
    int places=0; for(i64 i=1;i<n;i++){ PyObject*h=PyTuple_GET_ITEM(how,i-1); places+=!PyUnicode_Check(h)&&PyLong_AsLong(h)<2; }        /* f(*x) alone: x goes to the call as it is */
    PyObject*alone=NULL; if(star_parts(how,n,a,l,&k,places==1?&alone:NULL)) goto end;
    if(alone&&!PyTuple_CheckExact(alone)&&!Py_TYPE(alone)->tp_iter&&!PySequence_Check(alone)){ PyObject*m=named(a[0]); if(m){ PyErr_Format(PyExc_TypeError,"%U argument after * must be an iterable, not %.200s",m,Py_TYPE(alone)->tp_name); Py_DECREF(m); } goto end; }
    if((t=alone?PySequence_Tuple(alone):PyList_AsTuple(l))) r=PyObject_Call(a[0],t,k);
end: Py_DECREF(l); Py_XDECREF(k); Py_XDECREF(t); return ro(r); }

/* Is there an ordinary list or dict where native storage is wanted?  p: n native, x anything else, l list of, d dict of (values), t<count> tuple of */
static int plain(PyObject*o,const char**p){ int r=0; char c=*(*p)++;
    if(c=='n') return o&&(PyList_CheckExact(o)||PyDict_CheckExact(o)||Py_TYPE(o)==RT->arraytype);
    if(c=='t'){ int n=*(*p)++-'0'; int is=o&&PyTuple_CheckExact(o)&&PyTuple_GET_SIZE(o)==n; for(int i=0;i<n;i++) r|=plain(is?PyTuple_GET_ITEM(o,i):NULL,p); return r; }
    if(c=='l'||c=='d'){ const char*q=*p; plain(NULL,p);
        if(c=='l'&&o&&PyList_CheckExact(o)){ Py_ssize_t n=PyList_GET_SIZE(o); if(*q!='n'&&*q!='l'&&n>1) n=1; for(Py_ssize_t i=0;i<n&&!r;i++){ const char*s=q; r=plain(PyList_GET_ITEM(o,i),&s); } }
        if(c=='d'&&o&&PyDict_CheckExact(o)){ Py_ssize_t i=0; PyObject*v; const char*s=q; if(PyDict_Next(o,&i,NULL,&v)) r=plain(v,&s); } }
    return r; }
static _Bool n_plain(PyObject*o,const char*p){ return plain(o,&p); }

/* ---- any number of arguments */
static Ro n_tuple(i64 n,PyObject**a){ PyObject*t=PyTuple_New(n); if(t) for(i64 i=0;i<n;i++) PyTuple_SET_ITEM(t,i,Py_NewRef(a[i])); return ro(t); }
static PyObject*n_stands(PyObject*o,PyObject*w){ return !o||o==Py_None?o:w; }
static PyObject*n_item_or(PyObject*o,i64 k){ return !o||o==Py_None?Py_None:PyTuple_GET_ITEM(o,k); }
/* An object of a class X(NamedTuple) */
static Ro n_named(PyObject*c,i64 n,PyObject**a){ PyTypeObject*t=(PyTypeObject*)c; PyObject*o=t->tp_alloc(t,n); if(!o) return BAD(Ro); ((PyTupleObject*)o)->ob_hash=-1; for(i64 i=0;i<n;i++) PyTuple_SET_ITEM(o,i,Py_NewRef(a[i])); return ro(o); }
static Ro n_whole(PyObject*w,i64 n,PyObject**a){ return !w?(Ro){0,NULL}:w==Py_None?(Ro){0,Py_None}:n_tuple(n,a); }
static Ro n_pack(i64 n,PyObject**a){ PyObject*t=PyList_New(n-1); if(t) for(i64 i=1;i<n;i++) PyList_SET_ITEM(t,i-1,Py_NewRef(a[i]?a[i]:a[0])); return ro(t); }
static Ro n_concat(i64 n,PyObject**a){ FmtPart small[16],*p=small; if(n>16&&!(p=PyMem_Malloc((size_t)n*sizeof*p))){ PyErr_NoMemory(); return BAD(Ro); }
    for(i64 i=0;i<n;i++) p[i]=PyLong_CheckExact(a[i])?(FmtPart){NULL,PyLong_AsLongLong(a[i])}:(FmtPart){a[i],0}; PyObject*r=fp_format((int)n,p); if(p!=small) PyMem_Free(p); return ro(r); }
static Ro n_method(PyObject*name,i64 n,PyObject**a){ return ro(PyObject_VectorcallMethod(name,a,(size_t)n,NULL)); }
static Ro n_call(PyObject*f,i64 n,PyObject**a){ return ro(PyObject_Vectorcall(f,a,(size_t)n,NULL)); }
/* the rest of a function, in Python; it may put numbers of any size into native lists.  Then nothing that knows them may go on: also the callers leave the rest to Python */
static PyObject*the_rest(PyObject*f,PyObject*box){ static PyObject*s; if(!s&&!(s=PyUnicode_InternFromString("start"))) return NULL;
    PyObject*t=PyObject_CallMethodOneArg(f,s,box); if(!t) return NULL; PyObject**p=&PyTuple_GET_ITEM(t,0),*r=PyObject_Vectorcall(p[0],p+1,(size_t)PyTuple_GET_SIZE(t)-1,NULL); Py_DECREF(t); return r; }
static Ro resumed(PyObject*f,i64 n,PyObject**a,int box){ RT->blocked--; RT->resuming++; PyObject*r=box?the_rest(f,a[0]):PyObject_Vectorcall(f,a,(size_t)n,NULL); RT->resuming--; RT->blocked++;
    if(r&&RT->promoted){ Py_XSETREF(late,r); raise_ovf(); fp_unfit=2; return BAD(Ro); } return ro(r); }
static Ro n_resume(PyObject*f,i64 n,PyObject**a){ return resumed(f,n,a,0); }
static Ro n_rest_resume(PyObject*f,i64 n,PyObject**a){ PyObject*l=a[0]; Ro r=resumed(f,n,a,1); Py_DECREF(l); return r; }
static Ro n_rest_call(PyObject*f,i64 n,PyObject**a){ PyObject*l=a[0],*r=the_rest(f,l); Py_DECREF(l); return ro(r); }
static i64 n_nested(void){ return RT->blocked>1; }
static PyObject*the_print(void){ static PyObject*f; if(!f){ PyObject*m=PyImport_ImportModule("builtins"); f=m?PyObject_GetAttrString(m,"print"):NULL; Py_XDECREF(m); } return f; }
static i64 n_print(i64 n,PyObject**a){ PyObject*f=the_print(); if(!f) return 1; PyObject*r=PyObject_Vectorcall(f,a,(size_t)n,NULL); Py_XDECREF(r); return !r; }
static i64 n_print_kw(PyObject*names,i64 n,PyObject**a){ PyObject*f=the_print(); if(!f) return 1; PyObject*r=PyObject_Vectorcall(f,a,(size_t)(n-PyTuple_GET_SIZE(names)),names); Py_XDECREF(r); return !r; }
static Rf n_math2(i64 k,f64 a,f64 b){ f64 r=k==0?atan2(a,b):k==1?hypot(a,b):k==2?copysign(a,b):0; if(isfinite(r)||!isfinite(a)||!isfinite(b)) return (Rf){0,r}; PyErr_SetString(PyExc_OverflowError,"math range error"); return BAD(Rf); }
static Ri n_round_to(i64 k,f64 x){ return c_f2i(k==0?floor(x):k==1?ceil(x):trunc(x)); }
static Ri n_round(f64 x){ f64 r=round(x); if(fabs(x-r)==0.5) r=2.0*round(x/2.0); return c_f2i(r); }


/* ---- generators.  The object is that of the older compiler; its body (generators.py) is entered again and again, and keeps its variables in slots: first `refs` that hold references, null if there is none */
typedef struct CGen { Gen h; PyObject*(*body)(PyObject*const*,Py_ssize_t); PyObject*rest; i64 refs; u64 epoch; i64 at; struct CGen*yf,*up; PyObject*yf_err; struct CGen*leaf; i64 deep; PyObject*slot[]; } CGen;
/* yf: the generator that `yield from` waits for (its slot holds it), up: who waits for this one, yf_err: how it failed.
   leaf: the end of that chain, as long as nobody else uses one of its generators (then all of them have `up`, and no `leaf` but in the first), deep: how long it is */
static Gen*now;                          /* the one that runs */
static PyObject*yf_result;
static void cg_detach(CGen*g){ for(CGen*p=g->up;p;p=p->up) p->leaf=NULL; }
static void cg_leave(CGen*g){ if(g->yf&&g->yf->up==g) g->yf->up=NULL; g->yf=g->leaf=NULL; }
static void cg_clear(Gen*h){ CGen*g=(CGen*)h; int s=h->state; h->state=-2; if(g->up) cg_detach(g); if(g->yf) cg_leave(g); Py_CLEAR(g->yf_err); if(s>=0&&!g->rest) for(i64 k=0;k<g->refs;k++) Py_CLEAR(g->slot[k]); Py_CLEAR(g->rest); }
static int cg_trav(Gen*h,visitproc visit,void*arg){ CGen*g=(CGen*)h; Py_VISIT(g->rest); if(h->state>=0&&!g->rest) for(i64 k=0;k<g->refs;k++) Py_VISIT(g->slot[k]); return 0; }
/* Python has made a generator that does the rest */
static PyObject*cg_rest(CGen*g){ PyObject*r=NULL; g->h.state=-1; int k=RT->yf_step(&g->h,g->rest,&r); if(k==1){ g->h.state=1; return r; }
    g->h.state=-2; Py_CLEAR(g->rest); if(r==Py_None) Py_CLEAR(r); Py_XSETREF(g->h.retval,k?NULL:r); return NULL; }
static PyObject*cg_run(CGen*g){ Gen*h=&g->h; if(h->state==-1){ PyErr_SetString(PyExc_ValueError,"generator already executing"); return NULL; } if(h->state==-2) return NULL;
    if(g->rest) return cg_rest(g);
    if(Py_EnterRecursiveCall("")){ if(h->state==0) cg_clear(h); return NULL; }
    Gen*old=now; int p=RT->promoted; now=h; h->state=-1; RT->promoted=0; RT->blocked++; PyObject*r=g->body((PyObject*const*)g,0); RT->blocked--; RT->promoted|=p; now=old; Py_LeaveRecursiveCall();
    if(r){ h->state=1; return r; }
    if(PyErr_Occurred()){ h->state=-2; Py_CLEAR(h->retval); Py_CLEAR(g->rest); RT->gen_failed(); return NULL; }
    if(g->rest) return cg_rest(g);
    h->state=-2; if(h->retval==Py_None) Py_CLEAR(h->retval); return NULL; }
/* `yield from` in `yield from` ...: asks the innermost generator at once */
static PyObject*cg_chain(CGen*root){ CGen*c=root->leaf; i64 deep=root->deep; if(!c){ c=root; deep=0; } Py_CLEAR(root->h.sent);
    while(c->yf&&!c->rest&&c->h.state==1){ CGen*n=c->yf; if(n->up!=c){ if(n->up) cg_detach(n); n->up=c; } n->leaf=NULL; c=n; deep++; }
    if(deep>=Py_GetRecursionLimit()&&c->h.state==1&&!c->h.thrown){ PyErr_SetString(PyExc_RecursionError,"maximum recursion depth exceeded"); c->h.thrown=PyErr_GetRaisedException(); }
    root->h.state=-1;
    for(;;){ if(c==root){ root->leaf=NULL; root->h.state=1; return cg_run(c); }
        PyObject*r=cg_run(c); if(r){ root->leaf=c; root->deep=deep; root->h.state=1; return r; }
        CGen*p=c->up; if(PyErr_Occurred()) Py_XSETREF(p->yf_err,PyErr_GetRaisedException()); c->up=NULL; p->yf=NULL; c=p; deep--; } }
/* somebody else than the generator that waits for this one asks it */
static int cg_apart(CGen*g){ for(CGen*p=g->up;p;p=p->up) if(p->h.state==-1){ Py_CLEAR(g->h.thrown); Py_CLEAR(g->h.sent); PyErr_SetString(PyExc_ValueError,"generator already executing"); return 1; } cg_detach(g); return 0; }
static PyObject*cg_next(Gen*h){ CGen*g=(CGen*)h; if(g->up&&cg_apart(g)) return NULL;
    if(g->yf&&!g->rest&&h->state==1&&!h->thrown&&(!h->sent||h->sent==Py_None)) return cg_chain(g);
    return cg_run(g); }
static int cg_next_(Gen*h,void*out){ PyObject*r=cg_next(h); if(r){ *(PyObject**)out=r; return 1; } return PyErr_Occurred()?-1:0; }
/* how: number of slots | with references << 20 | must it be told that it is closed? << 40 */
static Ro n_gen_new(PyObject*name,i64 body,i64 how){ i64 n=how&0xfffff; CGen*g=RT->gen_new(sizeof(CGen)+(size_t)n*8,0); if(!g) return BAD(Ro);
    g->h.next=cg_next_; g->h.boxed=cg_next; g->h.clear=cg_clear; g->h.trav=cg_trav; g->h.tc='O'; g->h.fin=(int)(how>>40); g->h.name=name; g->body=(void*)body; g->refs=how>>20&0xfffff; g->epoch=RT->epoch; return ro((PyObject*)g); }
static Ro n_obj_sent(void){ if(now->thrown){ PyObject*e=now->thrown; now->thrown=NULL; PyErr_SetRaisedException(e); return BAD(Ro); } PyObject*v=now->sent; now->sent=NULL; return ro(v?v:Py_NewRef(Py_None)); }
static _Bool n_stale(void){ return 0; }          /* (the machine code reads its own flag instead, see be_llvm.py) */
static void n_gen_rest(PyObject*o){ Py_XSETREF(((CGen*)now)->rest,Py_NewRef(o)); }
static void n_gen_end(PyObject*o){ Py_XSETREF(now->retval,Py_NewRef(o)); }
static Ro n_obj_yf(PyObject*it){ PyObject*r=NULL; CGen*g=(CGen*)now,*o=Py_TYPE(it)==RT->gentype&&((Gen*)it)->next==cg_next_?(CGen*)it:NULL; if(g->yf) cg_leave(g); int k;
    if(g->yf_err){ PyObject*e=g->yf_err; g->yf_err=NULL; PyErr_SetRaisedException(e); return BAD(Ro); }
    if(o&&!g->h.thrown&&(!g->h.sent||g->h.sent==Py_None)){ Py_CLEAR(g->h.sent); r=cg_next(&o->h); k=r?1:PyErr_Occurred()?-1:0; if(!k){ r=o->h.retval?o->h.retval:Py_NewRef(Py_None); o->h.retval=NULL; } }
    else k=RT->yf_step(&g->h,it,&r);
    if(k<0) return BAD(Ro); if(k){ if(o&&o->h.state==1) g->yf=o; return (Ro){0,r}; } Py_XSETREF(yf_result,r); return (Ro){0,NULL}; }
static PyObject*n_obj_yf_end(void){ PyObject*r=yf_result; yf_result=NULL; return r; }
/* push.py: a loop over a generator ran without its object, and now it is needed after all.  It waits at a `yield` (its slots are filled), or Python has made what does the rest */
static void n_gen_waits(PyObject*o,PyObject*rest,i64 epoch){ CGen*g=(CGen*)o; g->h.state=1; g->epoch=(u64)epoch; if(rest) g->rest=Py_NewRef(rest); }
static i64 n_epoch(void){ return (i64)RT->epoch; }

static void n_exc_clear(void){ PyErr_Clear(); fp_unfit=0; }
/* frames.py */
static i64 n_enter(PyObject*,i64); static i64 n_leave(i64); static i64 n_code_at(PyObject*); static void n_traceback_at(const char*,const char*,i64,i64);
#define OBJECTS(F) F(gil_give) F(o_chr) F(o_char) F(o_str_int) F(o_str_float) F(o_str_obj) F(o_repr) F(o_str_cat) F(o_str_cmp) F(o_str_has) F(o_char_in) F(o_str_int_) F(o_str_float_) F(o_ord) F(o_slice) F(o_binop) F(o_format) F(o_list_del) F(o_list_insert) F(o_list_find) F(o_list_count) F(o_sort) F(o_sort_by) F(o_heap) F(o_to_list) F(o_reverse) F(o_concat) \
    F(s_copy) F(s_union) F(s_intersection) F(s_difference) F(s_symmetric_difference) F(s_issubset) F(s_issuperset) F(s_isdisjoint) F(s_clear) F(s_update) F(s_intersection_update) F(s_difference_update) F(s_symmetric_difference_update) F(s_isalpha) F(s_isdecimal) F(s_isdigit) F(s_isnumeric) F(s_isalnum) F(s_isspace) F(s_isprintable) F(s_isascii) F(s_isupper) F(s_islower) F(s_istitle) F(s_isidentifier) F(s_lower) F(s_upper) F(s_swapcase) F(s_title) F(s_capitalize) F(s_casefold) F(s_find) F(s_rfind) F(s_index) F(s_rindex) F(s_count) F(s_startswith) F(s_endswith) F(s_removeprefix) F(s_removesuffix) F(s_strip) F(s_lstrip) F(s_rstrip) F(s_split) F(s_rsplit) F(s_splitlines) F(s_partition) F(s_rpartition) F(s_replace) F(s_ljust) F(s_rjust) F(s_center) F(s_zfill) F(s_join) F(s_encode) F(o_set_slice) F(o_set_part) F(o_slice_two) F(o_set_two) F(y_find) F(y_rfind) F(y_index) F(y_rindex) F(y_count) F(y_startswith) F(y_endswith) F(y_strip) F(y_lstrip) F(y_rstrip) F(y_split) F(y_rsplit) F(y_replace) F(y_join) F(y_lower) F(y_upper) F(y_decode) F(y_hex) F(bytes_has) F(byte_in) F(bytes_of) F(o_bytes_has) F(o_byte_in) F(o_bytes_of) \
    F(o_list_new) F(o_list_repeat) F(o_list_grow) F(o_pop) F(o_extend) F(o_new) F(o_drop) F(o_deep) F(o_mark) F(o_back) F(o_dict_new) F(o_dict_clear) F(o_dict_copy) F(o_dict_update) F(o_nd_find) F(o_nd_add_i) F(o_nd_add) F(o_nd_del_i) F(o_dict_del) F(o_set_new) F(o_set_add) F(o_set_has) F(o_set_del) F(o_set_next) F(o_rich) F(o_set_pop) F(o_set_len) F(o_frozen_new) F(o_fs_op) F(o_fs_cmp) F(o_fs_len) F(o_fs_least) F(o_fs_has) F(o_fs_next) F(o_fs_fill) F(o_pd_key) F(o_pd_get) F(o_pd_set) F(o_pd_next) F(o_pd_val) F(o_dict_keys) F(o_set_copy) F(o_box_int) F(o_box_float) F(o_box_bool) F(o_unbox_int) F(o_unbox_float) F(o_unbox_bool) F(o_tuple) F(o_take) F(o_view) F(enter) F(leave) F(code_at) F(traceback_at) F(obj_import) F(obj_import_from) F(obj_global) F(ordinary) F(made) F(made_end) F(list_gone) F(list_front) F(slice_at) F(cell_new) F(cell_get) F(cell_set) F(shared) F(obj_unpack_rest) F(pack) F(whole) F(named) F(stands) F(item_or) F(rest_resume) F(rest_call) F(lift) F(lend) F(mend) F(now) F(unstack) F(expect) F(exc_clear) F(gen_new) F(obj_sent) F(stale) F(gen_rest) F(gen_end) F(obj_yf) F(obj_yf_end) F(obj_op) F(obj_lin) F(obj_un) F(obj_cmp) F(obj_attr) F(obj_setattr) F(obj_item) F(obj_setitem) F(obj_slice) F(obj_len) F(rand_ok) F(obj_rand) F(obj_randf) F(obj_int) F(obj_float) F(obj_iter) F(obj_next) F(obj_unpack) \
    F(with_exit) F(with_enter) F(with_leave) F(call_kw) F(method_kw) F(call_star) F(star_part) F(gave_up) F(exc_catch) F(exc_handled) F(exc_handle) F(exc_match) F(exc_again) F(exc_same) F(exc_raise) F(char) F(chr) F(str_int) F(str_float) F(str_obj) F(repr) F(str_cat) F(str_eq) F(str_cmp) F(bytes_cmp) F(str_has) F(char_in) F(str_int_) F(str_float_) F(ord) \
    F(slice) F(sort_by) F(slice_two) F(set_two) F(set_part) F(set_slice) F(binop) F(rich) F(tuple_of) F(arr_make) F(unguess) F(gen_waits) F(epoch) F(stuck) F(given) F(class_attr) F(has_attr) F(contains) F(truth) F(format) F(extend) F(list_del) F(list_insert) F(list_find) F(list_count) F(find_int) F(find_float) F(sort) F(heap) F(to_list) F(reverse) \
    F(dict_new) F(dict_clear) F(dict_copy) F(dict_keys) F(nd_find) F(nd_add_i) F(nd_add) F(nd_del_i) F(dict_del) F(dict_update) F(pd_get) F(pd_set) F(gv_get) F(gv_set_i) F(gv_set_f) F(set_has_i) F(set_add_i) F(pd_next) F(pd_key) F(pd_val) F(key_error) F(key_error_i) \
    F(set_new) F(frozen_new) F(set_copy) F(fs_op) F(fs_cmp) F(fs_len) F(fs_least) F(fs_has) F(fs_next) F(fs_fill) F(set_add) F(set_has) F(set_del) F(set_next) F(set_len) F(rest_len) F(set_pop) F(new) F(bad_type) F(raise_text) F(refuse) F(refused) F(finish_op) F(isa) F(plain) F(mismatch) F(settle) F(resume) F(nested) F(unfit) F(defer) F(late) F(rank) F(tuple) F(concat) F(method) F(call) F(print) F(print_kw) F(math2) F(round_to) F(round)
