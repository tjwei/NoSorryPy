/* Lists and objects that a call makes for itself while it runs without the GIL (free.py, theorems/threads.py).  They look like any other to compiled code, but
   no other thread ever sees them, not even the garbage collector of Python, which does not know them; and they have memory of their own, because that of Python needs the GIL.
   All of a call are in a list, and when it is over, or has failed, whatever is left goes away at once. */
/* (found without a call: there are only a few hundred bytes of them) */
#define THREAD __thread __attribute__((tls_model("initial-exec")))
typedef struct Own { struct Own*next,*prev; } Own;
#define OWN_COUNT(o) (*(int32_t*)(o))
#define OWN_BIAS (1<<28)                             /* (BIAS of rt_obj.c) */
static THREAD Own own_all; static i64 own_left; static THREAD i64 own_now;      /* how many there are now; own_left: how many were not freed when their call was over, for tests */
#define OWN(o) ((Own*)(o)-1)
#define OBJ(w) ((PyObject*)((Own*)(w)+1))
/* clear: so many bytes are 0 at first */
static PyObject*own_raw_make(size_t z,size_t clear,PyTypeObject*t){ Own*w=malloc(sizeof*w+z); if(!w) return NULL; memset(w,0,sizeof*w+clear); if(!own_all.next) own_all.next=own_all.prev=&own_all;
    w->next=own_all.next; w->prev=&own_all; w->next->prev=w; own_all.next=w; own_now++; PyObject*o=OBJ(w); OWN_COUNT(o)=1; ((PyObject*)o)->ob_type=t; return o; }
static PyObject*own_make(size_t z,PyTypeObject*t){ return own_raw_make(z,z,t); }
/* Numbers in objects: cut from larger pieces, which go away when the call is over; what one leaves is used again at once.  They are in no list and not counted in own_now */
typedef struct Piece { struct Piece*next; i64 size; } Piece;
#define NUM ((sizeof(PyLongObject)+2*sizeof(digit)+7)&~7ul)
static THREAD Piece*num_pieces; static THREAD void**num_spare; static THREAD char*num_at,*num_end; static THREAD i64 num_many;
static int num_more(void){ i64 n=num_many?num_many<4096?2*num_many:num_many:32; Piece*p=malloc(sizeof*p+(size_t)n*NUM); if(!p) return 1; p->next=num_pieces; num_pieces=p; num_many=n; num_at=(char*)(p+1); num_end=num_at+(size_t)n*NUM; return 0; }
static inline PyObject*own_num(PyTypeObject*t){ PyObject*o=(PyObject*)num_spare; if(o) num_spare=*num_spare; else { if(num_at==num_end&&num_more()) return NULL; o=(PyObject*)num_at; num_at+=NUM; } memset(o,0,sizeof*o); OWN_COUNT(o)=1; o->ob_type=t; return o; }
static inline void own_num_free(PyObject*o){ *(void**)o=num_spare; num_spare=(void**)o; }
static void own_num_end(void){ while(num_pieces){ Piece*p=num_pieces; num_pieces=p->next; free(p); } num_spare=NULL; num_at=num_end=NULL; num_many=0; }
/* Objects that have no other memory than their own, tuples and those of native classes: the same, by size.  What one leaves is for the next one of that size */
enum { CELL=16, CELLS=32 };
/* (compiled code takes from here itself, be_llvm.py: cells_at is how far it is from the address of the thread, and that is the same for all threads) */
static THREAD struct { char*at,*end; u64 low,size; i64 any; void**spare[CELLS+1]; } cells; static i64 cells_at;      /* low, size: of the stack, see n_o_deep */
static THREAD Piece*cell_kept;       /* pieces that a part has left (n_o_back); cells.any: is there something in cells.spare? */
static THREAD Piece*cell_pieces; static THREAD i64 cell_many;
static __attribute__((noinline)) int cell_more(size_t z){ i64 n=cell_many?cell_many<262144?2*cell_many:cell_many:2048; Piece*p=cell_kept; if(p){ cell_kept=p->next; n=p->size; } else if((p=malloc(sizeof*p+(size_t)n))) cell_many=p->size=n; else return 1; p->next=cell_pieces; cell_pieces=p; cells.at=(char*)(p+1); cells.end=cells.at+n; return 0; }
static inline PyObject*own_cell(size_t z,PyTypeObject*t){ size_t k=(z+CELL-1)/CELL; if(UNLIKELY(k>CELLS)) return own_make(z,t); PyObject*o=(PyObject*)cells.spare[k]; z=k*CELL;
    if(LIKELY(o!=NULL)) cells.spare[k]=*(void***)o; else { if(UNLIKELY((size_t)(cells.end-cells.at)<z)&&cell_more(z)) return NULL; o=(PyObject*)cells.at; cells.at+=z; } for(size_t i=0;i<z;i+=CELL) memset((char*)o+i,0,CELL); OWN_COUNT(o)=1; o->ob_type=t; return o; }
