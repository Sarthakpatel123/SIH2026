"""
Network Catalog: Single Main Network for Rail-Twin Simulation.

Defines fictional, game-themed railway sectors. Each server now has a
genuinely distinct track topology (not a relabeled copy of the same grid):

  - Sector Alpha   -> classic double-track grid (the original tutorial net)
  - Neo-Vanguard   -> radial hub-and-spoke with an outer ring ("spider web")
  - Frost-Peak     -> a single winding alpine trunk line with dead-end
                       mining spurs (sparse, mostly single-track)
  - Sol-Haven      -> a circular desert loop with a central hub and chords

Every server also has one dedicated freight-only corridor: a long,
high-capacity track that bypasses the passenger network entirely. Passenger
services are never auto-routed onto it; freight trains use it directly, and
it opens up for emergency relief traffic while a disaster is active.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional
from .models import Station, Edge
# The older city networks (network_mumbai.py, network_delhi.py and so on)
# were superseded by the national graph and are not registered here.
# Importing them only cost start-up time and logged a misleading
# "maharashtra_full.json is missing" warning on every start.
from .network_india_full import (INDIA_FULL_STATIONS, INDIA_FULL_EDGES, INDIA_FULL_TRAIN_SEED,
                                 INDIA_FULL_DEPOT, INDIA_FULL_DEFAULT_DISASTER_EDGE, INDIA_FULL_AREAS)


def _with_default_max_load(edges: List[Edge]) -> List[Edge]:
    """Fill in a track-capacity rating (tonnes) for any edge that doesn't
    already declare one, so every corridor shows a load capacity in the
    UI, not just the ones authored with an explicit rating. Dedicated
    freight-only corridors are rated higher (they exist specifically to
    carry heavy tonnage); ordinary double-track segments are rated higher
    than single-track ones.
    """
    for e in edges:
        if e.max_load <= 0:
            per_track = 340.0 if e.freight_only else 210.0
            e.max_load = per_track * max(1, e.capacity)
    return edges


@dataclass
class ServerSpec:
    id: str
    name: str
    code: str
    region_tag: str
    icon: str  # emoji / symbol
    description: str
    ping_ms: int
    stations: List[Station]
    edges_factory: any  # Callable returning fresh List[Edge]
    train_seed: List[Dict]
    default_disaster_edge: str
    default_disaster_type: str
    emergency_depot_id: str
    start_clock_min: float = 360.0
    recommended_cargo: List[str] = field(default_factory=lambda: ["Steel", "Electronics", "Machinery", "Grain"])
    # Disruption areas: stretches where several sections can fail at once,
    # each {"id", "name", "region", "stations": [station ids along the stretch]}.
    areas: List[Dict] = field(default_factory=list)


# =============================================================================
# SERVER 1: SECTOR ALPHA — METRO NEXUS (double-track grid)
# =============================================================================
SECTOR_ALPHA_STATIONS = [
    Station(id="A", name="North Yard", x=70, y=80, kind="yard", platforms=3),
    Station(id="B", name="Central Junction", x=270, y=80, kind="hub", platforms=4),
    Station(id="C", name="Riverside", x=480, y=80, kind="city", platforms=3),
    Station(id="H", name="Airport Terminal", x=700, y=80, kind="city", platforms=2),
    Station(id="D", name="Industrial Hub", x=70, y=250, kind="yard", platforms=3),
    Station(id="K", name="Mountain Depot", x=270, y=250, kind="depot", platforms=2),
    Station(id="E", name="City Center", x=480, y=250, kind="city", platforms=3),
    Station(id="I", name="Port Logistics", x=700, y=250, kind="yard", platforms=3),
    Station(id="G", name="West Yard", x=70, y=410, kind="yard", platforms=2),
    Station(id="F", name="Emergency Depot", x=270, y=410, kind="depot", platforms=2),
    Station(id="J", name="East Junction", x=480, y=410, kind="hub", platforms=3),
    Station(id="L", name="South Freight", x=700, y=410, kind="yard", platforms=3),
]

def make_sector_alpha_edges() -> List[Edge]:
    return [
        Edge(id="AB", from_id="A", to_id="B", length=8, capacity=2),
        Edge(id="BC", from_id="B", to_id="C", length=10, capacity=2),
        Edge(id="CH", from_id="C", to_id="H", length=9, capacity=2),
        Edge(id="BK", from_id="B", to_id="K", length=5, capacity=1),
        Edge(id="KE", from_id="K", to_id="E", length=7, capacity=2),
        Edge(id="BE", from_id="B", to_id="E", length=9, capacity=1),
        Edge(id="CE", from_id="C", to_id="E", length=6, capacity=1),
        Edge(id="EH", from_id="E", to_id="H", length=8, capacity=1),
        Edge(id="EI", from_id="E", to_id="I", length=7, capacity=2),
        Edge(id="AD", from_id="A", to_id="D", length=7, capacity=2),
        Edge(id="DK", from_id="D", to_id="K", length=6, capacity=1),
        Edge(id="DG", from_id="D", to_id="G", length=5, capacity=1),
        Edge(id="GF", from_id="G", to_id="F", length=6, capacity=1),
        Edge(id="KF", from_id="K", to_id="F", length=5, capacity=1),
        Edge(id="FJ", from_id="F", to_id="J", length=7, capacity=1),
        Edge(id="EJ", from_id="E", to_id="J", length=6, capacity=1),
        Edge(id="JI", from_id="J", to_id="I", length=7, capacity=1),
        Edge(id="JL", from_id="J", to_id="L", length=6, capacity=2),
        Edge(id="IL", from_id="I", to_id="L", length=5, capacity=1),
        Edge(id="JH", from_id="J", to_id="H", length=10, capacity=1),
        # Dedicated freight corridor: North Yard straight down to South Freight,
        # bypassing the whole passenger grid.
        Edge(id="A_L_FREIGHT", from_id="A", to_id="L", length=38, capacity=2, freight_only=True),
    ]

SECTOR_ALPHA_TRAIN_SEED = [
    dict(id="P-101", type="passenger", route=["A","B","C","E","H"], speed=0.16, dep_tick=0),
    dict(id="P-102", type="passenger", route=["H","E","B","A"], speed=0.16, dep_tick=3),
    dict(id="F-201", type="freight", route=["A","D","K","E","I"], speed=0.10, dep_tick=6),
    dict(id="F-202", type="freight", route=["G","D","K","B","C","E"], speed=0.10, dep_tick=9),
    dict(id="P-103", type="passenger", route=["L","J","E","B","K"], speed=0.16, dep_tick=12),
    dict(id="F-203", type="freight", route=["C","B","K","F","J","L"], speed=0.10, dep_tick=15),
    dict(id="P-104", type="passenger", route=["D","K","B","E","J"], speed=0.16, dep_tick=18),
    dict(id="P-105", type="passenger", route=["G","F","K","B","C","H"], speed=0.16, dep_tick=21),
    dict(id="F-204", type="freight", route=["I","E","K","D","G"], speed=0.10, dep_tick=24),
    dict(id="P-106", type="passenger", route=["C","E","J","L"], speed=0.16, dep_tick=27),
    dict(id="F-205", type="freight", route=["A","L","J"], speed=0.10, dep_tick=30),
]


# =============================================================================
# SERVER 2: NEO-VANGUARD — CYBER MEGAPORT & INDUSTRIAL SPIRE
# (radial hub-and-spoke with an outer ring — a "spider web" network)
# =============================================================================
NEO_VANGUARD_STATIONS = [
    Station(id="NXC", name="Nexus Central", x=380, y=230, kind="hub", platforms=4),
    Station(id="VTX", name="Vortex Hub", x=380, y=120, kind="hub", platforms=3),
    Station(id="NVP", name="Nova Megaport", x=560, y=230, kind="yard", platforms=4),
    Station(id="QNT", name="Quantum Depot", x=380, y=340, kind="depot", platforms=2),
    Station(id="ICW", name="Ironclad Works", x=200, y=230, kind="yard", platforms=3),
    Station(id="SPT", name="Spire Terminal", x=380, y=60, kind="city", platforms=3),
    Station(id="ZNC", name="Zenith City", x=590, y=110, kind="city", platforms=3),
    Station(id="HPY", name="Hyperion Yard", x=690, y=230, kind="yard", platforms=3),
    Station(id="OBS", name="Obsidian Logistics", x=590, y=350, kind="hub", platforms=3),
    Station(id="AEG", name="Aegis Emergency Bay", x=380, y=400, kind="depot", platforms=2),
    Station(id="TTF", name="Titan Foundry", x=170, y=350, kind="yard", platforms=3),
    Station(id="PLS", name="Pulse Gateway", x=80, y=230, kind="city", platforms=3),
]

def make_neo_vanguard_edges() -> List[Edge]:
    return [
        # Inner spokes radiating from the central hub
        Edge(id="NXC_VTX", from_id="NXC", to_id="VTX", length=6, capacity=2),
        Edge(id="NXC_NVP", from_id="NXC", to_id="NVP", length=7, capacity=2),
        Edge(id="NXC_QNT", from_id="NXC", to_id="QNT", length=6, capacity=2),
        Edge(id="NXC_ICW", from_id="NXC", to_id="ICW", length=6, capacity=2),

        # Outer spokes connecting inner satellites to the perimeter
        Edge(id="VTX_SPT", from_id="VTX", to_id="SPT", length=6, capacity=1),
        Edge(id="NVP_ZNC", from_id="NVP", to_id="ZNC", length=7, capacity=1),
        Edge(id="NVP_HPY", from_id="NVP", to_id="HPY", length=6, capacity=2),
        Edge(id="QNT_OBS", from_id="QNT", to_id="OBS", length=7, capacity=1),
        Edge(id="QNT_AEG", from_id="QNT", to_id="AEG", length=5, capacity=1),
        Edge(id="ICW_TTF", from_id="ICW", to_id="TTF", length=7, capacity=1),
        Edge(id="ICW_PLS", from_id="ICW", to_id="PLS", length=6, capacity=1),

        # Outer ring — the perimeter loop connecting adjacent outer stations
        Edge(id="SPT_ZNC", from_id="SPT", to_id="ZNC", length=8, capacity=1),
        Edge(id="ZNC_HPY", from_id="ZNC", to_id="HPY", length=8, capacity=1),
        Edge(id="HPY_OBS", from_id="HPY", to_id="OBS", length=9, capacity=1),
        Edge(id="OBS_AEG", from_id="OBS", to_id="AEG", length=8, capacity=1),
        Edge(id="AEG_TTF", from_id="AEG", to_id="TTF", length=8, capacity=1),
        Edge(id="TTF_PLS", from_id="TTF", to_id="PLS", length=8, capacity=1),
        Edge(id="PLS_SPT", from_id="PLS", to_id="SPT", length=9, capacity=1),

        # Dedicated freight corridor: a long bypass arcing around the south
        # perimeter, straight from the foundry to the megaport yard, entirely
        # avoiding Nexus Central.
        Edge(id="TTF_HPY_FREIGHT", from_id="TTF", to_id="HPY", length=44, capacity=2, freight_only=True),
    ]

NEO_VANGUARD_TRAIN_SEED = [
    dict(id="NV-101", type="passenger", route=["ICW","NXC","VTX","SPT","ZNC"], speed=0.18, dep_tick=0),
    dict(id="NV-102", type="passenger", route=["ZNC","SPT","VTX","NXC","ICW"], speed=0.18, dep_tick=3),
    dict(id="NF-201", type="freight", route=["ICW","TTF","HPY","NVP"], speed=0.11, dep_tick=6),
    dict(id="NF-202", type="freight", route=["PLS","TTF","HPY","OBS"], speed=0.11, dep_tick=9),
    dict(id="NV-103", type="passenger", route=["OBS","QNT","NXC","VTX"], speed=0.18, dep_tick=12),
    dict(id="NF-203", type="freight", route=["AEG","QNT","NXC","ICW","TTF"], speed=0.11, dep_tick=15),
    dict(id="NV-104", type="passenger", route=["HPY","NVP","NXC","QNT","OBS"], speed=0.18, dep_tick=18),
    dict(id="NV-105", type="passenger", route=["TTF","PLS","ICW","NXC","VTX"], speed=0.18, dep_tick=21),
    dict(id="NF-204", type="freight", route=["HPY","OBS","AEG","TTF"], speed=0.11, dep_tick=24),
    dict(id="NV-106", type="passenger", route=["SPT","ZNC","HPY","OBS"], speed=0.18, dep_tick=27),
]


# =============================================================================
# SERVER 3: FROST-PEAK — ALPINE MINERAL & GLACIER CORRIDOR
# (a single winding switchback trunk line with dead-end mining spurs —
# sparse, mostly single-track, no grid crossbars)
# =============================================================================
FROST_PEAK_STATIONS = [
    Station(id="GLB", name="Glacier Bay", x=60, y=130, kind="yard", platforms=3),
    Station(id="CSM", name="Crystal Mine", x=151, y=330, kind="yard", platforms=3),
    Station(id="SMJ", name="Summit Junction", x=243, y=130, kind="hub", platforms=4),
    Station(id="AVD", name="Avalanche Depot", x=334, y=330, kind="depot", platforms=2),
    Station(id="ART", name="Aurora Terminal", x=426, y=130, kind="city", platforms=3),
    Station(id="VLK", name="Valkyrie Station", x=517, y=330, kind="city", platforms=3),
    Station(id="CBR", name="Cobalt Ridge", x=609, y=130, kind="hub", platforms=3),
    Station(id="BLZ", name="Blizzard Basin", x=700, y=330, kind="city", platforms=2),
    Station(id="SLT", name="Solitude Outpost", x=60, y=330, kind="yard", platforms=2),
    Station(id="BOR", name="Borealis Depot", x=243, y=330, kind="depot", platforms=2),
    Station(id="ICY", name="Icefall Yard", x=426, y=330, kind="yard", platforms=3),
    Station(id="SLV", name="Silver Valley", x=609, y=330, kind="yard", platforms=3),
]

def make_frost_peak_edges() -> List[Edge]:
    return [
        # The winding switchback trunk — the only way through the mountains
        Edge(id="GLB_CSM", from_id="GLB", to_id="CSM", length=9, capacity=1),
        Edge(id="CSM_SMJ", from_id="CSM", to_id="SMJ", length=9, capacity=2),
        Edge(id="SMJ_AVD", from_id="SMJ", to_id="AVD", length=9, capacity=1),
        Edge(id="AVD_ART", from_id="AVD", to_id="ART", length=9, capacity=1),
        Edge(id="ART_VLK", from_id="ART", to_id="VLK", length=9, capacity=1),
        Edge(id="VLK_CBR", from_id="VLK", to_id="CBR", length=9, capacity=2),
        Edge(id="CBR_BLZ", from_id="CBR", to_id="BLZ", length=9, capacity=1),

        # Dead-end mining/depot spurs off the trunk hubs
        Edge(id="GLB_SLT", from_id="GLB", to_id="SLT", length=6, capacity=1),
        Edge(id="SMJ_BOR", from_id="SMJ", to_id="BOR", length=6, capacity=1),
        Edge(id="ART_ICY", from_id="ART", to_id="ICY", length=6, capacity=1),
        Edge(id="CBR_SLV", from_id="CBR", to_id="SLV", length=6, capacity=1),

        # Dedicated freight corridor: a long heavy-haul ore line running
        # beneath the whole switchback, straight from Solitude Outpost to
        # Silver Valley, entirely bypassing the passenger trunk.
        Edge(id="SLT_SLV_FREIGHT", from_id="SLT", to_id="SLV", length=62, capacity=2, freight_only=True),
    ]

FROST_PEAK_TRAIN_SEED = [
    dict(id="FP-101", type="passenger", route=["GLB","CSM","SMJ","AVD","ART","VLK","CBR","BLZ"], speed=0.15, dep_tick=0),
    dict(id="FP-102", type="passenger", route=["BLZ","CBR","VLK","ART","AVD","SMJ","CSM","GLB"], speed=0.15, dep_tick=3),
    dict(id="FF-201", type="freight", route=["SLT","SLV"], speed=0.10, dep_tick=6),
    dict(id="FF-202", type="freight", route=["GLB","SLT","SLV","CBR"], speed=0.10, dep_tick=9),
    dict(id="FP-103", type="passenger", route=["BOR","SMJ","AVD","ART"], speed=0.15, dep_tick=12),
    dict(id="FF-203", type="freight", route=["ICY","ART","AVD","SMJ","BOR"], speed=0.10, dep_tick=15),
    dict(id="FP-104", type="passenger", route=["CSM","SMJ","AVD","ART","VLK"], speed=0.15, dep_tick=18),
    dict(id="FP-105", type="passenger", route=["SLT","GLB","CSM","SMJ","AVD"], speed=0.15, dep_tick=21),
    dict(id="FF-204", type="freight", route=["SLV","CBR","VLK","ART","ICY"], speed=0.10, dep_tick=24),
    dict(id="FP-106", type="passenger", route=["ART","VLK","CBR","BLZ"], speed=0.15, dep_tick=27),
]


# =============================================================================
# SERVER 4: SOL-HAVEN — BADLANDS & SOLAR REFINERY GRID
# (a circular desert loop around a central hub, with three cross-desert
# chords — no rectilinear grid at all)
# =============================================================================
SOL_HAVEN_STATIONS = [
    Station(id="SBT", name="Sunburst Terminal", x=680, y=230, kind="yard", platforms=3),
    Station(id="MRJ", name="Mirage Junction", x=605, y=335, kind="hub", platforms=4),
    Station(id="DNC", name="Dune City", x=432, y=393, kind="city", platforms=3),
    Station(id="CYF", name="Canyon Freight", x=230, y=375, kind="yard", platforms=3),
    Station(id="SND", name="Sandstone Depot", x=100, y=285, kind="depot", platforms=2),
    Station(id="NOM", name="Nomad Depot", x=100, y=175, kind="depot", platforms=2),
    Station(id="SCA", name="Scrapyard Alpha", x=230, y=93, kind="yard", platforms=2),
    Station(id="OSH", name="Oasis Hub", x=432, y=73, kind="city", platforms=3),
    Station(id="SLR", name="Sol Refinery", x=605, y=131, kind="city", platforms=3),
    Station(id="RTV", name="Rust Valley", x=400, y=230, kind="hub", platforms=3),
    Station(id="HLY", name="Helios Energy Yard", x=280, y=230, kind="yard", platforms=3),
    Station(id="SFS", name="Starfall Siding", x=500, y=230, kind="yard", platforms=3),
]

def make_sol_haven_edges() -> List[Edge]:
    return [
        # The perimeter loop — full circle around the badlands
        Edge(id="SBT_MRJ", from_id="SBT", to_id="MRJ", length=9, capacity=2),
        Edge(id="MRJ_DNC", from_id="MRJ", to_id="DNC", length=9, capacity=2),
        Edge(id="DNC_CYF", from_id="DNC", to_id="CYF", length=9, capacity=2),
        Edge(id="CYF_SND", from_id="CYF", to_id="SND", length=9, capacity=2),
        Edge(id="SND_NOM", from_id="SND", to_id="NOM", length=8, capacity=2),
        Edge(id="NOM_SCA", from_id="NOM", to_id="SCA", length=9, capacity=2),
        Edge(id="SCA_OSH", from_id="SCA", to_id="OSH", length=9, capacity=2),
        Edge(id="OSH_SLR", from_id="OSH", to_id="SLR", length=9, capacity=2),
        Edge(id="SLR_SBT", from_id="SLR", to_id="SBT", length=9, capacity=2),

        # Cross-desert chords through the central hub
        Edge(id="RTV_HLY", from_id="RTV", to_id="HLY", length=5, capacity=1),
        Edge(id="HLY_SND", from_id="HLY", to_id="SND", length=7, capacity=1),
        Edge(id="RTV_SFS", from_id="RTV", to_id="SFS", length=5, capacity=1),
        Edge(id="SFS_SLR", from_id="SFS", to_id="SLR", length=7, capacity=1),
        Edge(id="RTV_DNC", from_id="RTV", to_id="DNC", length=8, capacity=1),
        Edge(id="RTV_OSH", from_id="RTV", to_id="OSH", length=8, capacity=1),

        # Dedicated freight corridor: a long express line cutting straight
        # across the basin from the sandstone depot to the solar refinery,
        # skipping the entire loop and the central hub.
        Edge(id="SND_SLR_FREIGHT", from_id="SND", to_id="SLR", length=48, capacity=2, freight_only=True),
    ]

SOL_HAVEN_TRAIN_SEED = [
    dict(id="SH-101", type="passenger", route=["SBT","MRJ","DNC","CYF","SND"], speed=0.16, dep_tick=0),
    dict(id="SH-102", type="passenger", route=["SND","CYF","DNC","MRJ","SBT"], speed=0.16, dep_tick=3),
    dict(id="SF-201", type="freight", route=["SND","SLR","SBT"], speed=0.10, dep_tick=6),
    dict(id="SF-202", type="freight", route=["SCA","NOM","SND","SLR","OSH"], speed=0.10, dep_tick=9),
    dict(id="SH-103", type="passenger", route=["OSH","RTV","DNC","MRJ","SBT"], speed=0.16, dep_tick=12),
    dict(id="SF-203", type="freight", route=["DNC","RTV","HLY","SND","NOM"], speed=0.10, dep_tick=15),
    dict(id="SH-104", type="passenger", route=["CYF","SND","NOM","SCA","OSH"], speed=0.16, dep_tick=18),
    dict(id="SH-105", type="passenger", route=["SCA","OSH","RTV","SFS","SLR"], speed=0.16, dep_tick=21),
    dict(id="SF-204", type="freight", route=["OSH","SCA","NOM","SND","CYF"], speed=0.10, dep_tick=24),
    dict(id="SH-106", type="passenger", route=["DNC","CYF","SND","NOM"], speed=0.16, dep_tick=27),
]


# =============================================================================
# REGISTRY DICTIONARY
# =============================================================================
# =============================================================================
# SINGLE MAIN NETWORK
# =============================================================================
# Deliberately keep one unified network while the national model is being
# developed. Regional zones are not registered, so a station can never be
# claimed by a competing regional engine. They can be reintroduced later once
# the national graph has been deliberately partitioned.
SERVERS_REGISTRY: Dict[str, ServerSpec] = {
    # The real national model remains the ONE and ONLY geographic network.
    "india_full": ServerSpec(
        id="india_full",
        name="India Rail Network — Full Geographic",
        code="IN-FULL",
        region_tag="India",
        icon="🇮🇳",
        description="Nationwide geographic rail graph built from the full-India OSM station + track extract. This is the unified main network.",
        ping_ms=30,
        stations=INDIA_FULL_STATIONS,
        edges_factory=lambda: _with_default_max_load([Edge(**e.to_dict()) for e in INDIA_FULL_EDGES]),
        train_seed=INDIA_FULL_TRAIN_SEED,
        default_disaster_edge=INDIA_FULL_DEFAULT_DISASTER_EDGE,
        default_disaster_type="flood",
        emergency_depot_id=INDIA_FULL_DEPOT,
        recommended_cargo=["Steel", "Electronics", "Machinery", "Grain", "Textiles", "Cotton", "Sugar", "Mangoes", "Fish", "Coal"],
        areas=INDIA_FULL_AREAS,
    ),

    # These two are intentionally FAKE / DEMO servers. They are small synthetic
    # networks used only for presentations and testing the control features.
    # They are not geographic zones and never participate in the India map.
    "sector_alpha": ServerSpec(
        id="sector_alpha",
        name="Sector Alpha — Demo Control Grid",
        code="DEMO-01",
        region_tag="DEMO",
        icon="⚡",
        description="Synthetic double-track demonstration network for showcasing dispatch, routing, freight and incident handling.",
        ping_ms=12,
        stations=SECTOR_ALPHA_STATIONS,
        edges_factory=lambda: _with_default_max_load(make_sector_alpha_edges()),
        train_seed=SECTOR_ALPHA_TRAIN_SEED,
        default_disaster_edge="BC",
        default_disaster_type="flood",
        emergency_depot_id="F",
        recommended_cargo=["Steel", "Electronics", "Machinery", "Grain"],
        areas=[
            {"id": "alpha-north", "name": "North line: North Yard - Airport Terminal", "stations": ["A", "B", "C", "H"]},
            {"id": "alpha-spine", "name": "Middle line: Industrial Hub - Port Logistics", "stations": ["D", "K", "E", "I"]},
            {"id": "alpha-south", "name": "South line: West Yard - South Freight", "stations": ["G", "F", "J", "L"]},
        ],
    ),
    "neo_vanguard": ServerSpec(
        id="neo_vanguard",
        name="Neo-Vanguard — Demo Industrial Network",
        code="DEMO-02",
        region_tag="DEMO",
        icon="◈",
        description="Synthetic radial-and-ring demonstration network for showcasing congestion, freight corridors and emergency rerouting.",
        ping_ms=18,
        stations=NEO_VANGUARD_STATIONS,
        edges_factory=lambda: _with_default_max_load(make_neo_vanguard_edges()),
        train_seed=NEO_VANGUARD_TRAIN_SEED,
        default_disaster_edge="NXC_VTX",
        default_disaster_type="track_failure",
        emergency_depot_id="AEG",
        recommended_cargo=["Steel", "Machinery", "Electronics", "Coal"],
        areas=[
            {"id": "nv-spine", "name": "Spine: Spire Terminal - Quantum Depot", "stations": ["SPT", "VTX", "NXC", "QNT"]},
            {"id": "nv-ring-east", "name": "Outer ring east: Spire Terminal - Obsidian Logistics",
             "stations": ["SPT", "ZNC", "HPY", "OBS"]},
            {"id": "nv-ring-west", "name": "Outer ring west: Aegis Emergency Bay - Spire Terminal",
             "stations": ["AEG", "TTF", "PLS", "SPT"]},
        ],
    ),
}

DEFAULT_SERVER_ID = "india_full"

# IMPORTANT: only the real India network is exposed on the geographic world
# map. The two demo servers exist solely in the server picker/control view.
GEO_SERVER_IDS: List[str] = [DEFAULT_SERVER_ID]


def get_server_spec(server_id: str) -> ServerSpec:
    return SERVERS_REGISTRY.get(server_id, SERVERS_REGISTRY[DEFAULT_SERVER_ID])


_TRACK_COUNTS: Dict[str, int] = {}


def _track_count(spec: ServerSpec) -> int:
    # edges_factory() deep-copies every edge (10k+ for India); count once.
    if spec.id not in _TRACK_COUNTS:
        _TRACK_COUNTS[spec.id] = len(spec.edges_factory())
    return _TRACK_COUNTS[spec.id]


def list_servers_info() -> List[Dict]:
    return [
        {
            "id": s.id,
            "name": s.name,
            "code": s.code,
            "region_tag": s.region_tag,
            "icon": s.icon,
            "description": s.description,
            "ping_ms": s.ping_ms,
            "stations_count": len(s.stations),
            "tracks_count": _track_count(s),
            "cargo_options": s.recommended_cargo,
            "default_disaster_edge": s.default_disaster_edge,
            "default_disaster_type": s.default_disaster_type,
        }
        for s in SERVERS_REGISTRY.values()
    ]
