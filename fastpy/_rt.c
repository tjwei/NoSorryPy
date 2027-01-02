#include "rt.h"
#include "structmember.h"
static RTApi RT;

/* ================= nlist ================= */
static int esz(char dt){ return dt=='B'||dt=='?'?1:dt=='w'?4:8; }
static int nl_grow(NList*l){ Py_ssize_t c=l->cap<4?8:l->cap+(l->cap>>1); void*p=PyMem_Realloc(l->data,(size_t)c*esz(l->dt)); if(!p){PyErr_NoMemory();return -1;} l->data=p;l->cap=c; return 0; }
static int may_promote(PyObject*v,int pin){ return !pin&&!RT.blocked&&RT.resuming&&PyLong_Check(v)&&PyErr_ExceptionMatches(PyExc_OverflowError); }
/* numbers of any size, as objects, in a type of its own: compiled code that looks at the type leaves such a list to Python */
static int nl_promote(NList*l){ PyObject**p=PyMem_Malloc((size_t)(l->cap?l->cap:1)*8); if(!p){ PyErr_NoMemory(); return -1; }
    for(Py_ssize_t i=0;i<l->n;i++) if(!(p[i]=box_i64(((i64*)l->data)[i]))){ while(i--) Py_DECREF(p[i]); PyMem_Free(p); return -1; }
    PyMem_Free(l->data); l->data=p; l->dt='O'; PyTypeObject*t=Py_TYPE(l); Py_SET_TYPE(l,(PyTypeObject*)Py_NewRef(RT.nlist['b'])); Py_DECREF(t); RT.promoted=1; return 0; }
static int nl_store(NList*l,Py_ssize_t i,PyObject*v,int init){
    switch(l->dt){
    case 'O':{ if(Py_TYPE(l)==RT.nlist['b']&&!PyLong_Check(v)){ raise_type("int",v); return -1; } PyObject*old=init?NULL:((PyObject**)l->data)[i]; ((PyObject**)l->data)[i]=Py_NewRef(v); Py_XDECREF(old); return 0; }
    case 'd':{ f64 x=PyFloat_AsDouble(v); if(x==-1.0&&PyErr_Occurred()) return -1; ((f64*)l->data)[i]=x; return 0; }
    case 'u':{ u64 x=unbox_u64(v); if(PyErr_Occurred()) return -1; ((u64*)l->data)[i]=x; return 0; }
    default:{ i64 x=unbox_i64(v); if(x==ERR_I64&&PyErr_Occurred()){ if(l->dt=='i'&&may_promote(v,l->pin)){ PyErr_Clear(); return nl_promote(l)?-1:nl_store(l,i,v,init); } return -1; }
        if(l->dt=='i') ((i64*)l->data)[i]=x;
        else if(l->dt=='w'){ if(x!=(int32_t)x){ovf_i64("value");return -1;} ((int32_t*)l->data)[i]=(int32_t)x; }
        else if(l->dt=='?'){ if(!PyBool_Check(v)){raise_type("bool",v);return -1;} ((uint8_t*)l->data)[i]=(uint8_t)x; }
        else { if(x!=(uint8_t)x){ovf_i64("value");return -1;} ((uint8_t*)l->data)[i]=(uint8_t)x; }
        return 0; } } }
static PyObject*nl_load(NList*l,Py_ssize_t i){
    switch(l->dt){ case 'O':return Py_NewRef(((PyObject**)l->data)[i]); case 'd':return box_f64(((f64*)l->data)[i]); case 'u':return box_u64(((u64*)l->data)[i]);
    case 'i':return box_i64(((i64*)l->data)[i]); case 'w':return PyLong_FromLong(((int32_t*)l->data)[i]); case '?':return PyBool_FromLong(((uint8_t*)l->data)[i]);
    default:return PyLong_FromLong(((uint8_t*)l->data)[i]); } }
static int is_nl(PyObject*o){ for(const char*c="iudwB?Ob";*c;c++) if(Py_TYPE(o)==RT.nlist[(int)*c]) return 1; return 0; }
static char dt_of(PyTypeObject*t){ if(t==RT.nlist['b']) return 'O'; for(const char*c="iudwB?O";*c;c++) if(t==RT.nlist[(int)*c]) return *c; return 0; }
/* freed lists of scalars are kept, with their buffer */
#define NL_FREE 32
static NList*nlfree[128][NL_FREE]; static int nnlfree[128];
static NList*nl_make_(PyTypeObject*t,char dt,Py_ssize_t cap){ int fi=(int)dt;
    if(dt!='O'&&nnlfree[fi]){ NList*l=nlfree[fi][--nnlfree[fi]]; _Py_NewReference((PyObject*)l); l->n=0; if(cap>l->cap){ void*d=cap>PY_SSIZE_T_MAX/8?NULL:PyMem_Realloc(l->data,(size_t)cap*esz(dt)); if(!d){ Py_DECREF(l); PyErr_NoMemory(); return NULL; } l->data=d; l->cap=cap; } return l; }
    NList*l=(NList*)t->tp_alloc(t,0); if(!l) return NULL; l->dt=dt;
    if(cap>0){ if(cap>PY_SSIZE_T_MAX/8||!(l->data=PyMem_Malloc((size_t)cap*esz(dt)))){ Py_DECREF(l); PyErr_NoMemory(); return NULL; } l->cap=cap; } return l; }
static NList*nl_alloc(PyTypeObject*t,Py_ssize_t cap){ return nl_make_(t,dt_of(t),cap); }
static NList*nl_make(int kind,Py_ssize_t cap){ return nl_make_(RT.nlist[kind],(char)kind,cap); }
static int nl_push(NList*l,PyObject*v){ if(l->n==l->cap&&nl_grow(l)) return -1; if(nl_store(l,l->n,v,1)) return -1; l->n++; return 0; }
static int nl_extend_(NList*l,PyObject*src){
    if(is_nl(src)&&((NList*)src)->dt==l->dt){ NList*s=(NList*)src; Py_ssize_t m=s->n; while(l->cap<l->n+m) if(nl_grow(l)) return -1;
        if(m) memcpy((char*)l->data+l->n*esz(l->dt),s->data,(size_t)m*esz(l->dt)); if(l->dt=='O') for(Py_ssize_t i=0;i<m;i++) Py_INCREF(((PyObject**)l->data)[l->n+i]); l->n+=m; return 0; }
    PyObject*it=PyObject_GetIter(src); if(!it) return -1; PyObject*v;
    while((v=PyIter_Next(it))){ int r=nl_push(l,v); Py_DECREF(v); if(r){Py_DECREF(it);return -1;} }
    Py_DECREF(it); return PyErr_Occurred()?-1:0; }
static PyObject*nl_new(PyTypeObject*t,PyObject*a,PyObject*k){ PyObject*src=NULL; if(k&&PyDict_GET_SIZE(k)){PyErr_SetString(PyExc_TypeError,"nlist takes no keyword arguments");return NULL;} if(!PyArg_ParseTuple(a,"|O",&src)) return NULL;
    NList*l=nl_alloc(t,0); if(l&&src&&nl_extend_(l,src)) Py_CLEAR(l); return (PyObject*)l; }
static int nl_clear(PyObject*o){ NList*l=(NList*)o; Py_ssize_t n=l->n; l->n=0; if(l->dt=='O') for(Py_ssize_t i=0;i<n;i++) Py_DECREF(((PyObject**)l->data)[i]); return 0; }
static int nl_traverse(PyObject*o,visitproc visit,void*arg){ NList*l=(NList*)o; Py_VISIT(Py_TYPE(o)); if(l->dt=='O') for(Py_ssize_t i=0;i<l->n;i++) Py_VISIT(((PyObject**)l->data)[i]); return 0; }
static void nl_dealloc(PyObject*o){ PyTypeObject*t=Py_TYPE(o); NList*l=(NList*)o;
    if(PyType_IS_GC(t)){ PyObject_GC_UnTrack(o); Py_TRASHCAN_BEGIN(o,nl_dealloc) nl_clear(o); PyMem_Free(l->data); t->tp_free(o); Py_DECREF(t); Py_TRASHCAN_END }
    else { int fi=(int)l->dt; l->pin=0; if(fi=='O') nl_clear(o); else if(l->cap<=64&&nnlfree[fi]<NL_FREE){ nlfree[fi][nnlfree[fi]++]=l; return; } PyMem_Free(l->data); t->tp_free(o); Py_DECREF(t); } }
static Py_ssize_t nl_len(PyObject*o){ return ((NList*)o)->n; }
static PyObject*nl_item(PyObject*o,Py_ssize_t i){ NList*l=(NList*)o; if((size_t)i>=(size_t)l->n){raise_index();return NULL;} return nl_load(l,i); }
static PyObject*nl_sub(PyObject*o,PyObject*k){ NList*l=(NList*)o;
    if(PyIndex_Check(k)){ Py_ssize_t i=PyNumber_AsSsize_t(k,PyExc_IndexError); if(i==-1&&PyErr_Occurred()) return NULL; if(i<0)i+=l->n; return nl_item(o,i); }
    if(PySlice_Check(k)){ Py_ssize_t a,b,s; if(PySlice_Unpack(k,&a,&b,&s)<0) return NULL; Py_ssize_t m=PySlice_AdjustIndices(l->n,&a,&b,s); int z=esz(l->dt);
        NList*r=nl_alloc(Py_TYPE(o),m); if(!r) return NULL; if(s==1){ if(m) memcpy(r->data,(char*)l->data+a*z,(size_t)m*z); } else for(Py_ssize_t i=0;i<m;i++) memcpy((char*)r->data+i*z,(char*)l->data+(a+i*s)*z,z);
        if(l->dt=='O') for(Py_ssize_t i=0;i<m;i++) Py_INCREF(((PyObject**)r->data)[i]);
        r->n=m; return (PyObject*)r; }
    PyErr_Format(PyExc_TypeError,"list indices must be integers or slices, not %.200s",Py_TYPE(k)->tp_name); return NULL; }
static int nl_ass(PyObject*o,PyObject*k,PyObject*v){ NList*l=(NList*)o; int z=esz(l->dt);
    if(PyIndex_Check(k)){ Py_ssize_t i=PyNumber_AsSsize_t(k,PyExc_IndexError); if(i==-1&&PyErr_Occurred()) return -1; if(i<0)i+=l->n; if((size_t)i>=(size_t)l->n){PyErr_SetString(PyExc_IndexError,"list assignment index out of range");return -1;}
        if(v) return nl_store(l,i,v,0);
        PyObject*old=l->dt=='O'?((PyObject**)l->data)[i]:NULL; memmove((char*)l->data+i*z,(char*)l->data+(i+1)*z,(size_t)(l->n-i-1)*z); l->n--; Py_XDECREF(old); return 0; }
    if(PySlice_Check(k)){ Py_ssize_t a,b,s; if(PySlice_Unpack(k,&a,&b,&s)<0) return -1; Py_ssize_t m=PySlice_AdjustIndices(l->n,&a,&b,s);
        PyObject*lst=v?PySequence_List(v):PyList_New(0); if(!lst) return -1; Py_ssize_t nn=PyList_GET_SIZE(lst); int rc=-1;
        if(s!=1&&v){ if(nn!=m) PyErr_Format(PyExc_ValueError,"attempt to assign sequence of size %zd to extended slice of size %zd",nn,m);
            else { rc=0; for(Py_ssize_t i=0;i<m&&!rc;i++) rc=nl_store(l,a+i*s,PyList_GET_ITEM(lst,i),0); } Py_DECREF(lst); return rc; }
        /* general path: rebuild through a plain list */
        PyObject*all=PySequence_List(o); if(all&&PyObject_SetItem(all,k,v?lst:NULL)==0){} if(all&&!v){ PyErr_Clear(); rc=PyObject_DelItem(all,k);} else rc=all&&!PyErr_Occurred()?0:-1;
        if(!rc){ NList*t=nl_alloc(Py_TYPE(o),0); if(!t||nl_extend_(t,all)||(t->dt!=l->dt&&nl_promote(l))) rc=-1; else { void*d=l->data; Py_ssize_t n=l->n,c=l->cap; l->data=t->data;l->n=t->n;l->cap=t->cap; t->data=d;t->n=n;t->cap=c; } Py_XDECREF(t); }
        Py_XDECREF(all); Py_DECREF(lst); return rc; }
    PyErr_Format(PyExc_TypeError,"list indices must be integers or slices, not %.200s",Py_TYPE(k)->tp_name); return -1; }
static PyObject*nl_repeat(PyObject*o,Py_ssize_t k){ NList*l=(NList*)o; if(k<0)k=0; if(l->n&&k>PY_SSIZE_T_MAX/8/l->n) return PyErr_NoMemory(); Py_ssize_t m=l->n*k; int z=esz(l->dt); NList*r=nl_alloc(Py_TYPE(o),m); if(!r) return NULL;
    if(l->n==1&&z==8){ u64 v=*(u64*)l->data; for(Py_ssize_t i=0;i<m;i++) ((u64*)r->data)[i]=v; } else if(l->n==1&&z==1) memset(r->data,*(uint8_t*)l->data,(size_t)m);
    else if(l->n) for(Py_ssize_t i=0;i<k;i++) memcpy((char*)r->data+i*l->n*z,l->data,(size_t)l->n*z);
    if(l->dt=='O') for(Py_ssize_t i=0;i<m;i++) Py_INCREF(((PyObject**)r->data)[i]); r->n=m; return (PyObject*)r; }
