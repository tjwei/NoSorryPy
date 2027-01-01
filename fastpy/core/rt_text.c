/* Strings that a call makes for itself while it runs without the GIL, and what the methods of str do with them.  They look like those of Python (the same layout, the narrowest
   kind that fits, the same hash).  What is not done here, for instance upper() of letters that become two, fails, and the call runs once more with the GIL. */
typedef struct { const void*d; i64 n; int k; } Txt;
INL Txt txt(PyObject*o){ return (Txt){PyUnicode_DATA(o),PyUnicode_GET_LENGTH(o),PyUnicode_KIND(o)}; }
INL Py_UCS4 at(Txt t,i64 i){ return t.k==1?((const Py_UCS1*)t.d)[i]:t.k==2?((const Py_UCS2*)t.d)[i]:((const Py_UCS4*)t.d)[i]; }
INL void put(PyObject*o,i64 i,Py_UCS4 c){ PyUnicode_WRITE(PyUnicode_KIND(o),PyUnicode_DATA(o),i,c); }
static PyObject*own_short[257];                       /* "\0" ... "\xff" and "" of Python itself: they are never counted nor freed, and have their hash already */
static void find_short(void){ for(int i=0;i<257;i++){ PyObject*o=i<256?PyUnicode_FromOrdinal(i):PyUnicode_FromStringAndSize(NULL,0); if(o&&PyUnstable_IsImmortal(o)&&PyObject_Hash(o)!=-1) own_short[i]=o; PyErr_Clear(); } }
#define HEAD(ascii) ((ascii)?sizeof(PyASCIIObject):sizeof(PyCompactUnicodeObject))
/* a string of n characters up to max, which the caller writes (unless n is 0) */
static PyObject*own_str(i64 n,Py_UCS4 max){ if(!n&&own_short[256]) return own_short[256]; int k=max<256?1:max<65536?2:4; size_t h=HEAD(max<128); if((u64)n>(u64)PY_SSIZE_T_MAX/16) return NULL;
    PyObject*o=own_raw_make(h+(size_t)(n+1)*(size_t)k,h,&PyUnicode_Type); if(!o) return NULL; PyASCIIObject*a=(PyASCIIObject*)o; a->length=n; a->hash=-1; a->state.kind=(unsigned)k; a->state.compact=1; a->state.ascii=max<128; put(o,n,0); return o; }
/* characters a to b of t, to place `to` of o, which has at least that kind */
static void own_paste(PyObject*o,i64 to,Txt t,i64 a,i64 b){ int k=PyUnicode_KIND(o); if(k==t.k) memcpy((char*)PyUnicode_DATA(o)+to*k,(const char*)t.d+a*k,(size_t)((b-a)*k)); else for(;a<b;a++) put(o,to++,at(t,a)); }
static Py_UCS4 own_max(Txt t,i64 a,i64 b){ Py_UCS4 m=0; if(t.k==1){ const Py_UCS1*p=t.d; for(;a<b;a++) m|=p[a]; } else for(;a<b;a++) m|=at(t,a); return m; }      /* (or a little more, but of the same kind) */
static PyObject*own_sub(PyObject*o,i64 a,i64 b){ Txt t=txt(o); if(a<=0&&b>=t.n){ own_keep(o); return o; } if(b<=a) return own_str(0,0); if(b-a==1){ Py_UCS4 c=at(t,a); if(c<256&&own_short[c]) return own_short[c]; }
    PyObject*r=own_str(b-a,PyUnicode_IS_ASCII(o)?127:own_max(t,a,b)); if(r) own_paste(r,0,t,a,b); return r; }
/* o may have been made wider than it has to be */
static PyObject*own_tight(PyObject*o){ if(!o||PyUnicode_IS_ASCII(o)) return o; Txt t=txt(o); Py_UCS4 m=own_max(t,0,t.n); if(t.k==1?m>=128:t.k==2?m>=256:m>=65536) return o; PyObject*r=own_str(t.n,m); if(r) own_paste(r,0,t,0,t.n); n_o_drop(o); return r; }
static PyObject*own_ascii(const char*s,i64 n){ PyObject*r=n==1&&own_short[(Py_UCS1)*s]?own_short[(Py_UCS1)*s]:own_str(n,127); if(r&&n>1) memcpy(PyUnicode_DATA(r),s,(size_t)n); return r; }
static Ro given_(PyObject*o){ return (Ro){!o,o}; }
static PyObject*own_str_copy(PyObject*o){ if(!PyUnicode_IS_COMPACT(o)) return NULL; Txt t=txt(o); PyObject*c=own_str(t.n,PyUnicode_MAX_CHAR_VALUE(o)); if(c&&c!=own_short[256]){ own_paste(c,0,t,0,t.n); ((PyASCIIObject*)c)->hash=((PyASCIIObject*)o)->hash; } return c; }
/* a constant of the program, which is the same object for all threads: never counted, never freed, and its hash is there.  (With the GIL, when code is loaded) */
static struct { PyObject*copy,*of; }*fixed_at; static size_t fixed_mask,fixed_n;      /* whose copy it is: a call that gives back a constant gives back that of Python */
static size_t fixed_slot(PyObject*c){ size_t i=((uintptr_t)c>>4)*0x9E3779B97F4A7C15u>>20&fixed_mask; while(fixed_at[i].copy&&fixed_at[i].copy!=c) i=(i+1)&fixed_mask; return i; }
static PyObject*fixed_of(PyObject*c){ if(!fixed_n) return c; PyObject*o=fixed_at[fixed_slot(c)].of; return o?o:c; }
static int fixed_add(PyObject*c,PyObject*o){ if(3*(fixed_n+1)>2*fixed_mask){ __typeof__(fixed_at) was=fixed_at,t=PyMem_RawCalloc(fixed_mask?2*(fixed_mask+1):256,sizeof*t); size_t n=was?fixed_mask+1:0; if(!t) return 1;
        fixed_at=t; fixed_mask=n?2*n-1:255; for(size_t i=0;i<n;i++) if(was[i].copy) fixed_at[fixed_slot(was[i].copy)]=was[i]; PyMem_RawFree(was); }
    size_t i=fixed_slot(c); fixed_at[i].copy=c; fixed_at[i].of=Py_NewRef(o); fixed_n++; return 0; }
