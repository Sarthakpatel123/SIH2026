"""Simulation regions: the rail network around a city, which can span zones.

A region is the set of lines it covers, each given as the station codes a
route runs through, so its edge follows the real lines (roughly the railway
divisions) instead of a radius. Every station on those lines belongs to the
region; regions do not overlap.
"""
from collections import Counter

REGIONS = {
    "jammu": {
        "name": "Jammu",
        "title": "Jammu and Kashmir",
        "hub": "JAT",
        "divisions": ["Jammu (NR)"],
        "about": "Northern Railway's Jammu division: the single line from Pathankot through Jammu Tawi, "
                 "Udhampur and Katra, over the Chenab bridge to Banihal and through the Kashmir valley to "
                 "Baramulla, with the branches from Bhogpur Sirwal and Batala.",
        "lines": [
            ("Bhogpur Sirwal - Pathankot", ["BPRS", "PTKC"]),
            ("Batala - Pathankot", ["BAT", "PTK"]),
            ("Pathankot - Jammu Tawi", ["PTK", "PTKC", "KTHU", "JAT"]),
            ("Jammu Tawi - Katra", ["JAT", "MCTM", "SVDK"]),
            ("Katra - Banihal (Chenab bridge)", ["SVDK", "BAHL"]),
            ("Banihal - Srinagar - Baramulla", ["BAHL", "ANT", "SINA", "BRML"]),
        ],
    },
    "mumbai": {
        "name": "Mumbai",
        "title": "Mumbai suburban",
        "hub": "CSMT",
        "divisions": ["Mumbai (CR)", "Mumbai Central (WR)"],
        "about": "Mumbai's suburban network and its long-distance terminals: the Western line from Churchgate "
                 "to Dahanu Road, the Central line from CSMT to Kasara and Khopoli, the Harbour line to Panvel "
                 "and Goregaon, the Trans-Harbour line from Thane, the Vasai Road - Diva - Panvel link, the "
                 "line to the port at Nhava Sheva, and the Thal and Bhor ghats.",
        "lines": [
            ("Western line: Churchgate - Virar", ["CCG", "MMCT", "DR", "BA", "ADH", "BVI", "VR"]),
            ("Western line: Virar - Dahanu Road", ["VR", "DRD"]),
            ("Central line: CSMT - Thane - Kalyan", ["CSMT", "DR", "CLA", "TNA", "KYN"]),
            ("Central line: Kalyan - Kasara - Igatpuri", ["KYN", "KSRA", "IGP"]),
            ("Central line: Kalyan - Karjat - Lonavala", ["KYN", "KJT", "LNL"]),
            ("Karjat - Khopoli", ["KJT", "KHPI"]),
            ("Harbour line: CSMT - Panvel", ["CSMT", "VDLR", "VSH", "PNVL"]),
            ("Harbour line: Wadala - Goregaon", ["VDLR", "KCE", "MM", "BA", "ADH", "GMN"]),
            ("Trans-Harbour line: Thane - Nerul", ["TNA", "SNCR", "NEU"]),
            ("Vasai Road - Diva - Panvel", ["BSR", "DIVA", "PNVL"]),
            ("Kurla - Lokmanya Tilak Terminus", ["CLA", "LTT"]),
            ("Seawoods - Nhava Sheva", ["SWDV", "NHVSV"]),
        ],
    },
    "lucknow": {
        "name": "Lucknow",
        "title": "Lucknow",
        "hub": "LKO",
        "divisions": ["Lucknow (NR)", "Lucknow (NER)"],
        "about": "The network around Lucknow run by the Northern and North Eastern Railway Lucknow divisions: "
                 "the lines to the Ganga bridge at Kanpur, to Ayodhya, Gonda, Rae Bareli and Unchahar, "
                 "Sultanpur, Sitapur and Hardoi.",
        "lines": [
            ("Lucknow - Kanpur (Ganga bridge)", ["LKO", "CPB"]),
            ("Lucknow - Barabanki - Ayodhya Cantt", ["LKO", "BBK", "AYC"]),
            ("Barabanki - Gonda", ["BBK", "GD"]),
            ("Lucknow - Rae Bareli - Unchahar", ["LKO", "RBL", "UCR"]),
            ("Lucknow - Sultanpur", ["LKO", "SLN"]),
            ("Lucknow - Hardoi", ["LKO", "HRI"]),
            ("Lucknow Junction - Sitapur", ["LJN", "STP"]),
            ("Charbagh - Lucknow Junction - Aishbagh", ["LKO", "LJN", "ASH"]),
        ],
    },
}

# Disruption areas: smaller stretches inside each region where several
# sections can be put out of use at once, in a row or here and there, as a
# storm, a landslide or a cable theft does (SimulationEngine.disrupt_area).
# Each is (id, name, the station codes the stretch runs through).
DISRUPTION_AREAS = {
    "mumbai": [
        ("mum-central", "Central line: Dadar - Thane", ["DR", "CLA", "TNA"]),
        ("mum-western", "Western line: Bandra - Borivali", ["BA", "ADH", "BVI"]),
        ("mum-harbour", "Harbour line: Wadala Road - Vashi", ["VDLR", "VSH"]),
        ("mum-ghat", "Bhor ghat: Karjat - Lonavala", ["KJT", "LNL"]),
    ],
    "jammu": [
        ("jam-valley", "Kashmir valley: Banihal - Srinagar", ["BAHL", "ANT", "SINA"]),
        ("jam-chenab", "Chenab bridge line: Katra - Banihal", ["SVDK", "BAHL"]),
        ("jam-tawi", "Pathankot - Jammu Tawi", ["PTK", "PTKC", "KTHU", "JAT"]),
    ],
    "lucknow": [
        ("lko-barabanki", "Lucknow - Barabanki", ["LKO", "BBK"]),
        ("lko-kanpur", "Lucknow - Kanpur (Ganga bridge)", ["LKO", "CPB"]),
        ("lko-raebareli", "Lucknow - Rae Bareli", ["LKO", "RBL"]),
    ],
}