static PyObject*nl_concat(PyObject*a,PyObject*b){ NList*r=nl_alloc(Py_TYPE(a),0); if(r&&(nl_extend_(r,a)||nl_extend_(r,b))) Py_CLEAR(r); return (PyObject*)r; }
static PyObject*nl_irepeat(PyObject*a,Py_ssize_t k){ NList*l=(NList*)a,*r=(NList*)nl_repeat(a,k); if(!r) return NULL; void*d=l->data; Py_ssize_t n=l->n,c=l->cap; l->data=r->data; l->n=r->n; l->cap=r->cap; r->data=d; r->n=n; r->cap=c; Py_DECREF(r); return Py_NewRef(a); }
static PyObject*nl_iconcat(PyObject*a,PyObject*b){ if(a==b){ PyObject*c=nl_repeat(b,1); if(!c) return NULL; int r=nl_extend_((NList*)a,c); Py_DECREF(c); if(r) return NULL; } else if(nl_extend_((NList*)a,b)) return NULL; return Py_NewRef(a); }
/* the next four are only used for scalar storage */
static PyObject*nl_slice(NList*l,i64 a,i64 b,i64 st,int m){ int z=esz(l->dt); Py_ssize_t n;
    if(!(m&4)||st==1){ slice_fix(l->n,&a,&b,m); n=b-a; st=1; }
    else { if(!st){ PyErr_SetString(PyExc_ValueError,"slice step cannot be zero"); return NULL; }
        Py_ssize_t x=(m&1)?a:(st<0?PY_SSIZE_T_MAX:0),y=(m&2)?b:(st<0?PY_SSIZE_T_MIN:PY_SSIZE_T_MAX); if(st<-PY_SSIZE_T_MAX) st=-PY_SSIZE_T_MAX; n=PySlice_AdjustIndices(l->n,&x,&y,st); a=x; }
    NList*r=nl_alloc(Py_TYPE(l),n); if(!r) return NULL; r->n=n; if(st==1){ if(n) memcpy(r->data,(char*)l->data+a*z,(size_t)n*z); }
    else if(z==8) for(Py_ssize_t i=0;i<n;i++) ((u64*)r->data)[i]=((u64*)l->data)[a+i*st]; else for(Py_ssize_t i=0;i<n;i++) memcpy((char*)r->data+i*z,(char*)l->data+(a+i*st)*z,z);
    return (PyObject*)r; }
static int nl_replace(NList*l,const void*src,Py_ssize_t k,i64 a,i64 b,int m){ int z=esz(l->dt); slice_fix(l->n,&a,&b,m); Py_ssize_t d=k-(b-a);
    while(l->cap<l->n+d) if(nl_grow(l)) return -1;
    char*p=l->data; if(d) memmove(p+(b+d)*z,p+b*z,(size_t)(l->n-b)*z); if(k) memcpy(p+a*z,src,(size_t)k*z); l->n+=d; return 0; }
static int nl_setslice(NList*l,NList*v,i64 a,i64 b,int m){
    if(l==v){ v=(NList*)nl_repeat((PyObject*)v,1); if(!v) return -1; } else Py_INCREF(v);
    int r=nl_replace(l,v->data,v->n,a,b,m); Py_DECREF(v); return r; }
/* d[a:b] = s[sa:sb:st] without a temporary list */
static int nl_copyslice(NList*d,i64 a,i64 b,int m,NList*s,i64 sa,i64 sb,i64 st,int sm){ int z=esz(s->dt); Py_ssize_t n;
    if(d==s&&st==-1&&sm==5&&z==8&&(m&3)==2&&sa>=0&&sa<s->n&&b==sa+1){                      /* x[:k + 1] = x[k::-1] */
        u64*q=(u64*)d->data; for(Py_ssize_t i=0,j=sa;i<j;i++,j--){ u64 t=q[i]; q[i]=q[j]; q[j]=t; } return 0; }
    if(!(sm&4)||st==1){ slice_fix(s->n,&sa,&sb,sm); n=sb-sa; st=1; }
    else { if(!st){ PyErr_SetString(PyExc_ValueError,"slice step cannot be zero"); return -1; } if(st<-PY_SSIZE_T_MAX) st=-PY_SSIZE_T_MAX;
        Py_ssize_t x=(sm&1)?sa:(st<0?PY_SSIZE_T_MAX:0),y=(sm&2)?sb:(st<0?PY_SSIZE_T_MIN:PY_SSIZE_T_MAX); n=PySlice_AdjustIndices(s->n,&x,&y,st); sa=x; }
    if(z==8){ i64 da=a,db=b; slice_fix(d->n,&da,&db,m);
        if(db-da==n){ u64*q=(u64*)d->data+da,*p=(u64*)s->data;          /* as long as what was there: nothing moves */
            if(d!=s){ if(st==1){ if(n) memcpy(q,p+sa,(size_t)n*8); } else for(Py_ssize_t i=0;i<n;i++) q[i]=p[sa+i*st]; return 0; }
            if(st==1){ if(n) memmove(q,p+sa,(size_t)n*8); return 0; }
            if(st==-1&&sa-n+1==da){ for(Py_ssize_t i=0,j=n-1;i<j;i++,j--){ u64 t=q[i]; q[i]=q[j]; q[j]=t; } return 0; } } }
    char buf[1024],*t=buf,*p=(char*)s->data; if((size_t)n*z>sizeof buf&&!(t=PyMem_Malloc((size_t)n*z))){ PyErr_NoMemory(); return -1; }
    if(st==1){ if(n) memcpy(t,p+sa*z,(size_t)n*z); } else if(z==8) for(Py_ssize_t i=0;i<n;i++) ((u64*)t)[i]=((u64*)p)[sa+i*st]; else for(Py_ssize_t i=0;i<n;i++) memcpy(t+i*z,p+(sa+i*st)*z,z);
    int r=nl_replace(d,t,n,a,b,m); if(t!=buf) PyMem_Free(t); return r; }
/* x[xa:xb] + y[ya:yb], and d[a:b] = that, without lists for the parts */
static PyObject*nl_two(NList*x,i64 xa,i64 xb,int xm,NList*y,i64 ya,i64 yb,int ym){ int z=esz(x->dt); slice_fix(x->n,&xa,&xb,xm); slice_fix(y->n,&ya,&yb,ym); Py_ssize_t n=xb-xa,k=yb-ya; NList*r=nl_alloc(Py_TYPE(x),n+k); if(!r) return NULL;
    if(n) memcpy(r->data,(char*)x->data+xa*z,(size_t)n*z); if(k) memcpy((char*)r->data+n*z,(char*)y->data+ya*z,(size_t)k*z); r->n=n+k; return (PyObject*)r; }
enum { SHORT=16 };
static inline void words(i64*d,const i64*s,Py_ssize_t n){ for(Py_ssize_t i=0;i<n;i++){ d[i]=s[i]; __asm__ volatile("":::"memory"); } }      /* (else gcc makes a call of memcpy of it) */
static int nl_settwo(NList*d,i64 a,i64 b,int m,NList*x,i64 xa,i64 xb,int xm,NList*y,i64 ya,i64 yb,int ym){ int z=esz(d->dt); slice_fix(x->n,&xa,&xb,xm); slice_fix(y->n,&ya,&yb,ym); Py_ssize_t n=xb-xa,k=yb-ya;
    if(z==8&&n+k<=SHORT){                       /* few items of the same number as before: calls of memcpy would take most of the time */
        i64 i=a,j=b,t[SHORT]; slice_fix(d->n,&i,&j,m);
        if(k==1&&d==x&&d==y&&ya==i&&xa==i+1&&xb==j){ i64*p=(i64*)d->data,v=p[i]; for(;i<j-1;i++){ p[i]=p[i+1]; __asm__ volatile("":::"memory"); } p[i]=v; return 0; }       /* the first item goes to the end */
        if(j-i==n+k){ words(t,(i64*)x->data+xa,n); words(t+n,(i64*)y->data+ya,k); words((i64*)d->data+i,t,n+k); return 0; } }
    char buf[1024],*t=buf; if((size_t)(n+k)*z>sizeof buf&&!(t=PyMem_Malloc((size_t)(n+k)*z))){ PyErr_NoMemory(); return -1; }
    if(n) memcpy(t,(char*)x->data+xa*z,(size_t)n*z); if(k) memcpy(t+n*z,(char*)y->data+ya*z,(size_t)k*z);
    int r=nl_replace(d,t,n+k,a,b,m); if(t!=buf) PyMem_Free(t); return r; }
static i64 nl_gap(NList*l,i64 i){ if(i<0){ i+=l->n; if(i<0)i=0; } if(i>l->n)i=l->n; if(l->n==l->cap&&nl_grow(l)) return -1; int z=esz(l->dt); char*p=l->data; memmove(p+(i+1)*z,p+i*z,(size_t)(l->n-i)*z); l->n++; return i; }
static void nl_close(NList*l,i64 i){ int z=esz(l->dt); char*p=l->data; memmove(p+i*z,p+(i+1)*z,(size_t)(l->n-i-1)*z); l->n--; }
static PyObject*nl_repr(PyObject*o){ PyObject*l=PySequence_List(o); if(!l) return NULL; PyObject*r=PyObject_Repr(l); Py_DECREF(l); return r; }
static PyObject*nl_rich(PyObject*a,PyObject*b,int op){ if(!is_nl(a)||!(is_nl(b)||PyList_Check(b))) Py_RETURN_NOTIMPLEMENTED; PyObject*x=PySequence_List(a),*y=PySequence_List(b); PyObject*r=(x&&y)?PyObject_RichCompare(x,y,op):NULL; Py_XDECREF(x);Py_XDECREF(y); return r; }
static PyObject*m_append(PyObject*o,PyObject*v){ if(nl_push((NList*)o,v)) return NULL; Py_RETURN_NONE; }
static PyObject*m_extend(PyObject*o,PyObject*v){ if(nl_extend_((NList*)o,v)) return NULL; Py_RETURN_NONE; }
static PyObject*m_copy(PyObject*o,PyObject*_){ return nl_repeat(o,1); }
static PyObject*m_clear(PyObject*o,PyObject*_){ nl_clear(o); Py_RETURN_NONE; }
static PyObject*m_pop(PyObject*o,PyObject*a){ Py_ssize_t i=-1; if(!PyArg_ParseTuple(a,"|n",&i)) return NULL; NList*l=(NList*)o; if(!l->n){PyErr_SetString(PyExc_IndexError,"pop from empty list");return NULL;} if(i<0)i+=l->n; PyObject*r=nl_item(o,i); if(!r) return NULL; PyObject*k=PyLong_FromSsize_t(i); int e=nl_ass(o,k,NULL); Py_DECREF(k); if(e){Py_DECREF(r);return NULL;} return r; }
static PyObject*m_reverse(PyObject*o,PyObject*_){ NList*l=(NList*)o; int z=esz(l->dt); char*d=l->data,t[8]; for(Py_ssize_t i=0,j=l->n-1;i<j;i++,j--){ memcpy(t,d+i*z,z); memcpy(d+i*z,d+j*z,z); memcpy(d+j*z,t,z);} Py_RETURN_NONE; }
static PyObject*m_insert(PyObject*o,PyObject*a){ Py_ssize_t i;PyObject*v; if(!PyArg_ParseTuple(a,"nO",&i,&v)) return NULL; NList*l=(NList*)o; if(i<0)i+=l->n; if(i<0)i=0; if(i>l->n)i=l->n; if(nl_push(l,v)) return NULL; int z=esz(l->dt); char*d=l->data,t[8]; memcpy(t,d+(l->n-1)*z,z); memmove(d+(i+1)*z,d+i*z,(size_t)(l->n-1-i)*z); memcpy(d+i*z,t,z); Py_RETURN_NONE; }
static int ci(const void*a,const void*b){ i64 x=*(i64*)a,y=*(i64*)b; return (x>y)-(x<y); }
static PyObject*m_sort(PyObject*o,PyObject*a,PyObject*k){ NList*l=(NList*)o; if(l->dt=='i'&&!(k&&PyDict_GET_SIZE(k))){ if(l->n) qsort(l->data,(size_t)l->n,8,ci); Py_RETURN_NONE; }
    PyObject*x=PySequence_List(o); if(!x) return NULL; PyObject*m=PyObject_GetAttrString(x,"sort"),*r=m?PyObject_Call(m,a,k):NULL; Py_XDECREF(m); if(r){ Py_DECREF(r); for(Py_ssize_t i=0;i<l->n;i++) if(nl_store(l,i,PyList_GET_ITEM(x,i),0)){Py_DECREF(x);return NULL;} } Py_DECREF(x); if(!r) return NULL; Py_RETURN_NONE; }
static PyObject*m_index(PyObject*o,PyObject*v){ PyObject*x=PySequence_List(o); if(!x) return NULL; PyObject*r=PyObject_CallMethod(x,"index","O",v); Py_DECREF(x); return r; }
static PyObject*m_count(PyObject*o,PyObject*v){ PyObject*x=PySequence_List(o); if(!x) return NULL; PyObject*r=PyObject_CallMethod(x,"count","O",v); Py_DECREF(x); return r; }
static PyObject*m_bytes(PyObject*o,PyObject*_){ NList*l=(NList*)o; if(l->dt=='B') return PyBytes_FromStringAndSize(l->data,l->n); if(l->dt=='i'){ PyObject*r=PyBytes_FromStringAndSize(NULL,l->n); if(!r) return NULL; char*q=PyBytes_AS_STRING(r); int64_t*d=(int64_t*)l->data,bad=0;
    for(Py_ssize_t i=0;i<l->n;i++){ q[i]=(char)d[i]; bad|=d[i]; } if(bad&~255LL){ Py_DECREF(r); PyErr_SetString(PyExc_ValueError,"bytes must be in range(0, 256)"); return NULL; } return r; }
  PyObject*x=PySequence_List(o),*r=x?PyBytes_FromObject(x):NULL; Py_XDECREF(x); return r; }
