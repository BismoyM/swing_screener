# ─────────────────────────────────────────────────────────────
# config.py — all tuneable settings for the swing screener
# Edit this file to adjust your capital, risk tolerance, and universe.
# ─────────────────────────────────────────────────────────────

# ── Capital & Risk ────────────────────────────────────────────
CAPITAL           = 300_000   # ₹3 lakhs total swing trading capital
RISK_PER_TRADE_PCT = 1.0      # Risk 1% per trade = ₹3,000 max loss per trade
MAX_POSITIONS      = 5        # Never hold more than 5 open swing positions

# ATR multiplier for stop loss placement
# Stop = Entry − (ATR × multiplier)
ATR_STOP_MULTIPLIER = 1.5

# Risk-to-Reward targets — applied automatically
RR_T1 = 1.5   # Book 40% of position at T1
RR_T2 = 2.5   # Book 40% at T2
RR_T3 = 4.0   # Trail remaining 20% to T3

# Partial exit fractions at each target — must sum to 100
EXIT_PCT_T1 = 40    # Exit 40% of position at Target 1 (1.5R)
EXIT_PCT_T2 = 40    # Exit 40% at Target 2 (2.5R)
EXIT_PCT_T3 = 20    # Trail remaining 20% to Target 3 (4R)

# ── Technical Thresholds ─────────────────────────────────────
CRITERIA = {
    'price_above_ema21':    True,
    'ema21_above_ema50':    True,
    'price_above_ema200':   False,

    'rsi_period':           14,
    'rsi_min':              45,
    'rsi_max':              72,

    'adx_period':           14,
    'adx_min':              20,

    'macd_fast':            12,
    'macd_slow':            26,
    'macd_signal':          9,

    'bb_period':            20,
    'bb_std':               2.0,
    'bb_pct_min':           0.40,

    'volume_avg_period':    20,
    'volume_multiplier':    1.5,

    'atr_period':           14,

    'min_price':            20,
    'min_avg_volume':       50_000,

    'range_position_min':   0.55,
}

# ── Fundamental Thresholds ───────────────────────────────────
FUNDAMENTALS = {
    'min_roe':              10.0,
    'min_roce':             12.0,
    'max_debt_to_equity':    2.0,
    'min_eps_growth':       -10.0,
    'min_revenue_growth':   -5.0,
    'min_promoter_holding':  25.0,
}

# ── Market & Benchmark ───────────────────────────────────────
BENCHMARK       = '^NSEI'
RS_PERIOD       = 63
MIN_SCORE       = 40

# ── Sector Map ───────────────────────────────────────────────
# Defines what each company actually does.
# WATCHLIST is auto-generated from this — add stocks here, not to WATCHLIST.
# Use: python3 main.py --sector defence
#      python3 main.py --sector semiconductor
#      python3 main.py --sector pharma --fast

