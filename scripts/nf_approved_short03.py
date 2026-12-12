#!/usr/bin/env python3
"""Render exact approved NeuroFrontier batch. Never upload to YouTube."""
import os,sys,json,base64,subprocess,re,hashlib,wave
from pathlib import Path
import google.auth
from google.auth.transport.requests import Request
import requests
from PIL import Image,ImageDraw,ImageFont,ImageOps,ImageEnhance

W=Path(os.environ['RUNNER_TEMP'])/'nf-build'
OUT=W/'review'; OUT.mkdir(exist_ok=True)
M=json.loads((W/'input/manifest.json').read_text())
assert M['batch']=='NF-20261212-03' and M['full_text_checked'] is True and M['doi']=='10.1177/13872877261491694'
assert ''.join(x for g in M['groups'] for x in g)==re.sub(r'\s+','',M['approved_voice'])
assert len(M['groups'])==7
def ff(*args): subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y',*map(str,args)],check=True)
def probe(p): return json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(p)]))
def dur(p): return float(probe(p)['format']['duration'])
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
creds,_=google.auth.default(scopes=['https://www.googleapis.com/auth/cloud-platform'])
creds.refresh(Request())
speeches=[]
for s,group in enumerate(M['groups']):
 for n,line in enumerate(group):
  p=W/f'voice-{s}-{n}.wav'
  r=requests.post('https://texttospeech.googleapis.com/v1/text:synthesize',headers={'Authorization':'Bearer '+creds.token,'x-goog-user-project':'ai-agent-workspace-2026'},json={'input':{'text':line},'voice':{'languageCode':'cmn-TW','name':'cmn-TW-Standard-A'},'audioConfig':{'audioEncoding':'LINEAR16','speakingRate':1.08,'sampleRateHertz':24000}},timeout=40)
  if r.status_code!=200: raise RuntimeError(f'TTS error {r.status_code}: {r.text[:350]}')
  p.write_bytes(base64.b64decode(r.json()['audioContent']))
  d=dur(p); assert .25<d<20
  speeches.append((s,line,p,d))
raw=sum(x[3]+.10 for x in speeches); tempo=max(1,raw/57)
assert tempo<=1.30, 'Approved voice too long at quality speed'
timing=[]; sd=[0.0]*7; cur=0
for s,t,p,d in speeches:
 timing.append((cur,cur+d/tempo,t)); q=(d+.10)/tempo; cur+=q; sd[s]+=q
assert 45<=cur<=60
joined=W/'joined.wav'
with wave.open(str(joined),'wb') as out:
 out.setparams((1,2,24000,0,'NONE','not compressed'))
 for s,t,p,d in speeches:
  with wave.open(str(p),'rb') as v:
   assert (v.getnchannels(),v.getsampwidth(),v.getframerate())==(1,2,24000)
   out.writeframes(v.readframes(v.getnframes()))
  out.writeframes(b'\0'*4800)
voice=W/'voice.wav'; ff('-i',joined,'-af',f'atempo={tempo:.8f},loudnorm=I=-16:TP=-1.5:LRA=5','-ar','48000',voice)
mix=W/'mix.wav'
ff('-i',voice,'-f','lavfi','-i',f'aevalsrc=0.009*sin(2*PI*110*t)*(0.6+0.4*sin(2*PI*0.13*t))+0.004*sin(2*PI*164.81*t)+0.002*sin(2*PI*220*t):s=48000:d={cur:.4f}','-filter_complex',f'[1:a]afade=t=in:st=0:d=1.2,afade=t=out:st={cur-2}:d=2[bed];[0:a][bed]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.90[a]','-map','[a]','-ar','48000',mix)
font='/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc'; regular='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
def f(size,bold=True): return ImageFont.truetype(font if bold else regular,size,index=3)
def txt(d,xy,t,size,fill='#ffffff',bold=True):
 z=f(size,bold)
 while d.textlength(t,font=z)>1008-xy[0]+70 and size>23:
  size-=1;z=f(size,bold)
 d.text(xy,t,font=z,fill=fill)
def box(d,xy,fill): d.rounded_rectangle(xy,radius=22,fill=fill)
pages=[
 ('失智長輩，','太瘦反而不好？','研究排除 BMI <18.5'),
 ('美國人口代表性世代','4,523 人','新發失智症｜HRS 1998–2022'),
 ('相對死亡危險率','調整後 Cox 模型','原始論文 Table 2'),
 ('Obesity paradox','肥胖悖論','食慾下降・進食困難'),
 ('可能機轉示意','營養不足 → 肌肉流失','尚未證實因果關係'),
 ('不代表應該','刻意增胖','80 歲以上各組未達顯著'),
 ('吃得夠・維持肌肉','監測體重','DOI: 10.1177/13872877261491694')]