static PyObject*m_remove(PyObject*o,PyObject*v){ PyObject*x=PySequence_List(o); if(!x) return NULL; Py_ssize_t i=PySequence_Index(x,v); Py_DECREF(x);
    if(i<0){ if(PyErr_ExceptionMatches(PyExc_ValueError)) PyErr_SetString(PyExc_ValueError,"list.remove(x): x not in list"); return NULL; } PyObject*k=PyLong_FromSsize_t(i); int e=!k||nl_ass(o,k,NULL); Py_XDECREF(k); if(e) return NULL; Py_RETURN_NONE; }
static PyMethodDef nl_methods[]={{"remove",m_remove,METH_O},{"append",m_append,METH_O},{"extend",m_extend,METH_O},{"copy",m_copy,METH_NOARGS},{"clear",m_clear,METH_NOARGS},{"pop",m_pop,METH_VARARGS},{"reverse",m_reverse,METH_NOARGS},{"insert",m_insert,METH_VARARGS},{"sort",(PyCFunction)m_sort,METH_VARARGS|METH_KEYWORDS},{"__bytes__",m_bytes,METH_NOARGS},{"index",m_index,METH_O},{"count",m_count,METH_O},{0}};
static PyType_Slot nl_slots[]={{Py_tp_new,nl_new},{Py_tp_dealloc,nl_dealloc},{Py_sq_length,nl_len},{Py_sq_item,nl_item},{Py_sq_repeat,nl_repeat},{Py_sq_concat,nl_concat},{Py_sq_inplace_concat,nl_iconcat},{Py_sq_inplace_repeat,nl_irepeat},{Py_mp_length,nl_len},{Py_mp_subscript,nl_sub},{Py_mp_ass_subscript,nl_ass},{Py_tp_repr,nl_repr},{Py_tp_richcompare,nl_rich},{Py_tp_hash,PyObject_HashNotImplemented},{Py_tp_methods,nl_methods},{Py_tp_traverse,nl_traverse},{Py_tp_clear,nl_clear},{0}};
/* slots without GC for scalar dtypes: same table minus the last two */
static PyType_Slot nl_slots_ng[sizeof nl_slots/sizeof*nl_slots];

/* ================= ndict ================= */
static int nd_rehash(NDict*d,Py_ssize_t cap){ /* compacts entries, resizes to cap entries */
    Py_ssize_t sz=16; while(sz<cap*2) sz<<=1; if(sz>INT32_MAX){PyErr_NoMemory();return -1;}
    int32_t*idx=PyMem_Malloc((size_t)sz*4); NEnt*ent=PyMem_Malloc((size_t)cap*sizeof(NEnt)); if(!idx||!ent){PyMem_Free(idx);PyMem_Free(ent);PyErr_NoMemory();return -1;}
    memset(idx,0xff,(size_t)sz*4); u64 mask=(u64)sz-1; Py_ssize_t m=0;
    for(Py_ssize_t i=0;i<d->nent;i++) if(d->ent[i].h!=NDEAD){ ent[m]=d->ent[i]; u64 j=ent[m].h&mask; while(idx[j]>=0) j=(j+1)&mask; idx[j]=(int32_t)m++; }
    PyMem_Free(d->idx);PyMem_Free(d->ent); d->idx=idx;d->ent=ent;d->nent=m;d->cap=cap;d->mask=mask; return 0; }
/* as large as Python's (Objects/dictobject.c, GROWTH_RATE, USABLE_FRACTION): a loop over a dict that takes out keys and puts in others sees from this which one is next */
static int nd_grow(NDict*d){ Py_ssize_t z=8; while(z<3*d->used) z<<=1; return nd_rehash(d,z*2/3); }
static NEnt*nd_find_o(NDict*d,PyObject*k,u64*ph,int*err){ *err=0; Py_hash_t h0=PyObject_Hash(k); if(h0==-1){*err=1;return NULL;} u64 h=(u64)h0*0x9E3779B97F4A7C15ULL; h=(h^(h>>32))&0x7fffffffffffffffULL; *ph=h;
 again:; if(!d->idx) return NULL; u64 i=h&d->mask; for(;;){ int32_t e=d->idx[i]; if(e==-1) return NULL; if(e>=0&&d->ent[e].h==h){ PyObject*q=d->ent[e].k.o; if(q==k) return &d->ent[e]; NEnt*b=d->ent; Py_INCREF(q); int r=PyObject_RichCompareBool(q,k,Py_EQ); Py_DECREF(q); if(r<0){*err=1;return NULL;} if(d->ent!=b||d->ent[e].h!=h||d->ent[e].k.o!=q) goto again; if(r) return &d->ent[e]; } i=(i+1)&d->mask; } }
static int c_in(char t,PyObject*o,cell*c){ if(t=='O'){c->o=Py_NewRef(o);return 0;} if(t=='d') c->d=PyFloat_AsDouble(o); else if(t=='u') c->u=unbox_u64(o); else if(t=='?'){ int b=unbox_bool(o); if(b==2) return -1; c->i=b; return 0; } else c->i=unbox_i64(o); return PyErr_Occurred()?-1:0; }
static PyObject*c_out(char t,cell c){ return t=='O'?Py_NewRef(c.o):t=='d'?box_f64(c.d):t=='u'?box_u64(c.u):t=='?'?PyBool_FromLong(c.i!=0):box_i64(c.i); }
static NEnt*nd_lookup(NDict*d,PyObject*k,cell*ck,u64*h,int*err){ if(d->kt=='O'){ ck->o=k; return nd_find_o(d,k,h,err);} *err=c_in(d->kt,k,ck)!=0; if(*err) return NULL; *h=hash_i64(ck->i); return nd_find_i(d,ck->i,*h); }
static int nd_big(NDict*d,PyObject*x);
static int nd_set(NDict*d,PyObject*k,PyObject*v){ cell ck,cv; u64 h; int err; NEnt*e=nd_lookup(d,k,&ck,&h,&err); if(err) return v&&nd_big(d,k)?nd_set(d,k,v):-1;
    if(!v){ if(!e){PyErr_SetObject(PyExc_KeyError,k);return -1;} int32_t pos=(int32_t)(e-d->ent); u64 i=h&d->mask; while(d->idx[i]!=pos) i=(i+1)&d->mask; d->idx[i]=-2; NEnt old=*e; e->h=NDEAD; d->used--; if(d->kt=='O')Py_DECREF(old.k.o); if(d->vt=='O')Py_DECREF(old.v.o); return 0; }
    if(c_in(d->vt,v,&cv)) return nd_big(d,v)?nd_set(d,k,v):-1;
    if(e){ cell old=e->v; e->v=cv; if(d->vt=='O')Py_DECREF(old.o); return 0; }
    e=nd_insert(&RT,d,h); if(!e){ if(d->vt=='O')Py_DECREF(cv.o); return -1;} e->k=ck; if(d->kt=='O')Py_INCREF(k); e->v=cv; return 0; }
static int nd_promote(NDict*d);
static int find_kv(PyTypeObject*t,char*kt,char*vt){ for(const char*a="iuO";*a;a++) for(const char*b="iud?O";*b;b++) if(RT.ndict[(int)*a][(int)*b]==t){*kt=*a;*vt=*b;return 1;} return 0; }
static PyObject*nd_new(PyTypeObject*t,PyObject*a,PyObject*k){ PyObject*src=NULL; if(!PyArg_ParseTuple(a,"|O",&src)) return NULL; NDict*d=(NDict*)t->tp_alloc(t,0); if(!d) return NULL; find_kv(t,&d->kt,&d->vt);
    if(src){ PyObject*p=PyDict_New(); if(!p||PyObject_IsInstance(src,(PyObject*)&PyDict_Type)?PyDict_Update(p,src):PyDict_MergeFromSeq2(p,src,1)){Py_XDECREF(p);Py_DECREF(d);return NULL;} Py_ssize_t pos=0;PyObject*q,*v; while(PyDict_Next(p,&pos,&q,&v)) if(nd_set(d,q,v)){Py_DECREF(p);Py_DECREF(d);return NULL;} Py_DECREF(p); } return (PyObject*)d; }
static int nd_traverse(PyObject*o,visitproc visit,void*arg){ NDict*d=(NDict*)o; Py_VISIT(Py_TYPE(o)); for(Py_ssize_t i=0;i<d->nent;i++) if(d->ent[i].h!=NDEAD){ if(d->kt=='O')Py_VISIT(d->ent[i].k.o); if(d->vt=='O')Py_VISIT(d->ent[i].v.o);} return 0; }
static int nd_clear(PyObject*o){ NDict*d=(NDict*)o; NEnt*e=d->ent; Py_ssize_t n=d->nent; PyMem_Free(d->idx); d->idx=NULL;d->ent=NULL;d->nent=d->cap=d->used=0; for(Py_ssize_t i=0;i<n;i++) if(e[i].h!=NDEAD){ if(d->kt=='O')Py_DECREF(e[i].k.o); if(d->vt=='O')Py_DECREF(e[i].v.o);} PyMem_Free(e); return 0; }
static void nd_dealloc(PyObject*o){ PyTypeObject*t=Py_TYPE(o); PyObject_GC_UnTrack(o); nd_clear(o); t->tp_free(o); Py_DECREF(t); }
static Py_ssize_t nd_len(PyObject*o){ return ((NDict*)o)->used; }
static NEnt*nd_seek(NDict*d,PyObject*k,cell*c,u64*h,int*err);
static PyObject*nd_sub(PyObject*o,PyObject*k){ NDict*d=(NDict*)o; cell c;u64 h;int err; NEnt*e=nd_seek(d,k,&c,&h,&err); if(err) return NULL; if(!e){PyErr_SetObject(PyExc_KeyError,k);return NULL;} return c_out(d->vt,e->v); }
static int nd_contains(PyObject*o,PyObject*k){ cell c;u64 h;int err; NEnt*e=nd_seek((NDict*)o,k,&c,&h,&err); return err?-1:e!=NULL; }
static int nd_ass(PyObject*o,PyObject*k,PyObject*v){ return nd_set((NDict*)o,k,v); }
static PyObject*nd_list(PyObject*o,int w){ NDict*d=(NDict*)o; PyObject*l=PyList_New(0); if(!l) return NULL; for(Py_ssize_t i=0;i<d->nent;i++) if(d->ent[i].h!=NDEAD){ PyObject*k=w!=1?c_out(d->kt,d->ent[i].k):NULL,*v=w!=0?c_out(d->vt,d->ent[i].v):NULL,*x=w==0?k:w==1?v:PyTuple_Pack(2,k,v); if(w==2){Py_XDECREF(k);Py_XDECREF(v);} if(!x||PyList_Append(l,x)){Py_XDECREF(x);Py_DECREF(l);return NULL;} Py_DECREF(x);} return l; }
static PyObject*nd_keys(PyObject*o,PyObject*_){return nd_list(o,0);} static PyObject*nd_values(PyObject*o,PyObject*_){return nd_list(o,1);} static PyObject*nd_items(PyObject*o,PyObject*_){return nd_list(o,2);}
static int nd_promote(NDict*d){ PyObject*l=nd_list((PyObject*)d,2); if(!l) return -1; NDict*n=(NDict*)PyObject_CallOneArg((PyObject*)RT.ndict['O']['O'],l); Py_DECREF(l); if(!n) return -1;
    PyTypeObject*t=Py_TYPE(d); NDict x=*d; d->used=n->used; d->nent=n->nent; d->cap=n->cap; d->ent=n->ent; d->idx=n->idx; d->mask=n->mask; d->kt=d->vt='O'; Py_SET_TYPE(d,Py_TYPE(n));
    n->used=x.used; n->nent=x.nent; n->cap=x.cap; n->ent=x.ent; n->idx=x.idx; n->mask=x.mask; n->kt=x.kt; n->vt=x.vt; Py_SET_TYPE(n,t); Py_DECREF(n); RT.promoted=1; return 0; }
