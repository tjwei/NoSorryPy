/* bytes that a call makes for itself while it runs without the GIL: the same layout and hash as those of Python (Objects/bytesobject.c).  Looking for something in them is as in rt_text.c */
#define IS_BYTES(o) (Py_TYPE(o)==&PyBytes_Type)
INL Txt ytxt(PyObject*o){ return (Txt){PyBytes_AS_STRING(o),PyBytes_GET_SIZE(o),1}; }
static PyObject*own_byte[257];                        /* b"\0" ... b"\xff" and b"" of Python: never counted nor freed, and with their hash */
static void find_bytes(void){ for(int i=0;i<257;i++){ char c=(char)i; PyObject*o=PyBytes_FromStringAndSize(&c,i<256); if(o&&PyUnstable_IsImmortal(o)&&PyObject_Hash(o)!=-1) own_byte[i]=o; PyErr_Clear(); } }
/* n bytes, which the caller writes (unless n is 0) */
static PyObject*own_bytes_new(i64 n){ if((u64)n>(u64)PY_SSIZE_T_MAX/16) return NULL; size_t h=offsetof(PyBytesObject,ob_sval); PyObject*o=own_line(h+(size_t)n+1,h,&PyBytes_Type); if(!o) return NULL;
    ((PyVarObject*)o)->ob_size=n; ((PyBytesObject*)o)->ob_shash=-1; PyBytes_AS_STRING(o)[n]=0; return o; }
static PyObject*own_bytes(i64 n){ return !n&&own_byte[256]?own_byte[256]:own_bytes_new(n); }
static PyObject*own_bytes_of(const void*s,i64 n){ if(n==1&&own_byte[*(const Py_UCS1*)s]) return own_byte[*(const Py_UCS1*)s]; PyObject*r=own_bytes(n); if(r&&n) memcpy(PyBytes_AS_STRING(r),s,(size_t)n); return r; }
static PyObject*own_bytes_copy(PyObject*o){ PyObject*e=own_byte[256],*c=!PyBytes_GET_SIZE(o)&&e&&o!=e&&o!=fixed_of(e)?own_bytes_new(0):own_bytes_of(PyBytes_AS_STRING(o),PyBytes_GET_SIZE(o)); if(c&&OWN_COUNT(c)>=0) ((PyBytesObject*)c)->ob_shash=((PyBytesObject*)o)->ob_shash; return c; }
static PyObject*own_bytes_sub(PyObject*o,i64 a,i64 b){ i64 n=PyBytes_GET_SIZE(o); if(a<=0&&b>=n){ own_keep(o); return o; } return b<=a?own_bytes(0):own_bytes_of(PyBytes_AS_STRING(o)+a,b-a); }
static PyObject*bytes_fixed(PyObject*o){ if(PyUnstable_IsImmortal(o)&&PyObject_Hash(o)!=-1) return Py_NewRef(o); PyObject*c=PyBytes_FromStringAndSize(PyBytes_AS_STRING(o),PyBytes_GET_SIZE(o)); if(!c) return NULL;
    if(PyObject_Hash(c)==-1||fixed_add(c,o)) return PyErr_Occurred()?NULL:PyErr_NoMemory(); c->ob_refcnt=_Py_IMMORTAL_INITIAL_REFCNT; return c; }