for s,(ey,headline,foot) in enumerate(pages):
 if s==2:
  im=Image.new('RGB',(1080,1920),'#0a1922')
  d=ImageDraw.Draw(im)
  for y in range(1920):d.line((0,y,1080,y),fill=(8+int(8*y/1920),24+int(12*y/1920),34+int(16*y/1920)))
 else:
  n=s if s<2 else s-1
  im=ImageOps.fit(Image.open(W/f'input/scene{n}.jpg').convert('RGB'),(1080,1920),method=Image.Resampling.LANCZOS)
  im=ImageEnhance.Color(im).enhance(.92)
  overlay=Image.new('RGBA',im.size,(0,0,0,0)); od=ImageDraw.Draw(overlay)
  for y in range(1920):
   a=int(165*max(0,1-y/740)+160*max(0,(y-1170)/750))
   od.line((0,y,1080,y),fill=(4,12,18,min(220,a)))
  im=Image.alpha_composite(im.convert('RGBA'),overlay).convert('RGB');d=ImageDraw.Draw(im)
 txt(d,(72,80),'NEUROFRONTIER  神經前沿',33,'#ebd19a')
 d.line((72,136,1008,136),fill='#c4a465',width=3)
 txt(d,(72,181),ey,46,'#d1dce0')
 txt(d,(72,250),headline,70 if s!=1 else 94)
 if s==2:
  for i,(label,value,hr,ci,col) in enumerate([('正常體重（基準）',1,'1.00','BMI 18.5–24.9','#adbac1'),('過重  −16%',.84,'0.84','95% CI 0.77–0.93','#8ed7c5'),('第一級肥胖  −27%',.73,'0.73','95% CI 0.62–0.86','#edd08f')]):
   y=430+i*225;txt(d,(86,y),label,43);box(d,(86,y+65,86+int(720*value),y+127),col);txt(d,(820,y+65),hr,50,col);txt(d,(86,y+145),ci,30,'#ccdade',False)
  box(d,(66,1160,1014,1380),'#17323d')
  txt(d,(96,1185),'原文使用美國 BMI 分類',35,'#edcd8b')
  txt(d,(96,1240),'不代表絕對風險或延長壽命',37)
  txt(d,(96,1300),'觀察性研究・不等於因果',33,'#c0d4d9')
 elif s==5:
  box(d,(64,1040,1016,1325),'#142d38')
  txt(d,(95,1070),'≥80 歲：各 BMI 組未達顯著',39,'#f2d397')
  txt(d,(95,1140),'BMI <18.5：未納入研究',39)
  txt(d,(95,1210),'不應因本研究刻意增重',36,'#c6d8e0')
 elif s==6:
  box(d,(64,1120,1016,1380),'#122c38')
  txt(d,(95,1150),'吃得夠｜肌肉量｜體重變化',43,'#e9d298')
  txt(d,(95,1230),'J Alzheimer’s Dis. 2026;114:1085–1094',29,False if False else '#ffffff',False)
  txt(d,(95,1300),'DOI: 10.1177/13872877261491694',29,'#ffffff',False)
 elif s==0:
  box(d,(68,1180,1012,1262),'#172f3b');txt(d,(92,1195),'原始研究未納入低體重者',38,'#efcd8d')
 else:
  box(d,(68,1180,1012,1262),'#172f3b');txt(d,(92,1195),foot,38,'#efcd8d')
 txt(d,(78,1780),'資料：Chang et al., 2026｜Table 2, 6' if s==2 else 'AI 生成情境示意｜非真實病患',28,'#e1e8ea',False)
 im.save(W/f'card{s}.png')
parts=[]
for s,seconds in enumerate(sd):
 frames=round(seconds*30);part=W/f'part{s}.mp4'
 ff('-loop','1','-i',W/f'card{s}.png','-vf',f"scale=2160:3840,zoompan=z='1+0.016*on/{max(frames-1,1)}':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=1:s=1080x1920:fps=30,format=yuv420p",'-frames:v',frames,'-an','-c:v','libx264','-preset','veryfast','-crf','21','-threads','4',part)
 parts.append(part)
concat=W/'concat.txt';concat.write_text(''.join(f"file '{p}'\n" for p in parts)); dry=W/'dry.mp4';ff('-f','concat','-safe','0','-i',concat,'-c','copy',dry)
def st(t):
 ms=round(t*1000);h,ms=divmod(ms,3600000);m,ms=divmod(ms,60000);s,ms=divmod(ms,1000);return f'{h:02}:{m:02}:{s:02},{ms:03}'