static int nd_big(NDict*d,PyObject*x){ if((d->kt!='i'&&d->vt!='i')||!may_promote(x,d->pin)) return 0; PyErr_Clear(); return !nd_promote(d); }
/* a number that does not fit is not among the keys */
static NEnt*nd_seek(NDict*d,PyObject*k,cell*c,u64*h,int*err){ NEnt*e=nd_lookup(d,k,c,h,err); if(*err&&d->kt=='i'&&PyLong_Check(k)&&PyErr_ExceptionMatches(PyExc_OverflowError)){ PyErr_Clear(); *err=0; e=NULL; } return e; }
static PyObject*nd_iter(PyObject*o){ PyObject*l=nd_list(o,0); if(!l) return NULL; PyObject*i=PyObject_GetIter(l); Py_DECREF(l); return i; }
static PyObject*nd_get(PyObject*o,PyObject*a){ PyObject*k,*df=Py_None; if(!PyArg_ParseTuple(a,"O|O",&k,&df)) return NULL; NDict*d=(NDict*)o; cell c;u64 h;int err; NEnt*e=nd_seek(d,k,&c,&h,&err); if(err) return NULL; return e?c_out(d->vt,e->v):Py_NewRef(df); }
static PyObject*nd_pop(PyObject*o,PyObject*a){ PyObject*k,*df=NULL; if(!PyArg_ParseTuple(a,"O|O",&k,&df)) return NULL; PyObject*r=nd_sub(o,k); if(!r){ if(df&&PyErr_ExceptionMatches(PyExc_KeyError)){PyErr_Clear();return Py_NewRef(df);} return NULL;} if(nd_set((NDict*)o,k,NULL)){Py_DECREF(r);return NULL;} return r; }
static PyObject*nd_todict(PyObject*o){ PyObject*l=nd_list(o,2); if(!l) return NULL; PyObject*p=PyDict_New(); if(p&&PyDict_MergeFromSeq2(p,l,1)) Py_CLEAR(p); Py_DECREF(l); return p; }
static PyObject*nd_repr(PyObject*o){ PyObject*p=nd_todict(o); if(!p) return NULL; PyObject*r=PyObject_Repr(p); Py_DECREF(p); return r; }
static int is_nd(PyObject*o){ char a,b; return find_kv(Py_TYPE(o),&a,&b); }
static PyObject*nd_rich(PyObject*a,PyObject*b,int op){ if(!is_nd(a)||!(is_nd(b)||PyDict_Check(b))) Py_RETURN_NOTIMPLEMENTED; PyObject*x=nd_todict(a),*y=is_nd(b)?nd_todict(b):Py_NewRef(b),*r=(x&&y)?PyObject_RichCompare(x,y,op):NULL; Py_XDECREF(x);Py_XDECREF(y); return r; }
static PyObject*nd_clear_(PyObject*o,PyObject*_){ nd_clear(o); Py_RETURN_NONE; }
static PyObject*nd_copy(PyObject*o,PyObject*_){ PyObject*p=nd_todict(o); if(!p) return NULL; PyObject*r=PyObject_CallOneArg((PyObject*)Py_TYPE(o),p); Py_DECREF(p); return r; }
static PyObject*nd_setdefault(PyObject*o,PyObject*a){ PyObject*k,*df=Py_None; if(!PyArg_ParseTuple(a,"O|O",&k,&df)) return NULL; int c=nd_contains(o,k); if(c<0||(!c&&nd_ass(o,k,df))) return NULL; return nd_sub(o,k); }
static PyObject*nd_update(PyObject*o,PyObject*v){ PyObject*p=PyDict_New(); if(!p) return NULL; PyObject*r=PyObject_CallMethod(p,"update","O",v); Py_XDECREF(r); int bad=!r; Py_ssize_t i=0; PyObject*q,*w; while(!bad&&PyDict_Next(p,&i,&q,&w)) bad=nd_ass(o,q,w)!=0; Py_DECREF(p); if(bad) return NULL; Py_RETURN_NONE; }
static PyMethodDef nd_methods[]={{"clear",nd_clear_,METH_NOARGS},{"copy",nd_copy,METH_NOARGS},{"setdefault",nd_setdefault,METH_VARARGS},{"update",nd_update,METH_O},{"get",nd_get,METH_VARARGS},{"pop",nd_pop,METH_VARARGS},{"keys",nd_keys,METH_NOARGS},{"values",nd_values,METH_NOARGS},{"items",nd_items,METH_NOARGS},{0}};
static PyType_Slot nd_slots[]={{Py_tp_new,nd_new},{Py_tp_dealloc,nd_dealloc},{Py_tp_traverse,nd_traverse},{Py_tp_clear,nd_clear},{Py_mp_length,nd_len},{Py_mp_subscript,nd_sub},{Py_mp_ass_subscript,nd_ass},{Py_sq_contains,nd_contains},{Py_tp_iter,nd_iter},{Py_tp_repr,nd_repr},{Py_tp_richcompare,nd_rich},{Py_tp_hash,PyObject_HashNotImplemented},{Py_tp_methods,nd_methods},{0}};

/* ================= struct ================= */
#define ST(t) ((StructType*)(t))
static int st_traverse(PyObject*o,visitproc visit,void*arg){ StructType*t=ST(Py_TYPE(o)); Py_VISIT(t); cell*f=((StructObj*)o)->f; for(u64 m=t->objmask;m;m&=m-1) Py_VISIT(f[__builtin_ctzll(m)].o); return 0; }
static int st_clear(PyObject*o){ StructType*t=ST(Py_TYPE(o)); cell*f=((StructObj*)o)->f; for(u64 m=t->objmask;m;m&=m-1) Py_CLEAR(f[__builtin_ctzll(m)].o); for(u64 m=t->tintmask;m;m&=m-1) T_CLEAR(f[__builtin_ctzll(m)].i); return 0; }
/* Freed instances are kept per type (they keep their reference to the type). */
#define ST_MAXFREE 4096
static void st_dealloc(PyObject*o){ PyTypeObject*t=Py_TYPE(o); int gc=PyType_IS_GC(t);
    if(UNLIKELY(t->tp_finalize!=NULL)&&t->tp_dealloc==st_dealloc&&PyObject_CallFinalizerFromDealloc(o)<0) return;      /* __del__ (for classes made by Python it has been called already); it may keep the object */
    if(gc) PyObject_GC_UnTrack(o);
    st_clear(o);
    if(t->tp_dealloc==st_dealloc&&ST(t)->nfree<ST_MAXFREE&&!t->tp_finalize){ ((StructObj*)o)->f[0].o=ST(t)->freelist; ST(t)->freelist=o; ST(t)->nfree++; return; }
    t->tp_free(o); Py_DECREF(t); }
static PyObject*st_alloc(PyTypeObject*t){ PyObject*o=ST(t)->freelist;
    if(LIKELY(o!=NULL)){ ST(t)->freelist=((StructObj*)o)->f[0].o; ST(t)->nfree--; for(Py_ssize_t i=0;i<ST(t)->nslots;i++) ((StructObj*)o)->f[i].i=0;
        _Py_NewReference(o); if(PyType_IS_GC(t)) PyObject_GC_Track(o); return o; }
    return t->tp_alloc(t,0); }
static PyObject*st_new(PyTypeObject*t,PyObject*a,PyObject*k){ return t->tp_dealloc==st_dealloc?st_alloc(t):t->tp_alloc(t,0); }
static PyObject*tint_get(PyObject*o,void*c){ return box_tint(((StructObj*)o)->f[(intptr_t)c].i); }
static int tint_set(PyObject*o,PyObject*v,void*c){ if(!v){PyErr_SetString(PyExc_TypeError,"cannot delete");return -1;} tint t=tint_obj(v); if(t==ERR_TINT) return -1; tint old=((StructObj*)o)->f[(intptr_t)c].i; ((StructObj*)o)->f[(intptr_t)c].i=t; T_CLEAR(old); return 0; }
/* plain Python subclasses of a struct inherit its slot masks */
static PyObject*cls_hook;                                          /* cls_hook(class, attribute name or None for a new class) */
static int cls_event(PyObject*t,PyObject*n){ if(!cls_hook) return 0; PyObject*r=PyObject_CallFunctionObjArgs(cls_hook,t,n,NULL); if(!r) return -1; Py_DECREF(r); return 0; }
static PyObject*set_class_hook(PyObject*_,PyObject*f){ Py_XSETREF(cls_hook,Py_NewRef(f)); Py_RETURN_NONE; }
static int meta_setattro(PyObject*t,PyObject*n,PyObject*v){ if(PyUnicode_Check(n)&&cls_event(t,n)<0) return -1; return PyType_Type.tp_setattro(t,n,v); }
static int meta_init(PyObject*r,PyObject*a,PyObject*k){ if(PyType_Type.tp_init(r,a,k)<0) return -1; PyTypeObject*b=((PyTypeObject*)r)->tp_base; if(b&&PyObject_TypeCheck(b,RT.structmeta)){ ST(r)->objmask=ST(b)->objmask; ST(r)->tintmask=ST(b)->tintmask; ST(r)->nslots=ST(b)->nslots; memcpy(ST(r)->anc,ST(b)->anc,sizeof ST(r)->anc); ST(r)->depth=ST(b)->depth+1; if(ST(r)->depth<8) ST(r)->anc[ST(r)->depth]=(PyTypeObject*)r; } return cls_event(r,Py_None); }
/* fields with a declared object type: assignments from Python go through a check, so compiled code can trust what it loads */
typedef struct { Py_ssize_t slot; PyObject*name; PyObject*owner; PyTypeObject*good; int none; } FldC;      /* good, none: a type whose objects passed the test; did None? */
static PyObject*field_check; static int field_trust;
static PyObject*fld_get(PyObject*o,void*c){ PyObject*v=((StructObj*)o)->f[((FldC*)c)->slot].o; if(!v){ PyErr_SetObject(PyExc_AttributeError,((FldC*)c)->name); return NULL; } return Py_NewRef(v); }
static int fld_set(PyObject*o,PyObject*v,void*c){ FldC*f=c; if(v&&(f->none==2||Py_TYPE(v)==f->good||(v==Py_None&&f->none))) Py_INCREF(v);
    else if(v){ PyObject*w=v; field_trust=0; v=PyObject_CallFunctionObjArgs(field_check,f->owner,f->name,v,NULL); if(!v) return -1;
        if(field_trust==2) f->none=2; else if(field_trust&&v==w){ if(v==Py_None) f->none=1; else Py_XSETREF(f->good,(PyTypeObject*)Py_NewRef(Py_TYPE(v))); } }
     PyObject*old=((StructObj*)o)->f[f->slot].o; ((StructObj*)o)->f[f->slot].o=v; Py_XDECREF(old); return 0; }
static PyObject*trust_field(PyObject*_,PyObject*__){ field_trust++; Py_RETURN_NONE; }      /* from the test: what it says about this object holds for all of its type */
static PyObject*set_field_check(PyObject*_,PyObject*f){ Py_XSETREF(field_check,Py_NewRef(f)); Py_RETURN_NONE; }
/* int fields of exact modules (core/exact.py): what Python code puts there is remembered, and a value that compiled code does not expect is reported before it is stored */
typedef struct { Py_ssize_t slot; PyObject*name; i64 lo,hi,least,most; } NumC;
static PyObject*limit_hook;                                        /* limit_hook(object, name) */
static PyObject*num_get(PyObject*o,void*c){ return PyLong_FromLongLong(((StructObj*)o)->f[((NumC*)c)->slot].i); }
static int num_set(PyObject*o,PyObject*v,void*c){ NumC*n=c; if(!v){ PyErr_SetString(PyExc_TypeError,"cannot delete"); return -1; }
    if(!PyLong_Check(v)){ PyErr_Format(PyExc_TypeError,"field '%U' holds int, not %.100s",n->name,Py_TYPE(v)->tp_name); return -1; }
    i64 x=PyLong_AsLongLong(v); if(x==-1&&PyErr_Occurred()) return -1;
    if(x<n->lo) n->lo=x; if(x>n->hi) n->hi=x;
    if(UNLIKELY(x<n->least||x>n->most)&&limit_hook){ n->least=INT64_MIN; n->most=INT64_MAX; PyObject*r=PyObject_CallFunctionObjArgs(limit_hook,o,n->name,NULL); if(!r) return -1; Py_DECREF(r); }
    ((StructObj*)o)->f[n->slot].i=x; return 0; }
static NumC*num_of(PyObject*t,PyObject*name){ PyObject*d=PyObject_GetAttr(t,name); if(!d) return NULL; NumC*n=NULL;
    if(Py_IS_TYPE(d,&PyGetSetDescr_Type)&&((PyGetSetDescrObject*)d)->d_getset->set==num_set) n=((PyGetSetDescrObject*)d)->d_getset->closure; else PyErr_SetString(PyExc_TypeError,"not a number field"); Py_DECREF(d); return n; }
static PyObject*field_seen(PyObject*_,PyObject*a){ PyObject*t,*k; if(!PyArg_ParseTuple(a,"OO",&t,&k)) return NULL; NumC*n=num_of(t,k); return n?Py_BuildValue("LL",(long long)n->lo,(long long)n->hi):NULL; }
static PyObject*field_limit(PyObject*_,PyObject*a){ PyObject*t,*k; long long lo,hi; if(!PyArg_ParseTuple(a,"OOLL",&t,&k,&lo,&hi)) return NULL; NumC*n=num_of(t,k); if(!n) return NULL; n->least=lo; n->most=hi; Py_RETURN_NONE; }
static PyObject*set_limit_hook(PyObject*_,PyObject*f){ Py_XSETREF(limit_hook,Py_NewRef(f)); Py_RETURN_NONE; }
static PyType_Slot meta_slots[]={{Py_tp_init,meta_init},{Py_tp_setattro,meta_setattro},{0}};
static PyType_Spec meta_spec={"fastpy._rt.StructMeta",sizeof(StructType),0,Py_TPFLAGS_DEFAULT|Py_TPFLAGS_BASETYPE,meta_slots};
/* make_struct(name, base|None, [(fieldname, code[, slot])], first_slot, gc) ; code in i,l,u,d,?,O,t */
static PyObject*make_struct(PyObject*_,PyObject*a){ const char*name;PyObject*base,*fields;Py_ssize_t first;int gc; if(!PyArg_ParseTuple(a,"sOO!np",&name,&base,&PyList_Type,&fields,&first,&gc)) return NULL;
    Py_ssize_t n=PyList_GET_SIZE(fields); if(first+n>64){PyErr_SetString(PyExc_ValueError,"struct supports at most 64 fields");return NULL;}
    PyMemberDef*mem=PyMem_Calloc(n+1,sizeof*mem); PyGetSetDef*gs=PyMem_Calloc(n+1,sizeof*gs); int nm=0,ng=0; Py_ssize_t fresh=0; u64 om=0,tm=0; /* leaked on purpose: types live as long as the process */
    for(Py_ssize_t i=0;i<n;i++){ const char*fn;const char*c; Py_ssize_t s=-1; if(!PyArg_ParseTuple(PyList_GET_ITEM(fields,i),"ss|n",&fn,&c,&s)) return NULL; fn=strdup(fn); if(s<0) s=first+fresh++;       /* s: the place of a field of the base that gets another type */
        if(*c=='t'){ gs[ng++]=(PyGetSetDef){fn,tint_get,tint_set,NULL,(void*)s}; tm|=1ull<<s; }
        else if(*c=='l'){ NumC*nc=PyMem_Calloc(1,sizeof*nc); nc->slot=s; nc->name=PyUnicode_InternFromString(fn); nc->least=INT64_MIN; nc->most=INT64_MAX; gs[ng++]=(PyGetSetDef){fn,num_get,num_set,NULL,nc}; }
        else if(*c=='C'){ FldC*fc=PyMem_Calloc(1,sizeof*fc); fc->slot=s; fc->name=PyUnicode_InternFromString(fn); gs[ng++]=(PyGetSetDef){fn,fld_get,fld_set,NULL,fc}; om|=1ull<<s; }
        else { mem[nm++]=(PyMemberDef){fn,*c=='i'?T_LONGLONG:*c=='u'?T_ULONGLONG:*c=='d'?T_DOUBLE:*c=='?'?T_BOOL:T_OBJECT_EX,(Py_ssize_t)(offsetof(StructObj,f)+s*8),0,NULL}; if(*c=='O') om|=1ull<<s; } }
    n=fresh; PyType_Slot sl[10]; int q=0; sl[q++]=(PyType_Slot){Py_tp_new,st_new}; sl[q++]=(PyType_Slot){Py_tp_dealloc,st_dealloc}; sl[q++]=(PyType_Slot){Py_tp_members,mem}; if(ng) sl[q++]=(PyType_Slot){Py_tp_getset,gs}; if(gc){ sl[q++]=(PyType_Slot){Py_tp_traverse,st_traverse}; sl[q++]=(PyType_Slot){Py_tp_clear,st_clear}; } sl[q]=(PyType_Slot){0};
    PyType_Spec sp={strdup(name),(int)(offsetof(StructObj,f)+(first+n?first+n:1)*8),0,Py_TPFLAGS_DEFAULT|Py_TPFLAGS_BASETYPE|(gc?Py_TPFLAGS_HAVE_GC:0),sl};
    PyObject*t=PyType_FromMetaclass(RT.structmeta,NULL,&sp,base==Py_None?NULL:base); if(!t) return NULL;
    { const char*dot=strrchr(((PyTypeObject*)t)->tp_name,'.'); if(dot) ((PyTypeObject*)t)->tp_name=dot+1; }        /* as for classes made by Python: error messages have no module */
    u64 bo=0,bt=0; if(base!=Py_None){bo=ST(base)->objmask;bt=ST(base)->tintmask;} ST(t)->objmask=om|bo; ST(t)->tintmask=tm|bt; ST(t)->nslots=first+n;
    if(base!=Py_None){ memcpy(ST(t)->anc,ST(base)->anc,sizeof ST(t)->anc); ST(t)->depth=ST(base)->depth+1; } if(ST(t)->depth<8) ST(t)->anc[ST(t)->depth]=(PyTypeObject*)t;
    for(int i=0;i<ng;i++) if(gs[i].get==fld_get) ((FldC*)gs[i].closure)->owner=Py_NewRef(t);
    return t; }

