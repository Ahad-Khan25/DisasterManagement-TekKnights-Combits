"""Compact extraction schema and lean prompt for the Relief Reader (area tag: 'reading')."""
from src.relief.rules import ROLE_CATEGORIES, ROMAN_URDU_GLOSSARY

FACT_KINDS = {
    "camp", "pop", "rate", "horizon", "pool", "tranche", "price",
    "vehicle", "staff", "shifts", "clinician", "policy", "constraint",
    "dispatch_order", "pool_transfer",
}

EXTRACTION_JSON_SCHEMA = {
    "type": "object",
    "required": ["messages"],
    "properties": {"messages": {"type": "array"}},
}

SYSTEM_PROMPT = f"""Extract flood-relief facts into SINGLE-LINE MINIFIED JSON (no newlines, no markdown, omit unused keys). Copy numbers literally (Rs 50,000->50000, 50%->50, two->2, whole month->30). NO math.
Roman Urdu: {ROMAN_URDU_GLOSSARY}.
Format: {{"messages":[{{"id":1,"sender":"str","role":"ROLE","date":"MM-DD","rel":"in_scope|request|irrelevant","facts":[FACT]}}]}}
ROLE: district_office|ngo_director|donor|finance|supplier|transport_coordinator|driver|medical|volunteer_coordinator|village_contact|media|unknown
Use rel="request" ONLY for questions asking permission (e.g. "Can we film...?"). Statements/actions ("I will send...") MUST be rel="in_scope".
FACTs ("v","n","c" MUST be numbers only; strings go in "sc" or "u"):
camp: {{"k":"camp","s":camp_name,"v":cap_num,"ef":"MM-DD"}}
pop: {{"k":"pop","s":"families"|group,"v":count_num,"sc":"official|informal|vulnerable"}}
rate: {{"k":"rate","s":"persons_per_family|women_children_pct|ration_kg_per_family_day","v":num}}
horizon: {{"k":"horizon","s":"operation","v":days_num,"ef":"MM-DD","sc":"MM-DD"}}
policy: {{"k":"policy","s":"conflict_count|cross_pool_transfer|separate_women_children","sc":"higher|lower|official|forbid|require"}}
pool: {{"k":"pool","s":pool_name,"v":total_rs,"sc":"food|medical|shelter,transport"}}
tranche: {{"k":"tranche","s":pool_name,"v":amt_rs,"ef":"MM-DD"}}
price: {{"k":"price","s":"ration|bedding_kit|medicine_pack|delivery","v":rs,"u":"kg|family|person|trip","sc":"food|shelter|medical","ef":"MM-DD","rd":"kal se|tomorrow"}}
vehicle: {{"k":"vehicle","s":"truck|pickup|van","n":count,"v":cap_kg,"c":trip_rs,"sc":""}} (put ONLY attributes explicitly stated for THAT vehicle in "sc", e.g. "4x4" or "generator,cold_box"; "" if standard!)
staff: {{"k":"staff","s":"volunteers","v":count,"n":hour_cap}}
shifts: {{"k":"shifts","s":"camp_shifts","v":shifts_day,"n":hrs_shift,"c":min_vol,"sc":"08:00-20:00"}}
clinician: {{"k":"clinician","s":name,"u":"doctor","sc":"until 18:00"}}
constraint:
  road closed: {{"k":"constraint","s":bridge_or_road_name,"u":"road_status","sc":"closed"}}
  camp vehicle limit: {{"k":"constraint","s":camp_name,"u":"only_vehicle","sc":"pickup"}}
  cold-chain rule: {{"k":"constraint","s":item_name,"u":"require_attr","sc":"cold_box,generator"}}
  other limit: {{"k":"constraint","s":target,"u":"unavailable_on|max_trips_day|curfew|min_order_kg|expires_on","v":num,"ef":"MM-DD","sc":str}}
dispatch_order (someone says they will send X days or X kg of rations in N trucks): {{"k":"dispatch_order","s":"ration","v":30,"n":1,"u":"days","sc":"truck","rd":"tomorrow"}}
pool_transfer (moving money across donor pools): {{"k":"pool_transfer","s":"from->to","v":amt_num}}"""
