/* C ceilings, same algorithms, idiomatic C, no overflow or bounds checks */
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <math.h>
#include <time.h>
typedef int64_t i64; typedef uint64_t u64; typedef double f64;
static double now(void){struct timespec t;clock_gettime(CLOCK_MONOTONIC,&t);return t.tv_sec+t.tv_nsec*1e-9;}
static volatile i64 N; static char OUT[256];
static void RI(i64 v){char b[40];snprintf(b,40,"%s%lld",*OUT?" ":"",(long long)v);strcat(OUT,b);}
static void RU(u64 v){sprintf(OUT,"%llu",(unsigned long long)v);}
static void RF(f64 v){char b[40];snprintf(b,40,"%s%.17g",*OUT?" ":"",v);strcat(OUT,b);}
#define LCG(x) (((x)*1103515245+12345)&0x7fffffff)
#define NEW(T,n) ((T*)calloc((n),sizeof(T)))
__attribute__((noinline)) i64 fib(i64 n){return n<2?n:fib(n-1)+fib(n-2);}
static void b_fib(void){N=30;RI(fib(N));}
static void b_collatz(void){N=60000;i64 l=N,best=0,arg=0;for(i64 i=1;i<l;i++){i64 n=i,c=0;while(n!=1){n=n%2==0?n/2:3*n+1;c++;}if(c>best){best=c;arg=i;}}RI(arg);}
static void b_hash(void){N=1000000;i64 n=N;u64 h=0xcbf29ce484222325ull,x=88172645463325252ull;for(i64 i=0;i<n;i++){x^=x>>12;x^=x<<25;x^=x>>27;u64 r=x*0x2545F4914F6CDD1Dull;h=(h^(r&255))*0x100000001b3ull;}RU(h);}
static i64 q(i64 f,i64 c,i64 a,i64 b){if(c==f)return 1;i64 n=0,s=f&~(c|a|b);while(s){i64 t=s&-s;s^=t;n+=q(f,c|t,((a|t)<<1)&f,(b|t)>>1);}return n;}
static void b_nqueens(void){N=9;RI(q((1<<N)-1,0,0,0));}
static void b_fannkuch(void){N=9;i64 n=N,*p=malloc(3*n*8+64),*qv=p+n+1,*s=qv+n+1,sign=1,mx=0,tot=0;for(i64 i=0;i<n;i++)p[i]=qv[i]=s[i]=i;
 for(;;){i64 q0=p[0];if(q0){for(i64 i=1;i<n;i++)qv[i]=p[i];i64 fl=1;for(;;){i64 qq=qv[q0];if(!qq){tot+=sign*fl;if(fl>mx)mx=fl;break;}qv[q0]=q0;if(q0>=3){i64 i=1,j=q0-1;while(i<j){i64 t=qv[i];qv[i]=qv[j];qv[j]=t;i++;j--;}}q0=qq;fl++;}}
 if(sign==1){i64 t=p[0];p[0]=p[1];p[1]=t;sign=-1;}else{i64 t=p[1];p[1]=p[2];p[2]=t;sign=1;for(i64 i=2;i<n;i++){i64 sx=s[i];if(sx){s[i]=sx-1;break;}if(i==n-1){RI(tot);RI(mx);free(p);return;}s[i]=i;t=p[0];for(i64 j=0;j<=i;j++)p[j]=p[j+1];p[i+1]=t;}}}}
