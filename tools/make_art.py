"""The drawings of both apps: the logos and icons, and the palms, the washing and ViceTools' room of "What's new". python tools/make_art.py
Writes junkyard/web/{logo,icon}.svg, junkyard/web/news/*.svg, vicetools/web/{logo,icon}.svg, and with Chrome and playwright the icons in tools/windows
and tools/icons. Everything is drawn here, number by number; nothing is taken from a game. GPL-3.0-or-later."""
import io,math,os,random,re,sys
def stops(cs): return ''.join(f'<stop offset="{o}" stop-color="{c}"/>' for o,c in cs)
def lin(i,cs,p=(0,0,0,512)): return f'<linearGradient id="{i}" gradientUnits="userSpaceOnUse" x1="{p[0]}" y1="{p[1]}" x2="{p[2]}" y2="{p[3]}">{stops(cs)}</linearGradient>'
BL=lambda i,s:f'<filter id="{i}" filterUnits="userSpaceOnUse" x="-90" y="-90" width="692" height="692" color-interpolation-filters="sRGB"><feGaussianBlur stdDeviation="{s}"/></filter>'
def tube(d,glow,mid,core='#fff6fb',w=22,back='#1b0733',bw=58,cap='round'):
    s=f'fill="none" stroke-linecap="{cap}" stroke-linejoin="round"'
    return (f'<path d="{d}" {s} stroke="{glow}" stroke-width="{w*2.6:.0f}" opacity=".85" filter="url(#g2)"/>'
            f'<path d="{d}" {s} stroke="{back}" stroke-width="{bw}"/>'
            f'<path d="{d}" {s} stroke="{glow}" stroke-width="{w*1.5:.0f}" opacity=".95" filter="url(#g1)"/>'
            f'<path d="{d}" {s} stroke="{mid}" stroke-width="{w}"/>'
            f'<path d="{d}" {s} stroke="{core}" stroke-width="{w*.42:.1f}"/>')
def sun(cx,cy,r,i='s',cuts=6):
    ys=[]; y=cy+r*.02
    out=''
    for k in range(cuts):
        h=r*(.035+.022*k); out+=f'<rect x="{cx-r-4}" y="{y:.1f}" width="{2*r+8}" height="{h:.1f}" fill="#000"/>'; y+=r*(.19-.006*k)
    return f'<mask id="m{i}"><circle cx="{cx}" cy="{cy}" r="{r}" fill="#fff"/>{out}</mask>', f'<circle cx="{cx}" cy="{cy}" r="{r*1.25:.0f}" fill="url(#{i})" opacity=".5" filter="url(#g3)"/><circle cx="{cx}" cy="{cy}" r="{r}" fill="url(#{i})" mask="url(#m{i})"/>'
def tyre(x,y,r,f='#150727',rim='#ff5fae'): return f'<circle cx="{x}" cy="{y}" r="{r}" fill="{f}"/><circle cx="{x}" cy="{y}" r="{r-1.5}" fill="none" stroke="{rim}" stroke-width="2.500" opacity=".8"/><circle cx="{x}" cy="{y}" r="{r*.42:.1f}" fill="#3c1050"/>'
def frame(defs,body,rim):
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512"><defs><clipPath id="t"><rect width="512" height="512" rx="138"/></clipPath>'+BL('g1',5)+BL('g2',20)+BL('g3',34)+defs+lin('r',rim,(0,0,512,512))+
            f'</defs><g clip-path="url(#t)">{body}</g><rect x="5" y="5" width="502" height="502" rx="133" fill="none" stroke="url(#r)" stroke-width="10"/></svg>\n')

def palm(x,y,s,lean=1,f='#0d0830'):
    lv=''
    import math
    for a,l,dr in ((-168,104,46),(-142,112,20),(-112,96,4),(-74,96,4),(-42,112,20),(-12,104,46),(-190,74,66),(10,74,66)):
        r=math.radians(a); ex,ey=l*math.cos(r),l*math.sin(r)+dr; mx,my=l*.55*math.cos(r),l*.78*math.sin(r)-16
        lv+=f'<path d="M0 0Q{mx:.0f} {my-9:.0f} {ex:.0f} {ey:.0f}Q{mx*1.05:.0f} {my+17:.0f} 0 8Z"/>'
    return f'<g transform="translate({x} {y}) scale({s*lean} {s})" fill="{f}"><path d="M-5 2C16 70 22 160 6 330h22C40 160 30 70 7 0Z"/>{lv}</g>'
