"""Projection of measured openings, porches and approaches onto an existing OSM building."""
import math

import numpy as np
import shapely
from shapely.geometry import Point, Polygon

from . import iconic as ic, layers, props, streets

STONE = np.array([.82, .75, .6])
GLASS = np.array([.08, .15, .2])
IRON = np.array([.04, .05, .055])
WOOD = np.array([.16, .052, .021])
GOLD = np.array([.88, .58, .18])


class Context:
    """Build once per scene, only when a temple requests an approach."""
    def __init__(self, features, rules, hf, area):
        self.hf, self.area = hf, area
        self.items = [f for f in features if f.kind in ("road", "barrier", "building", "building_part",
                                                       "ground", "park", "water", "rail", "tree")]
        self.tree = shapely.STRtree([f.geom for f in self.items])
        self.rules = rules

    def space(self, poly):
        hard, paths, landscape = [], [], []
        for i in self.tree.query(poly, predicate="dwithin", distance=25):
            f = self.items[i]
            if f.kind == "road":
                way = streets.classify_way(f, self.rules)
                if way is None or f.tags.get("bridge") == "yes":
                    continue
                path = f.geom.buffer(way.width/2 + .12)
                (paths if way.kind == "path" else hard).append(path)
            elif f.kind in ("building", "building_part"):
                if not f.geom.buffer(.25).covers(poly):
                    hard.append(f.geom.buffer(.12))
            elif f.kind in ("rail", "barrier", "water", "tree"):
                hard.append(f.geom.buffer({"rail": 3, "tree": .6}.get(f.kind, .18)))
            elif f.tags.get("amenity") == "parking":
                hard.append(f.geom)
            elif f.kind == "park" or f.tags.get("landuse") in ("grass", "flowerbed"):
                landscape.append(f.geom)
        return (self.area.difference(shapely.union_all(hard + landscape)),
                shapely.union_all(paths), shapely.union_all(landscape))


def _prop(mesh, model, pos, along, z):
    frame = np.array([[*along, 0], [-along[1], along[0], 0], [0, 0, 1]])
    for name, part in model.items():
        if name == "cards" or part.empty:
            continue
        xyz, normals, uv, colors, indices = part.arrays()
        tint = [.26, .45, .15] if name == "leaves" else [1, 1, 1]
        mesh.add(xyz@frame + [*pos, z], normals@frame, indices, uv, colors*tint)