static Ro own_bytes_slice(PyObject*o,i64 a,i64 m,i64 st){ if(st==1||!m) return given_(own_bytes_sub(o,m?a:0,m?a+m:0)); PyObject*r=own_bytes(m); if(!r) return BAD(Ro); char*d=PyBytes_AS_STRING(r); const char*s=PyBytes_AS_STRING(o); for(i64 i=0;i<m;i++,a+=st) d[i]=s[a]; return (Ro){0,r}; }
static Ro own_bytes_cat(PyObject*a,PyObject*b){ Txt x=ytxt(a),y=ytxt(b); if(!y.n||!x.n){ PyObject*o=y.n?b:a; own_keep(o); return (Ro){0,o}; } PyObject*r=own_bytes(x.n+y.n); if(!r) return BAD(Ro); memcpy(PyBytes_AS_STRING(r),x.d,(size_t)x.n); memcpy(PyBytes_AS_STRING(r)+x.n,y.d,(size_t)y.n); return (Ro){0,r}; }
static Ro own_bytes_times(PyObject*a,i64 k){ Txt t=ytxt(a); i64 z; if(!t.n) return given_(own_bytes(0)); if(k<=0) return given_(own_bytes_new(0));  /* b"a" * 0 is a new object each time in CPython, not the b"" that all others are */  if(k==1){ own_keep(a); return (Ro){0,a}; } if(__builtin_mul_overflow(t.n,k,&z)) return BAD(Ro); PyObject*r=own_bytes(z); if(!r) return BAD(Ro); for(i64 i=0;i<k;i++) memcpy(PyBytes_AS_STRING(r)+i*t.n,t.d,(size_t)t.n); return (Ro){0,r}; }
static Rb n_o_bytes_has(PyObject*o,PyObject*x){ Txt t=ytxt(o); return (Rb){0,own_find(t,ytxt(x),0,t.n)>=0}; }
static Rb n_o_byte_in(PyObject*o,i64 c){ return c<0||c>255?BAD(Rb):(Rb){0,memchr(PyBytes_AS_STRING(o),(int)c,(size_t)PyBytes_GET_SIZE(o))!=NULL}; }
static Ro n_o_bytes_of(PyObject*l){ if(own_plain(l)||((NList*)l)->dt!='i') return BAD(Ro); i64 n=Py_SIZE(l),*p=*own_data(l); u64 all=0; for(i64 i=0;i<n;i++) all|=(u64)p[i]; if(all>255) return BAD(Ro); if(n==1){ char c=(char)p[0]; return given_(own_bytes_of(&c,1)); } PyObject*r=own_bytes(n); if(!r) return BAD(Ro); char*d=PyBytes_AS_STRING(r); for(i64 i=0;i<n;i++) d[i]=(char)p[i]; return (Ro){0,r}; }
/* ---- methods, as in rt_text.c: a[0] are the bytes */
#undef WHERE
#define WHERE Txt t=ytxt(a[0]),y; i64 p,q; char c; if(own_range(t,n,a,&p,&q)) return BAD(Ro); if(IS_BYTES(a[1])) y=ytxt(a[1]); else { Ri v=n_o_unbox_int(a[1]); if(v.e||v.v<0||v.v>255) return BAD(Ro); c=(char)v.v; y=(Txt){&c,1,1}; }
static Ro n_y_find(i64 n,PyObject**a){ WHERE return n_o_box_int(own_find(t,y,p,q)); }
static Ro n_y_rfind(i64 n,PyObject**a){ WHERE return n_o_box_int(own_rfind(t,y,p,q)); }
static Ro n_y_index(i64 n,PyObject**a){ WHERE p=own_find(t,y,p,q); return p<0?BAD(Ro):n_o_box_int(p); }
static Ro n_y_rindex(i64 n,PyObject**a){ WHERE p=own_rfind(t,y,p,q); return p<0?BAD(Ro):n_o_box_int(p); }
static Ro n_y_count(i64 n,PyObject**a){ WHERE return n_o_box_int(own_times(t,y,p,q,PY_SSIZE_T_MAX)); }
static Ro n_y_startswith(i64 n,PyObject**a){ WHERE return BOOLS(q-p>=y.n&&own_here(t,p,y)); }
static Ro n_y_endswith(i64 n,PyObject**a){ WHERE return BOOLS(q-p>=y.n&&own_here(t,q-y.n,y)); }
#undef WHERE
INL int yblank(Py_UCS4 c){ return c==' '||(c>=9&&c<=13); }
static Ro own_bytes_strip(i64 n,PyObject**a,int ends){ Txt t=ytxt(a[0]); i64 p=0,q=t.n; PyObject*w=n>1&&a[1]!=Py_None?a[1]:NULL; if(w&&!IS_BYTES(w)) return BAD(Ro);
#define OFF(c) (w?memchr(PyBytes_AS_STRING(w),(int)(c),(size_t)PyBytes_GET_SIZE(w))!=NULL:yblank(c))
    if(ends&1) while(p<q&&OFF(at(t,p))) p++; if(ends&2) while(q>p&&OFF(at(t,q-1))) q--; return given_(own_bytes_sub(a[0],p,q)); }
