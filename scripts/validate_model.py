"""Validate a local building model parameter JSON; does not modify any model or app."""
import argparse,json,math,sys

def validate(d):
 errors=[];warnings=[];colors={};ids=set();parcels={p['id']:p for p in d.get('parcels',[])}
 try:
  from shapely.geometry import Polygon
  from shapely.ops import unary_union
 except ImportError:
  Polygon=None;warnings.append('Shapely unavailable: polygon coverage and containment checks skipped')
 for b in d.get('buildings',[]):
  bid=b.get('id','?')
  if bid in ids:errors.append(f'{bid}: duplicate id')
  ids.add(bid)
  z=b.get('floor_elevations_m',[]);nf=b.get('planning_floors',0)
  if not isinstance(nf,int) or nf<=0:errors.append(f'{bid}: invalid floor count');continue
  if len(z)!=nf+1 or not z or abs(z[0])>1e-6 or any(not isinstance(v,(int,float)) or not math.isfinite(v) for v in z):errors.append(f'{bid}: invalid elevation array')
  elif any(y<=x for x,y in zip(z,z[1:])) or abs(z[-1]-b.get('height_m',-1))>1e-5:errors.append(f'{bid}: non-increasing elevations or height mismatch')
  for u in b.get('units',[]):
   area=str(u.get('area','待核'));c=u.get('color')
   if area in colors and c!=colors[area]:errors.append(f'{bid}: inconsistent color for {area}')
   colors[area]=c
   if area=='待核':warnings.append(f'{bid}: unit area unresolved')
  if Polygon:
   try:
    p=Polygon(b['footprint'])
    if not p.is_valid or p.area<=0:errors.append(f'{bid}: invalid footprint');continue
    us=[Polygon(u['footprint']) for u in b.get('units',[])]+[Polygon(u['footprint']) for u in b.get('common_zones',[])]
    if not us:errors.append(f'{bid}: no area zones');continue
    union=unary_union(us)
    if p.symmetric_difference(union).area>0.05 or sum(u.area for u in us)-union.area>0.05:errors.append(f'{bid}: area zones overlap or fail coverage')
    land=parcels.get(b.get('parcel'))
    if land and p.difference(Polygon(land['boundary']).buffer(.1)).area>.05:errors.append(f'{bid}: outside parcel')
   except (ValueError,KeyError,TypeError) as e:errors.append(f'{bid}: polygon check failed: {e}')
 if not ids:errors.append('No buildings')
 return {'ok':not errors,'buildings':len(ids),'errors':errors,'warnings':warnings}

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('model_json');a=p.parse_args()
 with open(a.model_json,encoding='utf-8') as f:d=json.load(f)
 r=validate(d);print(json.dumps(r,ensure_ascii=False,indent=2));sys.exit(0 if r['ok'] else 1)