/* ================= module variables ================= */
typedef struct { PyObject*d,*k,**slot; } GEnt;
static GEnt*gents; static int ngent,cgent,gwatch=-1;
typedef struct { PyObject*d,*k,*f; int two; } GWatch;                       /* f() is called when d[k] changes */
static GWatch*gws; static int ngw,cgw;
/* programs write to other variables of a watched module all the time: one bit tells that nobody waits for this one */
static u64 gbits[64];
static u64 g_bit(PyObject*d,PyObject*k){ Py_hash_t h=PyObject_Hash(k); if(h==-1) PyErr_Clear(); return ((u64)h^(u64)(uintptr_t)d>>4)&4095; }
static void g_note(PyObject*d,PyObject*k){ u64 b=g_bit(d,k); gbits[b>>6]|=1ull<<(b&63); }
static inline int g_same(PyObject*k,PyObject*key){ return k==key||PyObject_Hash(k)==PyObject_Hash(key)&&PyUnicode_Check(key)&&PyUnicode_Compare(k,key)==0; }
static PyTypeObject GCellType={ PyVarObject_HEAD_INIT(NULL,0) .tp_name="fastpy.cell",.tp_basicsize=sizeof(GCell),.tp_flags=Py_TPFLAGS_DEFAULT };
static GCell*gcells;                                               /* never freed: code may refer to them */
static int g_event(PyDict_WatchEvent ev,PyObject*d,PyObject*key,PyObject*nv){
    if(key&&ev<PyDict_EVENT_CLONED&&PyUnicode_CheckExact(key)){ u64 b=g_bit(d,key); if(!(gbits[b>>6]>>(b&63)&1)) return 0; }
    for(GCell*c=gcells;c;c=c->next) if(c->d==d&&(!key||ev>=PyDict_EVENT_CLONED||g_same(c->k,key))){ c->own=NULL; c->now=ev==PyDict_EVENT_MODIFIED?nv:NULL; if(ev==PyDict_EVENT_DEALLOCATED) c->d=NULL; }
    for(int i=0;i<ngw;i++) if(gws[i].d==d&&(!key||ev>=PyDict_EVENT_CLONED||g_same(gws[i].k,key))){
        PyObject*e=PyErr_GetRaisedException(),*r=gws[i].f==Py_None?Py_NewRef(Py_None):gws[i].two?PyObject_CallFunctionObjArgs(gws[i].f,gws[i].k,nv?nv:Py_None,NULL):PyObject_CallNoArgs(gws[i].f); if(r) Py_DECREF(r); else PyErr_WriteUnraisable(gws[i].f); PyErr_SetRaisedException(e); }
    for(int i=0;i<ngent;i++) if(gents[i].d==d&&(!key||ev>=PyDict_EVENT_CLONED||g_same(gents[i].k,key))) *gents[i].slot=ev==PyDict_EVENT_MODIFIED?nv:NULL;
    return 0; }
static PyObject*g_lookup(PyObject**slot,PyObject*d,PyObject*k){ PyObject*v=PyDict_GetItemWithError(d,k);
    if(!v){ static PyObject*bi; if(PyErr_Occurred()) return NULL; if(!bi) bi=PyImport_ImportModule("builtins"); return bi?PyDict_GetItemWithError(PyModule_GetDict(bi),k):NULL; }
    if(gwatch<0){ gwatch=PyDict_AddWatcher(g_event); if(gwatch<0){ PyErr_Clear(); gwatch=-1; return v; } }
    int i=0; while(i<ngent&&gents[i].slot!=slot) i++;
    if(i==ngent){ if(ngent==cgent){ GEnt*n=PyMem_Realloc(gents,(size_t)(cgent*2+64)*sizeof*n); if(!n) return v; gents=n; cgent=cgent*2+64; } if(PyDict_Watch(gwatch,d)<0){ PyErr_Clear(); return v; } g_note(d,k); gents[ngent++]=(GEnt){d,Py_NewRef(k),slot}; }
    return *slot=v; }

/* watch(dictionary, name, f, two=False): f() before the name gets another value; two: f(name, new value) */
static PyObject*watch(PyObject*_,PyObject*a){ PyObject*d,*k,*f; int two=0; if(!PyArg_ParseTuple(a,"O!UO|p",&PyDict_Type,&d,&k,&f,&two)) return NULL;
    if(gwatch<0&&(gwatch=PyDict_AddWatcher(g_event))<0) return NULL;
    for(int i=0;i<ngw;i++) if(gws[i].d==d&&PyUnicode_Compare(gws[i].k,k)==0&&PyObject_RichCompareBool(gws[i].f,f,Py_EQ)==1) Py_RETURN_NONE;
    if(ngw==cgw){ GWatch*n=PyMem_Realloc(gws,(size_t)(cgw*2+64)*sizeof*n); if(!n) return PyErr_NoMemory(); gws=n; cgw=cgw*2+64; }
    if(PyDict_Watch(gwatch,d)<0) return NULL;
    for(GCell*c=gcells;c;c=c->next) if(c->d==d&&g_same(c->k,k)){ c->fixed=1; c->own=NULL; }
    g_note(d,k); gws[ngw++]=(GWatch){d,Py_NewRef(k),Py_NewRef(f),two}; Py_RETURN_NONE; }
/* gcell(dictionary, name) -> the cell */
static PyObject*gcell(PyObject*_,PyObject*a){ PyObject*d,*k; if(!PyArg_ParseTuple(a,"O!U",&PyDict_Type,&d,&k)) return NULL;
    for(GCell*c=gcells;c;c=c->next) if(c->d==d&&g_same(c->k,k)) return Py_NewRef(c);
    if(PyType_Ready(&GCellType)<0||gwatch<0&&(gwatch=PyDict_AddWatcher(g_event))<0||PyDict_Watch(gwatch,d)<0) return NULL;
    GCell*c=PyObject_New(GCell,&GCellType); if(!c) return NULL; c->now=c->own=NULL; c->d=d; c->k=Py_NewRef(k); c->fixed=0; for(int i=0;i<ngw;i++) if(gws[i].d==d&&g_same(gws[i].k,k)) c->fixed=1;
    g_note(d,k); c->next=gcells; gcells=c; return Py_NewRef(c); }

/* ================= generators ================= */
#define GEN(o) ((Gen*)(o))
static void*gen_new(size_t sz,int coro){ return PyType_GenericAlloc(coro?RT.corotype:RT.gentype,(Py_ssize_t)(sz-sizeof(Gen))); }
static void gen_failed(void){ if(!PyErr_ExceptionMatches(PyExc_StopIteration)) return; PyObject*e=PyErr_GetRaisedException(); PyErr_SetString(PyExc_RuntimeError,"generator raised StopIteration"); PyObject*r=PyErr_GetRaisedException(); PyException_SetCause(r,Py_NewRef(e)); PyException_SetContext(r,e); PyErr_SetRaisedException(r); }
static int gen_traverse(PyObject*o,visitproc visit,void*arg){ Gen*g=GEN(o); Py_VISIT(Py_TYPE(o)); Py_VISIT(g->retval); Py_VISIT(g->thrown); Py_VISIT(g->sent); return g->trav?g->trav(g,visit,arg):0; }
static int gen_clear(PyObject*o){ Gen*g=GEN(o); if(g->clear&&g->state!=-1) g->clear(g); Py_CLEAR(g->retval); Py_CLEAR(g->thrown); Py_CLEAR(g->sent); return 0; }
static PyObject*gen_iternext(PyObject*o){ Gen*g=GEN(o); int was=g->state; PyObject*r=g->boxed(g); if(r||was==-1||PyErr_Occurred()) return r;
    if(g->retval){ PyObject*v=g->retval; g->retval=NULL; PyObject*x=PyObject_CallOneArg(PyExc_StopIteration,v); Py_DECREF(v); if(x){ PyErr_SetObject(PyExc_StopIteration,x); Py_DECREF(x); } }
    return NULL; }
static PyObject*gen_stop(PyObject*r){ if(!r&&!PyErr_Occurred()) PyErr_SetNone(PyExc_StopIteration); return r; }
static PyObject*gen_send(PyObject*o,PyObject*v){ Gen*g=GEN(o); if(g->state==0&&v!=Py_None){ PyErr_SetString(PyExc_TypeError,"can't send non-None value to a just-started generator"); return NULL; }
    if(g->state>0) Py_XSETREF(g->sent,Py_NewRef(v)); return gen_stop(gen_iternext(o)); }
static PyObject*gen_raise(PyObject*o,PyObject*e){ Gen*g=GEN(o); /* steals e */
    if(g->state>0){ g->thrown=e; return gen_iternext(o); }
    if(g->state==0) g->clear(g); else if(g->state==-1){ Py_DECREF(e); PyErr_SetString(PyExc_ValueError,"generator already executing"); return NULL; }
    PyErr_SetRaisedException(e); return NULL; }
static PyObject*gen_throw(PyObject*o,PyObject*a){ PyObject*t,*v=Py_None,*tb=Py_None,*e; if(!PyArg_ParseTuple(a,"O|OO",&t,&v,&tb)) return NULL;
    if(PyExceptionClass_Check(t)) e=v==Py_None?PyObject_CallNoArgs(t):PyObject_IsInstance(v,t)==1?Py_NewRef(v):PyTuple_Check(v)?PyObject_Call(t,v,NULL):PyObject_CallOneArg(t,v);
    else if(PyExceptionInstance_Check(t)) e=Py_NewRef(t); else { PyErr_Format(PyExc_TypeError,"exceptions must be classes or instances deriving from BaseException, not %s",Py_TYPE(t)->tp_name); return NULL; }
    if(!e) return NULL; if(tb!=Py_None&&PyException_SetTraceback(e,tb)){ Py_DECREF(e); return NULL; } return gen_stop(gen_raise(o,e)); }
static PyObject*gen_close(PyObject*o,PyObject*_){ Gen*g=GEN(o); if(g->state==0){ g->clear(g); Py_RETURN_NONE; } if(g->state==-2) Py_RETURN_NONE;
    PyObject*e=PyObject_CallNoArgs(PyExc_GeneratorExit); if(!e) return NULL; PyObject*r=gen_raise(o,e);
    if(r){ Py_DECREF(r); PyErr_SetString(PyExc_RuntimeError,"generator ignored GeneratorExit"); return NULL; }
    if(!PyErr_Occurred()) Py_RETURN_NONE; if(PyErr_ExceptionMatches(PyExc_StopIteration)){ PyObject*x=PyErr_GetRaisedException(),*v=PyObject_GetAttrString(x,"value"); Py_DECREF(x); return v; }
    if(PyErr_ExceptionMatches(PyExc_GeneratorExit)){ PyErr_Clear(); Py_RETURN_NONE; } return NULL; }
