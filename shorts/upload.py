"""Upload über die offiziellen, kostenlosen APIs (YouTube Data API v3, Instagram Graph API)."""
import re
import time
from pathlib import Path

import requests

YT_SCOPES = ["https://www.googleapis.com/auth/youtube.upload",
             "https://www.googleapis.com/auth/youtube.readonly",
             "https://www.googleapis.com/auth/yt-analytics.readonly",  # nur lesen: Zuschauerbindung, Quellen, Abos
             "https://www.googleapis.com/auth/youtube.force-ssl"]  # Kommentare lesen, Beschreibung/Tags ändern
GRAPH = "https://graph.facebook.com/v21.0"


# ---------------- YouTube ----------------
def token_path(work_dir: Path, name):
    return Path(work_dir) / "tokens" / f"youtube_{name}.json"


def client_secret_path(work_dir: Path):
    p = Path(work_dir) / "tokens" / "client_secret.json"
    return p if p.exists() else Path("client_secret.json")


def _youtube_creds(work_dir: Path, name, interactive):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow

    tok = token_path(work_dir, name)
    tok.parent.mkdir(parents=True, exist_ok=True)
    # Berechtigungen aus der Token-Datei nehmen, nicht YT_SCOPES: Google lehnt das Erneuern alter Anmeldungen sonst ab
    creds = Credentials.from_authorized_user_file(tok) if tok.exists() else None
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    if not creds or not creds.valid:
        if not interactive:
            raise RuntimeError(f"YouTube-Ausgang „{name}“ ist nicht verbunden.")
        flow = InstalledAppFlow.from_client_secrets_file(client_secret_path(work_dir), YT_SCOPES)
        creds = flow.run_local_server(port=0, open_browser=False)
    tok.write_text(creds.to_json())
    return creds


def youtube_client(work_dir: Path, name="default", interactive=True):
    """Ein Token pro Ausgang (Kanal) – beliebig viele Kanäle möglich."""
    from googleapiclient.discovery import build
    return build("youtube", "v3", credentials=_youtube_creds(work_dir, name, interactive))


def edit_client(work_dir: Path, name):
    """YouTube-Zugriff zum Kommentare-Lesen und Ändern von Beschreibung/Tags."""
    if YT_SCOPES[3] not in (_youtube_creds(work_dir, name, False).scopes or []):
        raise RuntimeError(f"„{name}“ darf noch keine Kommentare lesen und Videos ändern – in der App unter „Konten“ neu verbinden.")
    return youtube_client(work_dir, name, False)


def analytics_client(work_dir: Path, name):
    from googleapiclient.discovery import build
    creds = _youtube_creds(work_dir, name, False)
    if YT_SCOPES[2] not in (creds.scopes or []):
        raise RuntimeError(f"„{name}“ hat noch keine Statistik-Berechtigung – in der App unter „Konten“ neu verbinden.")
    return build("youtubeAnalytics", "v2", credentials=creds)


def analytics(ya, ids, start, end):
    """Kennzahlen je Video + Zuschauer-Quellen + Verlauf der Zuschauerbindung (Anteil, der bei x % noch zusieht)."""
    def q(**kw):
        r = ya.reports().query(ids="channel==MINE", startDate=start, endDate=end, **kw).execute()
        cols = [c["name"] for c in r.get("columnHeaders", [])]
        return [dict(zip(cols, row)) for row in r.get("rows") or []]
    rows = q(dimensions="video", filters="video==" + ",".join(ids), sort="-views", maxResults=len(ids),
             metrics="views,engagedViews,averageViewDuration,averageViewPercentage,estimatedMinutesWatched,"
                     "likes,shares,comments,subscribersGained")
    for r in rows:
        v = "video==" + r["video"]
        r["quellen"] = {x["insightTrafficSourceType"]: x["views"]
                        for x in q(dimensions="insightTrafficSourceType", metrics="views", filters=v, sort="-views")}
        r["bindung"] = [[round(x["elapsedVideoTimeRatio"], 2), round(x["audienceWatchRatio"], 2)]
                        for x in q(dimensions="elapsedVideoTimeRatio", metrics="audienceWatchRatio", filters=v)]
    return rows


def youtube_channel_title(yt):
    r = yt.channels().list(part="snippet", mine=True).execute()
    items = r.get("items") or []
    return items[0]["snippet"]["title"] if items else "?"


def _features(clip):
    import json
    try:
        return json.loads(clip.get("features") or "{}") or {}
    except (TypeError, ValueError):
        return {}