CYAN=('#08d2ff','#58ecff')
def night_v():
    d=lin('n',((0,'#0a0a36'),(.4,'#321179'),(.68,'#b31f9a'),(.77,'#ff5f86')))+lin('s',((0,'#ffe27a'),(.4,'#ff8f5c'),(1,'#ff2f9d')),(0,60,0,372))+lin('f',((0,'#4a127c'),(1,'#0b0830')),(0,384,0,512))
    m,s=sun(256,222,152); d+=m
    b='<rect width="512" height="512" fill="url(#n)"/>'+s+'<rect y="384" width="512" height="130" fill="url(#f)"/>'
    return d,b
def V(small=False,thread=False):
    d,b=night_v(); rim=((0,'#38e8ff'),(.5,'#6a3cff'),(1,'#ff4fd0'))
    if small:
        b+=tube('M118 104 246 396 394 104','#08c8ff','#7ff0ff',w=54,bw=106,back='#120a3c')
        return frame(d,b,rim)
    g=''.join(f'<path d="M{256+k*36} 384 {256+k*165} 512"/>' for k in range(-9,10))+''.join(f'<path d="M0 {y}H512"/>' for y in (385,396,412,436,468,508))
    b+=f'<g stroke="#ff4fd0" stroke-width="6" opacity=".5" filter="url(#g1)">{g}</g><g stroke="#ff7ade" stroke-width="2.600">{g}</g>'
    b+=palm(58,150,.92)+palm(462,196,.8,-1)
    b+=f'<path d="M120 112 246 396 352 176" fill="none" stroke="#08d2ff" stroke-width="40" opacity=".35" filter="url(#g2)" transform="translate(0 806) scale(1 -1)"/>'
    b+=tube('M118 118 244 392 350 172',*CYAN,w=30,bw=78,back='#120a3c')
    e='M362 146c-10-6-13-17-8-28l22-46c6-12 19-17 31-11s16 19 10 31l-22 46c-6 11-18 15-33 8Z'
    b+=f'<path d="{e}" fill="none" stroke="#ff1f9f" stroke-width="30" opacity=".85" filter="url(#g2)"/><path d="{e}" fill="#120a3c" stroke="#120a3c" stroke-width="42" stroke-linejoin="round"/><path d="{e}" fill="none" stroke="#ff1f9f" stroke-width="22" filter="url(#g1)"/><path d="{e}" fill="none" stroke="#ff78c6" stroke-width="13" stroke-linejoin="round"/><path d="{e}" fill="none" stroke="#fff" stroke-width="5" stroke-linejoin="round"/>'
    if thread: b+=tube('M386 98C440 110 470 170 424 226S372 330 446 356','#ff1f9f','#ff78c6',w=8,bw=22,back='#120a3c')
    return frame(d,b,rim)

INK='#1a0730'
def g(inner,x=0,y=0,s=1,r=0,cx=0,cy=0): return f'<g transform="translate({x:.1f} {y:.1f}) rotate({r} {cx} {cy}) scale({s})">{inner}</g>'
# ---- clothes: each on its own small grid, hung from the middle of its top edge (cx, 0)
def cloth(shape,fill,shade,rim,more='',w=9,ink=INK):
    return (f'<path d="{shape}" fill="{ink}" stroke="{ink}" stroke-width="{w*2}" stroke-linejoin="round"/><path d="{shape}" fill="{fill}"/>{more.replace("SHADE",shade).replace("RIM",rim)}'
            f'<path d="{shape}" fill="none" stroke="{rim}" stroke-width="{w*.42:.1f}" stroke-linejoin="round"/>')