static inline int cell_free(PyObject*o,size_t z){ size_t k=(z+CELL-1)/CELL; if(UNLIKELY(k>CELLS)) return 0; *(void***)o=cells.spare[k]; cells.spare[k]=(void**)o; cells.any=1; return 1; }
/* Short strings and bytes as well: those of up to LITTLE bytes, and how long one is tells which it is.  (z: with the head h and the 0 at the end) */
enum { LITTLE=128 };
static inline PyObject*own_line(size_t z,size_t h,PyTypeObject*t){ return z<=LITTLE?own_cell(z,t):own_raw_make(z,h,t); }
static inline size_t text_size(PyObject*o){ return (PyUnicode_IS_ASCII(o)?sizeof(PyASCIIObject):sizeof(PyCompactUnicodeObject))+(size_t)(PyUnicode_GET_LENGTH(o)+1)*(size_t)PyUnicode_KIND(o); }
static inline size_t line_size(PyObject*o){ return PyUnicode_Check(o)?text_size(o):offsetof(PyBytesObject,ob_sval)+(size_t)PyBytes_GET_SIZE(o)+1; }
static void pieces_end(Piece**at){ while(*at){ Piece*p=*at; *at=p->next; free(p); } }
static THREAD struct Mark*own_mark;
static void cell_end_all(void){ pieces_end(&cell_pieces); pieces_end(&cell_kept); if(cells.any) memset(cells.spare,0,sizeof cells.spare); cells.any=0; cells.at=cells.end=NULL; cell_many=0; own_mark=NULL; }
static inline int own_plain(PyObject*l){ return Py_TYPE(l)==&PyList_Type; }
static inline i64 own_size(PyObject*l){ return own_plain(l)||((NList*)l)->dt!='?'?8:1; }
static inline void**own_data(PyObject*l){ return own_plain(l)?(void**)&((PyListObject*)l)->ob_item:&((NList*)l)->data; }
static inline i64*own_cap(PyObject*l){ return own_plain(l)?(i64*)&((PyListObject*)l)->allocated:(i64*)&((NList*)l)->cap; }
static inline int own_list(PyObject*o){ PyTypeObject*t=Py_TYPE(o); return t==&PyList_Type||t==RT->nlist['i']||t==RT->nlist['d']||t==RT->nlist['?']; }
/* A dict that compiled code knows as one of Python (dict[str, list[int]] ...: objects as keys and as values) is a table of ours here, with Python's type: only own_copy and own_give see the two kinds */
static int own_dict(PyTypeObject*t){ if(t==&PyDict_Type) return 1; for(const char*k="iO";*k;k++) for(const char*v="iud?O";*v;v++) if(t==RT->ndict[(int)*k][(int)*v]&&!(*k=='O'&&*v=='O')) return 1; return 0; }
/* frozenset[int]: see rt_set.c */
static PyTypeObject Later;
#define PSET(o) ((PySetObject*)(o))
#define IS_LATER(o) (Py_TYPE(o)==&Later)
#define L_LEFT(o) (PSET(o)->smalltable[0].key)       /* the operands, the operator, and how many Laters are below */
#define L_RIGHT(o) (PSET(o)->smalltable[1].key)
#define L_OP(o) (PSET(o)->smalltable[0].hash)
#define L_DEPTH(o) (PSET(o)->smalltable[1].hash)
enum { LATER_DEPTH=24, LATER_POOL=256 };
static __attribute__((noinline)) int fs_scan(PyObject*o,u64*m){ PySetObject*s=PSET(o); if(!s->used){ *m=0; return 1; }
    if(s->finger) return 0; u64 v=0; if(s->used<=64) for(Py_ssize_t i=0;i<=s->mask;i++){ PyObject*k=s->table[i].key; if(!k||s->table[i].hash==-1) continue;
        if(!PyLong_CheckExact(k)||!_PyLong_IsCompact((PyLongObject*)k)) goto other; i64 x=_PyLong_CompactValue((PyLongObject*)k); if((u64)x>63) goto other; v|=1ull<<x; }
    if(__builtin_popcountll(v)==s->used){ s->finger=(Py_ssize_t)v; *m=v; return 1; }
other: s->finger=s->used==1?3:1; return 0; }
static inline int fs_mask(PyObject*o,u64*m){ u64 f=(u64)PSET(o)->finger; if(IS_LATER(o)||f&&__builtin_popcountll(f)==PSET(o)->used){ *m=f; return 1; } return fs_scan(o,m); }
static i64 n_fs_len(PyObject*o); static Rb n_fs_cmp(PyObject*a,PyObject*b,i64 op); static Ri n_fs_least(PyObject*o,i64 max);
enum { LIST, TUPLE, LEAF, TEXT, BYTE, SET, DICT, THING, LATER, OTHER };  /* LEAF: a number in an object */
static int own_kind(PyObject*o){ PyTypeObject*t=Py_TYPE(o); return t==&PyUnicode_Type?TEXT:t==&PyBytes_Type?BYTE:own_list(o)?LIST:t==&PyTuple_Type?TUPLE:t==&PyLong_Type||t==&PyFloat_Type||t==&PyBool_Type?LEAF:t==&PySet_Type||t==&PyFrozenSet_Type?SET:t==&Later?LATER:Py_TYPE(t)==RT->structmeta?THING:own_dict(t)?DICT:OTHER; }
static void own_free(PyObject*o){ int k=own_kind(o); if(k==THING&&cell_free(o,(size_t)Py_TYPE(o)->tp_basicsize)) return; if(k==TUPLE&&cell_free(o,sizeof(PyTupleObject)+(size_t)Py_SIZE(o)*sizeof(PyObject*))) return; if(k==LEAF){ own_num_free(o); return; } if(k==TEXT||k==BYTE){ size_t z=line_size(o); if(z<=LITTLE&&cell_free(o,z)) return; } Own*w=OWN(o); if(k==LIST) free(*own_data(o)); else if(k==DICT){ free(((NDict*)o)->idx); free(((NDict*)o)->ent); } else if(k==SET&&((PySetObject*)o)->table!=((PySetObject*)o)->smalltable) free(((PySetObject*)o)->table); w->prev->next=w->next; w->next->prev=w->prev; own_now--; free(w); }
/* Copies of what the call is given (theorems/library/threads.lean, copied): made while this thread has the GIL, and only read.  What was one object is one object again. */
typedef struct Raw { struct Raw*next; i64 pad[7]; } Raw;
static THREAD Raw*own_raw; static THREAD struct { PyObject**at; i64 n,cap,cost,site; PyTypeObject*known; } own_memo;
static i64 own_gone;                                  /* stands where an item of a set was taken out */
static int gil_always; static int gil_dear(i64 site,i64 ns); static Ro n_o_list_new(i64 kind,i64 cap);
static i64 own_slot(PyObject*o){ u64 h=((uintptr_t)o>>4)*0x9E3779B97F4A7C15ull; i64 m=own_memo.cap-1,i=(i64)(h>>20)&m; while(own_memo.at[2*i]&&own_memo.at[2*i]!=o) i=(i+1)&m; return 2*i; }
static int own_note(PyObject*o,PyObject*c){ if(2*own_memo.n>=own_memo.cap){ PyObject**old=own_memo.at; i64 z=own_memo.cap; own_memo.cap=z?2*z:16;
        if(!(own_memo.at=calloc((size_t)own_memo.cap,2*sizeof(PyObject*)))){ own_memo.at=old; own_memo.cap=z; return 1; }
        for(i64 i=0;i<z;i++) if(old[2*i]){ i64 k=own_slot(old[2*i]); own_memo.at[k]=old[2*i]; own_memo.at[k+1]=old[2*i+1]; } free(old); }
    i64 k=own_slot(o); own_memo.at[k]=o; own_memo.at[k+1]=c; own_memo.n++; return 0; }