def describe(clip, hashtags):
    tags = list(hashtags or [])
    own = _features(clip).get("description")
    if own:  # fertig hochgeladenes Video: eigene Beschreibung (Quellen stehen dort selbst), Hashtags ergänzen
        for h in (clip.get("hashtags") or "").split():
            if h.lower() not in {t.lower() for t in tags}:
                tags.append(h)
        missing = [t for t in tags[:15] if t.lower() not in own.lower()]
        return own.strip() + (("\n\n" + " ".join(missing)) if missing else "")
    for h in (clip.get("hashtags") or "").split():  # Hashtags der KI ergänzen (ohne Doppelte)
        if h.lower() not in {t.lower() for t in tags}:
            tags.append(h)
    lic = clip.get("src_license") or "own"
    if lic.startswith("Eigener Inhalt"):
        parts = [p.strip() for p in lic.split("|")[1:] if not p.strip().startswith("Quelle")]
        credit = (f"\n\nInspired by: „{clip['src_title']}“ ({clip['src_channel']})\n{clip['src_url']}"
                  + "".join(f"\n{p.replace('Fakten', 'Facts').replace('Stock-Videos', 'Stock footage')}" for p in parts))
    elif lic.startswith("Freigegeben"):
        who = lic.split(":", 1)[1].strip() if ":" in lic else ""
        link = clip.get("src_url") or ""
        credit = (f"\n\nCredit: {who}" if who else "") + (f"\n{link}" if link.startswith("http") else "")
    elif lic != "own":
        credit = (f"\n\nQuelle: „{clip['src_title']}“ von {clip['src_channel']}\n{clip['src_url']}\n"
                  f"Lizenz: {lic}")
    else:
        credit = ""
    return f"{clip['title']}\n\n{' '.join(tags[:15])}{credit}"


def yt_tags(clip):
    """YouTube-Tags: eigene aus "tags" (Komma-Liste), dazu die Hashtags des Clips; zusammen höchstens 500 Zeichen."""
    raw = (_features(clip).get("tags") or "").split(",") + (clip.get("hashtags") or "").split()
    out, seen, size = [], set(), 0
    for t in raw:
        t = re.sub(r"[<>,\"#]", "", t).strip()
        cost = len(t) + (2 if " " in t else 0) + 1  # Tags mit Leerzeichen zählen mit Anführungszeichen, dazu das Komma
        if not t or t.lower() in seen or size + cost > 480:
            continue
        seen.add(t.lower())
        out.append(t)
        size += cost
    return out


def upload_youtube(yt, clip, privacy, hashtags):
    from googleapiclient.http import MediaFileUpload
    title = clip["title"][:90]
    if "#shorts" not in title.lower():
        title = f"{title} #shorts"
    body = {"snippet": {"title": title[:100], "description": describe(clip, hashtags),
                        "categoryId": "22", "tags": yt_tags(clip)},
            "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False}}
    if _features(clip).get("synthetic"):  # „Veränderte oder synthetische Inhalte“ (realistische KI-Bilder)
        body["status"]["containsSyntheticMedia"] = True
    req = yt.videos().insert(part="snippet,status", body=body,
                             media_body=MediaFileUpload(clip["path"], chunksize=-1, resumable=True))
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    return resp["id"]


def set_texts(yt, video_id, description=None, tags=None):
    """Beschreibung und/oder Tags (Liste) eines Videos ersetzen, alles andere bleibt. Rückgabe: alte Werte."""
    items = yt.videos().list(part="snippet", id=video_id).execute().get("items") or []
    if not items:
        raise RuntimeError(f"Video {video_id} nicht gefunden")
    old = items[0]["snippet"]
    # YouTube löscht beim Update jedes änderbare Feld, das fehlt → alle mitschicken
    new = {k: old[k] for k in ("title", "description", "tags", "categoryId", "defaultLanguage", "defaultAudioLanguage") if k in old}
    if "defaultAudioLanguage" not in new and "defaultLanguage" in new:  # sonst setzt YouTube die Tonspur auf en-US
        new["defaultAudioLanguage"] = new["defaultLanguage"]
    if description is not None:
        new["description"] = description
    if tags is not None:
        new["tags"] = tags
    yt.videos().update(part="snippet", body={"id": video_id, "snippet": new}).execute()
    return {"description": old.get("description", ""), "tags": old.get("tags", [])}


def set_thumbnail(yt, video_id, image, wait=300):
    """Eigenes Vorschaubild (JPG/PNG, 9:16) setzen. Bei Shorts erst nach der Verarbeitung – vorher verwirft YouTube es."""
    from googleapiclient.http import MediaFileUpload
    mime = "image/png" if str(image).lower().endswith(".png") else "image/jpeg"
    end = time.time() + wait
    while True:
        items = yt.videos().list(part="processingDetails", id=video_id).execute().get("items") or []
        state = items[0]["processingDetails"]["processingStatus"] if items else "processing"
        if state == "succeeded":
            break
        if state != "processing" or time.time() > end:
            raise RuntimeError(f"Video ist noch nicht verarbeitet ({state})")
        time.sleep(10)
    yt.thumbnails().set(videoId=video_id, media_body=MediaFileUpload(str(image), mimetype=mime)).execute()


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


def instagram_check(ig):
    r = requests.get(f"{GRAPH}/{ig['user_id']}", timeout=30,
                     params={"fields": "username", "access_token": ig["access_token"]}).json()
    if "error" in r:
        raise RuntimeError(r["error"].get("message"))
    return r.get("username")