class Wall:
    def __init__(self, pieces, row, ref):
        self.p = pieces
        _, _, self.length, self.mid, self.out, self.axis = row
        self.ref = ref

    def at(self, x, d):
        return self.mid + self.axis*x + self.out*d

    def box(self, x, d, width, depth, bottom, top, colour, solid=False):
        if top <= bottom or min(width, depth) <= 0:
            return
        layers.add_oriented_box(self.p.solid if solid else self.p.trim, self.at(x,d), self.axis,
                                width/2, depth/2, self.ref+bottom, self.ref+top, colour, bottom=True)

    def radial(self, x, z, r, clock):
        """Spokes and clock marks live in the actual wall plane."""
        c = self.at(x, .11)
        for d, radius, color in ((0, r+.15, STONE), (.04, r, IRON if clock else GLASS)):
            ic.disc(self.p.trim, c+self.out*d, self.out, self.axis, self.ref+z, radius, color, 24)
        for angle in np.arange(12)*math.pi/6:
            co, si = math.cos(angle), math.sin(angle)
            vertices = [[*self.at(x+r*(u*co-v*si),.25), self.ref+z+r*(u*si+v*co)]
                        for u,v in ((.74 if clock else .1,-.032),(.95,-.032),(.95,.032),(.74 if clock else .1,.032))]
            ic.quad(self.p.trim, vertices, GOLD if clock else STONE)
        if clock:
            self.box(x,.27,.048,.035,z,z+r*.65,GOLD)
            self.box(x+r*.2,.27,r*.46,.035,z-.026,z+.026,GOLD)
        else:
            ic.disc(self.p.trim,c+self.out*.1,self.out,self.axis,self.ref+z,r*.2,STONE,12)
        self.p.count("temple_clocks" if clock else "rose_windows")

    def arch(self, x, w, low, high, role, depth=.16):
        """Raised arch ring with intrados, recessed glazing or timber leaves and side jambs."""
        door = role == "door"
        thick = min(w*.105, .24 if door else .15)
        rise = min((high-low)*.45, w*{"segment":.18, "lancet":.86}.get(role,.5))
        spring = high-rise
        paint = STONE
        back = .045
        for s in (-1,1):
            self.box(x+s*(w+thick)/2, depth/2,thick,depth,low,spring,paint)
            if door:
                self.box(x+s*(w+thick)/2,depth/2,thick+.16,depth+.16,spring-.15,spring+.04,paint)
        def arc(t,r,d):
            y = (1-abs(math.cos(t)))**.72 if role == "lancet" else math.sin(t)
            return [*self.at(x+(w*.5+r)*math.cos(t),d), self.ref+spring+(rise+r)*y]
        for a,b in zip(np.arange(10)*math.pi/10,np.arange(1,11)*math.pi/10):
            ic.quad(self.p.trim,[arc(a,0,depth),arc(a,thick,depth),arc(b,thick,depth),arc(b,0,depth)],paint)
            ic.quad(self.p.trim,[arc(a,0,back),arc(a,0,depth),arc(b,0,depth),arc(b,0,back)],paint*.65,True)
            ic.quad(self.p.trim,[arc(a,0,back),arc(b,0,back),
                                 [*self.at(x+w*.5*math.cos(b),back),self.ref+spring-.02],
                                 [*self.at(x+w*.5*math.cos(a),back),self.ref+spring-.02]],IRON if door else GLASS)
        left, right = self.at(x-w/2,back), self.at(x+w/2,back)
        ic.quad(self.p.trim if door else self.p.glass,
                [[*left,self.ref+low],[*right,self.ref+low],[*right,self.ref+spring],[*left,self.ref+spring]],
                IRON if door else GLASS)
        if door:
            for s in (-1,1):
                h = min(spring-low, 3)
                self.box(x+s*w*.21,.08,w*.407,.06,low,low+h,WOOD)
                for z in (.24,.72):
                    self.box(x+s*w*.21,.12,w*.31,.04,low+h*(z-.18),low+h*(z+.18),WOOD*.63)
                self.box(x+s*.08,.155,.044,.04,low+h*.42,low+h*.53,GOLD)
            self.p.count("portals")
        else:
            self.box(x,.12,w+.36,.31,low-.11,low,STONE)
            for u in (-.26,0,.26) if w>1.6 else (0,):
                self.box(x+w*u,.081,.045,.055,low,spring+rise*(1-abs(2*u))*.96,IRON)
            for z in np.linspace(low,spring,5)[1:]:
                self.box(x,.085,w,.04,z-.019,z+.019,IRON)
            self.p.count("temple_windows")


def _paving(wall, area, hf, depth, half):
    # Keep joints in the close-range mesh and clip all courses to actual site obstacles.
    for j in range(math.ceil(depth/.94)):
        y = j*.94
        for i in range(math.ceil(half*2/1.35)):
            x = -half+i*1.35
            tile = Polygon([wall.at(u,v) for u,v in ((x,y),(x,y+.929),(x+1.338,y+.929),(x+1.338,y))])
            for patch in layers.polygons_of(tile.intersection(area)):
                if patch.area < .025:
                    continue
                xy, idx = layers.triangulate(patch)
                z = hf.sample(xy[:,0],xy[:,1])+.062
                wall.p.trim.add(np.column_stack([xy,z]),[0,0,1],idx,None,
                                np.array([.41,.38,.34])*(.94+.025*((i*17+j*7)%5)))
                wall.p.count("court_pavers")


