#!/usr/bin/env python3
"""Private Eleven v3 sentence-level narration review; no video/upload."""
import os, json, re, subprocess, pathlib, wave, hashlib, urllib.request, urllib.error, ssl
W=pathlib.Path(os.environ["RUNNER_TEMP"])/"nf-voice"
OUT=W/"review"; OUT.mkdir(parents=True,exist_ok=True)
M=json.loads((W/"input/manifest.json").read_text(encoding="utf-8"))
assert M["batch"]=="NF-20261212-03" and M["full_text_checked"] is True
text=re.sub(r"\s+","",M["approved_voice"])
sentences=re.findall(r"[^。！？]+[。！？]?",text)
assert "".join(sentences)==text
# These substitutions affect the TTS input only; the source subtitle remains original.
pron={"阿茲海默":"阿資海默","類澱粉":"淚店粉","澱粉":"店粉","細胞":"戲包","中樞":"中書","突觸":"突處","膠淋巴":"交淋巴","馬偕":"馬街","確認":"確任","資料":"姿料","長輩":"漲貝","給付":"幾付","劑量":"季亮","處置":"楚至","血漿":"血江","靜脈":"靜麥","顳葉":"鎳葉","癲癇":"顛閒","譫妄":"沾妄","腎功能":"甚功能","痙攣":"敬巒","發燒":"發稍"}
def apply(s):
 for k in sorted(pron,key=len,reverse=True): s=s.replace(k,pron[k])
 return s
say=[apply(s) for s in sentences]
assert not any(re.search(r"[A-Za-z0-9]",s) for s in say),"Unexpected numbers or acronyms; explicit pronunciation review needed"
settings={"stability":0.5,"similarity_boost":0.78,"style":0.0,"use_speaker_boost":True,"speed":1.1}
key=os.environ["ELEVENLABS_API_KEY"]
def api(url,body=None):
 req=urllib.request.Request(url,headers={"xi-api-key":key,"Content-Type":"application/json","Accept":"application/json" if body is None else "audio/mpeg"},data=json.dumps(body,ensure_ascii=False).encode() if body is not None else None)
 return urllib.request.urlopen(req,timeout=90,context=ssl.create_default_context())
with api("https://api.elevenlabs.io/v1/user/subscription") as r:
 q=json.load(r)
remaining=int(q["character_limit"])-int(q["character_count"])
chars=sum(len(s) for s in say)
assert chars*2+100<remaining,"Insufficient included character quota: no generation started"
print("Included quota sufficient for",chars,"input characters;",len(say),"separate requests. No additional purchase.")
def ff(*a):
 subprocess.run(["ffmpeg","-hide_banner","-loglevel","error","-y",*map(str,a)],check=True)
def dur(p):return float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","default=nw=1:nk=1",str(p)]))
joined=W/"joined.wav"; rows=[];cursor=0
with wave.open(str(joined),"wb") as out:
 out.setparams((1,2,44100,0,"NONE","not compressed"))
 for i,(orig,spoken) in enumerate(zip(sentences,say),1):
  assert len(spoken)>6,"Short ambiguous utterance"
  body={"text":spoken,"model_id":"eleven_v3","voice_settings":settings}
  p=OUT/f"sentence-{i:02d}.mp3"
  # Exactly one call per sentence; never silently fall back or retry.
  try:
   with api("https://api.elevenlabs.io/v1/text-to-speech/xrFYwgG0N6iEySwJBwUL?output_format=mp3_44100_128",body) as r:
    if not r.headers.get("Content-Type","").startswith("audio/"): raise RuntimeError("Non-audio response")
    p.write_bytes(r.read())
    charged=r.headers.get("x-character-count")
  except urllib.error.HTTPError as e:
   raise RuntimeError(f"Sentence {i} ElevenLabs HTTP {e.code}; generation stopped, no fallback") from None
  wav=W/f"s-{i:02d}.wav"
  # Keep natural pauses inside each generated sentence; concatenate unscaled PCM.
  ff("-i",p,"-ac","1","-ar","44100",wav)
  with wave.open(str(wav),"rb") as v:
   assert (v.getnchannels(),v.getsampwidth(),v.getframerate())==(1,2,44100)
   n=v.getnframes(); d=n/44100
   assert 0.35<d<25
   out.writeframes(v.readframes(n))
  pause=0.20 if i<len(say) else 0.0
  out.writeframes(b"\0"*round(pause*44100)*2)
  rows.append({"sentence":i,"subtitle":orig,"tts_input":spoken,"start":round(cursor,3),"end":round(cursor+d,3),"pause_after":pause,"billed_characters":charged,"mp3_sha256":hashlib.sha256(p.read_bytes()).hexdigest()})
  cursor+=d+pause
p=OUT/"NF-20261212-03-Dahao2-voice-preview.mp3"
ff("-i",joined,"-af","loudnorm=I=-18:TP=-1.5:LRA=7","-ar","44100","-ac","1","-b:a","128k",p)
subprocess.run(["ffmpeg","-v","error","-i",str(p),"-f","null","-"],check=True)
vol=subprocess.run(["ffmpeg","-hide_banner","-i",str(p),"-af","volumedetect","-f","null","-"],capture_output=True,text=True,check=True).stderr
mean=float(re.search(r"mean_volume: ([-\d.]+) dB",vol).group(1));peak=float(re.search(r"max_volume: ([-\d.]+) dB",vol).group(1))
assert -30<mean<-8 and -10<peak<=0
report={"batch":M["batch"],"run":os.environ["GITHUB_RUN_ID"],"voice_id":"xrFYwgG0N6iEySwJBwUL","model_id":"eleven_v3","output_format":"mp3_44100_128","voice_settings":settings,"no_language_or_context_fields":True,"sentence_calls":len(say),"input_chars":chars,"remaining_before":remaining,"duration":dur(p),"mean_dbfs":mean,"peak_dbfs":peak,"sha256":hashlib.sha256(p.read_bytes()).hexdigest(),"decode":"PASS","sentences":rows,"status":"private listening preview; no upload or video change"}
(OUT/"voice-QA.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
print("Private voice review completed",len(say),"sentences",round(dur(p),2),"seconds; no upload.")