SECTOR_MAP = {

    # ── Technology ───────────────────────────────────────────
    'IT': [
        'TCS', 'INFY', 'WIPRO', 'HCLTECH', 'TECHM',
        'PERSISTENT', 'COFORGE', 'MPHASIS', 'LTIM',
        'CYIENT', 'OFSS',
        'NEWGEN',      # enterprise content & process management (BPM/ECM software)
        'NETWEB',      # high-performance computing servers & IT infrastructure
        'HAPPSTMNDS',  # Happiest Minds — digital transformation, cloud services
        'ZENSARTECH',  # Zensar Technologies — IT services & digital engineering
        'SAGILITY',    # Sagility India — healthcare IT BPO (claims, revenue cycle)
    ],
    'Semiconductor': [
        # No fab in India yet — design, EMS, and embedded software plays
        'TATAELXSI',   # chip design & embedded product engineering
        'KPITTECH',    # embedded software for automotive chips
        'LTTS',        # engineering R&D services incl. semiconductor IP
        'KAYNES',      # electronics manufacturing services (PCB assembly)
        'SYRMA',       # PCB design & electronics manufacturing
        'MOSCHIP',     # fabless semiconductor — IoT/connectivity chips
        'PGEL',        # power electronics & industrial controls
        'DIXON',       # contract electronics manufacturing (mobiles, TVs)
    ],

    # ── Financial Services ───────────────────────────────────
    'Banking': [
        'HDFCBANK', 'ICICIBANK', 'KOTAKBANK', 'SBIN', 'AXISBANK',
        'INDUSINDBK', 'FEDERALBNK', 'IDFCFIRSTB',
        'PNB', 'BANKBARODA', 'CANBK',        # CANBK = Canara Bank (corrected from CANARABANK)
        'RBLBANK',    # RBL Bank — private sector mid-sized bank
        'BANDHANBNK', # Bandhan Bank — microfinance-turned-universal bank
        'MAHABANK',   # Bank of Maharashtra — PSU bank, strong in western India
    ],
    'NBFC': [
        # Non-Banking Financial Companies — lend without a bank licence
        'BAJFINANCE', 'BAJAJFINSV', 'MUTHOOTFIN',
        'CHOLAFIN', 'SHRIRAMFIN',
        'IFCI',       # IFCI Ltd — government-owned development finance institution
        'LTF',        # L&T Finance — retail & wholesale lending
        'JIOFIN',     # Jio Financial Services — Reliance's financial arm
        'BAJAJHFL',   # Bajaj Housing Finance — home loans
        'SBICARD',    # SBI Cards — credit card issuer (payments)
        'POONAWALLA',  # Poonawalla Fincorp — consumer & MSME lending (Serum group)
        'HDBFS',       # HDB Financial Services — HDFC group's retail NBFC
        'CREDITACC',   # CreditAccess Grameen — microfinance for rural women
        'PNBHOUSING',  # PNB Housing Finance — affordable & retail home loans
    ],
    'Insurance': [
        'HDFCLIFE', 'SBILIFE', 'ICICIGI', 'POLICYBZR',
        'LICI',        # Life Insurance Corporation — largest Indian insurer
        'STARHEALTH',  # Star Health — largest standalone health insurer
        'GODIGIT',     # Go Digit — tech-first general insurance (IPO 2024)
        'NIVABUPA',    # Niva Bupa Health Insurance — standalone health insurer
    ],
    'Exchange-Fintech': [
        # Stock exchanges, depositories, registrar/transfer agents, brokers
        'BSE', 'CDSL', 'CAMS',
        'MCX',      # Multi Commodity Exchange — commodities derivatives
        'ANGELONE', # Angel One — largest retail broker by active clients
        'NSDL',     # National Securities Depository — equity depository
        'KFINTECH', # KFin Technologies — registrar & transfer agent
    ],

    # ── Healthcare ───────────────────────────────────────────
    'Pharma': [
        # Branded generics, API manufacturers, exports to US/EU
        'SUNPHARMA', 'DIVISLAB', 'DRREDDY', 'CIPLA', 'TORNTPHARM',
        'LUPIN', 'ALKEM', 'AUROPHARMA', 'IPCALAB', 'GRANULES',
        'GLENMARK',    # Glenmark — US generics + branded India
        'ZYDUSLIFE',   # Zydus Lifesciences — generics + biosimilars
        'CAPLIPOINT',  # Caplin Point Labs — niche generics (Latin America, Africa)
        'WOCKPHARMA',  # Wockhardt — specialty pharma, novel antibiotics pipeline
    ],
    'Hospital': [
        # Hospital chains — asset-heavy, high capex
        'APOLLOHOSP', 'MAXHEALTH', 'FORTIS',
        'GAUDIUMIVF',  # Gaudium IVF & Women Health — fertility clinic chain
    ],
    'Diagnostics': [
        # Pathology labs — asset-light, high margins
        'LALPATHLAB', 'METROPOLIS',
    ],
    'Biotech': [
        # CDMO, biologics, biosimilars
        'BIOCON', 'SYNGENE', 'GLAND',
        'ANTHEM',  # Anthem Biosciences — CDMO for biologics (IPO 2024)
    ],

    # ── Consumer ─────────────────────────────────────────────
    'FMCG': [
        # Fast-moving consumer goods — staples, daily use
        'HINDUNILVR', 'ITC', 'NESTLEIND', 'BRITANNIA', 'DABUR',
        'MARICO', 'COLPAL', 'GODREJCP', 'TATACONSUM',
        'VBL',         # Varun Beverages — PepsiCo franchise bottler (was VBLLTD, corrected)
        'GODFRYPHLP',  # Godfrey Phillips — Philip Morris licensee
        'GILLETTE',    # Gillette India — P&G's shaving & personal care brand
        'PATANJALI',   # Patanjali Foods (was Ruchi Soya) — edible oils, FMCG products
        'GOPAL',       # Gopal Snacks — regional snack brand (Gujarat, expanding India)
        'CCL',         # CCL Products India — B2B instant coffee, exports to 90 countries
    ],
    'Liquor': [
        # Alcoholic beverages — IMFL (Indian-made foreign liquor)
        'RADICO',    # Radico Khaitan — whisky & IMFL brands
        'UNITDSPR',  # United Spirits (Diageo India) — correct ticker (was MCDOWELL-N)
        'GLOBUSSPR', # Globus Spirits — grain-based spirits
        'UBL',       # United Breweries — Kingfisher beer
        'ABDL',      # Allied Blenders & Distillers — Officers Choice whisky
        'GMBREW',    # GM Breweries — country liquor Maharashtra
    ],
    'Retail': [
        # Organised retail, fashion, quick-service restaurants, jewellery
        'TRENT', 'DMART', 'NYKAA', 'PAGEIND',
        'JUBLFOOD',   # Jubilant FoodWorks — Domino's & Dunkin' franchisee
        'VMART',      # V-Mart Retail — value fashion for Tier 2/3
        'KALYANKJIL',  # Kalyan Jewellers — pan-India branded jewellery
        'BLUESTONE',   # Bluestone Jewellery — online-first jewellery (IPO 2024)
        'THANGAMAYL',  # Thangamayil Jewellery — South India jewellery chain
    ],
    'Consumer-Durables': [
        # White goods, home appliances, wearables, cameras
        'TITAN', 'HAVELLS', 'VOLTAS', 'CROMPTON',
        'BLUESTARCO', 'AMBER', 'VGUARD',
        'WHIRLPOOL',  # Whirlpool of India — washing machines, ACs, refrigerators
        'LGEINDIA',   # LG Electronics India — Korean white goods brand (IPO 2025)
        'SYMPHONY',   # Symphony — world's largest residential air cooler brand
        'HAWKINCOOK', # Hawkins Cookers — premium pressure cookers
        'CPPLUS',     # Aditya Infotech — CPPLUS surveillance cameras & electronics
    ],
    'Paints': [
        'ASIANPAINT', 'BERGEPAINT', 'INDIGOPNTS', 'KANSAINER',
    ],

    # ── Automobile ───────────────────────────────────────────
    'Auto': [
        # OEMs — passenger vehicles, 2-wheelers, trucks
        'MARUTI', 'TATAMOTORS', 'M&M', 'BAJAJ-AUTO', 'HEROMOTOCO', 'EICHERMOT',
        'ASHOKLEY',   # Ashok Leyland — #2 truck/bus maker in India (Hinduja group)
    ],
    'Auto-Ancillary': [
        # Parts and components suppliers to OEMs
        'MOTHERSON', 'TIINDIA', 'BHARATFORG',
        'BALKRISIND', 'BOSCHLTD', 'RELAXO',
        'APOLLOTYRE', # Apollo Tyres — 3rd largest tyre maker in India
        'GABRIEL',    # Gabriel India — shock absorbers & ride control products
        'CEATLTD',    # Ceat — tyres for 2W, PV, trucks
        'TENNIND',    # Tenneco Clean Air India — exhaust & emission control systems
        'KROSS',      # Kross — trailer axles & suspension for CV/tractors
        'RACLGEAR',   # RACL Geartech — precision gears for bikes, trucks, off-road
        'RICOAUTO',   # Rico Auto Industries — die-cast aluminium components
        'PRICOLLTD',  # Pricol — instrument clusters & sensors for vehicles
        'CRAFTSMAN',  # Craftsman Automation — precision machined parts for auto & aero
    ],

    # ── Industry & Manufacturing ─────────────────────────────
    'Capital-Goods': [
        # Heavy machinery, industrial automation, power equipment, EPC
        'LT', 'SIEMENS', 'ABB', 'BHEL', 'CUMMINSIND', 'THERMAX',
        'KEC',        # KEC International — power transmission towers, railway OHE
        'WABAG',      # VA Tech Wabag — water & wastewater treatment EPC
        'TRITURBINE', # Triveni Turbine — steam turbines
        'KIRLOSBROS',  # Kirloskar Brothers — industrial pumps & valves (global)
        'NCC',         # NCC Ltd — civil construction EPC (roads, buildings, water)
        'INTERARCH',   # Interarch Building Solutions — pre-engineered steel buildings
        'QPOWER',      # Quality Power Electrical Equipments — transformers, switchgear
        'ADANIENT',    # Adani Enterprises — diversified: airports, solar, data centres
        'KIRLPNU',     # Kirloskar Pneumatic — air & gas compressors, HVAC systems
        'TDPOWERSYS',  # TD Power Systems — industrial generators (up to 15MW)
    ],
    'Defence': [
        # Atmanirbhar Bharat — domestic defence manufacturers
        'HAL',        # Hindustan Aeronautics — fighter jets, helicopters, engines
        'BEL',        # Bharat Electronics — radar, sonar, defence electronics
        'BEML',       # heavy equipment for mining, railways, defence
        'MAZDOCK',    # Mazagon Dock Shipbuilders — warships, submarines (P75)
        'COCHINSHIP', # Cochin Shipyard — warships + civilian vessels + ship repair
        'GRSE',       # Garden Reach Shipbuilders — frigates, corvettes, patrol boats
        'PARAS',      # Paras Defence — optics, EMP protection (correct ticker, was PARASDEF)
        'DATAPATTNS', # Data Patterns — radar, EW, avionics (indigenous)
        'MTARTECH',   # Mtar Technologies — precision components for space/defence/nuclear
        'ZENTEC',     # Zen Technologies — defence training simulators & anti-drone systems
        'IDEAFORGE',  # IdeaForge — unmanned aerial vehicles (UAV/drones)
        'AVANTEL',    # Avantel — satellite communication for Indian Navy
        'BDL',         # Bharat Dynamics — guided missiles, torpedoes, countermeasures
        'SWANDEF',     # Swan Defence — heavy engineering for shipbuilding & defence
        'HBLENGINE',   # HBL Engineering — batteries & power electronics for defence/rail
        'AEQUS',       # Aequs — precision aerospace parts (Airbus, Boeing supplier)
        'KRISHNADEF',  # Krishna Defence — body armour, helmets, military accessories
        'SIGMAADV',    # Sigma Advanced Systems — electronic warfare & countermeasures
        'UNIMECH',     # Unimech Aerospace — precision machined components for aerospace
        'APOLLO',      # Apollo Micro Systems — embedded defence electronics, missiles
    ],
    'Railways': [
        # Railway infrastructure, rolling stock, operations
        'RVNL',       # Rail Vikas Nigam — railway infra EPC (electrification, tracks)
        'IRFC',       # Indian Railway Finance Corp — finances railway capex
        'IRCTC',      # only platform for railway ticketing + catering monopoly
        'RAILTEL',    # railway telecom backbone — OFC, broadband
        'TITAGARH',   # rail wagons, metro coaches, marine vessels
    ],
    'Cables-Wires': [
        # Wires for homes, buildings, power transmission, conductors
        'POLYCAB', 'FINCABLES', 'KEI', 'SUPREMEIND',
        'RRKABEL',     # RR Kabel — wires & cables for domestic and industrial use
        'DIACABS',     # Diamond Power Infrastructure — power conductors & cables
        'PRECWIRE',    # Precision Wires India — enamelled copper wires for motors
        'BHARATWIRE',  # Bharat Wire Ropes — steel wire ropes for mining, ports, cranes
    ],
    'Chemicals': [
        # Specialty chemicals, agrochemicals, fluorochemicals, fertilizers
        'PIDILITIND', 'DEEPAKNTR', 'SRF', 'NAVINFLUOR',
        'TATACHEM', 'VINATIORGA', 'ASTRAL',  # VINATIORGA = Vinati Organics (corrected from VINATI)
        'FCL',         # Fineotex Chemical — specialty chemicals for textiles & construction
        'PARADEEP',    # Paradeep Phosphates — phosphatic fertilizers
        'PCBL',        # PCBL Chemical — carbon black (tyre raw material, #1 in India)
        'ACUTAAS',     # Acutaas Chemicals (was Ami Organics) — pharma intermediates & specialty
        'DEEPAKFERT',  # Deepak Fertilisers & Petrochemicals — TAN, ANP, IPA chemicals
        'SOTL',        # Savita Oil Technologies — specialty lubricants, transformer oils
    ],

    # ── Real Assets ──────────────────────────────────────────
    'Realty': [
        # Residential & commercial real estate developers
        'DLF', 'OBEROIRLTY', 'GODREJPROP', 'PRESTIGE', 'BRIGADE',
        'LODHA',      # Macrotech Developers / Lodha — correct ticker (was MACROTECH)
        'SOBHA', 'ANANTRAJ',
        'ABREL',      # Aditya Birla Real Estate (was Century Textiles real estate vertical)
        'VASCONEQ',   # Vascon Engineers — construction + real estate development
    ],
    'Metals': [
        # Steel, aluminium, zinc, copper, iron ore
        'TATASTEEL', 'JSWSTEEL', 'HINDALCO', 'SAIL', 'VEDL',
        'HINDZINC', 'NMDC', 'APLAPOLLO',
        'NATIONALUM', # NALCO — National Aluminium Company (PSU)
        'HINDCOPPER', # Hindustan Copper — primary copper producer (PSU)
        'SANDUMA',    # Sandur Manganese & Iron Ores — manganese + iron ore miner
        'LLOYDSME',   # Lloyds Metals & Energy — sponge iron + steel + power
    ],
    'Infra-Cement': [
        # Cement, ports, road infra, plastics pipe
        'ULTRACEMCO', 'GRASIM', 'ADANIPORTS',
        'ACC',         # ACC — cement (Adani group, formerly Holcim India)
        'KAJARIACER',  # Kajaria Ceramics — largest tiles manufacturer in India
        'IRB',         # IRB Infrastructure — highway toll collection & BOT roads
    ],

    # ── Energy ───────────────────────────────────────────────
    'Oil-Gas': [
        # Exploration, refining, city gas distribution
        'RELIANCE', 'ONGC', 'GAIL', 'IGL', 'MGL', 'PETRONET',
        'OIL',         # Oil India — upstream oil & gas exploration (PSU)
        'HINDPETRO',   # HPCL — refining & petroleum marketing (PSU)
        'IOC',         # Indian Oil Corporation — largest refiner + petrol pump network
    ],
    'Power-Renewables': [
        # Power generation and transmission — solar, thermal, hydro, wind
        'NTPC', 'POWERGRID', 'TATAPOWER', 'ADANIGREEN', 'TORNTPOWER', 'CESC',
        'UTLSOLAR',    # UTL Solar — solar inverters, PV modules & off-grid solutions
        'WAAREERTL',   # Waaree Renewables — solar EPC & O&M services
        'ADANIPOWER',  # Adani Power — thermal power generation
        'SUZLON',      # Suzlon Energy — wind turbine maker & IPP
        'JSWENERGY',   # JSW Energy — thermal + hydro + renewables (JSW group)
        'WAAREEENER',  # Waaree Energies — solar panel manufacturer (largest in India)
        'KPEL',        # KP Energy — wind energy project development (IPP + EPC)
        'NLCINDIA',    # NLC India — lignite mining + solar & thermal power (PSU)
    ],

    # ── Emerging / Thematic ──────────────────────────────────
    'Telecom-Infra': [
        # Fibre optic cables, optical networking equipment, 5G backhaul
        'HFCL',     # HFCL — optical fibre cable, telecom equipment & defence datalinks
        'TEJASNET', # Tejas Networks — optical & broadband networking products (TATA)
        'STLTECH',  # Sterlite Technologies (STL) — optical fibre & cables
    ],
    'EV': [
        # Electric vehicles — India transition from ICE to EV
        'ATHERENERG', # Ather Energy — premium electric scooters (IPO 2025)
    ],

    # ── Services ─────────────────────────────────────────────
    'Logistics': [
        # Express delivery, freight, supply chain, shipping
        'DELHIVERY', 'BLUEDART',
        'GESHIP',    # Great Eastern Shipping — dry bulk + tanker fleet (largest in India)
        'SCI',       # Shipping Corporation of India — PSU shipping, tankers & bulk
    ],
    'Aviation': [
        'INDIGO',  # IndiGo — dominant low-cost carrier
        'FLYSBS',  # FlySBS Aviation — regional airline (small cap)
    ],
    'Hospitality': [
        'INDHOTEL', 'LEMONTREE', 'CHALET',
        'ORIENTHOT', # Oriental Hotels — Taj group associate hotel chain
        'PVRINOX',   # PVR Inox — largest multiplex cinema chain in India
    ],
    'Telecom': [
        'BHARTIARTL',
    ],
    'New-Age': [
        # Internet-first businesses — growing to profitability
        'ETERNAL',    # Eternal (Zomato rebranded) — food delivery + quick commerce
        'MAPMYINDIA', 'ROUTE', 'TANLA',
        'NAUKRI', 'EASEMYTRIP', 'CARTRADE',
        'PAYTM',       # One97 Communications — payments & financial services
        'MOBIKWIK',    # One Mobikwik Systems — digital payments & BNPL
        'URBANCO',     # Urban Company — home services marketplace (IPO 2025)
        'KISSHT',      # OnEMI Technology Solutions — consumer BNPL & EMI platform
        'AMAGI',       # Amagi Media Labs — cloud broadcast & CTV AdTech platform
        'RTNINDIA',    # RattanIndia Enterprises — EV brand (Revolt) + drones
    ],

    # ── Bismoy's holdings (always screened) ──────────────────
    'Smallcap': [
        'E2E', 'PARAS', 'AZAD',
    ],
}

