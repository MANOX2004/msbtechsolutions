import os, sys, json, shutil, subprocess, tempfile, threading, datetime as dt, webbrowser, zipfile, re, base64, io
from reportlab.pdfgen import canvas
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader as ReportLabImage
import qrcode
import requests
import webview, serial, serial.tools.list_ports as lp
from fb import FB
from config import ADMIN
ROOT=os.path.dirname(os.path.abspath(__file__)); CFG=os.path.join(os.environ.get("APPDATA",ROOT),"MSBTech.json")
APP_VERSION="1.2"
UPDATE_REPO="MANOX2004/msbtechsolutions"
UPDATE_FILES={"main.py","fb.py","config.example.py","requirements.txt"}
UPDATE_DIRS={"assets","public","web"}
CHIPS={0x1A86:"CH340",0x10C4:"CP2102",0x0403:"USB Serial"}
BOARDS={"Arduino Uno":"arduino:avr:uno","Arduino Nano":"arduino:avr:nano","Wemos D1 R2 & mini":"esp8266:esp8266:d1_mini","Wemos D1 R1":"esp8266:esp8266:d1","ESP8266":"esp8266:esp8266:d1_mini","ESP8266 NodeMCU":"esp8266:esp8266:nodemcuv2"}
def safe(f):
    def w(*a,**k):
        try: return {"ok":True,"data":f(*a,**k)}
        except Exception as e: return {"ok":False,"error":str(e)}
    return w