static void gen_finalize(PyObject*o){ Gen*g=GEN(o); if(!g->fin||g->state<=0) return; PyObject*s=PyErr_GetRaisedException(); PyObject*r=gen_close(o,NULL); if(!r) PyErr_WriteUnraisable(o); Py_XDECREF(r); PyErr_SetRaisedException(s); }
static void gen_dealloc(PyObject*o){ PyTypeObject*t=Py_TYPE(o); if(GEN(o)->fin&&GEN(o)->state>0&&PyObject_CallFinalizerFromDealloc(o)) return; PyObject_GC_UnTrack(o); Py_TRASHCAN_BEGIN(o,gen_dealloc) gen_clear(o); t->tp_free(o); Py_DECREF(t); Py_TRASHCAN_END }
static PyObject*gen_repr(PyObject*o){ return PyUnicode_FromFormat("<generator object %U at %p>",GEN(o)->name,o); }
static int gen_delegate(Gen*g,PyObject*it,PyObject**out){ PyObject*r=NULL;
    if(g->thrown){ PyObject*e=g->thrown; g->thrown=NULL;
        if(PyErr_GivenExceptionMatches(e,PyExc_GeneratorExit)){ PyObject*m=NULL; if(PyObject_GetOptionalAttrString(it,"close",&m)<0){ Py_DECREF(e); return -1; } if(m){ PyObject*x=PyObject_CallNoArgs(m); Py_DECREF(m); if(!x){ Py_DECREF(e); return -1; } Py_DECREF(x); } PyErr_SetRaisedException(e); return -1; }
        PyObject*m=NULL; if(PyObject_GetOptionalAttrString(it,"throw",&m)<0){ Py_DECREF(e); return -1; } if(!m){ PyErr_SetRaisedException(e); return -1; } r=PyObject_CallOneArg(m,e); Py_DECREF(m); Py_DECREF(e); }
    else { PyObject*v=g->sent; g->sent=NULL; r=PyObject_CallMethod(it,"send","O",v); Py_DECREF(v); }
    if(r){ Py_XSETREF(*out,r); return 1; }
    if(!PyErr_ExceptionMatches(PyExc_StopIteration)) return -1;
    PyObject*x=PyErr_GetRaisedException(); if(Py_TYPE(it)==RT.gentype) Py_XSETREF(GEN(it)->retval,PyObject_GetAttrString(x,"value")); Py_DECREF(x); return 0; }
static PyObject*gen_result(PyObject*it){ if(Py_TYPE(it)==RT.gentype) return Py_NewRef(GEN(it)->retval?GEN(it)->retval:Py_None);
    if(PyGen_Check(it)){ PyErr_SetString(PyExc_NotImplementedError,"the value of `yield from` an interpreted generator is not available"); return NULL; } return Py_NewRef(Py_None); }
static PyMethodDef gen_methods[]={{"send",gen_send,METH_O},{"throw",gen_throw,METH_VARARGS},{"close",gen_close,METH_NOARGS},{0}};
/* name: the qualified one */
static PyObject*gen_qualname(PyObject*o,void*c){ PyObject*n=GEN(o)->name; return Py_NewRef(n?n:Py_None); }
static PyObject*gen_name(PyObject*o,void*c){ PyObject*n=GEN(o)->name; if(!n) return Py_NewRef(Py_None); Py_ssize_t k=PyUnicode_GET_LENGTH(n),i=PyUnicode_FindChar(n,'.',0,k,-1); return i<0?Py_NewRef(n):PyUnicode_Substring(n,i+1,k); }
static PyGetSetDef gen_members[]={{"__name__",gen_name},{"__qualname__",gen_qualname},{0}};
static PyType_Slot gen_slots[]={{Py_tp_dealloc,gen_dealloc},{Py_tp_finalize,gen_finalize},{Py_tp_traverse,gen_traverse},{Py_tp_clear,gen_clear},{Py_tp_iter,PyObject_SelfIter},{Py_tp_iternext,gen_iternext},{Py_tp_repr,gen_repr},{Py_tp_methods,gen_methods},{Py_tp_getset,gen_members},{0}};
static PyObject*coro_repr(PyObject*o){ return PyUnicode_FromFormat("<coroutine object %U at %p>",GEN(o)->name,o); }
static PyType_Slot coro_slots[]={{Py_tp_dealloc,gen_dealloc},{Py_tp_finalize,gen_finalize},{Py_tp_traverse,gen_traverse},{Py_tp_clear,gen_clear},{Py_am_await,PyObject_SelfIter},{Py_tp_iternext,gen_iternext},{Py_tp_repr,coro_repr},{Py_tp_methods,gen_methods},{Py_tp_getset,gen_members},{0}};
static PyType_Spec coro_spec={"fastpy.coroutine",sizeof(Gen),1,Py_TPFLAGS_DEFAULT|Py_TPFLAGS_HAVE_GC|Py_TPFLAGS_DISALLOW_INSTANTIATION,coro_slots};
static PyType_Spec gen_spec={"fastpy.generator",sizeof(Gen),1,Py_TPFLAGS_DEFAULT|Py_TPFLAGS_HAVE_GC|Py_TPFLAGS_DISALLOW_INSTANTIATION,gen_slots};

/* ================= signatures, cells, closures ================= */
static PyTypeObject*sig_t,*cell_t,*clo_t; static PyObject*clo_hook;
static PyObject*sig_new(PyTypeObject*t,PyObject*a,PyObject*k){ PyObject*names,*info; int argc,po,ko,va,vk; if(!PyArg_ParseTuple(a,"O!iiiiiO",&PyTuple_Type,&names,&argc,&po,&ko,&va,&vk,&info)) return NULL;
    Sig*s=(Sig*)t->tp_alloc(t,0); if(!s) return NULL; s->names=Py_NewRef(names); s->argc=argc; s->posonly=po; s->kwonly=ko; s->varargs=va; s->varkw=vk; s->nfull=argc+ko+va+vk; s->info=Py_NewRef(info); return (PyObject*)s; }
static int sig_traverse(PyObject*o,visitproc visit,void*arg){ Py_VISIT(Py_TYPE(o)); Py_VISIT(((Sig*)o)->names); Py_VISIT(((Sig*)o)->info); return 0; }
static int sig_clear(PyObject*o){ Py_CLEAR(((Sig*)o)->info); return 0; }
static void sig_dealloc(PyObject*o){ PyTypeObject*t=Py_TYPE(o); PyObject_GC_UnTrack(o); Py_XDECREF(((Sig*)o)->names); Py_XDECREF(((Sig*)o)->info); t->tp_free(o); Py_DECREF(t); }
static PyMemberDef sig_members[]={{"info",T_OBJECT,offsetof(Sig,info),0},{"names",T_OBJECT,offsetof(Sig,names),READONLY},{0}};
static PyType_Slot sig_slots[]={{Py_tp_new,sig_new},{Py_tp_dealloc,sig_dealloc},{Py_tp_traverse,sig_traverse},{Py_tp_clear,sig_clear},{Py_tp_members,sig_members},{0}};
static PyType_Spec sig_spec={"fastpy._rt.Sig",sizeof(Sig),0,Py_TPFLAGS_DEFAULT|Py_TPFLAGS_HAVE_GC,sig_slots};

/* Fill out[0..nfull) with borrowed references; own[0], own[1] are the new *args tuple and **kwargs dict. 1 ok, 0 the call does not match, -1 error */
static int sig_bind(Sig*s,PyObject*dflt,PyObject*kwd,PyObject*const*args,Py_ssize_t n,PyObject*kw,PyObject**out,PyObject**own){
    int np=s->argc+s->kwonly; Py_ssize_t nk=kw?PyTuple_GET_SIZE(kw):0; own[0]=own[1]=NULL;
    if(n>s->argc&&!s->varargs) return 0;
    Py_ssize_t m=n<s->argc?n:s->argc; for(Py_ssize_t i=0;i<m;i++) out[i]=args[i]; for(int i=(int)m;i<np;i++) out[i]=NULL;
    if(s->varkw&&!(own[1]=PyDict_New())) return -1;
    for(Py_ssize_t j=0;j<nk;j++){ PyObject*k=PyTuple_GET_ITEM(kw,j); int i;
        for(i=s->posonly;i<np;i++) if(PyTuple_GET_ITEM(s->names,i)==k) break;
        if(i==np) for(i=s->posonly;i<np;i++) if(PyUnicode_Compare(PyTuple_GET_ITEM(s->names,i),k)==0) break;
        if(i<np){ if(out[i]) return 0; out[i]=args[n+j]; }
        else if(!own[1]) return 0; else if(PyDict_SetItem(own[1],k,args[n+j])) return -1; }
    int nd=dflt&&PyTuple_Check(dflt)?(int)PyTuple_GET_SIZE(dflt):0;
    for(int i=(int)m;i<s->argc;i++) if(!out[i]){ int d=i-(s->argc-nd); if(d<0) return 0; out[i]=PyTuple_GET_ITEM(dflt,d); }
    for(int i=s->argc;i<np;i++) if(!out[i]){ PyObject*v=kwd&&PyDict_Check(kwd)?PyDict_GetItemWithError(kwd,PyTuple_GET_ITEM(s->names,i)):NULL; if(!v) return PyErr_Occurred()?-1:0; out[i]=v; }
    int at=np; if(s->varargs){ PyObject*t=PyTuple_New(n>s->argc?n-s->argc:0); if(!t) return -1; for(Py_ssize_t i=s->argc;i<n;i++) PyTuple_SET_ITEM(t,i-s->argc,Py_NewRef(args[i])); own[0]=out[at++]=t; }
    if(s->varkw) out[at]=own[1];
    return 1; }

static int fc_traverse(PyObject*o,visitproc visit,void*arg){ FpCell*c=(FpCell*)o; Py_VISIT(Py_TYPE(o)); if(c->kind=='O') Py_VISIT(CELLV(PyObject*,c)); return 0; }
static int fc_clear(PyObject*o){ FpCell*c=(FpCell*)o; c->set=0; if(c->kind=='O') Py_CLEAR(CELLV(PyObject*,c)); else if(c->kind=='t') T_CLEAR(CELLV(tint,c)); return 0; }
static void fc_dealloc(PyObject*o){ PyTypeObject*t=Py_TYPE(o); PyObject_GC_UnTrack(o); fc_clear(o); t->tp_free(o); Py_DECREF(t); }
static PyType_Slot fc_slots[]={{Py_tp_dealloc,fc_dealloc},{Py_tp_traverse,fc_traverse},{Py_tp_clear,fc_clear},{0}};
static PyType_Spec fc_spec={"fastpy._rt.cell",sizeof(FpCell),0,Py_TPFLAGS_DEFAULT|Py_TPFLAGS_HAVE_GC|Py_TPFLAGS_DISALLOW_INSTANTIATION,fc_slots};
static PyObject*cell_new(int kind){ PyObject*o=cell_t->tp_alloc(cell_t,0); if(o) ((FpCell*)o)->kind=(char)kind; return o; }

#define CLO(o) ((Closure*)(o))
static PyObject*clo_error(PyObject*self,PyObject*const*args,Py_ssize_t n,PyObject*kw){ /* let a real function with this signature raise its TypeError */
    PyObject*t=PyTuple_New(n),*d=PyDict_New(),*r=NULL; if(!t||!d) goto end; for(Py_ssize_t i=0;i<n;i++) PyTuple_SET_ITEM(t,i,Py_NewRef(args[i]));
    if(kw) for(Py_ssize_t i=0;i<PyTuple_GET_SIZE(kw);i++) if(PyDict_SetItem(d,PyTuple_GET_ITEM(kw,i),args[n+i])) goto end;
    r=PyObject_CallFunction(clo_hook,"OOO",self,t,d);
 end: Py_XDECREF(t); Py_XDECREF(d); if(r){ Py_DECREF(r); PyErr_SetString(PyExc_TypeError,"arguments do not match the signature"); } return NULL; }
static PyObject*clo_vc(PyObject*self,PyObject*const*args,size_t nf,PyObject*kw){ Closure*c=CLO(self); Sig*s=c->sig; Py_ssize_t n=PyVectorcall_NARGS(nf),nc=Py_SIZE(c);
    PyObject*small[24],**a=small,*own[2]={NULL,NULL},*r=NULL; if(nc+s->nfull>24&&!(a=PyMem_Malloc((size_t)(nc+s->nfull)*sizeof*a))) return PyErr_NoMemory();
    for(Py_ssize_t i=0;i<nc;i++) a[i]=c->caps[i];
    if(LIKELY(!kw&&n==s->argc&&s->nfull==s->argc)){ for(Py_ssize_t i=0;i<n;i++) a[nc+i]=args[i]; r=c->entry(a,nc+n); }
    else { int ok=sig_bind(s,c->defaults,c->kwdefaults,args,n,kw,a+nc,own); if(ok>0) r=c->entry(a,nc+s->nfull); else if(!ok) clo_error(self,args,n,kw); Py_XDECREF(own[0]); Py_XDECREF(own[1]); }
    if(a!=small) PyMem_Free(a);
    if(UNLIKELY(r==RT.mismatch)){ Py_DECREF(r); PyErr_SetString(PyExc_TypeError,"argument type does not match the compiled function"); return NULL; }
    return r; }
static PyObject*closure_new(PyObject*sig,jit_entry e,int n,PyObject**caps,PyObject*d,PyObject*kd){ Closure*c=(Closure*)clo_t->tp_alloc(clo_t,n); if(!c) return NULL;
    c->vc=clo_vc; c->entry=e; c->sig=(Sig*)Py_NewRef(sig); c->defaults=Py_XNewRef(d); c->kwdefaults=Py_XNewRef(kd); for(int i=0;i<n;i++) c->caps[i]=Py_NewRef(caps[i]); return (PyObject*)c; }