F='fill="none" stroke="SHADE" stroke-width="7" stroke-linecap="round" stroke-linejoin="round"'
FL='fill="none" stroke="RIM" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"'
TEE='M62 10 18 34 0 82 38 97 47 78 42 182Q100 194 158 182L153 78 162 97 200 82 182 34 138 10Q100 40 62 10Z'
def tee(c='#19c9e8',d='#0b7fb4',r='#a8f6ff',mark=''): return cloth(TEE,c,d,r,f'<path d="M50 86Q70 120 52 168M150 88Q132 124 146 170M100 150Q112 160 104 178" {F}/><path d="M68 22Q100 50 132 22" {FL}/>'+mark)
def flower(x,y,s,a,b): return f'<g transform="translate({x} {y}) scale({s})">'+''.join(f'<ellipse cx="0" cy="-11" rx="7" ry="10" fill="{a}" transform="rotate({k*72})"/>' for k in range(5))+f'<circle r="5" fill="{b}"/></g>'
def aloha(c='#ff3d9a',d='#b5136f',r='#ffc0e0'):
    fl=''.join(flower(x,y,s,a,'#ffe27a') for x,y,s,a in ((64,64,1.1,'#ffe9f4'),(140,72,.95,'#ffb03a'),(74,132,1,'#ffb03a'),(134,138,1.15,'#ffe9f4'),(24,68,.75,'#ffe9f4'),(180,64,.7,'#ffb03a')))
    return cloth(TEE,c,d,r,fl+f'<path d="M100 38V188" {F}/><path d="M66 12 84 48 100 34 116 48 134 12" fill="{c}" stroke="RIM" stroke-width="5" stroke-linejoin="round"/>'+''.join(f'<circle cx="107" cy="{y}" r="3.500" fill="RIM"/>' for y in (66,98,130,162)))
def jeans(c='#4a63d8',d='#27318e',r='#b8c8ff'): return cloth('M26 6H134L152 238Q126 250 98 244L80 100 62 244Q34 250 8 238Z',c,d,r,f'<path d="M24 28H136M80 28V84Q76 92 66 90M36 34Q38 58 22 62M124 34Q122 58 138 62" {F}/><path d="M34 120Q46 140 34 170M126 124Q114 146 126 176" {F}/><path d="M12 226Q36 236 63 230M97 230Q126 236 149 226" {FL}/>')
def shorts(c='#ffb02e',d='#c9660f',r='#ffe9b0'): return cloth('M22 6H138L156 116Q122 130 92 122L80 78 68 122Q38 130 4 116Z',c,d,r,f'<path d="M20 26H140M80 28V72" {F}/><path d="M9 98Q38 110 68 103M92 103Q122 110 152 98" {FL}/><path d="M72 28 66 52M88 28 92 50" {FL}/>')
def dress(c='#a24bff',d='#5f1fb8',r='#e2c4ff'): return cloth('M52 4 64 4Q70 44 85 46 100 44 106 4L118 4Q118 62 122 90 126 108 162 214 85 240 8 214 44 108 48 90 52 62 52 4Z',c,d,r,f'<path d="M48 92Q85 104 122 92" {FL}/><path d="M66 112Q56 160 44 212M90 112Q92 160 88 222M110 112Q122 160 130 206" {F}/>')
def hoodie(c='#ff5a4d',d='#a81d3f',r='#ffc4b0'): return cloth('M62 26Q66 0 100 0T138 26L164 38Q184 60 192 172L160 178 148 98 151 194Q100 206 49 194L52 98 40 178 8 172Q16 60 36 38Z',c,d,r,f'<path d="M70 28Q100 62 130 28 122 12 100 12T70 28Z" fill="SHADE"/><path d="M72 136H128L140 170H60Z" {F}/><path d="M88 46V84M112 46V80" {FL}/>')
def tank(c='#f7ecff',d='#b59ad8',r='#ffffff'): return cloth('M58 4 72 4Q78 52 100 54 122 52 128 4L142 4Q140 58 160 78L155 156Q100 168 45 156L40 78Q60 58 58 4Z',c,d,r,f'<path d="M58 90Q72 118 60 148M140 92Q128 120 142 148" {F}/>')
def cap(c='#ff3d9a',d='#a3105f',r='#ffc0e0'): return cloth('M10 74Q12 16 72 12 130 12 138 66 178 66 198 86 160 98 120 88 68 76 10 84Z',c,d,r,f'<path d="M72 14Q58 40 60 76M72 14Q100 34 104 80" {F}/><circle cx="72" cy="11" r="7" fill="RIM"/>',w=8)
def shoe(c='#f7ecff',d='#19c9e8',r='#ffffff'): return cloth('M10 40Q12 22 38 20L64 6Q72 4 80 14 94 42 130 48 178 54 192 76V94Q100 104 12 96 4 70 10 40Z',c,d,r,f'<path d="M66 20 86 6M76 34 98 20M88 46 110 34" {F}/><path d="M12 78Q100 88 192 78V94Q100 104 12 96Z" fill="SHADE"/><path d="M30 34Q36 56 60 62 80 70 74 78" {F}/>',w=8)
def sock(c='#58ecff',d='#ff3d9a',r='#e4fdff'): return cloth('M18 4H64L62 82Q66 98 96 110 122 122 110 142 98 156 68 146L26 122Q12 112 15 92Z',c,d,r,'<path d="M17 24H63M16 42H63" stroke="SHADE" stroke-width="10"/>',w=8)
# ---- a palm with real fronds
def frond(x,y,a,l,droop,rng,wide=.25,n=15):
    t=math.radians(a); ex,ey=x+l*math.cos(t),y+l*math.sin(t)+droop; mx,my=x+l*.52*math.cos(t),y+l*.80*math.sin(t)-l*.13
    P=lambda u:((1-u)**2*x+2*u*(1-u)*mx+u*u*ex,(1-u)**2*y+2*u*(1-u)*my+u*u*ey)
    up,dn=[],[]
    for k in range(n+1):
        u=k/n; px,py=P(u); qx,qy=P(min(1,u+.02)) if u<1 else (px+(ex-mx)*.02,py+(ey-my)*.02)
        h=math.atan2(qy-py,qx-px); w=l*wide*(math.sin(math.pi*min(1,u*.86+.12))**.8)*rng.uniform(.86,1.08)
        for lst,sg in ((up,-1),(dn,1)):
            b=h+sg*(.95-.45*u); tx,ty=px+w*math.cos(b),py+w*math.sin(b)+w*.30
            lst.append((px,py)); lst.append((tx,ty))
    pts=[]
    for k in range(0,len(dn),2): pts+=[dn[k],dn[k+1]]
    pts.append((ex,ey))
    for k in range(len(up)-2,-1,-2): pts+=[up[k+1],up[k]]
    return 'M'+'L'.join(f'{a:.0f} {b:.0f}' for a,b in pts)+'Z', f'M{x:.0f} {y:.0f}Q{mx:.0f} {my:.0f} {ex:.0f} {ey:.0f}'
