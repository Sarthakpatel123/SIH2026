"""Timetables for the Jammu, Mumbai and Lucknow regions.

Each entry: (service, type, station codes to run through, km per simulated
minute, departure tick). Numbered services are real trains on their real
routes; services named after their two ends (e.g. "CSMT-KSRA LOCAL") are
representative suburban, local and freight workings. Departures are
compressed into the first hour or two so each region fills up quickly.
The listed stations are also the stops of trains that do not call
everywhere (expresses, fast locals); see simulation.TRAIN_CLASSES.
"""

JAMMU = [
    # Delhi - Jammu - Katra
    ("22439 VANDE BHARAT", "passenger", ["NDLS", "JAT", "SVDK"], 1.7, 0),
    ("22440 VANDE BHARAT", "passenger", ["SVDK", "JAT", "NDLS"], 1.7, 4),
    ("12446 UTTAR SAMPARK KRANTI", "passenger", ["SVDK", "JAT", "NDLS"], 1.3, 8),
    ("12425 JAMMU RAJDHANI", "passenger", ["NDLS", "JAT"], 1.5, 10),
    ("22462 SHRI SHAKTI EXPRESS", "passenger", ["SVDK", "JAT", "NDLS"], 1.3, 16),
    ("12445 UTTAR SAMPARK KRANTI", "passenger", ["NDLS", "JAT", "SVDK"], 1.3, 20),
    ("12472 SWARAJ EXPRESS", "passenger", ["SVDK", "JAT", "NDLS", "KOTA", "RTM", "BDTS"], 1.3, 24),
    ("12920 MALWA EXPRESS", "passenger", ["SVDK", "JAT", "NDLS", "VGLJ", "BPL", "DADN"], 1.2, 28),
    ("16032 ANDAMAN EXPRESS", "passenger", ["SVDK", "JAT", "NDLS", "VGLJ", "BPL", "NGP", "MAS"], 1.2, 32),
    ("12332 HIMGIRI EXPRESS", "passenger", ["JAT", "UMB", "MB", "LKO", "BSB", "HWH"], 1.2, 36),
    ("12238 BEGAMPURA EXPRESS", "passenger", ["JAT", "UMB", "MB", "LKO", "BSB"], 1.2, 40),
    # Katra - Kashmir valley and local workings
    ("SVDK-SINA VANDE BHARAT", "passenger", ["SVDK", "BAHL", "SINA"], 1.6, 2),
    ("SINA-SVDK VANDE BHARAT", "passenger", ["SINA", "BAHL", "SVDK"], 1.6, 6),
    ("BRML-BAHL DEMU", "passenger", ["BRML", "SINA", "BAHL"], 0.9, 3),
    ("BAHL-BRML DEMU", "passenger", ["BAHL", "SINA", "BRML"], 0.9, 7),
    ("BDGM-BAHL DEMU", "passenger", ["BDGM", "SINA", "BAHL"], 0.9, 15),
    ("BAHL-BDGM DEMU", "passenger", ["BAHL", "SINA", "BDGM"], 0.9, 19),
    ("JAT-SVDK DEMU", "passenger", ["JAT", "MCTM", "SVDK"], 0.9, 5),
    ("SVDK-JAT DEMU", "passenger", ["SVDK", "MCTM", "JAT"], 0.9, 9),
    ("PTK-JAT DEMU", "passenger", ["PTK", "PTKC", "JAT"], 0.9, 13),
    ("JAT-PTK DEMU", "passenger", ["JAT", "PTKC", "PTK"], 0.9, 17),
    # Freight: grain and fuel up to Jammu, Udhampur and the valley, empties back
    ("FR-JK-GRAIN-1", "freight", ["JRC", "PTKC", "BBMN"], 0.7, 1),
    ("FR-JK-FUEL-1", "freight", ["JRC", "PTKC", "JAT", "MCTM"], 0.7, 11),
    ("FR-JK-GRAIN-2", "freight", ["JRC", "PTKC", "JAT", "SVDK", "BAHL", "ANT"], 0.65, 21),
    ("FR-JK-EMPTY-1", "freight", ["BBMN", "JAT", "PTKC", "JRC"], 0.8, 31),
]