static PyObject*text_fixed(PyObject*_,PyObject*o){ if(!PyUnicode_CheckExact(o)){ PyErr_SetString(PyExc_TypeError,"str"); return NULL; } if(PyUnstable_IsImmortal(o)&&PyObject_Hash(o)!=-1) return Py_NewRef(o);
    PyObject*c=PyUnicode_New(PyUnicode_GET_LENGTH(o),PyUnicode_MAX_CHAR_VALUE(o)); if(!c) return NULL; memcpy(PyUnicode_DATA(c),PyUnicode_DATA(o),(size_t)(PyUnicode_GET_LENGTH(o)*PyUnicode_KIND(o)));
    if(PyObject_Hash(c)==-1||fixed_add(c,o)) return PyErr_Occurred()?NULL:PyErr_NoMemory(); c->ob_refcnt=_Py_IMMORTAL_INITIAL_REFCNT; return c; }

static PyObject*n_o_char(i64 c){ if(c<256&&own_short[c]) return own_short[c]; PyObject*o=own_str(1,(Py_UCS4)c); if(o) put(o,0,(Py_UCS4)c); return o; }
static Ro n_o_chr(i64 c){ return c<0||c>0x10ffff?BAD(Ro):given_(n_o_char(c)); }
static Ri n_o_ord(PyObject*s){ Txt t=txt(s); return t.n==1?(Ri){0,at(t,0)}:BAD(Ri); }
static int own_decimal(char*b,i64 v){ char*p=b+20; u64 u=v<0?-(u64)v:(u64)v; do{ *--p=(char)('0'+u%10); u/=10; }while(u); if(v<0) *--p='-'; return (int)(p-b); }
static Ro n_o_str_int(i64 v){ char b[20]; int k=own_decimal(b,v); return given_(own_ascii(b+k,20-k)); }
/* The shortest digits that give v again, and of these the nearest to v, as repr() has them.  15 digits are always few enough; where 16 or 17 are needed the nearest number with so many is taken,
   which is what Python has, except next to a power of two, where the numbers below are closer together than those above: then one further up may be shorter. */
static int own_repr(char*out,f64 v){ if(v!=v) return (int)(stpcpy(out,"nan")-out); if(v-v!=0) return (int)(stpcpy(out,v<0?"-inf":"inf")-out); if(v!=0&&v<0x1p-1022&&v>-0x1p-1022) return -1; char b[40],dig[20]; int p=15;      /* (those have fewer digits) */

    for(;p<=17;p++){ snprintf(b,sizeof b,"%.*e",p-1,v); if(p==17||strtod(b,NULL)==v) break; if(p==16){ int e; if(frexp(v<0?-v:v,&e)==0.5) return -1; } }
    char*s=b,*e; int neg=*s=='-',n=0; s+=neg; if(!(e=strchr(s,'e'))||(s[1]!='.')) return -1; dig[n++]=*s; for(char*q=s+2;q<e;q++) dig[n++]=*q; while(n>1&&dig[n-1]=='0') n--; int x=atoi(e+1); char*o=out; if(neg) *o++='-';
    if(x<-4||x>=16){ *o++=dig[0]; if(n>1){ *o++='.'; memcpy(o,dig+1,(size_t)n-1); o+=n-1; } return (int)(o+sprintf(o,"e%c%02d",x<0?'-':'+',x<0?-x:x)-out); }
    if(x<0){ *o++='0'; *o++='.'; for(int i=-1;i>x;i--) *o++='0'; memcpy(o,dig,(size_t)n); return (int)(o+n-out); }
    for(int i=0;i<=x||i<n;i++){ if(i==x+1) *o++='.'; *o++=i<n?dig[i]:'0'; } if(n<=x+1){ *o++='.'; *o++='0'; } return (int)(o-out); }
static Ro n_o_str_float(f64 v){ char b[48]; int n=own_repr(b,v); return n<0?BAD(Ro):given_(own_ascii(b,n)); }
static Ro n_o_repr(PyObject*o){ if(PyFloat_CheckExact(o)) return n_o_str_float(PyFloat_AS_DOUBLE(o)); if(PyBool_Check(o)) return given_(o==Py_True?own_ascii("True",4):own_ascii("False",5)); Ri v=n_o_unbox_int(o); return v.e?BAD(Ro):n_o_str_int(v.v); }
static Ro n_o_str_obj(PyObject*o){ if(PyUnicode_CheckExact(o)){ own_keep(o); return (Ro){0,o}; } return n_o_repr(o); }
/* takes over a, and writes into it if nobody else has it: there is room for more behind it, so that many short additions take no longer than one long */
static Ro n_o_str_cat(PyObject*a,PyObject*b){ Txt x=txt(a),y=txt(b); if(!y.n) return (Ro){0,a}; if(!x.n){ own_keep(b); n_o_drop(a); return (Ro){0,b}; } i64 n=x.n+y.n; Py_UCS4 m=PyUnicode_MAX_CHAR_VALUE(a),q=PyUnicode_MAX_CHAR_VALUE(b);
    if(OWN_COUNT(a)==1&&q<=m){ size_t h=HEAD(m<128),z=sizeof(Own)+h+(size_t)(n+1)*(size_t)x.k; Own*w=OWN(a); if(malloc_usable_size(w)<z){ Own*r=realloc(w,z+(z>>1)); if(!r) return BAD(Ro); w=r; w->prev->next=w; w->next->prev=w; a=(PyObject*)(w+1); }
        if(b==a) return BAD(Ro); PyASCIIObject*s=(PyASCIIObject*)a; s->length=n; s->hash=-1; own_paste(a,x.n,y,0,y.n); put(a,n,0); return (Ro){0,a}; }
    PyObject*r=own_str(n,m>q?m:q); if(!r) return BAD(Ro); own_paste(r,0,x,0,x.n); own_paste(r,x.n,y,0,y.n); n_o_drop(a); return (Ro){0,r}; }
