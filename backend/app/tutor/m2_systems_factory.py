"""Construct consistent givens from latent values; independently re-read before use."""
from fractions import Fraction as F
from math import lcm,ceil

def givens(code,x,y,r,s,truth=True):
 k=int(code[-3:]);x,y,r,s=map(F,(x,y,r,s))
 if k==1:v=[x+y,r,s,r*x+s*y]
 elif k==2:v=[100*r,100*s,100*(r*x+s*y)]
 elif k==3:v=[r,s,r*x+s*y+(0 if truth else 1),x,y]
 elif k==4:v=[x+y]
 elif k==5:v=[r,s*x+r*y,x,y]
 elif k==7:v=[x+y,100*r,100*s,100*(r*x+s*y)]
 elif k==8:v=[x+y,x-y,x,y+(0 if truth else 1)]
 elif k==9:v=[x+y,x-y]
 elif k==10:v=[r*x+y,x-y,x]
 elif k==11:v=[r,s,(r+1)*x+s]
 elif k==12:v=[r,s,r*x+s*y,x-y]
 elif k==13:v=[r+1,s,(r+1)*x+s*y,r,r*x+s*y]
 elif k==15:v=[r,r*(x+y),x-y]
 elif k==16:v=[r,s,x/r+y/s,x-y]
 elif k==17:v=[r/10,s/10,(r*x+s*y)/10,x-y]
 elif k==18:v=[1,2,r/10,x/2+r*y/10,x-y]
 elif k==19:v=[x,y,(x+y)*r]
 elif k==20:v=[x+y,x-y]
 elif k==21:v=[1/x+1/y,1/x-1/y]
 elif k==23:v=[r*x+y,x+s*y,x,y]
 elif k==24:v=[x+y,x-y,r*x+y]
 elif k==25:v=[r,(r+1)*x]
 elif k==26:v=[x+y,x-y,r*x+y,x+s*y]
 elif k==27:
  if y<=r or r*s==1:raise ValueError('Misread construction domain')
  v=[r*x+y,x+s*y,x+s,y-1,x+1,y-r]
 elif k in {28,29}:
  total=r*x+s*y;v=[r,s,total,2*r,2*s,2*total+(1 if k==28 else 0)]
 elif k==30:v=[x+y,x-y]
 elif k==31:v=[x+y,9*(x-y)]
 elif k==32:v=[100*r,100*s,x+y,100*(r*x+s*y)]
 elif k==33:v=[x+y,2*x+4*y]
 elif k==34:
  if s<=1:raise ValueError('Age ratio')
  older=s*(y+r)-r;v=[older+y,r,s]
 elif k==35:v=[r,s,r*x+s*y,x-y]
 elif k==36:v=[x+y,r,s,r*x-s*y]
 elif k==37:
  x=max(100,int(x)//100*100);y=max(100,int(y)//100*100)
  v=[x+y,5*r,5*s,(100+5*r)*x/100+(100-5*s)*y/100]
 elif k==38:v=[r,s,x+y,r*x+s*y]
 elif k==39:v=[y*r,x*r,x+y]
 elif k==40:v=[(x+y)*r,r,x-y]
 elif k==41:v=[(x-y)*r,r,x+y]
 elif k in {42,43}:
  if x<=y:raise ValueError('Positive speed difference')
  length=F(lcm(int(x+y),int(x-y)))*r
  v=[length,length/(x+y),length/(x-y)] if k==42 else [length/(x+y),length/(x-y),length]
 elif k==44:
  t=r+ceil(x/y);v=[y*t-x,t,y*(t+s)-x,t+s]
 elif k==45:
  x=max(10,int(x)//10*10);y=max(10,int(y)//10*10)
  v=[5*r,5*s,x+y,(5*r*x+5*s*y)/100]
 elif k==46:v=[100*r,100*s,(r*x+s*y)/(r+s),x-y]
 elif k==47:v=[2*(x+y),x-y]
 elif k==48:
  x=max(100,int(x)//100*100);y=max(100,int(y)//100*100)
  v=[x+y,5*r,5*s,(100+5*r)*x/100+(100+5*s)*y/100]
 elif k==49:
  if min(r,s)<=1 or r==s:raise ValueError('Distinct work schedules')
  v=[x/r,y*(r-1)/r,x/s,y*(s-1)/s]
 elif k==50:v=[r,s,(r+s)*x]
 elif k==51:v=[10*r,10*s,(10*r*x+10*s*y)/(x+y),x+y]
 elif k==53:v=[r,s,r*x+s*y,r+1,(r+1)*x-s*y]
 else:raise ValueError('Unknown template')
 out={key:str(value) for key,value in zip('ABCDEF',v)}
 def decimal(key):
  n=F(out[key])*10
  if n.denominator!=1:raise ValueError('Decimal precision exceeded')
  out[key]=('-' if n<0 else '')+str(abs(int(n))//10)+'.'+str(abs(int(n))%10)
 if k==17:
  for key in 'ABC':decimal(key)
 if k==18:
  for key in 'CD':decimal(key)
 if k==16:
  n=F(out['C']);out['C']=f'{n.numerator}/{n.denominator}'
 if k==21:
  for key in 'AB':
   n=F(out[key]);out[key]=f'{n.numerator}/{n.denominator}'
 if k==49:
  n=F(out['D']);out['D']=f'{n.numerator}/{n.denominator}'
 return out