MUMBAI = [
    # Western line
    ("CCG-VR LOCAL", "passenger", ["CCG", "BVI", "VR"], 1.0, 0),
    ("VR-CCG LOCAL", "passenger", ["VR", "BVI", "CCG"], 1.0, 1),
    ("VR-DRD MEMU", "passenger", ["VR", "DRD"], 1.0, 4),
    ("DRD-VR MEMU", "passenger", ["DRD", "VR"], 1.0, 5),
    ("CCG-BVI LOCAL", "passenger", ["CCG", "ADH", "BVI"], 1.0, 6),
    ("BVI-CCG LOCAL", "passenger", ["BVI", "ADH", "CCG"], 1.0, 7),
    ("CCG-ADH LOCAL", "passenger", ["CCG", "DR", "ADH"], 1.0, 12),
    ("ADH-CCG LOCAL", "passenger", ["ADH", "DR", "CCG"], 1.0, 13),
    # Fast locals call only at the fast-line stations listed.
    ("CCG-VR FAST LOCAL", "passenger", ["CCG", "MMCT", "DR", "BA", "ADH", "BVI", "BYR", "BSR", "NSP", "VR"], 1.0, 20),
    ("VR-CCG FAST LOCAL", "passenger", ["VR", "NSP", "BSR", "BYR", "BVI", "ADH", "BA", "DR", "MMCT", "CCG"], 1.0, 21),
    # Central line
    ("CSMT-KYN LOCAL", "passenger", ["CSMT", "DR", "TNA", "KYN"], 1.0, 2),
    ("KYN-CSMT LOCAL", "passenger", ["KYN", "TNA", "DR", "CSMT"], 1.0, 3),
    ("CSMT-KSRA LOCAL", "passenger", ["CSMT", "DR", "KYN", "KSRA"], 1.0, 8),
    ("KSRA-CSMT LOCAL", "passenger", ["KSRA", "KYN", "DR", "CSMT"], 1.0, 9),
    ("CSMT-KJT LOCAL", "passenger", ["CSMT", "DR", "KYN", "KJT"], 1.0, 10),
    ("KJT-CSMT LOCAL", "passenger", ["KJT", "KYN", "DR", "CSMT"], 1.0, 11),
    ("CSMT-TNA LOCAL", "passenger", ["CSMT", "DR", "CLA", "TNA"], 1.0, 14),
    ("TNA-CSMT LOCAL", "passenger", ["TNA", "CLA", "DR", "CSMT"], 1.0, 15),
    ("KJT-KHPI LOCAL", "passenger", ["KJT", "KHPI"], 0.9, 16),
    ("KHPI-KJT LOCAL", "passenger", ["KHPI", "KJT"], 0.9, 17),
    ("CSMT-KYN FAST LOCAL", "passenger", ["CSMT", "BY", "DR", "GC", "TNA", "DI", "KYN"], 1.0, 22),
    ("KYN-CSMT FAST LOCAL", "passenger", ["KYN", "DI", "TNA", "GC", "DR", "BY", "CSMT"], 1.0, 23),
    # Harbour and Trans-Harbour lines
    ("CSMT-PNVL LOCAL", "passenger", ["CSMT", "VDLR", "VSH", "PNVL"], 1.0, 4),
    ("PNVL-CSMT LOCAL", "passenger", ["PNVL", "VSH", "VDLR", "CSMT"], 1.0, 5),
    ("CSMT-GMN LOCAL", "passenger", ["CSMT", "VDLR", "KCE", "BA", "ADH", "GMN"], 1.0, 18),
    ("GMN-CSMT LOCAL", "passenger", ["GMN", "ADH", "BA", "KCE", "VDLR", "CSMT"], 1.0, 19),
    ("TNA-PNVL LOCAL", "passenger", ["TNA", "SNCR", "NEU", "BEPR", "PNVL"], 1.0, 24),
    ("PNVL-TNA LOCAL", "passenger", ["PNVL", "BEPR", "NEU", "SNCR", "TNA"], 1.0, 25),
    ("CSMT-PNVL LOCAL", "passenger", ["CSMT", "VDLR", "VSH", "PNVL"], 1.0, 26),
    ("PNVL-CSMT LOCAL", "passenger", ["PNVL", "VSH", "VDLR", "CSMT"], 1.0, 27),
    ("BSR-PNVL MEMU", "passenger", ["BSR", "DIVA", "PNVL"], 1.0, 28),
    ("PNVL-BSR MEMU", "passenger", ["PNVL", "DIVA", "BSR"], 1.0, 29),
    # Long-distance trains out of Mumbai
    ("12124 DECCAN QUEEN", "passenger", ["PUNE", "LNL", "KJT", "KYN", "DR", "CSMT"], 1.2, 0),
    ("22105 INDRAYANI EXPRESS", "passenger", ["CSMT", "DR", "KYN", "KJT", "LNL", "PUNE"], 1.2, 30),
    ("22106 INDRAYANI EXPRESS", "passenger", ["PUNE", "LNL", "KJT", "KYN", "DR", "CSMT"], 1.2, 31),
    ("12127 INTERCITY EXPRESS", "passenger", ["CSMT", "DR", "KYN", "KJT", "LNL", "PUNE"], 1.2, 32),
    ("12128 INTERCITY EXPRESS", "passenger", ["PUNE", "LNL", "KJT", "KYN", "DR", "CSMT"], 1.2, 33),
    ("22119 TEJAS EXPRESS", "passenger", ["CSMT", "DR", "TNA", "PNVL", "ROHA", "KRMI"], 1.4, 34),
    ("22120 TEJAS EXPRESS", "passenger", ["KRMI", "ROHA", "PNVL", "TNA", "DR", "CSMT"], 1.4, 35),
    ("22223 VANDE BHARAT", "passenger", ["CSMT", "DR", "KYN", "KSRA", "IGP", "NK", "SNSI"], 1.5, 36),
    ("22224 VANDE BHARAT", "passenger", ["SNSI", "NK", "IGP", "KSRA", "KYN", "DR", "CSMT"], 1.5, 37),
    ("22225 VANDE BHARAT", "passenger", ["CSMT", "DR", "KYN", "KJT", "LNL", "PUNE", "SUR"], 1.5, 38),
    ("22226 VANDE BHARAT", "passenger", ["SUR", "PUNE", "LNL", "KJT", "KYN", "DR", "CSMT"], 1.5, 39),
    ("12109 PANCHAVATI EXPRESS", "passenger", ["CSMT", "DR", "KYN", "KSRA", "IGP", "NK", "MMR"], 1.2, 40),
    ("12110 PANCHAVATI EXPRESS", "passenger", ["MMR", "NK", "IGP", "KSRA", "KYN", "DR", "CSMT"], 1.2, 41),
    ("12901 GUJARAT MAIL", "passenger", ["DR", "BSR", "ADI"], 1.2, 42),
    ("12933 KARNAVATI EXPRESS", "passenger", ["MMCT", "BSR", "ADI"], 1.3, 44),
    ("12534 PUSHPAK EXPRESS", "passenger", ["CSMT", "DR", "KYN", "KSRA", "IGP", "BSL", "ET", "BPL", "VGLJ", "CNB", "LJN"], 1.3, 46),
    ("11301 UDYAN EXPRESS", "passenger", ["CSMT", "DR", "KYN", "KJT", "LNL", "PUNE", "SUR", "SBC"], 1.2, 48),
    ("12471 SWARAJ EXPRESS", "passenger", ["BDTS", "BSR", "RTM", "KOTA", "NDLS", "JAT", "SVDK"], 1.3, 50),
    # Freight: containers out of the port at Nhava Sheva, steel, and empties back
    ("FR-MUM-CONT-1", "freight", ["NHVSV", "PNVL", "DIVA", "BSR", "RTM", "KOTA", "TKD"], 0.75, 3),
    ("FR-MUM-CONT-2", "freight", ["NHVSV", "PNVL", "DIVA", "KYN", "KSRA", "IGP", "BSL", "NGP"], 0.75, 13),
    ("FR-MUM-STEEL-1", "freight", ["PEN", "PNVL", "DIVA", "KYN", "KSRA", "IGP", "MMR"], 0.7, 23),
    ("FR-MUM-EMPTY-1", "freight", ["BSR", "DIVA", "PNVL", "NHVSV"], 0.8, 33),
]

