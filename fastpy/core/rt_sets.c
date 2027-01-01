/* The operators and methods of sets in a call that runs without the GIL: step by step what Python does (Objects/setobject.c), because what is where in the table decides in which order a program sees the items */
static int own_add(PySetObject*s,PyObject*k,Py_hash_t h){ int bad; setentry*e=own_look(s,k,h,&bad); if(bad) return 1; if(e->key&&e->hash!=-1) return 0;
    int fresh=!e->key; own_keep(k); e->key=k; e->hash=h; s->used++; if(!fresh) return 0; s->fill++; return (u64)s->fill*5<(u64)s->mask*3?0:own_resize(s,s->used>50000?s->used*2:s->used*4); }
static int own_in(PySetObject*s,PyObject*k,Py_hash_t h){ int bad; setentry*e=own_look(s,k,h,&bad); return bad?-1:e->key&&e->hash!=-1; }
/* 1: it was there; -1: only Python knows */
static int own_discard(PySetObject*s,PyObject*k,Py_hash_t h){ int bad; setentry*e=own_look(s,k,h,&bad); if(bad) return -1; if(!e->key||e->hash==-1) return 0; PyObject*old=e->key; e->key=(PyObject*)&own_gone; e->hash=-1; s->used--; n_o_drop(old); return 1; }
static i64 n_o_set_add(PyObject*o,PyObject*k){ return own_add((PySetObject*)o,k,own_hash(k)); }
static Rb n_o_set_has(PyObject*o,PyObject*k){ int r=own_in((PySetObject*)o,k,own_hash(k)); return r<0?BAD(Rb):(Rb){0,r}; }
static i64 n_o_set_del(PyObject*o,PyObject*k,i64 must){ int r=own_discard((PySetObject*)o,k,own_hash(k)); return r<0||(!r&&must); }

/* One item after the other of a list, tuple, set or dict (its keys): 1, 0 at the end, -1 if this is something else.  It is held by what is walked through, which must not change meanwhile, or (made) a new object, for DONE to give up */
typedef struct { PyObject*o,*k; Py_hash_t h; i64 i; int kind,made; } Walk;
static int own_step_(Walk*w){ PyObject*o=w->o; Ro r={0,NULL}; switch(w->kind){
    case LIST: if(w->i>=Py_SIZE(o)) return 0; if(own_plain(o)) r.v=((PyObject**)*own_data(o))[w->i]; else { w->made=1; NList*l=(NList*)o; if(l->dt=='i') r=n_o_box_int(((i64*)l->data)[w->i]); else if(l->dt=='d') r=n_o_box_float(((f64*)l->data)[w->i]); else r.v=n_o_box_bool(((char*)l->data)[w->i]); } w->i++; break;
    case TUPLE: if(w->i>=Py_SIZE(o)) return 0; r.v=PyTuple_GET_ITEM(o,w->i++); break;
    case DICT: { NDict*d=(NDict*)o; while(w->i<d->nent&&d->ent[w->i].h==NDEAD) w->i++; if(w->i>=d->nent) return 0; NEnt*e=&d->ent[w->i++]; if(d->kt=='O') r.v=e->k.o; else { w->made=1; r=n_o_box_int(e->k.i); } break; }
    default: return -1; }
    if(r.e||!r.v) return -1; w->k=r.v; w->h=own_hash(r.v); return w->h==-1?-1:1; }
static inline __attribute__((always_inline)) int own_step(Walk*w){ if(w->kind!=SET) return own_step_(w); PySetObject*s=(PySetObject*)w->o; i64 i=w->i,m=s->mask; setentry*t=s->table; while(i<=m&&(!t[i].key||t[i].hash==-1)) i++; if(i>m) return 0; w->k=t[i].key; w->h=t[i].hash; w->i=i+1; return 1; }
#define DONE(w) do{ if(w.made) n_o_drop(w.k); }while(0)
#define WALK(w,from) Walk w={from,NULL,0,0,own_kind(from),0}; int w##_r; while((w##_r=own_step(&w))>0)
#define SETP(o) ((PySetObject*)(o))
#define IS_SET(o) (Py_TYPE(o)==&PySet_Type)

