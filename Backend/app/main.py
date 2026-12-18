import os, json, uuid, hashlib, secrets, asyncio, random
from datetime import datetime, timedelta, timezone
from contextlib import asynccontextmanager
from typing import Optional

import jwt
from fastapi import FastAPI, HTTPException, Depends, Header, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, Column, String, Float, Integer, Boolean, DateTime, Text
from sqlalchemy.orm import declarative_base, sessionmaker, Session

DATABASE_URL=os.getenv('DATABASE_URL','sqlite:///./data/yantrakavach.db')
os.makedirs('data',exist_ok=True)
engine=create_engine(DATABASE_URL,connect_args={'check_same_thread':False} if DATABASE_URL.startswith('sqlite') else {})
SessionLocal=sessionmaker(bind=engine,autoflush=False,autocommit=False)
Base=declarative_base()
JWT_SECRET=os.getenv('JWT_SECRET','change-this-secret-before-production-please-32chars')
JWT_ALG='HS256'; JWT_MINUTES=720

class User(Base):
 __tablename__='users'; id=Column(String,primary_key=True); name=Column(String); email=Column(String,unique=True,index=True); password_hash=Column(String); role=Column(String)
class Machine(Base):
 __tablename__='machines'; id=Column(String,primary_key=True); name=Column(String); type=Column(String,default='Industrial Machine'); location=Column(String,default='Plant Floor'); status=Column(String,default='healthy'); health=Column(Float,default=100); temperature=Column(Float,default=45); vibration=Column(Float,default=1); current=Column(Float,default=5); voltage=Column(Float,default=415); sound=Column(Float,default=60); rpm=Column(Float,default=1450); power=Column(Float,default=0); readings_json=Column(Text,default='{}'); target_json=Column(Text,default='{}'); updated_at=Column(DateTime,default=datetime.utcnow)
class Sensor(Base):
 __tablename__='sensors'; id=Column(String,primary_key=True); machine_id=Column(String,index=True); name=Column(String); parameter=Column(String); unit=Column(String); state=Column(String,default='offline'); value=Column(Float,default=0)
class Alert(Base):
 __tablename__='alerts'; id=Column(String,primary_key=True); machine_id=Column(String); title=Column(String); message=Column(Text); severity=Column(String,default='warning'); status=Column(String,default='open'); assigned_to=Column(String,nullable=True); created_at=Column(DateTime,default=datetime.utcnow); acknowledged_at=Column(DateTime,nullable=True)
class Maintenance(Base):
 __tablename__='maintenance'; id=Column(String,primary_key=True); machine_id=Column(String); title=Column(String); description=Column(Text,default=''); priority=Column(String,default='medium'); status=Column(String,default='scheduled'); assigned_to=Column(String,default=''); due_date=Column(String,default='')
class Threshold(Base):
 __tablename__='thresholds'; parameter=Column(String,primary_key=True); warn=Column(Float); crit=Column(Float); unit=Column(String,default='')
class Device(Base):
 __tablename__='devices'; id=Column(String,primary_key=True); device_id=Column(String,unique=True); machine_id=Column(String); label=Column(String); key_hash=Column(String); last_seen=Column(DateTime,nullable=True); active=Column(Boolean,default=True)
class IngestLog(Base):
 __tablename__='ingest_logs'; seq=Column(Integer,primary_key=True,autoincrement=True); received_at=Column(DateTime,default=datetime.utcnow); device_id=Column(String); machine_id=Column(String); ok=Column(Boolean); status=Column(Integer); message=Column(String); raw=Column(Text)
Base.metadata.create_all(engine)

def db():
 s=SessionLocal()
 try: yield s
 finally: s.close()
def now(): return datetime.now(timezone.utc).replace(tzinfo=None)
def uid(): return str(uuid.uuid4())
def hashpw(p): return hashlib.sha256(p.encode()).hexdigest()
def user_dict(u): return {'id':u.id,'name':u.name,'email':u.email,'role':u.role}
def current_user(authorization:Optional[str]=Header(None),s:Session=Depends(db)):
 if not authorization or not authorization.lower().startswith('bearer '): raise HTTPException(401,'Missing bearer token')
 try: data=jwt.decode(authorization.split(' ',1)[1],JWT_SECRET,algorithms=[JWT_ALG]); u=s.get(User,data['sub'])
 except Exception: u=None
 if not u: raise HTTPException(401,'Invalid or expired token')
 return u
