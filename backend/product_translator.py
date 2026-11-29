"""Auto-translation & Tanglish/Hinglish transliteration resolver for 115+ produce items."""
from __future__ import annotations

from difflib import SequenceMatcher
import json
import re

from llm_provider import generate_text, get_active_provider

# (canonical English name, Tamil script, Hindi script, default unit, category, Latin transliterations/aliases)
_PRODUCE_LEXICON: list[tuple[str, str, str, str, str, str]] = [
    # Core vegetables
    ("Tomato", "தக்காளி", "टमाटर", "kg", "vegetable", "thakkali,thakkaali,thakali,takali,tamatar,tamaatar,tomato,tomatoe,nattu thakkali,bangalore thakkali"),
    ("Onion", "வெங்காயம்", "प्याज", "kg", "vegetable", "vengayam,vengaayam,chinna vengayam,periya vengayam,ulli,pyaz,pyaaz,kanda,onion"),
    ("Small Onion", "சின்ன வெங்காயம்", "छोटा प्याज", "kg", "vegetable", "chinna vengayam,sambar vengayam,shallots,shallot,small onion,madras onion"),
    ("Potato", "உருளைக்கிழங்கு", "आलू", "kg", "vegetable", "urulaikizhangu,urulakelangu,urulaikelangu,urulakilangu,urulaikilangu,urulakizhangu,urulai,urulakkizhangu,aloo,alu,batata,potato"),
    ("Brinjal", "கத்தரிக்காய்", "बैंगन", "kg", "vegetable", "kathirikai,kathirikkai,kaththirikkai,vankaya,baingan,eggplant,brinjal"),
    ("Carrot", "கேரட்", "गाजर", "kg", "vegetable", "carrot,carat,kerat,gajar,gaajar"),
    ("Ladies Finger", "வெண்டைக்காய்", "भिंडी", "kg", "vegetable", "vendakkai,vendakai,vendakkaai,bendakaya,bhindi,okra,lady finger,ladies finger"),
    ("Cauliflower", "காலிஃபிளவர்", "फूल गोभी", "piece", "vegetable", "cauliflower,gobhi,gobi,phool gobhi,cauli flower"),
    ("Cabbage", "முட்டைகோஸ்", "पत्ता गोभी", "piece", "vegetable", "muttaikose,muttaikoz,muttaikos,patta gobhi,bandh gobhi,cabbage"),
    ("Green Chilli", "பச்சை மிளகாய்", "हरी मिर्च", "kg", "vegetable", "pachai milagai,pacha milagai,milagai,hari mirch,mirchi,green chilli,chilli,chili"),
    ("Red Chilli", "காய்ந்த மிளகாய்", "लाल मिर्च", "kg", "vegetable", "kaintha milagai,varamilagai,lal mirch,red chilli,dry chilli"),
    ("Capsicum", "குடைமிளகாய்", "शिमला मिर्च", "kg", "vegetable", "kudaimilagai,kudai milagai,shimla mirch,bell pepper,capsicum"),
    ("Cucumber", "வெள்ளரிக்காய்", "खीरा", "kg", "vegetable", "vellarikkai,vellarikai,vellari,kheera,khira,kakdi,cucumber"),
    ("Drumstick", "முருங்கைக்காய்", "सहजन", "kg", "vegetable", "murungaikkai,murungakkai,murungai,sahjan,munga,drumstick"),
    ("Beans", "பீன்ஸ்", "बीन्स", "kg", "vegetable", "beans,french beans,bean,phali"),
    ("Broad Beans", "அவரைக்காய்", "सेम फली", "kg", "vegetable", "avaraikkai,avarakkai,avarai,sem,broad beans,flat beans"),
    ("Cluster Beans", "கொத்தவரங்காய்", "ग्वार फली", "kg", "vegetable", "kothavarangai,kothavarai,gawar,guar phali,cluster beans"),
    ("Long Beans", "காராமணி", "लोबिया", "kg", "vegetable", "karamani,payaru,lobia,long beans,yardlong bean"),
    ("Green Peas", "பட்டாணி", "मटर", "kg", "vegetable", "pattani,pachai pattani,matar,peas,green peas"),
    ("Beetroot", "பீட்ரூட்", "चुकंदर", "kg", "vegetable", "beetroot,beet root,chukandar"),
    ("Radish", "முள்ளங்கி", "मूली", "kg", "vegetable", "mullangi,mulangi,mooli,muli,radish"),
    ("Turnip", "நூல்கோல்", "शलजम", "kg", "vegetable", "noolkol,knol khol,kohlrabi,shalgam,turnip"),
    ("Chayote", "சௌசௌ", "चायोटे", "kg", "vegetable", "chow chow,chowchow,chayote,seemai kathirikkai"),
    ("Corn", "சோளம்", "मक्का", "piece", "vegetable", "cholam,makkacholam,makka,bhutta,sweet corn,corn"),
    ("Baby Corn", "பேபி கார்ன்", "बेबी कॉर्न", "pack", "vegetable", "baby corn,babycorn"),
    ("Mushroom", "காளான்", "मशरूम", "pack", "vegetable", "kaalan,kalan,mushroom,khumb"),
    ("Broccoli", "ப்ரோக்கோலி", "ब्रोकली", "piece", "vegetable", "broccoli,brocoli"),
    ("Garlic", "பூண்டு", "लहसुन", "kg", "vegetable", "poondu,vellapoondu,lahsun,lehsun,garlic"),
    ("Ginger", "இஞ்சி", "अदरक", "kg", "vegetable", "inji,adrak,garlic ginger,ginger"),
    ("Lemon", "எலுமிச்சை", "नींबू", "piece", "vegetable", "elumichai,elumichampazham,elummichai,nimbu,neembu,lemon,lime"),
    ("Raw Banana", "வாழைக்காய்", "कच्चा केला", "piece", "vegetable", "vazhaikkai,vazhakkai,valakkai,kachcha kela,plantain,raw banana"),
    ("Banana Flower", "வாழைப்பூ", "केले का फूल", "piece", "vegetable", "vazhaipoo,valapoo,vazhappoo,kele ka phool,banana flower"),
    ("Banana Stem", "வாழைத்தண்டு", "केले का तना", "piece", "vegetable", "vazhaithandu,valathandu,vazhathandu,banana stem"),
    ("Raw Mango", "மாங்காய்", "कच्चा आम", "kg", "vegetable", "mangai,maangai,kairi,kachcha aam,raw mango"),
    ("Raw Papaya", "பச்சை பப்பாளி", "कच्चा पपीता", "kg", "vegetable", "pachai pappali,kachcha papita,raw papaya"),
    ("Raw Jackfruit", "பலாக்காய்", "कटहल", "kg", "vegetable", "palakkai,palakai,kathal,raw jackfruit"),
    ("Turkey Berry", "சுண்டைக்காய்", "सुंडक्काई", "kg", "vegetable", "sundakkai,sundaikkai,turkey berry"),
    ("Amla", "நெல்லிக்காய்", "आंवला", "kg", "vegetable", "nellikai,nellikkai,periya nellikai,amla,gooseberry"),

    # Gourds
    ("Bitter Gourd", "பாகற்காய்", "करेला", "kg", "vegetable", "pavakkai,paavakkai,pagarkai,karela,bitter gourd"),
    ("Bottle Gourd", "சுரைக்காய்", "लौकी", "piece", "vegetable", "suraikkai,sorakkai,surakkai,lauki,ghiya,doodhi,bottle gourd"),
    ("Ridge Gourd", "பீர்க்கங்காய்", "तोरई", "kg", "vegetable", "peerkangai,peerkkankai,torai,turai,ridge gourd"),
    ("Snake Gourd", "புடலங்காய்", "चिचिंडा", "kg", "vegetable", "pudalangai,pudalankai,podalangai,chichinda,snake gourd"),
    ("Ivy Gourd", "கோவக்காய்", "कुंदरू", "kg", "vegetable", "kovakkai,kovakai,kovaikkai,kundru,tindora,ivy gourd"),
    ("Ash Gourd", "வெள்ளை பூசணிக்காய்", "पेठा", "kg", "vegetable", "vellai poosani,poosanikkai,kalyana poosani,petha,ash gourd,white pumpkin"),
    ("Pumpkin", "மஞ்சள் பூசணிக்காய்", "कद्दू", "kg", "vegetable", "poosanikkai,parangikkai,manjal poosani,kaddu,sitaphal,pumpkin"),
    ("Pointed Gourd", "பர்வல்", "परवल", "kg", "vegetable", "parval,parwal,pointed gourd"),

    # Roots & Tubers
    ("Sweet Potato", "சர்க்கரைவள்ளிக்கிழங்கு", "शकरकंद", "kg", "vegetable", "sakkaraivalli,sarkaravalli,sakkaraivalli kizhangu,shakarkand,sweet potato"),
    ("Elephant Yam", "சேனைக்கிழங்கு", "जिमीकंद", "kg", "vegetable", "senaikizhangu,senai kizhangu,senai,jimikand,suran,yam,elephant yam"),
    ("Taro Root", "சேப்பங்கிழங்கு", "अरबी", "kg", "vegetable", "seppankizhangu,seppangizhangu,cheppankizhangu,arbi,arvi,taro,colocasia"),
    ("Tapioca", "மரவள்ளிக்கிழங்கு", "कसावा", "kg", "vegetable", "maravalli,maravallikizhangu,kuchi kizhangu,tapioca,cassava"),
    ("Karunai Kizhangu", "கருணைக்கிழங்கு", "सूरन", "kg", "vegetable", "karunai kizhangu,pidi karunai,karunai,yam root"),
    ("Koorkan", "கூர்க்கன் கிழங்கு", "कोओर्कन", "kg", "vegetable", "koorkankizhangu,koorkan,chinese potato,sirukizhangu"),

    # Greens & Herbs (Keerai / Saag)
    ("Coriander", "கொத்தமல்லி", "धनिया", "bunch", "vegetable", "kothamalli,koththamalli,malli,dhania,dhaniya,coriander,coriender,cilantro"),
    ("Curry Leaves", "கறிவேப்பிலை", "कड़ी पत्ता", "bunch", "vegetable", "kariveppilai,karuveppilai,karuvepilai,kadi patta,curry leaves,curry leaf"),
    ("Mint", "புதினா", "पुदीना", "bunch", "vegetable", "pudina,puthina,mint,mint leaves"),
    ("Spinach", "பசலைக்கீரை", "पालक", "bunch", "vegetable", "palak,pasalai keerai,keerai,spinach"),
    ("Amaranth Greens", "அரைக்கீரை", "चौलाई", "bunch", "vegetable", "arai keerai,araikeerai,siru keerai,sirukeerai,mulaikeerai,thandu keerai,chaulai,amaranth"),
    ("Drumstick Leaves", "முருங்கைக்கீரை", "सहजन के पत्ते", "bunch", "vegetable", "murungai keerai,murungaikeerai,drumstick leaves,moringa leaves"),
    ("Fenugreek Leaves", "வெந்தயக்கீரை", "मेथी", "bunch", "vegetable", "venthaya keerai,vendhaya keerai,methi,fenugreek leaves"),
    ("Ponnanganni", "பொன்னாங்கண்ணி கீரை", "पोंनांगन्नी", "bunch", "vegetable", "ponnanganni,ponnankanni,ponnanganni keerai"),
    ("Manathakkali", "மணத்தக்காளி கீரை", "मकोय", "bunch", "vegetable", "manathakkali,manathakkali keerai,sukku keerai"),
    ("Agathi Keerai", "அகத்திக்கீரை", "अगस्त्य", "bunch", "vegetable", "agathi,agathi keerai"),
    ("Sorrel Leaves", "புளிச்சக்கீரை", "अंबाडी", "bunch", "vegetable", "pulicha keerai,gongura,ambadi,sorrel leaves"),
    ("Vallarai", "வல்லாரை கீரை", "ब्राह्मी", "bunch", "vegetable", "vallarai,vallarai keerai,brahmi"),
    ("Thoothuvalai", "தூதுவளை", "कंटकारी", "bunch", "vegetable", "thoothuvalai,thuthuvalai"),
    ("Spring Onion", "வெங்காயத்தாள்", "हरा प्याज", "bunch", "vegetable", "vengayathal,vengaya thal,hara pyaz,spring onion,scallion"),
    ("Dill Leaves", "சதகுப்பை", "सोया", "bunch", "vegetable", "sathakuppai,soya,dill,dill leaves"),
    ("Lettuce", "லெட்யூஸ்", "सलाद पत्ता", "piece", "vegetable", "lettuce,salad patta"),

    # Fruits & Coconut
    ("Banana", "வாழைப்பழம்", "केला", "bunch", "fruits", "vazhaipazham,valapazham,yelakki,poovan,rasthali,karpooravalli,nendran,kela,banana"),
    ("Coconut", "தேங்காய்", "नारियल", "piece", "fruits", "thengai,thenga,thengaai,nariyal,coconut"),
    ("Tender Coconut", "இளநீர்", "नारियल पानी", "piece", "fruits", "elaneer,ilaneer,ilani,tender coconut,green coconut"),
    ("Mango", "மாம்பழம்", "आम", "kg", "fruits", "mambazham,maampazham,mamphalam,aam,mango,alphonso,banganapalli,imam pasand"),
    ("Apple", "ஆப்பிள்", "सेब", "kg", "fruits", "apple,aappil,seb"),
    ("Orange", "ஆரஞ்சு", "संतरा", "kg", "fruits", "orange,kamala orange,santara,narangi"),
    ("Sweet Lime", "சாத்துக்குடி", "मौसंबी", "kg", "fruits", "sathukudi,saathukudi,mosambi,sweet lime"),
    ("Grapes", "திராட்சை", "अंगूर", "kg", "fruits", "thiratchai,drakshai,angoor,grapes,black grapes,green grapes"),
    ("Papaya", "பப்பாளி", "पपीता", "kg", "fruits", "pappali,papali,pappalipazham,papita,papeeta,papaya"),
    ("Guava", "கொய்யா", "अमरूद", "kg", "fruits", "koyya,koyyapazham,goyya,amrood,peru,guava"),
    ("Watermelon", "தர்பூசணி", "तरबूज", "kg", "fruits", "tharpoosani,tharbusani,tarbooz,tarbuj,watermelon"),
    ("Muskmelon", "முலாம்பழம்", "खरबूजा", "kg", "fruits", "mulampazham,kirni,kharbooja,muskmelon"),
    ("Pomegranate", "மாதுளை", "अनार", "kg", "fruits", "madhulai,mathulai,madhulampazham,anar,anaar,pomegranate"),
    ("Pineapple", "அன்னாசி", "अनानास", "piece", "fruits", "annasi,annasipazham,ananas,pineapple"),
    ("Sapota", "சப்போட்டா", "चीकू", "kg", "fruits", "sapota,sappota,chikoo,chiku"),
    ("Custard Apple", "சீத்தாப்பழம்", "शरीफा", "kg", "fruits", "seethapazham,sithapazham,sitaphal,sharifa,custard apple"),
    ("Jackfruit", "பலாப்பழம்", "कटहल", "kg", "fruits", "palapazham,palappazham,chakkai,kathal,jackfruit"),
    ("Fig", "அத்திப்பழம்", "अंजीर", "kg", "fruits", "athipazham,aththipazham,anjeer,fig"),
    ("Dates", "பேரீச்சம்பழம்", "खजूर", "pack", "fruits", "perichampazham,khajoor,dates"),
    ("Pear", "பேரிக்காய்", "नाशपाती", "kg", "fruits", "perikkai,nashpati,pear"),
    ("Plum", "ஆலுபுகாரா", "आलूबुखारा", "kg", "fruits", "alubukhara,plum"),
    ("Kiwi", "கிவி", "कीवी", "piece", "fruits", "kiwi"),
    ("Dragon Fruit", "டிராகன் பழம்", "ड्रैगन फ्रूट", "piece", "fruits", "dragon fruit,dragonfruit"),
    ("Avocado", "வெண்ணெய் பழம்", "एवोकाडो", "piece", "fruits", "avocado,butter fruit,vennai pazham"),
    ("Wood Apple", "விளாம்பழம்", "बेल", "piece", "fruits", "vilampazham,bel,wood apple"),
    ("Jamun", "நாவல் பழம்", "जामुन", "kg", "fruits", "naval pazham,naaval,jamun,black plum"),
    ("Palm Fruit", "நுங்கு", "ताड़गोला", "piece", "fruits", "nungu,tadgola,ice apple,palm fruit"),
    ("Star Fruit", "தமரட்டை", "कमरख", "kg", "fruits", "thamarattai,kamrakh,star fruit"),
    ("Tamarind", "புளி", "इमली", "kg", "vegetable", "puli,imli,tamarind"),
    ("Sugarcane", "கரும்பு", "गन्ना", "piece", "fruits", "karumbu,ganna,sugarcane"),
    ("Strawberry", "ஸ்ட்ராபெர்ரி", "स्ट्रॉबेरी", "pack", "fruits", "strawberry"),
    ("Strawberry Guava", "சீமை கொய்யா", "अमरूद", "kg", "fruits", "seemai koyya"),
    ("Rose Apple", "ஜம்பு நாவல்", "जामरूल", "kg", "fruits", "jambu,panneer koyya,water apple,rose apple"),
    ("Groundnut", "வேர்க்கடலை", "मूंगफली", "kg", "vegetable", "verkadalai,nilakkadalai,moongphali,groundnut,peanut"),
    ("Sweet Corn", "இனிப்பு சோளம்", "स्वीट कॉर्न", "piece", "vegetable", "inippu cholam,sweet corn"),
    # Daily count & kitchen essentials
    ("Eggs", "முட்டை", "अंडा", "piece", "essentials", "egg,eggs,muttai,mutta,nattu muttai,anda,ande,country egg"),
    ("Milk", "பால்", "दूध", "liter", "essentials", "paal,pal,doodh,milk"),
    ("Curd", "தயிர்", "दही", "pack", "essentials", "thayir,dahi,curd,yogurt"),
    ("Paneer", "பன்னீர்", "पनीर", "pack", "essentials", "paneer,panir,cottage cheese"),
    ("Bread", "பிரெட்", "ब्रेड", "pack", "essentials", "bread,pav"),
]


