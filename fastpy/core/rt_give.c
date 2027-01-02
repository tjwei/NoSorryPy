/* What a call that ran without the GIL gives back: made of Python's own memory now, from the objects that the call has made for itself (with the GIL again).
   What was one object is one object again.  own_memo is empty at first and has what has been made so far. */
static Ro n_dict_new(i64,i64); static Ro c_list_new(i64,i64);
static PyObject*own_give(PyObject*o,int deep){ for(int i=0;i<own_tops;i++) if(own_top[i].copy==o) return Py_NewRef(own_top[i].of);      /* (an argument, which nobody has changed) */
    if(own_whole(o)) return NULL; int kind=own_kind(o); if(OWN_COUNT(o)<0) return Py_NewRef(PyUnicode_CheckExact(o)||PyBytes_CheckExact(o)?fixed_of(o):o); if(deep>200) return NULL;
    if(own_memo.n){ i64 k=own_slot(o); if(own_memo.at[k]) return Py_NewRef(own_memo.at[k+1]); } PyObject*c=NULL;
#define MADE(x) if(!(c=(x))) return NULL; if(own_note(o,c)) goto bad;
#define GIVE(to,from) { PyObject*v_=own_give(from,deep+1); if(!v_) goto bad; to=v_; }
    if(kind==TEXT){ i64 n=PyUnicode_GET_LENGTH(o); MADE(PyUnicode_New(n,PyUnicode_MAX_CHAR_VALUE(o))) memcpy(PyUnicode_DATA(c),PyUnicode_DATA(o),(size_t)(n*PyUnicode_KIND(o))); ((PyASCIIObject*)c)->hash=((PyASCIIObject*)o)->hash; }
    else if(kind==BYTE){ i64 z=PyBytes_GET_SIZE(o); PyObject*x=z?NULL:PyBytes_FromStringAndSize("x",1); /* (an empty one that is not the common one: as CPython makes it) */
        MADE(z?PyBytes_FromStringAndSize(PyBytes_AS_STRING(o),z):x?PyBytes_Type.tp_as_sequence->sq_repeat(x,0):NULL) Py_XDECREF(x); }
    else if(kind==LEAF){ if(PyFloat_CheckExact(o)) { MADE(PyFloat_FromDouble(PyFloat_AS_DOUBLE(o))) } else { Ri v=n_o_unbox_int(o); if(v.e) return NULL; MADE(PyLong_FromLongLong(v.v)) } }
    else if(kind==TUPLE){ i64 n=Py_SIZE(o); MADE(PyTuple_New(n)) for(i64 i=0;i<n;i++) GIVE(((PyTupleObject*)c)->ob_item[i],PyTuple_GET_ITEM(o,i)) }
    else if(kind==LIST&&own_plain(o)){ i64 n=Py_SIZE(o); MADE(PyList_New(n)) for(i64 i=0;i<n;i++) GIVE(((PyListObject*)c)->ob_item[i],((PyListObject*)o)->ob_item[i]) }
    else if(kind==LIST){ i64 n=Py_SIZE(o); Ro r=c_list_new(((NList*)o)->dt,n); if(r.e) return NULL; MADE(r.v) if(n) memcpy(((NList*)c)->data,((NList*)o)->data,(size_t)(n*own_size(o))); ((NList*)c)->n=n; }
    else if(kind==DICT&&PyDict_CheckExact(o)){ NDict*s=(NDict*)o; MADE(PyDict_New()) for(i64 i=0;i<s->nent;i++) if(s->ent[i].h!=NDEAD){ PyObject*k=own_give(s->ent[i].k.o,deep+1),*v=k?own_give(s->ent[i].v.o,deep+1):NULL; int e=!v||PyDict_SetItem(c,k,v); Py_XDECREF(k); Py_XDECREF(v); if(e) goto bad; } }
    else if(kind==DICT){ NDict*s=(NDict*)o,*d; Ro r=n_dict_new(s->kt,s->vt); if(r.e) return NULL; MADE(r.v) d=(NDict*)c; if(!s->idx) return c; NEnt*e=PyMem_Calloc((size_t)s->cap,sizeof(NEnt)); int32_t*x=PyMem_Malloc((size_t)(s->mask+1)*4); if(!e||!x){ PyMem_Free(e); PyMem_Free(x); goto bad; }
        memcpy(x,s->idx,(size_t)(s->mask+1)*4); d->ent=e; d->idx=x; d->mask=s->mask; d->cap=s->cap; d->used=s->used;
        for(i64 i=0;i<s->nent;i++){ NEnt v=s->ent[i]; if(v.h!=NDEAD){ PyObject*k=NULL; if(s->kt=='O') GIVE(k,v.k.o) if(s->vt=='O'){ PyObject*w=own_give(v.v.o,deep+1); if(!w){ Py_XDECREF(k); goto bad; } v.v.o=w; } if(k) v.k.o=k; } e[i]=v; d->nent=i+1; } }
    else if(kind==SET){ PySetObject*s=(PySetObject*)o,*d; int whole=Py_TYPE(o)==&PyFrozenSet_Type; MADE(whole?PyFrozenSet_New(NULL):PySet_New(NULL)) d=(PySetObject*)c; if(whole) d->hash=s->hash; else d->finger=s->finger; i64 n=s->mask+1; if(s->table!=s->smalltable){ setentry*t=PyMem_Calloc((size_t)n,sizeof(setentry)); if(!t) goto bad; d->table=t; d->mask=s->mask; }
        for(i64 i=0;i<n;i++){ setentry*e=&s->table[i]; if(!e->key) continue; if(e->hash==-1) d->table[i].key=Py_NewRef(_PySet_Dummy); else { GIVE(d->table[i].key,e->key) d->used++; } d->table[i].hash=e->hash; d->fill++; } }
    else if(kind==THING&&!((StructType*)Py_TYPE(o))->tintmask){ MADE(RT->struct_alloc(Py_TYPE(o))) cell*f=((StructObj*)o)->f,*g=((StructObj*)c)->f; u64 m=((StructType*)Py_TYPE(o))->objmask; for(i64 i=0;i<((StructType*)Py_TYPE(o))->nslots;i++) if(!(m>>i&1)) g[i]=f[i]; for(;m;m&=m-1){ int i=__builtin_ctzll(m); if(f[i].o) GIVE(g[i].o,f[i].o) } }
    return c;
bad: Py_DECREF(c); return NULL; }
#undef MADE
#undef GIVE
/* for tests: calls one of the functions above for the methods of str with copies of its arguments, or "give" which only gives back the copy -> (did it work?, result) */
#define TEXTS(F) F(isalpha) F(isdecimal) F(isdigit) F(isnumeric) F(isalnum) F(isspace) F(isprintable) F(isascii) F(isupper) F(islower) F(istitle) F(isidentifier) F(lower) F(upper) F(swapcase) F(title) F(capitalize) F(casefold) \
    F(find) F(rfind) F(index) F(rindex) F(count) F(startswith) F(endswith) F(removeprefix) F(removesuffix) F(strip) F(lstrip) F(rstrip) F(split) F(rsplit) F(splitlines) F(partition) F(rpartition) F(replace) F(ljust) F(rjust) F(center) F(zfill) F(join) F(encode)