static void own_forget(void){ free(own_memo.at); own_memo.at=NULL; own_memo.n=own_memo.cap=own_memo.cost=0; own_memo.known=NULL; }
static int own_pay(i64 ns){ own_memo.cost+=ns; return gil_dear(own_memo.site,own_memo.cost); }
static int own_class(PyTypeObject*t){ if(t==own_memo.known) return 1; if(Py_TYPE(t)!=RT->structmeta||((StructType*)t)->tintmask||!t->tp_dict) return 0;      /* (not a class that Python has made below one of ours) */
    PyObject*k=PyUnicode_InternFromString("__fp_fields__"); int r=k?PyDict_Contains(t->tp_dict,k):-1; Py_XDECREF(k); if(r<0) PyErr_Clear(); if(r==1) own_memo.known=t; return r==1; }
/* -> the copy, which the lists and objects that hold it share; NULL: it is none of ours, or too much */
static int own_tables(NDict*c,NDict*d); static Ro n_o_dict_new(i64,i64); static NEnt*own_insert(NDict*,u64); static Py_hash_t own_hash(PyObject*); static int own_digits(PyObject*c,PyObject*o);
static PyObject*own_str_copy(PyObject*o); static PyObject*own_bytes_copy(PyObject*o); static _Bool n_str_eq(PyObject*,PyObject*); static i64 n_bytes_cmp(PyObject*,PyObject*);
static PyObject*own_copy(PyObject*o,int deep){ if(OWN_COUNT(o)<0) return o==Py_None||own_kind(o)==LEAF||((own_kind(o)==TEXT||own_kind(o)==BYTE||(own_kind(o)==TUPLE&&!Py_SIZE(o)))&&PyObject_Hash(o)!=-1)?o:NULL;       /* (small numbers, True, False, () and some strings are never counted nor freed; the hash is made here, as nobody may write it later) */
    if(own_memo.n){ i64 k=own_slot(o); if(own_memo.at[k]){ PyObject*c=own_memo.at[k+1]; OWN_COUNT(c)++; return c; } }
    if(deep>32) return NULL; PyObject*c; int kind=own_kind(o);
    if(kind==LIST){ i64 n=Py_SIZE(o),z=own_size(o); int plain=own_plain(o); if(own_pay(40+(plain?8*n:n*z/8))) return NULL;
        Ro r=n_o_list_new(plain?'O':((NList*)o)->dt,n); c=r.v; if(r.e||own_note(o,c)) return NULL;
        if(!plain){ if(n) memcpy(*own_data(c),*own_data(o),(size_t)(n*z)); ((PyVarObject*)c)->ob_size=n; }
        else for(i64 i=0;i<n;i++){ PyObject*v=own_copy(((PyListObject*)o)->ob_item[i],deep+1); if(!v) return NULL; ((PyObject**)*own_data(c))[i]=v; ((PyVarObject*)c)->ob_size=i+1; } }
    else if(kind==LEAF){ int flt=PyFloat_CheckExact(o); i64 z=flt?0:(i64)_PyLong_DigitCount((PyLongObject*)o); if(own_pay(30)||z>3||!(c=own_num(Py_TYPE(o)))) return NULL;
        if(flt) ((PyFloatObject*)c)->ob_fval=((PyFloatObject*)o)->ob_fval; else if(own_digits(c,o)) return NULL; }
    else if(kind==TEXT){ if(own_pay(40+PyUnicode_GET_LENGTH(o)*PyUnicode_KIND(o)/10)||!(c=own_str_copy(o))) return NULL; if(OWN_COUNT(c)<0) return c; if(own_note(o,c)) return NULL; }
    else if(kind==BYTE){ if(own_pay(40+PyBytes_GET_SIZE(o)/10)||!(c=own_bytes_copy(o))) return NULL; if(OWN_COUNT(c)<0) return c; if(own_note(o,c)) return NULL; }
    else if(kind==TUPLE){ i64 n=Py_SIZE(o); if(own_pay(40)||!(c=own_cell(sizeof(PyTupleObject)+(size_t)n*sizeof(PyObject*),&PyTuple_Type))) return NULL; ((PyTupleObject*)c)->ob_hash=-1; if(own_note(o,c)) return NULL;
        for(i64 i=0;i<n;i++){ PyObject*v=own_copy(PyTuple_GET_ITEM(o,i),deep+1); if(!v) return NULL; PyTuple_SET_ITEM(c,i,v); ((PyVarObject*)c)->ob_size=i+1; } }
    else if(kind==DICT&&PyDict_CheckExact(o)){ i64 n=PyDict_GET_SIZE(o); if(own_pay(60+n*40)) return NULL; Ro r=n_o_dict_new('O','O'); c=r.v; if(r.e||own_note(o,c)) return NULL;
        Py_ssize_t i=0; PyObject*k,*v; while(PyDict_Next(o,&i,&k,&v)){ PyObject*a=own_copy(k,deep+1),*b=a?own_copy(v,deep+1):NULL; Py_hash_t h; if(!b||(h=own_hash(a))==-1) return NULL; NEnt*e=own_insert((NDict*)c,hash_obj(h)); if(!e) return NULL; e->k.o=a; e->v.o=b; } }
    else if(kind==DICT){ NDict*d=(NDict*)o,*e; if(own_pay(60+d->cap*6)||!(c=own_make(sizeof(NDict),Py_TYPE(o)))||own_note(o,c)) return NULL; e=(NDict*)c; if(own_tables(e,d)) return NULL;
        for(i64 i=0;i<d->nent;i++) if(d->ent[i].h!=NDEAD){ if(d->kt=='O'&&!(e->ent[i].k.o=own_copy(d->ent[i].k.o,deep+1))) return NULL; if(d->vt=='O'&&!(e->ent[i].v.o=own_copy(d->ent[i].v.o,deep+1))) return NULL; } }
    else if(kind==SET){ PySetObject*s=(PySetObject*)o,*t; i64 n=s->mask+1; if(own_pay(60+n*3)||!(c=own_make(sizeof(PySetObject),Py_TYPE(o)))) return NULL; t=(PySetObject*)c; t->hash=-1; t->table=t->smalltable;
        if(n>PySet_MINSIZE&&!(t->table=calloc((size_t)n,sizeof(setentry)))){ t->table=t->smalltable; return NULL; } t->mask=s->mask; t->fill=s->fill; t->used=s->used; if(own_note(o,c)) return NULL;
        for(i64 i=0;i<n;i++){ t->table[i].hash=s->table[i].hash; if(s->table[i].key&&!(t->table[i].key=s->table[i].hash==-1?(PyObject*)&own_gone:own_copy(s->table[i].key,deep+1))) return NULL; } }
    else if(kind!=THING) return NULL;
    else { PyTypeObject*t=Py_TYPE(o); if(!own_class(t)||own_pay(60)) return NULL; if(!(c=own_cell((size_t)t->tp_basicsize,t))||own_note(o,c)) return NULL;
        cell*f=((StructObj*)o)->f,*g=((StructObj*)c)->f; u64 m=((StructType*)t)->objmask; for(i64 i=0;i<((StructType*)t)->nslots;i++) if(!(m>>i&1)) g[i]=f[i];
        for(;m;m&=m-1){ int i=__builtin_ctzll(m); if(f[i].o&&!(g[i].o=own_copy(f[i].o,deep+1))) return NULL; } }
    OWN_COUNT(c)++; return c; }                        /* (one more than there are, so that it stays until own_end) */
