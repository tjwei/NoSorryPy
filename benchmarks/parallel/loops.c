// The same loops in C, checked like Python where the languages differ in cost (none here): cc -O3 -march=native -fopenmp loops.c -lm; OMP_NUM_THREADS=1 for one thread
#include <math.h>
#include <omp.h>
#include <stdio.h>
#include <stdlib.h>
typedef long long i64;
static void matmul(double**a,double**b,double**c,i64 n){
    #pragma omp parallel for schedule(dynamic,4)
    for(i64 i=0;i<n;i++) for(i64 j=0;j<n;j++){ double s=0; for(i64 k=0;k<n;k++) s+=a[i][k]*b[k][j]; c[i][j]=s; } }
static i64 collatz(i64 n){ i64 t=0;
    #pragma omp parallel for schedule(dynamic,4096) reduction(+:t)
    for(i64 i=1;i<n;i++){ i64 x=i; while(x!=1){ x=x%2==0?x/2:3*x+1; t++; } } return t; }
static void mandel(i64*out,i64 w,i64 h){
    #pragma omp parallel for schedule(dynamic,4096)
    for(i64 p=0;p<w*h;p++){ double cr=p%w*3.0/w-2.0,ci=p/w*2.0/h-1.0,x=0,y=0; i64 k=0; while(k<200&&x*x+y*y<4.0){ double t=x*x-y*y+cr; y=2*x*y+ci; x=t; k++; } out[p]=k; } }
static void forces(double*x,double*y,double*fx,double*fy,i64 n){
    #pragma omp parallel for schedule(dynamic,64)
    for(i64 i=0;i<n;i++){ double a=0,b=0; for(i64 j=0;j<n;j++){ double dx=x[j]-x[i],dy=y[j]-y[i],d=dx*dx+dy*dy+0.01; d*=sqrt(d); a+=dx/d; b+=dy/d; } fx[i]=a; fy[i]=b; } }
#define BEST(name,call) do{ double t=9e9; for(int q=0;q<4;q++){ double s=omp_get_wtime(); call; s=omp_get_wtime()-s; if(s<t) t=s; } printf("%-7s %.4f\n",name,t); }while(0)
int main(void){ i64 n=500; double*m[3][500]; for(int k=0;k<3;k++) for(i64 i=0;i<n;i++){ m[k][i]=malloc(n*8); for(i64 j=0;j<n;j++) m[k][i][j]=drand48(); }
    i64*out=malloc(1600*1000*8); static double x[8000],y[8000],f[8000],g[8000]; for(int i=0;i<8000;i++){ x[i]=drand48(); y[i]=drand48(); } volatile i64 r;
    BEST("matmul",matmul(m[0],m[1],m[2],n)); BEST("collatz",r=collatz(2000000)); BEST("mandel",mandel(out,1600,1000)); BEST("forces",forces(x,y,f,g,8000)); return (int)(r*0)+(m[2][3][3]<0)+(out[5]<0)+(f[3]>1e30); }