static i64 n_o_str_cmp(PyObject*a,PyObject*b){ Txt x=txt(a),y=txt(b); i64 n=x.n<y.n?x.n:y.n; if(a==b) return 0; if(x.k==1&&y.k==1){ int c=memcmp(x.d,y.d,(size_t)n); if(c) return c<0?-1:1; } else for(i64 i=0;i<n;i++){ Py_UCS4 p=at(x,i),q=at(y,i); if(p!=q) return p<q?-1:1; } return (x.n>y.n)-(x.n<y.n); }
/* ---- looking for something: y in the characters a to b of x */
static int own_here(Txt x,i64 i,Txt y){ if(x.k==y.k) return !memcmp((const char*)x.d+i*x.k,y.d,(size_t)(y.n*y.k)); for(i64 j=0;j<y.n;j++) if(at(x,i+j)!=at(y,j)) return 0; return 1; }
static i64 own_find(Txt x,Txt y,i64 a,i64 b){ if(b-a<y.n||a>b) return -1; if(!y.n) return a; if(y.k>x.k) return -1;
    if(x.k==1){ const char*p=(const char*)x.d+a,*r=y.n==1?memchr(p,*(const Py_UCS1*)y.d,(size_t)(b-a)):memmem(p,(size_t)(b-a),y.d,(size_t)y.n); return r?r-(const char*)x.d:-1; }
    Py_UCS4 c=at(y,0); for(i64 i=a;i<=b-y.n;i++) if(at(x,i)==c&&own_here(x,i,y)) return i; return -1; }
static i64 own_rfind(Txt x,Txt y,i64 a,i64 b){ if(b-a<y.n||a>b) return -1; if(y.k>x.k) return -1; for(i64 i=b-y.n;i>=a;i--) if(own_here(x,i,y)) return i; return -1; }
static i64 own_times(Txt x,Txt y,i64 a,i64 b,i64 most){ i64 n=0; if(b-a<y.n||a>b) return 0; if(!y.n) return b-a+1<most?b-a+1:most; while(n<most&&(a=own_find(x,y,a,b))>=0){ n++; a+=y.n; } return n; }
static Rb n_o_str_has(PyObject*s,PyObject*x){ Txt t=txt(s); return (Rb){0,own_find(t,txt(x),0,t.n)>=0}; }
static _Bool n_o_char_in(PyObject*s,i64 c){ Txt t=txt(s); if(t.k==1) return c<256&&t.n&&memchr(t.d,(int)c,(size_t)t.n); for(i64 i=0;i<t.n;i++) if(at(t,i)==(Py_UCS4)c) return 1; return 0; }
/* ---- kinds of characters */
INL int blank(Py_UCS4 c){ return c<128?(c>=9&&c<=13)||(c>=28&&c<=32):_PyUnicode_IsWhitespace(c); }
INL int a_digit(Py_UCS4 c){ return c-'0'<10; }
INL int a_lower(Py_UCS4 c){ return c-'a'<26; }
INL int a_upper(Py_UCS4 c){ return c-'A'<26; }
INL int is_upper(Py_UCS4 c){ return c<128?a_upper(c):_PyUnicode_IsUppercase(c); }
INL int is_lower(Py_UCS4 c){ return c<128?a_lower(c):_PyUnicode_IsLowercase(c); }
INL int is_title(Py_UCS4 c){ return c>=128&&_PyUnicode_IsTitlecase(c); }
INL int is_alpha(Py_UCS4 c){ return c<128?a_lower(c)||a_upper(c):_PyUnicode_IsAlpha(c); }
INL int is_decimal(Py_UCS4 c){ return c<128?a_digit(c):_PyUnicode_IsDecimalDigit(c); }
INL int is_digit(Py_UCS4 c){ return c<128?a_digit(c):_PyUnicode_IsDigit(c); }
INL int is_numeric(Py_UCS4 c){ return c<128?a_digit(c):_PyUnicode_IsNumeric(c); }
INL int is_alnum(Py_UCS4 c){ return is_alpha(c)||is_decimal(c)||is_digit(c)||is_numeric(c); }
INL int is_printable(Py_UCS4 c){ return c<128?c>=32&&c<127:_PyUnicode_IsPrintable(c); }
#define BOOLS(x) (Ro){0,(x)?Py_True:Py_False}
#define ALL(name,test,empty) static Ro n_s_##name(i64 n,PyObject**a){ Txt t=txt(a[0]); for(i64 i=0;i<t.n;i++) if(!test(at(t,i))) return BOOLS(0); return BOOLS(t.n||empty); }
ALL(isalpha,is_alpha,0) ALL(isdecimal,is_decimal,0) ALL(isdigit,is_digit,0) ALL(isnumeric,is_numeric,0) ALL(isalnum,is_alnum,0) ALL(isspace,blank,0) ALL(isprintable,is_printable,1)
static Ro n_s_isascii(i64 n,PyObject**a){ return BOOLS(PyUnicode_IS_ASCII(a[0])); }
static Ro n_s_isupper(i64 n,PyObject**a){ Txt t=txt(a[0]); int any=0; for(i64 i=0;i<t.n;i++){ Py_UCS4 c=at(t,i); if(is_lower(c)||is_title(c)) return BOOLS(0); any|=is_upper(c); } return BOOLS(any); }
static Ro n_s_islower(i64 n,PyObject**a){ Txt t=txt(a[0]); int any=0; for(i64 i=0;i<t.n;i++){ Py_UCS4 c=at(t,i); if(is_upper(c)||is_title(c)) return BOOLS(0); any|=is_lower(c); } return BOOLS(any); }
static Ro n_s_istitle(i64 n,PyObject**a){ Txt t=txt(a[0]); int any=0,before=0; for(i64 i=0;i<t.n;i++){ Py_UCS4 c=at(t,i); if(is_upper(c)||is_title(c)){ if(before) return BOOLS(0); before=any=1; } else if(is_lower(c)){ if(!before) return BOOLS(0); any=1; } else before=0; } return BOOLS(any); }
static Ro n_s_isidentifier(i64 n,PyObject**a){ Txt t=txt(a[0]); if(!PyUnicode_IS_ASCII(a[0])) return BAD(Ro); for(i64 i=0;i<t.n;i++){ Py_UCS4 c=at(t,i); if(!(is_alpha(c)||c=='_'||(i&&a_digit(c)))) return BOOLS(0); } return BOOLS(t.n); }
/* ---- other letters.  -1: more than one letter, or it depends on those around it */
INL i64 low(Py_UCS4 c){ return c<128?a_upper(c)?c+32:c:c==0x3a3||c==0x130?-1:(i64)_PyUnicode_ToLowercase(c); }
INL i64 up(Py_UCS4 c){ return c<128?a_lower(c)?c-32:c:c<256?c==0xdf?-1:(i64)_PyUnicode_ToUppercase(c):_PyUnicode_IsAlpha(c)&&!_PyUnicode_IsLowercase(c)&&!_PyUnicode_IsTitlecase(c)?(i64)c:-1; }
enum { LOWER, UPPER, SWAP, TITLE, CAPITAL };
static PyObject*own_case(PyObject*o,int how){ Txt t=txt(o); int plain=PyUnicode_IS_ASCII(o),word=0; if(!plain&&how>UPPER&&how!=CAPITAL) return NULL; PyObject*r=own_str(t.n,plain?127:0x10ffff); if(!r) return NULL;
    for(i64 i=0;i<t.n;i++){ Py_UCS4 c=at(t,i); i64 x=how==LOWER?low(c):how==UPPER?up(c):how==SWAP?a_lower(c)?up(c):low(c):how==TITLE?word?low(c):up(c):i?low(c):c>=256&&_PyUnicode_ToTitlecase(c)!=c?-1:up(c); if(x<0){ n_o_drop(r); return NULL; } word=is_alpha(c); put(r,i,(Py_UCS4)x); } return own_tight(r); }