def manager(u=Depends(current_user)):
 if u.role not in ('Admin','Maintenance Manager'): raise HTTPException(403,'Insufficient role')
 return u
def machine_out(m):
 d={c.name:getattr(m,c.name) for c in m.__table__.columns if c.name not in ('readings_json','target_json')}
 d['readings']=json.loads(m.readings_json or '{}'); d['targets']=json.loads(m.target_json or '{}'); return d
def seed():
 s=SessionLocal()
 try:
  if not s.query(User).first():
   pw=hashpw(os.getenv('DEMO_PASSWORD','demo123'))
   for email,name,role in [('admin@yantrakavach.in','Administrator','Admin'),('manager@yantrakavach.in','Maintenance Manager','Maintenance Manager'),('operator@yantrakavach.in','Plant Operator','Operator')]: s.add(User(id=uid(),name=name,email=email,password_hash=pw,role=role))
  if not s.query(Machine).first():
   for i in range(1,25):
    mid=f'{i:02d}'; m=Machine(id=mid,name=f'Industrial Machine {i:02d}',type=['CNC Machine','Motor','Pump','Compressor'][ (i-1)%4 ],location=f'Production Zone {((i-1)//6)+1}',temperature=round(42+(i%8)*1.7,1),vibration=round(.7+(i%5)*.32,2),current=round(4+(i%6)*.7,1),voltage=415,sound=round(55+(i%7)*2,1),health=96-(i%5)*4)
    m.readings_json=json.dumps({'temperature':m.temperature,'vibration':m.vibration,'current':m.current,'voltage':m.voltage,'sound':m.sound}); s.add(m)
    for p,v,u in [('temperature',m.temperature,'°C'),('vibration',m.vibration,'mm/s'),('current',m.current,'A'),('voltage',m.voltage,'V'),('sound',m.sound,'dB')]: s.add(Sensor(id=uid(),machine_id=mid,name=p.title(),parameter=p,unit=u,value=v,state='offline'))
  # Ensure the ESP32 target machine exists even when the database already has demo machines.
  if not s.get(Machine, 'YK-MOTOR-001'):
   m=Machine(id='YK-MOTOR-001',name='Yantra Kavach Motor 001',type='Motor',location='Production Floor',temperature=0,vibration=0,current=0,voltage=0,sound=0,health=100)
   m.readings_json=json.dumps({}); s.add(m)
   for p,u in [('temperature','raw'),('vibration','m/s²'),('current','A'),('voltage','V'),('sound','raw')]:
    s.add(Sensor(id=uid(),machine_id=m.id,name=p.title(),parameter=p,unit=u,value=0,state='offline'))
  if not s.query(Threshold).first():
   for p,w,c,u in [('temperature',70,85,'°C'),('vibration',4.5,7,'mm/s'),('current',12,16,'A'),('voltage',10,15,'% deviation'),('sound',85,100,'dB')]: s.add(Threshold(parameter=p,warn=w,crit=c,unit=u))
  s.commit()
 finally:s.close()

@asynccontextmanager
async def lifespan(app):
 seed(); task=asyncio.create_task(simulator()) if os.getenv('SIMULATION_ENABLED','false').lower()=='true' else None
 yield
 if task: task.cancel()
app=FastAPI(title='Yantra Kavach API',version='1.0.0',lifespan=lifespan)
origins=os.getenv('CORS_ORIGINS','http://localhost:5173,http://127.0.0.1:5173').split(',')
app.add_middleware(CORSMiddleware,allow_origins=origins,allow_credentials=True,allow_methods=['*'],allow_headers=['*'])

