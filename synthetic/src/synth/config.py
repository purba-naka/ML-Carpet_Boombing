"""Settings of the synthetic carpet bombing reconstruction (DoLLM style, see synthetic/PLAN_SYNTHETIC.md).

Everything here is a design parameter of the synthetic data and gets reported with the results.
The main pipeline (src/carpet) is only imported, never changed, and its artifacts are only read.
"""
import os
from pathlib import Path

from carpet import config as main

ROOT = Path(__file__).resolve().parents[2]                 # synthetic/
RAW_CIC = Path(os.environ.get("SYNTH_RAW_CIC", ROOT / "raw/cic_ddos2019"))
RAW_MAWI = Path(os.environ.get("SYNTH_RAW_MAWI", ROOT / "raw/mawi"))
DATA = Path(os.environ.get("SYNTH_DATA", ROOT / "data"))
REPORTS = Path(os.environ.get("SYNTH_REPORTS", ROOT / "reports"))
ATTACK_POOL = DATA / "attack_pool.parquet"                 # CIC-DDoS2019 attack flows, our column names
SEGMENTS = DATA / "segments.parquet"                       # one row per attack segment
BENIGN_POOL = DATA / "benign_pool.parquet"                 # MAWI flows, our column names
HOST_SUBNETS = DATA / "host_subnets.parquet"               # (trace, subnet) busy enough to host a run
SCENARIOS = DATA / "scenarios.parquet"                     # the design: one row per injected run
TABLE = DATA / "table.parquet"                             # one row per (trace, subnet, w): label + features

SEED = main.SEED
WINDOW_SECONDS = main.WINDOW_SECONDS

# Columns the window features need: the aggregate inputs plus the 11 flow columns of D15.
NEEDED = list(dict.fromkeys(["Src IP", "Dst IP", "Src Port", "Dst Port", "Protocol", "Timestamp",
                             "Flow Duration", "Total Fwd Packet", "Total Length of Fwd Packet",
                             *main.FLOW_SUMMARY_COLUMNS]))

# CIC-DDoS2019 was exported with CICFlowMeter-V3: names carry a leading space and a few differ from
# CICFlowMeter 4.0 (ours). Stripped V3 name -> 4.0 name. "Fwd Header Length.1" is a known duplicate.
CIC_RENAME = {
    "Source IP": "Src IP", "Destination IP": "Dst IP", "Source Port": "Src Port",
    "Destination Port": "Dst Port", "Total Fwd Packets": "Total Fwd Packet",
    "Total Length of Fwd Packets": "Total Length of Fwd Packet",
}
CIC_DROP = ("Fwd Header Length.1",)
CIC_BENIGN_LABEL = "benign"
MAWI_TIMESTAMP_FORMAT = main.TIMESTAMP_FORMAT              # MAWI pcaps go through our CICFlowMeter 4.0

# Attack vectors, from the CIC label with "drdos_" and "-" removed. TRAIN vs ZERO_SHOT follows the
# DoLLM zero-shot idea: the train side holds the vectors PNETLab also has (DNS, NTP, SYN, plain UDP).
TRAIN_VECTORS = ("dns", "ntp", "syn", "udp")
ZERO_SHOT_VECTORS = ("ssdp", "ldap", "mssql", "netbios", "snmp", "tftp", "portmap", "udplag", "webddos")

# One run = RUN_MINUTES of attack inside one (MAWI trace, /24). MAWI samplepoint-F traces are 15 min,
# so 10 min leaves room for clean minutes before and after (tails past the trace end just have no window).
RUN_MINUTES = 10
LEAD_SECONDS = 120                                         # run starts this long after the first full minute
TAIL_SECONDS = 120 + WINDOW_SECONDS                        # CICFlowMeter timeout + one window: excluded
SEGMENT_GAP_SECONDS = 60                                   # a pause longer than this ends a segment
MIN_HOST_FLOWS_PER_WINDOW = 20                             # P9 style: a /24 must be this busy to host a run

# The grid the design samples from. Report it next to every number.
CARPET_TARGETS = (4, 6, 8, 12, 16, 32, 64, 128)
FOCUSED_TARGETS = (1, 2, 3)                                # same vector negatives (shortcut guard)
SPREADS = ("uniform", "skewed")                            # skewed: 20 % of hosts get half the flows
SOURCES = ("1", "100", "original")                         # attacker IP pool size, or keep CIC sources
# Attack packets per minute as a multiple of the host /24's own median benign packets per minute.
# Low values matter: they keep volume from giving the answer away.
INTENSITY = (0.5, 2.0, 10.0)
N_CARPET_RUNS = int(os.environ.get("SYNTH_N_CARPET", 400))
N_FOCUSED_RUNS = int(os.environ.get("SYNTH_N_FOCUSED", 150))
NEG_WINDOWS_PER_POS = 5                                    # untouched benign windows kept per carpet window
FOLDS = 5

ATTACKER_POOL_PREFIX = "100.64."                           # same CGNAT space as the PNETLab multi source pool

# D32 is read from here for the cross-source experiment, never written.
DECLARATION = main.MODELS / "pl12_declaration.json"