static int clo_traverse(PyObject*o,visitproc visit,void*arg){ Closure*c=CLO(o); Py_VISIT(Py_TYPE(o)); Py_VISIT(c->sig); Py_VISIT(c->defaults); Py_VISIT(c->kwdefaults); Py_VISIT(c->dict); for(Py_ssize_t i=0;i<Py_SIZE(c);i++) Py_VISIT(c->caps[i]); return 0; }
static int clo_clear(PyObject*o){ Closure*c=CLO(o); Py_CLEAR(c->defaults); Py_CLEAR(c->kwdefaults); Py_CLEAR(c->dict); return 0; }     /* cells break the cycles; captured values stay valid */
static void clo_dealloc(PyObject*o){ Closure*c=CLO(o); PyTypeObject*t=Py_TYPE(o); PyObject_GC_UnTrack(o); if(c->weak) PyObject_ClearWeakRefs(o); Py_TRASHCAN_BEGIN(o,clo_dealloc) clo_clear(o); Py_CLEAR(c->sig); for(Py_ssize_t i=0;i<Py_SIZE(c);i++) Py_CLEAR(c->caps[i]); t->tp_free(o); Py_DECREF(t); Py_TRASHCAN_END }
static PyObject*clo_getattro(PyObject*o,PyObject*n){ Closure*c=CLO(o); if(c->dict){ PyObject*v=PyDict_GetItemWithError(c->dict,n); if(v) return Py_NewRef(v); if(PyErr_Occurred()) return NULL; }
    if(PyUnicode_Check(n)&&PyUnicode_GET_LENGTH(n)>4&&PyUnicode_READ_CHAR(n,0)=='_'&&!PyUnicode_EqualToUTF8(n,"__class__")&&!PyUnicode_EqualToUTF8(n,"__dict__")&&!PyUnicode_EqualToUTF8(n,"__call__")&&!PyUnicode_EqualToUTF8(n,"__vectorcalloffset__")){
        PyObject*r=PyObject_CallFunction(clo_hook,"OO",o,n); if(r||!PyErr_ExceptionMatches(PyExc_AttributeError)) return r; PyErr_Clear(); }
    return PyObject_GenericGetAttr(o,n); }
static PyObject*jf_get(PyObject*o,PyObject*i,PyObject*t);
static PyObject*clo_repr(PyObject*o){ PyObject*q=PyObject_GetAttrString(o,"__qualname__"); if(!q) return NULL; PyObject*r=PyUnicode_FromFormat("<function %S at %p>",q,o); Py_DECREF(q); return r; }
static PyMemberDef clo_members[]={{"sig",T_OBJECT,offsetof(Closure,sig),READONLY},{"__defaults__",T_OBJECT,offsetof(Closure,defaults),0},{"__kwdefaults__",T_OBJECT,offsetof(Closure,kwdefaults),0},{"__vectorcalloffset__",T_PYSSIZET,offsetof(Closure,vc),READONLY},{"__dictoffset__",T_PYSSIZET,offsetof(Closure,dict),READONLY},{"__weaklistoffset__",T_PYSSIZET,offsetof(Closure,weak),READONLY},{0}};
static PyGetSetDef clo_getset[]={{"__dict__",PyObject_GenericGetDict,PyObject_GenericSetDict,NULL,NULL},{0}};
static PyType_Slot clo_slots[]={{Py_tp_call,PyVectorcall_Call},{Py_tp_dealloc,clo_dealloc},{Py_tp_traverse,clo_traverse},{Py_tp_clear,clo_clear},{Py_tp_descr_get,jf_get},{Py_tp_getattro,clo_getattro},{Py_tp_repr,clo_repr},{Py_tp_members,clo_members},{Py_tp_getset,clo_getset},{0}};
static PyType_Spec clo_spec={"fastpy.function",offsetof(Closure,caps),sizeof(PyObject*),Py_TPFLAGS_DEFAULT|Py_TPFLAGS_HAVE_GC|Py_TPFLAGS_HAVE_VECTORCALL|Py_TPFLAGS_METHOD_DESCRIPTOR|Py_TPFLAGS_DISALLOW_INSTANTIATION,clo_slots};
static PyObject*set_closure_hook(PyObject*_,PyObject*f){ Py_XSETREF(clo_hook,Py_NewRef(f)); Py_RETURN_NONE; }

static int kw_merge(PyObject*d,PyObject*m){ PyObject*tmp=NULL; if(!PyDict_Check(m)){ tmp=PyDict_New(); if(!tmp) return -1; if(PyDict_Update(tmp,m)){ if(PyErr_ExceptionMatches(PyExc_AttributeError)) PyErr_Format(PyExc_TypeError,"argument after ** must be a mapping, not %.200s",Py_TYPE(m)->tp_name); Py_DECREF(tmp); return -1; } m=tmp; }
    Py_ssize_t p=0; PyObject*k,*v; int r=0; while(!r&&PyDict_Next(m,&p,&k,&v)){ if(!PyUnicode_Check(k)){ PyErr_SetString(PyExc_TypeError,"keywords must be strings"); r=-1; break; }
        int c=PyDict_Contains(d,k); if(c){ if(c>0) PyErr_Format(PyExc_TypeError,"got multiple values for keyword argument '%U'",k); r=-1; } else r=PyDict_SetItem(d,k,v); }
    Py_XDECREF(tmp); return r; }
static int dict_update(PyObject*d,PyObject*m){ if(!PyDict_Update(d,m)) return 0; if(PyErr_ExceptionMatches(PyExc_AttributeError)) PyErr_Format(PyExc_TypeError,"'%.200s' object is not a mapping",Py_TYPE(m)->tp_name); return -1; }
static int set_update(PyObject*s,PyObject*it){ PyObject*r=PyObject_CallMethod(s,"update","O",it); if(!r) return -1; Py_DECREF(r); return 0; }
static int list_extend(PyObject*l,PyObject*it,int call){ PyObject*r=PySequence_InPlaceConcat(l,it); if(r){ Py_DECREF(r); return 0; }
    if(PyErr_ExceptionMatches(PyExc_TypeError)&&!Py_TYPE(it)->tp_iter&&!PySequence_Check(it)) PyErr_Format(PyExc_TypeError,call?"Value after * must be an iterable, not %.200s":"Value after * must be an iterable, not %.200s",Py_TYPE(it)->tp_name); return -1; }
static int unpack_ex(PyObject*v,int b,int a,PyObject**out){ if(!Py_TYPE(v)->tp_iter&&!PySequence_Check(v)){ PyErr_Format(PyExc_TypeError,"cannot unpack non-iterable %.200s object",Py_TYPE(v)->tp_name); return -1; }
    PyObject*l=PySequence_List(v); if(!l) return -1; Py_ssize_t n=PyList_GET_SIZE(l);
    if(n<a+b){ PyErr_Format(PyExc_ValueError,"not enough values to unpack (expected at least %d, got %zd)",a+b,n); Py_DECREF(l); return -1; }
    PyObject*m=PyList_GetSlice(l,b,n-a); if(!m){ Py_DECREF(l); return -1; }
    for(int i=0;i<b;i++) out[i]=Py_NewRef(PyList_GET_ITEM(l,i)); out[b]=m; for(int i=0;i<a;i++) out[b+1+i]=Py_NewRef(PyList_GET_ITEM(l,n-a+i)); Py_DECREF(l); return 0; }
static void raise_from(PyObject*x,PyObject*c){ PyObject*e=PyExceptionClass_Check(x)?PyObject_CallNoArgs(x):Py_NewRef(x),*q=NULL; if(!e) return;
    if(!PyExceptionInstance_Check(e)){ PyErr_SetString(PyExc_TypeError,"exceptions must derive from BaseException"); Py_DECREF(e); return; }
    if(PyExceptionClass_Check(c)){ q=PyObject_CallNoArgs(c); if(!q){ Py_DECREF(e); return; } if(!PyExceptionInstance_Check(q)){ PyErr_Format(PyExc_TypeError,"calling %R should have returned an instance of BaseException, not %R",c,Py_TYPE(q)); Py_DECREF(q); Py_DECREF(e); return; } }
    else if(PyExceptionInstance_Check(c)) q=Py_NewRef(c); else if(c!=Py_None){ PyErr_SetString(PyExc_TypeError,"exception causes must derive from BaseException"); Py_DECREF(e); return; }
    PyException_SetCause(e,q); PyErr_SetObject((PyObject*)Py_TYPE(e),e); Py_DECREF(e); }
static int yf_step(Gen*g,PyObject*it,PyObject**out){ PyObject*r=NULL; PySendResult s;
    if(g->thrown){ PyObject*e=g->thrown; g->thrown=NULL; PyObject*m=NULL;
        if(PyErr_GivenExceptionMatches(e,PyExc_GeneratorExit)){ if(PyObject_GetOptionalAttrString(it,"close",&m)<0){ Py_DECREF(e); return -1; } if(m){ PyObject*x=PyObject_CallNoArgs(m); Py_DECREF(m); if(!x){ Py_DECREF(e); return -1; } Py_DECREF(x); } PyErr_SetRaisedException(e); return -1; }
        if(PyObject_GetOptionalAttrString(it,"throw",&m)<0){ Py_DECREF(e); return -1; } if(!m){ PyErr_SetRaisedException(e); return -1; }
        r=PyObject_CallOneArg(m,e); Py_DECREF(m); Py_DECREF(e);
        if(r) s=PYGEN_NEXT; else if(PyErr_ExceptionMatches(PyExc_StopIteration)){ PyObject*x=PyErr_GetRaisedException(); r=PyObject_GetAttrString(x,"value"); Py_DECREF(x); s=r?PYGEN_RETURN:PYGEN_ERROR; } else s=PYGEN_ERROR; }
    else { PyObject*v=g->sent?g->sent:Py_NewRef(Py_None); g->sent=NULL; s=PyIter_Send(it,v,&r); Py_DECREF(v); }
    if(s==PYGEN_ERROR) return -1; Py_XSETREF(*out,r); return s==PYGEN_NEXT; }
static PyObject*await_iter(PyObject*o){ if(PyCoro_CheckExact(o)||Py_TYPE(o)==RT.corotype) return Py_NewRef(o);
    if(PyGen_CheckExact(o)&&(((PyCodeObject*)PyGen_GetCode((PyGenObject*)o))->co_flags&CO_ITERABLE_COROUTINE)) return Py_NewRef(o);
    unaryfunc f=Py_TYPE(o)->tp_as_async?Py_TYPE(o)->tp_as_async->am_await:NULL; if(!f){ PyErr_Format(PyExc_TypeError,"'%.100s' object can't be awaited",Py_TYPE(o)->tp_name); return NULL; }
    PyObject*r=f(o); if(r&&!PyIter_Check(r)){ PyErr_Format(PyExc_TypeError,"__await__() returned non-iterator of type '%.100s'",Py_TYPE(r)->tp_name); Py_CLEAR(r); } return r; }

/* ================= JitFunc ================= */
static PyObject*outdated(PyObject*m,PyObject*_){ RT.epoch++; Py_RETURN_NONE; }
static PyObject*say_plain,*say_again;                            /* answers of the hook: Python should run the function; the call should be tried again.  Not done by the hook itself, whose frame would be in the way */
static PyObject*jf_vc(PyObject*,PyObject*const*,size_t,PyObject*);
/* hook(jitfunc, args, kwargs, full): compile / respecialise / fall back to the interpreter. full: every parameter in order, or None if the call does not match */
static PyObject*enter(jit_entry f,PyObject*const*a,Py_ssize_t n){ int p=RT.promoted; RT.promoted=0; RT.blocked++; PyObject*r=f(a,n); RT.blocked--; RT.promoted|=p; return r; }
static PyObject*jf_slow(PyObject*self,PyObject*const*args,Py_ssize_t n,PyObject*kw){ JitFunc*f=(JitFunc*)self; Sig*s=f->sig; PyObject*t=NULL,*d=NULL,*q=NULL,*r=NULL,*small[24],**a=small,*own[2]={NULL,NULL};
    if(s&&f->hook!=Py_None){ if(s->nfull>24&&!(a=PyMem_Malloc((size_t)s->nfull*sizeof*a))) return PyErr_NoMemory(); int py=PyFunction_Check(f->func);
        int ok=sig_bind(s,py?PyFunction_GET_DEFAULTS(f->func):NULL,py?PyFunction_GET_KW_DEFAULTS(f->func):NULL,args,n,kw,a,own); if(ok<0) goto end;
        if(ok){ if(f->entry&&(kw||n!=f->nparams)){ r=enter(f->entry,a,s->nfull); if(r!=RT.mismatch) goto end; f->restarts++; Py_CLEAR(r); } q=PyTuple_New(s->nfull); if(!q) goto end; for(int i=0;i<s->nfull;i++) PyTuple_SET_ITEM(q,i,Py_NewRef(a[i])); } }
    t=PyTuple_New(n); if(!t) goto end; for(Py_ssize_t i=0;i<n;i++) PyTuple_SET_ITEM(t,i,Py_NewRef(args[i]));
    if(kw){ d=PyDict_New(); if(!d) goto end; for(Py_ssize_t i=0;i<PyTuple_GET_SIZE(kw);i++) if(PyDict_SetItem(d,PyTuple_GET_ITEM(kw,i),args[n+i])) goto end; }
    if(f->hook==Py_None) r=PyObject_Call(f->func,t,d); else r=PyObject_CallFunctionObjArgs(f->hook,self,t,d?d:Py_None,q?q:Py_None,NULL);
    if(r==say_plain){ Py_DECREF(r); r=PyObject_Call(f->func,t,d); } else if(r==say_again){ Py_DECREF(r); r=jf_vc(self,args,(size_t)n,kw); }
 end: if(a!=small) PyMem_Free(a); Py_XDECREF(own[0]); Py_XDECREF(own[1]); Py_XDECREF(t); Py_XDECREF(d); Py_XDECREF(q); return r; }
static PyObject*jf_vc(PyObject*self,PyObject*const*args,size_t nf,PyObject*kw){ JitFunc*f=(JitFunc*)self; Py_ssize_t n=PyVectorcall_NARGS(nf);
    if(LIKELY(f->entry&&!kw&&n==f->nparams)){ PyObject*r=enter(f->entry,args,n); if(LIKELY(r!=RT.mismatch)) return r; f->restarts++; Py_DECREF(r); }
    return jf_slow(self,args,n,kw); }