#undef OFF
static Ro n_y_strip(i64 n,PyObject**a){ return own_bytes_strip(n,a,3); }
static Ro n_y_lstrip(i64 n,PyObject**a){ return own_bytes_strip(n,a,1); }
static Ro n_y_rstrip(i64 n,PyObject**a){ return own_bytes_strip(n,a,2); }
#define SPLITS Txt t=ytxt(a[0]); i64 most=-1; PyObject*w=n>1&&a[1]!=Py_None?a[1]:NULL; if(w&&(!IS_BYTES(w)||!PyBytes_GET_SIZE(w))||own_arg(n,a,2,&most)) return BAD(Ro); if(most<0) most=PY_SSIZE_T_MAX; Ro l=n_o_list_new('O',0); if(l.e) return l;
#define PIECE(a_,b_) if(own_push(l.v,own_bytes_sub(a[0],a_,b_))) return BAD(Ro);
static Ro n_y_split(i64 n,PyObject**a){ SPLITS i64 i=0,j; if(w){ Txt y=ytxt(w); while(most-->0&&(j=own_find(t,y,i,t.n))>=0){ PIECE(i,j) i=j+y.n; } PIECE(i,t.n) return l; }
    while(most-->0){ while(i<t.n&&yblank(at(t,i))) i++; if(i==t.n) break; j=i++; while(i<t.n&&!yblank(at(t,i))) i++; PIECE(j,i) } while(i<t.n&&yblank(at(t,i))) i++; if(i<t.n) PIECE(i,t.n) return l; }
static Ro n_y_rsplit(i64 n,PyObject**a){ SPLITS i64 i=t.n,j; if(w){ Txt y=ytxt(w); while(most-->0&&(j=own_rfind(t,y,0,i))>=0){ PIECE(j+y.n,i) i=j; } PIECE(0,i) }
    else { while(most-->0){ while(i>0&&yblank(at(t,i-1))) i--; if(!i) break; j=i--; while(i>0&&!yblank(at(t,i-1))) i--; PIECE(i,j) } while(i>0&&yblank(at(t,i-1))) i--; if(i) PIECE(0,i) } own_reverse(l.v); return l; }
#undef SPLITS
#undef PIECE
static Ro n_y_replace(i64 n,PyObject**a){ Txt t=ytxt(a[0]),x=ytxt(a[1]),y=ytxt(a[2]); i64 most=-1; if(own_arg(n,a,3,&most)) return BAD(Ro); if(most<0) most=PY_SSIZE_T_MAX; i64 k=own_times(t,x,0,t.n,most),z,i=0; if(!k){ own_keep(a[0]); return (Ro){0,a[0]}; }
    if(y.n>x.n&&__builtin_mul_overflow(k,y.n-x.n,&z)) return BAD(Ro); z=t.n+k*(y.n-x.n); if(z<0) return BAD(Ro); PyObject*r=own_bytes(z); if(!r) return BAD(Ro); if(!z) return (Ro){0,r}; char*o=PyBytes_AS_STRING(r); const char*s=t.d;
    for(;k--;){ i64 j=x.n?own_find(t,x,i,t.n):i; memcpy(o,s+i,(size_t)(j-i)); o+=j-i; memcpy(o,y.d,(size_t)y.n); o+=y.n; i=j+x.n; if(!x.n&&i<t.n) *o++=s[i++]; } memcpy(o,s+i,(size_t)(t.n-i)); return (Ro){0,r}; }
static Ro n_y_join(i64 n,PyObject**a){ Txt sep=ytxt(a[0]); if(!PyList_CheckExact(a[1])) return BAD(Ro); PyObject**p=*own_data(a[1]); i64 k=Py_SIZE(a[1]),z=0; for(i64 i=0;i<k;i++){ if(!IS_BYTES(p[i])) return BAD(Ro); z+=PyBytes_GET_SIZE(p[i]); } if(k==1){ own_keep(p[0]); return (Ro){0,p[0]}; }
    i64 s=0; if(k&&(__builtin_mul_overflow(k-1,sep.n,&s)||__builtin_add_overflow(z,s,&z))) return BAD(Ro); PyObject*r=own_bytes(z); if(!r) return BAD(Ro); if(!z) return (Ro){0,r}; char*o=PyBytes_AS_STRING(r); for(i64 i=0;i<k;i++){ if(i){ memcpy(o,sep.d,(size_t)sep.n); o+=sep.n; } memcpy(o,PyBytes_AS_STRING(p[i]),(size_t)PyBytes_GET_SIZE(p[i])); o+=PyBytes_GET_SIZE(p[i]); } return (Ro){0,r}; }