enum { TOPS=32 };
/* The arguments themselves, until own_end.  (Not in the thread's own memory: glibc has about 1600 bytes of that for all libraries that are loaded later, and a second fastpy
   in the process, as when it compiles itself, needs the same again.) */
static THREAD struct Top { PyObject*of,*copy; }*own_top; static THREAD int own_tops;
static Ro n_o_take(PyObject*o,i64 site){ own_memo.site=site; PyObject*c=own_tops<TOPS&&(own_top||(own_top=malloc(TOPS*sizeof*own_top)))?own_copy(o,0):NULL; if(c){ own_top[own_tops].of=o; own_top[own_tops++].copy=c; } return (Ro){!c,c}; }
/* The same for a buffer: a record like that of buf_get, with the items behind it.  What nobody can change needs no copy. */
static Ro n_o_view(PyObject*p,i64 site){ BufRec*r=(BufRec*)p; Py_buffer*v=&r->v; if(v->obj&&PyBytes_CheckExact(v->obj)) return (Ro){0,p};
    own_memo.site=site; if(own_pay(100+v->len/8)) return BAD(Ro);
    Raw*w=malloc(sizeof*w+((sizeof*r+63)&~63ul)+(size_t)v->len); if(!w) return BAD(Ro); w->next=own_raw; own_raw=w; own_now++;
    BufRec*q=(BufRec*)(w+1); *q=*r; q->data=(char*)q+((sizeof*r+63)&~63ul);
    if(PyBuffer_IsContiguous(v,'C')) memcpy(q->data,v->buf,(size_t)v->len); else if(PyBuffer_ToContiguous(q->data,v,v->len,'C')){ PyErr_Clear(); return BAD(Ro); }
    i64 dist=1; for(int k=v->ndim-1;k>=0;k--){ q->dims[v->ndim+k]=dist; dist*=r->dims[k]; } return (Ro){0,(PyObject*)q}; }
static void own_end(void){ own_forget(); own_tops=0; if(own_top){ free(own_top); own_top=NULL; } while(own_raw){ Raw*w=own_raw; own_raw=w->next; free(w); own_now--; } if(own_all.next) while(own_all.next!=&own_all) own_free(OBJ(own_all.next)); own_num_end(); cell_end_all(); if(own_now){ __atomic_fetch_add(&own_left,own_now,__ATOMIC_RELAXED); own_now=0; } }
static int own_room(PyObject*l,i64 cap){ if(cap<=*own_cap(l)) return 0; if((u64)cap>PY_SSIZE_T_MAX/8) return 1; void*d=realloc(*own_data(l),(size_t)(cap*own_size(l))); if(!d) return 1; *own_data(l)=d; *own_cap(l)=cap; return 0; }
static Ro n_o_list_new(i64 kind,i64 cap){ if(kind!='i'&&kind!='d'&&kind!='?'&&kind!='O') return BAD(Ro);
    PyObject*l=own_make(kind=='O'?sizeof(PyListObject):sizeof(NList),kind=='O'?&PyList_Type:RT->nlist[kind]); if(!l) return BAD(Ro); if(kind!='O') ((NList*)l)->dt=(char)kind;
    return own_room(l,cap)?BAD(Ro):(Ro){0,l}; }
static i64 n_o_list_grow(PyObject*l){ i64 c=*own_cap(l); return own_room(l,c<4?8:c+(c>>1)); }
static inline void own_keep(PyObject*o){ if(o&&OWN_COUNT(o)>=0) OWN_COUNT(o)++; }
static void own_items(PyObject**p,i64 n){ for(i64 i=0;i<n;i++) own_keep(p[i]); }
static Ro n_o_list_repeat(PyObject*l,i64 k){ i64 n=Py_SIZE(l),all; if(k<0) k=0; if(__builtin_mul_overflow(n,k,&all)) return BAD(Ro);
    Ro r=n_o_list_new(own_plain(l)?'O':((NList*)l)->dt,all); if(r.e||!all) return r; i64 z=own_size(l); char*from=*own_data(l),*to=*own_data(r.v);
    if(n==1&&z==8){ i64 x=*(i64*)from; for(i64 i=0;i<k;i++) ((i64*)to)[i]=x; } else if(n==1) memset(to,*from,(size_t)k); else for(i64 i=0;i<k;i++) memcpy(to+i*n*z,from,(size_t)(n*z));
    if(own_plain(l)) own_items((PyObject**)to,all); ((PyVarObject*)r.v)->ob_size=all; return r; }
