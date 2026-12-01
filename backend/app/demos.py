"""Ready-made demonstrations for the zone and region pages.

Starting one resets the simulation, runs it up to a busy moment ("warmup"
simulated minutes), sets the playback speed, and schedules an incident
"after" minutes later on the busiest section between two stations
(SimulationEngine.start_demo). Actions are those of the section controls:
flood, track_failure, or restrict (a speed restriction, limit_kmh).
"""

DEMOS = {
    "region:mumbai": {
        "title": "Monsoon morning in Mumbai",
        "text": ("The suburban network at its busiest, with slow and fast locals on the Western, Central "
                 "and Harbour lines and long-distance trains for Pune and Nashik. A few minutes in, heavy "
                 "rain floods the tracks between Sion and Kurla for 40 minutes. Trains already on that "
                 "stretch stop where they are; the rest wait or take the Harbour line, whichever is quicker."),
        "warmup": 75,
        "speed": 2,
        "incident": {"after": 6, "between": ["SIN", "CLA"], "action": "flood", "minutes": 40,
                     "label": "Heavy rain floods the line between Sion and Kurla"},
    },
    "zone:NCR": {
        "title": "Winter fog on the Delhi - Kanpur main line",
        "text": ("Rajdhanis, Shatabdis, Vande Bharat and freight on North Central Railway's main lines. "
                 "A few minutes in, dense fog settles between Aligarh and Tundla and trains are limited to "
                 "60 km/h for two hours. Watch the premium trains lose time while freight on the dedicated "
                 "corridor runs on."),
        "warmup": 60,
        "speed": 2,
        "incident": {"after": 6, "between": ["ALJN", "TDL"], "action": "restrict", "limit_kmh": 60,
                     "minutes": 120, "label": "Dense fog between Aligarh and Tundla: trains limited to 60 km/h"},
    },
    "region:jammu": {
        "title": "Landslide on the Kashmir line",
        "text": ("Vande Bharat and DEMU services between Katra, Banihal and the Kashmir valley. A few minutes "
                 "in, a landslide blocks the line beyond Banihal for an hour. The valley line is single and "
                 "has no way round, so trains wait at the station before it and the delay spreads."),
        "warmup": 75,
        "speed": 2,
        "incident": {"after": 6, "between": ["BAHL", "QG"], "action": "track_failure", "minutes": 60,
                     "label": "Landslide blocks the line between Banihal and Qazigund"},
    },
    "region:lucknow": {
        "title": "Points failure outside Lucknow",
        "text": ("Mail and express trains, Vande Bharat and MEMUs around Lucknow. A few minutes in, a points "
                 "failure closes the line between Lucknow and Barabanki for 30 minutes, the route to Ayodhya "
                 "and Gorakhpur."),
        "warmup": 60,
        "speed": 2,
        "incident": {"after": 6, "between": ["LKO", "BBK"], "action": "track_failure", "minutes": 30,
                     "label": "Points failure between Lucknow and Barabanki"},
    },
}