static void b_nsieve(void){N=2000000;i64 m=N,c=0;uint8_t*f=malloc(m);memset(f,1,m);for(i64 i=2;i<m;i++)if(f[i]){c++;for(i64 j=i+i;j<m;j+=i)f[j]=0;}RI(c);free(f);}
static void b_mandelbrot(void){N=200;i64 n=N,tot=0;for(i64 y=0;y<n;y++){f64 ci=2.0*y/n-1;for(i64 x=0;x<n;x++){f64 cr=2.0*x/n-1.5,zr=0,zi=0;i64 i=0;while(i<50&&zr*zr+zi*zi<=4){f64 t=zr*zr-zi*zi+cr;zi=2*zr*zi+ci;zr=t;i++;}tot+=i;}}RI(tot);}
typedef struct{f64 x,y,z,vx,vy,vz,m;}B;
#define SM (4*M_PI*M_PI)
#define DY 365.24
__attribute__((noinline)) static void advance(B*b,i64 n,f64 dt,i64 st){for(i64 k=0;k<st;k++){for(i64 i=0;i<n;i++)for(i64 j=i+1;j<n;j++){f64 dx=b[i].x-b[j].x,dy=b[i].y-b[j].y,dz=b[i].z-b[j].z,d2=dx*dx+dy*dy+dz*dz,mg=dt/(d2*sqrt(d2)),bm=b[j].m*mg,am=b[i].m*mg;b[i].vx-=dx*bm;b[i].vy-=dy*bm;b[i].vz-=dz*bm;b[j].vx+=dx*am;b[j].vy+=dy*am;b[j].vz+=dz*am;}for(i64 i=0;i<n;i++){b[i].x+=dt*b[i].vx;b[i].y+=dt*b[i].vy;b[i].z+=dt*b[i].vz;}}}
static void b_nbody(void){B b[5]={{0,0,0,0,0,0,SM},
{4.84143144246472090e+00,-1.16032004402742839e+00,-1.03622044471123109e-01,1.66007664274403694e-03*DY,7.69901118419740425e-03*DY,-6.90460016972063023e-05*DY,9.54791938424326609e-04*SM},
{8.34336671824457987e+00,4.12479856412430479e+00,-4.03523417114321381e-01,-2.76742510726241780e-03*DY,4.99852801234917238e-03*DY,2.30417297573763929e-05*DY,2.85885980666130812e-04*SM},
{1.28943695621391310e+01,-1.51111514016986312e+01,-2.23307578892655734e-01,2.96460137564761618e-03*DY,2.37847173959480950e-03*DY,-2.96589568540237556e-05*DY,4.36624404335156298e-05*SM},
{1.53796971148509165e+01,-2.59193146099879641e+01,1.79258772950371181e-01,2.68067772490389322e-03*DY,1.62824170038242295e-03*DY,-9.51592254519715870e-05*DY,5.15138902046611451e-05*SM}};
f64 p[3]={0};for(int i=0;i<5;i++){p[0]+=b[i].vx*b[i].m;p[1]+=b[i].vy*b[i].m;p[2]+=b[i].vz*b[i].m;}b[0].vx=-p[0]/SM;b[0].vy=-p[1]/SM;b[0].vz=-p[2]/SM;N=40000;advance(b,5,.01,N);
f64 e=0;for(int i=0;i<5;i++){e+=.5*b[i].m*(b[i].vx*b[i].vx+b[i].vy*b[i].vy+b[i].vz*b[i].vz);for(int j=i+1;j<5;j++){f64 x=b[i].x-b[j].x,y=b[i].y-b[j].y,z=b[i].z-b[j].z;e-=b[i].m*b[j].m/sqrt(x*x+y*y+z*z);}}RF(e);}
static inline f64 A(i64 i,i64 j){return 1.0/((i+j)*(i+j+1)/2+i+1);}
__attribute__((noinline)) static void tm(i64 n,f64*u,f64*v,int t){for(i64 i=0;i<n;i++){f64 s=0;for(i64 j=0;j<n;j++)s+=(t?A(j,i):A(i,j))*u[j];v[i]=s;}}
static void b_spectral(void){N=200;i64 n=N;f64 u[200],v[200],t[200];for(i64 i=0;i<n;i++)u[i]=1;for(int k=0;k<10;k++){tm(n,u,t,0);tm(n,t,v,1);tm(n,v,t,0);tm(n,t,u,1);}{f64 a=0,b=0;for(i64 i=0;i<n;i++){a+=u[i]*v[i];b+=v[i]*v[i];}RF(sqrt(a/b));}}
static void b_matmul(void){N=200;i64 n=N;f64*a=malloc(n*n*8),*b=malloc(n*n*8),c[200],tr=0;for(i64 i=0;i<n;i++)for(i64 j=0;j<n;j++){a[i*n+j]=(f64)((i-j)*(i+j))/n;b[i*n+j]=(f64)(i+2*j)/n;}for(i64 j=0;j<n;j++){for(i64 k=0;k<n;k++)c[k]=b[k*n+j];for(i64 i=0;i<n;i++){f64 s=0;for(i64 k=0;k<n;k++)s+=a[i*n+k]*c[k];tr+=s;}}RF(tr);free(a);free(b);}
typedef struct T{struct T*l,*r;}T; static T*mk(i64 d){T*t=malloc(sizeof*t);if(!d)t->l=t->r=0;else{t->l=mk(d-1);t->r=mk(d-1);}return t;} static i64 ck(T*t){return t->l?1+ck(t->l)+ck(t->r):1;} static void fr(T*t){if(t->l){fr(t->l);fr(t->r);}free(t);}
static void b_binarytrees(void){N=13;i64 m=N,r=0;T*l=mk(m);for(i64 d=4;d<=m;d+=4)for(i64 k=0;k<1<<(m-d+4);k++){T*t=mk(d);r+=ck(t);fr(t);}RI(r+ck(l));fr(l);}

