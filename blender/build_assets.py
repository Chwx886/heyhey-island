"""Builds every 3D model and texture of Hey-Hey Island in Blender.
Run:  pip install bpy pillow && python blender/build_assets.py
Writes assets.js (loaded by the game) and blender/island_assets.blend (to open and edit)."""
import bpy, bmesh, math, random, json, base64, io, os
import numpy as np
from mathutils import Vector, Matrix, noise
from mathutils.bvhtree import BVHTree
from PIL import Image, ImageDraw, ImageFilter
HERE=os.path.dirname(os.path.abspath(__file__)); ROOT=os.path.dirname(HERE)
random.seed(7); np.random.seed(7)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene=bpy.context.scene
MODELS={}; col=None

# ---------- helpers (Blender space: z up, characters look toward -y) ----------
def hexc(h): return np.array([((h>>s)&255)/255 for s in(16,8,0)])
def obj(name,me):
    o=bpy.data.objects.new(name,me); scene.collection.objects.link(o); return o
def mesh(name,v,f):
    me=bpy.data.meshes.new(name); me.from_pydata([tuple(p) for p in v],[],[tuple(p) for p in f]); me.update(); return obj(name,me)
def ball(c,r,seg=32,rot=None):
    bm=bmesh.new(); bmesh.ops.create_uvsphere(bm,u_segments=seg,v_segments=seg//2,radius=1)
    r=(r,r,r) if np.isscalar(r) else r
    M=Matrix.Translation(c)@(rot or Matrix.Identity(4))@Matrix.Diagonal((*r,1)); bmesh.ops.transform(bm,matrix=M,verts=bm.verts)
    me=bpy.data.meshes.new('b'); bm.to_mesh(me); return obj('b',me)
def box(c,s,bev=.03,seg=2,rot=None):
    bm=bmesh.new(); bmesh.ops.create_cube(bm,size=1); bmesh.ops.transform(bm,matrix=Matrix.Diagonal((*s,1)),verts=bm.verts)
    if bev: bmesh.ops.bevel(bm,geom=bm.edges[:],offset=min(bev,min(s)*.45),segments=seg,profile=.6,affect='EDGES')
    bmesh.ops.transform(bm,matrix=Matrix.Translation(c)@(rot or Matrix.Identity(4)),verts=bm.verts)
    me=bpy.data.meshes.new('x'); bm.to_mesh(me); return obj('x',me)
def tube(path,rad,n=10,cap=True,name='t'):
    P=[Vector(p) for p in path]; v=[];f=[]; up=Vector((.13,.21,1)).normalized()
    for i,p in enumerate(P):
        d=(P[min(i+1,len(P)-1)]-P[max(i-1,0)]).normalized(); a=d.cross(up)
        if a.length<.1:a=d.cross(Vector((1,0,0)))
        a.normalize(); b=a.cross(d); up=b if abs(d.dot(b))<.9 else up
        r=rad[i] if hasattr(rad,'__len__') else rad
        v+=[p+(a*math.cos(t)+b*math.sin(t))*r for t in[2*math.pi*k/n for k in range(n)]]
    for i in range(len(P)-1): f+=[(i*n+k,i*n+(k+1)%n,(i+1)*n+(k+1)%n,(i+1)*n+k) for k in range(n)]
    if cap: f+=[tuple(range(n))[::-1],tuple((len(P)-1)*n+k for k in range(n))]
    o=mesh(name,v,f); fix(o); return o
def lathe(prof,n=32,c=(0,0,0)):
    v=[];f=[]
    for r,z in prof: v+=[(c[0]+r*math.cos(2*math.pi*k/n),c[1]+r*math.sin(2*math.pi*k/n),c[2]+z) for k in range(n)]
    for i in range(len(prof)-1): f+=[(i*n+k,i*n+(k+1)%n,(i+1)*n+(k+1)%n,(i+1)*n+k) for k in range(n)]
    f+=[tuple(range(n))[::-1],tuple((len(prof)-1)*n+k for k in range(n))]
    o=mesh('l',v,f); fix(o); return o
def fix(o):
    bm=bmesh.new(); bm.from_mesh(o.data); bmesh.ops.recalc_face_normals(bm,faces=bm.faces); bm.to_mesh(o.data); bm.free()
def act(o):
    bpy.ops.object.select_all(action='DESELECT'); o.select_set(True); bpy.context.view_layer.objects.active=o
def join(os_):
    bpy.ops.object.select_all(action='DESELECT')
    for o in os_:o.select_set(True)
    bpy.context.view_layer.objects.active=os_[0]; bpy.ops.object.join(); return os_[0]
def mod(o,t,**k):
    act(o); m=o.modifiers.new('m',t)
    for a,b in k.items(): setattr(m,a,b)
    bpy.ops.object.modifier_apply(modifier=m.name); return o
def blend(parts,vox=.02,smooth=8,tris=2000):
    """Fuse overlapping shapes into one soft skin."""
    o=join(parts); mod(o,'REMESH',mode='VOXEL',voxel_size=vox); mod(o,'SMOOTH',factor=.5,iterations=smooth)
    n=sum(len(p.vertices)-2 for p in o.data.polygons)
    if n>tris: mod(o,'DECIMATE',ratio=tris/n)
    return o
def rough(o,amp,freq,keep=None):
    for v in o.data.vertices:
        d=noise.noise(v.co*freq)+.5*noise.noise(v.co*freq*2.3); v.co+=v.normal*d*amp*(keep(v.co) if keep else 1)
    o.data.update(); return o
def cards(name,items):
    """Leaf cards: (centre, right, up, soft normal, shade)."""
    v=[];f=[];N=[];U=[];C=[]
    for c,r,u,n,s in items:
        i=len(v); v+=[c-r-u,c+r-u,c+r+u,c-r+u]; f.append((i,i+1,i+2,i+3)); N+=[n]*4; U+=[(0,0),(1,0),(1,1),(0,1)]; C+=[(s,s,s,1)]*4
    return dict(v=v,f=f,n=N,u=U,c=C)
def emit(model,mat,o,color=None,smooth=True,uv=1.0,ao=True,occ=None,sharp=40):
    """Triangulate, bake soft shadowing into vertex colours, store for the game."""
    me=o.data
    for p in me.polygons:p.use_smooth=smooth
    if smooth and sharp: act(o); bpy.ops.object.shade_smooth_by_angle(angle=math.radians(sharp))
    me.calc_loop_triangles(); cn=me.corner_normals
    V=[v.co.copy() for v in me.vertices]; VN=[v.normal.copy() for v in me.vertices]
    A=[1]*len(V)
    if ao:
        trees=[BVHTree.FromPolygons(V,[tuple(p.vertices) for p in me.polygons])]
        for q in occ or []: trees.append(BVHTree.FromPolygons([v.co for v in q.data.vertices],[tuple(p.vertices) for p in q.data.polygons]))
        size=max((max(v[i] for v in V)-min(v[i] for v in V)) for i in range(3)); R=max(.25,min(1.4,size*.4))
        dirs=[Vector((math.cos(k*2.4)*math.sqrt(1-((k+.5)/20)**2),math.sin(k*2.4)*math.sqrt(1-((k+.5)/20)**2),(k+.5)/20)) for k in range(20)]
        for i,(p,n) in enumerate(zip(V,VN)):
            q=n.to_track_quat('Z','Y'); h=0
            for d in dirs:
                w=q@d
                for t in trees:
                    hit=t.ray_cast(p+n*.012,w,R)
                    if hit[0] is not None: h+=1-hit[3]/R; break
            A[i]=1-.75*h/20
    key={};P=[];N=[];U=[];C=[];I=[]
    for t in me.loop_triangles:
        for vi,li in zip(t.vertices,t.loops):
            n=cn[li].vector; p=V[vi]; fn=t.normal; ax=max(range(3),key=lambda k:abs(fn[k]))
            a,b=[(1,2),(0,2),(0,1)][ax]; u=(p[a]*uv,p[b]*uv)
            k=(vi,round(n[0],2),round(n[1],2),round(n[2],2),ax)
            if k not in key:
                key[k]=len(P); c=np.array(color(p,n) if callable(color) else (*hexc(color if color is not None else 0xffffff),1.),float)
                if len(c)==3:c=np.append(c,1.)
                c[:3]*=A[vi]; P.append(p);N.append(n);U.append(u);C.append(c)
            I.append(key[k])
    put(model,mat,P,N,U,C,I); o.name=model+'_'+mat; o.hide_set(False)
def put(model,mat,P,N,U,C,I):
    P=np.array([(p[0],p[2],-p[1]) for p in P],np.float32); N=np.array([(n[0],n[2],-n[1]) for n in N],np.float32)
    lo=P.min(0); ex=float(max((P.max(0)-lo).max(),1e-4)); b=lambda a:base64.b64encode(a.tobytes()).decode()
    MODELS.setdefault(model,[]).append(dict(m=mat,lo=[round(float(x),4) for x in lo],ex=round(ex,5),
      p=b(np.round((P-lo)/ex*65535).astype('<u2')),n=b(np.round(np.clip(N,-1,1)*127).astype('i1')),
      u=b(np.array(U,'<f2')),c=b(np.round(np.clip(np.array(C),0,1)*255).astype('u1')),i=b(np.array(I,'<u2' if len(P)<65536 else '<u4')),nv=len(P)))
def emit_cards(model,mat,d):
    I=[i for a,b,c,e in d['f'] for i in(a,b,c,a,c,e)]; put(model,mat,d['v'],d['n'],d['u'],d['c'],I); mesh(model+'_'+mat,d['v'],d['f'])
mix=lambda a,b,k:a+(b-a)*max(0,min(1,k))
step=lambda a,b,x:(lambda k:k*k*(3-2*k))(max(0,min(1,(x-a)/(b-a))))
R=lambda ax,deg:Matrix.Rotation(math.radians(deg),4,ax)
def nz(p,f): return noise.noise(Vector(p)*f)

# ---------- kitten and puppy ----------
def animal(K):
    cat=K=='Cat'
    base,light,dark=(hexc(0xe8892f),hexc(0xfff1dc),hexc(0xa9500f)) if cat else (hexc(0xe2bd86),hexc(0xfff4e2),hexc(0x7a4a28))
    def rgba(c,p,fur): 
        k=.94+.12*nz(p,9); return (*(c*k),fur)
    # head, origin at the neck pivot
    hd=[ball((0,.03,.02),(.47,.43,.42)),ball((-.22,-.16,-.1),(.22,.22,.19)),ball((.22,-.16,-.1),(.22,.22,.19)),ball((0,-.12,.17),(.3,.28,.24))]
    if cat:
        hd+=[ball((-.075,-.39,-.12),(.105,.1,.085)),ball((.075,-.39,-.12),(.105,.1,.085)),ball((0,-.33,-.2),(.1,.1,.07)),ball((0,-.36,-.04),(.07,.1,.07))]
        for s in(-1,1):
            e=lathe([(.19,0),(.17,.1),(.115,.24),(.05,.35),(.012,.39)],20)
            e.data.transform(Matrix.Translation((s*.27,.03,.27))@R('Y',s*20)@R('X',6)@Matrix.Diagonal((1,.5,1,1))); hd.append(e)
    else:
        hd+=[ball((0,-.42,-.1),(.155,.19,.115)),ball((-.08,-.43,-.15),(.1,.14,.09)),ball((.08,-.43,-.15),(.1,.14,.09)),ball((0,-.36,-.22),(.1,.14,.06))]
        for s in(-1,1):
            hd+=[ball((s*.4,.0,.24),(.15,.13,.11),rot=R('Y',s*35)),ball((s*.51,-.02,.06),(.095,.15,.2),rot=R('Y',-s*8)),ball((s*.53,-.04,-.13),(.075,.145,.16))]
    head=blend(hd,.022,7,3000)
    ex,ey,ez=(.175,-.352,.055) if cat else (.165,-.345,.075)
    def hc(p,n):
        x,y,z=p; ax=abs(x); fur=1.; c=base.copy()
        eye=math.sqrt((ax-ex)**2+(z-ez)**2)
        if cat:
            muz=step(.24,.15,math.sqrt((x*.9)**2+((z+.15)*1.15)**2))*step(-.15,-.27,y); c=mix(c,light,muz)
            c=mix(c,light,step(-.17,-.3,z)*step(.1,-.1,y))
            st=math.sin(ax*46+nz(p,3)*1.2); c=mix(c,dark,.8*step(.2,.75,st)*step(.17,.26,z)*step(.34,.2,ax)*step(.32,.1,y))   # forehead M
            st2=math.sin(z*34+ax*5); c=mix(c,dark,.75*step(.45,.85,st2)*step(.31,.4,ax)*step(-.24,-.12,z)*step(.2,.08,z))      # cheek stripes
            c=mix(c,dark,.6*step(.5,.9,math.sin(z*26))*step(.2,.34,y))
            inner=step(.085,.05,abs((ax-.27)-(z-.27)*.34))*step(.32,.38,z)*step(.03,-.02,y)*step(.62,.55,z); c=mix(c,hexc(0xf3a3a0),inner); fur=mix(fur,.25,inner)
            c=mix(c,light,.75*step(.15,.115,eye)*step(-.2,-.28,y))
        else:
            c=mix(c,light,step(.2,.1,ax+max(0,z-.02)*.5)*step(-.12,-.25,y)); c=mix(c,light,step(.07,.03,ax)*step(-.1,-.2,y))
            ear=step(.36,.42,ax+(.04 if z>.15 else 0)); c=mix(c,dark,ear)
            c=mix(c,dark,.9*step(.2,.13,math.hypot(x-ex,z-ez))*step(-.1,-.2,y))      # patch over one eye
            fur=mix(1,1.25,ear)
        c=mix(c,hexc(0x3a2018),.85*step(.115,.095,eye)*step(-.22,-.3,y))
        fur*=1-.93*step(.15,.1,eye)*step(-.2,-.27,y); fur*=1-.8*step(-.4,-.46,y)
        return rgba(c,p,fur*.8)
    emit(K+'Head','fur',head,hc,sharp=0)
    for s in(-1,1):
        e=ball((s*ex,ey+.012,ez),(.092,.072,.105),24,rot=R('Z',s*-16)); me=e.data
        # iris, pupil and catchlight painted by angle from the gaze direction
        def ec(p,n,s=s):
            dx=(p[0]-s*(ex+.004))/.092; dz=(p[2]-ez)/.105; r=math.hypot(dx,dz)
            if math.hypot(dx+.3,dz-.36)<.24 or math.hypot(dx-.3,dz+.38)<.13: return (1,1,1)
            iris=hexc(0x7fc04a) if cat else hexc(0x8a4d1f); iris=mix(iris*.6,iris*1.35,step(.5,-.7,dz))
            c=hexc(0x0b0806) if r<(.5 if cat else .56) else iris if r<.86 else hexc(0x1c100b); return c
        mod(e,'SUBSURF',levels=1,render_levels=1,subdivision_type='SIMPLE'); emit(K+'Head','gloss',e,ec,ao=False,sharp=0)
    if cat:
        no=blend([ball((0,-.487,-.052),(.05,.028,.026)),ball((0,-.483,-.075),(.024,.024,.022))],.008,3,400); emit(K+'Head','gloss',no,0xe8788a,ao=False,sharp=0)
        for s in(-1,1):
            emit(K+'Head','plain',tube([(0,-.492,-.09),(s*.012,-.492,-.125),(s*.045,-.488,-.143),(s*.08,-.468,-.132)],[.006,.008,.008,.004],6),0x4a2418,ao=False)
            for k in range(3): emit(K+'Head','plain',tube([(s*.12,-.46,-.1-k*.03),(s*.3,-.47,-.075-k*.05),(s*.48,-.42,-.085-k*.075)],[.0055,.004,.0015],5),0xfffaf0,ao=False)
    else:
        no=blend([ball((0,-.6,-.035),(.075,.045,.045)),ball((0,-.598,-.07),(.035,.035,.03))],.01,3,500); emit(K+'Head','gloss',no,0x1a1412,ao=False,sharp=0)
        for s in(-1,1): emit(K+'Head','plain',tube([(0,-.608,-.09),(s*.012,-.6,-.15),(s*.06,-.575,-.18),(s*.12,-.51,-.165)],[.006,.009,.009,.004],6),0x3a1f14,ao=False)
        tg=blend([ball((0,-.545,-.215),(.045,.05,.018)),ball((0,-.575,-.235),(.043,.03,.028))],.01,3,300); emit(K+'Head','gloss',tg,0xf07f8b,ao=False,sharp=0)
    # torso
    bd=blend([ball((0,0,.66),(.33,.29,.33)),ball((0,.0,.92),(.25,.22,.25)),ball((0,-.06,.6),(.27,.26,.27)),ball((-.15,.02,.45),(.18,.2,.17)),ball((.15,.02,.45),(.18,.2,.17))],.025,6,1800)
    def bc(p,n):
        x,y,z=p; c=base.copy(); b=step(.23,.14,math.hypot(x,(z-.68)*.62))*step(-.02,-.12,y)
        if cat: c=mix(c,dark,.75*step(.35,.8,math.sin(z*30+nz(p,3)))*step(-.12,.05,y))
        else: c=mix(c,dark,step(.28,.2,math.hypot(x-.15,(z-.72)))*step(.0,.1,y))
        return rgba(mix(c,light,b),p,1)
    emit(K+'Body','fur',bd,bc,sharp=0)
    # limbs, origin at the shoulder and hip
    def limb(name,parts,tris,paw):
        o=blend(parts,.018,4,tris)
        def lc(p,n):
            c=mix(base,light,step(paw+.05,paw-.02,p[2])) if not cat or True else base
            if cat: c=mix(c,dark,.7*step(.4,.85,math.sin(p[2]*48))*step(paw+.04,paw+.08,p[2]))
            return rgba(c,p,.75)
        emit(name,'fur',o,lc,sharp=0)
    limb(K+'Arm',[ball((0,0,0),(.11,.115,.11)),ball((.01,0,-.12),(.095,.1,.13)),ball((.015,-.01,-.27),(.1,.105,.1))]+[ball((.015+t*.05,-.08,-.31),(.036,.045,.04),16) for t in(-1,0,1)],620,-.24)
    limb(K+'Leg',[ball((0,0,-.02),(.14,.15,.13)),ball((0,0,-.18),(.115,.125,.14)),ball((0,-.06,-.31),(.135,.185,.085))]+[ball((t*.075,-.21,-.325),(.046,.055,.055),16) for t in(-1,0,1)],760,-.24)
    if cat:
        pts=[(0,0,0),(0,.16,.02),(0,.29,.12),(0,.35,.28),(0,.33,.45),(0,.25,.57),(0,.17,.6)]; rad=[.085,.085,.085,.085,.085,.08,.05]
    else: pts=[(0,0,0),(0,.1,.06),(0,.17,.16),(0,.18,.28),(0,.13,.37)]; rad=[.07,.085,.095,.085,.05]
    tl=blend([ball(p,r,16) for p,r in zip(pts,rad)]+[tube(pts,[r*.98 for r in rad],14)],.018,4,700)
    def tc(p,n):
        L=p[2]; c=base.copy()
        if cat: c=mix(c,dark,.8*step(.2,.7,math.sin((p[1]+p[2])*26))); c=mix(c,light,step(.5,.56,L)*step(.33,.27,p[1]))
        else: c=mix(c,light,step(.24,.32,L))
        return rgba(c,p,1.3)
    emit(K+'Tail','fur',tl,tc,sharp=0)
    # scarf and backpack
    sc=hexc(0x17858f) if cat else hexc(0xd8402c)
    ring=[(math.cos(a)*.265,math.sin(a)*.245,1.075+.02*math.sin(a*3)) for a in np.linspace(0,2*math.pi,37)]
    s1=tube(ring,.075,12,False); s2=blend([ball((.1,-.27,1.05),(.075,.055,.06)),box((.13,-.3,.9),(.13,.04,.26),.018,2,R('Y',-12)),box((.06,-.3,.93),(.11,.035,.2),.016,2,R('Y',14))],.012,3,700)
    def sco(p,n): 
        return sc*(1.0 if math.sin(math.atan2(p[1],p[0])*14 if p[2]>1.0 else p[2]*60)<.55 else 1.45 if cat else 1.3)
    emit(K+'Body','cloth',rough(s1,.012,9),sco,uv=3,sharp=0); emit(K+'Body','cloth',s2,sco,uv=3,sharp=0)
    pc=hexc(0x2f6f8f) if cat else hexc(0x9048c0); le=0x7a4a2a
    pk=box((0,.38,.78),(.46,.24,.48),.08,4); fl=box((0,.4,.95),(.48,.27,.18),.06,4); po=box((0,.52,.68),(.3,.09,.2),.035,3)
    emit(K+'Body','cloth',pk,lambda p,n:pc,uv=3,occ=[fl,po]); emit(K+'Body','cloth',fl,lambda p,n:pc*1.18,uv=3); emit(K+'Body','cloth',po,lambda p,n:pc*.88,uv=3)
    rl=tube([(-.27,.4,1.1),(.27,.4,1.1)],.085,16); emit(K+'Body','cloth',mod(rl,'BEVEL',width=.02,segments=2),0xe9cf9a,uv=3)
    for s in(-1,1):
        emit(K+'Body','leather',tube([(s*.17,.27,1.0),(s*.19,.08,1.12),(s*.2,-.14,1.04),(s*.21,-.27,.86),(s*.24,-.2,.68),(s*.22,.14,.6),(s*.19,.3,.6)],.024,8),le,uv=3)
        emit(K+'Body','leather',box((s*.13,.545,.88),(.045,.025,.24),.01),le,uv=3); emit(K+'Body','metal',box((s*.13,.562,.82),(.06,.02,.05),.01),0xd8a640,ao=False)
        emit(K+'Body','leather',tube([(s*.17,.4,1.0+.085*0),(s*.17,.31,1.1),(s*.17,.4,1.19),(s*.17,.49,1.1),(s*.17,.42,1.01)],.014,6),le,uv=3)
animal('Cat'); animal('Dog')

# ---------- trees ----------
def trunk(h,r0,r1,bend,n=12,roots=True):
    pts=[(bend*math.sin(t*2.2),bend*.6*math.sin(t*3+1)-bend*.5,h*t) for t in np.linspace(0,1,12)]
    o=tube(pts,[mix(r0,r1,t**.8)+(r0*.7*math.exp(-t*h*3.2) if roots else 0) for t in np.linspace(0,1,12)],n)
    for v in o.data.vertices:
        a=math.atan2(v.co.y,v.co.x); k=math.exp(-v.co.z*2.4); v.co.x*=1+.22*k*math.sin(a*5); v.co.y*=1+.22*k*math.sin(a*5)
    return rough(o,.03,5),pts
def bark_uv(o):pass
def broadleaf(name,seed,h=5.2):
    rs=random.Random(seed); t,pts=trunk(h*.62,.25,.11,.16); ends=[]; parts=[t]
    for k in range(7):
        a=k*2.4+rs.random()*.6; z0=h*(.33+.045*k); b=Vector((pts[8][0]*.6,pts[8][1]*.6,z0)); L=1.15-.08*k+rs.random()*.25
        d=Vector((math.cos(a),math.sin(a),.75+.1*k)).normalized(); P=[b,b+d*L*.5+Vector((0,0,-.05)),b+d*L+Vector((0,0,.18))]
        parts.append(tube(P,[.085,.055,.025],7)); ends.append(P[2])
    w=join(parts); emit(name,'bark',w,0xb39a86,uv=.9,sharp=60)
    c0=Vector((0,0,h*.74)); blobs=[(e+Vector((0,0,.15)),.85+rs.random()*.2) for e in ends]+[(Vector((0,0,h*.86)),1.05),(c0,1.15)]
    items=[]
    for bc_,br in blobs:
        for k in range(36):
            u=rs.random()*2-1;a=rs.random()*6.283;q=math.sqrt(1-u*u); d=Vector((q*math.cos(a),q*math.sin(a),u*.8)); p=bc_+d*br*(.62+.38*rs.random())
            if any((p-b2).length<r2*.55 for b2,r2 in blobs): continue
            out=(p-c0).normalized(); n=(out*.6+d*.6+Vector((0,0,.25))).normalized()
            f=(d+Vector((rs.uniform(-.6,.6),rs.uniform(-.6,.6),rs.uniform(-.4,.6)))).normalized(); r=f.cross(Vector((0,0,1))).normalized(); up=r.cross(f); th=rs.random()*6.283
            s=.44+rs.random()*.16; r2=(r*math.cos(th)+up*math.sin(th))*s; u2=(up*math.cos(th)-r*math.sin(th))*s
            sh=.62+.38*step(-1.1,1.5,(p.z-c0.z))*step(.4,1.7,(p-c0).length)+.0; items.append((p,r2,u2,n,sh*(.9+.1*rs.random())))
    emit_cards(name,'leaf',cards(name,items))
def pine(name,seed,h=6.0):
    rs=random.Random(seed); t,pts=trunk(h*.97,.2,.03,.06); emit(name,'bark',t,0x9c8068,uv=.9,sharp=60); items=[]
    tiers=19
    for i in range(tiers):
        k=i/(tiers-1); z=mix(h*.17,h*.95,k**.93); L=mix(1.8,.3,k**.9); n=round(mix(9,5,k))
        for j in range(n):
            a=j*2*math.pi/n+i*1.3+rs.uniform(-.18,.18); l=L*rs.uniform(.85,1.1); out=Vector((math.cos(a),math.sin(a),0)); side=Vector((-out.y,out.x,0)); droop=mix(-.42,.25,k)
            d=(out+Vector((0,0,droop))).normalized(); c=Vector((0,0,z))+d*l*.5; wd=l*.36+.1
            for tilt in(-.5,.5):
                r=(side+Vector((0,0,tilt))).normalized()*wd; nn=(out*.75+Vector((0,0,.75))).normalized(); items.append((c,r,d*l*.55,nn,mix(.78,1,k)*rs.uniform(.85,1.05)))
    items.append((Vector((0,0,h*.99)),Vector((.16,0,0)),Vector((0,0,.36)),Vector((0,-.5,.8)).normalized(),1)); items.append((Vector((0,0,h*.99)),Vector((0,.16,0)),Vector((0,0,.36)),Vector((.5,0,.8)).normalized(),1))
    emit_cards(name,'needle',cards(name,items))
broadleaf('TreeA',3); broadleaf('TreeB',11,4.7); pine('PineA',5); pine('PineB',9,5.2)

# ---------- rocks, flowers, grass ----------
def stone_col(moss=.6,base=0x9b958c):
    def f(p,n):
        c=hexc(base)*(1+.22*nz(p,2.2)); return mix(c,hexc(0x6d8a3c),moss*step(.45,.85,n[2]+.35*nz(p,3)))
    return f
for i in range(3):
    bm=bmesh.new(); bmesh.ops.create_icosphere(bm,subdivisions=4,radius=.8); me=bpy.data.meshes.new('r'); bm.to_mesh(me); o=obj('r',me); off=Vector((i*9.1,3,i))
    for v in o.data.vertices:
        p=v.co.normalized(); q=p+off; d=1+.42*noise.noise(q*1.3)+.12*noise.noise(q*3.4); c=noise.voronoi(q*1.5)[0]; d-=.18*max(0,.45-(c[1]-c[0]))
        v.co=Vector((p.x*1.12,p.y*.95,p.z*.72))*d*.8+Vector((0,0,.22))
    mod(o,'DECIMATE',ratio=.17); emit('Rock%d'%i,'rock',o,stone_col(),uv=.8,sharp=55)
def flower(name,pet,n,L,cen,cup):
    emit(name,'plain',tube([(0,0,0),(.02,0,.16),(0,.01,.34)],[.012,.01,.009],5),0x4f8f3a,ao=False)
    for a in(0,2.5): 
        q=ball((.075,0,.09),(.085,.028,.008),6,rot=R('Y',-35)); q.data.transform(Matrix.Rotation(a,4,'Z')); emit(name,'plain',q,0x5d9f42,ao=False)
    ps=[]
    for k in range(n):
        q=ball((L*.62,0,0),(L*.55,L*.3 if n<7 else L*.17,.01),6,rot=R('Y',-cup)); q.data.transform(Matrix.Translation((0,.01,.345))@Matrix.Rotation(k*2*math.pi/n,4,'Z')); ps.append(q)
    emit(name,'petal',join(ps),lambda p,n_:(1,1,1) if math.hypot(p[0],p[1])>.05 else (.8,.7,.7),ao=False,sharp=0); emit(name,'plain',ball((0,.01,.355),(.036,.036,.026),10),cen,ao=False)
flower('FlowerA',11,9,.13,0xf5b921,8); flower('FlowerB',5,5,.13,0xffe07a,28)
gv=[];gf=[];gn=[];gc=[];rs=random.Random(4)
for k in range(7):
    a=k*2.4;d=Vector((math.cos(a),math.sin(a),0));b=d*rs.uniform(.02,.13);h=rs.uniform(.26,.46);w=.02;s=Vector((-d.y,d.x,0));ln=rs.uniform(.08,.2);i=len(gv)
    gv+=[b-s*w,b+s*w,b+d*ln*.35-s*w*.8+Vector((0,0,h*.55)),b+d*ln*.35+s*w*.8+Vector((0,0,h*.55)),b+d*ln+Vector((0,0,h))]
    gf+=[(i,i+1,i+3),(i,i+3,i+2),(i+2,i+3,i+4)];gn+=[(d*.25+Vector((0,0,1))).normalized()]*5;gc+=[(.42,.42,.42,1)]*2+[(.8,.8,.8,1)]*2+[(1.0,1.0,.92,1)]
put('Grass','grass',gv,gn,[(0,0)]*len(gv),gc,[i for f in gf for i in f]); mesh('Grass',gv,gf)

# ---------- places ----------
wood=lambda h:(lambda p,n:hexc(h)*(1+.2*nz(p,1.7)))
def P(model,mat,o,c,**k): emit(model,mat,o,wood(c) if mat=='wood' else c,**k)
def plank(c,s,rot=None,b=.02): return rough(box(c,s,b,2,rot),.006,4)
# standing stone with a round carved seat for the symbol on both faces
o=box((0,0,1.0),(1.8,1.9,2.2),.55,6); mod(o,'SUBSURF',levels=2,render_levels=2,subdivision_type='SIMPLE')
for v in o.data.vertices:
    k=(v.co.z-1)/1.1; v.co.x*=1.06-.13*k+.05*math.sin(v.co.z*2.6+v.co.y); v.co.x+=.06*math.sin(v.co.z*1.7)
rough(o,.2,1.5,lambda p:min(1,max(0,(math.hypot(p.x,p.z-1.15)-.62)*3)) if abs(p.y)>.8 else min(1,max(0,(2.0-p.z)*4))); mod(o,'DECIMATE',ratio=.3)
emit('Stone','rock',o,stone_col(.45,0xaaa397),uv=.6,sharp=50)
for s in(-1,1): emit('Stone','rock',tube([(math.cos(a)*.66,s*.97,1.15+math.sin(a)*.66) for a in np.linspace(0,2*math.pi,29)],.055,8,False),0xc4bba8,uv=.6)
# foot pads
emit('Pad','rock',lathe([(1.92,-.35),(1.9,.0),(1.82,.1),(1.5,.12),(1.46,.05),(0.01,.05)],40),stone_col(.3,0xb9ae9a),uv=.6)
for k in range(10):
    a=k*math.pi/5; emit('Pad','rock',box((math.cos(a)*1.67,math.sin(a)*1.67,.12),(.2,.42,.05),.02,2,Matrix.Rotation(a,4,'Z')),0xd8cdb6,uv=.6)
emit('PadTop','stoneTint',lathe([(1.35,-.1),(1.36,.05),(1.3,.1),(1.08,.105),(1.05,.075),(.95,.075),(.92,.105),(.01,.12)],40),0xffffff,uv=.6)
# bridge, 14.8 long, deck at 0
bp=[]
for i in range(27): bp.append(plank((random.uniform(-.04,.04),-7.15+i*.55,-.02+random.uniform(-.012,.012)),(3.55,.49,.11),R('Z',random.uniform(-1.2,1.2)),.025))
P('Bridge','wood',join(bp),0xb98452,uv=.7)
P('Bridge','wood',join([plank((s*1.35,0,-.18),(.2,14.8,.22)) for s in(-1,1)]),0x7a5233,uv=.7)
posts=[]
for s in(-1,1):
    for i in range(6): posts+=[tube([(s*1.75,-7.1+i*2.84,-.35),(s*1.75,-7.1+i*2.84,1.12)],[.1,.085],12),ball((s*1.75,-7.1+i*2.84,1.13),(.11,.11,.07),12)]
P('Bridge','wood',join(posts),0x8a5c38,uv=.7)
for s in(-1,1):
    for z in(.98,.55):
        q=[]
        for i in range(5):
            q+=[(s*1.75,-7.1+(i+t)*2.84,z-.22*(1-(2*t-1)**2)) for t in np.linspace(0,1,8)[:-1]]
        emit('Bridge','rope',tube(q+[(s*1.75,7.1,z)],.035,7),0xd8bd8a,uv=2)
# bell frame and bell
for s in(-1,1):
    P('BellFrame','wood',tube([(s*1.42,0,-.3),(s*1.3,0,1.8),(s*1.2,0,3.75)],[.2,.17,.15],14),0xb8412b,uv=.6); emit('BellFrame','rock',lathe([(.34,-.3),(.33,.18),(.27,.26),(.01,.26)],14,(s*1.42,0,0)),stone_col(.4),uv=.6)
def arch(w,z,t,d,up): return tube([(x,0,z+up*(x/w)**2) for x in np.linspace(-w,w,13)],1,4)
top=box((0,0,3.88),(4.3,.5,.2),.04); mod(top,'SUBSURF',levels=4,render_levels=4,subdivision_type='SIMPLE')
for v in top.data.vertices: v.co.z+=.3*(v.co.x/2.1)**2*abs(v.co.x/2.1)**.5
mod(top,'DECIMATE',ratio=.12); P('BellFrame','wood',top,0x3d3130,uv=.6); P('BellFrame','wood',box((0,0,3.68),(3.6,.28,.2),.03),0xb8412b,uv=.6); P('BellFrame','wood',box((0,0,3.15),(3.1,.2,.2),.03),0xb8412b,uv=.6)
# bell pivots at its top (0,0,0) and hangs down
emit('Bell','bell',lathe([(.02,-.22),(.2,-.23),(.36,-.32),(.45,-.48),(.5,-.8),(.56,-1.1),(.68,-1.36),(.82,-1.52),(.86,-1.58),(.8,-1.62),(.72,-1.55),(.55,-1.3),(.01,-1.2)],36),0xffffff,uv=1)
for z,r in((-.62,.485),(-1.18,.6),(-1.28,.645)): emit('Bell','bell',tube([(math.cos(a)*r,math.sin(a)*r,z) for a in np.linspace(0,2*math.pi,37)],.018,6,False),0xffffff,uv=1)
emit('Bell','rope',tube([(0,0,.12),(0,0,-.25)],.05,8),0xd8bd8a,uv=2); emit('Bell','metalDark',tube([(0,0,-1.1),(0,0,-1.6)],.04,8),0x54433a); emit('Bell','metalDark',ball((0,0,-1.68),.16,16),0x54433a)
# lighthouse
def lr(z): return 2.5-.1*z+.35*math.exp(-z*1.6)
prof=[(lr(z),z) for z in np.linspace(-.4,12.4,40)]
o=lathe(prof,48)
emit('Lighthouse','plaster',o,lambda p,n:(hexc(0xd9452f) if int((p[2]+.4)//3.2)%2 else hexc(0xfbf4e6))*(1+.08*nz(p,.9))*(1-.25*step(1.6,-.2,p[2])),uv=.5)
emit('Lighthouse','rock',lathe([(3.3,-.6),(3.25,.12),(3.1,.24),(2.6,.26)],40),stone_col(.4),uv=.5)
for z in(3.0,6.2,9.4): emit('Lighthouse','plaster',lathe([(lr(z)-.05,z-.36),(lr(z)+.09,z-.3),(lr(z)+.09,z-.12),(lr(z)-.05,z-.06)],48),0xf3ead8,uv=.5)
P('Lighthouse','wood',plank((0,-2.62,1.25),(1.2,.18,2.1)),0x2f5d73,uv=.7)
emit('Lighthouse','rock',tube([(-.74,-2.62,.1),(-.74,-2.6,1.9),(-.52,-2.56,2.38),(0,-2.53,2.62),(.52,-2.56,2.38),(.74,-2.6,1.9),(.74,-2.62,.1)],.15,8),0xcfc4ae,uv=.6)
for z in(.7,1.8): emit('Lighthouse','metalDark',box((-.2,-2.73,z),(.72,.03,.08),.01),0x33302f)
emit('Lighthouse','metal',ball((.4,-2.76,1.2),.06,12),0xe0b04a)
for i in range(3): emit('Lighthouse','rock',box((0,-3.0-i*.38,.2-i*.13),(1.9+i*.4,.5,.24),.05),stone_col(.2),uv=.6)
for z,a in((4.9,-90),(8.1,-90),(6.5,30),(6.5,150)):
    M=Matrix.Rotation(math.radians(a),4,'Z'); r=lr(z)
    f=box((0,0,0),(.2,.72,1.0),.06); f.data.transform(M@Matrix.Translation((r,0,z))); emit('Lighthouse','wood',f,wood(0xf6ead2),uv=.7)
    g=box((0,0,0),(.2,.5,.78),.03); g.data.transform(M@Matrix.Translation((r+.03,0,z))); emit('Lighthouse','window',g,0xffffff,ao=False)
    for sz in((.04,.05,.78),(.04,.5,.05)): b=box((0,0,0),sz,.01); b.data.transform(M@Matrix.Translation((r+.14,0,z))); emit('Lighthouse','plain',b,0xf6ead2,ao=False)
emit('Lighthouse','plaster',lathe([(1.25,12.1),(1.6,12.6),(2.15,12.85),(2.2,12.95),(2.2,13.08),(.5,13.1)],40),0x33475e,uv=.5)
rail=[]
for z in(13.45,13.85): rail.append(tube([(math.cos(a)*2.08,math.sin(a)*2.08,z) for a in np.linspace(0,2*math.pi,41)],.03,6,False))
for k in range(20): a=k*math.pi/10; rail.append(tube([(math.cos(a)*2.08,math.sin(a)*2.08,13.0),(math.cos(a)*2.08,math.sin(a)*2.08,13.88)],.025,6))
for k in range(8): a=k*math.pi/4; rail.append(tube([(math.cos(a)*1.22,math.sin(a)*1.22,13.0),(math.cos(a)*1.22,math.sin(a)*1.22,15.3)],.045,6))
emit('Lighthouse','metalDark',join(rail),0x33475e)
emit('Lighthouse','metalRed',lathe([(1.5,15.2),(1.55,15.3),(1.4,15.55),(1.05,15.95),(.55,16.3),(.18,16.45),(.12,16.6),(.2,16.72),(.12,16.86),(.03,16.95),(.02,17.6)],36),0xffffff)
# lamp post
emit('LampPost','metalDark',lathe([(.22,-.2),(.2,.12),(.1,.2),(.06,.4),(.055,1.7),(.12,1.78),(.16,1.8)],14),0x2b3440)
# hilltop board
for s in(-1,1): P('Board','wood',tube([(s*3.05,0,-.6),(s*3.05,0,3.2)],[.17,.15],12),0x6d452c,uv=.7); P('Board','wood',ball((s*3.05,0,3.22),(.2,.2,.12),14),0x6d452c,uv=.7)
for k in range(4): P('Board','wood',plank((random.uniform(-.03,.03),.02,1.32+k*.52),(6.35,.13,.5),b=.03),0xa8713f,uv=.7)
rf=[box((0,s*.36,3.38),(6.9,.9,.09),.03,2,R('X',-s*30)) for s in(-1,1)]; P('Board','wood',join(rf),0x8b3f2b,uv=.7)
# tent
def tent(d,w,h,z=0,sag=.12):
    v=[];f=[];n=12;m=10
    for i in range(m+1):
        y=-d+2*d*i/m
        for k in range(n+1):
            t=k/n*2-1; hh=h*(1-abs(t))-sag*math.sin(math.pi*abs(t))*(1+.5*math.sin(i*1.3))-.1*(1-(y/d)**2); v.append((w*t*(1+.08*abs(t)),y,z+hh))
    for i in range(m):
        for k in range(n): a=i*(n+1)+k; f.append((a,a+1,a+n+2,a+n+1))
    return mesh('tent',v,f)
o=tent(2.1,2.0,2.5); mod(o,'SOLIDIFY',thickness=.05); emit('Tent','cloth',o,lambda p,n:hexc(0xe0573a) if int((p[1]+2.1)/.7)%2 else hexc(0xf6e7cb),uv=1.5)
for y in(1.95,): emit('Tent','cloth',mesh('bk',[(-1.95,y,0),(1.95,y,0),(0,y,2.38)],[(0,1,2)]),0xb8452e,uv=1.5,ao=False); 
emit('Tent','cloth',mesh('bk2',[(-1.95,1.94,0),(1.95,1.94,0),(0,1.94,2.38)],[(2,1,0)]),0x7d2d1f,uv=1.5,ao=False)
for s in(-1,1): emit('Tent','cloth',tube([(s*.25,-2.05,2.0),(s*.95,-2.12,.95),(s*1.75,-2.05,.1)],[.05,.13,.05],8),0xf6e7cb,uv=1.5)
P('Tent','wood',tube([(0,-2.3,2.42),(0,2.3,2.42)],.05,8),0x7a5233); P('Tent','wood',tube([(0,-2.05,0),(0,-2.05,2.55)],.055,8),0x7a5233)
for s,c in((-1,0xf27fae),(1,0xa050c8)): emit('Tent','cloth',box((s*.72,.75,.14),(.8,1.9,.2),.07,3),c,uv=1.5); emit('Tent','cloth',box((s*.72,1.45,.28),(.6,.35,.16),.07,3),0xfaf0dc,uv=1.5)
emit('Tent','cloth',box((0,-.1,.02),(3.2,3.8,.04),0),0x6f9a8e,uv=1.5,ao=False)
# campfire
for k in range(9):
    a=k*2*math.pi/9; q=ball((math.cos(a)*.85,math.sin(a)*.85,.06),(.21,.17,.15),14,rot=Matrix.Rotation(a,4,'Z')); emit('Camp','rock',rough(q,.05,4),stone_col(.1),uv=1)
for k in range(5):
    a=k*2*math.pi/5; P('Camp','wood',tube([(math.cos(a)*.62,math.sin(a)*.62,.04),(math.cos(a)*.04,math.sin(a)*.04,.55)],[.1,.075],10),0x5a3a26,uv=1)
for a in(2.2,4.1): P('Camp','bark',tube([(math.cos(a)*1.7-math.sin(a)*.8,math.sin(a)*1.7+math.cos(a)*.8,.2),(math.cos(a)*1.7+math.sin(a)*.8,math.sin(a)*1.7-math.cos(a)*.8,.2)],.23,14),0xa88a70,uv=.9)

# ---------- things to play with, and animals ----------
cap=lathe([(.01,1.42),(.35,1.4),(.75,1.27),(1.08,1.02),(1.24,.74),(1.22,.62),(1.05,.6),(.6,.7),(.2,.74)],36)
dots=[(random.Random(k).random()*6.28,.25+.75*((k*.618)%1)) for k in range(15)]
def capc(p,n):
    if n[2]<-.2: return hexc(0xf7e6cf)*(.86+.14*math.sin(math.atan2(p[1],p[0])*44))
    for a,r in dots:
        if math.hypot(p[0]-math.cos(a)*r,p[1]-math.sin(a)*r)<.13+.05*((r*7)%1): return hexc(0xfffaf0)
    return hexc(0xe2402f)*(1+.1*nz(p,3))
mod(cap,'SUBSURF',levels=1,render_levels=1); emit('Mushroom','plain',cap,capc,sharp=0)
emit('Mushroom','plain',lathe([(.42,-.2),(.4,.05),(.3,.35),(.28,.6),(.36,.75)],20),0xf6e9d2,sharp=0); emit('Mushroom','plain',lathe([(.31,.5),(.46,.4),(.44,.37),(.3,.42)],20),0xe9d5b5,sharp=0)
bl=ball((0,0,0),.5,48); emit('Ball','gloss',bl,lambda p,n:hexc([0xf0503c,0xfffaf0,0x2f9fd0,0xfffaf0,0xffc52e,0xfffaf0][int((math.atan2(p[1],p[0])+math.pi)/(2*math.pi)*5.999)] if abs(p[2])<.455 else 0xfffaf0),ao=False,sharp=0)
b=blend([ball((0,.05,.24),(.19,.25,.2)),ball((0,.16,.23),(.2,.2,.21)),ball((0,-.2,.42),(.15,.17,.145)),ball((-.05,-.33,.38),(.06,.06,.05)),ball((.05,-.33,.38),(.06,.06,.05)),ball((0,.37,.27),(.08,.08,.08))]+[ball((s*.07,-.1,.66),(.045,.035,.17),rot=R('Y',s*9)) for s in(-1,1)]+[ball((s*.11,-.17,.07),(.055,.1,.06)) for s in(-1,1)]+[ball((s*.15,.12,.07),(.07,.17,.07)) for s in(-1,1)],.018,4,1100)
emit('Bunny','fur',b,lambda p,n:(*(mix(hexc(0xc9a580),hexc(0xfffaf2),max(step(.3,.36,p[1]),step(-.28,-.36,p[1]),step(.12,.05,p[2])))*(1+.12*nz(p,8))),.5*step(.03,.08,math.hypot(abs(p[0])-.125,p[1]+.27,p[2]-.45))),sharp=0)
for s in(-1,1): emit('Bunny','gloss',ball((s*.128,-.275,.45),(.024,.036,.038),12),0x140d0a,ao=False)
emit('Bunny','plain',ball((0,-.39,.41),(.022,.018,.016),8),0xe58a90,ao=False)
b=blend([ball((0,0,.12),(.24,.36,.19)),ball((0,.3,.22),(.1,.16,.09),rot=R('X',30)),ball((0,-.24,.3),(.1,.1,.2)),ball((0,-.27,.5),(.14,.15,.135))]+[ball((s*.2,.06,.18),(.07,.26,.13)) for s in(-1,1)],.02,5,800)
emit('Duck','plain',b,lambda p,n:mix(hexc(0xffd23f),hexc(0xffe9a0),step(.1,-.02,p[2]))*(1-.12*step(.17,.24,abs(p[0]))),sharp=0)
emit('Duck','plain',blend([ball((0,-.44,.47),(.07,.1,.022)),ball((0,-.42,.45),(.06,.08,.02))],.01,3,240),0xf28a1c,ao=False,sharp=0)
for s in(-1,1): emit('Duck','gloss',ball((s*.115,-.345,.545),(.022,.03,.03),10),0x140d0a,ao=False)

# ---------- things to do together ----------
fr=[]
for s_ in(-1,1):
    for q in(-1,1): fr.append(tube([(s_*2.3,q*1.25,-.3),(s_*2.15,0,3.55)],[.13,.1],12))
    fr.append(tube([(s_*2.25,-.72,1.2),(s_*2.25,.72,1.2)],.06,10))
fr.append(tube([(-2.6,0,3.5),(2.6,0,3.5)],.13,14)); P('SwingFrame','wood',join(fr),0xc0563a,uv=.7)
P('SwingSeat','wood',plank((0,0,-2.75),(.85,.36,.07)),0xffc94a,uv=1)
for s_ in(-1,1): emit('SwingSeat','rope',tube([(s_*.38,0,0),(s_*.38,0,-2.78)],.024,7),0xd8bd8a,uv=2)
# pier: 16.5 long, deck top at 0, starts at y=0 and runs toward -y (out to sea)
pk=[plank((random.uniform(-.04,.04),-.28-i*.55,-.06),(3.1,.49,.12),R('Z',random.uniform(-1.5,1.5)),.025) for i in range(30)]; P('Pier','wood',join(pk),0xb08258,uv=.7)
ps=[]
for i in range(6):
    for s_ in(-1,1): ps+=[tube([(s_*1.5,-.6-i*3.1,-4),(s_*1.5,-.6-i*3.1,.42 if i%2==0 else -.1)],.13,12)]
P('Pier','wood',join(ps),0x7a5a40,uv=.7)
for i in(0,2,4):
    for s_ in(-1,1): emit('Pier','rope',tube([(s_*1.5+math.cos(a)*.15,-.6-i*3.1+math.sin(a)*.15,.22+.012*a) for a in np.linspace(0,18,50)],.022,5),0xe6d2a4,uv=2)
P('Pier','wood',tube([(1.05,-13.3,0),(1.05,-13.3,.42)],[.24,.28],16),0x8f6844,uv=1); emit('Pier','cloth',tube([(1.05,-13.3,.33),(1.05,-13.3,.45)],.21,16),0x5fb0c8,uv=2)
# strawberry bed
P('Bed','wood',join([plank((0,q*.62,.13),(3.3,.1,.34)) for q in(-1,1)]+[plank((q*1.62,0,.13),(.1,1.3,.34)) for q in(-1,1)]),0x9a6b43,uv=.8)
so=box((0,0,.14),(3.15,1.18,.2),.05,3); mod(so,'SUBSURF',levels=3,render_levels=3,subdivision_type='SIMPLE'); rough(so,.06,4); mod(so,'DECIMATE',ratio=.1); emit('Bed','rock',so,0x5d3f2b,uv=1)
lf=[]
for k in(-1,0,1):
    for j in range(13):
        a=j*2.4;r=.1+.026*j; q=ball((r+.09,0,.3+.012*(j%5)),(.15,.105,.014),12,rot=R('Y',-22+j*1.5))
        for v in q.data.vertices: v.co.z+=.03*math.cos(v.co.y*38)
        q.data.transform(Matrix.Translation((k*1.02,0,0))@Matrix.Rotation(a,4,'Z')); lf.append(q)
emit('Bed','plain',join(lf),lambda p,n:hexc(0x4f9a3c)*(1+.35*nz(p,5))); 
for k in(-1,0,1): 
    for j in(0,1): emit('Bed','plain',ball((k*1.02+.22*(-1)**j,.28*(-1)**j,.46),(.06,.06,.025),10),0xfffdf5,ao=False)
be=lathe([(.01,-.17),(.05,-.155),(.11,-.08),(.135,.0),(.12,.06),(.06,.085),(.01,.085)],24); mod(be,'SUBSURF',levels=1,render_levels=1)
def bec(p,n):
    a=math.atan2(p[1],p[0]); z=round(p[2]/.05); g=abs(((a/(2*math.pi)*9+.5*(z%2))%1)-.5)<.13 and abs(p[2]/.05-z)<.28
    return hexc(0xffd977) if g else mix(hexc(0xe3202c),hexc(0xff5a48),step(.0,.09,p[2]))
emit('Berry','gloss',be,bec,ao=False,sharp=0)
for j in range(6):
    q=ball((.065,0,.092),(.07,.03,.01),8,rot=R('Y',12)); q.data.transform(Matrix.Rotation(j*math.pi/3,4,'Z')); emit('Berry','plain',q,0x5fae3f,ao=False)
emit('Berry','plain',tube([(0,0,.08),(.01,0,.17)],.012,5),0x5fae3f,ao=False)
# stump table with round picture cards, and two stools
def stump(c,r,h):
    emit('Table','bark',rough(tube([(c[0],c[1],-.2),(c[0],c[1],h*.4),(c[0],c[1],h)],[r*1.18,r*1.0,r*1.02],28),.04,4),0xa88a70,uv=.9)
    top=lathe([(r*1.0,h-.01),(r*.97,h+.03),(.01,h+.035)],32,(c[0],c[1],0)); mod(top,'SUBSURF',levels=2,render_levels=2,subdivision_type='SIMPLE'); mod(top,'DECIMATE',ratio=.2)
    emit('Table','wood',top,lambda p,n:hexc(0xe2bf8c)*(.88+.14*math.sin(math.hypot(p[0]-c[0],p[1]-c[1])*70)),uv=.6)
stump((0,0),.85,.72); stump((-1.45,0),.38,.38); stump((1.45,0),.38,.38)
for x,y,cc in((-.36,.12,0x4aa3d8),(.36,-.1,0xf0603f),(.02,.42,0x58b368)):
    emit('Table','plain',lathe([(.27,.76),(.27,.775),(.01,.776)],24,(x,y,0)),cc,ao=False); emit('Table','plain',lathe([(.235,.776),(.01,.781)],24,(x,y,0)),0xfffaf0,ao=False)
    for k in range(5): a=k*1.257; emit('Table','plain',ball((x+math.cos(a)*.135,y+math.sin(a)*.135,.782),(.042,.042,.006),8),[0xe3202c,0xffc52e,0x2f9fd0,0x58b368,0x9a63c9][k],ao=False)
# chase flag
P('Flag','wood',tube([(0,0,-.3),(0,0,3.1)],[.075,.055],12),0xf6ead2,uv=1); emit('Flag','metal',ball((0,0,3.14),.1,14),0xe0b04a); emit('Flag','rock',lathe([(.42,-.1),(.4,.16),(.3,.24),(.01,.25)],20),stone_col(.3),uv=.8)
v=[];fc=[]
for i in range(15):
    for j in range(9): v.append((.05+i*.1,.09*math.sin(i*.62+j*.12)*(i/14)**.6,2.98-j*.115+(-.04*i/14)))
for i in range(14):
    for j in range(8): a=i*9+j; fc.append((a,a+9,a+10,a+1))
fl=mesh('fl',v,fc); mod(fl,'SOLIDIFY',thickness=.012); emit('Flag','cloth',fl,lambda p,n:hexc(0xfffaf0) if (int(p[0]*5)+int((3.05-p[2])*5))%2 else hexc(0x2f8fbf),uv=2,ao=False)
# rod (held in the paw, points forward and up), bobber, fish
P('Rod','wood',tube([(0,.12,-.1),(0,-.55,.32),(0,-1.25,.86),(0,-1.9,1.5)],[.03,.024,.015,.007],8),0xa8713f,uv=2); emit('Rod','metal',ball((.05,-.12,.03),(.05,.06,.06),12),0xd0d4d8)
bb=ball((0,0,0),.13,20); emit('Bobber','gloss',bb,lambda p,n:hexc(0xf03c30) if p[2]>0 else hexc(0xfffaf4),ao=False,sharp=0); emit('Bobber','plain',tube([(0,0,.1),(0,0,.26)],.014,6),0xf6ead2,ao=False)
fb=ball((0,0,0),(.13,.36,.2),32); tf=[ball((0,.42,s_*.1),(.02,.14,.075),12,rot=R('X',s_*38)) for s_ in(-1,1)]+[ball((0,.02,.2),(.018,.15,.08),12)]
fi=blend([fb]+tf,.016,3,900); emit('Fish','gloss',fi,lambda p,n:mix(mix(hexc(0xf28a2e),hexc(0xfff3dc),step(.03,-.12,p[2])),hexc(0xd8562a),.8*step(.32,.42,p[1])+.6*step(.55,.9,math.sin(p[1]*24))*step(-.02,.08,p[2])),ao=False,sharp=0)
for s_ in(-1,1): emit('Fish','gloss',ball((s_*.095,-.22,.05),(.03,.04,.04),12),0x140d0a,ao=False)

# ---------- inside the tent (floor at 0, back wall at y=3.8, open toward -y where the camera looks in) ----------
TW,TH,TR,TB=5.2,1.7,5.7,3.8          # half width, side wall height, ridge height, back wall
def shell():
    sec=[(-TW,0),(-TW-.06,TH*.5),(-TW,TH)]+[(-TW*(1-k/12),TH+(TR-TH)*k/12-.22*math.sin(math.pi*k/12)) for k in range(1,12)]+[(0,TR)]
    sec=sec+[(-x,z) for x,z in sec[-2::-1]]; ys=np.linspace(TB,-13,57); v=[];f=[]; n=len(sec)
    for i,y in enumerate(ys):
        sag=.07*(1-math.cos(2*math.pi*(y-TB)/2.4))
        for x,z in sec: v.append((x*(1-sag*.12),y,z-sag*(.9 if z>TH+.01 else 0)))
    for i in range(len(ys)-1):
        for k in range(n-1): a=i*n+k; f.append((a,a+1,a+n+1,a+n))
    return mesh('shell',v,f)
def facing(o,p):
    """Turn every face toward the point p."""
    bm=bmesh.new(); bm.from_mesh(o.data)
    for q in bm.faces:
        q.normal_update()
        if q.normal.dot(Vector(p)-q.calc_center_median())<0: q.normal_flip()
    bm.to_mesh(o.data); bm.free(); o.data.update(); return o
cream,coral=hexc(0xfff0d2),hexc(0xf08a6a)
stripe=lambda p,n:(coral if int((p[1]+20)/1.2)%2 else cream)*(1-.18*step(1.2,0,p[2]))
emit('TentRoom','cloth',facing(shell(),(0,-3,1.5)),stripe,uv=.7,ao=False)
o=mesh('back',[(-TW,TB,0),(TW,TB,0),(TW,TB,TH),(0,TB,TR),(-TW,TB,TH)],[(0,1,2,3,4)]); emit('TentRoom','cloth',facing(o,(0,-3,1.5)),0xf6c79c,uv=.7,ao=False)
fl=box((0,-4.6,-.06),(10.6,17,.12),0); emit('TentRoom','cloth',fl,0x6f9a8e,uv=.7,ao=False)
# poles, with rope lashing
P('TentRoom','wood',tube([(0,TB-.1,TR-.16),(0,-13,TR-.16)],.09,10),0x9a6b43,uv=.7)
for s in(-1,1): P('TentRoom','wood',tube([(s*(TW-.12),TB-.14,0),(s*(TW-.12),TB-.14,TH),(s*.05,TB-.14,TR-.12)],.075,10),0x9a6b43,uv=.7)
emit('TentRoom','rope',tube([(math.cos(a)*.13,TB-.2+.012*a,TR-.17+math.sin(a)*.13) for a in np.linspace(0,30,80)],.022,5),0xe6d2a4,uv=2)
# round rug
def rugc(p,n):
    r=math.hypot(p[0]/2.9,(p[1]+1.3)/1.55); a=math.atan2(p[1]+1.3,p[0])
    if r>.93: return hexc(0xfff4dc)
    if r>.8: return hexc(0xe0573a)
    if r>.7: return hexc(0xffc94a)
    if r>.42: return hexc(0x2f8f98) if math.sin(a*12)*.07+.56<r else hexc(0x3faab0)
    return hexc(0xfff4dc) if r>.36 else hexc(0xe0573a)
rg=lathe([(1,0),(1,.035)]+[(1-k/22,.045) for k in range(1,22)]+[(.004,.045)],72); rg.data.transform(Matrix.Translation((0,-1.3,0))@Matrix.Diagonal((2.9,1.55,1,1))); emit('TentRoom','cloth',rg,rugc,uv=2,ao=False)
# two camp beds: wood frame, mattress, pillow, folded blanket at the foot
for s,bc_,b2 in((-1,0xf27fae,0xffd3e2),(1,0xa050c8,0xe0bff0)):
    x=s*1.95; Y=2.15
    P('TentRoom','wood',join([plank((x+q*.86,Y,.33),(.12,2.95,.16)) for q in(-1,1)]+[plank((x,Y+q*1.45,.33),(1.8,.12,.16)) for q in(-1,1)]+[tube([(x+q*.84,Y+w*1.43,0),(x+q*.84,Y+w*1.43,1.05 if w>0 else .55)],.07,10) for q in(-1,1) for w in(-1,1)]),0xb98452,uv=.8)
    P('TentRoom','wood',plank((x,Y+1.45,.82),(1.62,.08,.34)),0xc9955f,uv=.8)
    emit('TentRoom','cloth',box((x,Y,.46),(1.66,2.8,.2),.09,4),0xfffaf0,uv=1.2)
    emit('TentRoom','cloth',box((x,Y,.5),(1.7,2.5,.16),.07,3),bc_,uv=1.2)
    pw=box((x,Y+1.02,.68),(1.2,.6,.24),.11,5); mod(pw,'SUBSURF',levels=1,render_levels=1); emit('TentRoom','cloth',pw,0xfffdf6,uv=1.2)
    emit('TentRoom','cloth',join([box((x,Y-1.05,.63+k*.09),(1.5,.55,.1),.045,3) for k in range(2)]),lambda p,n,a=hexc(bc_),b=hexc(b2):a if int((p[0]+9)/.25)%2 else b,uv=1.2)
# bedside crate with mugs, a plate of marshmallows and a book
P('TentRoom','wood',join([plank((0,TB-.62+q*.33,.14+k*.25),(1.1,.06,.2)) for q in(-1,1) for k in range(3)]+[plank((q*.52,TB-.62,.14+k*.25),(.06,.66,.2)) for q in(-1,1) for k in range(3)]+[plank((0,TB-.62,.8),(1.2,.8,.06))]),0xa8713f,uv=1)
for x,cc in((-.36,0x1f98a5),(.38,0xe0573a)):
    emit('TentRoom','gloss',lathe([(.09,.83),(.105,.85),(.105,1.03),(.09,1.03),(.085,.9),(.01,.9)],20,(x,TB-.8,0)),cc); emit('TentRoom','gloss',tube([(x+.1+.07*math.sin(t),TB-.8,.94+.06*math.cos(t)) for t in np.linspace(0,math.pi,8)],.016,6),cc); emit('TentRoom','plain',lathe([(.088,.99),(.01,.995)],16,(x,TB-.8,0)),0x5a3320,ao=False)
emit('TentRoom','plain',lathe([(.2,.835),(.23,.86),(.01,.85)],24,(0,TB-.55,0)),0xf4ead2)
emit('TentRoom','plain',join([box((math.cos(a)*r,TB-.55+math.sin(a)*r,.9+h),(.09,.09,.08),.03,3) for a,r,h in((0,.1,0),(2,.1,0),(4,.1,0),(1,.02,.07))]),0xfffdf8)
# window with a rolled-up flap, and trees outside (the sky behind it is drawn by the game)
wx,wz,wr=0,2.75,.92
emit('TentWindow','plain',facing(lathe([(wr,0),(.01,.001)],40),(0,0,5)),0xffffff,ao=False)
fr=tube([(wx+math.cos(a)*wr,TB-.05,wz+math.sin(a)*wr) for a in np.linspace(0,2*math.pi,41)],.075,10,False); emit('TentRoom','cloth',fr,0xe0573a,uv=2)
P('TentRoom','wood',join([box((wx,TB-.05,wz),(.05,.05,wr*2),.015),box((wx,TB-.05,wz),(wr*2,.05,.05),.015)]),0xf6ead2)
emit('TentRoom','cloth',tube([(-.95,TB-.14,wz+wr+.1),(.95,TB-.14,wz+wr+.1)],.13,14),0xfff0d2,uv=2)
for s in(-1,1): emit('TentRoom','rope',tube([(s*.6+.0*a,TB-.14+math.cos(a)*.145,wz+wr+.1+math.sin(a)*.145) for a in np.linspace(0,2*math.pi,17)],.02,5,False),0xc9955f,uv=2)
for x,h in((-.62,.62),(-.3,.8),(.42,.72),(.7,.5)):
    emit('TentRoom','plain',mesh('tr',[(x-.17,TB-.065,wz-math.sqrt(max(0,wr*wr-x*x))*.96),(x+.17,TB-.065,wz-math.sqrt(max(0,wr*wr-x*x))*.96),(x,TB-.065,wz-.75+h)],[(0,1,2)]),0x3d7a4c,ao=False)
# treasure map of the island, pinned to the back wall
mx,mz=-2.35,2.05
mp=mesh('mp',[(mx-.75+1.5*i/16,TB-.09-.02*math.sin(i*.7),mz-.5+1.0*j/12) for j in range(13) for i in range(17)],[(j*17+i,j*17+i+1,(j+1)*17+i+1,(j+1)*17+i) for j in range(12) for i in range(16)]); mod(mp,'SUBSURF',levels=2,render_levels=2,subdivision_type='SIMPLE')
def mapc(p,n):
    x,z=(p[0]-mx)/.75,(p[2]-mz)/.5; r=math.hypot(x*.95,z*1.02)+.09*math.sin(3*math.atan2(z,x)+.6)
    if abs(x)>.95 or abs(z)>.93: return hexc(0xc79a5c)
    if abs(z-.12-.1*math.sin(x*3))<.06 and r<.82: return hexc(0x4aa9c4)
    if min(abs((x-.42)-(z+.42)),abs((x-.42)+(z+.42)))<.05 and math.hypot(x-.42,z+.42)<.17: return hexc(0xe3202c)
    if abs(z+.1+.35*x)<.03 and -.55<x<.3 and int((x+2)*12)%2: return hexc(0x7a3b1e)
    return hexc(0x7fb86a) if r<.72 else hexc(0xf3dfae) if r<.82 else hexc(0x9fd6dc)
emit('TentRoom','plain',facing(mp,(mx,-3,mz)),mapc,ao=False,sharp=0)
for x in(-.7,.7): emit('TentRoom','gloss',ball((mx+x,TB-.13,mz+.45),.045,10),0xe3202c,ao=False)
# pennants along the other side of the back wall
emit('TentRoom','rope',tube([(1.35+2.6*t,TB-.1,2.75-.75*t-.22*math.sin(math.pi*t)) for t in np.linspace(0,1,14)],.014,5),0xe6d2a4,uv=2,ao=False)
for k in range(6):
    t=(k+.5)/6; x=1.35+2.6*t; z=2.75-.75*t-.22*math.sin(math.pi*t); emit('TentRoom','cloth',facing(mesh('pn',[(x-.17,TB-.11,z+.04),(x+.17,TB-.11,z-.05),(x,TB-.11,z-.38)],[(0,1,2)]),(x,-3,z)),[0xe0573a,0xffc94a,0x1f98a5][k%3],uv=2,ao=False)
# backpacks by the left wall
for x,y,cc,a in((-4.2,2.95,0x1f98a5,12),(-4.35,1.75,0x9048c0,64)):
    parts=[('cloth',box((0,0,.5),(.72,.42,.9),.13,4),cc,1),('cloth',box((0,-.03,.93),(.76,.5,.26),.1,4),cc,1.25),('cloth',box((0,-.27,.36),(.5,.16,.36),.06,3),cc,.82),('cloth',tube([(-.46,0,1.17),(.46,0,1.17)],.14,16),0xe9cf9a,1)]+[('leather',box((s*.2,-.36,.62),(.06,.03,.4),.01),0x7a4a2a,1) for s in(-1,1)]
    for m,q,c,k in parts: q.data.transform(Matrix.Translation((x,y,0))@R('Z',a)); emit('TentRoom',m,q,lambda p,n,c=hexc(c)*k:c,uv=2)
# guitar on its own, to pick up; origin at its foot, strings toward -y
for m,q,c in[('gloss',blend([ball((0,0,.42),(.42,.12,.4)),ball((0,0,.98),(.31,.12,.3))],.025,4,1400),0xe0913f),('gloss',lathe([(.13,0),(.01,.01)],24),0x2a1610),('wood',box((0,-.06,1.6),(.12,.08,1.1),.02),0x5a3a26),('wood',box((0,-.05,2.22),(.2,.07,.28),.03),0x5a3a26),('wood',box((0,-.15,.3),(.3,.05,.06),.01),0x5a3a26)]:
    if c==0x2a1610: q.data.transform(Matrix.Translation((0,-.125,.82))@R('X',90))
    emit('Guitar',m,q,c)
for k in range(4): q=tube([(-.045+k*.03,-.17,.3),(-.04+k*.027,-.115,2.2)],.006,4); emit('Guitar','plain',q,0xfff6dd,ao=False)
# camp stove with a kettle on a low box
P('TentRoom','wood',join([plank((4.15,1.55,.13+k*.22),(.9,.8,.19)) for k in range(2)]),0x9a6b43,uv=1)
emit('TentRoom','metalDark',lathe([(.3,.48),(.3,.6),(.22,.62),(.2,.68),(.01,.68)],24,(4.15,1.55,0)),0x3f6f5a)
emit('TentRoom','gloss',lathe([(.24,.7),(.29,.76),(.27,.95),(.15,1.07),(.05,1.09),(.045,1.14),(.01,1.16)],28,(4.15,1.55,0)),0xffc94a)
emit('TentRoom','gloss',tube([(3.93,1.5,.86),(3.78,1.46,.95),(3.72,1.44,1.05)],[.06,.045,.035],10),0xffc94a); emit('TentRoom','metalDark',tube([(4.15+.25*math.cos(a),1.55,1.0+.3*math.sin(a)) for a in np.linspace(.35,math.pi-.35,14)],.02,6),0x2b2320)
# cooler box, boots and a torch
emit('TentRoom','gloss',box((-4.25,.3,.3),(.95,.7,.58),.07,3),0x3f8fc8); emit('TentRoom','gloss',box((-4.25,.3,.64),(1.0,.75,.14),.05,3),0xfffaf0); emit('TentRoom','plain',tube([(-4.65,-.07,.48),(-4.55,-.14,.62),(-3.95,-.14,.62),(-3.85,-.07,.48)],.025,6),0xfffaf0)
for k in(0,1): emit('TentRoom','leather',blend([box((-4.45+k*.36,-.62,.27),(.24,.28,.5),.07,3),box((-4.45+k*.36,-.78,.12),(.25,.5,.22),.09,3)],.025,3,700),0xb5713a,uv=2); emit('TentRoom','plain',box((-4.45+k*.36,-.78,.03),(.28,.55,.06),.02),0x3a2a22)
emit('TentRoom','gloss',tube([(-.45,TB-.5,.88),(-.45,TB-.28,.88)],[.05,.05],12),0xe0573a); emit('TentRoom','metal',tube([(-.45,TB-.62,.88),(-.45,TB-.5,.88)],[.075,.05],14),0xd0d4d8)
# lantern: hangs from its ring at 0
emit('TentLantern','rope',tube([(0,0,.95),(0,0,-.02)],.018,6),0xd8bd8a,uv=2,ao=False)
emit('TentLantern','metalDark',tube([(math.cos(a)*.27,0,-.32+math.sin(a)*.3) for a in np.linspace(0,math.pi,15)],.018,6),0x2f4f4a)
emit('TentLantern','metalDark',lathe([(.05,-.12),(.11,-.17),(.29,-.27),(.29,-.32),(.2,-.33)],24),0x2f6f6a); emit('TentLantern','metalDark',lathe([(.2,-.78),(.29,-.79),(.29,-.87),(.24,-.9),(.01,-.9)],24),0x2f6f6a)
emit('TentLantern','window',lathe([(.18,-.33),(.225,-.45),(.225,-.66),(.18,-.78)],24),0xffffff,ao=False)
for k in range(4): a=k*math.pi/2+.4; emit('TentLantern','metalDark',tube([(math.cos(a)*.24,math.sin(a)*.24,-.32),(math.cos(a)*.24,math.sin(a)*.24,-.8)],.013,5),0x2f6f6a,ao=False)
# string of little lights down both sides of the roof
bp=[]
for s in(-1,1):
    pt=lambda t:(s*(2.75-.15*math.sin(t*9)),TB-.35-6.6*t,3.42-.2*abs(math.sin(t*math.pi*5)))
    emit('TentRoom','plain',tube([pt(t) for t in np.linspace(0,1,60)],.012,5),0x4a4038,ao=False)
    for k in range(11): x,y,z=pt((k+.5)/11); bp.append(ball((x,y,z-.075),(.055,.055,.08),10))
emit('TentBulbs','window',join(bp),0xffffff,ao=False)
# blanket pulled over someone asleep, in white so that the game can tint it; origin at the bed's middle on the floor
bl=box((0,-.6,.86),(1.62,1.65,.66),.27,6); mod(bl,'SUBSURF',levels=1,render_levels=1,subdivision_type='SIMPLE')
for v in bl.data.vertices:
    k=max(0,min(1,(v.co.z-.6)/.55)); t=(v.co.y+1.42)/1.64; v.co.z+=k*(-.16+.5*t)*(1-.35*(v.co.x/.81)**2)
    if v.co.z<.72: v.co.x*=1.06
    v.co.z+=.03*math.sin(v.co.x*5+v.co.y*3)
emit('TentQuilt','cloth',bl,lambda p,n:hexc(0xffffff) if (int((p[0]+9)/.3)+int((p[1]+9)/.3))%2 else hexc(0xd8d8d8),uv=1.2)
emit('TentQuilt','cloth',tube([(-.78,.16,1.12),(-.5,.19,1.37),(0,.2,1.5),(.5,.19,1.37),(.78,.16,1.12)],.09,10),0xffffff,uv=1.2)
# girls wear a pink flower and long lashes, boys a blue cap; in the head's own space
for K,(ex,ey,ez),fp,(cx,cz,cr) in(('Cat',(.175,-.352,.055),(.2,-.27,.34),(0,.42,.21)),('Dog',(.165,-.345,.075),(.2,-.2,.405),(0,.42,.26))):
    F=Matrix.Translation(fp)@R('Y',26)@R('X',36 if K=='Dog' else 52)
    def put_on(m,q,c): q.data.transform(F); emit(K+'Girl',m,q,c,ao=False,sharp=0)
    for k in range(5):
        q=ball((.1,0,.012),(.088,.07,.026),16,rot=R('Y',-16)); q.data.transform(Matrix.Rotation(k*2*math.pi/5,4,'Z')); put_on('plain',q,0xff7fb2)
    put_on('plain',ball((0,0,.03),(.052,.052,.034),16),0xffd23f)
    for s in(-1,1): put_on('plain',ball((s*.13,.09,-.02),(.075,.036,.012),12,rot=R('Z',s*35)),0x5fae3f)
    for s in(-1,1):
        for d in(28,54,80):
            c,n=math.cos(math.radians(d)),math.sin(math.radians(d)); emit(K+'Girl','plain',tube([(s*(ex+.088*c),ey-.035,ez+.1*n),(s*(ex+.115*c),ey-.075,ez+.128*n),(s*(ex+.15*c),ey-.09,ez+.172*n)],[.011,.009,.003],6),0x1c100b,ao=False)
    C=Matrix.Translation((cx,-.07,cz))@R('X',6)
    dome=ball((0,0,0),(cr,cr*1.02,cr*.86),32); dome.data.transform(C); emit(K+'Boy','cloth',dome,lambda p,n:hexc(0x2f7fe0) if int((math.atan2(p[1]+.05,p[0])+math.pi)/(2*math.pi)*5.999)%2 else hexc(0x4a9af0),uv=3,ao=False,sharp=0)
    brim=ball((0,-cr*1.3,.0),(cr*.9,cr*.85,.03),24); brim.data.transform(C); emit(K+'Boy','cloth',brim,0xffc93f,uv=3,ao=False,sharp=0)
    q=ball((0,0,cr*.86),(.035,.035,.025),12); q.data.transform(C); emit(K+'Boy','plain',q,0xffc93f,ao=False)
# closed eyelids, placed in the head's own space
for K,(ex,ey,ez),cc in(('Cat',(.175,-.352,.055),0xe8a35a),('Dog',(.165,-.345,.075),0xd9b98a)):
    for s in(-1,1):
        emit(K+'Lids','plain',ball((s*ex,ey+.004,ez),(.102,.082,.115),20,rot=R('Z',s*-16)),cc,ao=False,sharp=0)
        emit(K+'Lids','plain',tube([(s*ex+.085*math.cos(a),ey-.078+.03*abs(math.cos(a)),ez-.005+.045*math.sin(a)) for a in np.linspace(math.pi,2*math.pi,11)],.011,6),0x2a1610,ao=False)

# ---------- textures (tileable) ----------
def fbm(n,f0,oct=5,ax=(1,1),seed=0):
    g=np.random.RandomState(seed); out=np.zeros((n,n)); amp=1;tot=0
    for o in range(oct):
        fx,fy=int(f0*ax[0]*2**o),int(f0*ax[1]*2**o)
        if max(fx,fy)>n//2:break
        G=g.rand(max(1,fy),max(1,fx)); y=np.arange(n)/n*G.shape[0]; x=np.arange(n)/n*G.shape[1]; yi=y.astype(int);xi=x.astype(int); ty=y-yi;tx=x-xi; ty=ty*ty*(3-2*ty);tx=tx*tx*(3-2*tx)
        a=G[yi][:,xi];b=G[yi][:,(xi+1)%G.shape[1]];c=G[(yi+1)%G.shape[0]][:,xi];d=G[(yi+1)%G.shape[0]][:,(xi+1)%G.shape[1]]
        out+=amp*((a*(1-tx)+b*tx)*(1-ty)[:,None]+(c*(1-tx)+d*tx)*ty[:,None]); tot+=amp; amp*=.55
    out/=tot; return (out-out.min())/(out.max()-out.min())
TEX={}
def save(name,img,q=82,fmt='WEBP'):
    b=io.BytesIO(); img.save(b,fmt,quality=q); TEX[name]='data:image/webp;base64,'+base64.b64encode(b.getvalue()).decode()
def ramp(h,stops):
    xs=[s[0] for s in stops]; cs=np.array([hexc(s[1]) for s in stops]); return np.stack([np.interp(h,xs,cs[:,i]) for i in range(3)],-1)
def pair(name,h,colr,strength,q=80):
    save(name,Image.fromarray((np.clip(colr,0,1)*255).astype('u1')),q)
    dx=(np.roll(h,-1,1)-np.roll(h,1,1))*strength; dy=(np.roll(h,-1,0)-np.roll(h,1,0))*strength; l=np.sqrt(dx*dx+dy*dy+1); save(name+'N',Image.fromarray((np.stack([-dx/l*.5+.5,dy/l*.5+.5,1/l*.5+.5],-1)*255).astype('u1')),85)
n=512
g=fbm(n,6,6,seed=1); 
def strokes(n,cnt,L,seed):
    rs=random.Random(seed); im=Image.new('L',(n,n),90); d=ImageDraw.Draw(im)
    for _ in range(cnt):
        x,y=rs.random()*n,rs.random()*n;a=rs.gauss(-1.57,.7);l=L*rs.uniform(.5,1.2);v=int(rs.uniform(40,255))
        for ox in(-n,0,n):
            for oy in(-n,0,n): d.line([x+ox,y+oy,x+ox+math.cos(a)*l,y+oy+math.sin(a)*l],fill=v,width=2)
    return np.asarray(im.filter(ImageFilter.GaussianBlur(.6)))/255.
h=strokes(n,9000,26,2)*.75+g*.25; pair('ground',h,ramp(h,[(0,0x35591f),(.45,0x5b8a32),(.8,0x86ad49),(1,0xaec765)]),4)
s=fbm(n,24,5,seed=3); y=np.arange(n)/n; rip=.5+.5*np.sin(2*np.pi*(y[:,None]*14+1.1*fbm(n,3,3,seed=4))); h=.35*rip+.65*s; pair('sand',h,ramp(h,[(0,0xd2b27c),(.5,0xe6cb98),(1,0xf6e4bd)]),2.2)
h=fbm(n,8,6,seed=5); peb=np.zeros((n,n)); im=Image.new('L',(n,n),0); d=ImageDraw.Draw(im); rs=random.Random(6)
for _ in range(420):
    x,yy,r=rs.random()*n,rs.random()*n,rs.uniform(3,11);v=int(rs.uniform(120,255))
    for ox in(-n,0,n):
        for oy in(-n,0,n): d.ellipse([x+ox-r,yy+oy-r*.75,x+ox+r,yy+oy+r*.75],fill=v)
peb=np.asarray(im.filter(ImageFilter.GaussianBlur(1.4)))/255.; pc=ramp(h,[(0,0x97703f),(.5,0xbb9057),(1,0xd8b27a)]); pair('dirt',h*.4+peb*.6,pc*(1-peb[...,None]*.55)+ramp(peb,[(0,0x8f8370),(1,0xd9cbb2)])*peb[...,None]*.55,4)
h=1-np.abs(fbm(n,5,6,seed=7)*2-1); h=h*.6+fbm(n,20,4,seed=8)*.4; pair('rock',h,ramp(h,[(0,0x8a8a8a),(.5,0xc9c9c9),(1,0xffffff)]),6)
h=1-np.abs(fbm(n,9,5,(2,.25),seed=9)*2-1); h=h**1.5*.75+fbm(n,20,4,seed=10)*.25; pair('bark',h,ramp(h,[(0,0x4c3a2e),(.4,0x9a7c64),(1,0xe6d3bf)]),7)
w=fbm(n,4,5,(.5,8),seed=11); w2=fbm(n,8,5,(.5,12),seed=12); h=w*.5+w2*.5; pair('wood',h,ramp(h,[(0,0x8e8277),(.5,0xd6ccc0),(1,0xffffff)]),4)
h=fbm(n,10,6,seed=13); pair('plaster',h,ramp(h,[(0,0xdedede),(1,0xffffff)]),2)
yy,xx=np.mgrid[0:256,0:256]; h=.5+.25*np.sin(xx*2*np.pi/8)*np.sign(np.sin(yy*2*np.pi/16))+.25*np.sin(yy*2*np.pi/8); h=h*.8+fbm(256,16,3,seed=14)*.2; pair('cloth',h,ramp(h,[(0,0xc8c8c8),(1,0xffffff)]),1.6)
wv=fbm(256,4,5,seed=15)*.6+fbm(256,9,4,seed=16)*.4; h=wv; dx=(np.roll(h,-1,1)-np.roll(h,1,1))*7; dy=(np.roll(h,-1,0)-np.roll(h,1,0))*7; l=np.sqrt(dx*dx+dy*dy+1); save('waterN',Image.fromarray((np.stack([-dx/l*.5+.5,dy/l*.5+.5,1/l*.5+.5],-1)*255).astype('u1')),88)
def sprig(kind):
    S=1024; im=Image.new('RGBA',(S,S),(150,170,110,0) if kind=='leaf' else (60,110,70,0)); d=ImageDraw.Draw(im); rs=random.Random(21)
    if kind=='leaf':
        for k in range(74):
            r=S*.4*math.sqrt(rs.random()); a=rs.random()*6.283; cx,cy=S/2+r*math.cos(a),S/2+r*math.sin(a); th=a+rs.gauss(0,.7); L=rs.uniform(80,118); W=L*.36; v=rs.uniform(.62,1)
            pts=[]; 
            for t in np.linspace(0,1,14): pts.append((t*L-L/2,W*math.sin(math.pi*t**.8)))
            for t in np.linspace(1,0,14): pts.append((t*L-L/2,-W*math.sin(math.pi*t**.8)))
            ro=lambda x,y:(cx+x*math.cos(th)-y*math.sin(th),cy+x*math.sin(th)+y*math.cos(th))
            c=int(255*v); d.polygon([ro(*p) for p in pts],fill=(c,c,int(c*.93),255)); half=pts[:14]+[(L/2,0),(-L/2,0)]; e=int(c*.88); d.polygon([ro(*p) for p in half],fill=(e,e,int(e*.93),255)); d.line([ro(-L/2,0),ro(L/2,0)],fill=(int(c*.7),)*3+(255,),width=4)
    else:
        def needles(x0,y0,x1,y1,ln,cnt):
            for k in range(cnt):
                t=k/cnt; x,y=mix(x0,x1,t),mix(y0,y1,t); a=math.atan2(y1-y0,x1-x0)
                for s in(-1,1):
                    b=a+s*rs.uniform(.55,.95); q=ln*rs.uniform(.75,1.1)*(1-.45*t); v=int(rs.uniform(130,255)); d.line([x,y,x+math.cos(b)*q,y+math.sin(b)*q],fill=(v,v,int(v*.95),255),width=7)
            d.line([x0,y0,x1,y1],fill=(120,95,70,255),width=9)
        needles(S/2,S,S/2,60,120,60)
        for k in range(9):
            t=k/9; y=S*.93-t*S*.78; L=S*.44*(1-t*.72)
            for s in(-1,1): needles(S/2,y,S/2+s*L*.88,y-L*.55,84,int(34*(1-t*.5)))
    a=np.asarray(im.resize((512,512),Image.LANCZOS)); save(kind,Image.fromarray(a),85)
sprig('leaf'); sprig('needle')
json_={'models':MODELS,'tex':TEX}
open(os.path.join(ROOT,'assets.js'),'w').write('// Built by blender/build_assets.py. Do not edit by hand.\nwindow.ASSETS='+json.dumps(json_,separators=(',',':'))+';\n')
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(HERE,'island_assets.blend'),compress=True)
tot=0
for k,v in MODELS.items():
    t=sum(len(base64.b64decode(p['i']))//(2 if p['nv']<65536 else 4)//3 for p in v); tot+=t; print('M',k,t,sorted({p['m'] for p in v}))
print('M total',tot,'bytes',os.path.getsize(os.path.join(ROOT,'assets.js')),'tex',{k:len(v)//1000 for k,v in TEX.items()})
