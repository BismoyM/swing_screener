# ─────────────────────────────────────────────────────────────
# config.py — all tuneable settings for the swing screener
# Edit this file to adjust your capital, risk tolerance, and universe.
# ─────────────────────────────────────────────────────────────

# Prefer IPv4 for all outbound requests. config.py is imported by ~36 modules and
# has no repo-level imports of its own, so this is the one place that reliably
# runs before any network I/O. See net_compat.py for the full rationale (IPv6 to
# the broker's endpoints black-holes; curl survives via Happy Eyeballs, Python
# does not). Safe no-op if already applied or disabled via SWING_PREFER_IPV4=0.
import net_compat as _net_compat
_net_compat.prefer_ipv4()

# ── Capital & Risk ────────────────────────────────────────────
CAPITAL           = 300_000   # ₹3 lakhs total swing trading capital
RISK_PER_TRADE_PCT = 1.0      # Risk 1% per trade = ₹3,000 max loss per trade
MAX_POSITIONS      = 10       # Never hold more than 10 open swing positions
MAX_STOCKS_PER_SECTOR = 2    # Max 2 open swing trades in the same sector simultaneously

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
        'PERSISTENT', 'COFORGE', 'MPHASIS', 'LTIMINDTECH',
        'CYIENT', 'OFSS',
        'NEWGEN',      # enterprise content & process management (BPM/ECM software)
        'NETWEB',      # high-performance computing servers & IT infrastructure
        'HAPPSTMNDS',  # Happiest Minds — digital transformation, cloud services
        'ZENSARTECH',  # Zensar Technologies — IT services & digital engineering
        'SAGILITY',    # Sagility India — healthcare IT BPO (claims, revenue cycle)
        'AFFLE',  # Affle India — mobile advertising & consumer intelligence platform
        'BSOFT',  # Birlasoft — IT services for BFSI, manufacturing, life sciences
        'INTELLECT',  # Intellect Design Arena — banking & insurance software products
        'LATENTVIEW',  # LatentView Analytics — analytics & data science services
        'SONATSOFTW',  # Sonata Software — IT services & Microsoft platform specialist
        'TATATECH',  # Tata Technologies — engineering & digital services for auto/aero
    
        'AURIONPRO', 'BBOX', 'CAPILLARY', 'DATAMATICS', 'HEXT', 'IKS', 'LTM', 'MASTEK', 'RATEGAIN', 'ZAGGLE',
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
    
        'CSBBANK', 'DCBBANK', 'EQUITASBNK', 'J&KBANK', 'JSFB', 'KTKBANK', 'SOUTHBANK', 'TMB', 'UJJIVANSFB',
    ],
    'NBFC': [
        # Non-Banking Financial Companies — lend without a bank licence
        'BAJFINANCE', 'BAJAJFINSV', 'MUTHOOTFIN',
        'CHOLAFIN', 'SHRIRAMFIN', 'M&MFIN',  # M&M Financial Services — rural/semi-urban vehicle loans
        'IFCI',       # IFCI Ltd — government-owned development finance institution
        'LTF',        # L&T Finance — retail & wholesale lending
        'JIOFIN',     # Jio Financial Services — Reliance's financial arm
        'BAJAJHFL',   # Bajaj Housing Finance — home loans
        'SBICARD',    # SBI Cards — credit card issuer (payments)
        'POONAWALLA',  # Poonawalla Fincorp — consumer & MSME lending (Serum group)
        'HDBFS',       # HDB Financial Services — HDFC group's retail NBFC
        'CREDITACC',   # CreditAccess Grameen — microfinance for rural women
        'PNBHOUSING',  # PNB Housing Finance — affordable & retail home loans
        '360ONE',  # 360 ONE WAM — wealth management & asset management
        'AUBANK',  # AU Small Finance Bank — SFB focused on SME & retail
        'AAVAS',  # Aavas Financiers — affordable housing finance
        'ABCAPITAL',  # Aditya Birla Capital — diversified NBFC + insurance conglomerate
        'ABSLAMC',  # Aditya Birla Sun Life AMC — mutual fund AMC
        'ANANDRATHI',  # Anand Rathi Wealth — wealth management
        'APTUS',  # Aptus Value Housing Finance — affordable housing loans
        'BAJAJHLDNG',  # Bajaj Holdings — investment holding company
        'BANKINDIA',  # Bank of India — PSU bank
        'GROWW',  # Groww / Billionsmiles — discount broker & fintech (IPO 2025)
        'CANFINHOME',  # Can Fin Homes — housing finance (Canara Bank subsidiary)
        'CENTRALBK',  # Central Bank of India — PSU bank
        'CGCL',  # Capri Global Capital — MSME & housing finance NBFC
        'CUB',  # City Union Bank — south India private bank
        'FIVESTAR',  # Five Star Business Finance — MSME secured loans
        'GICRE',  # GIC Re — national reinsurer (PSU)
        'HDFCAMC',  # HDFC AMC — largest mutual fund AMC by equity AUM
        'HOMEFIRST',  # Home First Finance — affordable housing loans
        'HUDCO',  # HUDCO — housing & urban infra lending (PSU)
        'ICICIAMC',  # ICICI Prudential AMC — mutual fund AMC
        'ICICIPRULI',  # ICICI Prudential Life Insurance
        'IDBI',  # IDBI Bank — bank (LIC holds major stake)
        'IIFL',  # IIFL Finance — gold loans, home finance, MSME loans
        'INDIANB',  # Indian Bank — PSU bank (south-focused)
        'IEX',  # Indian Energy Exchange — power trading exchange
        'IOB',  # Indian Overseas Bank — PSU bank
        'IREDA',  # IREDA — renewable energy finance (PSU)
        'JMFINANCIL',  # JM Financial — investment banking, wealth, NBFC
        'KARURVYSYA',  # Karur Vysya Bank — private bank (south India)
        'LICHSGFIN',  # LIC Housing Finance — home loans (LIC subsidiary)
        'M&MFIN',  # M&M Financial Services — vehicle finance for rural
        'MANAPPURAM',  # Manappuram Finance — gold loans NBFC
        'MFSL',  # Max Financial Services — Max Life Insurance holding
        'MOTILALOFS',  # Motilal Oswal Financial — broking, AMC, wealth, NBFC
        'NAM-INDIA',  # Nippon India AMC — mutual fund AMC
        'NUVAMA',  # Nuvama Wealth — wealth management (ex-Edelweiss)
        'PIRAMALFIN',  # Piramal Finance — wholesale & retail lending NBFC
        'PFC',  # Power Finance Corporation — power sector loans (PSU)
        'RECLTD',  # REC Ltd — rural electrification & power infra loans (PSU)
        'SBFC',  # SBFC Finance — MSME & home loans
        'SUNDARMFIN',  # Sundaram Finance — vehicle finance NBFC (south India)
        'TATACAP',  # Tata Capital — NBFC: personal, business, housing loans
        'NIACL',  # New India Assurance — largest general insurer (PSU)
        'UCOBANK',  # UCO Bank — PSU bank
        'UTIAMC',  # UTI AMC — mutual fund AMC (oldest in India)
        'UNIONBANK',  # Union Bank of India — PSU bank
        'YESBANK',  # Yes Bank — private bank (recovered from 2020 crisis)
        'PSB',  # Punjab & Sind Bank — PSU bank (small, government-owned)
    
        'AADHARHFC', 'AIIL', 'CHOICEIN', 'CHOLAHLDNG', 'CRAMC', 'CRISIL', 'EDELWEISS', 'FEDFINA', 'IIFLCAPS', 'INDIASHLTR', 'MAHSCOOTER', 'PRUDENT', 'RELIGARE', 'SAMMAANCAP', 'SHAREINDIA', 'STYL', 'TATAINVEST', 'TSFINV',
    ],
    'Insurance': [
        'HDFCLIFE', 'SBILIFE', 'ICICIGI', 'POLICYBZR',
        'LICI',        # Life Insurance Corporation — largest Indian insurer
        'STARHEALTH',  # Star Health — largest standalone health insurer
        'GODIGIT',     # Go Digit — tech-first general insurance (IPO 2024)
        'NIVABUPA',    # Niva Bupa Health Insurance — standalone health insurer
    
        'CANHLIFE', 'STAR',
    ],
    'Exchange-Fintech': [
        # Stock exchanges, depositories, registrar/transfer agents, brokers
        'BSE', 'CDSL', 'CAMS',
        'MCX',      # Multi Commodity Exchange — commodities derivatives
        'ANGELONE', # Angel One — largest retail broker by active clients
        'NSDL',     # National Securities Depository — equity depository
        'KFINTECH', # KFin Technologies — registrar & transfer agent
    
        'CCAVENUE', 'PINELABS',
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
        'LAURUSLABS',  # Laurus Labs — API + CDMO, strong US generics pipeline
        'JBCHEPHARM',  # JB Chemicals & Pharma — branded generics + CDMO
        'ABBOTINDIA',  # Abbott India — branded pharma: Digene, Brufen, Duphaston
        'AJANTPHARM',  # Ajanta Pharma — branded generics in India & Africa
        'ASTERDM',  # Aster DM Healthcare — hospitals & clinics (Middle East + India)
        'COHANCE',  # Cohance Lifesciences — CRAMS + specialty API
        'CONCORDBIO',  # Concord Biotech — biologics fermentation APIs
        'EMCURE',  # Emcure Pharmaceuticals — cardiology, gynaecology, oncology
        'ERIS',  # Eris Lifesciences — branded chronic care drugs
        'GLAXO',  # GSK Pharmaceuticals India — vaccines + branded Rx
        'MEDANTA',  # Global Health (Medanta) — super-speciality hospital chain
        'JUBLPHARMA',  # Jubilant Pharmova — CRAMS, radiopharma, allergy therapy
        'KIMS',  # KIMS Hospitals — tertiary care hospitals (Telangana/AP)
        'MANKIND',  # Mankind Pharma — branded generics, consumer health
        'NATCOPHARM',  # Natco Pharma — oncology generics, US & India
        'NH',  # Narayana Health — affordable cardiac & multi-speciality care
        'NEULANDLAB',  # Neuland Laboratories — API CRAMS (niche regulated markets)
        'PFIZER',  # Pfizer India — branded Rx & OTC medicines
        'POLYMED',  # Poly Medicure — medical devices: IV sets, catheters
        'RAINBOW',  # Rainbow Children's Medicare — paediatric hospital chain
        'INDGN',  # Indegene — healthcare technology & analytics for pharma companies
    
        'AARTIDRUGS', 'AARTIPHARM', 'ADVENZYMES', 'AKUMS', 'ALIVUS', 'APLLTD', 'BLUEJET', 'CORONA', 'MARKSANS', 'PPLPHARMA', 'RUBICON', 'SAILIFE', 'SANOFICONR', 'SHILPAMED', 'SPARC', 'SUPRIYA', 'VIYASH',
    ],
    'Hospital': [
        # Hospital chains — asset-heavy, high capex
        'APOLLOHOSP', 'MAXHEALTH', 'FORTIS',
        'GAUDIUMIVF',  # Gaudium IVF & Women Health — fertility clinic chain
    
        'AGARWALEYE', 'HCG', 'JLHL', 'ONESOURCE', 'PARKHOSPS', 'YATHARTH',
    ],
    'Diagnostics': [
        # Pathology labs — asset-light, high margins
        'LALPATHLAB', 'METROPOLIS',
    
        'THYROCARE', 'VIJAYA',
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
        'MCDOWELLNO',  # United Spirits (McDowell's) — Diageo India, spirits & whisky
        'GODFRYPHLP',  # Godfrey Phillips — Philip Morris licensee
        'GILLETTE',    # Gillette India — P&G's shaving & personal care brand
        'PATANJALI',   # Patanjali Foods (was Ruchi Soya) — edible oils, FMCG products
        'GOPAL',       # Gopal Snacks — regional snack brand (Gujarat, expanding India)
        'CCL',         # CCL Products India — B2B instant coffee, exports to 90 countries
        'AWL',  # Adani Wilmar — edible oils & foods (Fortune brand)
        'BALRAMCHIN',  # Balrampur Chini — sugar, ethanol, co-gen power
        'BIKAJI',  # Bikaji Foods — ethnic snacks (bhujia, namkeen, sweets)
        'DOMS',  # DOMS Industries — stationery (pencils, art supplies)
        'EIDPARRY',  # EID Parry — sugar, farm inputs, nutraceuticals
        'EMAMILTD',  # Emami — personal care (BoroPlus, Fast Relief, Navratna)
        'HONASA',  # Honasa Consumer — Mamaearth & The Derma Co. (D2C beauty)
        'LTFOODS',  # LT Foods — Daawat basmati rice, organic foods
        'ZYDUSWELL',  # Zydus Wellness — Complan, Sugar Free, EverYuth, Nutralite
    
        'AVANTIFEED', 'BBTC', 'BECTORFOOD', 'CUPID', 'GAEL', 'GODREJAGRO', 'GOKULAGRO', 'HERITGFOOD', 'INDIAGLYCO', 'JYOTHYLAB', 'KRBL', 'KSCL', 'MANORAMA', 'ORKLAINDIA', 'PICCADIL', 'RENUKA', 'TI', 'TRIVENI',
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
        'ABFRL',  # Aditya Birla Fashion — Pantaloons, brands (Van Heusen, Allen Solly)
        'FIRSTCRY',  # FirstCry — baby & kids products (online + offline)
        'DEVYANI',  # Devyani International — KFC, Pizza Hut, Costa in India
        'EIHOTEL',  # EIH (Oberoi Hotels) — luxury hotel chain
        'ITCHOTELS',  # ITC Hotels — hospitality demerger from ITC
        'INDIAMART',  # IndiaMart InterMESH — B2B marketplace for SMEs
        'THELEELA',  # The Leela Palaces — ultra-luxury hotel chain
        'SAPPHIRE',  # Sapphire Foods — Yum! Brands franchisee (KFC, Pizza Hut)
        'SWIGGY',  # Swiggy — food delivery + Instamart quick commerce
        'TBOTEK',  # TBO Tek — B2B travel marketplace (hotels, flights)
        'TRAVELFOOD',  # TravelFood Services — railway catering, lounge management
        'ARVINDFASN', 'ETHOSLTD', 'MANYAVAR', 'MEDPLUS', 'PCJEWELLER', 'PNGJL', 'SENCO', 'SKYGOLD', 'V2RETAIL', 'VAIBHAVGBL', 'WESTLIFE',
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
        'BATAINDIA',  # Bata India — retail footwear chain
        'JSWDULUX',  # JSW Paints — decorative & industrial paints (JSW group)
    
        'BAJAJELEC', 'CAMPUS', 'CELLO', 'CENTURYPLY', 'CERA', 'EUREKAFORB', 'IFBIND', 'REDTAPE', 'SAFARI', 'SFL', 'SHAILY', 'VIPIND', 'WAKEFIT',
    ],
    'Paints': [
        'ASIANPAINT', 'BERGEPAINT', 'INDIGOPNTS', 'KANSAINER',
        'SIRCA',  # Sirca Paints India — Italian wood coating brand
    ],

    # ── Automobile ───────────────────────────────────────────
    'Auto': [
        # OEMs — passenger vehicles, 2-wheelers, trucks
        'MARUTI', 'M&M', 'TATAMOTORS', 'BAJAJ-AUTO', 'HEROMOTOCO', 'EICHERMOT',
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
        'ASAHIINDIA',  # Asahi India Glass — automotive glass, architectural glass
        'BELRISE',  # Belrise Industries — metal stampings, chassis parts for 2W/4W
        'CIEINDIA',  # CIE Automotive India — forgings, castings (Spanish auto group)
        'ENDURANCE',  # Endurance Technologies — aluminium die-castings, braking systems
        'EXIDEIND',  # Exide Industries — automotive & industrial batteries
        'FORCEMOT',  # Force Motors — tractors, light commercial vehicles
        'HYUNDAI',  # Hyundai Motor India — Korean OEM, passenger cars
        'JBMA',  # JBM Auto — bus bodies, EV buses, auto stampings
        'JKTYRE',  # JK Tyre — commercial & passenger vehicle tyres
        'MRF',  # MRF — largest tyre maker in India
        'MINDACORP',  # Spark Minda — switches, actuators, lighting for vehicles
        'MSUMI',  # Motherson Sumi Wiring — wiring harness for auto OEMs
        'OLAELEC',  # Ola Electric — electric scooters (D2C, IPO 2024)
        'OLECTRA',  # Olectra Greentech — electric buses, composites
        'RKFORGE',  # Ramkrishna Forgings — heavy forgings for railways & auto
        'SCHAEFFLER',  # Schaeffler India — bearings, clutches, chain drives
        'SONACOMS',  # Sona BLW Precision — differential assemblies, traction motors
        'TVSMOTOR',  # TVS Motor Company — 2-wheelers & 3-wheelers
        'UNOMINDA',  # UNO Minda — switches, alloy wheels, acoustic systems
        'ZFCVINDIA',  # ZF Commercial Vehicle Control — braking systems for CVs
    
        'ARE&M', 'ASKAUTOLTD', 'BANCOINDIA', 'FIEMIND', 'JAMNAAUTO', 'LUMAXTECH', 'SANSERA', 'SHRIPISTON', 'SKFINDIA', 'TMPV', 'VARROC',
        'AUTOAXLES', 'ALICON', 'AYMSYNTEX',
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
        'AIAENG',  # AIA Engineering — chrome-steel mill liners & grinding media
        'ACE',  # Action Construction Equipment — cranes, forklifts, agri equipment
        'APARINDS',  # Apar Industries — conductors, cables, transformer oils
        'CGPOWER',  # CG Power — motors, drives, switchgear, power transformers
        'CARBORUNIV',  # Carborundum Universal — abrasives & electrominerals
        'ELECON',  # Elecon Engineering — industrial gearboxes & material handling
        'ELGIEQUIP',  # Elgi Equipments — air compressors (global presence)
        'ESCORTS',  # Escorts Kubota — tractors, railway & construction equipment
        'GVT&D',  # GE Vernova T&D — power transformers & switchgear (GE JV)
        'GALLANTT',  # Gallantt Ispat — long products steel + power
        'GPIL',  # Godawari Power & Ispat — sponge iron, steel & pellets
        'GRAPHITE',  # Graphite India — graphite electrodes for EAF steel
        'HEG',  # HEG — graphite electrodes, one of world's largest producers
        'POWERINDIA',  # Hitachi Energy India — power transformers, grid automation
        'HONAUT',  # Honeywell Automation India — process automation & DCS
        'INOXWIND',  # Inox Wind — wind turbine manufacturer
        'JINDALSAW',  # Jindal SAW — large diameter pipes for oil, gas, water
        'JWL',  # Jupiter Wagons — freight wagons, composite brake blocks
        'JYOTICNC',  # Jyoti CNC Automation — CNC machining centres
        'KIRLOSENG',  # Kirloskar Electric — transformers, motors, alternators
        'PTCIL',  # Punjab Tractors / PTCIL — agricultural tractors (Swaraj brand)
        'RHIM',  # RHI Magnesita — refractory materials for steel & glass
        'SCHNEIDER',  # Schneider Electric — energy management & industrial automation
        'SHYAMMETL',  # Shyam Metalics — long steel, ferro alloys, aluminium
        'ENRIN',  # Engineers India — PSU engineering consultancy for hydrocarbons
        'TEGA',  # Tega Industries — polymer-based mill liners for mining
        'TIMKEN',  # Timken India — tapered roller bearings for auto & industrial
        'USHAMART',  # Usha Martin — steel wire rope, specialty wire products
        'WELCORP',  # Welspun Corp — large diameter pipes for oil & gas
    
        'ANUP', 'ATLANTAELE', 'AVALON', 'BALUFORGE', 'ELECTCAST', 'EPL', 'FINPIPE', 'GMMPFAUDLR', 'GREAVESCOT', 'GRINDWELL', 'GRWRHITECH', 'INOXINDIA', 'JAYNECOIND', 'KRN', 'KSB', 'LLOYDSENGG', 'MAHSEAMLES', 'OSWALPUMPS', 'PRAJIND', 'PREMIERENE', 'RATNAMANI', 'SHAKTIPUMP', 'SKFINDUS', 'SKIPPER', 'SMLMAH', 'SUBROS', 'SURYAROSNI', 'TARIL', 'TEXRAIL', 'TIMETECHNO', 'TMCV', 'TRANSRAILL', 'VOLTAMP',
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
    
        'ASTRAMICRO', 'AXISCADES', 'DYNAMATECH', 'MIDHANI',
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
        'AARTIIND',  # Aarti Industries — benzene-based specialty chemicals & pharma
        'ATUL',  # Atul Ltd — diversified chemicals: agrochemicals, polymers, pharma
        'BAYERCROP',  # Bayer CropScience — herbicides, fungicides, crop protection
        'CHAMBLFERT',  # Chambal Fertilisers — urea & DAP (India's largest private urea)
        'COROMANDEL',  # Coromandel International — phosphatic fertilizers & crop protection
        'FACT',  # FACT — fertilizers & chemicals (PSU, Kerala)
        'FLUOROCHEM',  # Gujarat Fluorochemicals — fluoropolymers, refrigerants
        'HSCL',  # Himadri Speciality Chemical — coal tar pitch, carbon black
        'JUBLINGREA',  # Jubilant Ingrevia — specialty chemicals, nutrition ingredients
        'LINDEINDIA',  # Linde India — industrial gases (oxygen, nitrogen, argon)
        'PIIND',  # PI Industries — agrochemicals, custom synthesis (CRAMS)
        'SOLARINDS',  # Solar Industries — explosives, defence ammunition
        'SUMICHEM',  # Sumitomo Chemical India — agrochemicals (JV with Sumitomo Japan)
        'UPL',  # UPL — global agrochemical & post-harvest solutions
        'MANGALAM',  # Mangalam Organic Chemicals — specialty chemicals (DMAP)
        'SANOFI',    # Sanofi Consumer Healthcare India — OTC pharma brands

        'ACI', 'AETHER', 'ALKYLAMINE', 'ANURAS', 'BALAMINES', 'CLEAN', 'ELLEN', 'GHCL', 'GNFC', 'GSFC', 'IONEXCHANG', 'LXCHEM', 'NEOGEN', 'NFL', 'PRIVISCL', 'RAIN', 'RALLIS', 'RCF', 'REFEX', 'SHARDACROP', 'SPLPETRO', 'STYRENIX', 'SUDARSCHEM', 'SUDEEPPHRM', 'SWANCORP',
        'INDORAMA', 'BHAGCHEM', 'ASHOKAMET',
    ],

    # ── Real Assets ──────────────────────────────────────────
    'Realty': [
        # Residential & commercial real estate developers
        'DLF', 'OBEROIRLTY', 'GODREJPROP', 'PRESTIGE', 'BRIGADE',
        'LODHA',      # Macrotech Developers / Lodha — correct ticker (was MACROTECH)
        'SOBHA', 'ANANTRAJ',
        'ABREL',      # Aditya Birla Real Estate (was Century Textiles real estate vertical)
        'VASCONEQ',   # Vascon Engineers — construction + real estate development
        'PHOENIXLTD',  # Phoenix Mills — retail malls + mixed-use real estate
        'SIGNATURE',  # Signature Global — affordable housing (NCR)
    
        'DBREALTY', 'EMBDL', 'HEMIPROP', 'LOTUSDEV', 'PURVA', 'SUNTECK', 'TARC',
    ],
    'Metals': [
        # Steel, aluminium, zinc, copper, iron ore
        'TATASTEEL', 'JSWSTEEL', 'HINDALCO', 'SAIL', 'VEDL',
        'HINDZINC', 'NMDC', 'APLAPOLLO',
        'NATIONALUM', # NALCO — National Aluminium Company (PSU)
        'HINDCOPPER', # Hindustan Copper — primary copper producer (PSU)
        'SANDUMA',    # Sandur Manganese & Iron Ores — manganese + iron ore miner
        'LLOYDSME',   # Lloyds Metals & Energy — sponge iron + steel + power
        'SCANSTL',    # Scan Steels — long products steel (TMT bars, wire rods)
        'GRAVITA',  # Gravita India — lead recycling & aluminium (circular economy)
        'GMDCLTD',  # GMDC — lignite & bauxite mining (Gujarat PSU)
        'JSL',  # Jindal Stainless — stainless steel (largest in India)
        'JINDALSTEL',  # Jindal Steel & Power — steel + power (JSP)
        'SARDAEN',  # Sarda Energy & Minerals — ferro alloys, sponge iron, steel
    
        'ASHAPURMIN', 'IMFA', 'JAIBALAJI', 'JAINREC', 'LLOYDSENT', 'MOIL', 'NSLNISP',
    ],
    'Infra-Cement': [
        # Cement, ports, road infra, plastics pipe
        'ULTRACEMCO', 'GRASIM', 'ADANIPORTS',
        'ACC',         # ACC — cement (Adani group, formerly Holcim India)
        'KAJARIACER',  # Kajaria Ceramics — largest tiles manufacturer in India
        'IRB',         # IRB Infrastructure — highway toll collection & BOT roads
        'AFCONS',  # Afcons Infrastructure — marine, hydro, metro EPC (Shapoorji)
        'AMBUJACEM',  # Ambuja Cements — large cement producer (Adani group)
        'DALBHARAT',  # Dalmia Bharat — cement, focused on east & south India
        'ENGINERSIN',  # Engineers India — PSU engineering consultancy
        'IRCON',  # IRCON International — railway & road EPC (PSU)
        'INDIACEM',  # India Cements — south India cement (acquired by UltraTech)
        'JKCEMENT',  # JK Cement — grey + white cement, paints
        'JSWCEMENT',  # JSW Cement — cement (JSW group)
        'KPIL',  # Kalpataru Projects — power T&D and civil infra EPC
        'NBCC',  # NBCC — PSU construction, project management, redevelopment
        'NUVOCO',  # Nuvoco Vistas — cement (Nirma group)
        'CCCL',    # Consolidated Construction Consortium — civil EPC contractor
        'RITES',  # RITES — PSU technical consultancy for railways & transport
        'SHREECEM',  # Shree Cement — 3rd largest cement in India
        'RAMCOCEM',  # Ramco Cements — cement (south India focus)
        'BIRLACORPN',  # Birla Corporation — cement (UP, Rajasthan, MP; Mukand group)
        'JKLAKSHMI',  # JK Lakshmi Cement — cement (north & west India)
        'ORIENTCEM',  # Orient Cement — cement (south India focus)
        'PRSMJOHNSN',  # Prism Johnson — cement + tiles + bath products
        'STARCEMENT',  # Star Cement — northeast India cement leader
    
        'AHLUCONT', 'ASHOKA', 'CEMPRO', 'DBL', 'EIEL', 'HCC', 'HGINFRA', 'KNRCON', 'PNCINFRA', 'POWERMECH', 'TECHNOE', 'WELENT',
    ],

    # ── Energy ───────────────────────────────────────────────
    'Oil-Gas': [
        # Exploration, refining, city gas distribution
        'RELIANCE', 'ONGC', 'GAIL', 'IGL', 'MGL', 'PETRONET',
        'OIL',         # Oil India — upstream oil & gas exploration (PSU)
        'HINDPETRO',   # HPCL — refining & petroleum marketing (PSU)
        'IOC',         # Indian Oil Corporation — largest refiner + petrol pump network
        'ATGL',  # Adani Total Gas — city gas distribution (CNG, PNG)
        'BPCL',  # BPCL — refining + retail fuel (PSU)
        'CASTROLIND',  # Castrol India — automotive & industrial lubricants
        'CHENNPETRO',  # Chennai Petroleum — refining (PSU, IOCL subsidiary)
        'COALINDIA',  # Coal India — world's largest coal producer (PSU)
        'MRPL',  # MRPL — Mangalore refinery (ONGC subsidiary)
    
        'AEGISLOG', 'AEGISVOPAK',
    ],
    'Power-Renewables': [
        # Power generation and transmission — solar, thermal, hydro, wind
        'NTPC', 'POWERGRID', 'TATAPOWER', 'ADANIGREEN', 'TORNTPOWER', 'CESC',
        'UTLSOLAR',    # UTL Solar — solar inverters, PV modules & off-grid solutions
        'WAAREERTL',   # Waaree Renewables — solar EPC & O&M services
        'ADANIPOWER',  # Adani Power — thermal power generation
        'SUZLON',      # Suzlon Energy — wind turbine maker & IPP
        'TRUALT',      # TruAlt Bioenergy — sustainable aviation fuel & bioenergy
        'JSWENERGY',   # JSW Energy — thermal + hydro + renewables (JSW group)
        'WAAREEENER',  # Waaree Energies — solar panel manufacturer (largest in India)
        'KPEL',        # KP Energy — wind energy project development (IPP + EPC)
        'NLCINDIA',    # NLC India — lignite mining + solar & thermal power (PSU)
        'ACMESOLAR',  # ACME Solar Holdings — utility-scale solar IPP
        'ADANIENSOL',  # Adani Energy Solutions — power T&D, smart metering
        'JPPOWER',  # Jaiprakash Power — thermal + hydro power generation
        'NHPC',  # NHPC — hydro power PSU
        'NTPCGREEN',  # NTPC Green Energy — renewable arm of NTPC
        'SJVN',  # SJVN — hydro + solar power PSU
    
        'BORORENEW', 'EMMVEE', 'GMRP&UI', 'INOXGREEN', 'KPIGREEN', 'NAVA', 'PTC', 'RPOWER', 'RTNPOWER', 'SAATVIKGL', 'SWSOLAR', 'VIKRAMSOLR', 'WEBELSOLAR',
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
        'CONCOR',  # CONCOR — container rail freight (PSU monopoly on rail logistics)
        'FSL',  # Firstsource Solutions — BPM services (BFSI, healthcare)
        'GMRAIRPORT',  # GMR Airports — Delhi & Hyderabad airports operator
        'JSWINFRA',  # JSW Infrastructure — port operator (JSW group)
        'REDINGTON',  # Redington India — IT product distribution (Apple, HP, Lenovo)
        'ECLERX',  # eClerx Services — KPO services for financial & digital industries
    
        'BLS', 'BLACKBUCK', 'CMSINFO', 'GPPL', 'QUESS', 'TVSSCS',
    ],
    'Aviation': [
        'INDIGO',  # IndiGo — dominant low-cost carrier
        'FLYSBS',  # FlySBS Aviation — regional airline (small cap)
    ],
    'Hospitality': [
        'INDHOTEL', 'LEMONTREE', 'CHALET',
        'ORIENTHOT', # Oriental Hotels — Taj group associate hotel chain
        'PVRINOX',   # PVR Inox — largest multiplex cinema chain in India
    
        'NESCO', 'SAMHI', 'THOMASCOOK',
    ],
    'Telecom': [
        'BHARTIARTL',
        'BHARTIHEXA',  # Bharti Hexacom — Airtel's NE India & Rajasthan circle
        'INDUSTOWER',  # Indus Towers — largest telecom tower company in India
        'TATACOMM',  # Tata Communications — global network, cloud, CDN
        'IDEA',  # Vodafone Idea — 3rd telecom operator (turnaround play)
    
        'ITI', 'OPTIEMUS', 'TTML',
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
    
        'ABLBL', 'AVL', 'AWFIS', 'CRIZAC', 'EMIL', 'ENTERO', 'IGIL', 'IXIGO', 'JSLL', 'JUSTDIAL', 'LENSKART', 'MEESHO', 'MMTC', 'MSTCLTD', 'PWL', 'RBA', 'SMARTWORKS', 'VMM', 'WEWORK',
        'VENTIVE', 'CAPILLARY', 'ONMOBILE',
    ],

    # ── REITs & Real Estate InvITs ───────────────────────────
    'REITs': [
        'EMBASSY',    # Embassy Office Parks REIT — largest office REIT in India
        'MINDSPACE',  # Mindspace Business Parks REIT — office parks (Mumbai, Pune, Hyd)
        'BIRET',      # Brookfield India Real Estate Trust — office REIT
        'NXST',       # Nexus Select Trust REIT — retail mall REIT (17 malls)
        'KRT',        # KRT — Nifty REITs & Realty index constituent
    ],

    # ── New Sectors (Nifty 500 expansion) ────────────────────
    'Textiles': [
        'KPRMILL',    # KPR Mill — yarn, fabric, garments, ethanol (integrated)
        'TRIDENT',    # Trident — terry towels, bed linen, yarn, paper
        'WELSPUNLIV', # Welspun Living — home textiles (towels, sheets) global exports
    
        'ALOKINDS', 'ARVIND', 'GOKEX', 'ICIL', 'KITEX', 'PGIL', 'RAYMONDLSL', 'VTL',
    ],
    'Media': [
        'SAREGAMA',   # Saregama India — music catalogue monetisation + Carvaan
        'NAVNETEDUL',  # Navneet Education — textbooks, stationery, digital learning
        'SUNTV',      # Sun TV Network — south India's largest broadcaster
        'ZEEL',       # Zee Entertainment — broadcast, OTT (ZEE5), studios
        'DBCORP',  # D.B. Corp — print media (Dainik Bhaskar, largest Hindi newspaper)
        'HATHWAY',  # Hathway Cable & Datacom — cable TV + broadband ISP
        'NAZARA',  # Nazara Technologies — mobile gaming & esports platform
        'NETWORK18',  # Network18 Media — news (CNBCTV18, CNN-News18) + entertainment
        'TIPSMUSIC',  # Tips Music — music streaming rights & catalogue monetisation
    
        'PFOCUS',
    ],
    'Diversified': [
        '3MINDIA',    # 3M India — industrial, consumer, healthcare, transport products
        'DCMSHRIRAM', # DCM Shriram — sugar, chlor-alkali, cement, seeds
        'GODREJIND',  # Godrej Industries — chemicals, real estate, FMCG holding
    
        'JKPAPER',
    ],

    # ── Bismoy's holdings (always screened) ──────────────────
    'Smallcap': [
        'PARAS', 'AZAD',
    ],

    # ── Chartink Ascending Triangle additions (2026-07-30) ───
    'Textile': [
        'JAYSREETEA', 'SIGIND', 'TFL', 'PAVNAIND',
    ],
    'Miscellaneous': [
        'SULA', 'TAALTECH', 'MATRIMONY', 'KOVAI', 'MUTHOOTCAP',
        'DEN', 'UGROCAP', 'BOROSCI', 'NEPHROPLUS', 'NURECA',
        'SHILCTECH', 'TEXINFRA', 'DYNPRO', 'GOPAL', 'MAHASTEEL',
        'XCHANGING', 'ALEMBICLTD', 'KILITCH', 'PVSL', 'MEDICO',
        'HEXATRADEX', 'NAHARCAP', 'DELTAMAGNT', 'CORALFINAC',
        'SADBHAV', 'SICALLOG', 'NIBL', 'CPEDU', 'GVPTECH',
        'REGAAL', 'MAHAPEXLTD', 'NDGL', 'HPIL',
    ],
}

