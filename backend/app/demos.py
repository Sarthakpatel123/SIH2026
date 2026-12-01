"""Ready-made demonstrations for the zone and region pages.

Starting one resets the simulation, runs it up to a busy moment ("warmup"
simulated minutes), sets the playback speed, and plays an incident "after"
minutes later (SimulationEngine.start_demo). Incidents stay until the
presenter reopens them. "minutes" is how long one is expected to take; left
out, its reopening time is not known, so trains heading for a closed section
take another route straight away, and trains already at its ends wait a few
minutes and then turn back or go round (SimulationEngine._divert_around).

An incident is either several sections of a disruption area (regions.py,
DISRUPTION_AREAS) closed together: "area": the area; "from": the station
its run of "count" sections starts at, in the area's order; or "at": the
stations each of several separate sections starts at; or one section, the
busiest between two stations ("between"). A closure closes every line of a
section, in both directions. Actions are those of the section controls:
flood, track_failure, or restrict (a speed restriction, limit_kmh).
"""

DEMOS = {
    "region:mumbai": {
        "title": "Monsoon flooding on the Central line",
        "text": ("The suburban network at its busiest, with slow and fast locals on the Western, Central "
                 "and Harbour lines and long-distance trains for Pune and Nashik. A few minutes in, heavy "
                 "rain floods three sections in a row between Sion and Ghatkopar, all four lines, and nobody "
                 "knows for how long. Trains already on that stretch stop where they are. Trains heading for "
                 "it take another route at once; trains standing at its ends wait ten minutes, then turn back "
                 "or go round. The lines stay closed until you reopen them."),
        "warmup": 75,
        "speed": 2,
        "incident": {"after": 6, "area": "mum-central", "from": "SIN", "count": 3, "action": "flood",
                     "label": "Heavy rain floods three sections in a row between Sion and Ghatkopar"},
    },
    "zone:NCR": {
        "title": "Winter fog on the Delhi - Kanpur main line",
        "text": ("Rajdhanis, Shatabdis, Vande Bharat and freight on North Central Railway's main lines. "
                 "A few minutes in, dense fog settles between Aligarh and Tundla and trains are limited to "
                 "60 km/h until you lift the restriction. Watch the premium trains lose time while freight "
                 "on the dedicated corridor runs on."),
        "warmup": 60,
        "speed": 2,
        "incident": {"after": 6, "between": ["ALJN", "TDL"], "action": "restrict", "limit_kmh": 60,
                     "label": "Dense fog between Aligarh and Tundla: trains limited to 60 km/h"},
    },
    "region:jammu": {
        "title": "Landslides in the Kashmir valley",
        "text": ("Vande Bharat and DEMU services between Katra, Banihal and the Kashmir valley. A few minutes "
                 "in, landslides block the valley line at two places, beyond Banihal and beyond Anantnag, "
                 "and nobody knows for how long. The line is single and has no way round, so trains wait at "
                 "the stations before the slips until you reopen them, and the delay spreads."),
        "warmup": 75,
        "speed": 2,
        "incident": {"after": 6, "area": "jam-valley", "at": ["BAHL", "ANT"], "action": "track_failure",
                     "label": "Landslides block the valley line beyond Banihal and beyond Anantnag"},
    },
    "region:lucknow": {
        "title": "Track failure outside Lucknow",
        "text": ("Mail and express trains, Vande Bharat and MEMUs around Lucknow. A few minutes in, the track "
                 "fails on two sections out of Lucknow towards Barabanki, closing them in both directions, "
                 "and nobody knows for how long. Trains for Barabanki, Ayodhya and Gonda take another route "
                 "at once where there is one; trains standing at the closed sections wait ten minutes, then "
                 "turn back or go round. The sections stay closed until you reopen them."),
        "warmup": 60,
        "speed": 2,
        "incident": {"after": 6, "area": "lko-barabanki", "from": "LKO", "count": 2, "action": "track_failure",
                     "label": "Track failure closes two sections out of Lucknow towards Barabanki"},
    },
}
