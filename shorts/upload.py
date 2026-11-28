"""Upload über die offiziellen, kostenlosen APIs (YouTube Data API v3, Instagram Graph API)."""
import time
from pathlib import Path

import requests

YT_SCOPES = ["https://www.googleapis.com/auth/youtube.upload",
             "https://www.googleapis.com/auth/youtube.readonly"]
GRAPH = "https://graph.facebook.com/v21.0"


# ---------------- YouTube ----------------
def youtube_client(work_dir: Path, channel="default"):
    """Ein Token pro Kanal: --channel name erlaubt beliebig viele Kanäle."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    tok = work_dir / f"yt_token_{channel}.json"
    creds = Credentials.from_authorized_user_file(tok, YT_SCOPES) if tok.exists() else None
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    if not creds or not creds.valid:
        flow = InstalledAppFlow.from_client_secrets_file("client_secret.json", YT_SCOPES)
        creds = flow.run_local_server(port=0, open_browser=False)
    tok.write_text(creds.to_json())
    return build("youtube", "v3", credentials=creds)


def describe(clip, hashtags):
    credit = (f"\n\nQuelle: „{clip['src_title']}“ von {clip['src_channel']}\n{clip['src_url']}\n"
              f"Lizenz: {clip['src_license']}") if clip["src_license"] != "own" else ""
    return f"{clip['title']}\n\n{' '.join(hashtags)}{credit}"


def upload_youtube(yt, clip, privacy, hashtags):
    from googleapiclient.http import MediaFileUpload
    title = clip["title"][:90]
    if "#shorts" not in title.lower():
        title = f"{title} #shorts"
    body = {"snippet": {"title": title[:100], "description": describe(clip, hashtags),
                        "categoryId": "22"},
            "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False}}
    req = yt.videos().insert(part="snippet,status", body=body,
                             media_body=MediaFileUpload(clip["path"], chunksize=-1, resumable=True))
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    return resp["id"]


def youtube_stats(yt, ids):
    out = {}
    for i in range(0, len(ids), 50):
        r = yt.videos().list(part="statistics", id=",".join(ids[i:i + 50])).execute()
        for it in r.get("items", []):
            s = it["statistics"]
            out[it["id"]] = {"views": int(s.get("viewCount", 0)), "likes": int(s.get("likeCount", 0)),
                             "comments": int(s.get("commentCount", 0))}
    return out


# ---------------- Instagram (Reels) ----------------
def upload_instagram(ig, clip, hashtags):
    """Resumable Upload: Datei direkt hochladen, kein öffentlicher Webserver nötig."""
    uid, tok = ig["user_id"], ig["access_token"]
    r = requests.post(f"{GRAPH}/{uid}/media", data={
        "media_type": "REELS", "upload_type": "resumable",
        "caption": describe(clip, hashtags)[:2200], "access_token": tok}, timeout=60)
    r.raise_for_status()
    cid = r.json()["id"]
    data = Path(clip["path"]).read_bytes()
    up = requests.post(f"https://rupload.facebook.com/ig-api-upload/v21.0/{cid}", data=data,
                       headers={"Authorization": f"OAuth {tok}", "offset": "0",
                                "file_size": str(len(data))}, timeout=600)
    up.raise_for_status()
    for _ in range(60):  # auf Verarbeitung warten
        st = requests.get(f"{GRAPH}/{cid}", params={"fields": "status_code", "access_token": tok},
                          timeout=30).json().get("status_code")
        if st == "FINISHED":
            break
        if st == "ERROR":
            raise RuntimeError("Instagram-Verarbeitung fehlgeschlagen")
        time.sleep(10)
    pub = requests.post(f"{GRAPH}/{uid}/media_publish",
                        data={"creation_id": cid, "access_token": tok}, timeout=60)
    pub.raise_for_status()
    return pub.json()["id"]


def instagram_stats(ig, media_id):
    r = requests.get(f"{GRAPH}/{media_id}/insights", timeout=30, params={
        "metric": "views,likes,comments,shares,saved", "access_token": ig["access_token"]}).json()
    vals = {m["name"]: m["values"][0]["value"] for m in r.get("data", [])}
    return {"views": vals.get("views", 0), "likes": vals.get("likes", 0),
            "comments": vals.get("comments", 0), "shares": vals.get("shares", 0),
            "saves": vals.get("saved", 0)}