static void own_wipe(PySetObject*s){ setentry keep[PySet_MINSIZE],*t=s->table,*big=t==s->smalltable?NULL:t; i64 n=s->mask; if(!big){ memcpy(keep,t,sizeof keep); t=keep; }
    memset(s->smalltable,0,sizeof s->smalltable); s->table=s->smalltable; s->mask=PySet_MINSIZE-1; s->fill=s->used=0; for(i64 i=0;i<=n;i++) if(t[i].key&&t[i].hash!=-1) n_o_drop(t[i].key); free(big); }
static int own_gather(PySetObject*s,PySetObject*o){ if(o==s||!o->used) return 0; if((u64)(s->fill+o->used)*5>=(u64)s->mask*3&&own_resize(s,(s->used+o->used)*2)) return 1;
    if(s->fill){ for(i64 i=0;i<=o->mask;i++) if(o->table[i].key&&o->table[i].hash!=-1&&own_add(s,o->table[i].key,o->table[i].hash)) return 1; return 0; }
    int same=s->mask==o->mask&&o->fill==o->used; s->fill=s->used=o->used;      /* (empty: each goes to the first free place) */
    for(i64 i=0;i<=o->mask;i++){ setentry*e=&o->table[i]; if(!e->key||e->hash==-1) continue; own_keep(e->key); if(same) s->table[i]=*e; else keys_place(s->table,(u64)s->mask,e->key,e->hash); } return 0; }
static int own_put_all(PySetObject*s,PyObject*o){ if(IS_SET(o)) return own_gather(s,SETP(o));
    if(own_kind(o)==DICT){ i64 n=((NDict*)o)->used; if((u64)(s->fill+n)*5>=(u64)s->mask*3&&own_resize(s,(s->used+n)*2)) return 1; }
    WALK(w,o){ int bad=own_add(s,w.k,w.h); DONE(w); if(bad) return 1; } return w_r<0; }
static Ro n_o_set_copy(PyObject*o){ Ro r=n_o_set_new(NULL); return r.e||own_put_all(SETP(r.v),o)?BAD(Ro):r; }
static Ro own_both(PyObject*s,PyObject*o){ if(s==o) return n_o_set_copy(s); Ro r=n_o_set_new(NULL); if(r.e) return r; PySetObject*to=SETP(r.v); int set=IS_SET(o); if(set&&SETP(o)->used>SETP(s)->used){ PyObject*t=s; s=o; o=t; }
    WALK(w,o){ int in=own_in(SETP(s),w.k,w.h),bad=in<0||(in&&own_add(to,w.k,w.h)); DONE(w); if(bad) return BAD(Ro); if(in&&!set&&to->used>=SETP(s)->used){ w_r=0; break; } } return w_r<0?BAD(Ro):r; }
static int own_take_out(PySetObject*s,PyObject*o){ if((PyObject*)s==o){ own_wipe(s); return 0; } PyObject*few=NULL; if(IS_SET(o)&&SETP(o)->used>>3>s->used){ Ro r=own_both((PyObject*)s,o); if(r.e) return 1; o=few=r.v; }
    WALK(w,o){ int r=own_discard(s,w.k,w.h); DONE(w); if(r<0) return 1; } if(w_r<0) return 1; n_o_drop(few);
    return (u64)(s->fill-s->used)<=(u64)s->mask/4?0:own_resize(s,s->used>50000?s->used*2:s->used*4); }