ANG=((-178,1,.62),(-158,1.08,.34),(-134,1.02,.10),(-108,.86,-.02),(-76,.84,-.02),(-48,1.0,.10),(-24,1.08,.34),(-2,1,.62),(-200,.8,.86),(20,.8,.86))
def palm2(x0,y0,x1,y1,bend=0,s=150,f='#0d0418',edge=None,tw=.17,seed=3,nuts=True,veins=True):
    """The trunk from its foot (x0,y0) to the crown (x1,y1); s: how long the fronds are."""
    rng=random.Random(seed); mx,my=(x0+x1)/2+bend,(y0+y1)/2; N=16
    B=lambda u:((1-u)**2*x0+2*u*(1-u)*mx+u*u*x1,(1-u)**2*y0+2*u*(1-u)*my+u*u*y1)
    L,R=[],[]
    for k in range(N+1):
        u=k/N; px,py=B(u); qx,qy=B(min(1,u+.01)); 
        if u==1: px0,py0=B(.99); dx,dy=px-px0,py-py0
        else: dx,dy=qx-px,qy-py
        m=math.hypot(dx,dy) or 1; w=s*tw*(1.18-.62*u)*(.5 if u>0 else .78); nx,ny=-dy/m,dx/m
        L+= [(px+nx*w*1.12,py+ny*w*1.12),(px+nx*w*.92-dx/m*-s*.03,py+ny*w*.92-dy/m*-s*.03)]; R+=[(px-nx*w*1.12,py-ny*w*1.12),(px-nx*w*.92+dx/m*s*.03,py-ny*w*.92+dy/m*s*.03)]
    tr='M'+'L'.join(f'{a:.0f} {b:.0f}' for a,b in L+R[::-1])+'Z'
    fr=[frond(x1,y1,a,l*s,d*s,rng) for a,l,d in ANG]
    d=''.join(p for p,_ in fr); v=''.join(q for _,q in fr)
    out=''
    if edge: out+=f'<g fill="none" stroke="{edge}" stroke-width="{s*.05:.1f}" stroke-linejoin="round" opacity=".9"><path d="{tr}"/>'+''.join(f'<path d="{p}"/>' for p,_ in fr)+'</g>'
    out+=f'<path d="{tr}" fill="{f}"/>'+''.join(f'<path d="{p}" fill="{f}"/>' for p,_ in fr)
    if nuts: out+=''.join(f'<circle cx="{x1+a*s:.0f}" cy="{y1+b*s:.0f}" r="{s*.075:.0f}" fill="{f}"/>' for a,b in ((-.09,.10),(.08,.11),(0,.16)))
    if edge and veins: out+=f'<path d="{v}" fill="none" stroke="{edge}" stroke-width="{s*.016:.1f}" opacity=".7"/>'
    return out