static Ro n_s_lower(i64 n,PyObject**a){ return given_(own_case(a[0],LOWER)); }
static Ro n_s_upper(i64 n,PyObject**a){ return given_(own_case(a[0],UPPER)); }
static Ro n_s_swapcase(i64 n,PyObject**a){ return given_(own_case(a[0],SWAP)); }
static Ro n_s_title(i64 n,PyObject**a){ return given_(own_case(a[0],TITLE)); }
static Ro n_s_capitalize(i64 n,PyObject**a){ return given_(own_case(a[0],CAPITAL)); }
static Ro n_s_casefold(i64 n,PyObject**a){ return PyUnicode_IS_ASCII(a[0])?given_(own_case(a[0],LOWER)):BAD(Ro); }
/* ---- methods: a[0] is the string, and there are n with the arguments */
static int own_arg(i64 n,PyObject**a,i64 i,i64*v){ if(i>=n) return 0; Ri r=n_o_unbox_int(a[i]); *v=r.v; return r.e!=0; }      /* an int, if it is there */
static int own_range(Txt t,i64 n,PyObject**a,i64*from,i64*to){ *from=0; *to=PY_SSIZE_T_MAX; if(own_arg(n,a,2,from)||own_arg(n,a,3,to)) return 1; if(*to>t.n) *to=t.n; else if(*to<0){ *to+=t.n; if(*to<0) *to=0; } if(*from<0){ *from+=t.n; if(*from<0) *from=0; } return 0; }
#define WHERE Txt t=txt(a[0]),y; i64 p,q; if(!PyUnicode_CheckExact(a[1])||own_range(t,n,a,&p,&q)) return BAD(Ro); y=txt(a[1]);
static Ro n_s_find(i64 n,PyObject**a){ WHERE return n_o_box_int(own_find(t,y,p,q)); }
static Ro n_s_rfind(i64 n,PyObject**a){ WHERE return n_o_box_int(own_rfind(t,y,p,q)); }
static Ro n_s_index(i64 n,PyObject**a){ WHERE p=own_find(t,y,p,q); return p<0?BAD(Ro):n_o_box_int(p); }
static Ro n_s_rindex(i64 n,PyObject**a){ WHERE p=own_rfind(t,y,p,q); return p<0?BAD(Ro):n_o_box_int(p); }
static Ro n_s_count(i64 n,PyObject**a){ WHERE return n_o_box_int(own_times(t,y,p,q,PY_SSIZE_T_MAX)); }
static Ro n_s_startswith(i64 n,PyObject**a){ WHERE return BOOLS(q-p>=y.n&&own_here(t,p,y)); }
static Ro n_s_endswith(i64 n,PyObject**a){ WHERE return BOOLS(q-p>=y.n&&own_here(t,q-y.n,y)); }
static Ro n_s_removeprefix(i64 n,PyObject**a){ Txt t=txt(a[0]),y=txt(a[1]); return given_(own_sub(a[0],t.n>=y.n&&own_here(t,0,y)?y.n:0,t.n)); }
static Ro n_s_removesuffix(i64 n,PyObject**a){ Txt t=txt(a[0]),y=txt(a[1]); return given_(own_sub(a[0],0,t.n>=y.n&&own_here(t,t.n-y.n,y)?t.n-y.n:t.n)); }
static Ro own_strip(i64 n,PyObject**a,int ends){ Txt t=txt(a[0]); i64 p=0,q=t.n; PyObject*w=n>1&&a[1]!=Py_None?a[1]:NULL; if(w&&!PyUnicode_CheckExact(w)) return BAD(Ro);
    if(ends&1) while(p<q&&(w?n_o_char_in(w,at(t,p)):blank(at(t,p)))) p++; if(ends&2) while(q>p&&(w?n_o_char_in(w,at(t,q-1)):blank(at(t,q-1)))) q--; return given_(own_sub(a[0],p,q)); }
static Ro n_s_strip(i64 n,PyObject**a){ return own_strip(n,a,3); }
static Ro n_s_lstrip(i64 n,PyObject**a){ return own_strip(n,a,1); }
static Ro n_s_rstrip(i64 n,PyObject**a){ return own_strip(n,a,2); }
static int own_push(PyObject*l,PyObject*o){ if(!o) return 1; i64 n=Py_SIZE(l); if(n==*own_cap(l)&&n_o_list_grow(l)) return 1; ((PyObject**)*own_data(l))[n]=o; ((PyVarObject*)l)->ob_size=n+1; return 0; }      /* takes over o */
static Ro n_s_split(i64 n,PyObject**a){ Txt t=txt(a[0]); i64 most=-1,i=0; PyObject*w=n>1&&a[1]!=Py_None?a[1]:NULL; if(w&&(!PyUnicode_CheckExact(w)||!PyUnicode_GET_LENGTH(w))||own_arg(n,a,2,&most)) return BAD(Ro); if(most<0) most=PY_SSIZE_T_MAX;
    Ro l=n_o_list_new('O',0); if(l.e) return l;
    if(w){ Txt y=txt(w); i64 j; while(most-->0&&(j=own_find(t,y,i,t.n))>=0){ if(own_push(l.v,own_sub(a[0],i,j))) return BAD(Ro); i=j+y.n; } return own_push(l.v,own_sub(a[0],i,t.n))?BAD(Ro):l; }
    while(most-->0){ while(i<t.n&&blank(at(t,i))) i++; if(i==t.n) break; i64 j=i++; while(i<t.n&&!blank(at(t,i))) i++; if(own_push(l.v,own_sub(a[0],j,i))) return BAD(Ro); }
    while(i<t.n&&blank(at(t,i))) i++; return i<t.n&&own_push(l.v,own_sub(a[0],i,t.n))?BAD(Ro):l; }
