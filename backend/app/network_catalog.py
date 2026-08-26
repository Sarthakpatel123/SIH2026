"""
Network Catalog: Multi-Server Registry for Rail-Twin Simulation.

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
from .network_mumbai import MUMBAI_STATIONS, make_mumbai_edges, MUMBAI_TRAIN_SEED
from .network_chennai import CHENNAI_STATIONS, make_chennai_edges, CHENNAI_TRAIN_SEED
from .network_delhi import DELHI_STATIONS, make_delhi_edges, DELHI_TRAIN_SEED
from .network_northern import NORTHERN_STATIONS, make_northern_edges, NORTHERN_TRAIN_SEED
from .network_delhi_lucknow import DELHI_LUCKNOW_STATIONS, make_delhi_lucknow_edges, DELHI_LUCKNOW_TRAIN_SEED
from .network_delhi_mumbai import DELHI_MUMBAI_STATIONS, make_delhi_mumbai_edges, DELHI_MUMBAI_TRAIN_SEED
from .network_mumbai_pune_solapur import MUMBAI_PUNE_SOLAPUR_STATIONS, make_mumbai_pune_solapur_edges, MUMBAI_PUNE_SOLAPUR_TRAIN_SEED
from .network_konkan_maharashtra import KONKAN_MAHARASHTRA_STATIONS, make_konkan_maharashtra_edges, KONKAN_MAHARASHTRA_TRAIN_SEED
from .network_maharashtra_master import MAHARASHTRA_MASTER_STATIONS, make_maharashtra_master_edges, MAHARASHTRA_MASTER_TRAIN_SEED
from .network_maharashtra_full import MAHARASHTRA_FULL_STATIONS, MAHARASHTRA_FULL_EDGES, MAHARASHTRA_FULL_TRAIN_SEED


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
    dict(id="P-105", type="passenger", route=["G","F","K","B","H"], speed=0.16, dep_tick=21),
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
SERVERS_REGISTRY: Dict[str, ServerSpec] = {
    "sector_alpha": ServerSpec(
        id="sector_alpha",
        name="Sector Alpha Nexus",
        code="SEC-01",
        region_tag="ORIGIN SECTOR",
        icon="🌐",
        description="The foundational double-track grid connecting North Yard, Central Junction, and Airport Terminal, with a long north-south freight bypass.",
        ping_ms=14,
        stations=SECTOR_ALPHA_STATIONS,
        edges_factory=lambda: _with_default_max_load(make_sector_alpha_edges()),
        train_seed=SECTOR_ALPHA_TRAIN_SEED,
        default_disaster_edge="BC",
        default_disaster_type="flood",
        emergency_depot_id="F",
        start_clock_min=360.0,
        recommended_cargo=["Steel", "Grain", "Machinery", "Electronics", "Chemicals"],
    ),
    "neo_vanguard": ServerSpec(
        id="neo_vanguard",
        name="Neo-Vanguard Spire & Port",
        code="NV-02",
        region_tag="CYBER MEGAPORT",
        icon="⚡",
        description="A radial hub-and-spoke web around Nexus Central with an outer ring line, plus a freight bypass arcing clear around the south perimeter.",
        ping_ms=18,
        stations=NEO_VANGUARD_STATIONS,
        edges_factory=lambda: _with_default_max_load(make_neo_vanguard_edges()),
        train_seed=NEO_VANGUARD_TRAIN_SEED,
        default_disaster_edge="NXC_VTX",
        default_disaster_type="track_failure",
        emergency_depot_id="AEG",
        start_clock_min=360.0,
        recommended_cargo=["Hyper-Batteries", "Microchips", "Quantum Cores", "Nanites", "Cybernetics"],
    ),
    "frost_peak": ServerSpec(
        id="frost_peak",
        name="Frost-Peak Alpine Lines",
        code="FP-03",
        region_tag="ALPINE BASIN",
        icon="🏔️",
        description="A single winding switchback trunk through the glaciers with dead-end mining spurs, plus a long heavy-haul freight line running beneath the whole pass.",
        ping_ms=25,
        stations=FROST_PEAK_STATIONS,
        edges_factory=lambda: _with_default_max_load(make_frost_peak_edges()),
        train_seed=FROST_PEAK_TRAIN_SEED,
        default_disaster_edge="AVD_ART",
        default_disaster_type="flood",
        emergency_depot_id="BOR",
        start_clock_min=360.0,
        recommended_cargo=["Cobalt Ore", "Cryo-Fuel", "Raw Titanium", "Heavy Timber", "Thermal Plasma"],
    ),
    "sol_haven": ServerSpec(
        id="sol_haven",
        name="Sol-Haven Solar Refinery",
        code="SH-04",
        region_tag="SOLAR BADLANDS",
        icon="🏜️",
        description="A circular desert loop around the central Rust Valley hub with cross-basin chords, plus a long freight express cutting straight across the sand.",
        ping_ms=22,
        stations=SOL_HAVEN_STATIONS,
        edges_factory=lambda: _with_default_max_load(make_sol_haven_edges()),
        train_seed=SOL_HAVEN_TRAIN_SEED,
        default_disaster_edge="MRJ_DNC",
        default_disaster_type="track_failure",
        emergency_depot_id="NOM",
        start_clock_min=360.0,
        recommended_cargo=["Solar Cells", "Refined Fuel", "Silica Quartz", "Rare Earths", "Scrap Metal"],
    ),
    "mumbai_suburban": ServerSpec(
        id="mumbai_suburban",
        name="Mumbai Suburban",
        code="MUM-01",
        region_tag="Western Railway",
        icon="🚆",
        description="Real Mumbai Suburban Railway topology -- real station "
                     "positions and real connectivity (68 stations, 96 tracks), "
                     "smoothed track curves, simulated (proxy) train traffic.",
        ping_ms=18,
        stations=MUMBAI_STATIONS,
        edges_factory=lambda: _with_default_max_load(make_mumbai_edges()),
        train_seed=MUMBAI_TRAIN_SEED,
        default_disaster_edge="E011",       # Kurla Jn <-> Lokmanya Tilak Term, a real Central Line trunk junction
        default_disaster_type="flood",
        emergency_depot_id="LTT",           # Lokmanya Tilak Terminus -- a real terminus/yard station
        recommended_cargo=["Steel", "Electronics", "Machinery", "Grain", "Textiles"],
    ),
    "chennai_south": ServerSpec(
        id="chennai_south",
        name="Chennai South Line",
        code="CHN-01",
        region_tag="Southern Railway",
        icon="🚆",
        description="Chennai Beach -> Tambaram -> Vandalur -- real station "
                     "names and real stop order (Wikipedia-verified), 8 of "
                     "20 stations at exact real coordinates, the rest "
                     "linearly interpolated between them. Lower position "
                     "fidelity than Mumbai (no route-polyline reconstruction "
                     "for this zone); simulated train traffic.",
        ping_ms=22,
        stations=CHENNAI_STATIONS,
        edges_factory=lambda: _with_default_max_load(make_chennai_edges()),
        train_seed=CHENNAI_TRAIN_SEED,
        default_disaster_edge="CH016",   # Chromepet <-> Tambaram Sanatorium, a real hub-to-hub section
        default_disaster_type="flood",
        emergency_depot_id="TBM",        # Tambaram -- a real terminus/major yard station
        recommended_cargo=["Steel", "Electronics", "Machinery", "Grain", "Textiles"],
    ),
    "delhi_ring": ServerSpec(
        id="delhi_ring",
        name="Delhi Ring Railway",
        code="DEL-01",
        region_tag="Northern Railway",
        icon="🚆",
        description="The real ~35km Delhi Ring Railway loop -- 21 real "
                     "stations in real clockwise order starting at Hazrat "
                     "Nizamuddin, 12 of 21 at exact real coordinates, the "
                     "rest linearly interpolated between them. Same "
                     "fidelity tier as Chennai South (below Mumbai's "
                     "route-reconstructed topology); the only real zone "
                     "that's a genuine closed loop, not a line. Simulated "
                     "train traffic.",
        ping_ms=25,
        stations=DELHI_STATIONS,
        edges_factory=lambda: _with_default_max_load(make_delhi_edges()),
        train_seed=DELHI_TRAIN_SEED,
        default_disaster_edge="DL017",   # Sadar Bazar <-> New Delhi, a real central-loop section
        default_disaster_type="flood",
        emergency_depot_id="NDLS",       # New Delhi -- the real principal hub of the loop
        recommended_cargo=["Steel", "Electronics", "Machinery", "Grain", "Textiles"],
    ),
    "northern_trunk": ServerSpec(
        id="northern_trunk",
        name="Northern Trunk (Delhi-Amritsar)",
        code="NR-01",
        region_tag="Northern Railway",
        icon="🚆",
        description="The real Delhi Jn -> Ambala Cantt -> Ludhiana -> "
                     "Jalandhar -> Amritsar main line -- Northern Railway's "
                     "principal trunk route across 3 of its 5 divisions. "
                     "26 real stations in real order, 13 of 26 at exact "
                     "real coordinates (vs. 12/21 for Delhi Ring), the "
                     "rest linearly interpolated between them. A single "
                     "linear corridor (~438km reconstructed), not a loop. "
                     "First slice of Northern Railway's ~763 real "
                     "stations -- not the whole zone. Simulated train "
                     "traffic.",
        ping_ms=24,
        stations=NORTHERN_STATIONS,
        edges_factory=lambda: _with_default_max_load(make_northern_edges()),
        train_seed=NORTHERN_TRAIN_SEED,
        default_disaster_edge="NR016",   # Ambala Cantt <-> Rajpura Jn, a real trunk section
        default_disaster_type="flood",
        emergency_depot_id="UMB",        # Ambala Cantt Jn -- the real hinge between Delhi-Kalka and Ambala-Attari lines
        recommended_cargo=["Steel", "Electronics", "Machinery", "Grain", "Textiles"],
    ),
    "delhi_lucknow_trunk": ServerSpec(
        id="delhi_lucknow_trunk",
        name="Delhi-Lucknow Trunk",
        code="NR-02",
        region_tag="Northern Railway",
        icon="🚆",
        description="The real Delhi Jn -> Ghaziabad -> Hapur -> Moradabad "
                     "-> Bareilly -> Shahjahanpur -> Hardoi -> Lucknow "
                     "Charbagh route -- Northern Railway's second major "
                     "trunk, reaching from the Delhi-Moradabad line into "
                     "the Lucknow-Moradabad line and NR's Lucknow "
                     "division. 18 real stations in real order, 16 of 18 "
                     "(89%) at exact real coordinates -- the highest "
                     "verified-coordinate ratio of any zone so far (vs. "
                     "13/26 for the Delhi-Amritsar Northern Trunk). A "
                     "single linear corridor (~531km reconstructed), not "
                     "a loop. Second slice of Northern Railway, running "
                     "as its own server alongside the Delhi-Amritsar "
                     "trunk. Simulated train traffic.",
        ping_ms=24,
        stations=DELHI_LUCKNOW_STATIONS,
        edges_factory=lambda: _with_default_max_load(make_delhi_lucknow_edges()),
        train_seed=DELHI_LUCKNOW_TRAIN_SEED,
        default_disaster_edge="DL008",   # Rampur Jn <-> Bareilly Jn, a real trunk section
        default_disaster_type="flood",
        emergency_depot_id="MB",         # Moradabad Jn -- the real Northern Railway divisional HQ on this line
        recommended_cargo=["Steel", "Electronics", "Machinery", "Grain", "Textiles"],
    ),
    "delhi_mumbai_trunk": ServerSpec(
        id="delhi_mumbai_trunk",
        name="Delhi-Mumbai Trunk",
        code="GIPR-01",
        region_tag="Multi-zone Trunk",
        icon="🚆",
        description="The real Delhi Jn -> Mathura -> Agra -> Gwalior -> "
                     "Jhansi -> Bhopal -> Itarsi -> Bhusaval -> Manmad -> "
                     "Kalyan -> Mumbai CST route -- the historic Great "
                     "Indian Peninsula Railway main line, India's "
                     "original 1853 trunk corridor. 18 real stations in "
                     "real order, all 18 (100%) at exact real "
                     "coordinates -- the highest verified-coordinate "
                     "ratio of any zone built so far, no interpolated "
                     "stations. A single linear corridor (~1412km "
                     "reconstructed via haversine, consistent with the "
                     "real ~1384km route). Terminates at Kalyan Jn and "
                     "Mumbai CST using the same real coordinates as the "
                     "existing Mumbai Suburban zone, so the two zones "
                     "visually meet on the India map -- though each "
                     "still runs its own independent simulation engine, "
                     "not a merged one. One of two major real "
                     "Delhi-Mumbai routes (this is the historic GIPR "
                     "route via Bhopal, not the Kota-Ratlam-Vadodara "
                     "Western Railway route). Simulated train traffic.",
        ping_ms=28,
        stations=DELHI_MUMBAI_STATIONS,
        edges_factory=lambda: _with_default_max_load(make_delhi_mumbai_edges()),
        train_seed=DELHI_MUMBAI_TRAIN_SEED,
        default_disaster_edge="DM011",   # Itarsi Jn <-> Khandwa Jn, a real trunk section
        default_disaster_type="flood",
        emergency_depot_id="BSL",        # Bhusaval Jn -- the real Central Railway divisional HQ on this line
        recommended_cargo=["Steel", "Electronics", "Machinery", "Grain", "Textiles", "Cotton"],
    ),
    "mumbai_pune_solapur": ServerSpec(
        id="mumbai_pune_solapur",
        name="Mumbai-Pune-Solapur Line",
        code="CR-02",
        region_tag="Maharashtra",
        icon="🚆",
        description="The real Mumbai CST -> Kalyan Jn -> Karjat -> "
                     "Lonavala -> Pune Jn -> Daund Jn -> Kurduvadi Jn -> "
                     "Solapur route -- the other half of the original "
                     "1853 Great Indian Peninsula Railway network, "
                     "climbing the Bhor Ghat out of Karjat and running "
                     "on to the Deccan plateau. First piece of the "
                     "state-wise build-out: entirely within Maharashtra. "
                     "8 real stations in real order, all 8 (100%) at "
                     "exact real coordinates, no interpolated stations. "
                     "A single linear corridor (~403km reconstructed via "
                     "haversine -- runs shorter than the ~448km rail "
                     "distance because the Bhor Ghat climb is unusually "
                     "curved, more than haversine can capture). Shares "
                     "Kalyan Jn and Mumbai CST coordinates with the "
                     "existing Mumbai Suburban zone and the Delhi-Mumbai "
                     "trunk, so all three meet visually on the India map "
                     "-- still its own independent simulation engine. "
                     "Simulated train traffic.",
        ping_ms=26,
        stations=MUMBAI_PUNE_SOLAPUR_STATIONS,
        edges_factory=lambda: _with_default_max_load(make_mumbai_pune_solapur_edges()),
        train_seed=MUMBAI_PUNE_SOLAPUR_TRAIN_SEED,
        default_disaster_edge="MPS003",  # Karjat <-> Lonavala, the real Bhor Ghat climb
        default_disaster_type="flood",
        emergency_depot_id="PUNE",       # Pune Jn -- the real Central Railway divisional HQ on this line
        recommended_cargo=["Steel", "Electronics", "Machinery", "Grain", "Textiles", "Cotton", "Sugar"],
    ),
    "maharashtra_full": ServerSpec(
        id="maharashtra_full",
        name="Maharashtra Rail Network — Full Geographic",
        code="MH-FULL",
        region_tag="Maharashtra",
        icon="🚆",
        description="Full Maharashtra geographic rail graph built from georeferenced Indian railway station and track data, filtered against the supplied Maharashtra district polygons. Track geometry is preserved from the source network; no synthetic straight-line edges are used.",
        ping_ms=25,
        stations=MAHARASHTRA_FULL_STATIONS,
        edges_factory=lambda: _with_default_max_load([Edge(**e.to_dict()) for e in MAHARASHTRA_FULL_EDGES]),
        train_seed=MAHARASHTRA_FULL_TRAIN_SEED,
        default_disaster_edge=MAHARASHTRA_FULL_EDGES[0].id if MAHARASHTRA_FULL_EDGES else "",
        default_disaster_type="flood",
        emergency_depot_id=MAHARASHTRA_FULL_STATIONS[0].id if MAHARASHTRA_FULL_STATIONS else "",
        recommended_cargo=["Steel","Electronics","Machinery","Grain","Textiles","Cotton","Sugar","Mangoes","Fish"],
    ),
    "maharashtra_master": ServerSpec(
        id="maharashtra_master",
        name="Maharashtra Rail Network",
        code="MH-STATE",
        region_tag="Maharashtra",
        icon="🚆",
        description="Unified Maharashtra network integrating the verified Mumbai suburban, Mumbai-Pune-Solapur, Konkan Maharashtra and Maharashtra segment of the Delhi-Mumbai datasets. Shared stations are deduplicated so the corridors meet as one operational graph. This is the current verified project data expansion, not a synthetic statewide reconstruction.",
        ping_ms=25,
        stations=MAHARASHTRA_MASTER_STATIONS,
        edges_factory=lambda: _with_default_max_load(make_maharashtra_master_edges()),
        train_seed=MAHARASHTRA_MASTER_TRAIN_SEED,
        default_disaster_edge="KR-KKR003",
        default_disaster_type="flood",
        emergency_depot_id="PUNE",
        recommended_cargo=["Steel", "Electronics", "Machinery", "Grain", "Textiles", "Cotton", "Sugar", "Mangoes", "Fish"],
    ),
    "konkan_maharashtra": ServerSpec(
        id="konkan_maharashtra",
        name="Konkan Railway (Maharashtra)",
        code="KR-01",
        region_tag="Maharashtra",
        icon="🚆",
        description="The real Panvel -> Roha -> Mangaon -> Khed -> "
                     "Chiplun -> Sangameshwar Road -> Ratnagiri -> Rajapur "
                     "Road -> Kankavli -> Sindhudurg -> Kudal -> "
                     "Sawantwadi Road route -- the Maharashtra portion of "
                     "the Konkan Railway, the coastal line built by KRCL "
                     "in the 1990s linking Mumbai to Mangaluru. Second "
                     "piece of the state-wise Maharashtra build-out. 12 "
                     "real stations in real order, all 12 (100%) at exact "
                     "real coordinates, no interpolated stations. Stops "
                     "at Sawantwadi Road, the last major real station "
                     "before the line crosses into Goa. A single linear "
                     "corridor (~380km reconstructed via haversine, the "
                     "closest haversine-to-real match of any corridor "
                     "built so far -- this coastal alignment runs "
                     "comparatively straight compared to a ghat climb). "
                     "Every edge modeled single-track, matching the "
                     "line's predominant real character. Shares Panvel's "
                     "coordinates with the existing Mumbai Suburban zone, "
                     "so the two meet visually on the India map -- still "
                     "its own independent simulation engine. Simulated "
                     "train traffic.",
        ping_ms=27,
        stations=KONKAN_MAHARASHTRA_STATIONS,
        edges_factory=lambda: _with_default_max_load(make_konkan_maharashtra_edges()),
        train_seed=KONKAN_MAHARASHTRA_TRAIN_SEED,
        default_disaster_edge="KKR003",  # Mangaon <-> Khed, a long real single-track section
        default_disaster_type="flood",
        emergency_depot_id="RN",         # Ratnagiri -- the real Konkan Railway divisional HQ on this line
        recommended_cargo=["Fish", "Mangoes", "Cashew", "Textiles", "Machinery"],
    ),
}

DEFAULT_SERVER_ID = "sector_alpha"

# Zones with real lat/lng station coordinates -- these are the ones that can be
# plotted on a real basemap (the "India map") and unified into one view.
# Fictional arcade sectors (Sector Alpha, Neo-Vanguard, etc.) use synthetic x/y
# grids with no real-world geography, so they're excluded from this list and
# stay reachable only through the separate arcade server picker.
GEO_SERVER_IDS: List[str] = [
    sid for sid, spec in SERVERS_REGISTRY.items()
    if any(s.lat or s.lng for s in spec.stations)
]


def get_server_spec(server_id: str) -> ServerSpec:
    return SERVERS_REGISTRY.get(server_id, SERVERS_REGISTRY[DEFAULT_SERVER_ID])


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
            "tracks_count": len(s.edges_factory()),
            "cargo_options": s.recommended_cargo,
            "default_disaster_edge": s.default_disaster_edge,
            "default_disaster_type": s.default_disaster_type,
        }
        for s in SERVERS_REGISTRY.values()
    ]