static i64 n_o_extend(PyObject*l,PyObject*s){ i64 n=Py_SIZE(l),m=Py_SIZE(s),z=own_size(l); if(!own_list(s)||Py_TYPE(l)!=Py_TYPE(s)) return 1; if(n+m>*own_cap(l)&&own_room(l,n+m+((n+m)>>1))) return 1;
    if(!m) return 0; char*d=*own_data(l); memcpy(d+n*z,*own_data(s),(size_t)(m*z)); if(own_plain(l)) own_items((PyObject**)d+n,m); ((PyVarObject*)l)->ob_size=n+m; return 0; }
static Ri n_o_pop(PyObject*l){ i64 n=Py_SIZE(l); if(!n) return BAD(Ri); ((PyVarObject*)l)->ob_size=n-1; return (Ri){0,n-1}; }
static Ro n_o_new(PyTypeObject*t,i64 words){ PyObject*o=own_cell((size_t)t->tp_basicsize,t); return (Ro){!o,o}; }
static void own_empty(NDict*d);
/* gives up a reference; also to an object on the stack, whose count starts at OWN_BIAS */
static void own_gone_(PyObject*o,i64 c);
static inline void n_o_drop(PyObject*o){ if(!o||OWN_COUNT(o)<0) return; i64 c=--OWN_COUNT(o); if(UNLIKELY(!c||c==OWN_BIAS)) own_gone_(o,c); }
/* (what is in it goes as well, and what is in that: those that are too deep wait in own_later, as the stack has an end) */
enum { OWN_DEEP=200 }; static THREAD PyObject*own_later; static THREAD int own_level;
static inline void own_fields(PyObject*o,i64 c){ cell*f=((StructObj*)o)->f; for(u64 m=((StructType*)Py_TYPE(o))->objmask;m;m&=m-1){ cell*x=f+__builtin_ctzll(m); PyObject*v=x->o; if(c) x->o=NULL; n_o_drop(v); } }
static void own_gone_(PyObject*o,i64 c){ PyTypeObject*t=Py_TYPE(o); if(t==&PyLong_Type||t==&PyFloat_Type){ if(!c) own_num_free(o); return; }
    if(own_level>=OWN_DEEP&&!c){ *(PyObject**)o=own_later; own_later=o; return; }      /* (its count is 0, and the place of that is free) */
    own_level++;
    if(Py_TYPE(t)==RT->structmeta){ own_fields(o,c); if(!c&&!cell_free(o,(size_t)t->tp_basicsize)) own_free(o); goto end; }
    int k=own_kind(o); if(k==LIST){ if(own_plain(o)){ PyObject**p=*own_data(o); for(i64 i=Py_SIZE(o);i--;) n_o_drop(p[i]); } }
    else if(k==TUPLE) for(i64 i=Py_SIZE(o);i--;) n_o_drop(PyTuple_GET_ITEM(o,i));
    else if(k==DICT) own_empty((NDict*)o);
    else if(k==LATER){ n_o_drop(L_LEFT(o)); n_o_drop(L_RIGHT(o)); }
    else if(k==SET){ PySetObject*s=(PySetObject*)o; for(i64 i=0;i<=s->mask;i++) if(s->table[i].key&&s->table[i].hash!=-1) n_o_drop(s->table[i].key); }
    if(!c) own_free(o);
end: if(own_level==1) while(own_later){ o=own_later; own_later=*(PyObject**)o; *(i64*)o=0; own_gone_(o,0); }
    own_level--; }

/* Numbers in objects, and tuples of them */
static int own_digits(PyObject*c,PyObject*o){ PyLongObject*a=(PyLongObject*)c,*b=(PyLongObject*)o; a->long_value.lv_tag=b->long_value.lv_tag; memcpy(a->long_value.ob_digit,b->long_value.ob_digit,(size_t)_PyLong_DigitCount(b)*sizeof(digit)); return 0; }
static Ro n_o_box_int(i64 v){ u64 k=(u64)v-(u64)LEAST; if(LIKELY(k<smalls)) return (Ro){0,small[k]}; PyObject*o=own_num(&PyLong_Type); if(!o) return BAD(Ro);
    u64 u=v<0?-(u64)v:(u64)v; int n=0; digit*d=((PyLongObject*)o)->long_value.ob_digit; while(u){ d[n++]=(digit)(u&PyLong_MASK); u>>=PyLong_SHIFT; } _PyLong_SetSignAndDigitCount((PyLongObject*)o,v<0?-1:v>0,n); return (Ro){0,o}; }
static Ro n_o_box_float(f64 v){ PyObject*o=own_num(&PyFloat_Type); if(o) ((PyFloatObject*)o)->ob_fval=v; return (Ro){!o,o}; }
static PyObject*n_o_box_bool(i64 v){ return v?Py_True:Py_False; }
static Ri n_o_unbox_int(PyObject*o){ if(!PyLong_CheckExact(o)) return BAD(Ri); if(PyUnstable_Long_IsCompact((PyLongObject*)o)) return (Ri){0,PyUnstable_Long_CompactValue((PyLongObject*)o)}; int ov; i64 v=PyLong_AsLongLongAndOverflow(o,&ov); return ov?BAD(Ri):(Ri){0,v}; }
static Rf n_o_unbox_float(PyObject*o){ return PyFloat_CheckExact(o)?(Rf){0,PyFloat_AS_DOUBLE(o)}:BAD(Rf); }
static Ri n_o_unbox_bool(PyObject*o){ return PyBool_Check(o)?(Ri){0,o==Py_True}:BAD(Ri); }
static Ro n_o_tuple(i64 n,PyObject**a){ PyObject*t=own_cell(sizeof(PyTupleObject)+(size_t)n*sizeof(PyObject*),&PyTuple_Type); if(!t) return BAD(Ro); ((PyTupleObject*)t)->ob_hash=-1; ((PyVarObject*)t)->ob_size=n;
    for(i64 i=0;i<n;i++){ own_keep(a[i]); PyTuple_SET_ITEM(t,i,a[i]); } return (Ro){0,t}; }