def at(t):
 cs=round(t*100);h,cs=divmod(cs,360000);m,cs=divmod(cs,6000);s,cs=divmod(cs,100);return f'{h}:{m:02}:{s:02}.{cs:02}'
def wrap(t):
 if len(t)<=17:return t
 k=len(t)//2
 for i in range(max(2,k-4),min(len(t)-2,k+5)):
  if t[i-1] in '，、。！？':k=i;break
 return t[:k]+'\n'+t[k:]
srt=OUT/'NF-20261212-03.srt';srt.write_text(''.join(f'{i+1}\n{st(a)} --> {st(b)}\n{wrap(t)}\n\n' for i,(a,b,t) in enumerate(timing)),encoding='utf-8')
ass=W/'captions.ass';ass.write_text("""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2
[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Default,Noto Sans CJK TC,60,&H00FFFFFF,&H000000FF,&H00101920,&H900B121A,-1,0,0,0,100,100,0,0,3,12,0,2,70,70,245,1
[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
"""+''.join(f'Dialogue: 0,{at(a)},{at(b)},Default,,0,0,0,,{wrap(t).replace(chr(10),chr(92)+"N")}\n' for a,b,t in timing),encoding='utf-8')
mp4=OUT/'NF-20261212-03.mp4'
ff('-i',dry,'-i',mix,'-vf',f'ass={ass}','-map','0:v:0','-map','1:a:0','-c:v','libx264','-preset','fast','-crf','23','-pix_fmt','yuv420p','-c:a','aac','-b:a','128k','-movflags','+faststart','-shortest','-threads','4',mp4)
yt=OUT/'NF-20261212-03-youtube.md'
ticks=chr(96)*3
yt.write_text('1. '+M['title']+'\n\n'+ticks+'text\n'+M['description']+'\n\n本影片為觀察性研究之衛教解讀；原研究排除 BMI <18.5，80歲以上各組比較並未達顯著。AI 情境示意及 Google 台灣華語合成旁白。\n'+ticks+'\n',encoding='utf-8')
info=probe(mp4);info['format'].pop('filename',None)
v=next(x for x in info['streams'] if x['codec_type']=='video');a=next(x for x in info['streams'] if x['codec_type']=='audio')
assert (v['width'],v['height'],v['codec_name'],v['r_frame_rate'],a['codec_name'])==(1080,1920,'h264','30/1','aac')
length=float(info['format']['duration']);assert 45<=length<=60
assert timing[-1][1]<=length+.08 and all(0<=x[0]<x[1] for x in timing)
vol=subprocess.run(['ffmpeg','-hide_banner','-i',str(mp4),'-vn','-af','volumedetect','-f','null','-'],capture_output=True,text=True,check=True).stderr
mean=float(re.search(r'mean_volume: ([-\d.]+) dB',vol).group(1));peak=float(re.search(r'max_volume: ([-\d.]+) dB',vol).group(1));assert -28<mean<-8 and -10<peak<=0
subprocess.run(['ffmpeg','-v','error','-i',str(mp4),'-f','null','-'],check=True)
dr=json.loads(subprocess.check_output([sys.executable,'scripts/05_upload_youtube.py','--mp4',str(mp4),'--srt',str(srt),'--yt-doc',str(yt),'--privacy','unlisted','--is-short','--dry-run'],text=True))
qa={'batch':M['batch'],'workflow_run_id':os.environ['GITHUB_RUN_ID'],'full_text':'Chang et al. pp 1085–1094; Tables 2, 6; BMI <18.5 excluded; no causal claim','voice':'Google cmn-TW-Standard-A','speech_exact':True,'utterances':len(timing),'tempo':tempo,'duration_seconds':length,'mean_db':mean,'peak_db':peak,'decode':'PASS','caption_timing':'Measured individual TTS utterances; all cues within track','ffprobe':info,'sha256':sha(mp4),'approval_sha256':dr['approval_sha256'],'privacy_after_approval':'unlisted','visual_qa':'Independent preview inspection before requesting upload approval','youtube_metadata':dr['meta']}
(OUT/'qa.json').write_text(json.dumps(qa,ensure_ascii=False,indent=2),encoding='utf-8')
contact=Image.new('RGB',(1080,960),'#14202a');mid=0
for s,seconds in enumerate(sd):
 p=W/f'qa-{s}.jpg';ff('-ss',f'{mid+seconds/2:.3f}','-i',mp4,'-frames:v','1','-vf','scale=270:480',p)
 contact.paste(Image.open(p),(s%4*270,s//4*480));mid+=seconds
contact.save(OUT/'qa-contact.jpg',quality=90)
print('Cloud render QA passed; duration %.2fs, mean %.1f dB; never uploaded.'%(length,mean))