# Auto-generate WATCHLIST from SECTOR_MAP — no manual maintenance needed
# Add stocks to SECTOR_MAP above; this rebuilds automatically
WATCHLIST = list(dict.fromkeys(
    sym for symbols in SECTOR_MAP.values() for sym in symbols
))

# ── Personal Watchlist ────────────────────────────────────────
# Add stocks you want to ALWAYS track regardless of sector filter.
# These are merged into every screener run (including --sector mode).
# Add promising post-IPO listings or any stock you're monitoring here.
MY_WATCHLIST = [
    # ── All current holdings (always screened regardless of --sector) ──
    'E2E',        # E2E Networks — cloud/GPU infra
    'PARAS',      # Paras Defence — optics, anti-drone
    'AZAD',       # Azad Engineering — aerospace precision mfg
    'BSE',        # BSE Ltd — stock exchange
    'HEG',        # HEG — graphite electrodes
    'HFCL',       # HFCL — telecom-infra cables & fibre
    'KSHINTL',    # KSH International
    'RADICO',     # Radico Khaitan — premium spirits
    'RELIANCE',   # Reliance Industries
    'ANANTRAJ',   # Anant Raj — data centres + realty
    'COALINDIA',  # Coal India
    # ── Watchlist (exchange-fintech peers) ──
    'KFINTECH',
    'CDSL',
]
