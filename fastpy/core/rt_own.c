/* Lists and objects that a call makes for itself while it runs without the GIL (free.py, theorems/threads.py).  They look like any other to compiled code, but
   no other thread ever sees them, not even the garbage collector of Python, which does not know them; and they have memory of their own, because that of Python needs the GIL.
   All of a call are in a list, and when it is over, or has failed, whatever is left goes away at once. */
typedef struct Own { struct Own*next,*prev; } Own;
#define OWN_COUNT(o) (*(int32_t*)(o))
#define OWN_BIAS (1<<28)                             /* (BIAS of rt_obj.c) */
static __thread Own own_all; static i64 own_left;      /* (own_left: how many there are, for tests) */
#define OWN(o) ((Own*)(o)-1)
#define OBJ(w) ((PyObject*)((Own*)(w)+1))
static PyObject*own_make(size_t z,PyTypeObject*t){ Own*w=calloc(1,sizeof*w+z); if(!w) return NULL; if(!own_all.next) own_all.next=own_all.prev=&own_all;
    w->next=own_all.next; w->prev=&own_all; w->next->prev=w; own_all.next=w; __atomic_fetch_add(&own_left,1,__ATOMIC_RELAXED); PyObject*o=OBJ(w); OWN_COUNT(o)=1; ((PyObject*)o)->ob_type=t; return o; }
static inline int own_plain(PyObject*l){ return Py_TYPE(l)==&PyList_Type; }
static inline i64 own_size(PyObject*l){ return own_plain(l)||((NList*)l)->dt!='?'?8:1; }
static inline void**own_data(PyObject*l){ return own_plain(l)?(void**)&((PyListObject*)l)->ob_item:&((NList*)l)->data; }
static inline i64*own_cap(PyObject*l){ return own_plain(l)?(i64*)&((PyListObject*)l)->allocated:(i64*)&((NList*)l)->cap; }
static inline int own_list(PyObject*o){ PyTypeObject*t=Py_TYPE(o); return t==&PyList_Type||t==RT->nlist['i']||t==RT->nlist['d']||t==RT->nlist['?']; }
static void own_free(PyObject*o){ Own*w=OWN(o); if(own_list(o)) free(*own_data(o)); w->prev->next=w->next; w->next->prev=w->prev; __atomic_fetch_sub(&own_left,1,__ATOMIC_RELAXED); free(w); }
static void own_end(void){ if(own_all.next) while(own_all.next!=&own_all) own_free(OBJ(own_all.next)); }
static int own_room(PyObject*l,i64 cap){ if(cap<=*own_cap(l)) return 0; if((u64)cap>PY_SSIZE_T_MAX/8) return 1; void*d=realloc(*own_data(l),(size_t)(cap*own_size(l))); if(!d) return 1; *own_data(l)=d; *own_cap(l)=cap; return 0; }
static Ro n_o_list_new(i64 kind,i64 cap){ if(kind!='i'&&kind!='d'&&kind!='?'&&kind!='O') return BAD(Ro);
    PyObject*l=own_make(kind=='O'?sizeof(PyListObject):sizeof(NList),kind=='O'?&PyList_Type:RT->nlist[kind]); if(!l) return BAD(Ro); if(kind!='O') ((NList*)l)->dt=(char)kind;
    return own_room(l,cap)?BAD(Ro):(Ro){0,l}; }
static i64 n_o_list_grow(PyObject*l){ i64 c=*own_cap(l); return own_room(l,c<4?8:c+(c>>1)); }
static void own_items(PyObject**p,i64 n){ for(i64 i=0;i<n;i++) if(p[i]) OWN_COUNT(p[i])++; }
static Ro n_o_list_repeat(PyObject*l,i64 k){ i64 n=Py_SIZE(l),all; if(k<0) k=0; if(__builtin_mul_overflow(n,k,&all)) return BAD(Ro);
    Ro r=n_o_list_new(own_plain(l)?'O':((NList*)l)->dt,all); if(r.e||!all) return r; i64 z=own_size(l); char*from=*own_data(l),*to=*own_data(r.v);
    if(n==1&&z==8){ i64 x=*(i64*)from; for(i64 i=0;i<k;i++) ((i64*)to)[i]=x; } else if(n==1) memset(to,*from,(size_t)k); else for(i64 i=0;i<k;i++) memcpy(to+i*n*z,from,(size_t)(n*z));
    if(own_plain(l)) own_items((PyObject**)to,all); ((PyVarObject*)r.v)->ob_size=all; return r; }
static i64 n_o_extend(PyObject*l,PyObject*s){ i64 n=Py_SIZE(l),m=Py_SIZE(s),z=own_size(l); if(!own_list(s)||Py_TYPE(l)!=Py_TYPE(s)) return 1; if(n+m>*own_cap(l)&&own_room(l,n+m+((n+m)>>1))) return 1;
    if(!m) return 0; char*d=*own_data(l); memcpy(d+n*z,*own_data(s),(size_t)(m*z)); if(own_plain(l)) own_items((PyObject**)d+n,m); ((PyVarObject*)l)->ob_size=n+m; return 0; }
static Ri n_o_pop(PyObject*l){ i64 n=Py_SIZE(l); if(!n) return BAD(Ri); ((PyVarObject*)l)->ob_size=n-1; return (Ri){0,n-1}; }
static Ro n_o_new(PyTypeObject*t){ PyObject*o=own_make((size_t)t->tp_basicsize,t); return (Ro){!o,o}; }
/* gives up a reference; also to an object on the stack, whose count starts at OWN_BIAS */
static void n_o_drop(PyObject*o){ if(!o) return; i64 c=--OWN_COUNT(o); if(c&&c!=OWN_BIAS) return;
    if(own_list(o)){ if(own_plain(o)){ PyObject**p=*own_data(o); for(i64 i=Py_SIZE(o);i--;) n_o_drop(p[i]); } }
    else { cell*f=((StructObj*)o)->f; for(u64 m=((StructType*)Py_TYPE(o))->objmask;m;m&=m-1){ cell*x=f+__builtin_ctzll(m); PyObject*v=x->o; x->o=NULL; n_o_drop(v); } }
    if(!c) own_free(o); }
static i64 n_o_deep(void){ return fp_stack_bad(); }
#undef OBJ