static Ro own_bytes_case(PyObject*o,int up){ Txt t=ytxt(o); PyObject*r=own_bytes(t.n); if(!r) return BAD(Ro); const Py_UCS1*s=t.d; for(i64 i=0;i<t.n;i++) PyBytes_AS_STRING(r)[i]=(char)(s[i]>=(up?'a':'A')&&s[i]<=(up?'z':'Z')?s[i]^32:s[i]); return (Ro){0,r}; }
static Ro n_y_lower(i64 n,PyObject**a){ return own_bytes_case(a[0],0); }
static Ro n_y_upper(i64 n,PyObject**a){ return own_bytes_case(a[0],1); }
static Ro n_y_hex(i64 n,PyObject**a){ Txt t=ytxt(a[0]); if(n!=1) return BAD(Ro); if(!t.n) return given_(own_str(0,0)); PyObject*r=own_str(2*t.n,127); if(r) for(i64 i=0;i<t.n;i++){ put(r,2*i,(Py_UCS1)"0123456789abcdef"[at(t,i)>>4]); put(r,2*i+1,(Py_UCS1)"0123456789abcdef"[at(t,i)&15]); } return given_(r); }
/* UTF-8, if nothing else is asked for; what is not right fails */
static int own_utf8(i64 n,PyObject**a){ if(n==1) return 1; if(n!=2||!PyUnicode_CheckExact(a[1])||!PyUnicode_IS_ASCII(a[1])) return 0; const char*s=PyUnicode_DATA(a[1]); i64 k=PyUnicode_GET_LENGTH(a[1]); return (k==5&&!memcmp(s,"utf-8",5))||(k==4&&!memcmp(s,"utf8",4)); }
static Ro n_y_decode(i64 n,PyObject**a){ if(!own_utf8(n,a)) return BAD(Ro); Txt t=ytxt(a[0]); const Py_UCS1*s=t.d; i64 i=0,m=0; Py_UCS4 top=0;
    for(i=0;i<t.n&&s[i]<128;i++); if(i==t.n) return given_(own_ascii((const char*)s,t.n)); PyObject*r=NULL;
    for(int twice=0;twice<2;twice++){ i64 o=0; for(i=0;i<t.n;o++){ Py_UCS4 c=s[i]; int k=c<128?0:c>=0xc2&&c<0xe0?1:c>=0xe0&&c<0xf0?2:c>=0xf0&&c<0xf5?3:-1; if(k<0||i+k>=t.n) return BAD(Ro); if(k) c&=(Py_UCS4)(0x3f>>k); for(int j=1;j<=k;j++){ if((s[i+j]&0xc0)!=0x80) return BAD(Ro); c=c<<6|(s[i+j]&0x3f); }
            if((k==2&&(c<0x800||(c>=0xd800&&c<0xe000)))||(k==3&&(c<0x10000||c>0x10ffff))) return BAD(Ro); i+=k+1; if(twice) put(r,o,c); else if(c>top) top=c; }
        if(!twice){ m=o; if(m==1) return n_o_chr((i64)top); if(!(r=own_str(m,top))) return BAD(Ro); } }
    return (Ro){0,r}; }
static Ro n_s_encode(i64 n,PyObject**a){ if(!own_utf8(n,a)) return BAD(Ro); Txt t=txt(a[0]); if(PyUnicode_IS_ASCII(a[0])) return given_(own_bytes_of(t.d,t.n)); i64 z=0; for(i64 i=0;i<t.n;i++){ Py_UCS4 c=at(t,i); if(c>=0xd800&&c<0xe000) return BAD(Ro); z+=c<0x80?1:c<0x800?2:c<0x10000?3:4; } PyObject*r=own_bytes(z); if(!r) return BAD(Ro); Py_UCS1*o=(Py_UCS1*)PyBytes_AS_STRING(r);
    for(i64 i=0;i<t.n;i++){ Py_UCS4 c=at(t,i); if(c<0x80) *o++=(Py_UCS1)c; else if(c<0x800){ *o++=(Py_UCS1)(0xc0|c>>6); *o++=(Py_UCS1)(0x80|(c&63)); } else if(c<0x10000){ *o++=(Py_UCS1)(0xe0|c>>12); *o++=(Py_UCS1)(0x80|(c>>6&63)); *o++=(Py_UCS1)(0x80|(c&63)); } else { *o++=(Py_UCS1)(0xf0|c>>18); *o++=(Py_UCS1)(0x80|(c>>12&63)); *o++=(Py_UCS1)(0x80|(c>>6&63)); *o++=(Py_UCS1)(0x80|(c&63)); } } return (Ro){0,r}; }