# Platforms the busiest stations really have (approximate). The OSM build
# gives every station two or four, which would choke a suburban terminus
# that turns trains round all day.
PLATFORMS = {
    "CSMT": 18, "CCG": 4, "MMCT": 9, "DR": 14, "LTT": 5, "BDTS": 7, "TNA": 10, "KYN": 8, "CLA": 8,
    "ADH": 9, "BVI": 10, "VR": 8, "BSR": 7, "PNVL": 7, "DIVA": 6, "VDLR": 4, "VSH": 4, "BEPR": 4,
    "KJT": 4, "KSRA": 3, "DRD": 3, "LKO": 9, "LJN": 7, "ASH": 4, "JAT": 3, "SVDK": 3,
}

# Lines with more tracks than OpenStreetMap records on parts of them:
# (station codes, tracks). Mumbai's suburban trunks are four lines or more.
MIN_TRACKS = [
    (["CCG", "MMCT", "DR", "BA", "ADH", "BVI", "VR"], 4),
    (["CSMT", "DR", "CLA", "TNA", "KYN"], 4),
    (["CSMT", "VDLR", "VSH", "PNVL"], 2),
    (["VDLR", "KCE", "MM", "BA"], 2),
    (["TNA", "SNCR", "NEU"], 2),
    (["VR", "DRD"], 2),
    (["KYN", "KSRA"], 2),
    (["KYN", "KJT"], 2),
    (["BSR", "DIVA", "PNVL"], 2),
    (["LKO", "CPB"], 2),
    (["LKO", "BBK", "AYC"], 2),
]

# Line speed limits that differ from the general rule (130 km/h on double
# lines, 100 on single lines, the freight corridors and suburban Mumbai):
# (from, to, km/h, what it is). The ghats are steep and curved; the Delhi -
# Agra line is cleared for 160 km/h (Gatimaan Express, Vande Bharat).
SPEED_SECTIONS = [
    ("KSRA", "IGP", 40, "Thal ghat"),
    ("KJT", "LNL", 40, "Bhor ghat"),
    ("NZM", "AGC", 160, "Delhi - Agra, 160 km/h"),
    ("SVDK", "BAHL", 100, "Katra - Banihal, the Chenab bridge line"),
]


def assign_regions(stations, route_via, by_ref) -> dict:
    """Mark every station on a region's lines with that region, apply the
    platform counts above, and return each region's lines with their stops."""
    by_id = {s.id: s for s in stations}
    lines = {}
    for code, spec in REGIONS.items():
        lines[code] = []
        for name, via in spec["lines"]:
            path = route_via(via)
            if not path:
                lines[code].append({"name": name, "stations": 0, "from": via[0], "to": via[-1], "path": []})
                continue
            for sid in path:
                if not by_id[sid].region:
                    by_id[sid].region = code
            lines[code].append({"name": name, "from": via[0], "to": via[-1], "path": path})
    for ref, n in PLATFORMS.items():
        sid = by_ref.get(ref)
        if sid:
            by_id[sid].platforms = max(by_id[sid].platforms, n)
    return lines


def region_summaries(stations, edges, lines) -> list:
    by_id = {s.id: s for s in stations}
    length = {frozenset((e.from_id, e.to_id)): e.length for e in edges}
    out = []
    for code, spec in REGIONS.items():
        members = [s for s in stations if s.region == code]
        if not members:
            continue
        track_km = dfc_km = 0.0
        for e in edges:
            if by_id[e.from_id].region == code and by_id[e.to_id].region == code:
                track_km += e.length
                dfc_km += e.length if e.freight_only else 0.0
        hub = next((s for s in members if s.ref == spec["hub"]), members[0])
        out.append({
            "code": code,
            "name": spec["name"],
            "title": spec["title"],
            "hub": hub.id,
            "hq": hub.name,
            "divisions": spec["divisions"],
            "about": spec["about"],
            "zones": [z for z, _ in Counter(s.zone for s in members if s.zone).most_common()],
            "lines": [
                {"name": ln["name"], "stops": len(ln["path"]),
                 "km": round(sum(length.get(frozenset(p), 0.0) for p in zip(ln["path"], ln["path"][1:])))}
                for ln in lines.get(code, [])
            ],
            "stations": len(members),
            "junctions": sum(1 for s in members if s.kind in ("junction", "hub")),
            "track_km": round(track_km),
            "dfc_km": round(dfc_km),
            "bounds": [[min(s.lng for s in members), min(s.lat for s in members)],
                       [max(s.lng for s in members), max(s.lat for s in members)]],
            "timetable": True,
        })
    return out