async def simulator():
 while True:
  await asyncio.sleep(1.5); s=SessionLocal()
  try:
   for m in s.query(Machine).all():
    d=s.query(Device).filter_by(machine_id=m.id,active=True).first()
    if d and d.last_seen and (now()-d.last_seen).total_seconds()<int(os.getenv('DEVICE_TIMEOUT_SECONDS','60')): continue
    m.temperature=round(max(25,min(100,m.temperature+random.uniform(-.35,.45))),2); m.vibration=round(max(.2,min(9,m.vibration+random.uniform(-.06,.08))),2); m.current=round(max(1,min(20,m.current+random.uniform(-.12,.15))),2); m.sound=round(max(35,min(110,m.sound+random.uniform(-.3,.4))),2)
    m.readings_json=json.dumps({'temperature':m.temperature,'vibration':m.vibration,'current':m.current,'voltage':m.voltage,'sound':m.sound}); m.updated_at=now()
    for p,v in [('temperature',m.temperature),('vibration',m.vibration),('current',m.current),('voltage',m.voltage),('sound',m.sound)]:
     sensor=s.query(Sensor).filter_by(machine_id=m.id,parameter=p).first()
     if sensor: sensor.value=v
   s.commit()
  except: s.rollback()
  finally:s.close()

@app.get('/')
def root(): return {'service':'Yantra Kavach API','status':'running','docs':'/docs'}
@app.get('/health')
def health(): return {'status':'healthy'}
@app.post('/api/auth/login')
def login(body:dict,s:Session=Depends(db)):
 u=s.query(User).filter_by(email=body.get('email','').lower()).first()
 if not u or u.password_hash!=hashpw(body.get('password','')): raise HTTPException(401,'Invalid email or password')
 token=jwt.encode({'sub':u.id,'exp':datetime.utcnow()+timedelta(minutes=JWT_MINUTES)},JWT_SECRET,algorithm=JWT_ALG)
 return {'token':token,'user':user_dict(u)}
@app.get('/api/auth/me')
def me(u=Depends(current_user)): return user_dict(u)
@app.get('/api/machines')
def machines(s:Session=Depends(db)): return [machine_out(m) for m in s.query(Machine).all()]
@app.get('/api/machines/{mid}')
def machine(mid:str,s:Session=Depends(db)):
 m=s.get(Machine,mid)
 if not m: raise HTTPException(404,'Machine not found')
 return machine_out(m)
@app.post('/api/machines/{mid}/fault')
def fault(mid:str,u=Depends(manager),s:Session=Depends(db)):
 m=s.get(Machine,mid)
 if not m: raise HTTPException(404,'Machine not found')
 m.temperature=92;m.vibration=8;m.health=22;m.status='critical';s.add(Alert(id=uid(),machine_id=mid,title='Simulated machine fault',message='Demo fault triggered',severity='critical'));s.commit();return machine_out(m)
@app.post('/api/machines/{mid}/fault/reset')
def reset_fault(mid:str,u=Depends(manager),s:Session=Depends(db)):
 m=s.get(Machine,mid)
 if not m: raise HTTPException(404,'Machine not found')
 m.temperature=48;m.vibration=1.2;m.health=95;m.status='healthy';s.commit();return machine_out(m)
@app.get('/api/sensors')
def sensors(s:Session=Depends(db)): return [{c.name:getattr(x,c.name) for c in x.__table__.columns} for x in s.query(Sensor).all()]
@app.get('/api/alerts')
def alerts(s:Session=Depends(db)): return [{c.name:getattr(x,c.name) for c in x.__table__.columns} for x in s.query(Alert).order_by(Alert.created_at.desc()).all()]
@app.post('/api/alerts/{aid}/acknowledge')
def ack(aid:str,u=Depends(current_user),s:Session=Depends(db)):
 a=s.get(Alert,aid)
 if not a: raise HTTPException(404,'Alert not found')
 a.status='acknowledged';a.acknowledged_at=now();s.commit();return {'success':True}
@app.post('/api/alerts/{aid}/resolve')
def resolve(aid:str,u=Depends(manager),s:Session=Depends(db)):
 a=s.get(Alert,aid)
 if not a: raise HTTPException(404,'Alert not found')
 a.status='resolved';s.commit();return {'success':True}