static void own_reverse(PyObject*l);
static Ro n_s_rsplit(i64 n,PyObject**a){ Txt t=txt(a[0]); i64 most=-1,i=t.n; PyObject*w=n>1&&a[1]!=Py_None?a[1]:NULL; if(w&&(!PyUnicode_CheckExact(w)||!PyUnicode_GET_LENGTH(w))||own_arg(n,a,2,&most)) return BAD(Ro); if(most<0) most=PY_SSIZE_T_MAX;
    Ro l=n_o_list_new('O',0); if(l.e) return l;
    if(w){ Txt y=txt(w); i64 j; while(most-->0&&(j=own_rfind(t,y,0,i))>=0){ if(own_push(l.v,own_sub(a[0],j+y.n,i))) return BAD(Ro); i=j; } if(own_push(l.v,own_sub(a[0],0,i))) return BAD(Ro); }
    else { while(most-->0){ while(i>0&&blank(at(t,i-1))) i--; if(!i) break; i64 j=i--; while(i>0&&!blank(at(t,i-1))) i--; if(own_push(l.v,own_sub(a[0],i,j))) return BAD(Ro); }
        while(i>0&&blank(at(t,i-1))) i--; if(i&&own_push(l.v,own_sub(a[0],0,i))) return BAD(Ro); }
    own_reverse(l.v); return l; }
INL int ends_line(Py_UCS4 c){ return (c>=10&&c<=13)||(c>=28&&c<=30)||c==0x85||c==0x2028||c==0x2029; }
static Ro n_s_splitlines(i64 n,PyObject**a){ Txt t=txt(a[0]); int keep=n>1&&a[1]==Py_True; if(n>1&&!PyBool_Check(a[1])) return BAD(Ro); Ro l=n_o_list_new('O',0); if(l.e) return l;
    for(i64 i=0;i<t.n;){ i64 j=i,e; while(j<t.n&&!ends_line(at(t,j))) j++; e=j; if(j<t.n) j+=at(t,j)=='\r'&&j+1<t.n&&at(t,j+1)=='\n'?2:1; if(own_push(l.v,own_sub(a[0],i,keep?j:e))) return BAD(Ro); i=j; } return l; }
static Ro own_part(PyObject*s,i64 p,i64 q,PyObject*mid,int last){ i64 n=PyUnicode_GET_LENGTH(s); PyObject*e=own_str(0,0),*x[3]; if(p<0){ own_keep(s); x[0]=last?e:s; x[1]=e; x[2]=last?s:e; } else { own_keep(mid); x[0]=own_sub(s,0,p); x[1]=mid; x[2]=own_sub(s,q,n); }
    if(!x[0]||!x[1]||!x[2]) return BAD(Ro); Ro r=n_o_tuple(3,x); if(p<0) n_o_drop(s); else for(int i=0;i<3;i++) n_o_drop(x[i]); return r; }
static Ro n_s_partition(i64 n,PyObject**a){ Txt t=txt(a[0]),y=txt(a[1]); if(!y.n) return BAD(Ro); i64 p=own_find(t,y,0,t.n); return own_part(a[0],p,p+y.n,a[1],0); }
static Ro n_s_rpartition(i64 n,PyObject**a){ Txt t=txt(a[0]),y=txt(a[1]); if(!y.n) return BAD(Ro); i64 p=own_rfind(t,y,0,t.n); return own_part(a[0],p,p+y.n,a[1],1); }
static Ro n_s_replace(i64 n,PyObject**a){ Txt t=txt(a[0]),x=txt(a[1]),y=txt(a[2]); i64 most=-1; if(own_arg(n,a,3,&most)) return BAD(Ro); if(most<0) most=PY_SSIZE_T_MAX; i64 k=own_times(t,x,0,t.n,most),z,i=0,o=0; if(!k){ own_keep(a[0]); return (Ro){0,a[0]}; }
    if(y.n>x.n&&__builtin_mul_overflow(k,y.n-x.n,&z)) return BAD(Ro); z=t.n+k*(y.n-x.n); if(z<0) return BAD(Ro); Py_UCS4 m=PyUnicode_MAX_CHAR_VALUE(a[0]),q=PyUnicode_MAX_CHAR_VALUE(a[2]); PyObject*r=own_str(z,m>q?m:q); if(!r) return BAD(Ro); if(!z) return (Ro){0,r};
    for(;k--;){ i64 j=x.n?own_find(t,x,i,t.n):i; own_paste(r,o,t,i,j); o+=j-i; own_paste(r,o,y,0,y.n); o+=y.n; i=j+x.n; if(!x.n&&i<t.n){ own_paste(r,o++,t,i,i+1); i++; } }
    own_paste(r,o,t,i,t.n); return given_(own_tight(r)); }
/* left and right: how many of c to put there */
static PyObject*own_pad(PyObject*s,i64 left,i64 right,Py_UCS4 c){ Txt t=txt(s); if(left<0) left=0; if(right<0) right=0; if(!left&&!right){ own_keep(s); return s; } if(left+right>PY_SSIZE_T_MAX/16) return NULL; Py_UCS4 m=PyUnicode_MAX_CHAR_VALUE(s); PyObject*r=own_str(left+t.n+right,m>c?m:c); if(!r) return NULL;
    for(i64 i=0;i<left;i++) put(r,i,c); own_paste(r,left,t,0,t.n); for(i64 i=0;i<right;i++) put(r,left+t.n+i,c); return r; }