class Api:
    def __init__(s): s._win=None; s._admin=False; s._code=None; s._proc=None; s._mon=None; s._maxed=False
    def _js(s,fn,*a):
        if not s._win:
            return
        try:
            s._win.evaluate_js(f"{fn}({','.join(json.dumps(x) for x in a)})")
        except Exception:
            pass
    # window
    def minimize(s): s._win.minimize()
    def maximize(s): (s._win.restore() if s._maxed else s._win.maximize()); s._maxed=not s._maxed
    def close(s): s._win.destroy()
    # config
    def get_cfg(s):
        try: return json.load(open(CFG))
        except Exception: return {}
    def set_cfg(s,c): d=s.get_cfg(); d.update(c); json.dump(d,open(CFG,"w")); return True
    @safe
    def check_for_updates(s):
        response=requests.get(f"https://api.github.com/repos/{UPDATE_REPO}/tags?per_page=100",timeout=10)
        response.raise_for_status()
        versions=[]
        for item in response.json():
            tag=item.get("name","")
            match=re.fullmatch(r"[vV]?(\d+)\.(\d+)(?:\.(\d+))?",tag)
            if match:
                versions.append((tuple(int(part or 0) for part in match.groups()),tag))
        current=tuple(int(part) for part in APP_VERSION.split("."))
        current=current+(0,)*(3-len(current))
        latest=max(versions,default=(current,"V"+APP_VERSION),key=lambda item:item[0])
        return {"current":APP_VERSION,"latest":latest[1].lstrip("vV"),"tag":latest[1],"available":latest[0]>current}
    @safe
    def apply_update(s,tag):
        if getattr(sys,"frozen",False): raise RuntimeError("Automatic updates are available for the Python app only")
        if not re.fullmatch(r"[vV]?\d+\.\d+(?:\.\d+)?",tag): raise ValueError("Invalid update version")
        response=requests.get(f"https://api.github.com/repos/{UPDATE_REPO}/zipball/{tag}",timeout=90)
        response.raise_for_status()
        staging=tempfile.mkdtemp(prefix="msb-update-")
        try:
            with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
                for member in archive.infolist():
                    parts=member.filename.replace("\\","/").split("/")
                    if len(parts)<2 or ".." in parts or member.is_dir(): continue
                    relative=parts[1:]
                    if relative[0] not in UPDATE_DIRS and not (len(relative)==1 and relative[0] in UPDATE_FILES): continue
                    destination=os.path.abspath(os.path.join(staging,*relative))
                    if os.path.commonpath((staging,destination))!=staging: continue
                    os.makedirs(os.path.dirname(destination),exist_ok=True)
                    with archive.open(member) as source, open(destination,"wb") as target: shutil.copyfileobj(source,target)
            if not os.path.isfile(os.path.join(staging,"main.py")): raise RuntimeError("The update archive is incomplete")
            for name in os.listdir(staging):
                source=os.path.join(staging,name); destination=os.path.join(ROOT,name)
                if os.path.isdir(source): shutil.copytree(source,destination,dirs_exist_ok=True)
                else: shutil.copy2(source,destination)
        finally:
            shutil.rmtree(staging,ignore_errors=True)
        flags=(0x00000008|0x00000200) if os.name=="nt" else 0
        subprocess.Popen([sys.executable,os.path.join(ROOT,"main.py")],cwd=ROOT,close_fds=True,creationflags=flags)
        return True
    # auth + data
    @safe
    def sign_in(s,email,pw): FB.sign_in(email,pw); s._admin=email.lower()==ADMIN; return {"admin":s._admin,"email":email}
    @safe
    def logout(s): FB.token=FB.email=None; s._admin=False; s._code=None; return True
    @safe
    def list(s,col):
        rows=FB.list(col)
        if col=="projects" and not s._admin: raise PermissionError("denied")
        return rows
    @safe
    def add(s,col,d): FB.add(col,d); return True
    @safe
    def update(s,col,i,d): FB.update(col,i,d); return True
    @safe
    def delete(s,col,i): FB.delete(col,i); return True
    @safe
    def create_access(s,d):
        FB.create_user(d["email"],d.pop("password")); h=float(d.pop("hours") or 24)
        d["expires"]=(dt.datetime.now()+dt.timedelta(hours=h)).isoformat(timespec="minutes"); FB.add("access",d); return True
    @safe
    def add_warranty(s,d):
        n=len(FB.list("warranty"))+1; d["device_id"]=f"MSB-{n:04d}"; d["status"]="Active"
        d["expire"]=str(dt.date.fromisoformat(d["issue"])+dt.timedelta(days=90)); FB.add("warranty",d); return d["device_id"]
    def open_path(s,path):
        os.startfile(path)
        return True
    @safe
    def generate_warranty_pdf(s,d):
        name=str(d.get("name","")).strip()
        first_name=re.sub(r"[^A-Za-z0-9]+", "", name.split()[0]) if name else "Customer"
        filename=f"{first_name}_Warranty.pdf"
        buffer=io.BytesIO()
        pdf=canvas.Canvas(buffer,pagesize=A4)
        width,height=A4
        gold=HexColor("#E5B84B"); dark=HexColor("#081518"); surface=HexColor("#0D2125"); mint=HexColor("#5FE3B2"); muted=HexColor("#7FA09A")
        pdf.setFillColor(dark); pdf.rect(0,0,width,height,fill=1,stroke=0)
        pdf.setFillColor(surface); pdf.roundRect(55,55,width-110,height-110,18,fill=1,stroke=0)
        pdf.setStrokeColor(gold); pdf.setLineWidth(2); pdf.roundRect(55,55,width-110,height-110,18,fill=0,stroke=1)
        pdf.setFillColor(gold); pdf.setFont("Helvetica-Bold",20); pdf.drawCentredString(width/2,height-118,"MSB TECH SOLUTIONS")
        pdf.setFillColor(muted); pdf.setFont("Helvetica",10); pdf.drawCentredString(width/2,height-140,"WARRANTY CARD")
        pdf.setStrokeColor(gold); pdf.setLineWidth(1); pdf.line(95,height-160,width-95,height-160)
        y=height-210
        device=str(d.get("device",d.get("device_type","")))
        device_prices={"Welcome Voice":5500,"Welcome Voice + Alarms":7500,"Fake Turbo":9000,"fake Turbo":9000}
        price=d.get("price")
        if price in (None,""): price=device_prices.get(device,"-")
        amount=d.get("amount")
        rows=[("Customer Name",name),("Phone",str(d.get("phone",""))),("Address",str(d.get("address",""))),("Device",device),("Price",str(price)),("Amount",str(amount) if amount not in (None,"") else "1"),("Device ID",str(d.get("device_id",""))),("Issue Date",str(d.get("issue",""))),("Expiry Date",str(d.get("expire",""))),("Status",str(d.get("status","Active")))]
        for label,value in rows:
            pdf.setFillColor(muted); pdf.setFont("Helvetica-Bold",9); pdf.drawString(95,y,label.upper())
            pdf.setFillColor(HexColor("#DDEDE8")); pdf.setFont("Helvetica-Bold",12); pdf.drawString(220,y,value)
            pdf.setStrokeColor(HexColor("#1E4046")); pdf.line(95,y-12,width-95,y-12)
            y-=48
        lookup_url=f"https://msbtechsolutionsapp.web.app/warranty.html?id={str(d.get('device_id',''))}"
        qr=qrcode.make(lookup_url)
        qr_buffer=io.BytesIO(); qr.save(qr_buffer,format="PNG")
        qr_buffer.seek(0)
        pdf.drawImage(ReportLabImage(qr_buffer),width-190,78,width=95,height=95,mask="auto")
        pdf.setFillColor(mint); pdf.setFont("Helvetica-Bold",9); pdf.drawRightString(width-95,68,"Scan to check warranty")
        pdf.setFillColor(muted); pdf.setFont("Helvetica",8); pdf.drawString(95,82,"Thank you for choosing MSB Tech Solutions")
        pdf.save()
        documents=os.path.join(os.environ.get("USERPROFILE",ROOT),"Documents")
        warranty_folder=os.path.join(documents,"MSB Warranty")
        os.makedirs(warranty_folder,exist_ok=True)
        path=os.path.join(warranty_folder,filename)
        stem,ext=os.path.splitext(filename); counter=1
        while os.path.exists(path):
            path=os.path.join(warranty_folder,f"{stem}_{counter}{ext}"); counter+=1
        with open(path,"wb") as output: output.write(buffer.getvalue())
        return {"filename":os.path.basename(path),"path":path}
    @safe
    def customer_init(s):
        a=[x for x in FB.list("access") if x["email"].lower()==FB.email.lower()]
        if not a: raise ValueError("No access assigned")
        a=a[0]
        if a["expires"]<dt.datetime.now().isoformat(): raise ValueError("EXPIRED")
        s._code=next(p["code"] for p in FB.list("projects") if p["name"]==a["project"] and p["version"]==a["version"])   # code stays in Python only
        return {"project":a["project"],"version":a["version"],"board":a.get("board","Arduino Nano"),"expires":a["expires"]}
    # hardware
    def ports(s): return [{"device":p.device,"chip":CHIPS.get(p.vid,""),"desc":p.description} for p in lp.comports()]
    def boards(s): return list(BOARDS)
    @safe
    def ensure_cli(s):
        cli=os.path.join(ROOT,"bin","arduino-cli.exe")
        downloaded=False
        cli_ready=False
        if os.path.exists(cli):
            try:
                p=subprocess.run([cli,"version"],capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=15)
                cli_ready=p.returncode==0
            except Exception:
                cli_ready=False
        if not cli_ready:
            os.makedirs(os.path.join(ROOT,"bin"),exist_ok=True)
            release=requests.get("https://api.github.com/repos/arduino/arduino-cli/releases/latest",timeout=30)
            release.raise_for_status()
            assets=release.json().get("assets",[])
            url=next((a["browser_download_url"] for a in assets if a["name"].lower().endswith("_windows_64bit.zip") or a["name"].lower().endswith("-windows-64bit.zip")),None)
            if not url:
                url=next((a["browser_download_url"] for a in assets if "windows" in a["name"].lower() and "64bit" in a["name"].lower() and a["name"].lower().endswith(".zip")),None)
            if not url: raise RuntimeError("Arduino CLI Windows download not found")
            archive=os.path.join(tempfile.gettempdir(),"arduino-cli.zip")
            r=requests.get(url,stream=True,timeout=60)
            r.raise_for_status()
            with open(archive,"wb") as f:
                for chunk in r.iter_content(1024*1024):
                    if chunk: f.write(chunk)
            with zipfile.ZipFile(archive,"r") as z:
                member=next((n for n in z.namelist() if n.lower().endswith("arduino-cli.exe")),None)
                if not member: raise RuntimeError("arduino-cli.exe missing from download")
                with z.open(member) as src, open(cli,"wb") as dst: shutil.copyfileobj(src,dst)
            if os.path.exists(archive): os.remove(archive)
            downloaded=True
        subprocess.run([cli,"config","set","board_manager.additional_urls","https://arduino.esp8266.com/stable/package_esp8266com_index.json"],capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=30)
        subprocess.run([cli,"core","update-index"],capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=120)
        core_list=subprocess.run([cli,"core","list"],capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=30).stdout
        for core in ("arduino:avr","esp8266:esp8266"):
            if core not in core_list:
                subprocess.run([cli,"core","install",core],capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=300)
        return {"downloaded":downloaded,"path":cli}
    def install_drivers(s):
        fs=[os.path.join(ROOT,"drivers",f) for f in os.listdir(os.path.join(ROOT,"drivers")) if f.lower().endswith((".exe",".msi"))]
        for f in fs: subprocess.Popen([f],shell=True)
        if not fs: webbrowser.open("https://www.wch-ic.com/downloads/CH341SER_EXE.html")
        return len(fs)
    def _cli(s): 
        p=os.path.join(ROOT,"bin","arduino-cli.exe"); return p if os.path.exists(p) else (shutil.which("arduino-cli") or "arduino-cli")
    @safe
    def run(s,mode,board,port,project_id=None):
        code=s._code
        if s._admin: code=next(p["code"] for p in FB.list("projects") if p["id"]==project_id)
        if not code: raise ValueError("No project")
        d=tempfile.mkdtemp(); k=os.path.join(d,"sk"); os.makedirs(k); open(os.path.join(k,"sk.ino"),"w",encoding="utf8").write(code)
        fq=BOARDS[board]; a=[s._cli(),"compile","-b",fq,k] if mode=="verify" else [s._cli(),"compile","--upload","-p",port,"-b",fq,k]
        def go():
            ok=False
            try:
                bundled={"Arduino.h","SoftwareSerial.h","Wire.h","SPI.h","Servo.h","EEPROM.h","WiFi.h","ESP8266WiFi.h","ESP8266WebServer.h","ESP8266HTTPClient.h","ESP8266mDNS.h","ArduinoOTA.h","LittleFS.h","FS.h","SD.h","Ethernet.h","Client.h","Server.h","Print.h","Stream.h","IPAddress.h","WString.h","pgmspace.h","HardwareSerial.h"}
                includes=set(re.findall(r'^\s*#\s*include\s*[<"]([^>"]+)[>"]',code,re.M))
                missing=[h for h in includes if h not in bundled]
                if missing:
                    s._js("onLibStatus","Installing libraries...","active")
                    for header in missing:
                        stem=header.rsplit("/",1)[-1].removesuffix(".h")
                        s._js("onLog",f"Installing library for {header}...","warn")
                        mapped={
                            "ArduinoJson.h":"ArduinoJson",
                            "PubSubClient.h":"PubSubClient",
                            "DHT.h":"DHT sensor library",
                            "Adafruit_NeoPixel.h":"Adafruit NeoPixel",
                            "Adafruit_SSD1306.h":"Adafruit SSD1306",
                            "Adafruit_GFX.h":"Adafruit GFX Library",
                            "LiquidCrystal_I2C.h":"LiquidCrystal I2C",
                            "LiquidCrystal.h":"LiquidCrystal",
                            "RF24.h":"RF24",
                            "OneWire.h":"OneWire",
                            "DallasTemperature.h":"DallasTemperature",
                            "MFRC522.h":"MFRC522",
                            "FastLED.h":"FastLED",
                            "BlynkSimpleEsp8266.h":"Blynk",
                            "BlynkSimpleEsp32.h":"Blynk",
                        }
                        name=mapped.get(header)
                        if not name:
                            search=subprocess.run([s._cli(),"lib","search",stem,"--format","json"],capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=60)
                            try:
                                found=json.loads(search.stdout).get("libraries",[])
                            except Exception:
                                found=[]
                            name=found[0].get("name") if found else None
                        if name:
                            installed=subprocess.run([s._cli(),"lib","list","--format","json"],capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=60)
                            try:
                                installed_names=[x.get("library",{}).get("name","") for x in json.loads(installed.stdout).get("installed_libraries",[])]
                            except Exception:
                                installed_names=[]
                            if name.lower() in [x.lower() for x in installed_names]:
                                s._js("onLog",f"Library already installed: {name}","ok")
                            else:
                                s._js("onLibStatus",f"Installing library: {name}","active")
                                install=subprocess.run([s._cli(),"lib","install",name],capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=300)
                                output=(install.stdout+" "+install.stderr).strip()
                                if install.returncode==0:
                                    s._js("onLog",f"Installed library: {name}","ok")
                                else:
                                    s._js("onLog",f"Library install failed: {name} {output}","err")
                        else:
                            s._js("onLog",f"Library not found for: {header}","warn")
                    s._js("onLibStatus","Libraries ready","done")
                p=subprocess.Popen(a,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding="utf-8",errors="replace",creationflags=0x08000000 if os.name=="nt" else 0); s._proc=p
                for ln in p.stdout: s._js("onLog",ln.rstrip(),"err" if "error" in ln.lower() else "")
                ok=p.wait()==0
            except Exception as e: s._js("onLog",f"arduino-cli not found: {e}","err")
            if mode=="upload":
                try: FB.add("flashlog",{"user":FB.email,"time":dt.datetime.now().isoformat(timespec="seconds"),"result":"OK" if ok else "FAIL"})
                except Exception: pass
            shutil.rmtree(d,ignore_errors=True); s._js("onDone",mode,ok)
        threading.Thread(target=go,daemon=True).start(); return True
    @safe
    def mon_start(s,port,baud=9600):
        s.mon_stop(); s._mon=serial.Serial(port,int(baud),timeout=.3)
        def rd():
            m=s._mon
            while m and m.is_open:
                try: x=m.readline().decode(errors="ignore")
                except Exception: break
                if x: s._js("onMon",x)
        threading.Thread(target=rd,daemon=True).start(); return True
    @safe
    def mon_stop(s):
        if s._mon:
            try: s._mon.close()
            except Exception: pass
        s._mon=None; return True
if __name__=="__main__":
    api=Api(); api._win=webview.create_window("MSB Tech Solutions",os.path.join(ROOT,"web","index.html"),js_api=api,frameless=True,easy_drag=False,width=1260,height=800,min_size=(1020,680),background_color="#081518")
    webview.start(icon=os.path.join(ROOT,"assets","icon.png"))
