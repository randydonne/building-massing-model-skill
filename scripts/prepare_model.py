from pathlib import Path
import argparse,json,math
from shapely.geometry import Polygon,Point,box
from shapely.affinity import rotate
from shapely.geometry.polygon import orient
from shapely.ops import unary_union
def coords(p):
 q=Polygon([(round(x,5),round(y,5)) for x,y in p.simplify(.001,preserve_topology=True).exterior.coords]).buffer(0)
 return list(orient(q,1).exterior.coords)[:-1]
def items(g):return [g] if g.geom_type=='Polygon' else [x for x in getattr(g,'geoms',[]) if x.geom_type=='Polygon' and x.area>.01]
def pack_rect(poly,ang,ratio,maxh,minh,ex=[]):
 # Fit text rectangles wholly inside the roof; all labels coplanar and disjoint.
 p=rotate(poly,-ang,origin=(0,0));obs=unary_union([rotate(x,-ang,origin=(0,0)) for x in ex]);free=p.difference(obs.buffer(.4)) if ex else p
 for h in [maxh-i*.2 for i in range(int((maxh-minh)/.2)+1)]:
  w=h*ratio;x0,y0,x1,y1=free.bounds;c=free.centroid;cands=[]
  for ix in range(26):
   for iy in range(26):
    x=x0+(x1-x0)*ix/25;y=y0+(y1-y0)*iy/25;r=box(x-w/2-.12,y-h/2-.12,x+w/2+.12,y+h/2+.12)
    if free.covers(r):cands.append((Point(x,y).distance(c),x,y,r))
  if cands:
   _,x,y,r=min(cands,key=lambda t:t[0]);pt=rotate(Point(x,y),ang,origin=(0,0));return {'center':[pt.x,pt.y],'size':h,'angle':ang},rotate(r,ang,origin=(0,0))
 raise ValueError('Cannot fit roof label')

def prepare(d):
 for b in d['buildings']:
  b.setdefault('common_zones',[])
  if b.get('partition_review',{}).get('status') not in ['user_confirmed','source_verified','inferred_disclosed']:
   raise ValueError(b['id']+': partition_review status required before build')
  n=b['planning_floors'];heights=b.get('floor_heights_m') or [b['typical_floor_height_m']]*(n-1)+[b['top_floor_height_m']]
  if len(heights)!=n or any(h<=0 for h in heights):raise ValueError('Invalid floor heights')
  z=[0]
  for h in heights:z.append(round(z[-1]+h,6))
  b['floor_elevations_m']=z;b['height_m']=z[-1];a=b.get('roof_rotation_deg',0);b['roof_rotation_deg']=a
  p=Polygon(b['footprint']);ex=[];b['center']=[p.centroid.x,p.centroid.y]
  for u in b['units']:
   u['footprint']=coords(Polygon(u['footprint']));q=Polygon(u['footprint']);angle=u.get('label_angle',a)
   lay,rect=pack_rect(q,angle,1.95,4.8,2.0);u['roof_label']=lay;u['center']=lay['center'];ex.append(rect);edges={};u['external_edges']=[];v=u['footprint']
   for v0,v1 in zip(v,v[1:]+v[:1]):
    dx=v1[0]-v0[0];dy=v1[1]-v0[1];length=math.hypot(dx,dy)
    if length<.03 or p.boundary.distance(Point((v0[0]+v1[0])/2,(v0[1]+v1[1])/2))>.02:continue
    normal=[dy/length,-dx/length];u['external_edges'].append({'edge':[v0,v1],'normal':normal})
    if length<4.5:continue
    k=round(math.atan2(normal[1],normal[0])/(math.pi/2))%4
    if k not in edges or length>edges[k]['length']:edges[k]={'edge':[v0,v1],'normal':normal,'length':length}
   u['floor_label_edges']=list(edges.values())
  b['unit_boundary_lines']=[]
  for i,u in enumerate(b['units']):
   for v in b['units'][i+1:]:
    g=Polygon(u['footprint']).boundary.intersection(Polygon(v['footprint']).boundary)
    for line in ([g] if g.geom_type=='LineString' else getattr(g,'geoms',[])):
     if line.geom_type=='LineString' and line.length>.05:b['unit_boundary_lines'].append(list(line.coords))
  b['roof_number'],_=pack_rect(p,a,2.8,2.8,1.6,ex)
 d.setdefault('gardens',[]);d.setdefault('amenities',[]);d.setdefault('notes',[]);d.setdefault('landscape',{})
 for key in ['paths','trees','beds','benches','pergolas','water','roof_gardens']:d['landscape'].setdefault(key,[])
 return d
if __name__=='__main__':
 parser=argparse.ArgumentParser();parser.add_argument('input');parser.add_argument('output');a=parser.parse_args()
 d=prepare(json.loads(Path(a.input).read_text()));Path(a.output).write_text(json.dumps(d,ensure_ascii=False,indent=2));print(a.output)