/* The hash that Python gives.  Its own function for tuples looks at the state of the thread, which there is only with the GIL (since 3.14.11), so that this is done here (Objects/tupleobject.c) */
static Py_hash_t own_hash_(PyObject*o);
/* A frozenset (Objects/setobject.c, frozenset_hash_impl); also a set, as `s in d` asks for the frozenset with the same items */
static Py_hash_t own_set_hash(PySetObject*s){ if(s->hash!=-1) return s->hash;
#define MIX(h) ((((u64)(h)^89869747UL)^((u64)(h)<<16))*3644798167UL)
    u64 h=0; for(i64 i=0;i<=s->mask;i++) if(s->table[i].key&&s->table[i].hash!=-1) h^=MIX(s->table[i].hash); h^=((u64)s->used+1)*1927868237UL; h^=(h>>11)^(h>>25); h=h*69069U+907133923UL; if(h==(u64)-1) h=590923713UL;
#undef MIX
    if(Py_TYPE(s)==&PyFrozenSet_Type) s->hash=(Py_hash_t)h; return (Py_hash_t)h; }
static int own_below(PyObject*s,PyObject*o);
static inline Py_hash_t own_hash(PyObject*o){ if(PyLong_CheckExact(o)&&PyUnstable_Long_IsCompact((PyLongObject*)o)){ Py_hash_t h=PyUnstable_Long_CompactValue((PyLongObject*)o); return h==-1?-2:h; } return own_hash_(o); }
static Py_hash_t own_hash_(PyObject*o){ if(PyUnicode_CheckExact(o)){ PyASCIIObject*s=(PyASCIIObject*)o; return s->hash!=-1?s->hash:(s->hash=Py_HashBuffer(PyUnicode_DATA(o),s->length*PyUnicode_KIND(o))); } if(PyBytes_CheckExact(o)){ PyBytesObject*s=(PyBytesObject*)o; return s->ob_shash!=-1?s->ob_shash:(s->ob_shash=Py_HashBuffer(s->ob_sval,Py_SIZE(o))); } if(own_kind(o)==SET) return own_set_hash((PySetObject*)o); if(!PyTuple_CheckExact(o)) return Py_TYPE(o)->tp_hash(o); PyTupleObject*t=(PyTupleObject*)o; if(t->ob_hash!=-1) return t->ob_hash;
    u64 a=2870177450012600261ull; for(i64 i=0;i<Py_SIZE(o);i++){ a+=(u64)own_hash(PyTuple_GET_ITEM(o,i))*14029467366897019727ull; a=a<<31|a>>33; a*=11400714785074694791ull; }
    a+=(u64)Py_SIZE(o)^(2870177450012600261ull^3527539ull); return t->ob_hash=a==-1ull?1546275796:(Py_hash_t)a; }
/* 1, 0, or -1: only Python knows.  (PyObject_RichCompare needs the GIL.) */
static int own_same(PyObject*a,PyObject*b){ if(a==b) return 1; if(Py_TYPE(a)!=Py_TYPE(b)) return a==Py_None||b==Py_None?0:-1;
    if(PyLong_CheckExact(a)){ PyLongObject*x=(PyLongObject*)a,*y=(PyLongObject*)b; return x->long_value.lv_tag==y->long_value.lv_tag&&!memcmp(x->long_value.ob_digit,y->long_value.ob_digit,(size_t)_PyLong_DigitCount(x)*sizeof(digit)); }
    if(PyUnicode_CheckExact(a)) return n_str_eq(a,b); if(PyBytes_CheckExact(a)) return !n_bytes_cmp(a,b);
    if(PyFloat_CheckExact(a)) return PyFloat_AS_DOUBLE(a)==PyFloat_AS_DOUBLE(b); if(PyBool_Check(a)) return 0; if(Py_TYPE(a)==&PyFrozenSet_Type) return ((PySetObject*)a)->used!=((PySetObject*)b)->used||own_set_hash((PySetObject*)a)!=own_set_hash((PySetObject*)b)?0:own_below(a,b); if(!PyTuple_CheckExact(a)) return -1;
    if(Py_SIZE(a)!=Py_SIZE(b)) return 0; for(i64 i=0;i<Py_SIZE(a);i++){ int r=own_same(PyTuple_GET_ITEM(a,i),PyTuple_GET_ITEM(b,i)); if(r!=1) return r; } return 1; }
/* dicts with native storage: as in _rt.c */
static int own_grow(NDict*d){ i64 z=8,sz=16,cap; while(z<3*d->used) z<<=1; cap=z*2/3;      /* (as in nd_grow) */
    while(sz<cap*2) sz<<=1; if(sz>INT32_MAX) return 1; int32_t*idx=malloc((size_t)sz*4); NEnt*ent=malloc((size_t)cap*sizeof(NEnt)); if(!idx||!ent){ free(idx); free(ent); return 1; }
    memset(idx,0xff,(size_t)sz*4); u64 mask=(u64)sz-1; i64 m=0; for(i64 i=0;i<d->nent;i++) if(d->ent[i].h!=NDEAD){ ent[m]=d->ent[i]; u64 j=ent[m].h&mask; while(idx[j]>=0) j=(j+1)&mask; idx[j]=(int32_t)m++; }
    free(d->idx); free(d->ent); d->idx=idx; d->ent=ent; d->nent=m; d->cap=cap; d->mask=mask; return 0; }
static NEnt*own_insert(NDict*d,u64 h){ return d->nent==d->cap&&own_grow(d)?NULL:nd_insert(RT,d,h); }
static int own_tables(NDict*c,NDict*d){ c->kt=d->kt; c->vt=d->vt; if(!d->idx) return 0; size_t b=(size_t)(d->mask+1)*4; c->idx=malloc(b); c->ent=calloc((size_t)d->cap,sizeof(NEnt)); if(!c->idx||!c->ent) return 1;
    memcpy(c->idx,d->idx,b); for(i64 i=0;i<d->nent;i++){ c->ent[i]=d->ent[i]; if(d->kt=='O') c->ent[i].k.o=NULL; if(d->vt=='O') c->ent[i].v.o=NULL; } c->mask=d->mask; c->cap=d->cap; c->nent=d->nent; c->used=d->used; return 0; }