static Ro own_minus(PyObject*s,PyObject*o){ int k=own_kind(o); i64 n=k==SET?SETP(o)->used:k==DICT?((NDict*)o)->used:-1;
    if(n<0||SETP(s)->used>>2>n){ Ro r=n_o_set_copy(s); return r.e||own_take_out(SETP(r.v),o)?BAD(Ro):r; }
    Ro r=n_o_set_new(NULL); if(r.e) return r; WALK(w,s){ int in; if(k==SET) in=own_in(SETP(o),w.k,w.h); else if(((NDict*)o)->kt=='O'){ Ro f=n_o_nd_find(o,w.k); in=f.e?-1:f.v!=NULL; } else { Ri v=n_o_unbox_int(w.k); in=v.e?-1:nd_find_i((NDict*)o,v.v,hash_i64(v.v))!=NULL; }
        int bad=in<0||(!in&&own_add(SETP(r.v),w.k,w.h)); DONE(w); if(bad) return BAD(Ro); } return r; }
static int own_turn(PySetObject*s,PyObject*o){ WALK(w,o){ int r=own_discard(s,w.k,w.h); if(!r) r=own_add(s,w.k,w.h)?-1:0; DONE(w); if(r<0) return 1; } return w_r<0; }      /* in one of them, not in both */
static int own_turn_all(PySetObject*s,PyObject*o){ if((PyObject*)s==o){ own_wipe(s); return 0; } int k=own_kind(o); if(k==SET||k==DICT) return own_turn(s,o); Ro r=n_o_set_copy(o); if(r.e||own_turn(s,r.v)) return 1; n_o_drop(r.v); return 0; }
static Ro own_either(PyObject*s,PyObject*o){ Ro r=n_o_set_new(NULL); return r.e||own_put_all(SETP(r.v),o)||own_turn(SETP(r.v),s)?BAD(Ro):r; }
/* s gets the items of t, which goes away (set_swap_bodies) */
static void own_become(PySetObject*s,PySetObject*t){ own_wipe(s); s->fill=t->fill; s->used=t->used; s->mask=t->mask; memcpy(s->smalltable,t->smalltable,sizeof s->smalltable); s->table=t->table==t->smalltable?s->smalltable:t->table;
    t->table=t->smalltable; t->mask=PySet_MINSIZE-1; t->fill=t->used=0; memset(t->smalltable,0,sizeof t->smalltable); n_o_drop((PyObject*)t); }
static int own_below(PyObject*s,PyObject*o){ if(!IS_SET(o)){ Ro r=own_both(s,o); if(r.e) return -1; int y=SETP(r.v)->used==SETP(s)->used; n_o_drop(r.v); return y; }
    if(SETP(s)->used>SETP(o)->used) return 0; WALK(w,s){ int in=own_in(SETP(o),w.k,w.h); DONE(w); if(in<1) return in; } return 1; }
static int own_apart(PyObject*s,PyObject*o){ if(s==o) return !SETP(s)->used; if(IS_SET(o)&&SETP(o)->used>SETP(s)->used){ PyObject*t=s; s=o; o=t; } WALK(w,o){ int in=own_in(SETP(s),w.k,w.h); DONE(w); if(in) return in<0?-1:0; } return w_r<0?-1:1; }

static Ro n_o_set_pop(PyObject*o){ PySetObject*s=SETP(o); if(!s->used) return BAD(Ro); i64 i=s->finger&s->mask; while(!s->table[i].key||s->table[i].hash==-1) if(++i>s->mask) i=0; PyObject*k=s->table[i].key; s->table[i].key=(PyObject*)&own_gone; s->table[i].hash=-1; s->used--; s->finger=i+1; return (Ro){0,k}; }
static Ro own_set_op(i64 k,PyObject*a,PyObject*b){ if(!IS_SET(b)) return BAD(Ro); if(k<7){ if(k==1) return own_minus(a,b); if(k==4) return own_both(a,b); if(k==6) return own_either(a,b); if(k!=5) return BAD(Ro); Ro r=n_o_set_copy(a); return r.e||(a!=b&&own_gather(SETP(r.v),SETP(b)))?BAD(Ro):r; }
    int bad; if(k==8) bad=own_take_out(SETP(a),b); else if(k==12) bad=own_gather(SETP(a),SETP(b)); else if(k==13) bad=own_turn_all(SETP(a),b); else if(k==11){ Ro r=own_both(a,b); bad=(int)r.e; if(!bad) own_become(SETP(a),SETP(r.v)); } else bad=1;
    if(bad) return BAD(Ro); own_keep(a); return (Ro){0,a}; }
