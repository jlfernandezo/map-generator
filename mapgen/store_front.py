"""Observation-driven retail elevations in local wall coordinates."""
import math
import itertools
from shapely.geometry import Point,Polygon
import numpy as np
from . import layers
from .iconic import quad
from .supermarkets import facing_wall

DARK=np.array([.032,.046,.058])
ALLOY=np.array([.36,.4,.43])
IVORY=np.array([.84,.79,.70])


def observation(poly,tags):
    if not tags.get('mapgen:store:source'):return None
    angle=layers.parse_length(tags.get("mapgen:store:front"))
    if angle is None:return None
    return facing_wall(poly,angle)


def number(tags,key,default):
    value=layers.parse_length(tags.get("mapgen:store:"+key))
    return value if value is not None and math.isfinite(value) else default


def frontage(p,info,tags,poly,ref,eave,hf,free,night):
    wall=observation(poly,tags)
    if not wall:return None
    a,u,n,length=wall
    mid=a+u*length/2
    if not free(*(mid+n*.25)):return None
    trim=p.trim
    glass=p.glass if night else trim

    def at(x,d):
        return mid+u*x+n*d
    def xyz(x,d,z):
        return [*at(x,d),ground+z]
    def tone(key,default):
        col=layers.parse_colour(tags.get("mapgen:store:"+key))
        return default if col is None else col

    centre=(min(.9,max(.1,number(tags,"door",.5)))-.5)*length
    source=tags["mapgen:store:source"]
    mapped=[row for row in info["accesses"] if row["mapped"] and row["source"] in ("yes","main","shop")]
    same=[np.array(row["xy"])-mid for row in mapped if abs((np.array(row["xy"])-mid)@n)<.3 and abs((np.array(row["xy"])-mid)@u)<length/2]
    if same:centre=float(same[0]@u)
    ground=float(hf.sample(*at(centre,.45)))
    h=eave-ground
    if h<3.4:return None
    lean=np.clip(number(tags,"lean",0),0,1.6)
    cap=float(np.clip(number(tags,"canopy",3.5),2.9,h-.42))
    peak=min(5.,max(0.,number(tags,"gable",0)))
    tower=min(19.,max(0.,number(tags,"lantern",0)))
    width=length-.42 if lean or peak else min(17.,length-.42)
    shift=0 if lean or peak else np.clip(centre,-(length-width)/2,(length-width)/2)
    left,right=shift-width/2,shift+width/2
    depth=min(4.,1.6+lean*1.65)
    if not all(free(*at(x,depth)) and not poly.contains(Point(at(x,depth))) for x in (left,shift,right)):
        depth=.65
        lean=min(lean,.38)
    back=tone('wall',IVORY)
    accent=tone("accent",DARK)
    tint=tone("glass",np.array([.1,.16,.23]))
    def block(x,d,w,b,z,height,c,mesh=trim):
        layers.add_oriented_box(mesh,at(x,d),u,w/2,b/2,ground+z,ground+z+height,c,bottom=True)
    def pane(x0,x1,z0,z1,d0,d1,c,mesh=trim):
        quad(mesh,[xyz(x0,d0,z0),xyz(x1,d0,z0),xyz(x1,d1,z1),xyz(x0,d1,z1)],c,True)
    def face(x0,x1,z0,z1,d,c,mesh=trim):
        pane(x0,x1,z0,z1,d,d,c,mesh)
    # Inclined curtain wall, mullions, transoms, contrasting internal bands.
    sill=.47 if lean else .16
    top=cap-(1.02 if lean else .23)
    count=max(3,min(20,round(width/1.85)))
    xs=np.linspace(left,right,count+1)
    pane(left,right,-.36,top,.08,.08+lean,DARK)
    for i,(x,y) in enumerate(itertools.pairwise(xs)):
        for low,high,factor in ((sill,top*.43,.66),(top*.43,top*.86,1.06),(top*.86,top-.06,.55)):
            pane(x+.045,y-.045,low+.025,high-.025,.12+lean*low/top,.12+lean*high/top,
                 tint*factor*(1+.13*math.sin(i*3.8))+np.array([.013,.025,.046]),glass)
    for x in xs:
        pane(x-.03,x+.03,0,top,.15,.15+lean,ALLOY if lean else DARK)
    # The shop name is still drawn from the shared sign atlas.
    sign_z=cap-.79 if lean else cap+.32
    sign_d=lean+.19
    sign_x=shift
    sign_w=min(width*.58,7 if lean else 5)
    if lean:
        face(left,right,top,cap,lean+.10,DARK)
        for z in np.arange(top+.05,cap,.17):
            face(left,right,z,z+.036,lean+.13,ALLOY)
    if peak:
        # A projecting gabled entrance wing. Clip the ridge to the mapped shell.
        apex=h+peak
        outline=[xyz(left,.19,cap),xyz(right,.19,cap),xyz(right,.19,h),xyz(shift,.19,apex),xyz(left,.19,h)]
        p.solid.add(outline,[*n,0],[0,1,2,0,2,3,0,3,4],None,back)
        roof=tone("roof",DARK)
        for side in (-1,1):
            x=shift+side*width/2
            run=min(10,width*.55)
            while run>.5 and not poly.covers(Polygon([at(x,0),at(shift,0),at(shift,-run),at(x,-run)]).buffer(-.1)):
                run-=.5
            quad(p.solid,[xyz(shift,.42,apex),xyz(x,.42,h),xyz(x,-run,h),xyz(shift,-run,apex)],roof,True)
            for i in range(1,9):
                f=i/9
                xx=shift+(x-shift)*f
                zz=apex-peak*f+.015
                quad(trim,[xyz(xx,.42,zz),xyz(xx+.05,.42,zz),xyz(xx+.05,-run,zz),xyz(xx,-run,zz)],DARK,True)
        sign_z=h+.48
        sign_d=.26
        block(0,.22,sign_w+.3,.09,sign_z-.14,sign_w*.19+.3,accent)
        if tags.get("mapgen:store:solar")=="yes":
            for row in range(5):
                for col in range(-9,10):
                    x=col*1.85
                    d=-11-row*1.24
                    points=[at(x+dx,d+dy) for dx,dy in ((-.88,.56),(.88,.56),(.88,-.56),(-.88,-.56))]
                    if poly.contains(Polygon(points)):
                        quad(trim,[[*pt,eave+(.14 if j<2 else .4)] for j,pt in enumerate(points)],np.array([.036,.071,.113]),True)
                        p.count("retail_panels")
    if tower>h:
        # Tapered glazed lantern and exposed steel rafters.
        x=left+width*.14
        w=min(width*.14,4.8)
        for side in (-1,1):
            lo=x+side*w*.5
            hi=x+side*w*.27
            quad(p.solid,[xyz(lo,.25,h-.2),xyz(hi,.25,tower),xyz(hi,-2,tower),xyz(lo,-3,h-.2)],ALLOY,True)
            quad(trim,[xyz(lo-.085,.32,h-.2),xyz(lo+.085,.32,h-.2),xyz(hi+.085,.32,tower+.8),xyz(hi-.085,.32,tower+.8)],DARK,True)
        for i in range(5):
            z0=h+(tower-h)*i/5
            z1=z0+(tower-h)/5-.09
            w0=w*(.5-.046*i)
            w1=w0-.046*w
            quad(glass,[xyz(x-w0,.28,z0),xyz(x+w0,.28,z0),xyz(x+w1,.28,z1),xyz(x-w1,.28,z1)],np.array([.49,.64,.67]),True)
        block(x,-.85,w*.55,2.4,tower,.12,ALLOY,p.solid)
        for xx in np.linspace(left,left+width*.27,9):
            block(xx,depth*.58,.09,depth*1.13,cap+.18,.13,DARK)
    # Projecting soffit, downlights and the pair of sliding doors.
    block(shift,depth/2,width,depth,cap,.19,ALLOY if lean else IVORY,p.solid)
    block(shift,depth,width,.1,cap-.07,.18,DARK if lean else back)
    for x in np.linspace(left+.6,right-.6,max(2,int(width/3))):
        block(x,depth*.66,.53,.18,cap-.055,.052,IVORY,glass)
    if tags.get("mapgen:store:piers")=="round":
        for x in (left+.36,right-.36):
            layers.add_cylinder(p.solid,at(x,depth-.23),.185,ground-.65,ground+cap,IVORY,12)
    if not mapped or same:
        door_w=min(3.35,width*.42)
        centre=np.clip(centre,left+door_w/2,right-door_w/2)
        block(centre,.22,door_w+.36,.26,-.24,2.97,DARK)
        for side in (-1,1):
            x=centre+side*door_w/4
            face(x-door_w*.235,x+door_w*.235,-.05,2.27,.38,tint*.54,glass)
            face(x-door_w*.235,x+door_w*.235,.98,1.07,.4,IVORY)
            block(x,.42,door_w*.38,.06,2.38,.28,accent)
            for index in range(3):
                px=centre+side*(door_w*.5+.49)
                face(px-.31,px+.31,.4+index*.63,.99+index*.63,.25,(accent,IVORY,accent)[index])
        if not mapped:
            info["accesses"]=[r for r in info["accesses"] if r["source"] in ("loading","service")]
            info["accesses"].insert(0,{"xy":at(centre,0).round(3).tolist(),"source":"photo_estimate","mapped":False,"facing":round(float(np.degrees(np.arctan2(*n))%360),1)})
            p.count("entrances")
    info.update(reference=source,estimated_canopy_m=round(cap,2),front_length_m=round(float(length),2))
    return at(sign_x,sign_d),u,n,sign_w,ground+sign_z