static void own_empty(NDict*d){ NEnt*e=d->ent; i64 n=d->nent; free(d->idx); d->idx=NULL; d->ent=NULL; d->nent=d->cap=d->used=0; for(i64 i=0;i<n;i++) if(e[i].h!=NDEAD){ if(d->kt=='O') n_o_drop(e[i].k.o); if(d->vt=='O') n_o_drop(e[i].v.o); } free(e); }
static Ro n_o_dict_new(i64 k,i64 v){ PyObject*d=own_make(sizeof(NDict),k=='O'&&v=='O'?&PyDict_Type:RT->ndict[k][v]); if(!d) return BAD(Ro); ((NDict*)d)->kt=(char)k; ((NDict*)d)->vt=(char)v; return (Ro){0,d}; }
static i64 n_o_dict_clear(PyObject*d){ own_empty((NDict*)d); return 0; }
static Ro n_o_dict_copy(PyObject*o){ NDict*d=(NDict*)o; Ro r=n_o_dict_new(d->kt,d->vt); if(r.e) return r; NDict*c=(NDict*)r.v; if(own_tables(c,d)) return BAD(Ro);
    for(i64 i=0;i<d->nent;i++) if(d->ent[i].h!=NDEAD){ if(d->kt=='O') own_keep(c->ent[i].k.o=d->ent[i].k.o); if(d->vt=='O') own_keep(c->ent[i].v.o=d->ent[i].v.o); } return r; }
static Ro n_o_nd_find(PyObject*o,PyObject*k){ NDict*d=(NDict*)o; Py_hash_t h0=own_hash(k); if(h0==-1) return BAD(Ro); u64 h=hash_obj(h0); if(!d->idx) return (Ro){0,NULL};
    for(u64 i=h&d->mask;;i=(i+1)&d->mask){ int32_t e=d->idx[i]; if(e==-1) return (Ro){0,NULL}; if(e>=0&&d->ent[e].h==h){ int r=own_same(d->ent[e].k.o,k); if(r<0) return BAD(Ro); if(r) return (Ro){0,(PyObject*)&d->ent[e]}; } } }
static Ro n_o_nd_add_i(PyObject*d,i64 k){ NEnt*e=own_insert((NDict*)d,hash_i64(k)); if(!e) return BAD(Ro); e->k.i=k; e->v.i=0; return (Ro){0,(PyObject*)e}; }
static Ro n_o_nd_add(PyObject*d,PyObject*k){ NEnt*e=own_insert((NDict*)d,hash_obj(own_hash(k))); if(!e) return BAD(Ro); own_keep(k); e->k.o=k; e->v.i=0; return (Ro){0,(PyObject*)e}; }
static THREAD PyObject*own_key,*own_val;
static Ro n_o_pd_get(PyObject*d,PyObject*k){ Ro r=n_o_nd_find(d,k); return r.e||!r.v?r:(Ro){0,((NEnt*)r.v)->v.o}; }
static i64 n_o_pd_set(PyObject*d,PyObject*k,PyObject*v){ Ro r=n_o_nd_find(d,k); if(r.e) return 1; PyObject*old=r.v?((NEnt*)r.v)->v.o:NULL; if(!r.v&&(r=n_o_nd_add(d,k)).e) return 1; own_keep(v); ((NEnt*)r.v)->v.o=v; n_o_drop(old); return 0; }
static i64 n_o_pd_next(PyObject*o,i64 i){ NDict*d=(NDict*)o; for(;i<d->nent;i++) if(d->ent[i].h!=NDEAD){ own_key=d->ent[i].k.o; own_val=d->ent[i].v.o; return i+1; } return -1; }
static PyObject*n_o_pd_val(void){ return own_val; }
static Ro n_o_dict_keys(PyObject*d){ own_keep(d); return (Ro){0,d}; }
static i64 own_remove(NDict*d,NEnt*e){ if(!e) return 1; int32_t at=(int32_t)(e-d->ent); u64 i=e->h&d->mask; while(d->idx[i]!=at) i=(i+1)&d->mask; d->idx[i]=-2; NEnt old=*e; e->h=NDEAD; d->used--; if(d->kt=='O') n_o_drop(old.k.o); if(d->vt=='O') n_o_drop(old.v.o); return 0; }
static i64 n_o_nd_del_i(PyObject*d,i64 k){ return own_remove((NDict*)d,nd_find_i((NDict*)d,k,hash_i64(k))); }
static i64 n_o_dict_del(PyObject*d,PyObject*k){ if(((NDict*)d)->kt!='O'){ Ri v=n_o_unbox_int(k); return v.e||n_o_nd_del_i(d,v.v); } Ro r=n_o_nd_find(d,k); return r.e||own_remove((NDict*)d,(NEnt*)r.v); }
static i64 n_o_dict_update(PyObject*d,PyObject*s){ if(d==s) return 0; NDict*n=(NDict*)s; if(Py_TYPE(d)!=Py_TYPE(s)) return 1;
    for(i64 i=0;i<n->nent;i++) if(n->ent[i].h!=NDEAD){ NEnt*e=&n->ent[i]; Ro f=n->kt=='O'?n_o_nd_find(d,e->k.o):(Ro){0,(PyObject*)nd_find_i((NDict*)d,e->k.i,e->h)}; if(f.e) return 1;
        if(!f.v){ f=n->kt=='O'?n_o_nd_add(d,e->k.o):n_o_nd_add_i(d,e->k.i); if(f.e) return 1; }
        NEnt*t=(NEnt*)f.v; cell old=t->v; t->v=e->v; if(n->vt=='O'){ own_keep(e->v.o); n_o_drop(old.o); } } return 0; }
/* Sets: the table of Python's own, item for item, because the order in which a program sees them comes from it (Objects/setobject.c; own_set_test compares) */
static inline int own_is(PyObject*a,PyObject*b){ if(a==b) return 1; if(PyLong_CheckExact(a)&&PyLong_CheckExact(b)&&PyUnstable_Long_IsCompact((PyLongObject*)a)&&PyUnstable_Long_IsCompact((PyLongObject*)b)) return PyUnstable_Long_CompactValue((PyLongObject*)a)==PyUnstable_Long_CompactValue((PyLongObject*)b); return own_same(a,b); }
static inline setentry*own_look(PySetObject*s,PyObject*k,Py_hash_t h,int*bad){ u64 mask=(u64)s->mask,p=(u64)h,i=p&mask; setentry*left=NULL; *bad=0;      /* the item, or where it goes */
    for(;;){ setentry*e=&s->table[i]; int n=i+9<=mask?9:0; do{ if(!e->key&&!e->hash) return left?left:e; if(e->hash==h){ int r=own_is(e->key,k); if(r<0){ *bad=1; return NULL; } if(r) return e; } else if(e->hash==-1) left=e; e++; }while(n--); p>>=5; i=(i*5+1+p)&mask; } }