@app.post('/api/alerts/{aid}/assign')
def assign(aid:str,body:dict,u=Depends(manager),s:Session=Depends(db)):
 a=s.get(Alert,aid)
 if not a: raise HTTPException(404,'Alert not found')
 a.assigned_to=body.get('assignedTo') or body.get('assigned_to');s.commit();return {'success':True}
@app.get('/api/maintenance')
def maintenance(s:Session=Depends(db)): return [{c.name:getattr(x,c.name) for c in x.__table__.columns} for x in s.query(Maintenance).all()]
@app.post('/api/maintenance')
def create_maintenance(body:dict,u=Depends(manager),s:Session=Depends(db)):
 x=Maintenance(id=uid(),machine_id=body.get('machineId') or body.get('machine_id'),title=body.get('title','Maintenance task'),description=body.get('description',''),priority=body.get('priority','medium'),status='scheduled',assigned_to=body.get('assignedTo',''),due_date=body.get('dueDate',''));s.add(x);s.commit();return {'id':x.id,'machineId':x.machine_id,'title':x.title,'description':x.description,'priority':x.priority,'status':x.status,'assignedTo':x.assigned_to,'dueDate':x.due_date}
@app.get('/api/settings/thresholds')
def get_thresholds(s:Session=Depends(db)): return {x.parameter:{'warn':x.warn,'crit':x.crit,'unit':x.unit} for x in s.query(Threshold).all()}
@app.put('/api/settings/thresholds')
def put_thresholds(body:dict,u=Depends(manager),s:Session=Depends(db)):
 for p,v in body.items():
  x=s.get(Threshold,p)
  if x: x.warn=float(v.get('warn',x.warn));x.crit=float(v.get('crit',x.crit))
  else: s.add(Threshold(parameter=p,warn=float(v['warn']),crit=float(v['crit']),unit=v.get('unit','')))
 s.commit();return get_thresholds(s)
@app.get('/api/predictions')
def predictions(s:Session=Depends(db)):
 out=[]
 for m in s.query(Machine).all():
  reasons=[]; score=100
  for p in ['temperature','vibration','current','sound']:
   v=getattr(m,p);t=s.get(Threshold,p)
   if t and v>=t.warn: reasons.append(p);score-=min(30,(v-t.warn+1)*3)
  out.append({'machineId':m.id,'machineName':m.name,'healthScore':max(0,round(score)),'status':'critical' if score<50 else 'warning' if score<75 else 'healthy','reasons':reasons,'what':'Potential equipment degradation' if reasons else 'No significant risk detected','where':m.location,'why':', '.join(reasons) if reasons else 'All monitored parameters within limits','impact':'Unplanned downtime risk' if reasons else 'Normal operation','action':'Inspect machine and schedule maintenance' if reasons else 'Continue routine monitoring'})
 return out
@app.get('/api/analytics')
def analytics(range:str='7D',s:Session=Depends(db)):
 ms=s.query(Machine).all(); return {'range':range,'totalMachines':len(ms),'healthy':sum(m.health>=75 for m in ms),'warning':sum(50<=m.health<75 for m in ms),'critical':sum(m.health<50 for m in ms),'averageHealth':round(sum(m.health for m in ms)/len(ms),1) if ms else 0,'series':[],'oee':0,'mtbf':0,'mttr':0,'energy':0}
@app.get('/api/devices')
def devices(u=Depends(manager),s:Session=Depends(db)):
 return [{'id':d.id,'deviceId':d.device_id,'machineId':d.machine_id,'label':d.label,'online':bool(d.last_seen and (now()-d.last_seen).total_seconds()<60),'lastSeen':d.last_seen.isoformat() if d.last_seen else None} for d in s.query(Device).filter_by(active=True).all()]
