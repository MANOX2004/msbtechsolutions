import requests
from config import API_KEY, PROJECT
AUTH="https://identitytoolkit.googleapis.com/v1/accounts:%s?key="+API_KEY
DB=f"https://firestore.googleapis.com/v1/projects/{PROJECT}/databases/(default)/documents"
def _enc(v):
    if isinstance(v,bool): return {"booleanValue":v}
    if isinstance(v,int): return {"integerValue":str(v)}
    if isinstance(v,float): return {"doubleValue":v}
    return {"stringValue":str(v)}
def _dec(f):
    k,v=next(iter(f.items()))
    return int(v) if k=="integerValue" else v
class FB:
    token=None; email=None
    @classmethod
    def sign_in(c,email,pw):
        r=requests.post(AUTH%"signInWithPassword",json={"email":email,"password":pw,"returnSecureToken":True},timeout=15)
        if r.status_code!=200: raise ValueError("Wrong Mail / Password")
        c.token=r.json()["idToken"]; c.email=email
    @classmethod
    def create_user(c,email,pw):
        r=requests.post(AUTH%"signUp",json={"email":email,"password":pw,"returnSecureToken":False},timeout=15)
        if r.status_code!=200: raise ValueError(r.json().get("error",{}).get("message","Error"))
    @classmethod
    def _h(c): return {"Authorization":"Bearer "+(c.token or "")}
    @classmethod
    def list(c,col):
        r=requests.get(f"{DB}/{col}?pageSize=500",headers=c._h(),timeout=15)
        out=[]
        for d in r.json().get("documents",[]):
            row={k:_dec(v) for k,v in d["fields"].items()}; row["id"]=d["name"].split("/")[-1]; out.append(row)
        return out
    @classmethod
    def add(c,col,data):
        requests.post(f"{DB}/{col}",headers=c._h(),json={"fields":{k:_enc(v) for k,v in data.items()}},timeout=15).raise_for_status()
    @classmethod
    def update(c,col,id,data):
        q="&".join("updateMask.fieldPaths="+k for k in data)
        requests.patch(f"{DB}/{col}/{id}?{q}",headers=c._h(),json={"fields":{k:_enc(v) for k,v in data.items()}},timeout=15).raise_for_status()
    @classmethod
    def delete(c,col,id):
        requests.delete(f"{DB}/{col}/{id}",headers=c._h(),timeout=15)