#define BYTE_TEXTS(F) F(find) F(rfind) F(index) F(rindex) F(count) F(startswith) F(endswith) F(strip) F(lstrip) F(rstrip) F(split) F(rsplit) F(replace) F(join) F(lower) F(upper) F(decode) F(hex)
static void own_end(void);
static PyObject*text_call(PyObject*_,PyObject*const*a,Py_ssize_t n){ const char*name=PyUnicode_AsUTF8(a[0]); PyObject*x[8]; if(!name||n>8) return NULL; n--; Ro r=BAD(Ro); int ok=1; own_memo.site=0; int was=gil_always; gil_always=1; for(i64 i=0;i<n;i++) if(!(x[i]=a[i+1]==Py_None?Py_None:own_copy(a[i+1],0))) ok=0; gil_always=was;
    if(!ok){ own_end(); PyErr_SetString(PyExc_TypeError,"no copy"); return NULL; }
#define F(m) if(!strcmp(name,#m)) r=n_s_##m(n,x); else
    TEXTS(F) if(!strcmp(name,"give")) r=(Ro){0,x[0]}; else if(!strcmp(name,"repr")) r=n_o_repr(x[0]); else if(!strcmp(name,"cat")){ own_keep(x[0]); r=n_o_str_cat(x[0],x[1]); for(int i=0;i<3&&!r.e;i++) r=n_o_str_cat(r.v,x[1]); } else if(!strcmp(name,"format")) r=n_o_format(x[0],x[1]); else if(!strcmp(name,"add")) r=n_o_binop(0,x[0],x[1]); else if(!strcmp(name,"percent")) r=n_o_binop(3,x[0],x[1]); else if(!strcmp(name,"mul")) r=n_o_binop(2,x[0],x[1]);
    else if(!strcmp(name,"int")){ Ri v=n_o_str_int_(x[0],n_o_unbox_int(x[1]).v); r=v.e?BAD(Ro):n_o_box_int(v.v); } else if(!strcmp(name,"float")){ Rf v=n_o_str_float_(x[0]); r=v.e?BAD(Ro):n_o_box_float(v.v); } else if(!strcmp(name,"cmp")) r=n_o_box_int(n_o_str_cmp(x[0],x[1]));
    else if(!strcmp(name,"sort")){ r=(Ro){0,x[0]}; r.e=n_o_sort(x[0],x[1]==Py_True); } else if(!strcmp(name,"has")) r=(Ro){0,n_o_str_has(x[0],x[1]).v?Py_True:Py_False};
    else if(!strcmp(name,"slice")){ i64 g=0,v[3]={0,0,1}; for(int i=0;i<3;i++) if(x[i+1]!=Py_False){ g|=1<<i; v[i]=n_o_unbox_int(x[i+1]).v; } r=n_o_slice(x[0],v[0],v[1],v[2],g); }
#undef F
#define F(m) if(!strcmp(name,"y_"#m)) r=n_y_##m(n,x); else
    BYTE_TEXTS(F) if(!strcmp(name,"y_has")) r=n_o_box_int(n_o_bytes_has(x[0],x[1]).v); else if(!strcmp(name,"y_in")){ Rb v=n_o_byte_in(x[0],n_o_unbox_int(x[1]).v); r=v.e?BAD(Ro):n_o_box_int(v.v); } else if(!strcmp(name,"y_of")){ Ro l=n_o_list_new('i',0); for(i64 i=0;i<Py_SIZE(x[0])&&!l.e;i++) if(i==*own_cap(l.v)&&n_o_list_grow(l.v)) l.e=1; else { ((i64*)*own_data(l.v))[i]=n_o_unbox_int(((PyObject**)*own_data(x[0]))[i]).v; ((PyVarObject*)l.v)->ob_size=i+1; } r=l.e?l:n_o_bytes_of(l.v); }
#undef F
    PyObject*g=NULL; own_forget(); if(!r.e){ g=own_give(r.v,0); own_forget(); if(!g&&!PyErr_Occurred()) PyErr_SetString(PyExc_TypeError,"not given"); } own_end(); if(!r.e&&!g) return NULL; return g?Py_BuildValue("(ON)",Py_True,g):Py_BuildValue("(OO)",Py_False,Py_None); }