static int own_resize(PySetObject*s,i64 least){ i64 n=PySet_MINSIZE,old=s->mask; while(n<=least) n<<=1; setentry keep[PySet_MINSIZE],*from=s->table,*big=from==s->smalltable?NULL:from,*to;
    if(n==PySet_MINSIZE){ to=s->smalltable; if(to==from){ if(s->fill==s->used) return 0; memcpy(keep,from,sizeof keep); from=keep; } memset(to,0,sizeof keep); } else if(!(to=calloc((size_t)n,sizeof(setentry)))) return 1;
    s->mask=n-1; s->table=to; s->fill=s->used; u64 mask=(u64)n-1;
    for(setentry*e=from;e<=from+old;e++) if(e->key&&e->hash!=-1){ u64 p=(u64)e->hash,i=p&mask; setentry*t; for(;;){ t=&to[i]; if(!t->key) break; if(i+9<=mask){ int j=0; for(;j<9;j++) if(!(++t)->key) break; if(j<9) break; } p>>=5; i=(i*5+1+p)&mask; } *t=*e; }
    free(big); return 0; }
static Ro own_set_new(PyTypeObject*t){ PyObject*o=own_make(sizeof(PySetObject),t); if(!o) return BAD(Ro); PySetObject*s=(PySetObject*)o; s->mask=PySet_MINSIZE-1; s->table=s->smalltable; s->hash=-1; return (Ro){0,o}; }
static void keys_place(setentry*to,u64 mask,PyObject*k,Py_hash_t h);
static Ro n_o_set_new(PyObject*it){ return it?BAD(Ro):own_set_new(&PySet_Type); }
#include "rt_sets.c"
static i64 n_o_set_next(PyObject*o,i64 i){ PySetObject*s=(PySetObject*)o; for(;i<=s->mask;i++){ PyObject*k=s->table[i].key; if(k&&s->table[i].hash!=-1){ own_key=k; return i+1; } } return -1; }
static PyObject*n_o_pd_key(void){ return own_key; }
static i64 n_o_set_len(PyObject*s){ return ((PySetObject*)s)->used; }
/* A part of the program that uses only what it makes (region.py, theorems/library/region.lean): at its end the memory is used as far as at its beginning.  What was free
   at its beginning stays so: the part does not take from there, so that all that it makes lies behind the mark, or in lists and the like, of which own_all has the last first. */
typedef struct Mark { struct Mark*last; Own*all; Piece*nums,*cells; char*num_at,*num_end,*at,*end; void**num_spare; i64 num_many; i64 any; void**spare[CELLS+1]; } Mark;
static i64 n_o_mark(void){ size_t z=cells.any?sizeof(Mark):offsetof(Mark,spare); Piece*p=cell_pieces; char*at=cells.at,*end=cells.end; z=(z+CELL-1)&~(size_t)(CELL-1);
    if(UNLIKELY((size_t)(cells.end-cells.at)<z)&&cell_more(z)) return 1; Mark*m=(Mark*)cells.at; cells.at+=z; if(!own_all.next) own_all.next=own_all.prev=&own_all;
    m->last=own_mark; m->all=own_all.next; m->nums=num_pieces; m->cells=p; m->num_at=num_at; m->num_end=num_end; m->at=at; m->end=end; m->num_spare=num_spare; m->num_many=num_many; m->any=cells.any;
    if(cells.any){ memcpy(m->spare,cells.spare,sizeof cells.spare); memset(cells.spare,0,sizeof cells.spare); cells.any=0; } num_spare=NULL; own_mark=m; return 0; }
static int own_check=-1; static i64 own_backs;      /* FASTPY_CHECK_REGION: what has gone back is overwritten, so that whoever still uses it is found out; own_backs: how often, for tests */
static void own_spoil(Mark*m){ char*to=cells.at; for(Piece*p=cell_pieces;p!=m->cells;p=p->next){ memset(p+1,0xDB,(size_t)(to-(char*)(p+1))); if(p->next) to=(char*)(p->next+1)+p->next->size; }
    if(cell_pieces==m->cells) memset(m->at,0xDB,(size_t)(to-m->at)); else if(m->at) memset(m->at,0xDB,(size_t)(m->end-m->at)); }
static void n_o_back(void){ Mark keep,*m=own_mark; while(own_all.next!=m->all) own_free(OBJ(own_all.next));
    if(m->any) memcpy(cells.spare,m->spare,sizeof cells.spare); else if(cells.any) memset(cells.spare,0,sizeof cells.spare); cells.any=(int)m->any; num_spare=m->num_spare;
    while(num_pieces!=m->nums){ Piece*p=num_pieces; num_pieces=p->next; free(p); } num_at=m->num_at; num_end=m->num_end; num_many=m->num_many;
    if(UNLIKELY(own_check)){ if(own_check<0){ const char*e=getenv("FASTPY_CHECK_REGION"); own_check=e&&*e; } if(own_check){ memcpy(&keep,m,offsetof(Mark,spare)); m=&keep; own_spoil(m); __atomic_fetch_add(&own_backs,1,__ATOMIC_RELAXED); } }
    Piece*old=m->cells; cells.at=m->at; cells.end=m->end; own_mark=m->last; while(cell_pieces!=old){ Piece*p=cell_pieces; cell_pieces=p->next; p->next=cell_kept; cell_kept=p; } }
static i64 n_o_deep(void){ return fp_stack_bad(); }
static void cells_here(void){ cells.low=fp_stack_lo; cells.size=fp_stack_size;
#ifdef __x86_64__
    char*t; __asm__("movq %%fs:0,%0":"=r"(t)); cells_at=(char*)&cells-t;
#endif
}
#include "rt_text.c"
#include "rt_bytes.c"
#include "rt_give.c"
#undef OBJ