def approach(wall, poly, tags, marks, context, details):
    """Return supported step height and available projection. Never assume an empty parcel."""
    if context is None:
        return 0, .13
    free, paths, _ = context.space(poly)
    m = wall.length/2
    mode = tags.get("mapgen:forecourt")
    half = min(m, 10)
    depth = {"court": 10, "garden": 7, "apron": 3}.get(mode, 2)
    def strip(x,w,lo,hi):
        return Polygon([wall.at(u,v) for u,v in ((x-w,lo),(x+w,lo),(x+w,hi),(x-w,hi))])
    court = strip(0,half,0,depth).intersection(free).difference(poly)
    connected = [g for g in layers.polygons_of(court) if g.distance(Point(wall.mid)) < .25 or g.distance(poly) < .05]
    court = shapely.union_all(connected)
    clear = free.difference(paths)
    if details and mode and court.area > 1:
        _paving(wall,court,context.hf,depth,half)
    def ground(c):
        return float(context.hf.sample(*c))
    if details and tags.get("mapgen:benches") == "yes":
        for sign in (-1,1):
            spot = wall.at(sign*m*.74,.74)
            if clear.covers(strip(sign*m*.74,.94,.35,1.13)):
                _prop(wall.p.trim,props.bench(),spot,wall.axis,ground(spot)+.065)
                wall.p.count("court_benches")
    if details:
        for j,(role,u,v,a,b) in enumerate(marks):
            if role != "cypress":
                continue
            x = (u+v-1)*m
            for distance in (1.5,2.5,3.5,4.5):
                spot = wall.at(x,distance)
                bed = Point(spot).buffer(.67)
                if clear.covers(bed) and not poly.intersects(bed):
                    z = ground(spot)
                    _prop(wall.p.trim,props.tree_cypress(j*2+1,min(9,5.6*(b-a))),spot,wall.axis,z+.13)
                    ic.lathe(wall.p.trim,spot,z-.15,[(0,.64),(.42,.64)],10,STONE)
                    ic.lathe(wall.p.trim,spot,z+.275,[(0,.56),(.02,.56)],10,[.14,.12,.055])
                    wall.p.count("court_cypresses")
                    break
    reach = next((d for d in (1.4,1,.6,.3) if clear.covers(strip(0,half,.01,d))), .13)
    steps = int(tags.get("mapgen:steps","0")) if tags.get("mapgen:steps") in ("1","2","3","4","5") else 0
    wide = half*.96 if tags.get("mapgen:porch")=="arcade" else min(half*.64,2.65)
    rise = 0
    if steps:
        for d in (reach, .35, .12):
            pad = strip(0,wide,.01,d+steps*.32)
            if not clear.covers(pad):
                continue
            levels = [ground(np.asarray(v))-wall.ref for v in pad.exterior.coords]
            if max(levels)-min(levels)>.25 or abs(max(levels))>.35:
                continue
            rise = max(.08,max(levels)+.055)+steps*.155
            for j in range(steps):
                run = d+(steps-j)*.32
                wall.box(0,run/2,wide*2,run,min(levels)-.14,rise-(steps-1-j)*.155,STONE*(.67+j*.05),True)
            wall.p.count("temple_steps",steps)
            reach = d
            break
    return rise, reach


def crowns(wall, poly, marks, eave, top, cap, colour, tags, muslim, context):
    towers = [r for r in marks if r[0]=="tower"]
    tips = [r for r in marks if r[0]=="finial"]
    h = layers.parse_length(tags.get("tower:height"))
    if not (h and top-wall.ref+2 < h <= 300) or len(tips)!=len(towers):
        return
    for (_,u,v,a,b),tip in zip(towers[:2],tips):
        half = min(5, (v-u)*wall.length/2)
        if half < .48:
            continue
        offset = np.clip((u+v-1)*wall.length/2,-wall.length/2+half+.05,wall.length/2-half-.05)
        shoulder = wall.ref+np.clip(h*b/tip[4], top-wall.ref+1, h-1.6)
        z = wall.ref+h
        p = wall.p
        if muslim:
            spot = wall.at(offset, -half)
            if context:
                free,paths,_ = context.space(poly)
                for d in (2.7,1.6):
                    target = wall.at((u+v-1)*wall.length/2,d)
                    if free.difference(paths).covers(Point(target).buffer(half)):
                        spot = target
                        break
            ic.lathe(p.solid,spot,wall.ref-.28,[(0,half*.83),(shoulder-wall.ref+.28,half*.83)],8,colour)
            ic.lathe(p.solid,spot,shoulder,[(0,half),(1,half),(z-shoulder,.02)],10,cap)
            p.count("minarets")
        else:
            centre = wall.at(offset,-half)
            footprint = ic.square(centre,wall.axis,half)
            if not poly.buffer(.02).covers(footprint):
                continue
            p.towers.append((footprint,eave,shoulder))
            ic.flat_cap(p.solid,footprint,shoulder,cap)
            for level in [eave+.25,shoulder-.1]:
                ic.ledge(p.trim,footprint,level,.16,.24,STONE)
            ic.openings(p.trim,footprint,shoulder-min(half*1.75,shoulder-eave-.45),shoulder-.55,ic.DARK,per_side=2)
            shaft = z-shoulder-1.5
            if shaft > 1:
                ic.lathe(p.solid,centre,shoulder,[(0,half),(.55*shaft,half*.58),(.75*shaft,half*.58),
                                               (.77*shaft,half*.68),(shaft,.02)],8,cap)
                ic.cross(p.metal,centre,z-1.5,1.5,IRON,wall.axis)
                for s in (-1,1):
                    for t in (-1,1):
                        q = centre+(s*wall.axis+t*wall.out)*(half-.28)
                        ic.lathe(p.trim,q,shoulder,[(0,.29),(1.65,.02)],5,cap)
            p.count("bell_towers")