# ── WATCHLIST: dynamic universe from universe.py ──────────────────
# Loads from universe_cache.json (built by `python3 universe.py --refresh`).
# Falls back to SECTOR_MAP if cache is missing (e.g. first install).
# SECTOR_MAP above is kept for sector classification in pretrade_check.
import json as _json, os as _os

_cache_path = _os.path.join(_os.path.dirname(__file__), 'universe_cache.json')
try:
    with open(_cache_path) as _f:
        _u = _json.load(_f)
    WATCHLIST = _u['symbols']
except (FileNotFoundError, KeyError, ValueError):
    # Fallback: derive from SECTOR_MAP while cache doesn't exist yet
    WATCHLIST = list(dict.fromkeys(
        sym for syms in SECTOR_MAP.values() for sym in syms
    ))

# Always merge IPO additions (new listings tracked by ipo.py before they
# accumulate 12 months of history and enter the dynamic universe).
_ipo_wl_path = _os.path.join(_os.path.dirname(__file__), 'watchlist_ipo.json')
try:
    with open(_ipo_wl_path) as _f:
        _ipo_extras = _json.load(_f)
    WATCHLIST = list(dict.fromkeys(WATCHLIST + [s for s in _ipo_extras if s]))
except (FileNotFoundError, ValueError):
    pass
del _json, _os, _cache_path, _ipo_wl_path

# ── Entry Report Settings ─────────────────────────────────────
# Minimum score to be shown in ENTRY READY / WAIT / WATCH sections.
# Setups below this score are counted in stats but shown in SKIP.
ENTRY_REPORT_MIN_SCORE    = 70
# Max setups to show in the WAIT and WATCH sections (avoid clutter).
ENTRY_REPORT_MAX_WAIT     = 5
ENTRY_REPORT_MAX_WATCH    = 5
# "Best N" callout threshold: show a ranked shortlist if entry-ready > N.
ENTRY_REPORT_TOP_PRIORITY = 5
