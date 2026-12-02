import csv, io, json, time, datetime as dt, urllib.request, urllib.error, unicodedata, traceback

TOPIC = "ts-9x7q2m4k8d"
FIRST_YEAR = 2012
ESPN = "https://site.api.espn.com/apis/site/v2/sports/tennis/{}/scoreboard?dates={}"
RAW = "https://raw.githubusercontent.com/JeffSackmann/tennis_{}/master/{}"

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        return urllib.request.urlopen(req, timeout=60).read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        raise RuntimeError("HTTP %s for %s" % (e.code, url))

def notify(title, text):
    last = None
    for _ in range(4):
        try:
            req = urllib.request.Request("https://ntfy.sh/" + TOPIC, data=text[:3500].encode("utf-8"),
                                         headers={"Title": title}, method="POST")
            urllib.request.urlopen(req, timeout=30)
            return
        except Exception as e:
            last = e
            time.sleep(20)
    raise last

def norm(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return " ".join(s.lower().replace(".", "").replace("-", " ").split())

def today_matches(tour, day):
    data = json.loads(get(ESPN.format(tour, day)))
    out = []
    for ev in data.get("events", []):
        comps = list(ev.get("competitions", []))
        for g in ev.get("groupings", []):
            if "double" in json.dumps(g.get("grouping", {})).lower():
                continue
            comps += g.get("competitions", [])
        for c in comps:
            names = [(x.get("athlete") or {}).get("displayName") for x in c.get("competitors", [])]
            if len(names) == 2 and all(names) and not any("/" in n for n in names):
                out.append((ev.get("name", ""), names[0], names[1]))
    return out

def load(tour, year):
    rows, idname, errs = [], {}, []
    for y in range(FIRST_YEAR, year + 1):
        try:
            txt = get(RAW.format(tour, "%s_matches_%d.csv" % (tour, y)))
        except Exception as e:
            errs.append(str(e))
            continue
        for r in csv.DictReader(io.StringIO(txt)):
            try:
                mn = int(r.get("match_num") or 0)
            except ValueError:
                mn = 0
            w, l = norm(r.get("winner_name")), norm(r.get("loser_name"))
            idname[r.get("winner_id")] = w
            idname[r.get("loser_id")] = l
            rows.append((r.get("tourney_date", ""), mn, r.get("surface", ""), w, l, norm(r.get("tourney_name"))))
    if not rows:
        raise RuntimeError("No match files loaded. First problem: " + (errs[0] if errs else "none"))
    rows.sort(key=lambda x: (x[0], x[1]))
    txt = None
    for fn in (tour + "_rankings_current.csv", tour + "_rankings_20s.csv"):
        try:
            txt = get(RAW.format(tour, fn))
            break
        except Exception as e:
            errs.append(str(e))
    if txt is None:
        raise RuntimeError("No rankings file. " + errs[-1])
    latest, rdate = {}, ""
    for r in csv.DictReader(io.StringIO(txt)):
        d = r.get("ranking_date", "")
        pid = r.get("player") or r.get("player_id")
        rk = r.get("rank") or r.get("ranking")
        if not (d and pid and rk):
            continue
        if pid not in latest or d >= latest[pid][0]:
            latest[pid] = (d, int(rk))
        rdate = max(rdate, d)
    rank = {}
    for pid, (d, rk) in latest.items():
        if pid in idname and d == rdate:
            rank[idname[pid]] = rk
    return rows, rank, rdate

def surface_of(rows, event):
    e = norm(event)
    best = ""
    for r in rows:
        t = r[5]
        if t and r[2] and (t == e or t in e or e in t):
            best = r[2]
    return best

def stats(rows, p, surf):
    sw = st = 0
    hist = []
    for r in rows:
        if p in (r[3], r[4]):
            hist.append(r[3] == p)
            if r[2] == surf:
                st += 1
                sw += r[3] == p
    last = hist[-10:]
    return sw, st, sum(last), len(last)

def main():
    day = dt.datetime.now(dt.timezone.utc).date()
    lines, unchecked, total, notes = [], 0, 0, []
    for tour in ("atp", "wta"):
        ms = today_matches(tour, day.strftime("%Y%m%d"))
        total += len(ms)
        if not ms:
            continue
        rows, rank, rdate = load(tour, day.year)
        notes.append("%s rankings dated %s, latest result %s" % (tour.upper(), rdate, rows[-1][0]))
        for ev, a, b in ms:
            na, nb = norm(a), norm(b)
            surf = surface_of(rows, ev)
            if not surf or na not in rank or nb not in rank:
                unchecked += 1
                continue
            for me, opp, mn, ra, rb in ((a, b, na, rank[na], rank[nb]), (b, a, nb, rank[nb], rank[na])):
                sw, st, lw, ln = stats(rows, mn, surf)
                if rb - ra >= 50 and st and sw / st >= 0.7 and ln == 10 and lw >= 8:
                    lines.append("%s (%s) vs %s (#%d) | %s | rank #%d | %s win rate %d/%d = %d%% | last 10: %d-%d"
                                 % (me, tour.upper(), opp, rb, ev, ra, surf, sw, st, round(100 * sw / st), lw, 10 - lw))
    body = "%d qualifying player(s) from %d singles matches\n\n" % (len(lines), total)
    body += "\n\n".join(lines) if lines else "No player meets all 3 rules today."
    if unchecked:
        body += "\n\nCould not check %d match(es) (missing surface, ranking or name match)." % unchecked
    if notes:
        body += "\n\nData: " + "; ".join(notes)
    notify("Tennis %s: %d qualifying" % (day, len(lines)), body)

try:
    main()
except Exception:
    err = traceback.format_exc()
    print(err)
    notify("Tennis screener ERROR", err[-1500:])