def frontage(wall, marks, tags, height, rise, reach, colour, cap):
    """Opening measurements on the photographed plane. Fittings and depths are estimates."""
    length = wall.length
    porch = tags.get("mapgen:porch")
    doors = [(u,v) for role,u,v,a,b in marks if role=="door"]
    for role,u,v,a,b in marks:
        x, width = (u+v-1)*length/2, (v-u)*length
        low,high = max(0,a)*height, min(b,1)*height
        if role in ("tower","finial","cypress") or width < .24 or high-low < .3 or not 0<=u<v<=1:
            continue
        if role in ("clock","rose"):
            wall.radial(x,(high+low)*.5,min(width,high-low)*.5,role=="clock")
        elif role=="door":
            if high < rise+.9:
                continue
            wall.arch(x,width,rise,high,role,reach)
            if porch=="pediment":
                wall.box(x,.3,width+.85,.62,high-.15,high+.13,STONE)
                ic.arch_opening(wall.p.trim,wall.at(x,.21),wall.out,wall.axis,wall.ref+high-.03,
                                width+.35,width*.39,STONE)
                wall.box(x,.68,.07,1.36,high+.06,high+.13,IRON)
                ic.lathe(wall.p.trim,wall.at(x,1.3),wall.ref+high-.67,
                         [(0,.04),(.11,.17),(.54,.21),(.69,.025)],6,IRON)
        else:
            wall.arch(x,width,low,high,role)
    if porch in ("arcade","loggia") and doors:
        tint = colour if porch=="arcade" else [.42,.132,.06]
        edge = .5 if porch=="arcade" else .36
        for left,right in zip([.5-edge]+[v for u,v in doors], [u for u,v in doors]+[.5+edge]):
            if right-left > .022:
                x = ((left+right)/2-.5)*length
                w = (right-left)*length-.12
                wall.box(x,reach*.46,w,reach*.92,0,height*.47,tint,True)
                wall.box(x,reach*.47,w+.05,reach*.95,0,height*.065,cap if porch=="arcade" else STONE)
        if porch=="arcade":
            wall.box(0,reach*.43,length*2*edge,.86*reach,height*.47,height*.49,STONE)
        if porch=="loggia":
            wall.box(0,.01,length*.72,.024,0,height*.83,tint)
            wall.box(0,reach*.5,length*.75,reach,height*.81,height*.86,STONE,True)
    if porch=="arcade":
        for x in (-.49,-.325,-.175,.175,.325,.49):
            wall.box(x*length,.14,.35,.34,0,height,colour)
            ic.lathe(wall.p.trim,wall.at(x*length,.1),wall.ref+height,[(0,.32),(1.8,.03)],6,cap)
    wall.p.count("surveyed_fronts")


def returns(p, rows, ref, height, tags, colour, cap, clear):
    """Extrapolate secondary elevations only on unobstructed edges."""
    style = tags.get("mapgen:porch")
    for row in rows[:9]:
        wall = Wall(p,row,ref)
        length = wall.length
        if style=="pediment":
            for y in (.38,.87):
                wall.box(0,.08,length,.2,height*y,height*y+.16,STONE)
        wall.box(0,.085,length,.22,height-.23,height,cap if style=="loggia" else STONE)
        if row is rows[0] or length < 4:
            continue
        count = min(9,max(1,round(length/5.2)))
        for j in range(count):
            x = length*((j+.5)/count-.5)
            if clear is not None and not clear.covers(Point(wall.at(x,.3))):
                continue
            if style=="pediment":
                wall.arch(x,1.65,height*.15,height*.32,"segment")
                wall.arch(x,1.75,height*.46,height*.81,"arched")
            elif style=="arcade":
                wall.arch(x,1.55,height*.58,height*.88,"arched")
                wall.arch(x,1.35,height*.17,height*.39,"arched")
                wall.box(x,.31,length/count,.65,height*.47,height*.49,cap)
                wall.box(x-length/count*.44,.21,.33,.46,0,height*.46,colour)
            elif style=="loggia" and row[4]@rows[0][4]<.45:
                wall.box(x,.04,.95,.11,height*.48,height*.71,GLASS)
                wall.box(x,.1,1,.16,height*.46,height*.48,STONE)
            p.count("estimated_side_bays")