static Rb n_o_rich(PyObject*a,PyObject*b,i64 op){ if(!IS_SET(a)||!IS_SET(b)) return BAD(Rb); i64 n=SETP(a)->used,m=SETP(b)->used; int r=0;
    switch(op){ case Py_EQ: case Py_NE: r=n==m?own_below(a,b):0; if(op==Py_NE&&r>=0) r=!r; break; case Py_LE: r=own_below(a,b); break; case Py_GE: r=own_below(b,a); break; case Py_LT: r=n<m?own_below(a,b):0; break; default: r=n>m?own_below(b,a):0; } return r<0?BAD(Rb):(Rb){0,r}; }

/* the methods: f(how many, the set and the arguments) */
#define NOTHING(bad) return (bad)?BAD(Ro):(Ro){0,Py_None}
#define TRUTH(x) { int r_=(x); return r_<0?BAD(Ro):(Ro){0,r_?Py_True:Py_False}; }
static Ro n_s_copy(i64 n,PyObject**a){ return n==1?n_o_set_copy(a[0]):BAD(Ro); }
static Ro n_s_clear(i64 n,PyObject**a){ if(n!=1) return BAD(Ro); own_wipe(SETP(a[0])); NOTHING(0); }
static Ro n_s_update(i64 n,PyObject**a){ for(i64 i=1;i<n;i++) if(own_put_all(SETP(a[0]),a[i])) return BAD(Ro); NOTHING(0); }
static Ro n_s_union(i64 n,PyObject**a){ Ro r=n_o_set_copy(a[0]); for(i64 i=1;i<n&&!r.e;i++) if(a[i]!=a[0]&&own_put_all(SETP(r.v),a[i])) return BAD(Ro); return r; }
static Ro n_s_intersection(i64 n,PyObject**a){ if(n==1) return n_o_set_copy(a[0]); Ro r=own_both(a[0],a[1]); for(i64 i=2;i<n&&!r.e;i++){ PyObject*old=r.v; r=own_both(old,a[i]); n_o_drop(old); } return r; }
static Ro n_s_difference(i64 n,PyObject**a){ if(n==1) return n_o_set_copy(a[0]); Ro r=own_minus(a[0],a[1]); for(i64 i=2;i<n&&!r.e;i++) if(own_take_out(SETP(r.v),a[i])) return BAD(Ro); return r; }
static Ro n_s_symmetric_difference(i64 n,PyObject**a){ return n==2?own_either(a[0],a[1]):BAD(Ro); }
static Ro n_s_intersection_update(i64 n,PyObject**a){ Ro r=n_s_intersection(n,a); if(r.e) return r; own_become(SETP(a[0]),SETP(r.v)); NOTHING(0); }
static Ro n_s_difference_update(i64 n,PyObject**a){ for(i64 i=1;i<n;i++) if(own_take_out(SETP(a[0]),a[i])) return BAD(Ro); NOTHING(0); }
static Ro n_s_symmetric_difference_update(i64 n,PyObject**a){ NOTHING(n!=2||own_turn_all(SETP(a[0]),a[1])); }
static Ro n_s_issubset(i64 n,PyObject**a){ if(n!=2) return BAD(Ro); TRUTH(own_below(a[0],a[1])) }
static Ro n_s_issuperset(i64 n,PyObject**a){ if(n!=2) return BAD(Ro); if(IS_SET(a[1])) TRUTH(own_below(a[1],a[0])) WALK(w,a[1]){ int in=own_in(SETP(a[0]),w.k,w.h); DONE(w); if(in<1) TRUTH(in) } TRUTH(w_r<0?-1:1) }
static Ro n_s_isdisjoint(i64 n,PyObject**a){ if(n!=2) return BAD(Ro); TRUTH(own_apart(a[0],a[1])) }
#undef NOTHING
#undef TRUTH
#undef WALK
#undef DONE
#undef SETP
#undef IS_SET