static int own_fill(i64 n,PyObject**a,i64*w,Py_UCS4*c){ *c=' '; if(own_arg(n,a,1,w)||*w>PY_SSIZE_T_MAX/16) return 1; if(n>2){ if(!PyUnicode_CheckExact(a[2])||PyUnicode_GET_LENGTH(a[2])!=1) return 1; *c=at(txt(a[2]),0); } return 0; }
#define PADS i64 w; Py_UCS4 c; if(own_fill(n,a,&w,&c)) return BAD(Ro); i64 more=w-PyUnicode_GET_LENGTH(a[0]); if(more<0) more=0;
static Ro n_s_ljust(i64 n,PyObject**a){ PADS return given_(own_pad(a[0],0,more,c)); }
static Ro n_s_rjust(i64 n,PyObject**a){ PADS return given_(own_pad(a[0],more,0,c)); }
static Ro n_s_center(i64 n,PyObject**a){ PADS i64 l=more/2+(more&w&1); return given_(own_pad(a[0],l,more-l,c)); }
static Ro n_s_zfill(i64 n,PyObject**a){ PADS PyObject*r=own_pad(a[0],more,0,'0'); if(r&&more&&more<PyUnicode_GET_LENGTH(r)){ Py_UCS4 s=at(txt(r),more); if(s=='+'||s=='-'){ put(r,0,s); put(r,more,'0'); } } return given_(r); }
static Ro own_join(Txt*sep,Py_UCS4 m,PyObject**p,i64 k){ if(k==1){ if(!PyUnicode_CheckExact(p[0])) return BAD(Ro); own_keep(p[0]); return (Ro){0,p[0]}; } i64 z=0; for(i64 i=0;i<k;i++){ if(!PyUnicode_CheckExact(p[i])) return BAD(Ro); z+=PyUnicode_GET_LENGTH(p[i]); Py_UCS4 q=PyUnicode_MAX_CHAR_VALUE(p[i]); if(q>m) m=q; }
    if(k&&sep->n&&__builtin_mul_overflow(k-1,sep->n,&(i64){0})) return BAD(Ro); if(k) z+=(k-1)*sep->n; PyObject*r=own_str(z,m); if(!r) return BAD(Ro); if(!z) return (Ro){0,r}; i64 o=0; for(i64 i=0;i<k;i++){ if(i){ own_paste(r,o,*sep,0,sep->n); o+=sep->n; } Txt t=txt(p[i]); own_paste(r,o,t,0,t.n); o+=t.n; } return (Ro){0,r}; }
static Ro n_s_join(i64 n,PyObject**a){ Txt t=txt(a[0]); if(!PyList_CheckExact(a[1])) return BAD(Ro); i64 k=Py_SIZE(a[1]); return own_join(&t,k>1?PyUnicode_MAX_CHAR_VALUE(a[0]):0,*own_data(a[1]),k); }
/* strings, and ints as decimal numbers */
static Ro n_o_concat(i64 n,PyObject**a){ Txt none={"",0,1}; PyObject*small_[16],**p=n>16?malloc((size_t)n*sizeof*p):small_; if(!p) return BAD(Ro); int bad=0; for(i64 i=0;i<n;i++){ if(PyUnicode_CheckExact(a[i])){ own_keep(p[i]=a[i]); continue; } Ri v=n_o_unbox_int(a[i]); Ro s=v.e?BAD(Ro):n_o_str_int(v.v); p[i]=s.e?NULL:s.v; bad|=s.e!=0; }
    Ro r=bad?BAD(Ro):own_join(&none,0,p,n); for(i64 i=0;i<n;i++) n_o_drop(p[i]); if(p!=small_) free(p); return r; }
/* ---- numbers in strings: the usual ways to write them, other ones fail */
static Ri n_o_str_int_(PyObject*s,i64 base){ Txt t=txt(s); i64 p=0,q=t.n; if(base<2||base>36||!PyUnicode_IS_ASCII(s)) return BAD(Ri); while(p<q&&blank(at(t,p))) p++; while(q>p&&blank(at(t,q-1))) q--; int neg=0; if(p<q&&(at(t,p)=='-'||at(t,p)=='+')) neg=at(t,p++)=='-'; if(p==q) return BAD(Ri);
    i64 v=0; for(;p<q;p++){ Py_UCS4 c=at(t,p); int d=a_digit(c)?(int)c-'0':a_lower(c)?(int)c-'a'+10:a_upper(c)?(int)c-'A'+10:99; if(d>=base||__builtin_mul_overflow(v,base,&v)||__builtin_sub_overflow(v,d,&v)) return BAD(Ri); } if(!neg&&v==INT64_MIN) return BAD(Ri); return (Ri){0,neg?v:-v}; }
static Rf n_o_str_float_(PyObject*s){ Txt t=txt(s); char b[64]; i64 p=0,q=t.n; if(!PyUnicode_IS_ASCII(s)) return BAD(Rf); while(p<q&&blank(at(t,p))) p++; while(q>p&&blank(at(t,q-1))) q--; if(p==q||q-p>=64) return BAD(Rf);
    for(i64 i=p;i<q;i++){ Py_UCS4 c=at(t,i); if(!a_digit(c)&&c!='.'&&c!='e'&&c!='E'&&c!='+'&&c!='-') return BAD(Rf); b[i-p]=(char)c; } b[q-p]=0; char*e; f64 v=strtod(b,&e); return *e||v-v!=0?BAD(Rf):(Rf){0,v}; }      /* (too large: Python knows) */