def _clean(text: str) -> str:
    return re.sub(r"[\W_]+", " ", (text or "").lower(), flags=re.UNICODE).strip()


def get_lexicon_entries() -> list[dict]:
    """Return all built-in produce entries in Product-dict shape."""
    return [
        {
            "name": en,
            "name_ta": ta,
            "name_hi": hi,
            "unit": unit,
            "category": cat,
            "common_spellings": aliases,
        }
        for en, ta, hi, unit, cat, aliases in _PRODUCE_LEXICON
    ]


def _score_lexicon_match(query_clean: str, entry: tuple[str, str, str, str, str, str]) -> float:
    en, ta, hi, _unit, _cat, aliases = entry
    candidates = [en, ta, hi] + [a.strip() for a in aliases.split(",") if a.strip()]
    best = 0.0
    for cand in candidates:
        c_clean = _clean(cand)
        if not c_clean:
            continue
        if c_clean == query_clean:
            return 1.0
        # Handle Tanglish/Hinglish spelling variations like double letters (thakali vs thakkali)
        ratio = SequenceMatcher(None, query_clean, c_clean).ratio()
        if ratio > best:
            best = ratio
        if len(query_clean) >= 4 and (query_clean in c_clean or c_clean in query_clean):
            best = max(best, 0.84)
    return best