static PyObject*jf_new(PyTypeObject*t,PyObject*a,PyObject*k){ PyObject*fn,*hook; if(!PyArg_ParseTuple(a,"OO",&fn,&hook)) return NULL; JitFunc*f=(JitFunc*)t->tp_alloc(t,0); if(!f) return NULL; f->vc=jf_vc; f->func=Py_NewRef(fn); f->hook=Py_NewRef(hook); return (PyObject*)f; }
static int jf_traverse(PyObject*o,visitproc visit,void*arg){ JitFunc*f=(JitFunc*)o; Py_VISIT(Py_TYPE(o));Py_VISIT(f->func);Py_VISIT(f->hook);Py_VISIT(f->dict);Py_VISIT(f->sig);return 0; }
static int jf_clear(PyObject*o){ JitFunc*f=(JitFunc*)o; Py_CLEAR(f->func);Py_CLEAR(f->hook);Py_CLEAR(f->dict);Py_CLEAR(f->sig);return 0; }
static void jf_dealloc(PyObject*o){ PyTypeObject*t=Py_TYPE(o); PyObject_GC_UnTrack(o); if(((JitFunc*)o)->weak) PyObject_ClearWeakRefs(o); jf_clear(o); t->tp_free(o); Py_DECREF(t); }
static PyObject*jf_get(PyObject*o,PyObject*i,PyObject*t){ return (!i||i==Py_None)?Py_NewRef(o):PyMethod_New(o,i); }
/* the attributes are those of the function itself, but for what is needed here */
static int jf_is(PyObject*n,const char*const*l){ for(;*l;l++) if(!PyUnicode_CompareWithASCIIString(n,*l)) return 1; return 0; }
static const char*const jf_theirs[]={"__doc__","__module__","__dict__",0},*const jf_ours[]={"hook","sig",0},*const jf_code[]={"__code__",0};
static PyObject*jf_getattro(PyObject*o,PyObject*n){ PyObject*r;
    if(PyUnicode_Check(n)&&PyUnicode_GET_LENGTH(n)>6&&PyUnicode_READ_CHAR(n,0)=='_'){
        if(!PyUnicode_CompareWithASCIIString(n,"__class__")) return Py_NewRef((PyObject*)&PyFunction_Type);            /* for isinstance(f, types.FunctionType) */
        if(jf_is(n,jf_theirs)) return PyObject_GetAttr(((JitFunc*)o)->func,n); }
    r=PyObject_GenericGetAttr(o,n); if(r||!PyErr_ExceptionMatches(PyExc_AttributeError)) return r; PyErr_Clear(); return PyObject_GetAttr(((JitFunc*)o)->func,n); }
static int jf_setattro(PyObject*o,PyObject*n,PyObject*v){ JitFunc*f=(JitFunc*)o; if(PyUnicode_Check(n)&&jf_is(n,jf_ours)) return PyObject_GenericSetAttr(o,n,v);
    int r=PyObject_SetAttr(f->func,n,v); if(!r&&PyUnicode_Check(n)&&jf_is(n,jf_code)){ f->entry=NULL; Py_XSETREF(f->hook,Py_NewRef(Py_None)); RT.epoch++; }      /* other code: Python runs it */
    return r; }
static PyMemberDef jf_members[]={{"func",T_OBJECT,offsetof(JitFunc,func),READONLY},{"hook",T_OBJECT,offsetof(JitFunc,hook),0},{"sig",T_OBJECT,offsetof(JitFunc,sig),0},{"__vectorcalloffset__",T_PYSSIZET,offsetof(JitFunc,vc),READONLY},{"__weaklistoffset__",T_PYSSIZET,offsetof(JitFunc,weak),READONLY},{0}};
static PyObject*jf_repr(PyObject*o){ PyObject*q=PyObject_GetAttrString(o,"__qualname__"); if(!q) return NULL; PyObject*r=PyUnicode_FromFormat("<function %U at %p>",q,o); Py_DECREF(q); return r; }
static PyObject*jf_reduce(PyObject*o,PyObject*_){ return PyObject_GetAttrString(o,"__qualname__"); }       /* pickle and copy: by name, as for every function */
static PyMethodDef jf_methods[]={{"__reduce__",jf_reduce,METH_NOARGS},{0}};
static PyType_Slot jf_slots[]={{Py_tp_repr,jf_repr},{Py_tp_methods,jf_methods},{Py_tp_new,jf_new},{Py_tp_call,PyVectorcall_Call},{Py_tp_dealloc,jf_dealloc},{Py_tp_traverse,jf_traverse},{Py_tp_clear,jf_clear},{Py_tp_descr_get,jf_get},{Py_tp_getattro,jf_getattro},{Py_tp_setattro,jf_setattro},{Py_tp_members,jf_members},{0}};
static PyType_Spec jf_spec={"fastpy._rt.JitFunc",sizeof(JitFunc),0,Py_TPFLAGS_DEFAULT|Py_TPFLAGS_HAVE_GC|Py_TPFLAGS_HAVE_VECTORCALL|Py_TPFLAGS_METHOD_DESCRIPTOR,jf_slots};
static PyObject*restarts(PyObject*_,PyObject*f){ if(!Py_IS_TYPE(f,(PyTypeObject*)RT.jitfunc)){ PyErr_SetString(PyExc_TypeError,"restarts() needs a compiled function"); return NULL; } return PyLong_FromSsize_t(((JitFunc*)f)->restarts); }
static PyObject*set_entry(PyObject*_,PyObject*a){ PyObject*f;unsigned long long p;Py_ssize_t n; if(!PyArg_ParseTuple(a,"O!Kn",RT.jitfunc,&f,&p,&n)) return NULL; ((JitFunc*)f)->entry=(jit_entry)p; ((JitFunc*)f)->nparams=n; Py_RETURN_NONE; }

static PyObject*pin(PyObject*_,PyObject*o){ if(is_nl(o)) ((NList*)o)->pin=1; else if(is_nd(o)) ((NDict*)o)->pin=1; Py_RETURN_NONE; }
/* f() is called when the class t changes */
static struct { PyObject*t,*f; } tws[64]; static int ntw,twatch=-1;
static int t_event(PyTypeObject*t){ int r=0; for(int i=0;i<ntw;i++) if(tws[i].t==(PyObject*)t){ PyObject*v=PyObject_CallNoArgs(tws[i].f); if(!v) r=-1; Py_XDECREF(v); } return r; }
static PyObject*watch_type(PyObject*_,PyObject*a){ PyObject*t,*f; if(!PyArg_ParseTuple(a,"O!O",&PyType_Type,&t,&f)) return NULL;
    if(twatch<0&&(twatch=PyType_AddWatcher(t_event))<0) return NULL;
    int i=0; while(i<ntw&&!(tws[i].t==t&&PyObject_RichCompareBool(tws[i].f,f,Py_EQ)==1)) i++;
    if(i==ntw){ if(ntw==64){ PyErr_SetString(PyExc_RuntimeError,"too many classes to watch"); return NULL; } tws[ntw].t=Py_NewRef(t); tws[ntw++].f=Py_NewRef(f); }
    if(PyType_Watch(twatch,t)<0) return NULL; Py_RETURN_NONE; }
/* array.array, for native code: not at start-up, since the module loads `collections` */
static PyObject*arrays(PyObject*self,PyObject*no){ if(!RT.arraytype){ PyObject*am=PyImport_ImportModule("array"); if(!am) return NULL; RT.arraytype=(PyTypeObject*)PyObject_GetAttrString(am,"array"); Py_DECREF(am); if(!RT.arraytype) return NULL; } Py_RETURN_NONE; }
static PyMethodDef mm[]={{"arrays",arrays,METH_NOARGS},{"watch_type",watch_type,METH_VARARGS},{"pin",pin,METH_O},{"outdated",outdated,METH_NOARGS},{"make_struct",make_struct,METH_VARARGS},{"restarts",restarts,METH_O,NULL},{"set_entry",set_entry,METH_VARARGS},{"watch",watch,METH_VARARGS},{"gcell",gcell,METH_VARARGS},{"trust_field",trust_field,METH_NOARGS},{"set_field_check",set_field_check,METH_O},{"field_seen",field_seen,METH_VARARGS},{"field_limit",field_limit,METH_VARARGS},{"set_limit_hook",set_limit_hook,METH_O},{"set_closure_hook",set_closure_hook,METH_O},{"set_class_hook",set_class_hook,METH_O},{0}};
static struct PyModuleDef md={PyModuleDef_HEAD_INIT,"_rt",NULL,-1,mm};
#ifdef __GLIBC__
#include <malloc.h>
#endif
PyMODINIT_FUNC PyInit__rt(void){
#ifdef __GLIBC__
    /* keep up to 64 MB of freed memory: a function that builds a few MB of rows on every call would otherwise page-fault them in again each time */
    mallopt(M_MMAP_THRESHOLD,32<<20); mallopt(M_TRIM_THRESHOLD,64<<20);
#endif

    PyObject*m=PyModule_Create(&md); if(!m) return NULL;
    if(!(say_plain=PyObject_CallNoArgs((PyObject*)&PyBaseObject_Type))||PyModule_AddObjectRef(m,"PLAIN",say_plain)||!(say_again=PyObject_CallNoArgs((PyObject*)&PyBaseObject_Type))||PyModule_AddObjectRef(m,"AGAIN",say_again)) return NULL;
    int j=0; for(int i=0;nl_slots[i].slot;i++) if(nl_slots[i].slot!=Py_tp_traverse&&nl_slots[i].slot!=Py_tp_clear) nl_slots_ng[j++]=nl_slots[i];
    PyObject*nd=PyDict_New(); PyObject*dd=PyDict_New();
    for(const char*c="iudwB?Ob";*c;c++){ char nm[32]; snprintf(nm,32,"fastpy.nlist_%c",*c); PyType_Spec s={strdup(nm),sizeof(NList),0,Py_TPFLAGS_DEFAULT|(*c=='O'?Py_TPFLAGS_HAVE_GC:0)|Py_TPFLAGS_SEQUENCE,*c=='O'?nl_slots:nl_slots_ng}; PyObject*t=PyType_FromSpec(&s); if(!t) return NULL; RT.nlist[(int)*c]=(PyTypeObject*)t; char key[2]={*c,0}; PyDict_SetItemString(nd,key,t); }
    for(const char*a="iuO";*a;a++) for(const char*b="iud?O";*b;b++){ char nm[32]; snprintf(nm,32,"fastpy.ndict_%c%c",*a,*b); PyType_Spec s={strdup(nm),sizeof(NDict),0,Py_TPFLAGS_DEFAULT|Py_TPFLAGS_HAVE_GC|Py_TPFLAGS_MAPPING,nd_slots}; PyObject*t=PyType_FromSpec(&s); if(!t) return NULL; RT.ndict[(int)*a][(int)*b]=(PyTypeObject*)t; char key[3]={*a,*b,0}; PyDict_SetItemString(dd,key,t); }
    PyObject*bases=PyTuple_Pack(1,&PyType_Type); RT.structmeta=(PyTypeObject*)PyType_FromSpecWithBases(&meta_spec,bases); if(!RT.structmeta) return NULL;
    RT.jitfunc=(PyTypeObject*)PyType_FromSpec(&jf_spec); if(!RT.jitfunc) return NULL;
    RT.mismatch=PyObject_CallNoArgs((PyObject*)&PyBaseObject_Type);
    RT.nlist_grow=nl_grow; RT.ndict_grow=nd_grow; RT.ndict_find_obj=nd_find_o; RT.struct_alloc=st_alloc; RT.nl_slice=nl_slice; RT.nl_setslice=nl_setslice; RT.nl_copyslice=nl_copyslice; RT.nl_make=nl_make; RT.nl_gap=nl_gap; RT.nl_two=nl_two; RT.nl_settwo=nl_settwo; RT.nl_close=nl_close; RT.glob=g_lookup;
    RT.gentype=(PyTypeObject*)PyType_FromSpec(&gen_spec); if(!RT.gentype) return NULL; RT.gen_new=gen_new; RT.gen_failed=gen_failed; RT.gen_delegate=gen_delegate; RT.gen_result=gen_result;
    if(!(sig_t=(PyTypeObject*)PyType_FromSpec(&sig_spec))||!(cell_t=(PyTypeObject*)PyType_FromSpec(&fc_spec))||!(clo_t=(PyTypeObject*)PyType_FromSpec(&clo_spec))||!(RT.corotype=(PyTypeObject*)PyType_FromSpec(&coro_spec))) return NULL;
    RT.cell_new=cell_new; RT.closure_new=closure_new; RT.kw_merge=kw_merge; RT.dict_update=dict_update; RT.list_extend=list_extend; RT.set_update=set_update; RT.unpack_ex=unpack_ex; RT.yf_step=yf_step; RT.await_iter=await_iter; RT.raise_from=raise_from;
    PyModule_AddObjectRef(m,"Sig",(PyObject*)sig_t); PyModule_AddObjectRef(m,"function",(PyObject*)clo_t); PyModule_AddObjectRef(m,"coroutine",(PyObject*)RT.corotype);
    PyModule_AddObject(m,"nlist_types",nd); PyModule_AddObject(m,"ndict_types",dd); PyModule_AddObjectRef(m,"StructMeta",(PyObject*)RT.structmeta); PyModule_AddObjectRef(m,"JitFunc",(PyObject*)RT.jitfunc); PyModule_AddObjectRef(m,"generator",(PyObject*)RT.gentype);
    PyModule_AddObject(m,"api",PyLong_FromVoidPtr(&RT)); return m; }