@app.post('/api/devices')
def provision(body:dict,u=Depends(manager),s:Session=Depends(db)):
 mid=str(body.get('machineId') or body.get('machine_id'));did=body.get('deviceId') or body.get('device_id')
 if not s.get(Machine,mid): raise HTTPException(404,'Machine not found')
 if s.query(Device).filter_by(device_id=did).first(): raise HTTPException(409,'Device ID already exists')
 key=secrets.token_urlsafe(32);d=Device(id=uid(),device_id=did,machine_id=mid,label=body.get('label',''),key_hash=hashlib.sha256(key.encode()).hexdigest());s.add(d);s.commit();return {'id':d.id,'deviceId':did,'machineId':mid,'apiKey':key}
@app.delete('/api/devices/{did}')
def revoke(did:str,u=Depends(manager),s:Session=Depends(db)):
 d=s.get(Device,did) or s.query(Device).filter_by(device_id=did).first()
 if not d: raise HTTPException(404,'Device not found')
 d.active=False;s.commit();return {'success':True}
@app.get('/api/ingest/log')
def ingest_log(after:int=0,limit:int=100,s:Session=Depends(db)):
 rows=s.query(IngestLog).filter(IngestLog.seq>after).order_by(IngestLog.seq).limit(min(limit,300)).all();return {'latestSeq':s.query(IngestLog).count(),'totalAccepted':s.query(IngestLog).filter_by(ok=True).count(),'totalRejected':s.query(IngestLog).filter_by(ok=False).count(),'entries':[{'seq':x.seq,'receivedAt':x.received_at.isoformat(),'deviceId':x.device_id,'machineId':x.machine_id,'ok':x.ok,'status':x.status,'message':x.message,'raw':json.loads(x.raw)} for x in rows]}
@app.post('/api/ingest/readings')
async def ingest(request:Request,x_device_key:Optional[str]=Header(None),s:Session=Depends(db)):
 try:
  body=await request.json()
  if not isinstance(body,dict): raise ValueError('JSON body must be an object')
 except Exception:
  raise HTTPException(400,'Invalid JSON body')
 raw=json.dumps(body)
 dh=hashlib.sha256((x_device_key or '').encode()).hexdigest()
 d=s.query(Device).filter_by(key_hash=dh,active=True).first()
 if not d:
  s.add(IngestLog(device_id='',machine_id='',ok=False,status=401,message='Invalid or missing device key',raw=raw));s.commit()
  raise HTTPException(401,'Invalid or missing device key')
 m=s.get(Machine,d.machine_id)
 if not m:
  raise HTTPException(404,'Machine assigned to device was not found')
 # Device provisioning determines the destination machine; payload machine_id is informational only.
 # Keep every ESP32 field in readings_json so no raw telemetry is silently discarded.
 existing=json.loads(m.readings_json or '{}')
 existing.update(body)
 existing['last_received_at']=now().isoformat()+'Z'
 # Update only fields whose units match the dashboard's established fields.
 aliases={'temperature_c':'temperature','vibration_rms':'vibration','current_a':'current','voltage_v':'voltage','sound_level':'sound'}
 for incoming,target in aliases.items():
  value=body.get(incoming)
  if value is not None:
   setattr(m,target,float(value))
   sensor=s.query(Sensor).filter_by(machine_id=m.id,parameter=target).first()
   if sensor: sensor.value=float(value);sensor.state='online'
 # Backward-compatible calibrated keys (do not interpret temperature_raw as Celsius).
 for target in ('vibration','current','voltage','sound'):
  value=body.get(target)
  if value is not None:
   setattr(m,target,float(value))
   sensor=s.query(Sensor).filter_by(machine_id=m.id,parameter=target).first()
   if sensor: sensor.value=float(value);sensor.state='online'
 if body.get('power_w') is not None: m.power=float(body['power_w'])
 elif body.get('power') is not None: m.power=float(body['power'])
 if body.get('rpm') is not None: m.rpm=float(body['rpm'])
 m.readings_json=json.dumps(existing);m.updated_at=now();d.last_seen=now()
 s.add(IngestLog(device_id=d.device_id,machine_id=m.id,ok=True,status=200,message='Accepted',raw=raw));s.commit()
 return {'accepted':True,'deviceId':d.device_id,'machineId':m.id,'storedFields':list(body.keys())}