def _lookup_lexicon(name: str, min_fuzzy: float = 0.80) -> tuple[str, str, str, str, str, str] | None:
    q = _clean(name)
    if not q:
        return None
    best_entry = None
    best_score = 0.0
    for entry in _PRODUCE_LEXICON:
        score = _score_lexicon_match(q, entry)
        if score == 1.0:
            return entry
        if score > best_score:
            best_score = score
            best_entry = entry
    if best_entry and best_score >= min_fuzzy:
        return best_entry
    return None


def resolve_produce_name(
    raw_name: str,
    unit: str | None = None,
    name_ta: str | None = None,
    name_hi: str | None = None,
    common_spellings: str | None = None,
) -> dict[str, str]:
    """Resolve a raw input (English, Tanglish like 'thakkali', Hinglish, Tamil, or Hindi)
    into canonical English name + Tamil/Hindi script + unit + transliteration spellings."""
    cleaned_raw = re.sub(r"\s+", " ", (raw_name or "").strip())
    ta = (name_ta or "").strip()
    hi = (name_hi or "").strip()
    spellings = (common_spellings or "").strip()
    chosen_unit = (unit or "").strip().lower()
    category = "vegetable"
    canonical_name = cleaned_raw

    hit = _lookup_lexicon(cleaned_raw)
    if hit:
        en, lex_ta, lex_hi, lex_unit, lex_cat, lex_aliases = hit
        canonical_name = en
        ta = ta or lex_ta
        hi = hi or lex_hi
        chosen_unit = chosen_unit or lex_unit
        category = lex_cat
        alias_list = [a.strip() for a in (spellings or lex_aliases).split(",") if a.strip()]
        raw_lower = cleaned_raw.lower()
        if raw_lower and raw_lower not in {a.lower() for a in alias_list} and raw_lower != en.lower():
            alias_list.append(raw_lower)
        spellings = ",".join(alias_list)
    elif get_active_provider() != "deterministic":
        system = (
            "The user typed a vegetable, fruit, or grocery item (possibly in Tanglish/Tamil transliteration like 'vendakkai', "
            "Hinglish like 'bhindi', Tamil script, Hindi script, or English). "
            "Identify the canonical English name, Tamil script, Hindi script, common unit ('kg', 'bunch', 'piece', or 'pack'), "
            "category ('vegetable' or 'fruits'), and 4-6 lowercase Latin transliterations separated by commas. "
            'Return ONLY valid JSON: {"name": "...", "name_ta": "...", "name_hi": "...", "unit": "kg", "category": "vegetable", "common_spellings": "..."}.'
        )
        try:
            resp = generate_text(system, f"Produce input: {cleaned_raw}", max_tokens=180, temperature=0.0)
            raw_txt = (resp.get("text") or "").strip()
            match = re.search(r"\{[\s\S]*\}", raw_txt)
            if match:
                parsed = json.loads(match.group(0))
                if isinstance(parsed.get("name"), str) and parsed["name"].strip():
                    canonical_name = parsed["name"].strip()[:80]
                if not ta and isinstance(parsed.get("name_ta"), str):
                    ta = parsed["name_ta"].strip()[:80]
                if not hi and isinstance(parsed.get("name_hi"), str):
                    hi = parsed["name_hi"].strip()[:80]
                if not chosen_unit and isinstance(parsed.get("unit"), str):
                    chosen_unit = parsed["unit"].strip().lower()[:10]
                if isinstance(parsed.get("category"), str) and parsed["category"].strip():
                    category = parsed["category"].strip()[:40]
                if not spellings and isinstance(parsed.get("common_spellings"), str):
                    spellings = parsed["common_spellings"].strip()[:200]
        except Exception:
            pass

    if not chosen_unit:
        chosen_unit = "kg"

    alias_parts = [a.strip() for a in spellings.split(",") if a.strip()]
    for extra in (cleaned_raw.lower(), canonical_name.lower()):
        if extra and extra not in {a.lower() for a in alias_parts}:
            alias_parts.append(extra)
    spellings = ",".join(alias_parts)[:200]

    # Title-case canonical English name if it looks all-lowercase ASCII
    if canonical_name and canonical_name.isascii() and canonical_name == canonical_name.lower():
        canonical_name = canonical_name.title()

    return {
        "name": canonical_name[:80],
        "name_ta": ta[:80] if ta else "",
        "name_hi": hi[:80] if hi else "",
        "unit": chosen_unit[:10],
        "category": category[:40],
        "common_spellings": spellings,
        "matched_lexicon": bool(hit),
    }


def translate_product_metadata(
    name: str,
    name_ta: str | None = None,
    name_hi: str | None = None,
    common_spellings: str | None = None,
    unit: str | None = None,
) -> dict[str, str]:
    """Backwards-compatible wrapper for product translation + canonical Tanglish/Hinglish resolution."""
    return resolve_produce_name(
        name,
        unit=unit,
        name_ta=name_ta,
        name_hi=name_hi,
        common_spellings=common_spellings,
    )