/* format(o, spec) for [[fill]align][sign][0][width][,][.digits][type] of ints, floats and strings (theorems/threads.py, SPEC, has the same) */
static Ro n_o_format(PyObject*o,PyObject*spec){ Txt s=txt(spec); i64 i=0,w=0,prec=-1; Py_UCS4 fill=' ',align=0,sign='-',ty=0; int comma=0,zero=0,signs=0,filled=0;
#define IS_ALIGN(c) ((c)=='<'||(c)=='>'||(c)=='^'||(c)=='=')
    if(s.n>1&&IS_ALIGN(at(s,1))){ fill=at(s,0); align=at(s,1); i=2; filled=1; } else if(s.n&&IS_ALIGN(at(s,0))){ align=at(s,0); i=1; } if(i<s.n&&(at(s,i)=='+'||at(s,i)=='-'||at(s,i)==' ')) sign=at(s,i++),signs=1;
    if(i<s.n&&at(s,i)=='0'){ zero=1; i++; if(!align) align='='; if(!filled) fill='0'; } for(;i<s.n&&a_digit(at(s,i));i++) if((w=w*10+at(s,i)-'0')>1000000) return BAD(Ro); if(i<s.n&&at(s,i)==','){ comma=1; i++; }
    if(i<s.n&&at(s,i)=='.'){ i64 j=++i; prec=0; for(;i<s.n&&a_digit(at(s,i));i++) if((prec=prec*10+at(s,i)-'0')>300) return BAD(Ro); if(i==j) return BAD(Ro); } if(i<s.n) ty=at(s,i++); if(i<s.n) return BAD(Ro);
    if(PyUnicode_CheckExact(o)){ if((ty&&ty!='s')||comma||zero||signs||align=='=') return BAD(Ro); Txt t=txt(o); i64 n=prec>=0&&prec<t.n?prec:t.n; PyObject*c=own_sub(o,0,n); if(!c) return BAD(Ro); i64 more=w>n?w-n:0,l=align=='>'?more:align=='^'?more/2:0; PyObject*r=own_pad(c,l,more-l,fill); n_o_drop(c); return given_(r); }
    char b[700],*p=b+1; int n; if(!align) align='>'; if(zero&&comma) return BAD(Ro);
    if(PyBool_Check(o)) return BAD(Ro);
    if(PyLong_CheckExact(o)&&(!ty||ty=='d'||ty=='x'||ty=='X'||ty=='b'||ty=='o')){ Ri v=n_o_unbox_int(o); if(v.e||prec>=0||(comma&&ty&&ty!='d')) return BAD(Ro); u64 u=v.v<0?-(u64)v.v:(u64)v.v; unsigned base=ty=='x'||ty=='X'?16:ty=='b'?2:ty=='o'?8:10; char d[70],*q=d+70; const char*set=ty=='X'?"0123456789ABCDEF":"0123456789abcdef"; do{ *--q=set[u%base]; u/=base; }while(u); n=(int)(d+70-q); *p=v.v<0?'-':'+'; memcpy(p+1,q,(size_t)n); n++; }
    else { f64 v; if(PyFloat_CheckExact(o)) v=PyFloat_AS_DOUBLE(o); else { Ri x=n_o_unbox_int(o); if(x.e||x.v>(1ll<<53)||x.v<-(1ll<<53)) return BAD(Ro); v=(f64)x.v; } if(v-v!=0) return BAD(Ro); int neg=signbit(v)!=0; if(neg) v=-v; *p=neg?'-':'+';
        if(!ty){ if(prec>=0) return BAD(Ro); n=own_repr(p+1,v); if(n<0) return BAD(Ro); } else if(ty=='f'||ty=='F') n=snprintf(p+1,690,"%.*f",prec<0?6:(int)prec,v); else if(ty=='e') n=snprintf(p+1,690,"%.*e",prec<0?6:(int)prec,v); else if(ty=='%'){ v*=100; if(v-v!=0) return BAD(Ro); n=snprintf(p+1,690,"%.*f%%",prec<0?6:(int)prec,v); } else return BAD(Ro); if(n<0||n>=690) return BAD(Ro); n++; }
    if(comma){ int whole=1; while(whole<n&&a_digit((Py_UCS1)p[whole])) whole++; char c[700]; int k=0; if(n+whole/3>=700) return BAD(Ro); for(int j=0;j<n;j++){ if(j>1&&j<whole&&(whole-j)%3==0) c[k++]=','; c[k++]=p[j]; } memcpy(p,c,(size_t)k); n=k; }
    if(*p=='+'){ if(sign=='-'){ p++; n--; } else *p=(char)sign; } int head=*p=='-'||*p=='+'||*p==' ';
    if(w<=n) return given_(own_ascii(p,n)); i64 more=w-n,l=align=='<'?0:align=='^'?more/2:more; PyObject*c=own_ascii(p,n),*r=c?own_pad(c,l,more-l,fill):NULL; n_o_drop(c); if(r&&align=='='&&head){ Py_UCS4 x=at(txt(r),more); put(r,more,fill); put(r,0,x); } return given_(r); }

/* ---- lists and parts of lists and strings */
static void own_reverse(PyObject*l){ i64 n=Py_SIZE(l); if(own_size(l)==1){ uint8_t*d=*own_data(l); for(i64 i=0,j=n-1;i<j;i++,j--){ uint8_t t=d[i]; d[i]=d[j]; d[j]=t; } } else { u64*d=*own_data(l); for(i64 i=0,j=n-1;i<j;i++,j--){ u64 t=d[i]; d[i]=d[j]; d[j]=t; } } }
static i64 n_o_reverse(PyObject*l){ own_reverse(l); return 0; }
static Ro n_o_slice(PyObject*o,i64 a,i64 b,i64 st,i64 given){ int text=PyUnicode_CheckExact(o); if(!text&&!own_list(o)) return BAD(Ro); i64 n=text?PyUnicode_GET_LENGTH(o):Py_SIZE(o),m; if(!(given&4)) st=1; if(!st||st==INT64_MIN) return BAD(Ro);
    i64 lo=st<0?-1:0,hi=st<0?n-1:n; if(!(given&1)) a=st<0?hi:lo; else if(a<0){ a+=n; if(a<lo) a=lo; } else if(a>hi) a=hi; if(!(given&2)) b=st<0?lo:hi; else if(b<0){ b+=n; if(b<lo) b=lo; } else if(b>hi) b=hi;
    m=st>0?(b>a?(b-a-1)/st+1:0):(a>b?(a-b-1)/-st+1:0);
    if(text){ if(st==1||!m) return given_(own_sub(o,m?a:0,m?b:0)); Txt t=txt(o); PyObject*r=own_str(m,PyUnicode_MAX_CHAR_VALUE(o)); if(!r) return BAD(Ro); for(i64 i=0;i<m;i++,a+=st) put(r,i,at(t,a)); return given_(own_tight(r)); }
    i64 z=own_size(o); Ro r=n_o_list_new(own_plain(o)?'O':((NList*)o)->dt,m); if(r.e) return r; char*d=*own_data(r.v),*s=*own_data(o); if(!m) return r;
    if(st==1) memcpy(d,s+a*z,(size_t)(m*z)); else if(z==1) for(i64 i=0;i<m;i++,a+=st) d[i]=s[a]; else for(i64 i=0;i<m;i++,a+=st) ((u64*)d)[i]=((u64*)s)[a]; if(own_plain(o)) own_items((PyObject**)d,m); ((PyVarObject*)r.v)->ob_size=m; return r; }