# ---- the logo
RJ=((0,'#ff4fa8'),(.5,'#7a2bd0'),(1,'#ff9a3c'))
def wreck(x,y,s,r,body,shade,rim,flip=False):
    """An old car without wheels, its bonnet up and its lamp out."""
    sc=f'scale({-s if flip else s} {s})'
    return (f'<g transform="translate({x} {y}) rotate({r}) {sc}"><path d="M0 74Q0 50 24 46L66 38 88 10Q96 0 112 0H170Q186 0 196 12L220 40 262 48Q280 52 280 70V92H0Z" fill="{INK}" stroke="{INK}" stroke-width="16" stroke-linejoin="round"/>'
            f'<path d="M0 74Q0 50 24 46L66 38 88 10Q96 0 112 0H170Q186 0 196 12L220 40 262 48Q280 52 280 70V92H0Z" fill="{body}"/><path d="M82 40 98 16Q102 11 110 11H134V40ZM146 11H168Q178 11 184 19L200 40H146Z" fill="#2a0c46"/><path d="M104 34 126 14M160 36 178 18" stroke="{rim}" stroke-width="4" opacity=".7" stroke-linecap="round"/>'
            f'<path d="M0 68H280V92H0Z" fill="{shade}"/><path d="M30 94a26 26 0 0 1 52 0M196 94a26 26 0 0 1 52 0" fill="#2a0c46"/><circle cx="16" cy="62" r="8" fill="#ffe9b0"/><rect x="256" y="56" width="20" height="9" rx="3" fill="#ff3d5a"/><path d="M140 44V66M150 54H164" stroke="{shade}" stroke-width="5" stroke-linecap="round"/>'
            f'<path d="M0 74Q0 50 24 46L66 38 88 10Q96 0 112 0H170Q186 0 196 12L220 40 262 48Q280 52 280 70V92H0Z" fill="none" stroke="{rim}" stroke-width="4" stroke-linejoin="round"/></g>')
def logo_j(small=False):
    if small:
        d=lin('n',((0,'#3a1072'),(.45,'#a3218a'),(.8,'#ff6a4d')))+lin('s',((0,'#ffe066'),(.5,'#ff9a3d'),(1,'#ff4a74')),(0,40,0,330)); b='<rect width="512" height="512" fill="url(#n)"/><circle cx="318" cy="170" r="140" fill="url(#s)"/>'
        b+=palm2(462,480,372,150,40,168,'#12041f',None,tw=.30,seed=5,nuts=False)
        b+='<path d="M0 470Q30 330 190 300T440 470L512 460V512H0Z" fill="#12041f"/>'+g(jeans('#5a74ec'),6,268,1.02,46,80,0)+g(tee(),232,268,1.0,-40,100,0)+g(aloha(),70,186,1.40,-6,100,0)+'<path d="M0 486Q256 456 512 486V512H0Z" fill="#12041f"/>'
        return frame(d,b,RJ)
    d=lin('n',((0,'#140833'),(.38,'#4a0f74'),(.66,'#c01f80'),(.82,'#ff6a4d')))+lin('s',((0,'#ffe066'),(.42,'#ff8a3d'),(1,'#ff1f84')),(0,40,0,330))
    m,s=sun(262,186,146); d+=m; b='<rect width="512" height="512" fill="url(#n)"/>'+s
    b+='<path d="M0 392C40 372 90 380 140 384 220 392 300 380 360 376 420 372 470 380 512 392V512H0Z" fill="#1d0833"/>'
    b+=wreck(-34,176,.72,-7,'#3d1c74','#28104f','#ff6fb8')+wreck(-62,238,.92,3,'#5a1f7e','#38115a','#ff6fb8')+wreck(310,346,.80,-3,'#5a1f7e','#38115a','#ff6fb8',False)
    b+=palm2(452,486,398,132,40,146,'#12041f','#58ecff',tw=.21,seed=5,veins=False)
    b+='<path d="M14 512Q20 420 84 360 130 300 210 292 300 296 346 372 392 430 414 512Z" fill="#1a0730"/>'
    b+=g(dress(),232,276,.86,-52,85,0)+g(jeans('#5a74ec'),40,300,.90,58,80,0)+g(hoodie(),232,300,.84,-34,100,0)
    b+=g(tank(),58,318,.80,34,100,0)+g(tee(),176,318,.86,10,100,0)+g(shorts(),30,384,.82,20,80,0)+g(aloha(),96,196,1.10,-8,100,0)
    b+=g(tank('#ffe27a','#d08a1e','#fffbe0'),268,392,.66,-30,100,0)+g(shoe(),70,438,.62,-6)+g(cap('#19c9e8','#0b7fb4','#c8faff'),226,418,.72,7)+g(sock('#ffe27a','#ff3d9a','#fffbe0'),190,384,.60,-28)
    b+=tyre(390,470,32,'#12041f','#ff6fb8')+tyre(448,486,24,'#12041f','#ff6fb8')
    return frame(d,b,RJ)

ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT=os.path.join(ROOT,'junkyard','web','news','')
def svg(w,h,body,defs=''): return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">{"<defs>"+defs+"</defs>" if defs else ""}{body}</svg>\n'
def put(n,s):
    s=re.sub(r'(\d+\.\d\d)\d+',r'\1',s); open(OUT+n+'.svg','w').write(s); return n