static void hsort(i64*a,i64 n){i64 st=n/2,end=n,x;for(;;){if(st>0){x=a[--st];}else{if(--end<=0)return;x=a[end];a[end]=a[0];}i64 r=st,c=2*r+1;while(c<end){if(c+1<end&&a[c+1]>a[c])c++;if(a[c]<=x)break;a[r]=a[c];r=c;c=2*r+1;}a[r]=x;}}
static void b_heapsort(void){N=100000;i64 n=N,*a=NEW(i64,n),x=42;for(i64 i=0;i<n;i++)a[i]=x=LCG(x);hsort(a,n);RI(a[0]);RI(a[n/2]);RI(a[n-1]);free(a);}
/* growable open-addressing int map */
typedef struct{i64 n,cap;i64*k,*v;char*u;}Map;
static inline u64 hs(u64 k){k*=0x9E3779B97F4A7C15ull;return k^(k>>32);}
static void mgrow(Map*m);
static inline i64*mget(Map*m,i64 k){if(!m->cap)return 0;for(u64 i=hs(k)&(m->cap-1);;i=(i+1)&(m->cap-1)){if(!m->u[i])return 0;if(m->k[i]==k)return m->v+i;}}
static void mput(Map*m,i64 k,i64 v){if(m->n*2>=m->cap)mgrow(m);for(u64 i=hs(k)&(m->cap-1);;i=(i+1)&(m->cap-1)){if(!m->u[i]){m->u[i]=1;m->k[i]=k;m->v[i]=v;m->n++;return;}if(m->k[i]==k){m->v[i]=v;return;}}}
static void mgrow(Map*m){Map o=*m;m->cap=o.cap?o.cap*2:16;m->n=0;m->k=NEW(i64,m->cap);m->v=NEW(i64,m->cap);m->u=NEW(char,m->cap);for(i64 i=0;i<o.cap;i++)if(o.u[i])mput(m,o.k[i],o.v[i]);free(o.k);free(o.v);free(o.u);}
static void mfree(Map*m){free(m->k);free(m->v);free(m->u);}
static void b_kmer(void){N=1000000;i64 n=N,x=42,key=0,mask=65535,best=0;Map m={0};for(i64 i=0;i<n;i++){x=(x*3877+29573)%139968;key=((key<<2)|(x*4/139968))&mask;i64*p=mget(&m,key);if(p)++*p;else mput(&m,key,1);}for(i64 i=0;i<m.cap;i++)if(m.u[i]&&m.v[i]>best)best=m.v[i];RI(m.n);RI(best);mfree(&m);}
static void b_dictsum(void){N=400000;i64 n=N,x=1,pairs=0,s=0;Map m={0};for(i64 i=0;i<n;i++){x=LCG(x);i64 k=x>>13;i64*p=mget(&m,262143-k);if(p)pairs+=*p;p=mget(&m,k);if(p)++*p;else mput(&m,k,1);}for(i64 i=0;i<m.cap;i++)if(m.u[i])s+=m.k[i]*m.v[i];RI(s+pairs);mfree(&m);}
typedef struct{f64 x,y,z;}P3;
static P3*pmax(P3*a,P3*b){a->x=a->x>b->x?a->x:b->x;a->y=a->y>b->y?a->y:b->y;a->z=a->z>b->z?a->z:b->z;return a;}
static void b_float(void){N=200000;i64 n=N;P3**p=NEW(P3*,n);for(i64 i=0;i<n;i++){p[i]=malloc(sizeof(P3));f64 x=sin(i);p[i]->x=x;p[i]->y=cos(i)*3;p[i]->z=x*x/2;}for(i64 i=0;i<n;i++){P3*q=p[i];f64 r=sqrt(q->x*q->x+q->y*q->y+q->z*q->z);q->x/=r;q->y/=r;q->z/=r;}P3*m=p[0];for(i64 i=1;i<n;i++)m=pmax(m,p[i]);RF(m->x);RF(m->y);RF(m->z);for(i64 i=0;i<n;i++)free(p[i]);free(p);}
#define MIN(a,b) ((a)<(b)?(a):(b))
#define MAX(a,b) ((a)>(b)?(a):(b))
static void b_levenshtein(void){static char A[1000],Bb[900];for(i64 i=0;i<1000;i++)A[i]=97+i*i%23;for(i64 i=0;i<900;i++)Bb[i]=97+i*i*i%19;N=900;i64 m=N,*p=NEW(i64,m+1),*c=NEW(i64,m+1);for(i64 j=0;j<=m;j++)p[j]=j;for(i64 i=0;i<1000;i++){c[0]=i+1;char ca=A[i];for(i64 j=0;j<m;j++){i64 t=p[j]+(Bb[j]!=ca);t=MIN(t,p[j+1]+1);t=MIN(t,c[j]+1);c[j+1]=t;}i64*z=p;p=c;c=z;}RI(p[m]);free(p);free(c);}
static i64**mat(i64 n,i64 m){i64**a=NEW(i64*,n);for(i64 i=0;i<n;i++)a[i]=NEW(i64,m);return a;}
static f64**fmat(i64 n,i64 m){f64**a=NEW(f64*,n);for(i64 i=0;i<n;i++)a[i]=NEW(f64,m);return a;}
static void unmat(void*p,i64 n){void**a=p;for(i64 i=0;i<n;i++)free(a[i]);free(a);}
static void b_floyd(void){N=110;i64 n=N,**d=mat(n,n),x=7,s=0;for(i64 i=0;i<n;i++)for(i64 j=0;j<n;j++){x=LCG(x);d[i][j]=i==j?0:x%1000+1;}for(i64 k=0;k<n;k++){i64*dk=d[k];for(i64 i=0;i<n;i++){i64*di=d[i],dik=di[k];for(i64 j=0;j<n;j++){i64 t=dik+dk[j];if(t<di[j])di[j]=t;}}}for(i64 i=0;i<n;i++)for(i64 j=0;j<n;j++)s+=d[i][j];RI(s);unmat(d,n);}
static void b_lu(void){N=130;i64 n=N;f64**a=fmat(n,n),det=1;for(i64 i=0;i<n;i++)for(i64 j=0;j<n;j++)a[i][j]=((i*37+j*91)%101)/10.0+(i==j?n:0);for(i64 k=0;k<n;k++){i64 p=k;for(i64 i=k+1;i<n;i++)if(fabs(a[i][k])>fabs(a[p][k]))p=i;if(p!=k){f64*t=a[p];a[p]=a[k];a[k]=t;det=-det;}f64*ak=a[k];det*=ak[k]/n;for(i64 i=k+1;i<n;i++){f64*ai=a[i],f=ai[k]/ak[k];ai[k]=f;for(i64 j=k+1;j<n;j++)ai[j]-=f*ak[j];}}RF(det);unmat(a,n);}
static void cfft(f64*re,f64*im,i64 n,int inv){i64 j=0;for(i64 i=1;i<n;i++){i64 bit=n>>1;while(j&bit){j^=bit;bit>>=1;}j|=bit;if(i<j){f64 t=re[i];re[i]=re[j];re[j]=t;t=im[i];im[i]=im[j];im[j]=t;}}for(i64 sz=2;sz<=n;sz*=2){f64 an=2*M_PI/sz*(inv?1:-1),wr=cos(an),wi=sin(an);i64 h=sz/2;for(i64 st=0;st<n;st+=sz){f64 cr=1,ci=0;for(i64 k=st;k<st+h;k++){f64 ur=re[k],ui=im[k],vr=re[k+h]*cr-im[k+h]*ci,vi=re[k+h]*ci+im[k+h]*cr;re[k]=ur+vr;im[k]=ui+vi;re[k+h]=ur-vr;im[k+h]=ui-vi;f64 t=cr*wr-ci*wi;ci=cr*wi+ci*wr;cr=t;}}}}
static void b_fft(void){N=16384;i64 n=N;f64*re=NEW(f64,n),*im=NEW(f64,n),s=0;for(i64 i=0;i<n;i++)re[i]=i*i%17;cfft(re,im,n,0);cfft(re,im,n,1);for(i64 i=0;i<n;i++)s+=fabs(re[i]/n)*(i%3);RF(s);free(re);free(im);}
static void b_sor(void){N=100;i64 n=N;f64**g=fmat(n,n),om=1.25,w=om*.25;for(i64 i=0;i<n;i++)for(i64 j=0;j<n;j++)g[i][j]=(i*j%7)*.5;for(i64 t=0;t<60;t++)for(i64 i=1;i<n-1;i++){f64*gi=g[i],*u=g[i-1],*d=g[i+1];for(i64 j=1;j<n-1;j++)gi[j]=w*(u[j]+d[j]+gi[j-1]+gi[j+1])+(1-om)*gi[j];}RF(g[n/2][n/2]);unmat(g,n);}
static void b_sparse(void){N=2000;i64 n=N,nz=8;f64*val=NEW(f64,n*nz),*x=NEW(f64,n),*y=NEW(f64,n),s=0;i64*col=NEW(i64,n*nz),*row=NEW(i64,n+1),c=0;for(i64 i=0;i<n;i++){for(i64 k=0;k<nz;k++){col[c]=(i*7+k*k*31)%n;val[c++]=(i+k)%9*.25;}row[i+1]=c;x[i]=1.0/(i+1);}for(int t=0;t<40;t++){for(i64 r=0;r<n;r++){f64 q=0;for(i64 i=row[r];i<row[r+1];i++)q+=x[col[i]]*val[i];y[r]=q;}f64*z=x;x=y;y=z;for(i64 r=0;r<n;r++)x[r]*=.1;}for(i64 i=0;i<n;i++)s+=x[i];RF(s);free(val);free(x);free(y);free(col);free(row);}
static void b_life(void){N=128;i64 n=N,**g=mat(n,n),**h=mat(n,n),s=0;for(i64 i=0;i<n;i++)for(i64 j=0;j<n;j++)g[i][j]=(i*i+3*j)%7<3;for(int t=0;t<30;t++){for(i64 i=0;i<n;i++){i64*u=g[i?i-1:n-1],*m=g[i],*d=g[(i+1)%n],*o=h[i];for(i64 j=0;j<n;j++){i64 l=j?j-1:n-1,r=j+1<n?j+1:0,c=u[l]+u[j]+u[r]+m[l]+m[r]+d[l]+d[j]+d[r];o[j]=c==3||(c==2&&m[j]);}}i64**z=g;g=h;h=z;}for(i64 i=0;i<n;i++)for(i64 j=0;j<n;j++)s+=g[i][j];RI(s);unmat(g,n);unmat(h,n);}
static void b_knapsack(void){N=10000;i64 cap=N,*b=NEW(i64,cap+1);for(i64 i=0;i<150;i++){i64 w=i*37%91+5,v=i*53%97+1;for(i64 c=cap;c>=w;c--){i64 t=b[c-w]+v;if(t>b[c])b[c]=t;}}RI(b[cap]);free(b);}
static void b_lcs(void){N=1100;i64 n=N,m=1000,*a=NEW(i64,n),*b=NEW(i64,m),**d=mat(n+1,m+1);for(i64 i=0;i<n;i++)a[i]=i*i%23;for(i64 i=0;i<m;i++)b[i]=i*i*i%19;for(i64 i=0;i<n;i++)for(i64 j=0;j<m;j++)d[i+1][j+1]=a[i]==b[j]?d[i][j]+1:MAX(d[i][j+1],d[i+1][j]);RI(d[n][m]);unmat(d,n+1);free(a);free(b);}
static void qs(i64*a,i64 lo,i64 hi){while(lo<hi){i64 p=a[(lo+hi)/2],i=lo,j=hi;while(i<=j){while(a[i]<p)i++;while(a[j]>p)j--;if(i<=j){i64 t=a[i];a[i]=a[j];a[j]=t;i++;j--;}}if(j-lo<hi-i){qs(a,lo,j);lo=i;}else{qs(a,i,hi);hi=j;}}}
static void b_quicksort(void){N=150000;i64 n=N,*a=NEW(i64,n),x=42;for(i64 i=0;i<n;i++)a[i]=x=LCG(x);qs(a,0,n-1);RI(a[0]);RI(a[n/2]);RI(a[n-1]);free(a);}
static void ms(f64*a,f64*t,i64 lo,i64 hi){if(hi-lo<2)return;i64 m=(lo+hi)/2;ms(a,t,lo,m);ms(a,t,m,hi);i64 i=lo,j=m;for(i64 k=lo;k<hi;k++){if(i<m&&(j>=hi||a[i]<=a[j]))t[k]=a[i++];else t[k]=a[j++];}for(i64 k=lo;k<hi;k++)a[k]=t[k];}
static void b_mergesort(void){N=100000;i64 n=N,x=42;f64*a=NEW(f64,n),*t=NEW(f64,n);for(i64 i=0;i<n;i++){x=LCG(x);a[i]=x/1024.0;}ms(a,t,0,n);RF(a[0]);RF(a[n/2]);RF(a[n-1]);free(a);free(t);}
static void b_bfs(void){N=450;i64 n=N,T=n*n,*d=NEW(i64,T),*q=NEW(i64,T),h=0,e=1,far=0;char*w=NEW(char,T);for(i64 i=0;i<T;i++){w[i]=i*7919%101<25;d[i]=-1;}w[0]=0;d[0]=0;q[0]=0;while(h<e){i64 u=q[h++],dd=d[u]+1,r=u/n,c=u%n;for(i64 k=0;k<4;k++){i64 rr=r+(k==0)-(k==1),cc=c+(k==2)-(k==3);if(rr>=0&&rr<n&&cc>=0&&cc<n){i64 v=rr*n+cc;if(!w[v]&&d[v]<0){d[v]=dd;far=MAX(far,dd);q[e++]=v;}}}}RI(far*1000000+e);free(d);free(q);free(w);}
typedef struct{i64 n,cap,*k,*v;}Hp;
static void hpush(Hp*h,i64 k,i64 v){if(h->n==h->cap){h->cap=h->cap?h->cap*2:16;h->k=realloc(h->k,h->cap*8);h->v=realloc(h->v,h->cap*8);}i64 i=h->n++;while(i>0){i64 p=(i-1)>>1;if(h->k[p]<=k)break;h->k[i]=h->k[p];h->v[i]=h->v[p];i=p;}h->k[i]=k;h->v[i]=v;}
static i64 hpop(Hp*h){i64 top=h->k[0]*1048576+h->v[0],n=--h->n,k=h->k[n],v=h->v[n];if(n){i64 i=0;for(;;){i64 c=2*i+1;if(c>=n)break;if(c+1<n&&h->k[c+1]<h->k[c])c++;if(h->k[c]>=k)break;h->k[i]=h->k[c];h->v[i]=h->v[c];i=c;}h->k[i]=k;h->v[i]=v;}return top;}
static void b_dijkstra(void){N=40000;i64 n=N,*d=NEW(i64,n),s=0;Hp h={0};for(i64 i=0;i<n;i++)d[i]=1ll<<40;d[0]=0;hpush(&h,0,0);while(h.n){i64 t=hpop(&h),dd=t>>20,u=t&1048575;if(dd>d[u])continue;for(i64 e=0;e<6;e++){i64 v=(u*31+e*e*1009+1)%n,nd=dd+(u*17+e*71)%97+1;if(nd<d[v]){d[v]=nd;hpush(&h,nd,v);}}}for(i64 i=0;i<n;i++)if(d[i]<1ll<<40)s+=d[i];RI(s);free(d);free(h.k);free(h.v);}
static i64 uf(i64*p,i64 x){while(p[x]!=x){p[x]=p[p[x]];x=p[x];}return x;}
static void b_unionfind(void){N=100000;i64 n=N,*p=NEW(i64,n),*z=NEW(i64,n),c=n,x=1;for(i64 i=0;i<n;i++){p[i]=i;z[i]=1;}for(i64 i=0;i<120000;i++){x=LCG(x);i64 a=uf(p,x%n);x=LCG(x);i64 b=uf(p,x%n);if(a!=b){if(z[a]<z[b]){i64 t=a;a=b;b=t;}p[b]=a;z[a]+=z[b];c--;}}RI(c);free(p);free(z);}
static void b_kmp(void){N=1000000;i64 n=N,m=11,f[11]={0},k=0,hits=0;static unsigned char*t;if(!t){t=malloc(n);for(i64 i=0;i<n;i++)t[i]=97+i*i%11%3;}unsigned char*p=t+5;for(i64 i=1;i<m;i++){while(k>0&&p[i]!=p[k])k=f[k-1];if(p[i]==p[k])k++;f[i]=k;}k=0;for(i64 i=0;i<n;i++){i64 c=t[i];while(k>0&&c!=p[k])k=f[k-1];if(c==p[k])k++;if(k==m){hits++;k=f[k-1];}}RI(hits);}
static void b_crc32(void){N=1000000;i64 n=N,T[256];static unsigned char*t;if(!t){t=malloc(n);for(i64 i=0;i<n;i++)t[i]=i*i%251;}for(i64 i=0;i<256;i++){i64 c=i;for(int k=0;k<8;k++)c=c&1?(c>>1)^0xEDB88320:c>>1;T[i]=c;}i64 c=0xFFFFFFFF;for(i64 i=0;i<n;i++)c=T[(c^t[i])&255]^(c>>8);RI(c^0xFFFFFFFF);}
static i64 sud(i64*x,i64*R,i64*C,i64*X){i64 best=10,at=-1,mask=0;for(i64 i=0;i<81;i++)if(!x[i]){i64 r=i/9,c=i%9,fr=1022&~(R[r]|C[c]|X[r/3*3+c/3]),n=0,f=fr;while(f){f&=f-1;n++;}if(n<best){best=n;at=i;mask=fr;}}if(at<0)return 1;i64 r=at/9,c=at%9,b=r/3*3+c/3,tot=0;for(i64 v=1;v<10;v++){i64 bit=1ll<<v;if(mask&bit){x[at]=v;R[r]|=bit;C[c]|=bit;X[b]|=bit;tot+=sud(x,R,C,X);R[r]^=bit;C[c]^=bit;X[b]^=bit;x[at]=0;}}return tot;}
static void b_sudoku(void){const char*p="530070000600195000098000060000000003400800001700020006060000200000019005000000000";i64 x[81]={0},R[9]={0},C[9]={0},X[9]={0};for(i64 i=0;i<81;i++){i64 v=p[i]-48;if(v){x[i]=v;R[i/9]|=1<<v;C[i%9]|=1<<v;X[i/27*3+i%9/3]|=1<<v;}}RI(sud(x,R,C,X));}
static i64 gcd(i64 a,i64 b){while(b){i64 t=a%b;a=b;b=t;}return a;}
static void b_gcd(void){N=600;i64 n=N,s=0;for(i64 i=1;i<n;i++)for(i64 j=i;j<n;j++)s+=gcd(i,j);RI(s);}
static void b_lis(void){N=150000;i64 n=N,*t=NEW(i64,n),m=0,x=5;for(i64 i=0;i<n;i++){x=LCG(x);i64 lo=0,hi=m;while(lo<hi){i64 k=(lo+hi)/2;if(t[k]<x)lo=k+1;else hi=k;}if(lo==m)m++;t[lo]=x;}RI(m);free(t);}
static void b_conv(void){N=20000;i64 n=N,m=64;f64*x=NEW(f64,n),h[64],*y=NEW(f64,n-m+1),t=0;for(i64 i=0;i<n;i++)x[i]=i*7%13*.5;for(i64 k=0;k<m;k++)h[k]=1.0/(k+1);for(i64 i=0;i<n-m+1;i++){f64 s=0;for(i64 k=0;k<m;k++)s+=x[i+k]*h[k];y[i]=s;}for(i64 i=0;i<n-m+1;i++)t+=y[i];RF(t);free(x);free(y);}
static void b_triad(void){N=4000;i64 n=N;f64*a=NEW(f64,n),*b=NEW(f64,n),*c=NEW(f64,n);for(i64 i=0;i<n;i++){b[i]=i*.5;c[i]=i*.25;}for(int r=0;r<200;r++){for(i64 i=0;i<n;i++)a[i]=b[i]+3*c[i];for(i64 i=0;i<n;i++)b[i]=a[i]*.5+c[i];}RF(a[n-1]+b[n/2]);free(a);free(b);free(c);}
static void b_intdot(void){N=4000;i64 n=N,*a=NEW(i64,n),*b=NEW(i64,n),s=0;for(i64 i=0;i<n;i++){a[i]=i%1000;b[i]=i*7%1000;}for(int r=0;r<200;r++){for(i64 i=0;i<n;i++)s+=a[i]*b[i];for(i64 i=0;i<n;i++)a[i]^=b[i]>>3;}RI(s);free(a);free(b);}
static void b_montecarlo(void){N=600000;i64 n=N,x=12345,h=0;for(i64 i=0;i<n;i++){x=LCG(x);f64 a=x/2147483648.0;x=LCG(x);f64 b=x/2147483648.0;if(a*a+b*b<=1)h++;}RF(4.0*h/n);}
static void b_matchain(void){N=130;i64 n=N,*p=NEW(i64,n+1),**m=mat(n,n);for(i64 i=0;i<=n;i++)p[i]=i*37%41+5;for(i64 sp=1;sp<n;sp++)for(i64 i=0;i<n-sp;i++){i64 j=i+sp,best=1ll<<60;for(i64 k=i;k<j;k++){i64 c=m[i][k]+m[k+1][j]+p[i]*p[k+1]*p[j+1];if(c<best)best=c;}m[i][j]=best;}RI(m[0][n-1]);unmat(m,n);free(p);}
/* string-keyed map: FNV-1a over the bytes, strcmp on hit */
static void b_wordcount(void){enum{W=100000};static char(*w)[8];if(!w){w=malloc(W*8);for(i64 i=0;i<W;i++)sprintf(w[i],"w%lld",(long long)(i*i%5003));}N=5;i64 best=0;for(i64 r=0;r<N;r++){i64 cap=16,n=0,*v=NEW(i64,cap);char**k=NEW(char*,cap);for(i64 i=0;i<W;i++){if(n*2>=cap){i64 oc=cap,*ov=v;char**ok=k;cap*=2;v=NEW(i64,cap);k=NEW(char*,cap);for(i64 q=0;q<oc;q++)if(ok[q]){u64 h=0xcbf29ce484222325ull;for(char*s=ok[q];*s;s++)h=(h^*s)*0x100000001b3ull;u64 j=h&(cap-1);while(k[j])j=(j+1)&(cap-1);k[j]=ok[q];v[j]=ov[q];}free(ov);free(ok);}u64 h=0xcbf29ce484222325ull;for(char*s=w[i];*s;s++)h=(h^*s)*0x100000001b3ull;u64 j=h&(cap-1);while(k[j]&&strcmp(k[j],w[i]))j=(j+1)&(cap-1);if(!k[j]){k[j]=w[i];n++;}v[j]++;}for(i64 q=0;q<cap;q++)if(k[q])best=MAX(best,v[q]*1000+n);free(v);free(k);}RI(best);}
typedef struct Q{i64 key;struct Q*l,*r;}Q; static Q*qn(i64 k){Q*q=malloc(sizeof*q);q->key=k;q->l=q->r=0;return q;}
static int ins(Q*t,i64 k){for(;;){if(k==t->key)return 0;if(k<t->key){if(!t->l){t->l=qn(k);return 1;}t=t->l;}else{if(!t->r){t->r=qn(k);return 1;}t=t->r;}}}
static i64 ht(Q*t){if(!t)return 0;i64 a=ht(t->l),b=ht(t->r);return 1+MAX(a,b);} static void qf(Q*t){if(t){qf(t->l);qf(t->r);free(t);}}
static void b_bst(void){N=30000;Q*r=qn(1<<30);i64 x=9,a=0;for(i64 i=0;i<N;i++){x=LCG(x);a+=ins(r,x);}RI(a);RI(ht(r));qf(r);}
typedef struct L{i64 v;struct L*n;}L;
static L*lrev(L*c){L*p=0;while(c){L*x=c->n;c->n=p;p=c;c=x;}return p;} static i64 lsum(L*c){i64 s=0,i=0;while(c){s+=c->v*(i&3);i++;c=c->n;}return s;}
static void b_linkedlist(void){N=2000;i64 n=N,s=0;for(int r=0;r<60;r++){L*h=0;for(i64 i=0;i<n;i++){L*c=malloc(sizeof*c);c->v=i*7%101;c->n=h;h=c;}for(int k=0;k<4;k++){h=lrev(h);s+=lsum(h);}while(h){L*x=h->n;free(h);h=x;}}RI(s);}
typedef struct{f64 x,y,z,r,sh;}Sp;
static f64 hit(Sp*s,f64 ox,f64 oy,f64 oz,f64 dx,f64 dy,f64 dz){f64 lx=s->x-ox,ly=s->y-oy,lz=s->z-oz,b=lx*dx+ly*dy+lz*dz,d=b*b-(lx*lx+ly*ly+lz*lz)+s->r*s->r;if(d<0)return -1;f64 t=b-sqrt(d);return t>.001?t:-1;}
static void b_raytrace(void){N=140;i64 n=N;Sp S[8];f64 img=0;for(int k=0;k<8;k++)S[k]=(Sp){k*.8-2.8,k*3%5*.5-1,5.0+k%3,.7,.1*(k+1)};for(i64 y=0;y<n;y++)for(i64 x=0;x<n;x++){f64 dx=2.0*x/n-1,dy=2.0*y/n-1,k=1/sqrt(dx*dx+dy*dy+1),dz=k,best=1e30;dx*=k;dy*=k;Sp*o=0;for(int i=0;i<8;i++){f64 t=hit(S+i,0,0,0,dx,dy,dz);if(0<t&&t<best){best=t;o=S+i;}}if(o){f64 nx=(dx*best-o->x)/o->r,ny=(dy*best-o->y)/o->r,nz=(dz*best-o->z)/o->r,v=nx*.5-ny*.6-nz*.62;img+=(v>0?v:0)*o->sh;}}RF(img);}
static int cmp(const void*a,const void*b){f64 x=*(f64*)a,y=*(f64*)b;return(x>y)-(x<y);}
#define B(n) {#n,b_##n}
int main(void){struct{const char*n;void(*f)(void);}b[]={B(fib),B(collatz),B(hash),B(nqueens),B(fannkuch),B(nsieve),B(heapsort),B(kmer),B(mandelbrot),B(nbody),B(spectral),B(matmul),B(binarytrees),B(float),B(levenshtein),B(floyd),B(lu),B(fft),B(sor),B(sparse),B(life),B(knapsack),B(lcs),B(quicksort),B(mergesort),B(bfs),B(dijkstra),B(unionfind),B(kmp),B(crc32),B(sudoku),B(gcd),B(lis),B(conv),B(triad),B(intdot),B(montecarlo),B(matchain),B(dictsum),B(wordcount),B(bst),B(linkedlist),B(raytrace)};
 for(unsigned i=0;i<sizeof b/sizeof*b;i++){double t[200],e=now()+.35;int k=0;for(;k<5||(k<200&&now()<e);k++){*OUT=0;double a=now();b[i].f();t[k]=now()-a;}qsort(t,k,8,cmp);printf("{\"name\":\"%s\",\"best\":%g,\"median\":%g,\"result\":\"%s\"}\n",b[i].n,t[0],t[k/2],OUT);}}