LUCKNOW = [
    # Long-distance trains through Lucknow
    ("12229 LUCKNOW MAIL", "passenger", ["LKO", "HRI", "MB", "NDLS"], 1.3, 0),
    ("12533 PUSHPAK EXPRESS", "passenger", ["LJN", "CNB", "VGLJ", "BPL", "ET", "BSL", "IGP", "KSRA", "KYN", "DR", "CSMT"], 1.3, 2),
    ("GKP-LKO VANDE BHARAT", "passenger", ["GKP", "AYC", "BBK", "LKO"], 1.6, 4),
    ("12230 LUCKNOW MAIL", "passenger", ["NDLS", "MB", "HRI", "LKO"], 1.3, 6),
    ("LKO-GKP VANDE BHARAT", "passenger", ["LKO", "BBK", "AYC", "GKP"], 1.6, 8),
    ("14228 VARUNA EXPRESS", "passenger", ["LKO", "SLN", "BSB"], 1.2, 10),
    ("14227 VARUNA EXPRESS", "passenger", ["BSB", "SLN", "LKO"], 1.2, 12),
    ("12391 SHRAMJEEVI EXPRESS", "passenger", ["RGD", "PNBE", "BSB", "SLN", "LKO", "MB", "NDLS"], 1.3, 14),
    # Local workings
    ("LKO-CNB MEMU", "passenger", ["LKO", "CPB", "CNB"], 1.0, 1),
    ("CNB-LKO MEMU", "passenger", ["CNB", "CPB", "LKO"], 1.0, 3),
    ("LKO-RBL PASSENGER", "passenger", ["LKO", "RBL"], 0.9, 5),
    ("RBL-LKO PASSENGER", "passenger", ["RBL", "LKO"], 0.9, 7),
    ("LJN-STP PASSENGER", "passenger", ["LJN", "STP"], 0.9, 9),
    ("STP-LJN PASSENGER", "passenger", ["STP", "LJN"], 0.9, 11),
    ("LKO-AYC MEMU", "passenger", ["LKO", "BBK", "AYC"], 1.0, 13),
    ("AYC-LKO MEMU", "passenger", ["AYC", "BBK", "LKO"], 1.0, 15),
    ("LKO-HRI MEMU", "passenger", ["LKO", "HRI"], 1.0, 17),
    ("HRI-LKO MEMU", "passenger", ["HRI", "LKO"], 1.0, 19),
    ("LKO-CNB MEMU", "passenger", ["LKO", "CPB", "CNB"], 1.0, 21),
    ("CNB-LKO MEMU", "passenger", ["CNB", "CPB", "LKO"], 1.0, 23),
    ("LKO-SLN PASSENGER", "passenger", ["LKO", "SLN"], 0.9, 25),
    ("SLN-LKO PASSENGER", "passenger", ["SLN", "LKO"], 0.9, 27),
    ("BBK-GD PASSENGER", "passenger", ["BBK", "GD"], 0.9, 29),
    ("GD-BBK PASSENGER", "passenger", ["GD", "BBK"], 0.9, 31),
    # Freight: coal to NTPC Unchahar, grain, fuel and cement into Lucknow
    ("FR-LKO-COAL-1", "freight", ["DDU", "PRYJ", "UCR"], 0.7, 2),
    ("FR-LKO-EMPTY-1", "freight", ["UCR", "PRYJ", "DDU"], 0.8, 12),
    ("FR-LKO-GRAIN-1", "freight", ["LDH", "MB", "HRI", "LKO"], 0.7, 16),
    ("FR-LKO-COAL-2", "freight", ["DDU", "PRYJ", "UCR"], 0.7, 22),
    ("FR-LKO-POL-1", "freight", ["MTJ", "CNB", "AMS"], 0.7, 26),
    ("FR-LKO-CEMENT-1", "freight", ["STA", "MKP", "PRYJ", "UCR", "RBL", "LKO"], 0.7, 34),
]

TIMETABLES = {"JK": JAMMU, "MUM": MUMBAI, "LKO": LUCKNOW}

CARGO = {
    "FR-JK-GRAIN-1": ("Grain", 140.0), "FR-JK-FUEL-1": ("Petroleum", 120.0), "FR-JK-GRAIN-2": ("Grain", 130.0),
    "FR-JK-EMPTY-1": ("Empty wagons", 40.0),
    "FR-MUM-CONT-1": ("Containers", 120.0), "FR-MUM-CONT-2": ("Containers", 120.0),
    "FR-MUM-STEEL-1": ("Steel", 150.0), "FR-MUM-EMPTY-1": ("Empty container flats", 35.0),
    "FR-LKO-COAL-1": ("Coal", 170.0), "FR-LKO-COAL-2": ("Coal", 165.0), "FR-LKO-EMPTY-1": ("Empty coal wagons", 40.0),
    "FR-LKO-GRAIN-1": ("Grain", 140.0), "FR-LKO-POL-1": ("Petroleum", 130.0), "FR-LKO-CEMENT-1": ("Cement", 155.0),
}