/* of numbers and strings.  (Floats: what Python does with a nan depends on how it sorts) */
static int cmp_int(const void*,const void*);
static int cmp_bool(const void*a,const void*b){ return *(const uint8_t*)a-*(const uint8_t*)b; }
static int own_merge(u64*d,i64 n,int(*less)(u64,u64),int rev){ u64*t=malloc((size_t)n*8),*from=d,*to=t; if(!t) return 1;      /* keeps the order of those that are equal */
    for(i64 i=0;i<n;i+=8){ i64 e=i+8<n?i+8:n; for(i64 j=i+1;j<e;j++){ u64 x=d[j]; i64 k=j; while(k>i&&(rev?less(d[k-1],x):less(x,d[k-1]))){ d[k]=d[k-1]; k--; } d[k]=x; } }
    for(i64 w=8;w<n;w*=2){ for(i64 i=0;i<n;i+=2*w){ i64 m=i+w<n?i+w:n,e=i+2*w<n?i+2*w:n,p=i,q=m; for(i64 k=i;k<e;k++) to[k]=p<m&&(q>=e||!(rev?less(from[p],from[q]):less(from[q],from[p])))?from[p++]:from[q++]; } u64*x=from; from=to; to=x; }
    if(from!=d) memcpy(d,from,(size_t)n*8); free(t); return 0; }
static int text_less(u64 a,u64 b){ return n_o_str_cmp((PyObject*)a,(PyObject*)b)<0; }
static int float_less(u64 a,u64 b){ f64 x,y; memcpy(&x,&a,8); memcpy(&y,&b,8); return x<y; }
static i64 n_o_sort(PyObject*l,i64 rev){ i64 n=Py_SIZE(l); void*d=*own_data(l); if(n<2) return 0;
    if(own_plain(l)){ PyObject**p=d; for(i64 i=0;i<n;i++) if(!PyUnicode_CheckExact(p[i])) return 1; return own_merge(d,n,text_less,rev!=0); }
    char k=((NList*)l)->dt; if(k=='d'){ f64*p=d; for(i64 i=0;i<n;i++) if(p[i]!=p[i]) return 1; return own_merge(d,n,float_less,rev!=0); }      /* (0.0 and -0.0 are equal: their order stays) */
    if(k=='i'){ i64*p=d,u=1,v=1; for(i64 i=1;i<n&&(u|v);i++){ u&=p[i-1]<=p[i]; v&=p[i-1]>=p[i]; } if(u&&!rev||v&&rev) return 0; if(u||v){ own_reverse(l); return 0; } qsort(d,(size_t)n,8,cmp_int); } else qsort(d,(size_t)n,1,cmp_bool); if(rev) own_reverse(l); return 0; }
static Ro n_o_to_list(PyObject*o,i64 kind){ return own_list(o)&&kind==(own_plain(o)?'O':((NList*)o)->dt)?n_o_slice(o,0,0,1,0):BAD(Ro); }
static i64 n_o_list_del(PyObject*l,i64 i){ i64 n=Py_SIZE(l),z=own_size(l); char*d=*own_data(l); PyObject*old=own_plain(l)?((PyObject**)d)[i]:NULL; memmove(d+i*z,d+(i+1)*z,(size_t)((n-1-i)*z)); ((PyVarObject*)l)->ob_size=n-1; n_o_drop(old); return 0; }
static Ri n_o_list_insert(PyObject*l,i64 i){ i64 n=Py_SIZE(l),z=own_size(l); if(i<0){ i+=n; if(i<0) i=0; } if(i>n) i=n; if(n==*own_cap(l)&&n_o_list_grow(l)) return BAD(Ri); char*d=*own_data(l); memmove(d+(i+1)*z,d+i*z,(size_t)((n-i)*z)); ((PyVarObject*)l)->ob_size=n+1; return (Ri){0,i}; }
static Ri n_o_list_find(PyObject*l,PyObject*x,i64 how){ if(!own_plain(l)) return BAD(Ri); PyObject**p=*own_data(l); for(i64 i=0;i<Py_SIZE(l);i++){ int r=own_same(p[i],x); if(r<0) return BAD(Ri); if(r) return (Ri){0,i}; } return how?BAD(Ri):(Ri){0,-1}; }
static Ri n_o_list_count(PyObject*l,PyObject*x){ if(!own_plain(l)) return BAD(Ri); i64 k=0; PyObject**p=*own_data(l); for(i64 i=0;i<Py_SIZE(l);i++){ int r=own_same(p[i],x); if(r<0) return BAD(Ri); k+=r; } return (Ri){0,k}; }
/* a + b and a * b of strings and lists (the numbers of n_binop) */
static Ro n_o_binop(i64 k,PyObject*a,PyObject*b){ if(Py_TYPE(a)==&PySet_Type||Py_TYPE(a)==&PyFrozenSet_Type) return own_set_op(k,a,b); if(k==0||k==7){ if(PyUnicode_CheckExact(a)&&PyUnicode_CheckExact(b)){ own_keep(a); return n_o_str_cat(a,b); } if(k||!own_list(a)||Py_TYPE(a)!=Py_TYPE(b)) return BAD(Ro); Ro r=n_o_slice(a,0,0,1,0); return r.e||n_o_extend(r.v,b)?BAD(Ro):r; }
    if(k==2||k==9){ if(PyLong_CheckExact(a)){ PyObject*t=a; a=b; b=t; if(k==9) return BAD(Ro); } Ri v=n_o_unbox_int(b); if(v.e) return BAD(Ro); if(own_list(a)) return k==2?n_o_list_repeat(a,v.v):BAD(Ro); if(!PyUnicode_CheckExact(a)) return BAD(Ro);
        Txt t=txt(a); i64 z; if(v.v<=0||!t.n) return given_(own_str(0,0)); if(v.v==1){ own_keep(a); return (Ro){0,a}; } if(__builtin_mul_overflow(t.n,v.v,&z)) return BAD(Ro); PyObject*r=own_str(z,PyUnicode_MAX_CHAR_VALUE(a)); if(!r) return BAD(Ro); for(i64 i=0;i<v.v;i++) own_paste(r,i*t.n,t,0,t.n); return (Ro){0,r}; }
    return BAD(Ro); }