G=lambda i,cs,h: f'<linearGradient id="{i}" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="0" y2="{h}">{stops(cs)}</linearGradient>'
# ---- ViceTools' room: arched windows at sunset, and pieces of cloth for its letters
def tubeline(d,c,w=8,core='#fff'): return f'<g fill="none" stroke-linecap="round" stroke-linejoin="round"><path d="{d}" stroke="{c}" stroke-width="{w*3.4}" opacity=".28"/><path d="{d}" stroke="{c}" stroke-width="{w}"/><path d="{d}" stroke="{core}" stroke-width="{w*.36:.1f}"/></g>'
def fabric(kind,w,h,a,b_,c):
    if kind=='plaid': return f'<rect width="{w}" height="{h}" fill="{a}"/>'+''.join(f'<rect x="{x}" width="46" height="{h}" fill="{b_}" opacity=".55"/><rect x="{x+66}" width="8" height="{h}" fill="{c}" opacity=".9"/>' for x in range(20,w,130))+''.join(f'<rect y="{y}" width="{w}" height="46" fill="{b_}" opacity=".55"/><rect y="{y+66}" width="{w}" height="8" fill="{c}" opacity=".9"/>' for y in range(20,h,130))
    rng=random.Random(5); return f'<rect width="{w}" height="{h}" fill="{a}"/>'+''.join(flower(x+(60 if (y//120)%2 else 0)+rng.randint(-14,14),y+rng.randint(-14,14),rng.uniform(1.5,2.3),rng.choice((b_,c)),'#ffe27a') for y in range(30,h+60,120) for x in range(40,w+60,130))
def patches():
    leo=random.Random(4); spots=''.join(f'<g transform="translate({x+leo.randint(-9,9)} {y+leo.randint(-9,9)}) rotate({leo.randint(0,360)})"><path d="M-15 4A15 13 0 0 1 9-11M15-3A15 13 0 0 1-6 13" fill="none" stroke="#2a0c26" stroke-width="9" stroke-linecap="round"/><circle r="6" fill="#c9660f"/></g>' for y in range(10,260,44) for x in range(10+(y//44%2)*24,280,50))
    for n,b in ((1,fabric('plaid',240,240,'#ff5a4d','#7a1430','#ffe27a')),(2,fabric('flower',240,240,'#ff3d9a','#ff9ccb','#ffb42e')),(3,'<rect width="240" height="240" fill="#3f58c8"/><path d="'+''.join(f'M{x} 0L{x-240} 240' for x in range(0,480,12))+'" stroke="#7f97f5" stroke-width="3" opacity=".7"/>'),(4,'<rect width="240" height="240" fill="#ffb42e"/>'+spots),(5,fabric('flower',240,240,'#0f9fc0','#58ecff','#0b7fb4'))): put(f'patch{n}',svg(240,240,b))
def shop():
    d=G('a',((0,'#2a0f70'),(.7,'#7a2bd0'),(1,'#ff4fa8')),900)
    b='<rect width="2000" height="900" fill="url(#a)"/>'
    for x in range(-60,2000,340): b+=f'<path d="M{x} 640V250A130 130 0 0 1 {x+260} 250V640Z" fill="#12052e"/><path d="M{x+18} 640V252A112 112 0 0 1 {x+242} 252V640Z" fill="#ff8a5c"/><path d="M{x+18} 640V500H{x+242}V640Z" fill="#c2307f"/><circle cx="{x+130}" cy="420" r="84" fill="#ffe27a"/>'+palm2(x+200,650,x+176,330,14,74,'#12052e',None,tw=.17,seed=x+70)+f'<path d="M{x+130} 140V640M{x+18} 400H{x+242}" stroke="#12052e" stroke-width="10"/>'+tubeline(f'M{x} 640V250A130 130 0 0 1 {x+260} 250V640','#58ecff',7)
    b+='<rect y="640" width="2000" height="260" fill="#1a0a4a"/><g stroke="#a86bff" stroke-width="3" opacity=".7">'+''.join(f'<path d="M{1000+k*80} 640L{1000+k*300} 900"/>' for k in range(-18,19))+''.join(f'<path d="M0 {y}H2000"/>' for y in (641,664,700,756,836))+'</g>'
    put('shop',svg(2000,900,b,d))

# ---- the washing line and the big palms of "What's new"
def line():
    peg='<g fill="#ffd35c" stroke="#1a0730" stroke-width="4"><rect x="{a}" y="-14" width="13" height="36" rx="4"/><rect x="{b}" y="-14" width="13" height="36" rx="4"/></g>'
    W={'tee':(tee(),200,200,48,140),'aloha':(aloha(),200,200,48,140),'jeans':(jeans('#5a74ec'),160,254,36,112),'dress':(dress(),170,248,46,112),'hoodie':(hoodie(),200,214,52,136),'tank':(tank(),200,176,56,132),'shorts':(shorts(),160,134,30,118),'sock':(sock('#ffe27a','#ff3d9a','#fffbe0'),124,160,30,34)}
    for n,(c,w,h,a,b) in W.items(): put('c-'+n,svg(w+30,h+30,c+peg.format(a=a,b=b)).replace(f'viewBox="0 0 {w+30} {h+30}"',f'viewBox="-15 -16 {w+30} {h+30}"'))
    put('bigpalm',svg(900,1200,palm2(120,1230,330,330,-90,430,'#0b0216','#ff3d9a',tw=.13,seed=21,veins=False)))
    put('bigpalm2',svg(900,1200,'<g transform="translate(900 0) scale(-1 1)">'+palm2(120,1230,330,330,-90,430,'#0b0216','#43e0ea',tw=.13,seed=8,veins=False)+'</g>'))

def icons():
    """The logos as .ico for Windows and as .png for Linux and the Mac: up to 32 pixels the small version."""
    from PIL import Image
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b=p.chromium.launch(executable_path=os.environ.get('CHROME','/usr/bin/google-chrome'),args=['--no-sandbox'])
        def shot(svg_,n):
            k=4 if n<=64 else 1; pg=b.new_page(viewport={'width':n*k,'height':n*k}); pg.set_content(f'<style>body{{margin:0}}svg{{display:block;width:{n*k}px;height:{n*k}px}}</style>{svg_}')
            im=Image.open(io.BytesIO(pg.screenshot(omit_background=True))).convert('RGBA'); pg.close()
            return im.resize((n,n),Image.LANCZOS) if k>1 else im
        for f,ico,name in ((logo_j,'icon.ico','junkyard'),(V,'vicetools.ico','vicetools')):
            ims=[shot(f(small=n<=32),n) for n in (16,24,32,48,64,128,256)]
            ims[-1].save(os.path.join(ROOT,'tools','windows',ico),format='ICO',append_images=ims[:-1],sizes=[i.size for i in ims])
            shot(f(),1024).save(os.path.join(ROOT,'tools','icons',name+'.png'))
        b.close()

if __name__=='__main__':
    os.makedirs(OUT,exist_ok=True)
    for f in os.listdir(OUT):
        if f.endswith('.svg'): os.remove(OUT+f)
    for f in (patches,shop,line): f()
    for f,at in ((logo_j,'junkyard'),(V,'vicetools')):
        for n,small in (('logo',False),('icon',True)):
            with open(os.path.join(ROOT,at,'web',n+'.svg'),'w',encoding='utf-8') as h: h.write(f(small=small))
    if '--icons' in sys.argv: icons()
