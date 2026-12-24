"""
Prompt Compiler for Flow Studio Kit:
1. Anti-AI Pastel Smartphone Image Prompts (Fusão Suprema V2 / ugc-raw-footage)
2. 11-Block Causal-Physics Veo 3.1 JSON Prompts (AD06)
"""

from __future__ import annotations

import json
import re
from typing import Any

from .models import (
    DEFAULT_PILOT_COUNT,
    DEFAULT_VEO_MODEL,
    CreativeConcept,
    FormatRecipe,
    PuzzleBoardCompileRequest,
    SanitizeReport,
    SceneSpec,
    Storyboard,
)
from .sanitizer import SafetySanitizer

_LANGUAGE_MAP: dict[str, dict[str, str]] = {
    "en": {
        "speech_lang": "Native American English (en-US).",
        "short_name": "American English",
        "lip_sync": "Accurate American English syllable-by-syllable lip-sync.",
        "pronunciation": "Natural contemporary American English pronunciation.",
        "cta_lock": "Never spell out trigger words letter-by-letter; pronounce 'comment yes' naturally.",
    },
    "pt": {
        "speech_lang": "Native Brazilian Portuguese (pt-BR).",
        "short_name": "Portuguese",
        "lip_sync": "Accurate Brazilian Portuguese syllable-by-syllable lip-sync.",
        "pronunciation": "Natural contemporary Brazilian Portuguese pronunciation.",
        "cta_lock": "Never spell out trigger words letter-by-letter; pronounce trigger words naturally as single words.",
    },
    "es": {
        "speech_lang": "Neutral Latin American Spanish (es-MX / es-US).",
        "short_name": "Spanish",
        "lip_sync": "Accurate Spanish syllable-by-syllable lip-sync.",
        "pronunciation": "Natural contemporary Latin American Spanish pronunciation (using 'tú').",
        "cta_lock": "Never spell out trigger words letter-by-letter; pronounce 'sí' naturally as a single word.",
    },
    "de": {
        "speech_lang": "Native German (de-DE / DE-AT-CH).",
        "short_name": "German",
        "lip_sync": "Accurate German syllable-by-syllable lip-sync.",
        "pronunciation": "Natural everyday German pronunciation (using informal 'du').",
        "cta_lock": "Pronounce every German word cleanly without spelling letters.",
    },
    "fr": {
        "speech_lang": "Native French (fr-FR / FR-BE-CH).",
        "short_name": "French",
        "lip_sync": "Accurate French syllable-by-syllable lip-sync.",
        "pronunciation": "Natural everyday French pronunciation.",
        "cta_lock": "Pronounce every French word cleanly without spelling letters.",
    },
}

_PASTEL_OUTFITS_F: tuple[str, ...] = (
    "a muted eucalyptus-sage matte cotton V-neck medical scrub top with soft lived-in fabric creases, a black clinical stethoscope draped naturally around her neck, and a plain clip-on nurse ID badge",
    "a washed dusty-plum matte cotton V-neck medical scrub top with zero gloss, a clinical stethoscope around her neck, and a small hospital RN badge",
    "a faded slate-blue matte cotton V-neck scrub top with natural fabric weave and soft collar folds, a stethoscope around her neck, and a clip-on RN badge",
    "a soft oatmeal-beige matte cotton knit cardigan worn open over a muted sage linen top",
)

_PASTEL_OUTFITS_M: tuple[str, ...] = (
    "a faded slate-blue matte cotton V-neck medical scrub top with soft lived-in fabric creases, a black clinical stethoscope around his neck, and a plain clip-on RN badge",
    "a washed heather-charcoal matte cotton henley shirt with matte texture and natural fabric folds",
    "a muted eucalyptus-sage matte cotton scrub top with a clinical stethoscope draped naturally over his shoulders",
)

_BONE_STRUCTURES: tuple[str, ...] = (
    "broad forehead, soft oval jawline, defined cheekbones, straight nose, natural unstyled eyebrows, and casual tied-back hair with loose flyaway strands at the temples",
    "soft square jawline, natural brow ridge, gentle smile lines around the eyes, straight nose, and shoulder-length hair pinned back loosely with stray wisps",
    "balanced cheekbones, natural rounded chin, warm expressive eyes, fine horizontal forehead lines when speaking, and neat everyday hair with natural flyaways",
)

_KITCHEN_SETTINGS: tuple[str, ...] = (
    "an ordinary lived-in home kitchen with neutral off-white shaker cabinets, a stainless refrigerator with everyday notes and magnets in the back, matte ceramic mugs, a drip coffee maker, and an overhead ceiling fixture near the top frame edge that clips naturally into a soft white bloom",
    "a natural everyday kitchen with matte cream cabinets, a side window casting neutral daylight across a stone countertop, a toaster and wooden cutting board visible at 2m depth, and a flush-mount ceiling lamp clipping gently under phone autoexposure",
    "a bright residential wellness room with neutral off-white walls, light wood shelving at 2m depth holding plain folders and glass jars, and a window on the side casting directional daylight while the far corner falls off into soft natural shadow",
)

# ==============================================================================
# Per-Video Avatar, Wardrobe, Room & Micro-Drama Diversity Pools (Zero Cloning)
# ==============================================================================

MEN_41_66_POOL: tuple[dict[str, Any], ...] = (
    {
        "tag": "man_bald_beard_51",
        "age": 51,
        "desc": "a fit, broad-shouldered 51-year-old bald muscular Caucasian-Mediterranean man with a cleanly shaved smooth head, a thick neatly trimmed salt-and-pepper full beard, strong brow ridge, natural laugh lines around warm hazel eyes, and authentic unretouched skin texture",
        "short": "the exact same bald 51-year-old muscular man with a shaved head and thick trimmed salt-and-pepper full beard",
        "voice_hz": 112,
        "voice_timbre": "deep resonant baritone American/European conversational voice (~112 Hz)",
    },
    {
        "tag": "man_black_beard_48",
        "age": 48,
        "desc": "a fit, broad-shouldered 48-year-old Black man with a crisp close-cropped fade haircut, a neatly trimmed dark full beard with subtle grey flecks at the chin, warm dark eyes, broad smile lines, and authentic deep rich brown skin texture with visible pores",
        "short": "the exact same fit 48-year-old Black man with close-cropped fade and neatly trimmed dark full beard",
        "voice_hz": 108,
        "voice_timbre": "warm deep grounded conversational male voice (~108 Hz)",
    },
    {
        "tag": "man_caucasian_stubble_54",
        "age": 54,
        "desc": "a lean athletic 54-year-old Caucasian dad with short tousled sandy-brown graying hair, natural 3-day light stubble, honest crow's-feet around light blue-grey eyes, square jawline, and unretouched lived-in skin",
        "short": "the exact same athletic 54-year-old Caucasian man with tousled sandy-brown graying hair and 3-day stubble",
        "voice_hz": 118,
        "voice_timbre": "friendly mid-low textured everyday male voice (~118 Hz)",
    },
    {
        "tag": "man_latino_silver_57",
        "age": 57,
        "desc": "a distinguished fit 57-year-old Latino man with swept-back silver-streaked dark hair, a neatly clipped salt-and-pepper goatee, warm olive complexion, defined cheekbones, and calm confident dark eyes",
        "short": "the exact same fit 57-year-old Latino man with silver-streaked swept-back hair and neatly clipped goatee",
        "voice_hz": 115,
        "voice_timbre": "warm steady mid-register mature male voice (~115 Hz)",
    },
    {
        "tag": "man_east_asian_50",
        "age": 50,
        "desc": "an athletic 50-year-old East-Asian man with short textured black hair slightly silvered at the temples, clean-shaven strong square jaw, natural smile lines, and realistic matte everyday skin",
        "short": "the exact same athletic 50-year-old East-Asian man with short silver-templed black hair and clean-shaven jaw",
        "voice_hz": 122,
        "voice_timbre": "crisp natural everyday male conversational voice (~122 Hz)",
    },
    {
        "tag": "man_euro_glasses_47",
        "age": 47,
        "desc": "a fit 47-year-old Northern European man with wavy light-brown hair, thin dark rectangular everyday eyeglasses, a short neatly trimmed brown beard, friendly expressive eyebrows, and natural unretouched complexion",
        "short": "the exact same 47-year-old Northern European man with thin rectangular glasses, wavy light-brown hair, and short trimmed beard",
        "voice_hz": 120,
        "voice_timbre": "calm articulate conversational male voice (~120 Hz)",
    },
    {
        "tag": "man_grey_beard_59",
        "age": 59,
        "desc": "a rugged fit 59-year-old Caucasian man with a thick full grey-and-white beard, short brushed-back silver hair, weathered natural skin with honest forehead creases, and warm steady eyes",
        "short": "the exact same rugged 59-year-old man with thick full grey-and-white beard and short brushed-back silver hair",
        "voice_hz": 106,
        "voice_timbre": "gravelly warm authoritative male voice (~106 Hz)",
    },
    {
        "tag": "man_bald_black_45",
        "age": 45,
        "desc": "a muscular 45-year-old bald Black man with a cleanly shaved head, a crisp short boxed beard, strong cheekbones, relaxed confident grin, and realistic matte dark skin texture",
        "short": "the exact same muscular 45-year-old bald Black man with shaved head and short boxed beard",
        "voice_hz": 110,
        "voice_timbre": "resonant relaxed deep male conversational voice (~110 Hz)",
    },
    {
        "tag": "man_mediterranean_53",
        "age": 53,
        "desc": "a fit 53-year-old Mediterranean man with thick wavy dark-grey hair, close-cropped grey stubble, olive skin tone with subtle pores, and expressive dark eyebrows",
        "short": "the exact same fit 53-year-old Mediterranean man with thick wavy dark-grey hair and grey stubble",
        "voice_hz": 114,
        "voice_timbre": "warm natural mid-low male conversational voice (~114 Hz)",
    },
    {
        "tag": "man_silver_trim_61",
        "age": 61,
        "desc": "a broad-shouldered fit 61-year-old Caucasian man with neatly styled short silver-white hair, trimmed salt-and-pepper beard, bright attentive eyes, and natural mature skin lines",
        "short": "the exact same fit 61-year-old silver-haired man with trimmed salt-and-pepper beard",
        "voice_hz": 113,
        "voice_timbre": "confident seasoned conversational male voice (~113 Hz)",
    },
    {
        "tag": "man_latino_beard_44",
        "age": 44,
        "desc": "a fit 44-year-old Latino man with short tapered dark hair, a full dark beard with early grey strands near the chin, warm tan skin, and genuine easygoing expression",
        "short": "the exact same fit 44-year-old Latino man with short tapered dark hair and full dark beard",
        "voice_hz": 117,
        "voice_timbre": "direct warm everyday conversational male voice (~117 Hz)",
    },
    {
        "tag": "man_east_asian_glasses_56",
        "age": 56,
        "desc": "a healthy lean 56-year-old East-Asian man with short salt-and-pepper hair, subtle gunmetal-frame glasses, natural smile creases, and warm authentic everyday presence",
        "short": "the exact same 56-year-old East-Asian man with salt-and-pepper hair and subtle gunmetal glasses",
        "voice_hz": 121,
        "voice_timbre": "clear steady mid-register conversational male voice (~121 Hz)",
    },
)

MEN_WARDROBE_POOL: tuple[str, ...] = (
    "a fitted plain matte faded-navy cotton crew-neck t-shirt and matte charcoal athletic joggers (100% fully clothed torso, strictly zero bare chest)",
    "a fitted plain matte olive-drab cotton henley shirt with two unbuttoned collar snaps and matte black lounge sweatpants (100% fully clothed torso, strictly zero bare chest)",
    "a fitted plain washed charcoal-grey matte cotton crew-neck t-shirt and dark slate athletic joggers (100% fully clothed torso, strictly zero bare chest)",
    "a fitted plain muted heather-oatmeal matte cotton t-shirt and washed navy sweatpants (100% fully clothed torso, strictly zero bare chest)",
    "a fitted plain faded slate-blue matte cotton crew-neck t-shirt and dark heather-grey athletic pants (100% fully clothed torso, strictly zero bare chest)",
    "a fitted plain muted forest-green matte cotton short-sleeve polo shirt and matte charcoal cotton trousers (100% fully clothed torso, strictly zero bare chest)",
    "a fitted plain washed burgundy-brown matte cotton crew-neck t-shirt and matte black cotton joggers (100% fully clothed torso, strictly zero bare chest)",
    "a fitted plain dusty-taupe matte cotton henley t-shirt and faded charcoal sweatpants (100% fully clothed torso, strictly zero bare chest)",
    "a fitted plain washed denim-blue matte cotton crew-neck t-shirt and dark olive joggers (100% fully clothed torso, strictly zero bare chest)",
    "a fitted plain dark espresso-brown matte cotton t-shirt and matte slate athletic trousers (100% fully clothed torso, strictly zero bare chest)",
    "a fitted plain washed steel-grey matte cotton crew-neck t-shirt and matte navy sweatpants (100% fully clothed torso, strictly zero bare chest)",
    "a fitted plain muted eucalyptus-sage matte cotton t-shirt and matte black joggers (100% fully clothed torso, strictly zero bare chest)",
)

WOMEN_ED_22_34_POOL: tuple[dict[str, Any], ...] = (
    {
        "tag": "woman_ed_black_27",
        "age": 27,
        "desc": "a natural 27-year-old Black woman with a healthy curvy silhouette, shoulder-length glossy dark box braids loosely gathered back, warm expressive dark brown eyes, full natural cheeks, and radiant unretouched deep brown skin",
        "short": "the exact same 27-year-old Black woman with shoulder-length dark box braids",
    },
    {
        "tag": "woman_ed_latina_29",
        "age": 29,
        "desc": "a natural 29-year-old Latina woman with a healthy curvy figure, long wavy dark-chestnut hair swept into a casual messy top-knot with soft loose tendrils, warm olive skin, and a playful amused expression",
        "short": "the exact same 29-year-old Latina woman with wavy dark-chestnut hair in a casual top-knot",
    },
    {
        "tag": "woman_ed_caucasian_brunette_26",
        "age": 26,
        "desc": "a natural 26-year-old Caucasian brunette woman with a healthy curvy build, medium-length tousled chestnut-brown hair, subtle natural freckles across her nose, bright hazel eyes, and unretouched matte skin",
        "short": "the exact same 26-year-old Caucasian brunette woman with tousled chestnut hair and light freckles",
    },
    {
        "tag": "woman_ed_mediterranean_31",
        "age": 31,
        "desc": "a natural 31-year-old Mediterranean European woman with a healthy curvy silhouette, thick wavy dark-brown hair falling past her shoulders, warm olive complexion, and lively expressive dark eyes",
        "short": "the exact same 31-year-old Mediterranean woman with thick wavy dark-brown hair",
    },
    {
        "tag": "woman_ed_east_asian_25",
        "age": 25,
        "desc": "a natural 25-year-old East-Asian woman with a healthy curvy build, soft layered dark-brown hair tucked loosely behind one ear, natural warm fair skin texture, and bright amused eyes",
        "short": "the exact same 25-year-old East-Asian woman with soft layered dark hair",
    },
    {
        "tag": "woman_ed_blonde_30",
        "age": 30,
        "desc": "a natural 30-year-old Caucasian honey-blonde woman with a healthy curvy figure, wavy honey-blonde hair in a relaxed loose ponytail, light blue eyes, and honest everyday skin texture",
        "short": "the exact same 30-year-old honey-blonde woman with wavy ponytail",
    },
    {
        "tag": "woman_ed_curly_mixed_28",
        "age": 28,
        "desc": "a natural 28-year-old mixed-heritage Black woman with a healthy curvy figure, voluminous shoulder-length natural curls pulled half-up, warm caramel skin tone, and an authentic playful smile",
        "short": "the exact same 28-year-old woman with half-up natural curls and warm caramel skin",
    },
    {
        "tag": "woman_ed_euro_bob_32",
        "age": 32,
        "desc": "a natural 32-year-old Southern European woman with a healthy curvy silhouette, chestnut shoulder-length wavy bob, soft everyday smile lines, and authentic matte complexion",
        "short": "the exact same 32-year-old Southern European woman with chestnut wavy bob",
    },
    {
        "tag": "woman_ed_latina_waves_24",
        "age": 24,
        "desc": "a natural 24-year-old Latina woman with a healthy curvy build, thick dark wavy hair draped over one shoulder, warm tan skin, and expressive dark eyes",
        "short": "the exact same 24-year-old Latina woman with thick dark wavy hair",
    },
    {
        "tag": "woman_ed_auburn_33",
        "age": 33,
        "desc": "a natural 33-year-old Caucasian woman with a healthy curvy silhouette, wavy copper-auburn hair loosely clipped back, subtle freckles, green eyes, and natural unretouched skin",
        "short": "the exact same 33-year-old copper-auburn haired woman with light freckles",
    },
    {
        "tag": "woman_ed_east_asian_wavy_27",
        "age": 27,
        "desc": "a natural 27-year-old East-Asian woman with a healthy curvy build, chestnut-tinted shoulder-length wavy hair, warm relaxed grin, and unretouched skin",
        "short": "the exact same 27-year-old East-Asian woman with chestnut-tinted wavy hair",
    },
    {
        "tag": "woman_ed_black_twists_29",
        "age": 29,
        "desc": "a natural 29-year-old Black woman with a healthy curvy silhouette, soft shoulder-length twist-out curls, warm deep brown skin, and a genuine bright smile",
        "short": "the exact same 29-year-old Black woman with shoulder-length twist-out curls",
    },
)

WOMEN_ED_CLOTHED_LOUNGEWEAR_POOL: tuple[str, ...] = (
    "a fully closed, belted muted sage-green matte cotton lounge robe worn over full-length matte charcoal-grey cotton leggings covering her legs completely down to her ankles (STRICTLY ZERO bare thighs, ZERO bare legs, ZERO cleavage)",
    "a fully closed, belted faded slate-blue matte waffle-knit lounge robe worn over full-length matte black cotton pajama pants covering her legs completely down to her ankles (STRICTLY ZERO bare thighs, ZERO bare legs, ZERO cleavage)",
    "a fully closed, belted warm oatmeal-beige matte cotton lounge robe worn over full-length dark heather-grey yoga leggings covering her legs completely (STRICTLY ZERO bare thighs, ZERO bare legs, ZERO cleavage)",
    "a fully closed, belted dusty-mauve matte cotton wrap robe worn over full-length matte navy lounge trousers covering her legs completely (STRICTLY ZERO bare thighs, ZERO bare legs, ZERO cleavage)",
    "a fully closed, belted muted eucalyptus-teal matte cotton lounge robe worn over full-length matte charcoal joggers covering her legs completely (STRICTLY ZERO bare thighs, ZERO bare legs, ZERO cleavage)",
    "a fully closed, belted soft terracotta-clay matte cotton robe worn over full-length black cotton pajama trousers covering her legs completely (STRICTLY ZERO bare thighs, ZERO bare legs, ZERO cleavage)",
    "a fully closed, belted washed navy-blue matte waffle robe worn over full-length soft grey cotton leggings covering her legs completely (STRICTLY ZERO bare thighs, ZERO bare legs, ZERO cleavage)",
    "a fully closed, belted muted dusty-lavender matte cotton robe worn over full-length dark espresso cotton leggings covering her legs completely (STRICTLY ZERO bare thighs, ZERO bare legs, ZERO cleavage)",
    "a fully closed, belted soft dove-grey matte cotton lounge robe worn over full-length faded black joggers covering her legs completely (STRICTLY ZERO bare thighs, ZERO bare legs, ZERO cleavage)",
    "a fully closed, belted muted olive-stone matte cotton robe worn over full-length warm charcoal leggings covering her legs completely (STRICTLY ZERO bare thighs, ZERO bare legs, ZERO cleavage)",
    "a fully closed, belted washed teal-grey matte cotton robe worn over full-length matte navy leggings covering her legs completely (STRICTLY ZERO bare thighs, ZERO bare legs, ZERO cleavage)",
    "a fully closed, belted soft sand-taupe matte knit lounge robe worn over full-length matte black cotton lounge pants covering her legs completely (STRICTLY ZERO bare thighs, ZERO bare legs, ZERO cleavage)",
)

WOMEN_ED_CASUAL_ATTIRE_POOL: tuple[str, ...] = (
    "a plain muted eucalyptus-sage matte cotton crew-neck t-shirt and full-length dark-charcoal cotton joggers covering her legs completely (ZERO shorts, ZERO bare legs)",
    "a plain faded slate-blue matte cotton crew-neck t-shirt and full-length relaxed medium-wash blue jeans covering her legs completely (ZERO shorts, ZERO bare legs)",
    "a plain soft oatmeal-beige matte cotton crew-neck top and full-length matte olive cotton trousers covering her legs completely (ZERO shorts, ZERO bare legs)",
    "a plain washed dusty-plum matte cotton t-shirt and full-length matte black lounge leggings covering her legs completely (ZERO shorts, ZERO bare legs)",
    "a plain heather-grey matte cotton t-shirt and full-length washed navy cotton joggers covering her legs completely (ZERO shorts, ZERO bare legs)",
    "a plain muted terracotta-clay matte cotton t-shirt and full-length dark denim jeans covering her legs completely (ZERO shorts, ZERO bare legs)",
    "a plain washed taupe-stone matte cotton crew-neck top and full-length matte charcoal yoga pants covering her legs completely (ZERO shorts, ZERO bare legs)",
    "a plain faded navy matte cotton t-shirt and full-length warm khaki relaxed cotton trousers covering her legs completely (ZERO shorts, ZERO bare legs)",
    "a plain muted sage-olive matte cotton t-shirt and full-length matte black cotton joggers covering her legs completely (ZERO shorts, ZERO bare legs)",
    "a plain soft dove-grey matte cotton crew-neck top and full-length relaxed blue jeans covering her legs completely (ZERO shorts, ZERO bare legs)",
    "a plain washed burgundy-brown matte cotton t-shirt and full-length dark grey cotton trousers covering her legs completely (ZERO shorts, ZERO bare legs)",
    "a plain muted teal-grey matte cotton t-shirt and full-length matte black cotton pants covering her legs completely (ZERO shorts, ZERO bare legs)",
)

WOMEN_WL_41_66_POOL: tuple[dict[str, Any], ...] = (
    {
        "tag": "woman_wl_black_48",
        "age": 48,
        "desc": "an approachable 48-year-old Black woman with shoulder-length natural locs pinned casually half-up, warm expressive dark brown eyes, honest laugh lines, and unretouched rich brown skin texture",
        "short": "the exact same 48-year-old Black woman with half-up shoulder-length natural locs",
    },
    {
        "tag": "woman_wl_caucasian_54_glasses",
        "age": 54,
        "desc": "an approachable 54-year-old Caucasian woman with a silver-streaked chestnut layered bob, subtle thin wire-frame reading glasses, gentle smile creases, and authentic matte everyday skin",
        "short": "the exact same 54-year-old Caucasian woman with silver-streaked chestnut bob and thin wire-frame glasses",
    },
    {
        "tag": "woman_wl_latina_51",
        "age": 51,
        "desc": "an approachable 51-year-old Latina woman with wavy dark-brown shoulder-length hair showing soft grey wisps at the temples, warm olive skin, expressive eyes, and honest everyday wrinkles",
        "short": "the exact same 51-year-old Latina woman with wavy dark-brown hair and grey temple wisps",
    },
    {
        "tag": "woman_wl_east_asian_46",
        "age": 46,
        "desc": "an approachable 46-year-old East-Asian woman with a neat chin-length black bob tucked behind one ear, warm friendly eyes with natural crow's-feet, and unretouched natural skin",
        "short": "the exact same 46-year-old East-Asian woman with chin-length black bob",
    },
    {
        "tag": "woman_wl_silver_59",
        "age": 59,
        "desc": "a warm 59-year-old Caucasian woman with soft shoulder-length silver-grey wavy hair, light blue eyes, authentic mature smile lines, and completely natural makeup-free skin",
        "short": "the exact same 59-year-old Caucasian woman with soft silver-grey wavy hair",
    },
    {
        "tag": "woman_wl_black_curls_44",
        "age": 44,
        "desc": "a warm 44-year-old Black woman with short tapered natural curls, warm caramel-brown skin, radiant candid smile, and real unretouched skin pores",
        "short": "the exact same 44-year-old Black woman with short tapered natural curls",
    },
    {
        "tag": "woman_wl_euro_bun_56",
        "age": 56,
        "desc": "an everyday 56-year-old Northern European woman with soft ash-blonde hair gathered in a relaxed low messy bun with flyaways, subtle forehead expression lines, and natural matte complexion",
        "short": "the exact same 56-year-old Northern European woman with ash-blonde low messy bun",
    },
    {
        "tag": "woman_wl_mediterranean_52",
        "age": 52,
        "desc": "a friendly 52-year-old Mediterranean woman with thick dark wavy hair half-pinned back, expressive brown eyes, warm olive skin tone, and natural everyday smile lines",
        "short": "the exact same 52-year-old Mediterranean woman with half-pinned thick dark wavy hair",
    },
    {
        "tag": "woman_wl_white_hair_61",
        "age": 61,
        "desc": "a trustworthy 61-year-old Caucasian woman with soft cropped white-blonde wavy hair, light everyday tortoiseshell glasses, and warm honest facial lines",
        "short": "the exact same 61-year-old Caucasian woman with cropped white-blonde hair and tortoiseshell glasses",
    },
    {
        "tag": "woman_wl_east_asian_49",
        "age": 49,
        "desc": "an approachable 49-year-old East-Asian woman with dark hair in a casual low ponytail with loose temple strands, natural smile creases, and candid everyday warmth",
        "short": "the exact same 49-year-old East-Asian woman with dark low ponytail",
    },
    {
        "tag": "woman_wl_black_braid_53",
        "age": 53,
        "desc": "a confident 53-year-old Black woman with a neat braided updo with subtle silver strands, rich deep brown skin, and authentic makeup-free complexion",
        "short": "the exact same 53-year-old Black woman with braided updo",
    },
    {
        "tag": "woman_wl_auburn_47",
        "age": 47,
        "desc": "a friendly 47-year-old Caucasian woman with wavy auburn-brown hair in a casual ponytail, light natural freckles, warm green eyes, and natural matte skin",
        "short": "the exact same 47-year-old auburn-haired Caucasian woman with light freckles",
    },
)

WOMEN_WL_OUTFIT_POOL: tuple[str, ...] = (
    "a casual washed chambray-blue matte cotton button-down shirt with sleeves rolled to mid-forearm and full-length dark charcoal trousers",
    "a soft muted sage-green matte cotton knit cardigan worn over a plain off-white cotton tee and full-length relaxed blue jeans",
    "a faded dusty-plum matte linen-cotton blouse with soft creases and full-length slate-grey cotton pants",
    "a warm oatmeal-beige matte cotton waffle henley top and full-length dark olive relaxed pants",
    "a washed olive-drab matte cotton overshirt over a plain cream cotton t-shirt and full-length charcoal trousers",
    "a soft muted terracotta-clay matte cotton crewneck sweater and full-length faded navy jeans",
    "a faded slate-blue matte cotton tunic shirt and full-length matte black everyday pants",
    "a soft heather-grey matte cotton long-sleeve tee with pushed-up cuffs and full-length taupe cotton trousers",
    "a muted burgundy-brown matte cotton button-up shirt and full-length dark denim jeans",
    "a washed eucalyptus-green matte linen shirt and full-length warm charcoal pants",
    "a faded navy matte cotton open cardigan over a cream tee and full-length beige cotton trousers",
    "a soft taupe-stone matte waffle-knit top and full-length dark charcoal leggings",
)

BEDROOM_POOL: tuple[str, ...] = (
    "a sunlit modern farmhouse bedroom with pale sage-green plaster walls, an upholstered oatmeal linen headboard, crisp off-white cotton duvet with taupe textured throw, horizontal white wooden blinds over a bright left window, walnut nightstand with small ceramic mug, and a bright open white doorway on the right leading to a warm sunlit hallway",
    "a bright lived-in suburban bedroom with warm cream walls, a dark walnut slatted wooden headboard, muted slate-blue linen duvet with ivory pillows, sheer white curtains over a tall sunlit left window, oak side table with reading book, and an open pale-oak hallway doorway on the right",
    "an airy everyday bedroom with soft warm-grey walls, a tufted charcoal fabric headboard, crisp ivory quilted bedspread with folded mustard-ochre knit blanket, frosted morning daylight through left blinds, wooden dresser edge, and an open sunlit bedroom doorway on the right",
    "a cozy sunlit coastal-neutral bedroom with off-white shiplap walls, a honey-oak wooden headboard, pale dusty-sage striped cotton duvet, woven oatmeal curtains over a left window clipping into soft phone bloom, light wood nightstand, and an open white hallway door on the right",
    "a natural everyday apartment bedroom with muted sand-beige walls, a dark espresso wooden headboard, soft dove-grey cotton comforter over crisp white sheets, sunlit window with white linen drapes on left, bedside table with water glass, and an open doorway on the right",
    "a bright classic townhouse bedroom with pale alabaster walls, a matte black iron bed frame, warm oatmeal waffle-knit blanket over cream pillows, tall sunlit sash window on left, vintage wooden nightstand, and a wide sunlit hallway doorway on the right",
    "a fresh contemporary bedroom with muted eucalyptus-mist walls, a light birch wood headboard, soft cream-and-grey plaid cotton duvet, white roller shade glowing with daylight on left, plain nightstand, and an open white doorway on the right",
    "a warm lived-in family bedroom with soft butter-cream walls, a weathered cedar wooden headboard, faded terracotta-rose cotton quilt over white sheets, sunlit sheer curtains on left, nightstand lamp turned off in daylight, and an open hallway doorway on the right",
    "a clean Scandinavian-style bedroom with matte white walls, a natural rattan-and-oak headboard, pale heather-grey linen duvet, bright daylight window with pale grey curtains on left, minimalist oak bedside table, and an open white doorway on the right",
    "a sunlit traditional home bedroom with pale warm-taupe walls, a cherry-wood paneled headboard, soft sky-blue cotton bedspread with cream pillows, white plantation shutters on left window, nightstand with small clock, and an open sunlit doorway on the right",
    "a relaxed everyday master bedroom with light putty-grey walls, a padded slate-grey linen headboard, crisp white ribbed cotton duvet with sage throw, bright morning window on left, dark wood nightstand, and a sunlit open doorway on the right",
    "a bright residential bedroom with soft off-white walls, a light maple wooden headboard, muted warm-beige linen comforter, linen blinds over a sunlit left window, ceramic vase on nightstand, and an open white hallway doorway on the right",
)

KITCHEN_POOL: tuple[str, ...] = (
    "a bright lived-in modern home kitchen with matte off-white shaker cabinets, white ceramic subway-tile backsplash, warm speckled granite countertop, stainless faucet, sunlit window behind left shoulder clipping softly into natural phone autoexposure bloom, and matte coffee mugs on the counter",
    "a warm everyday traditional kitchen with honey-oak wooden cabinets, pale cream mosaic tile backsplash, dark charcoal granite countertop, bright side window with white blinds, drip coffee maker, and plain wooden utensil crock in background",
    "a contemporary sunlit kitchen with muted eucalyptus-sage matte cabinets, honed light marble backsplash, pale grey quartz countertop, flush ceiling light clipping naturally into soft white bloom, stainless kettle, and glass jars on a shelf",
    "a cozy home kitchen with faded slate-blue lower cabinets, open pale-oak wall shelving holding everyday matte stoneware bowls and mugs, white plaster wall, butcher-block oak countertop, and natural daylight from a side window",
    "a classic bright kitchen with warm walnut wooden cabinets, soft beige travertine tile backsplash, creamy veined marble countertop, bright window daylight from right, stainless toaster, and bowl of fruit at 2m depth",
    "a clean sunlit apartment kitchen with matte dove-grey flat-panel cabinets, off-white brick tile backsplash, dark honed soapstone countertop, warm overhead ceiling light fixture clipping gently, and everyday glass canisters",
    "an inviting country-neutral kitchen with matte cream beaded-inset cabinets, soft warm-grey ceramic tile backsplash, light speckled quartz counter, sunlit garden window behind him, and white ceramic pitcher on the back counter",
    "a bright everyday residential kitchen with muted warm-taupe shaker cabinets, matte alabaster tile backsplash, dark slate-grey stone countertop, sunlit kitchen window on left, and plain stainless French press in background",
    "a lived-in suburban kitchen with pale natural maple cabinets, ivory herringbone tile backsplash, medium-grey speckled granite countertop, ceiling light clipping subtly into soft white bloom, and spice rack near the back wall",
    "a clean everyday European-American kitchen with washed charcoal-grey lower cabinets and matte white upper cabinets, light terrazzo backsplash, warm oak counter, bright daylight from a side window, and matte stoneware mugs",
    "a bright open-plan home kitchen with soft putty-beige cabinets, pale sand ceramic tile backsplash, honed white marble counter, sunlit patio door glow softly visible at 3m depth, and everyday wooden cutting trays",
    "a practical modern home kitchen with muted olive-grey matte cabinets, crisp off-white square tile backsplash, light granite countertop, warm natural side window daylight, and a stainless espresso kettle in background",
)

BATHROOM_POOL: tuple[str, ...] = (
    "a bright everyday home bathroom with soft pale-sage walls above crisp white wainscoting, matte off-white hexagonal floor tiles, white built-in shelving on the left holding neatly folded cream towels and a plain ceramic jar, and soft natural morning daylight from a frosted right window",
    "a sunlit residential bathroom with warm cream plaster walls, light grey ceramic subway-tile lower walls, matte pale-stone square floor tiles, natural oak open wall shelves on the left with folded white towels, and crisp daylight from a side window",
    "a clean modern home bathroom with soft dove-grey painted walls, crisp white beadboard paneling, matte light-terrazzo floor tiles, recessed white cabinet nook on the left with rolled taupe towels, and neutral overhead bathroom ceiling light bloom",
    "an airy suburban bathroom with pale warm-beige walls, white shaker vanity cabinet edge visible on left with folded sage bath towels on open lower shelf, matte pale-grey stone floor tiles, and bright natural window daylight from the right",
    "a bright lived-in bathroom with soft off-white walls, muted slate-blue painted wainscoting, matte cream porcelain floor tiles, white ladder shelf on the left holding folded linen towels and glass jar, and neutral window daylight",
    "a fresh contemporary home bathroom with pale alabaster walls, light veined marble lower tile, matte light-wood-look tile floor, built-in white linen alcove on the left with white towels, and soft natural daylight",
    "a cozy bright residential bathroom with muted oatmeal walls, white paneled wainscoting, matte grey hexagon floor tiles, pale oak wall shelving on left with folded white washcloths, and sunlit frosted window on right",
    "a sunlit home bathroom with soft pale-blue-grey walls, crisp white tile trim, matte off-white ceramic floor tiles, open white shelving on left holding neatly stacked cream towels, and natural morning daylight",
    "a practical everyday bathroom with warm putty-white walls, light sand ceramic floor tiles, recessed wooden towel niche on left with rolled grey towels, and clean neutral ceiling fixture bloom",
    "a bright American-European home bathroom with matte pale-taupe walls above white wainscoting, matte cream octagonal floor tiles, white wall cubby on left with white towels and ceramic cup, and bright daylight window",
    "a clean sunlit home bathroom with soft ivory walls, light grey stone floor tiles, white open vanity shelving on left holding folded oatmeal towels, and soft side window daylight",
    "a natural lived-in home bathroom with pale linen-white walls, white wainscoting, matte light-slate floor tiles, built-in wooden towel shelf on left with clean white towels, and soft overhead light bloom",
)

ENTRYWAY_POOL: tuple[dict[str, str], ...] = (
    {
        "setting": "a bright sunlit American home entryway with a crisp white paneled front door, frosted sidelights clipping softly into phone autoexposure bloom, light oak hardwood flooring, a dark walnut entryway bench, and coat hooks with a canvas tote bag",
        "shoe": "a casual beige knit slip-on walking sneaker",
    },
    {
        "setting": "a cozy lived-in suburban foyer with a muted sage-green interior front door, bright side window daylight across warm honey-oak wood planks, a woven jute runner rug, and a cream shoe cubby bench",
        "shoe": "a soft dove-grey mesh everyday walking shoe",
    },
    {
        "setting": "a clean bright townhouse hallway with pale warm-grey walls, matte slate-grey ceramic entryway tiles, a natural pine coat rack with everyday jackets, and bright natural light from a glass-top front door",
        "shoe": "a muted navy-blue canvas slip-on walking shoe",
    },
    {
        "setting": "a sunlit home mudroom entryway with soft off-white beadboard walls, warm medium-brown hardwood floor, a painted charcoal wooden storage bench, and daylight streaming from a side window",
        "shoe": "a warm oatmeal-taupe suede everyday walking sneaker",
    },
    {
        "setting": "a bright residential front hallway with cream plaster walls, pale maple hardwood flooring, a dark wood umbrella stand, framed everyday botanical print on wall, and soft white door light bloom",
        "shoe": "a soft olive-grey knit slip-on walking shoe",
    },
    {
        "setting": "an airy family home entryway with muted sand-beige walls, light travertine stone floor tiles, a honey-oak entryway bench with woven storage baskets, and sunlit frosted glass door sidelights",
        "shoe": "a faded charcoal-grey mesh slip-on walking shoe",
    },
    {
        "setting": "a natural lived-in entryway with pale alabaster walls, weathered walnut wood flooring, a simple white entryway console table with keys bowl, and bright natural morning window glow",
        "shoe": "a pale stone-cream leather casual walking sneaker",
    },
    {
        "setting": "a bright cozy front foyer with soft warm-taupe walls, classic oak parquet flooring, a matte black coat hook rail holding a light denim jacket, and soft daylight clipping through the door window",
        "shoe": "a dusty-blue canvas casual walking shoe",
    },
    {
        "setting": "a sunlit cottage-style entryway with crisp white paneled walls, light pine floorboards, a sage-green wooden bench with canvas grocery tote, and bright natural daylight from the front doorway",
        "shoe": "a light heather-grey knit everyday walking shoe",
    },
    {
        "setting": "a bright modern apartment entry hallway with matte dove-grey walls, light oak laminate flooring, a narrow birch shoe rack, and soft overhead entry ceiling lamp clipping gently",
        "shoe": "a warm taupe knit slip-on sneaker",
    },
    {
        "setting": "a lived-in suburban front foyer with pale cream walls, rich chestnut hardwood flooring, a rustic wooden bench with folded scarf, and bright sunlit frosted front door",
        "shoe": "a muted sage-grey mesh walking sneaker",
    },
    {
        "setting": "a bright everyday home entrance with soft putty-white walls, matte light-grey porcelain floor tiles, a natural wood coat stand with canvas bag, and sunlit window glow",
        "shoe": "a soft beige suede slip-on walking shoe",
    },
)

POV_HANDS_BED_POOL: tuple[dict[str, str], ...] = (
    {
        "tag": "pov_bed_black_sage",
        "skin": "rich deep brown Black adult hands and bare feet (50-year-old natural skin texture, knuckles, veins — matching skin tone consistently on both hands and feet)",
        "pants": "full-length matte charcoal-grey fleece joggers and oatmeal-beige knit sweater cuffs pushed gently to mid-forearm (legs 100% covered in pants down to the ankles)",
        "bedding": "a pale sage-green woven cotton duvet with a folded cream waffle bath towel lying flat beneath the bare feet",
        "room": "a cozy American bedroom at dusk with a dark walnut wooden bed footboard at the top edge and a warm amber ceramic bedside lamp glowing softly on the upper-left nightstand",
        "voice": "Warm everyday 50-year-old Black American woman (~182 Hz natural mid-register conversational voice)",
    },
    {
        "tag": "pov_bed_caucasian_oatmeal",
        "skin": "fair-warm Caucasian 53-year-old adult hands and bare feet (authentic everyday skin texture, light freckles, subtle veins — matching skin tone consistently on both hands and feet)",
        "pants": "full-length faded navy-blue cotton lounge joggers and soft dusty-rose long-sleeve cotton cuffs pushed slightly up the forearms (legs 100% covered in pants down to the ankles)",
        "bedding": "a light oatmeal-beige striped linen bedspread with a folded light-grey terry bath towel lying flat beneath the bare feet",
        "room": "a lived-in suburban bedroom in soft evening light with a painted off-white slatted wooden bed footboard at the top edge and a brushed-brass bedside lamp casting warm neutral light from the upper-right",
        "voice": "Friendly everyday 53-year-old Caucasian American woman (~188 Hz warm conversational voice)",
    },
    {
        "tag": "pov_bed_latina_white",
        "skin": "warm olive-tan Latina 48-year-old adult hands and bare feet (authentic natural skin texture and knuckles — matching skin tone consistently on both hands and feet)",
        "pants": "full-length muted olive-green cotton lounge pants and soft heather-grey cotton long-sleeve cuffs pushed up mid-forearm (legs 100% covered in pants down to the ankles)",
        "bedding": "a crisp warm-white quilted cotton comforter with a folded sand-taupe bath towel lying flat beneath the bare feet",
        "room": "a cozy residential bedroom with a honey-oak wooden bed frame at the top edge, soft bedside lamp glow from upper-left beside a small potted succulent",
        "voice": "Clear warm 48-year-old American woman (~185 Hz everyday conversational voice)",
    },
    {
        "tag": "pov_bed_east_asian_slate",
        "skin": "light-warm East-Asian 51-year-old adult hands and bare feet (authentic matte skin texture and natural nails — matching skin tone consistently on both hands and feet)",
        "pants": "full-length soft taupe-brown ribbed cotton lounge trousers and muted slate-blue sweater cuffs (legs 100% covered in pants down to the ankles)",
        "bedding": "a muted slate-blue textured cotton duvet with a folded ivory bath towel lying flat beneath the bare feet",
        "room": "a calm modern bedroom at twilight with a pale birch wooden bed frame at top edge and neutral soft lamp glow from the upper-right nightstand",
        "voice": "Calm steady 51-year-old American woman (~190 Hz natural conversational voice)",
    },
    {
        "tag": "pov_bed_black_grey",
        "skin": "warm caramel-brown Black 46-year-old adult hands and bare feet (natural everyday skin texture — matching skin tone consistently on both hands and feet)",
        "pants": "full-length washed burgundy-plum cotton joggers and cream waffle-knit long-sleeve cuffs (legs 100% covered in pants down to the ankles)",
        "bedding": "a warm heather-grey cotton duvet with a folded soft-white terry bath towel beneath the bare feet",
        "room": "a lived-in home bedroom with a dark espresso wooden bed footboard and warm yellow shaded table lamp on the upper-right nightstand",
        "voice": "Warm expressive 46-year-old American woman (~184 Hz conversational voice)",
    },
    {
        "tag": "pov_bed_caucasian_cream",
        "skin": "natural Caucasian 58-year-old adult hands and bare feet (honest mature skin texture and knuckles — matching skin tone consistently on both hands and feet)",
        "pants": "full-length muted forest-green cotton pajama pants and warm beige knit cardigan cuffs (legs 100% covered in pants down to the ankles)",
        "bedding": "a soft cream quilted bedspread with a folded dusty-blue bath towel beneath the bare feet",
        "room": "a traditional American home bedroom with a cherry-wood bed frame at the top edge and soft warm bedside lamp glow on the upper-left",
        "voice": "Trustworthy 58-year-old American woman (~180 Hz natural conversational voice)",
    },
    {
        "tag": "pov_bed_med_taupe",
        "skin": "warm Mediterranean-olive 52-year-old adult hands and bare feet (authentic everyday skin — matching skin tone consistently on both hands and feet)",
        "pants": "full-length faded slate-grey cotton joggers and soft off-white cotton sweatshirt cuffs (legs 100% covered in pants down to the ankles)",
        "bedding": "a soft warm-taupe linen duvet with a folded pale-cream bath towel beneath the bare feet",
        "room": "a quiet residential bedroom with a weathered oak bed frame and soft bedside reading lamp on the upper-right",
        "voice": "Warm grounded 52-year-old American woman (~183 Hz conversational voice)",
    },
    {
        "tag": "pov_bed_black_oatmeal",
        "skin": "deep espresso-brown Black 55-year-old adult hands and bare feet (natural unretouched skin — matching skin tone consistently on both hands and feet)",
        "pants": "full-length washed denim-blue cotton lounge pants and muted sage-green knit sleeve cuffs (legs 100% covered in pants down to the ankles)",
        "bedding": "a cozy oatmeal-cream waffle-weave bedspread with a folded soft-grey bath towel beneath the bare feet",
        "room": "a lived-in bedroom with a matte black iron footboard and warm shaded nightstand lamp on the upper-left",
        "voice": "Steady warm 55-year-old American woman (~179 Hz everyday conversational voice)",
    },
    {
        "tag": "pov_bed_caucasian_blue",
        "skin": "natural fair Caucasian 49-year-old adult hands and bare feet (authentic skin texture — matching skin tone consistently on both hands and feet)",
        "pants": "full-length matte dark-grey yoga pants and faded sage cotton long-sleeve cuffs (legs 100% covered in pants down to the ankles)",
        "bedding": "a pale dusty-blue linen duvet with a folded warm-white terry towel beneath the bare feet",
        "room": "an airy bedroom with a pale maple wooden footboard and soft bedside sconce light on upper-right",
        "voice": "Clear friendly 49-year-old American woman (~187 Hz conversational voice)",
    },
    {
        "tag": "pov_bed_latina_terracotta",
        "skin": "warm bronze-tan Latina 50-year-old adult hands and bare feet (authentic natural skin — matching skin tone consistently on both hands and feet)",
        "pants": "full-length matte black cotton joggers and pale cream knit sleeve cuffs (legs 100% covered in pants down to the ankles)",
        "bedding": "a muted terracotta-rose washed cotton duvet with a folded ivory bath towel beneath the bare feet",
        "room": "a cozy bedroom with a walnut slatted bed frame and soft warm bedside lamp glow on upper-left",
        "voice": "Warm lively 50-year-old American woman (~186 Hz conversational voice)",
    },
    {
        "tag": "pov_bed_east_asian_cream",
        "skin": "light-warm East-Asian 47-year-old adult hands and bare feet (authentic natural skin — matching skin tone consistently on both hands and feet)",
        "pants": "full-length muted charcoal-blue cotton pajama trousers and soft oat-grey sleeve cuffs (legs 100% covered in pants down to the ankles)",
        "bedding": "a soft ivory cotton-linen bedspread with a folded pale-sage bath towel beneath the bare feet",
        "room": "a tidy home bedroom with a light oak bed frame and soft ceramic lamp glow on upper-right",
        "voice": "Clear natural 47-year-old American woman (~191 Hz conversational voice)",
    },
    {
        "tag": "pov_bed_caucasian_olive",
        "skin": "natural Caucasian 56-year-old adult hands and bare feet (authentic mature everyday skin — matching skin tone consistently on both hands and feet)",
        "pants": "full-length soft heather-taupe cotton joggers and washed navy cotton sweater cuffs (legs 100% covered in pants down to the ankles)",
        "bedding": "a muted olive-grey cotton duvet with a folded cream terry towel beneath the bare feet",
        "room": "a comfortable home bedroom with an upholstered grey fabric bed end and warm lamp glow on upper-left",
        "voice": "Warm conversational 56-year-old American woman (~181 Hz everyday voice)",
    },
)

POV_KITCHEN_COUNTER_POOL: tuple[dict[str, str], ...] = (
    {"skin": "natural 50-year-old Northern European Caucasian female hands", "counter": "a dark charcoal speckled granite kitchen countertop with natural morning side window reflection"},
    {"skin": "natural 48-year-old warm olive-skinned female hands", "counter": "a warm honey-oak butcher-block wooden kitchen counter with neutral daylight sheen"},
    {"skin": "natural 53-year-old Black female hands with deep brown skin", "counter": "a pale grey veined quartz kitchen countertop with crisp morning daylight"},
    {"skin": "natural 55-year-old fair Caucasian female hands with subtle mature creases", "counter": "a honed matte charcoal soapstone kitchen countertop with soft window glow"},
    {"skin": "natural 47-year-old East-Asian female hands", "counter": "a creamy matte travertine stone kitchen countertop with bright natural daylight"},
    {"skin": "natural 52-year-old Mediterranean female hands", "counter": "a medium-grey matte concrete kitchen counter with clean neutral lighting"},
    {"skin": "natural 58-year-old Caucasian female hands", "counter": "a rich dark walnut wooden kitchen tabletop with soft natural window light"},
    {"skin": "natural 46-year-old warm caramel-brown Black female hands", "counter": "a light honed white Carrara marble countertop with natural soft shadows"},
    {"skin": "natural 51-year-old Latina female hands", "counter": "a dark slate-grey matte kitchen stone counter with subtle directional window light"},
    {"skin": "natural 54-year-old Caucasian female hands", "counter": "a warm beige speckled stone kitchen counter with clean daylight"},
    {"skin": "natural 49-year-old East-Asian female hands", "counter": "a soft putty-grey matte laminate kitchen counter with neutral window lighting"},
    {"skin": "natural 57-year-old Northern European female hands", "counter": "a warm brushed dark-oak wooden kitchen counter with crisp morning daylight"},
)

WARMUP_MICRODRAMA_CASTS: tuple[dict[str, str], ...] = (
    {
        "tag": "drama_01_mansion_foyer_heirloom",
        "setting": "a grand neoclassical luxury mansion foyer with sweeping cream-marble grand staircase in the background, wrought-iron gilded banisters, crystal chandelier, and polished cream marble floor",
        "s1_img": "Vertical 9:16 dramatic Brazilian soap-opera cinema medium full-body frame on the flat cream-marble floor of a grand neoclassical luxury mansion foyer with a sweeping staircase behind them. Seated upright in a dark mahogany-and-leather parlor armchair on the left is a distinguished 62-year-old silver-haired bearded Brazilian patriarch in a tailored matte black suit looking alarmed; beside a small marble pedestal table at center-right stands a glamorous scheming 33-year-old brunette heiress in an emerald-green draped evening gown raising her hand furiously to sweep an antique crystal heirloom decanter off the table; entering urgently from the far left is a courageous 26-year-old young Brazilian maid with brunette hair in a low bun wearing a crisp charcoal-grey maid uniform with white collar and white apron. Warm golden chandelier lighting, locked-off steady cinema camera, ultra-realistic live-action television drama photography, strictly ZERO subtitles, ZERO captions, ZERO logos, ZERO UI.",
        "s2_img": "CONTINUITY EDIT FROM REFERENCE 1 (exact same grand cream-marble luxury mansion foyer, chandelier lighting, marble staircase background, and exact same characters). Medium dramatic action shot on the flat marble foyer floor: the courageous 26-year-old maid in the charcoal-grey uniform and white apron steps squarely in front of the marble pedestal catching the antique crystal decanter securely with both hands while shielding the seated silver-haired patriarch in the black suit on the left, while the furious brunette heiress in the emerald-green evening gown stands firmly planted on the marble floor on the right glaring and raising one accusing finger. Steady cinematic medium framing, all characters firmly grounded on the flat marble floor, strictly ZERO subtitles, ZERO captions, ZERO UI.",
        "s3_img": "CONTINUITY EDIT FROM REFERENCES 1 AND 2 (exact same grand cream-marble luxury mansion foyer and exact same characters). Steady dramatic medium shot on the flat marble foyer floor at the base of the sweeping staircase: a tall muscular bearded bodyguard in a tailored black suit steps firmly behind the stunned pale brunette heiress in the emerald-green evening gown on the right, while the distinguished silver-haired patriarch in the black suit stands tall beside the brave young maid in the charcoal uniform on the left holding the crystal decanter, locking a cold unforgiving glare directly at the heiress. High-tension soap-opera cliffhanger lighting, locked-off medium camera framing, strictly ZERO subtitles, ZERO captions, ZERO UI.",
        "s1_vid": "Cinematic 9:16 vertical Brazilian telenovela micro-drama (STRICTLY ZERO SUBTITLES, ZERO ON-SCREEN TEXT, ZERO LOGOS). Steady locked-off cinema camera on the flat marble mansion foyer floor as dramatic orchestral strings swell; the scheming heiress in the emerald-green gown sweeps her hand angrily toward the crystal decanter on the pedestal while the silver-haired patriarch grips his armchair in alarm and the brave maid lunges in from the left shouting urgently in Brazilian Portuguese: Não encosta nisso!",
        "s2_vid": "Cinematic 9:16 vertical Brazilian telenovela micro-drama (STRICTLY ZERO SUBTITLES, ZERO ON-SCREEN TEXT, ZERO LOGOS). Steady dramatic medium shot on the flat marble foyer floor as the brave maid in charcoal uniform and white apron holds the saved crystal decanter securely against her chest while shielding the patriarch and turning fiercely toward the furious emerald-gowned heiress, shouting clearly in Brazilian Portuguese: Ela tentou destruí-lo!",
        "s3_vid": "Cinematic 9:16 vertical Brazilian telenovela micro-drama (STRICTLY ZERO SUBTITLES, ZERO ON-SCREEN TEXT, ZERO LOGOS). Steady locked-off medium cliffhanger shot with zero camera jump: the muscular black-suited bodyguard firmly grips the panicked emerald-gowned heiress's shoulder on the right while the silver-haired patriarch places a calm protective hand on the brave maid's shoulder on the left and holds an icy, unforgiving glare straight at the heiress over rising tense cello strings. Pure suspense ambiance, zero text.",
        "s1_speech": "Não encosta nisso!",
        "s2_speech": "Ela tentou destruí-lo!",
        "s3_speech": "",
        "s1_end_img": "CONTINUITY EDIT FROM REFERENCE 1 (EXACT SAME locked-off camera position, focal length, framing scale, grand cream-marble mansion foyer, and exact same characters — END FRAME of Scene 1, 4 seconds later, NO zoom or framing shift). The scheming brunette heiress in the emerald-green gown has swung her hand forward knocking the antique crystal decanter tilting slightly on the marble pedestal as the silver-haired bearded patriarch grips the leather armrests looking shocked, and the brave brunette maid in charcoal uniform and white apron has stepped closer from the left reaching both hands forward to catch the decanter before it falls. Strictly ZERO subtitles, ZERO captions, ZERO UI.",
        "s2_end_img": "CONTINUITY EDIT FROM REFERENCE 1 (EXACT SAME locked-off camera position, focal length, framing scale, grand cream-marble mansion foyer, and exact same characters — END FRAME of Scene 2, 4 seconds later, NO zoom or framing shift). The brave young maid in charcoal uniform and white apron cradles the saved antique crystal decanter firmly against her chest while standing protectively beside the silver-haired patriarch and turning a fierce defiant gaze toward the heiress, while the enraged brunette heiress in the emerald-green gown stands firmly on the marble floor on the right pointing accusingly mid-shout. Strictly ZERO subtitles, ZERO captions, ZERO UI.",
        "s3_end_img": "CONTINUITY EDIT FROM REFERENCE 1 (EXACT SAME locked-off medium camera distance, focal length, framing scale, grand cream-marble mansion foyer, and exact same 4 characters in the same left-to-right positions — END FRAME of Scene 3 cliffhanger, 4 seconds later, STRICTLY NO zoom-in or close-up crop shift). On the right, the tall bearded black-suited bodyguard holds the stunned, pale brunette heiress's arm firmly in place; on the left, the distinguished silver-haired patriarch rests a reassuring hand on the brave maid's shoulder while staring icily with narrowed eyes straight at the heiress. Strictly ZERO subtitles, ZERO captions, ZERO UI.",
    },
    {
        "tag": "drama_02_penthouse_poison_glass",
        "setting": "a rain-lit ultra-luxury São Paulo rooftop penthouse gala terrace overlooking glittering city skyline lights, black granite columns, floor-to-ceiling glass balcony doors, and warm amber spotlights",
        "s1_img": "Vertical 9:16 dramatic Brazilian soap-opera cinema frame inside a glamorous glass-walled rooftop penthouse gala at night with blurred city lights outside. A powerful 38-year-old handsome silver-templed Brazilian CEO in a sharp charcoal tuxedo holds a crystal champagne flute near his lips, while a scheming 31-year-old blonde socialite in a crimson velvet evening gown stands beside him watching intensely with a sly calculating smirk. Rich night gala lighting, crisp realistic television drama cinematography, strictly ZERO subtitles, ZERO captions, ZERO logos, ZERO UI.",
        "s2_img": "CONTINUITY EDIT FROM REFERENCE 1 (exact same luxury rooftop penthouse gala, skyline backdrop, and exact same characters). A courageous 25-year-old young female assistant with dark wavy hair wearing a crisp ivory tailored blazer bursts forward from the left, slapping the crystal champagne glass cleanly out of the CEO's hand so champagne splashes dramatically in mid-air while the blonde socialite in the crimson velvet gown gasps in fury. Dynamic live-action drama frame, strictly ZERO subtitles, ZERO captions, ZERO UI.",
        "s3_img": "CONTINUITY EDIT FROM REFERENCES 1 AND 2 (exact same luxury penthouse gala and exact same characters). Intense dramatic close-up: a stern broad-shouldered security chief in a dark navy suit steps behind the panicked blonde socialite in the crimson velvet gown while the silver-templed CEO steps protectively beside the trembling young assistant in the ivory blazer, staring coldly into the socialite's eyes as shattered crystal glints on the floor. Cliffhanger drama cinematography, strictly ZERO subtitles, ZERO captions, ZERO UI.",
        "s1_vid": "Cinematic 9:16 vertical Brazilian telenovela micro-drama (STRICTLY ZERO SUBTITLES, ZERO ON-SCREEN TEXT, ZERO LOGOS). Rising tense suspense violin score at a luxury rooftop penthouse gala as the silver-templed CEO raises the champagne flute while the blonde socialite in crimson velvet watches smugly, and an urgent voice shouts in Brazilian Portuguese: Não bebe isso!",
        "s2_vid": "Cinematic 9:16 vertical Brazilian telenovela micro-drama (STRICTLY ZERO SUBTITLES, ZERO ON-SCREEN TEXT, ZERO LOGOS). Sudden dramatic action beat as the young assistant in the ivory blazer lunges in and knocks the glass out of the CEO's hand with liquid splashing across the dark floor, shouting fiercely in Brazilian Portuguese: Ela colocou veneno!",
        "s3_vid": "Cinematic 9:16 vertical Brazilian telenovela micro-drama (STRICTLY ZERO SUBTITLES, ZERO ON-SCREEN TEXT, ZERO LOGOS). Dramatic suspenseful close-up as the navy-suited security chief steps forward behind the terrified crimson-gowned socialite while the CEO locks an icy betrayed stare onto her, his hand shielding the brave assistant as tense orchestral strings hit a cliffhanger crescendo. Zero text.",
        "s1_speech": "Não bebe isso!",
        "s2_speech": "Ela colocou veneno!",
        "s3_speech": "",
        "s1_end_img": "CONTINUITY EDIT FROM REFERENCE 1 (exact same luxury rooftop penthouse gala, city skyline lights, and exact same characters — END FRAME of Scene 1, 5 seconds later). The silver-templed CEO pauses with the crystal champagne flute half an inch from his lips looking startled toward the left as an urgent shout rings out, while the blonde socialite in the crimson velvet gown widens her eyes in sudden alarm. Strictly ZERO subtitles, ZERO captions, ZERO UI.",
        "s2_end_img": "CONTINUITY EDIT FROM REFERENCE 1 (exact same luxury rooftop penthouse gala and exact same characters — END FRAME of Scene 2, 5 seconds later). The brave dark-haired assistant in the ivory blazer stands firmly between the shocked CEO and the crimson-gowned socialite pointing accusingly as spilled champagne glistens on the dark marble floor and the socialite recoils in fury. Strictly ZERO subtitles, ZERO captions, ZERO UI.",
        "s3_end_img": "CONTINUITY EDIT FROM REFERENCE 1 (exact same luxury rooftop penthouse gala and exact same characters — END FRAME of Scene 3 cliffhanger, 5 seconds later). Dramatic close-up: the dark-navy-suited security chief firmly grips the panicked crimson-gowned socialite's shoulders while the silver-templed CEO stands protectively beside the composed ivory-blazered assistant locking a devastating icy glare onto the socialite. Strictly ZERO subtitles, ZERO captions, ZERO UI.",
    },
    {
        "tag": "drama_03_yacht_twilight_deck",
        "setting": "the polished teak upper deck of a gleaming white luxury mega-yacht anchored off a twilight coastline, chrome railings, warm deck floodlights, and deep indigo ocean sky",
        "s1_img": "Vertical 9:16 dramatic telenovela cinema frame on the gleaming teak deck of a luxury mega-yacht at twilight with glowing deck lights and ocean horizon. A jealous 30-year-old raven-haired rival woman in a sapphire-blue cocktail dress grabs the arm of a startled 26-year-old young hostess in a modest cream wrap dress near the chrome yacht railing, while a wealthy 37-year-old handsome bearded shipping magnate in a crisp white linen shirt and navy blazer steps out of the cabin doorway behind them in shock. Live-action cinema quality, strictly ZERO subtitles, ZERO captions, ZERO UI.",
        "s2_img": "CONTINUITY EDIT FROM REFERENCE 1 (exact same twilight mega-yacht teak deck and exact same characters). The young hostess in the cream dress grips the chrome railing tightly to stop herself from stumbling while turning back with fierce defiant tears toward the enraged raven-haired rival in the sapphire-blue dress who points furiously toward the ocean. Dramatic golden-blue twilight contrast, strictly ZERO subtitles, ZERO captions, ZERO UI.",
        "s3_img": "CONTINUITY EDIT FROM REFERENCES 1 AND 2 (exact same mega-yacht deck and exact same characters). Tense close-up cliffhanger: the handsome bearded shipping magnate in the navy blazer catches the rival woman's wrist firmly while a tall yacht captain in dark uniform stands ready behind them; the magnate stares straight at the stunned sapphire-dressed woman with cold fury while steadying the hostess. Strictly ZERO subtitles, ZERO captions, ZERO UI.",
        "s1_vid": "Cinematic 9:16 vertical telenovela micro-drama on a twilight luxury mega-yacht (STRICTLY ZERO SUBTITLES, ZERO TEXT). Ocean wind and suspenseful cello strings build as the jealous woman in sapphire blue shoves the young hostess near the chrome railing and the shipping magnate bursts out shouting in Brazilian Portuguese: Solta ela agora!",
        "s2_vid": "Cinematic 9:16 vertical telenovela micro-drama on the mega-yacht deck (STRICTLY ZERO SUBTITLES, ZERO TEXT). Dramatic handheld tension as the young hostess steadies herself against the chrome railing and faces the furious rival while the magnate strides forward shouting in Brazilian Portuguese: Eu vi tudo!",
        "s3_vid": "Cinematic 9:16 vertical telenovela micro-drama (STRICTLY ZERO SUBTITLES, ZERO TEXT). Intense close-up as the navy-blazered magnate grips the shocked rival's wrist firmly and glares into her eyes under warm yacht lights while deep dramatic strings swell to a cliffhanger cut. Zero text.",
        "s1_speech": "Solta ela agora!",
        "s2_speech": "Eu vi tudo!",
        "s3_speech": "",
    },
    {
        "tag": "drama_04_vip_clinic_will",
        "setting": "an opulent VIP private hospital suite with dark walnut wall paneling, recessed warm lighting, white luxury bedding, leather armchair, and mahogany double doors",
        "s1_img": "Vertical 9:16 dramatic telenovela cinema frame inside an opulent dark-wood VIP private clinic suite. A cold 35-year-old auburn-haired stepmother in a tailored burgundy silk blazer leans stealthily over the bedside table snatching a thick cream legal will envelope, while a wealthy 42-year-old distinguished bearded patriarch resting in the luxury bed suddenly opens his eyes wide in silent fury behind her. Moody cinematic lighting, strictly ZERO subtitles, ZERO captions, ZERO UI.",
        "s2_img": "CONTINUITY EDIT FROM REFERENCE 1 (exact same VIP wood-paneled clinic suite and exact same characters). A loyal 26-year-old young private nurse in crisp pale-blue medical scrubs steps swiftly between the bed and the bedside table, gripping the legal envelope firmly to stop the furious burgundy-blazered stepmother from taking it as legal pages flutter. Intense dramatic framing, strictly ZERO subtitles, ZERO captions, ZERO UI.",
        "s3_img": "CONTINUITY EDIT FROM REFERENCES 1 AND 2 (exact same VIP clinic suite and exact same characters). Cliffhanger close-up: an imposing suit-clad family attorney pushes open the mahogany double doors behind them while the bearded patriarch sits upright locking a devastating cold stare onto the pale, caught stepmother, his hand gripping the brave nurse's forearm in gratitude. Strictly ZERO subtitles, ZERO captions, ZERO UI.",
        "s1_vid": "Cinematic 9:16 vertical Brazilian telenovela micro-drama in a VIP private clinic suite (STRICTLY ZERO SUBTITLES, ZERO TEXT). Suspenseful heartbeat strings play as the auburn-haired stepmother reaches for the legal will envelope while the patriarch's eyes snap open and a fierce voice shouts in Brazilian Portuguese: Larga esses papéis!",
        "s2_vid": "Cinematic 9:16 vertical telenovela micro-drama (STRICTLY ZERO SUBTITLES, ZERO TEXT). Fast tense confrontation as the loyal nurse in pale-blue scrubs intercepts the folder from the furious stepmother and shouts urgently in Brazilian Portuguese: Ele está acordado!",
        "s3_vid": "Cinematic 9:16 vertical telenovela micro-drama (STRICTLY ZERO SUBTITLES, ZERO TEXT). Dramatic slow close-up on the patriarch sitting upright with a piercing unforgiving glare at the stunned stepmother as the lawyer steps into the doorway over swelling orchestral strings. Zero text.",
        "s1_speech": "Larga esses papéis!",
        "s2_speech": "Ele está acordado!",
        "s3_speech": "",
    },
    {
        "tag": "drama_05_ballroom_ring_slap",
        "setting": "a candlelit European-style palace ballroom engagement banquet with towering crystal chandeliers, gilded columns, white floral centerpieces, and tuxedoed guests blurred in background",
        "s1_img": "Vertical 9:16 dramatic telenovela cinema frame inside a candlelit luxury palace ballroom banquet. A haughty 29-year-old brunette fiancée in a champagne-gold evening gown raises her hand furiously over a humble 24-year-old young server woman in a crisp black-and-white banquet vest holding a velvet heirloom ring box on a silver tray, while a handsome 35-year-old aristocrat in a midnight-blue velvet tuxedo watches from behind in horror. Lush golden cinema lighting, strictly ZERO subtitles, ZERO UI.",
        "s2_img": "CONTINUITY EDIT FROM REFERENCE 1 (exact same candlelit palace ballroom and exact same characters). Mid-action dramatic frame: the aristocrat in the midnight-blue tuxedo steps sharply forward catching the champagne-gowned fiancée's raised wrist inches from the young server's face as banquet guests gasp behind them. Crisp live-action cinema frame, strictly ZERO subtitles, ZERO UI.",
        "s3_img": "CONTINUITY EDIT FROM REFERENCES 1 AND 2 (exact same palace ballroom and exact same characters). Dramatic cliffhanger close-up: the midnight-blue tuxedoed aristocrat releases the shocked fiancée's arm, takes the velvet ring box gently from the tearful server's hand, and stares dead into his stunned fiancée's eyes under sparkling chandelier bokeh. Strictly ZERO subtitles, ZERO UI.",
        "s1_vid": "Cinematic 9:16 vertical telenovela micro-drama in a grand palace ballroom (STRICTLY ZERO SUBTITLES, ZERO TEXT). Suspenseful dramatic orchestra builds as the furious fiancée in champagne gold confronts the young banquet server and the aristocrat strides forward shouting in Brazilian Portuguese: Tira a mão dela!",
        "s2_vid": "Cinematic 9:16 vertical telenovela micro-drama (STRICTLY ZERO SUBTITLES, ZERO TEXT). Tense high-impact drama as the aristocrat catches the fiancée's wrist mid-air in front of the stunned ballroom guests and declares coldly in Brazilian Portuguese: O noivado acabou!",
        "s3_vid": "Cinematic 9:16 vertical telenovela micro-drama (STRICTLY ZERO SUBTITLES, ZERO TEXT). Intense close-up of the aristocrat locking an unforgiving stare onto the tearful shocked fiancée while protecting the brave young server under glittering chandelier light and rising strings. Zero text.",
        "s1_speech": "Tira a mão dela!",
        "s2_speech": "O noivado acabou!",
        "s3_speech": "",
    },
    {
        "tag": "drama_06_colonial_veranda_storm",
        "setting": "the grand stone veranda of a historic Brazilian coffee-estate mansion during a dramatic blue-hour rainstorm, tall arched wooden doors, warm wrought-iron lanterns, and wet stone steps",
        "s1_img": "Vertical 9:16 dramatic telenovela cinema frame on a rain-slicked colonial estate stone veranda illuminated by warm wrought-iron lanterns. A cruel 34-year-old auburn-haired sister-in-law in a black lace evening dress points fiercely toward the iron gate ordering two dark-suited estate guards to block a frightened 25-year-old young governess in a modest pale-cream blouse clutching a leather briefcase on the wet stone steps. Moody blue-hour storm cinema lighting, strictly ZERO subtitles, ZERO UI.",
        "s2_img": "CONTINUITY EDIT FROM REFERENCE 1 (exact same colonial estate stone veranda in twilight rain and exact same characters). A rugged 37-year-old handsome bearded estate heir in a dark charcoal overcoat over a black shirt bursts through the tall wooden doors, stepping firmly between the two guards and the governess with righteous fury. Dynamic dramatic cinematography, strictly ZERO subtitles, ZERO UI.",
        "s3_img": "CONTINUITY EDIT FROM REFERENCES 1 AND 2 (exact same rain-lit colonial veranda and exact same characters). Cliffhanger close-up: rainwater glistens on the estate heir's dark coat as he places a protective hand on the governess's shoulder and turns a piercing cold glare onto his terrified auburn-haired sister-in-law under warm lantern light. Strictly ZERO subtitles, ZERO UI.",
        "s1_vid": "Cinematic 9:16 vertical telenovela micro-drama on a rainy colonial estate veranda (STRICTLY ZERO SUBTITLES, ZERO TEXT). Distant thunder and suspenseful strings swell as the sister-in-law orders guards toward the young governess and the estate heir rushes out shouting in Brazilian Portuguese: Ninguém encosta nela!",
        "s2_vid": "Cinematic 9:16 vertical telenovela micro-drama (STRICTLY ZERO SUBTITLES, ZERO TEXT). Intense confrontation in the rain as the estate heir steps squarely in front of the guards protecting the governess and commands in Brazilian Portuguese: Abre o portão agora!",
        "s3_vid": "Cinematic 9:16 vertical telenovela micro-drama (STRICTLY ZERO SUBTITLES, ZERO TEXT). Dramatic close-up of the bearded estate heir staring coldly at his stunned sister-in-law as lantern light reflects off the wet stone veranda over tense violin strings. Zero text.",
        "s1_speech": "Ninguém encosta nela!",
        "s2_speech": "Abre o portão agora!",
        "s3_speech": "",
    },
    {
        "tag": "drama_07_boardroom_dossier",
        "setting": "a towering glass-and-marble skyscraper executive boardroom overlooking bright daylight clouds, long polished obsidian conference table, and shocked directors in dark suits",
        "s1_img": "Vertical 9:16 dramatic corporate telenovela cinema frame inside a sleek marble-and-glass skyscraper boardroom. An arrogant 33-year-old platinum-blonde rival executive in an emerald tailored power suit stands smugly at the head of the obsidian table tearing a white contract page in half, while stunned board members sit frozen. Crisp high-end cinema photography, strictly ZERO subtitles, ZERO UI.",
        "s2_img": "CONTINUITY EDIT FROM REFERENCE 1 (exact same glass-walled skyscraper boardroom and exact same characters). The glass double doors swing wide as a sharp 39-year-old dark-haired corporate tycoon in a slate-grey three-piece suit strides in beside a composed 26-year-old young female analyst in a cream silk blouse who slams a thick crimson evidence dossier onto the polished table. Dramatic dynamic framing, strictly ZERO subtitles, ZERO UI.",
        "s3_img": "CONTINUITY EDIT FROM REFERENCES 1 AND 2 (exact same skyscraper boardroom and exact same characters). Dramatic cliffhanger close-up: the platinum-blonde executive turns pale staring down at the open crimson dossier while the dark-haired tycoon leans calmly over the table locking a razor-sharp triumphant glare onto her face. Strictly ZERO subtitles, ZERO UI.",
        "s1_vid": "Cinematic 9:16 vertical telenovela micro-drama in a luxury skyscraper boardroom (STRICTLY ZERO SUBTITLES, ZERO TEXT). Tense thriller strings pulse as the arrogant blonde executive tears the contract and the boardroom doors burst open with a commanding voice shouting in Brazilian Portuguese: Para essa votação!",
        "s2_vid": "Cinematic 9:16 vertical telenovela micro-drama (STRICTLY ZERO SUBTITLES, ZERO TEXT). Sharp dramatic action as the young analyst slams the crimson dossier onto the obsidian table beside the tycoon and declares firmly in Brazilian Portuguese: Aqui está a prova!",
        "s3_vid": "Cinematic 9:16 vertical telenovela micro-drama (STRICTLY ZERO SUBTITLES, ZERO TEXT). Slow dramatic push onto the tycoon's icy triumphant eyes facing the terrified blonde executive as tense cello chords climax. Zero text.",
        "s1_speech": "Para essa votação!",
        "s2_speech": "Aqui está a prova!",
        "s3_speech": "",
    },
    {
        "tag": "drama_08_vineyard_villa_dinner",
        "setting": "a candlelit Tuscan-style stone vineyard villa terrace at night with ivy-draped arches, long linen banquet table, crystal wine decanters, and warm string lanterns",
        "s1_img": "Vertical 9:16 dramatic telenovela cinema frame on a candlelit stone vineyard villa terrace at night. A manipulative 32-year-old brunette ex-wife in a plum velvet evening gown stands furiously tossing a red wine glass toward a brave 25-year-old young female chef in a crisp white chef coat shielding an antique leather winery ledger, while a charismatic 36-year-old bearded winery owner in a charcoal blazer over black turtleneck leaps up from the table in anger. Warm dramatic cinema lighting, strictly ZERO subtitles, ZERO UI.",
        "s2_img": "CONTINUITY EDIT FROM REFERENCE 1 (exact same candlelit vineyard stone terrace and exact same characters). The bearded winery owner catches the ledger cleanly and steps directly in front of the young chef as red wine splashes onto the stone floor and a stern security director moves in beside the stunned plum-gowned ex-wife. Strictly ZERO subtitles, ZERO UI.",
        "s3_img": "CONTINUITY EDIT FROM REFERENCES 1 AND 2 (exact same vineyard villa terrace and exact same characters). Cliffhanger close-up: candlelight flickers across the winery owner's intense bearded face as he holds up the antique ledger and glares relentlessly at his speechless ex-wife while standing shoulder-to-shoulder with the courageous chef. Strictly ZERO subtitles, ZERO UI.",
        "s1_vid": "Cinematic 9:16 vertical telenovela micro-drama on a candlelit vineyard terrace (STRICTLY ZERO SUBTITLES, ZERO TEXT). Dramatic strings surge as the furious ex-wife confronts the young chef and the bearded winery owner rises shouting in Brazilian Portuguese: Chega de mentiras!",
        "s2_vid": "Cinematic 9:16 vertical telenovela micro-drama (STRICTLY ZERO SUBTITLES, ZERO TEXT). Intense confrontation on the stone terrace as the winery owner shields the chef holding the antique ledger and shouts firmly in Brazilian Portuguese: Todo mundo vai saber!",
        "s3_vid": "Cinematic 9:16 vertical telenovela micro-drama (STRICTLY ZERO SUBTITLES, ZERO TEXT). Slow dramatic close-up of the winery owner's unforgiving glare under warm flickering candlelight as suspense strings crest into silence. Zero text.",
        "s1_speech": "Chega de mentiras!",
        "s2_speech": "Todo mundo vai saber!",
        "s3_speech": "",
    },
    {
        "tag": "drama_09_couture_backstage",
        "setting": "a high-fashion Parisian-style couture backstage dressing hall with velvet curtains, illuminated vanity mirrors, silk gowns on gold racks, and dramatic spotlight beams",
        "s1_img": "Vertical 9:16 dramatic telenovela cinema frame inside a glamorous couture fashion-show backstage hall. An envious 29-year-old rival model in a silver sequined gown holds gleaming silver tailor scissors poised against the strap of an ivory couture wedding dress on a dress form, while a tearful 24-year-old young seamstress in a dark work apron lunges to stop her. Dramatic mirror spotlighting, strictly ZERO subtitles, ZERO UI.",
        "s2_img": "CONTINUITY EDIT FROM REFERENCE 1 (exact same couture backstage hall and exact same characters). A handsome 35-year-old fashion-house heir in a sleek black tailored jacket parts the dark velvet curtains, grabbing the rival model's wrist cleanly and taking the silver scissors while the seamstress clutches the undamaged gown. Strictly ZERO subtitles, ZERO UI.",
        "s3_img": "CONTINUITY EDIT FROM REFERENCES 1 AND 2 (exact same couture backstage hall and exact same characters). Cliffhanger close-up: vanity bulb bokeh glows behind the fashion heir as he holds up the silver scissors in cold disgust, staring straight at the panicked sequined rival while reassuring the young seamstress. Strictly ZERO subtitles, ZERO UI.",
        "s1_vid": "Cinematic 9:16 vertical telenovela micro-drama backstage at a couture fashion show (STRICTLY ZERO SUBTITLES, ZERO TEXT). Tense suspense music builds as the rival model raises tailor scissors toward the gown and the fashion heir steps through the curtains shouting in Brazilian Portuguese: Eu vi o que você fez!",
        "s2_vid": "Cinematic 9:16 vertical telenovela micro-drama (STRICTLY ZERO SUBTITLES, ZERO TEXT). Rapid dramatic intervention as the fashion heir snatches the scissors away cleanly while protecting the young seamstress and ordering firmly in Brazilian Portuguese: Sai daqui agora!",
        "s3_vid": "Cinematic 9:16 vertical telenovela micro-drama (STRICTLY ZERO SUBTITLES, ZERO TEXT). Dramatic close-up of the heir's furious glare holding the scissors under warm backstage mirror lights as orchestral strings swell. Zero text.",
        "s1_speech": "Eu vi o que você fez!",
        "s2_speech": "Sai daqui agora!",
        "s3_speech": "",
    },
    {
        "tag": "drama_10_chalet_vault_secret",
        "setting": "a lavish timber-and-stone mountain chalet foyer with roaring stone fireplace, soaring wood beams, snow falling outside tall mullioned windows, and warm firelight",
        "s1_img": "Vertical 9:16 dramatic telenovela cinema frame inside a grand mountain chalet foyer with warm stone fireplace glow. A startled 33-year-old blonde wife in an ivory wool evening coat hurriedly tries to hide a heavy velvet jewelry case behind a carved oak sideboard, while a wealthy 41-year-old bearded industrialist in a snow-dusted dark wool overcoat steps unexpectedly through the heavy front door staring in cold shock. Rich firelight cinema grading, strictly ZERO subtitles, ZERO UI.",
        "s2_img": "CONTINUITY EDIT FROM REFERENCE 1 (exact same mountain chalet foyer and exact same characters). An honest 26-year-old housekeeper in a neat navy uniform stands beside the stone hearth pointing decisively toward the hidden wall vault while a tall family bodyguard blocks the chalet exit behind the trembling blonde wife. Strictly ZERO subtitles, ZERO UI.",
        "s3_img": "CONTINUITY EDIT FROM REFERENCES 1 AND 2 (exact same mountain chalet foyer and exact same characters). Cliffhanger close-up: warm firelight dances across the bearded industrialist's hardened eyes as he holds the velvet jewelry case firmly in one hand and stares down at his terrified wife in devastating silence. Strictly ZERO subtitles, ZERO UI.",
        "s1_vid": "Cinematic 9:16 vertical telenovela micro-drama in a luxury mountain chalet (STRICTLY ZERO SUBTITLES, ZERO TEXT). Fireplace crackle and tense cello notes rise as the industrialist catches his wife hiding the velvet case and demands in Brazilian Portuguese: Abre essa caixa agora!",
        "s2_vid": "Cinematic 9:16 vertical telenovela micro-drama (STRICTLY ZERO SUBTITLES, ZERO TEXT). High-tension confrontation in front of the roaring hearth as the housekeeper reveals the hidden vault and the industrialist says fiercely in Brazilian Portuguese: Você me traiu!",
        "s3_vid": "Cinematic 9:16 vertical telenovela micro-drama (STRICTLY ZERO SUBTITLES, ZERO TEXT). Dramatic close-up on the bearded industrialist's betrayed eyes illuminated by warm firelight as suspense strings peak to a cliffhanger cut. Zero text.",
        "s1_speech": "Abre essa caixa agora!",
        "s2_speech": "Você me traiu!",
        "s3_speech": "",
    },
    {
        "tag": "drama_11_private_jet_tarmac",
        "setting": "a sleek floodlit private-jet hangar tarmac at night with gleaming white business jet boarding stairs, wet asphalt reflections, and dramatic cool-blue and warm-amber hangar lights",
        "s1_img": "Vertical 9:16 dramatic telenovela cinema frame on a floodlit private-jet tarmac at night. A determined 25-year-old young woman in a belted beige trench coat carrying a small suitcase pauses halfway up the private-jet airstairs with glistening tears, looking back as a handsome 37-year-old billionaire in a fitted black suit strides urgently across the wet tarmac toward her. High-budget cinema look, strictly ZERO subtitles, ZERO UI.",
        "s2_img": "CONTINUITY EDIT FROM REFERENCE 1 (exact same floodlit private-jet tarmac and exact same characters). A panicked 31-year-old brunette schemer in a scarlet evening dress tries to pull the billionaire's sleeve to hold him back near the tarmac stairs, but he shakes her hand off sharply and rushes to the bottom of the boarding steps. Strictly ZERO subtitles, ZERO UI.",
        "s3_img": "CONTINUITY EDIT FROM REFERENCES 1 AND 2 (exact same floodlit jet tarmac and exact same characters). Cliffhanger close-up on the jet airstairs: the billionaire catches the young woman's hand gently at the railing looking intensely into her eyes while the furious scarlet-dressed schemer watches helplessly in the glowing hangar floodlights behind them. Strictly ZERO subtitles, ZERO UI.",
        "s1_vid": "Cinematic 9:16 vertical telenovela micro-drama on a night private-jet tarmac (STRICTLY ZERO SUBTITLES, ZERO TEXT). Sweeping dramatic strings rise over distant turbine hum as the billionaire rushes toward the boarding stairs shouting desperately in Brazilian Portuguese: Espera!",
        "s2_vid": "Cinematic 9:16 vertical telenovela micro-drama (STRICTLY ZERO SUBTITLES, ZERO TEXT). Intense urgent movement as he breaks free from the scarlet-dressed schemer's grip and calls up the jet stairs in Brazilian Portuguese: Não entra nesse avião!",
        "s3_vid": "Cinematic 9:16 vertical telenovela micro-drama (STRICTLY ZERO SUBTITLES, ZERO TEXT). Emotional dramatic close-up as their hands clasp on the illuminated boarding railing and their eyes lock under glowing night floodlights with soaring strings. Zero text.",
        "s1_speech": "Espera!",
        "s2_speech": "Não entra nesse avião!",
        "s3_speech": "",
    },
    {
        "tag": "drama_12_auction_hall_twist",
        "setting": "a gilded neoclassical art-auction hall with crimson velvet seating, crystal chandeliers, mahogany auction podium, and wealthy bidders in evening wear",
        "s1_img": "Vertical 9:16 dramatic telenovela cinema frame inside a gilded neoclassical luxury auction hall. A smug 34-year-old heiress in a gold-trimmed black evening dress raises a numbered bidding paddle with a cruel mocking grin toward a devastated 26-year-old young female art restorer in a cream silk blouse clutching an antique framed portrait at the side aisle. Warm chandelier lighting, strictly ZERO subtitles, ZERO UI.",
        "s2_img": "CONTINUITY EDIT FROM REFERENCE 1 (exact same gilded auction hall and exact same characters). Every head in the velvet seats whips around as a distinguished 38-year-old dark-haired collector tycoon in a sharp dark-navy tailored suit steps calmly into the sunlit center aisle holding up a black leather deed folder with quiet unstoppable authority. Strictly ZERO subtitles, ZERO UI.",
        "s3_img": "CONTINUITY EDIT FROM REFERENCES 1 AND 2 (exact same gilded auction hall and exact same characters). Cliffhanger close-up: the smug heiress drops her bidding paddle in pale disbelief as the navy-suited tycoon walks straight up beside the young art restorer, locking an icy commanding gaze onto the heiress. Strictly ZERO subtitles, ZERO UI.",
        "s1_vid": "Cinematic 9:16 vertical telenovela micro-drama inside a gilded auction hall (STRICTLY ZERO SUBTITLES, ZERO TEXT). Tense orchestral strings swell as the smug heiress raises her paddle mockingly and a commanding male voice echoes down the hall in Brazilian Portuguese: Essa casa não está à venda!",
        "s2_vid": "Cinematic 9:16 vertical telenovela micro-drama (STRICTLY ZERO SUBTITLES, ZERO TEXT). Dramatic wide-to-medium stride as the navy-suited tycoon walks down the center aisle holding the deed folder and declares calmly in Brazilian Portuguese: Ela é minha!",
        "s3_vid": "Cinematic 9:16 vertical telenovela micro-drama (STRICTLY ZERO SUBTITLES, ZERO TEXT). Sharp dramatic close-up on the stunned heiress dropping her paddle and the tycoon's icy protective glance beside the young restorer over swelling strings. Zero text.",
        "s1_speech": "Essa casa não está à venda!",
        "s2_speech": "Ela é minha!",
        "s3_speech": "",
    },
)


class _SafeFormatDict(dict):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def build_slot_variation_context(
    slot_index: int,
    *,
    profile: str = "auto",
    language: str = "en",
    seed_offset: int = 0,
) -> dict[str, str]:
    """
    Build a deterministic, non-repeating per-slot casting + wardrobe + environment bundle
    so every video slot `0, 1, 2, ...` gets a visually unique person, clothing, and room.
    """
    i = max(0, int(slot_index) + int(seed_offset))
    man = MEN_41_66_POOL[i % len(MEN_41_66_POOL)]
    man_outfit = MEN_WARDROBE_POOL[i % len(MEN_WARDROBE_POOL)]
    # Offset secondary woman index by coprime step (5) so couples stay fresh across 144 combos
    w_ed = WOMEN_ED_22_34_POOL[(i * 5 + 0) % len(WOMEN_ED_22_34_POOL)]
    w_ed_lounge = WOMEN_ED_CLOTHED_LOUNGEWEAR_POOL[i % len(WOMEN_ED_CLOTHED_LOUNGEWEAR_POOL)]
    w_ed_casual = WOMEN_ED_CASUAL_ATTIRE_POOL[i % len(WOMEN_ED_CASUAL_ATTIRE_POOL)]
    w_wl = WOMEN_WL_41_66_POOL[i % len(WOMEN_WL_41_66_POOL)]
    w_wl_outfit = WOMEN_WL_OUTFIT_POOL[i % len(WOMEN_WL_OUTFIT_POOL)]
    bedroom = BEDROOM_POOL[i % len(BEDROOM_POOL)]
    kitchen = KITCHEN_POOL[i % len(KITCHEN_POOL)]
    bathroom = BATHROOM_POOL[i % len(BATHROOM_POOL)]
    entry = ENTRYWAY_POOL[i % len(ENTRYWAY_POOL)]
    pov_bed = POV_HANDS_BED_POOL[i % len(POV_HANDS_BED_POOL)]
    pov_cnt = POV_KITCHEN_COUNTER_POOL[i % len(POV_KITCHEN_COUNTER_POOL)]
    drama = WARMUP_MICRODRAMA_CASTS[i % len(WARMUP_MICRODRAMA_CASTS)]

    lang_cfg = _LANGUAGE_MAP.get(language, _LANGUAGE_MAP["en"])
    man_voice = f"Native {lang_cfg['short_name']} {man['age']}-year-old male, {man['voice_timbre']}, consistent across all clips."
    w_ed_voice = f"Native {lang_cfg['short_name']} {w_ed['age']}-year-old natural everyday female (~{202 + (i % 7) * 3} Hz), warm spontaneous voice."
    w_wl_voice = f"Native {lang_cfg['short_name']} {w_wl['age']}-year-old everyday female (~{180 + (i % 6) * 3} Hz), calm trustworthy conversational voice."

    return {
        "var_slot_num": str(slot_index + 1),
        "var_variant_tag": f"slot{slot_index + 1}_{man['tag']}_{w_ed['tag']}",
        "var_man_tag": str(man["tag"]),
        "var_man_age": str(man["age"]),
        "var_man_desc": str(man["desc"]),
        "var_man_short": str(man["short"]),
        "var_man_outfit": man_outfit,
        "var_man_voice": man_voice,
        "var_woman_ed_tag": str(w_ed["tag"]),
        "var_woman_ed_age": str(w_ed["age"]),
        "var_woman_ed_desc": str(w_ed["desc"]),
        "var_woman_ed_short": str(w_ed["short"]),
        "var_woman_ed_loungewear": w_ed_lounge,
        "var_woman_ed_casual": w_ed_casual,
        "var_woman_ed_voice": w_ed_voice,
        "var_woman_wl_tag": str(w_wl["tag"]),
        "var_woman_wl_age": str(w_wl["age"]),
        "var_woman_wl_desc": str(w_wl["desc"]),
        "var_woman_wl_short": str(w_wl["short"]),
        "var_woman_wl_outfit": w_wl_outfit,
        "var_woman_wl_voice": w_wl_voice,
        "var_bedroom": bedroom,
        "var_kitchen": kitchen,
        "var_bathroom": bathroom,
        "var_entryway": entry["setting"],
        "var_shoe_desc": entry["shoe"],
        "var_pov_bed_tag": pov_bed["tag"],
        "var_pov_bed_skin": pov_bed["skin"],
        "var_pov_bed_pants": pov_bed["pants"],
        "var_pov_bed_bedding": pov_bed["bedding"],
        "var_pov_bed_room": pov_bed["room"],
        "var_pov_bed_voice": pov_bed["voice"],
        "var_pov_counter_skin": pov_cnt["skin"],
        "var_pov_counter": pov_cnt["counter"],
        "var_drama_tag": drama["tag"],
        "var_drama_setting": drama["setting"],
        "var_drama_s1_img": drama["s1_img"],
        "var_drama_s2_img": drama["s2_img"],
        "var_drama_s3_img": drama["s3_img"],
        "var_drama_s1_vid": drama["s1_vid"],
        "var_drama_s2_vid": drama["s2_vid"],
        "var_drama_s3_vid": drama["s3_vid"],
        "var_drama_s1_speech": drama["s1_speech"],
        "var_drama_s2_speech": drama["s2_speech"],
        "var_drama_s3_speech": drama["s3_speech"],
        "var_drama_s1_end_img": drama.get("s1_end_img") or (
            "CONTINUITY EDIT FROM REFERENCE 1 (exact same setting, lighting, and characters — END FRAME of Scene 1, 5 seconds later). "
            + drama["s1_img"] + " Captured at the dramatic climax of this action beat, strictly ZERO subtitles, ZERO captions, ZERO UI."
        ),
        "var_drama_s2_end_img": drama.get("s2_end_img") or (
            "CONTINUITY EDIT FROM REFERENCE 1 (exact same setting, lighting, and characters — END FRAME of Scene 2, 5 seconds later). "
            + drama["s2_img"] + " Captured at the sharp dramatic completion of the confrontation beat, strictly ZERO subtitles, ZERO captions, ZERO UI."
        ),
        "var_drama_s3_end_img": drama.get("s3_end_img") or (
            "CONTINUITY EDIT FROM REFERENCE 1 (exact same setting, lighting, and characters — END FRAME of Scene 3 cliffhanger, 5 seconds later). "
            + drama["s3_img"] + " Tight emotional cliffhanger hold, strictly ZERO subtitles, ZERO captions, ZERO UI."
        ),
    }


def materialize_recipe_variant(
    recipe_dict: dict[str, Any],
    slot_index: int,
    *,
    seed_offset: int = 0,
) -> tuple[dict[str, Any], dict[str, str]]:
    """
    Produce a slot-specific copy of `recipe_dict` so EVERY video slot `slot_index`
    receives a genuinely distinct avatar + wardrobe + environment (ZERO `guide_c1` cloning
    and ZERO duplicated `sc.image_prompt` across slots!).
    """
    cloned = json.loads(json.dumps(recipe_dict))
    meta = dict(cloned.get("metadata") or {})
    lang = str(cloned.get("language") or "en").strip().lower()
    profile = str(meta.get("variation_profile") or "auto").strip().lower()
    ctx = build_slot_variation_context(slot_index, profile=profile, language=lang, seed_offset=seed_offset)
    fmt_map = _SafeFormatDict(ctx)

    scenes = list(cloned.get("scenes") or [])
    had_placeholder = False
    for sc in scenes:
        for field in ("image_prompt", "end_image_prompt", "video_prompt", "speech"):
            val = str(sc.get(field) or "")
            if "{var_" in val:
                had_placeholder = True
                sc[field] = val.format_map(fmt_map)

    # Anti-clone lock on Scene 0: NEVER reuse shared guide_c1 image paths across unique slots
    if scenes and not bool(meta.get("allow_shared_scene0_ref", False)):
        scenes[0]["reference_image_paths"] = []
        scenes[0]["reference_media_ids"] = []

    # Fallback variation injection for untemplated recipes so count > 1 NEVER sends identical prompts
    if not had_placeholder and scenes:
        has_person = bool(cloned.get("has_person", True))
        if not has_person or bool(scenes[0].get("is_zero_face", False)):
            s0_override = (
                f" [UNIQUE VIDEO SLOT #{slot_index + 1} VARIATION: Hands/skin = {ctx['var_pov_counter_skin']}; "
                f"surface/room = {ctx['var_pov_counter']}. Generate 100% unique hands, countertop pattern, and lighting.]"
            )
            sn_override = (
                f" [CONTINUITY LOCK FOR SLOT #{slot_index + 1}: Keep the exact same hands ({ctx['var_pov_counter_skin']}) "
                f"and exact same surface ({ctx['var_pov_counter']}) from reference image 1.]"
            )
        elif profile in ("ed_male", "male_41_66"):
            s0_override = (
                f" [UNIQUE VIDEO SLOT #{slot_index + 1} CASTING & ROOM: Cast {ctx['var_man_desc']}, wearing {ctx['var_man_outfit']}, "
                f"in {ctx['var_kitchen']}.]"
            )
            sn_override = (
                f" [CONTINUITY LOCK FOR SLOT #{slot_index + 1}: Keep {ctx['var_man_short']} wearing {ctx['var_man_outfit']} "
                f"in the exact same room from reference image 1.]"
            )
        elif profile in ("ed_female", "ed_female_22_34"):
            s0_override = (
                f" [UNIQUE VIDEO SLOT #{slot_index + 1} CASTING & ROOM: Cast {ctx['var_woman_ed_desc']}, wearing {ctx['var_woman_ed_casual']}, "
                f"in {ctx['var_bathroom']}.]"
            )
            sn_override = (
                f" [CONTINUITY LOCK FOR SLOT #{slot_index + 1}: Keep {ctx['var_woman_ed_short']} wearing {ctx['var_woman_ed_casual']} "
                f"in the exact same room from reference image 1.]"
            )
        else:
            s0_override = (
                f" [UNIQUE VIDEO SLOT #{slot_index + 1} CASTING & ROOM: Cast {ctx['var_woman_wl_desc']}, wearing {ctx['var_woman_wl_outfit']}, "
                f"in {ctx['var_kitchen']}.]"
            )
            sn_override = (
                f" [CONTINUITY LOCK FOR SLOT #{slot_index + 1}: Keep {ctx['var_woman_wl_short']} wearing {ctx['var_woman_wl_outfit']} "
                f"in the exact same room from reference image 1.]"
            )

        if str(scenes[0].get("image_prompt") or "").strip():
            scenes[0]["image_prompt"] = str(scenes[0]["image_prompt"]).rstrip() + s0_override
        for sc_next in scenes[1:]:
            if str(sc_next.get("image_prompt") or "").strip():
                sc_next["image_prompt"] = str(sc_next["image_prompt"]).rstrip() + sn_override

    cloned["scenes"] = scenes
    meta["resolved_slot_index"] = slot_index
    meta["resolved_variant_tag"] = ctx["var_drama_tag"] if profile == "warmup_microdrama" else (
        ctx["var_pov_bed_tag"] if profile == "pov_bed_meia" else (
            f"{ctx['var_man_tag']}__{ctx['var_woman_ed_tag']}" if profile == "ed_couple_149k" else ctx["var_variant_tag"]
        )
    )
    cloned["metadata"] = meta
    return cloned, ctx


class PromptCompiler:
    """
    Deterministic compiler producing:
    - Fusão Suprema V2 3-paragraph smartphone image prompts
    - AD06 11-block causal-physics Veo 3.1 JSON prompts
    All outputs pass through SafetySanitizer before returning.
    """

    def __init__(self, sanitizer: SafetySanitizer | None = None) -> None:
        self.sanitizer = sanitizer or SafetySanitizer()

    def build_voice_lock(self, *, sex: str = "f", age: int = 46, language: str = "en", role: str = "registered nurse") -> str:
        is_male = sex.lower().startswith("m")
        gender_word = "male" if is_male else "female"
        hz = 118 if is_male else 186
        lang_short = _LANGUAGE_MAP.get(language, _LANGUAGE_MAP["en"])["short_name"]
        return (
            f"Native {lang_short} {age}-year-old {gender_word} {role}, natural mid-register (~{hz} Hz), "
            "slightly textured everyday conversational voice with consistent pitch, timbre, and resonance across all clips."
        )

    def compile_image_prompt(
        self,
        *,
        scene_index: int,
        has_presenter: bool = True,
        presenter_sex: str = "f",
        presenter_age: int = 46,
        presenter_role: str = "registered nurse",
        presenter_outfit: str = "",
        visual_action: str = "",
        visual_setting: str = "",
        props: list[str] | None = None,
        secondary_person: str = "",
        variant_index: int = 0,
    ) -> str:
        is_male = presenter_sex.lower().startswith("m")
        pron = "He" if is_male else "She"
        poss = "his" if is_male else "her"
        gender_en = "man" if is_male else "woman"

        setting_txt = (visual_setting or _KITCHEN_SETTINGS[variant_index % len(_KITCHEN_SETTINGS)]).strip().rstrip(".")
        props_txt = ", ".join(props) if props else "a small white ceramic bowl, metal spoon, and clear water glass on the stone counter"

        if not has_presenter:
            mode_line = (
                "MODE: GENERATE_FROM_ZERO (single unretouched top-down smartphone frame captured mid-action)."
                if scene_index == 0
                else "MODE: EDIT_TARGET (continuous frame from the exact same smartphone video recording as reference photo 1; keep identical tabletop surface, lighting, and containers)."
            )
            return (
                "IMPORTANT: THIS IS IPHONE FOOTAGE!! KEEP THE SAME LIGHTING AND QUALITY. No text or UI in the image.\n\n"
                f"{mode_line} A candid first-person smartphone frame shows an ordinary adult's natural hands at chest-to-counter distance "
                f"actively demonstrating {props_txt}. {visual_action.strip().rstrip('.')}. Exactly one pair of adult hands (five natural fingers each) "
                "with realistic skin texture, fine knuckles, and zero airbrushing.\n\n"
                f"The tabletop and surrounding space show {setting_txt}, with real specular reflections on the stone counter and everyday ingredients showing physical signs of use. "
                "Captured on an ordinary 24mm smartphone camera with broad depth of field and zero synthetic Portrait bokeh. "
                "COLOR PIPELINE: Raw ungraded smartphone footage, straight-out-of-camera neutral white balance, no LUT, no warm filter, and no beauty smoothing."
            )

        outfit_pool = _PASTEL_OUTFITS_M if is_male else _PASTEL_OUTFITS_F
        outfit_txt = (presenter_outfit or outfit_pool[variant_index % len(outfit_pool)]).strip().rstrip(".")
        bone_txt = _BONE_STRUCTURES[variant_index % len(_BONE_STRUCTURES)]

        if scene_index == 0:
            mode_block = "MODE: GENERATE_FROM_ZERO (single unretouched smartphone video frame captured mid-recording)."
        else:
            mode_block = (
                "MODE: EDIT_TARGET (continuous frame from the exact same smartphone video recording as reference photo 1). "
                "PRESERVE: Keep the exact same presenter (identical face, bone structure, hair, age, skin tone, and matte pastel outfit), "
                "the exact same room background, clipped ceiling light bloom, shadow falloff, and camera angle from reference photo 1; "
                "update only the speaking mouth aperture, hand action, and foreground prop interaction."
            )

        secondary_clause = (
            f" In the background/adjacent space, preserve the secondary participant naturally: {secondary_person.strip().rstrip('.')}."
            if secondary_person.strip()
            else ""
        )

        p1 = (
            f"{mode_block} A straight-on medium close-up smartphone frame captures a {presenter_age}-year-old everyday {presenter_role} "
            f"({gender_en}) with {bone_txt}. {pron} has realistic low-amplitude skin variation (subtle tonal shifts, mild natural redness around nose and cheeks, "
            "soft natural under-eye shadow, and honest expression lines caused by speech), high local acutance on the closer iris, eyelashes, and hairline, "
            "with zero makeup, zero beauty filter, zero porcelain smoothing, and zero cosmetic enhancements. "
            f"{pron} is captured mid-sentence with lips naturally parted between phonemes and an earnest, attentive expression. "
            f"{pron} resembles an ordinary, anonymous everyday person #{variant_index + 1}, not resembling anyone famous or public figures."
        )

        p2 = (
            f"{pron} is wearing {outfit_txt}. {visual_action.strip().rstrip('.')}. "
            f"ACTIVE PROP HARMONY: {pron} physically holds, scoops, mixes, or applies the props ({props_txt}) with natural finger anatomy — "
            "actively using items on the table with natural two-handed grip. "
            f"{pron} looks directly into the smartphone camera lens, speaking straight to the viewer.{secondary_clause}"
        )

        p3 = (
            f"The background shows {setting_txt}, where an in-frame ceiling light fixture or side window clips naturally under phone autoexposure into a soft white bloom "
            f"while {poss} far cheek and room corners fall off naturally without studio fill light. "
            "Captured at eye level with an ordinary front-facing smartphone camera (24mm equivalent, no Portrait mode) with slight natural framing imbalance and broad depth of field — "
            "cabinets, walls, and everyday objects at 0.5m to 3m remain legible with zero synthetic bokeh. "
            "COLOR PIPELINE: Raw ungraded smartphone footage, straight-out-of-camera neutral white balance and faithful natural skin tone. "
            "No LUT, no cinematic grade, no warm orange/yellow filter, no teal-and-orange look, and no beauty filter. Keep neutral surfaces strictly neutral."
        )

        return (
            "IMPORTANT: THIS IS IPHONE FOOTAGE!! KEEP THE SAME LIGHTING AND QUALITY. No text or UI in the image.\n\n"
            f"{p1}\n\n{p2}\n\n{p3}"
        )

    def compile_veo_ad06_prompt(
        self,
        *,
        scene_index: int,
        total_scenes: int,
        dialogue: str,
        visual_action: str,
        camera_framing: str,
        has_presenter: bool = True,
        presenter_sex: str = "f",
        presenter_age: int = 46,
        presenter_role: str = "registered nurse",
        language: str = "en",
        voice_lock: str = "",
        props: list[str] | None = None,
    ) -> tuple[str, dict[str, Any], str]:
        """Builds the 11-block causal-physics AD06 JSON payload + compact variant."""
        lang_cfg = _LANGUAGE_MAP.get(language, _LANGUAGE_MAP["en"])
        is_cta = scene_index == total_scenes - 1 and total_scenes > 1
        is_male = presenter_sex.lower().startswith("m")
        gender_word = "man" if is_male else "woman"
        poss = "his" if is_male else "her"
        actor_label = (
            "person's hands"
            if not has_presenter
            else f"{presenter_age}-year-old {gender_word} {presenter_role}"
        )
        props_str = ", ".join(props) if props else "the tabletop demonstration props"

        voice_profile = voice_lock or self.build_voice_lock(
            sex=presenter_sex, age=presenter_age, language=language, role=presenter_role
        )

        if is_cta:
            energy_txt = "Very fast, warm, direct closing instruction."
            expr_txt = "Confident, casual, and action-oriented with a slight expectant nod at the end."
        elif scene_index == 1:
            energy_txt = "Fast, clear mechanism and practical demonstration."
            expr_txt = "Earnest, authoritative, and engaged while demonstrating."
        else:
            energy_txt = "Urgent, spontaneous hook captured mid-action."
            expr_txt = "Alert eyes, raised eyebrows, and genuine everyday urgency."

        camera_mode = (
            "FIRST-PERSON OVERHEAD / TABLETOP SMARTPHONE POV"
            if not has_presenter
            else "DIRECT FRONT-FACING SMARTPHONE CAMERA POV"
        )

        payload: dict[str, Any] = {
            "visual_reference": (
                f"Animate the exact {actor_label} from the input image. Preserve exact facial identity, bone structure, "
                f"low-amplitude natural skin, loose hair strands, matte pastel outfit, {props_str}, lived-in background geometry, "
                "clipped ceiling light bloom, and framing with zero object disappearance."
            ),
            "visual_style": {
                "format": "vertical 9:16",
                "look": "raw ungraded smartphone footage, straight-out-of-camera neutral color, authentic live-action UGC",
                "energy": "Fast, raw, spontaneous conversational presence — never polished commercial acting.",
            },
            "camera": {
                "mode": camera_mode,
                "critical_pov_rule": "The viewer looks directly through the invisible recording smartphone; never render an extra phone or rig.",
                "framing": camera_framing,
                "restriction": "Static locked-off smartphone camera: zero zoom, zero cuts, zero transitions, zero artificial push-in.",
            },
            "physical_camera_behavior": {
                "core_rule": (
                    "All body emphasis and prop manipulation follow causal shoulder -> elbow -> wrist -> fingers biomechanics, "
                    "creating proportional shoulder/arm movement, subtle fabric fold response, tiny natural inertia, and a smooth settle."
                ),
                "forbidden": "No robotic head bobbing, no floating hands, no passive finger-pointing, no random shake, no gimbal glide.",
            },
            "performance": {
                "opening": "Begin speaking immediately on frame 1 mid-breath with natural direct eye contact.",
                "energy": energy_txt,
                "eye_contact": "Unbroken natural lens contact." if is_cta else "Strong direct lens contact.",
                "expression": expr_txt,
                "gesture": (
                    f"{visual_action.strip().rstrip('.')}. "
                    "ACTIVE PROP HARMONY: Physically hold, scoop, pour, mix, or apply the props cleanly — never passively point at the table."
                ),
                "skin_physics": "Natural cheek, jaw, and nasolabial skin elasticity synchronized with lip-sync and breathing.",
                "pace_rule": "Facial transitions and hand mechanics tightly synchronized with rapid spoken syllables.",
            },
            "voice_identity": {
                "critical_rule": f"MAINTAIN A SINGLE CONSISTENT {('MALE' if is_male else 'FEMALE')} VOICE IDENTITY THROUGHOUT THE ENTIRE VIDEO.",
                "profile": voice_profile,
                "identity_lock": "Preserve exact vocal age, baseline pitch, timbre, resonance, and accent across every clip.",
            },
            "speech_direction": {
                "language": lang_cfg["speech_lang"],
                "lip_sync": lang_cfg["lip_sync"],
                "pronunciation": lang_cfg["pronunciation"],
                "delivery": "Brisk conversational UGC pace (~185-205 words per minute), clear and 100% intelligible.",
                "rhythm": "Zero dead air at start, brief natural breaths, complete articulation of the final word before the clip ends.",
                "critical_rule": f"Begin speaking immediately on frame 1. {lang_cfg['cta_lock']}",
                "forbidden": "No radio announcer voice, no robotic cadence, no whisper, no slurring.",
            },
            "audio_perspective": {
                "core_rule": f"Natural indoor smartphone microphone perspective (~50cm distance) matching {poss} visible physical distance.",
            },
            "audio": {
                "quality": "Clean, clear foreground vocal track with crisp consonants and natural vowels.",
                "only_audible_element": "SPOKEN HUMAN VOICE IS THE ONLY AUDIBLE ELEMENT.",
                "forbidden": "No background music, no sound effects, no crowd noise, no metallic reverb, no audio clipping.",
            },
            "spoken_audio_lock": (
                "IMPORTANT — SPOKEN AUDIO ONLY:\n"
                "Generate the dialogue exclusively as spoken audio. ABSOLUTELY NO visible text at any moment: "
                "no subtitles, no captions, no burned-in words, no speech bubbles, no UI icons, no watermarks, and no overlays."
            ),
            "dialogue": dialogue,
            "final_visual_restriction": "FINAL VISUAL RESTRICTION: Zero visible text or social media UI from the first frame to the last frame.",
        }

        subject_line = "The hands in the reference image demonstrate while a speaker talks aloud" if not has_presenter else f"The {gender_word} in the reference image speaks aloud"
        header = (
            "RAW UNEDITED SMARTPHONE CAMERA FOOTAGE (STRICTLY ZERO ON-SCREEN TEXT, ZERO SUBTITLES, ZERO CAPTIONS, ZERO SOCIAL MEDIA UI). "
            f"{subject_line} in {lang_cfg['short_name']} (spoken audio only, never written on screen): {dialogue}\n"
        )
        full_json_str = header + json.dumps(payload, ensure_ascii=False, indent=2)

        compact = (
            f"Raw ungraded 9:16 smartphone footage, zero zoom, zero cuts, zero on-screen text or UI. "
            f"Starting immediately on frame 1, {visual_action.strip().rstrip('.')}, speaking clearly in natural {lang_cfg['short_name']} "
            f'with accurate lip-sync: "{dialogue}". Broad 24mm depth of field, natural skin elasticity, spoken voice only, no music.'
        )
        return full_json_str, payload, compact

    def compile_scene(
        self,
        *,
        scene_index: int,
        total_scenes: int,
        role: str,
        dialogue: str,
        visual_action: str,
        camera_framing: str,
        concept: CreativeConcept,
        language: str,
        voice_lock: str,
        variant_index: int = 0,
    ) -> SceneSpec:
        raw_img = self.compile_image_prompt(
            scene_index=scene_index,
            has_presenter=concept.has_presenter,
            presenter_sex=concept.presenter_sex if concept.presenter_sex != "none" else "f",
            presenter_age=concept.presenter_age,
            presenter_role=concept.presenter_role,
            presenter_outfit=concept.presenter_outfit,
            visual_action=visual_action,
            visual_setting=concept.visual_setting,
            props=concept.props,
            secondary_person=concept.secondary_person,
            variant_index=variant_index,
        )

        safe_dlg, safe_act, safe_img, rep = self.sanitizer.sanitize_scene_inputs(
            dialogue=dialogue,
            visual_action=visual_action,
            image_prompt=raw_img,
            cta_mode=concept.cta_mode,
        )

        veo_str, veo_dict, compact = self.compile_veo_ad06_prompt(
            scene_index=scene_index,
            total_scenes=total_scenes,
            dialogue=safe_dlg,
            visual_action=safe_act,
            camera_framing=camera_framing,
            has_presenter=concept.has_presenter,
            presenter_sex=concept.presenter_sex if concept.presenter_sex != "none" else "f",
            presenter_age=concept.presenter_age,
            presenter_role=concept.presenter_role,
            language=language,
            voice_lock=voice_lock,
            props=concept.props,
        )

        words = [w for w in safe_dlg.split() if w.strip()]
        est_dur = round(max(4.5, min(8.0, len(words) / 2.9 + 0.8)), 1)

        return SceneSpec(
            number=scene_index + 1,
            role=role,  # type: ignore[arg-type]
            spoken_dialogue=safe_dlg,
            word_count=len(words),
            visual_action=safe_act,
            camera_framing=camera_framing,
            props_in_use=list(concept.props),
            duration_seconds=est_dur,
            image_prompt=safe_img,
            veo_prompt_json=veo_str,
            veo_prompt_dict=veo_dict,
            veo_compact_prompt=compact,
            sanitize_report=rep,
        )

    def compile_storyboard(
        self,
        concept: CreativeConcept,
        *,
        language: str = "en",
        model: str = DEFAULT_VEO_MODEL,
        pilot_count: int = DEFAULT_PILOT_COUNT,
        allow_paid_model: bool = False,
        custom_scenes: list[dict[str, Any]] | None = None,
        variant_index: int = 0,
    ) -> Storyboard:
        policy = self.sanitizer.enforce_execution_policy(
            requested_model=model,
            requested_count=pilot_count,
            allow_paid_model=allow_paid_model,
            pilot_approved=False,
        )
        safe_model = policy["model"]

        sex_for_voice = concept.presenter_sex if concept.presenter_sex != "none" else "f"
        voice_lock = self.build_voice_lock(
            sex=sex_for_voice,
            age=concept.presenter_age,
            language=language,
            role=concept.presenter_role,
        )

        source_scenes = custom_scenes if custom_scenes else concept.scene_drafts
        total_scenes = len(source_scenes)
        compiled_scenes: list[SceneSpec] = []
        all_findings: list[dict[str, Any]] = []

        for idx, sc in enumerate(source_scenes):
            role = sc.get("role") or ("hook" if idx == 0 else ("cta" if idx == total_scenes - 1 else "mechanism"))
            framing = sc.get("camera_framing") or (
                "Close-medium vertical 9:16 kitchen counter smartphone framing (24mm equivalent), presenter slightly off-center with foreground props visible."
            )
            spec = self.compile_scene(
                scene_index=idx,
                total_scenes=total_scenes,
                role=str(role),
                dialogue=str(sc.get("spoken_dialogue") or sc.get("dialogue") or ""),
                visual_action=str(sc.get("visual_action") or sc.get("action") or ""),
                camera_framing=str(framing),
                concept=concept,
                language=language,
                voice_lock=voice_lock,
                variant_index=variant_index,
            )
            compiled_scenes.append(spec)
            for f in spec.sanitize_report.findings:
                all_findings.append(
                    {
                        "scene": spec.number,
                        "category": f.category,
                        "severity": f.severity,
                        "field": f.field,
                        "matched": f.matched,
                        "replacement": f.replacement,
                        "reason": f.reason,
                    }
                )

        safety_summary = {
            "passed": all(s.sanitize_report.passed for s in compiled_scenes),
            "total_findings": len(all_findings),
            "rewritten_count": sum(1 for f in all_findings if f["severity"] == "rewritten"),
            "warning_count": sum(1 for f in all_findings if f["severity"] == "warning"),
            "blocked_count": sum(1 for f in all_findings if f["severity"] == "blocked"),
            "findings": all_findings,
            "model_locked": safe_model,
            "model_policy_warnings": policy["warnings"],
            "pilot_first_count": min(DEFAULT_PILOT_COUNT, int(pilot_count)),
        }

        return Storyboard(
            concept_id=concept.id,
            title=concept.title,
            product_name=str(source_scenes[0].get("product_name", "")) if source_scenes else "",
            niche="wellness",
            language=language,  # type: ignore[arg-type]
            cta_mode=concept.cta_mode,
            cta_keyword=concept.cta_keyword,
            has_presenter=concept.has_presenter,
            presenter_sex=concept.presenter_sex,
            presenter_age=concept.presenter_age,
            presenter_role=concept.presenter_role,
            presenter_outfit=concept.presenter_outfit,
            visual_setting=concept.visual_setting,
            model=safe_model,
            pilot_count=min(DEFAULT_PILOT_COUNT, int(pilot_count)),
            voice_identity_lock=voice_lock,
            scenes=compiled_scenes,
            safety_summary=safety_summary,
        )

    def compile_puzzle_board(
        self,
        request: PuzzleBoardCompileRequest,
    ) -> tuple[Storyboard, FormatRecipe, dict[str, Any]]:
        """
        Compiles a user-assembled Puzzle Board directly into a Storyboard + FormatRecipe.
        When `request.preserve_exact_copy` is True, each scene's `speech` is preserved
        100% verbatim while SafetySanitizer returns non-destructive advisory warnings.
        """
        policy = self.sanitizer.enforce_execution_policy(
            requested_model=request.model,
            requested_count=request.pilot_count,
            allow_paid_model=request.allow_paid_model,
            pilot_approved=False,
        )
        safe_model = policy["model"]

        preset_settings = {
            "kitchen_pastel": _KITCHEN_SETTINGS[0],
            "clinical_wellness": _KITCHEN_SETTINGS[2],
            "living_room": _KITCHEN_SETTINGS[1],
            "pov_tabletop": "an ordinary marble home kitchen countertop with everyday dishes and soft window daylight",
        }

        first_persona = request.scenes[0].persona
        has_presenter = first_persona != "pov_no_presenter"
        sex = "m" if first_persona == "male_specialist" else ("none" if not has_presenter else "f")
        role = "wellness specialist" if sex == "m" else ("hands-only creator" if not has_presenter else "registered nurse")
        age = 46

        voice_lock = self.build_voice_lock(
            sex=sex if sex != "none" else "f",
            age=age,
            language=request.language,
            role=role,
        )

        compiled_scenes: list[SceneSpec] = []
        advisory_warnings: list[dict[str, Any]] = []
        total_scenes = len(request.scenes)

        for idx, piece in enumerate(request.scenes):
            piece_has_presenter = piece.persona != "pov_no_presenter"
            piece_sex = "m" if piece.persona == "male_specialist" else ("none" if not piece_has_presenter else "f")
            piece_role = (
                piece.persona_description.strip()
                if (piece.persona == "custom" and piece.persona_description.strip())
                else ("wellness specialist" if piece_sex == "m" else ("hands-only creator" if not piece_has_presenter else "registered nurse"))
            )
            setting_txt = (
                piece.visual_setting.strip()
                or preset_settings.get(piece.visual_preset, _KITCHEN_SETTINGS[idx % len(_KITCHEN_SETTINGS)])
            )
            action_txt = (
                piece.action.strip()
                or piece.visual_description.strip()
                or "Actively holds and demonstrates the everyday props on the counter while speaking directly to camera."
            )
            framing_txt = (
                piece.camera_framing.strip()
                or (
                    "Overhead/chest-level 24mm smartphone tabletop framing, static locked camera, broad depth of field."
                    if not piece_has_presenter
                    else "Front-facing 24mm smartphone kitchen counter framing, slightly off-center candid crop, broad depth of field."
                )
            )

            raw_img = self.compile_image_prompt(
                scene_index=idx,
                has_presenter=piece_has_presenter,
                presenter_sex=piece_sex if piece_sex != "none" else "f",
                presenter_age=age,
                presenter_role=piece_role,
                visual_action=action_txt,
                visual_setting=setting_txt,
                props=piece.props or None,
                variant_index=idx,
            )

            # Non-destructive check on user's exact speech
            rep_speech = self.sanitizer.sanitize_text(piece.speech, field="speech", is_audio=True)
            rep_act = self.sanitizer.sanitize_text(action_txt, field="action", is_audio=False)
            rep_img = self.sanitizer.sanitize_text(raw_img, field="image_prompt", is_audio=False)

            final_speech = piece.speech.strip() if request.preserve_exact_copy else rep_speech.sanitized_text
            final_action = action_txt if request.preserve_exact_copy else rep_act.sanitized_text
            final_img = self.sanitizer.ensure_anonymous_lock(rep_img.sanitized_text)

            veo_str, veo_dict, compact = self.compile_veo_ad06_prompt(
                scene_index=idx,
                total_scenes=total_scenes,
                dialogue=final_speech,
                visual_action=final_action,
                camera_framing=framing_txt,
                has_presenter=piece_has_presenter,
                presenter_sex=piece_sex if piece_sex != "none" else "f",
                presenter_age=age,
                presenter_role=piece_role,
                language=request.language,
                voice_lock=voice_lock,
                props=piece.props or None,
            )

            words = [w for w in final_speech.split() if w.strip()]
            est_dur = round(max(2.0, len(words) / 2.75 + 0.6), 1)
            combined_findings = rep_speech.findings + rep_act.findings + rep_img.findings

            for f in combined_findings:
                advisory_warnings.append(
                    {
                        "scene": idx + 1,
                        "category": f.category,
                        "severity": f.severity,
                        "field": f.field,
                        "matched": f.matched,
                        "suggested_replacement": f.replacement,
                        "reason": f.reason,
                    }
                )

            combined_rep = SanitizeReport(
                passed=all(r.passed for r in (rep_speech, rep_act, rep_img)),
                modified=any((rep_speech.modified, rep_act.modified, rep_img.modified)),
                risk_level="medium" if combined_findings else "low",
                findings=combined_findings,
                original_text=piece.speech,
                sanitized_text=rep_speech.sanitized_text,
            )

            compiled_scenes.append(
                SceneSpec(
                    number=idx + 1,
                    role=piece.role,
                    spoken_dialogue=final_speech,
                    word_count=len(words),
                    visual_action=final_action,
                    camera_framing=framing_txt,
                    props_in_use=list(piece.props),
                    duration_seconds=est_dur,
                    image_prompt=final_img,
                    veo_prompt_json=veo_str,
                    veo_prompt_dict=veo_dict,
                    veo_compact_prompt=compact,
                    sanitize_report=combined_rep,
                )
            )

        safety_summary = {
            "passed": all(s.sanitize_report.passed for s in compiled_scenes),
            "preserve_exact_copy": request.preserve_exact_copy,
            "total_findings": len(advisory_warnings),
            "warning_count": len(advisory_warnings),
            "findings": advisory_warnings,
            "model_locked": safe_model,
            "model_policy_warnings": policy["warnings"],
        }

        sb = Storyboard(
            concept_id="puzzle_board",
            title=request.format_name,
            product_name=request.product_name,
            niche=request.niche,
            language=request.language,
            cta_mode=request.cta_mode,
            cta_keyword=request.cta_word.lower(),
            has_presenter=has_presenter,
            presenter_sex=sex,  # type: ignore[arg-type]
            presenter_age=age,
            presenter_role=role,
            visual_setting=request.scenes[0].visual_setting or _KITCHEN_SETTINGS[0],
            model=safe_model,
            pilot_count=min(DEFAULT_PILOT_COUNT, int(request.pilot_count)),
            voice_identity_lock=voice_lock,
            scenes=compiled_scenes,
            safety_summary=safety_summary,
        )

        slug = re.sub(r"[^a-zA-Z0-9]+", "_", request.format_name).strip("_").upper()[:28] or "PUZZLE"
        recipe_scenes: list[dict[str, Any]] = []
        for idx, (s, piece) in enumerate(zip(compiled_scenes, request.scenes)):
            is_cta = s.role == "cta" or (idx == len(compiled_scenes) - 1 and len(compiled_scenes) > 1)
            sec_slot_dict = None
            if piece.secondary_slot is not None and piece.layout != "fullscreen":
                sec = piece.secondary_slot
                sec_img_p = sec.image_prompt.strip()
                sec_vid_p = sec.video_prompt.strip()
                if sec.source_type == "generated" and not sec_img_p:
                    sec_img_p = self.compile_image_prompt(
                        scene_index=idx,
                        has_presenter=(sec.persona != "pov_no_presenter"),
                        presenter_sex=("m" if sec.persona == "male_specialist" else "f"),
                        visual_action=sec.action or "Actively demonstrating product props",
                        visual_setting=sec.visual_description,
                        variant_index=idx + 1,
                    )
                if sec.source_type == "generated" and not sec_vid_p:
                    sec_vid_p, _, _ = self.compile_veo_ad06_prompt(
                        scene_index=idx,
                        total_scenes=len(compiled_scenes),
                        dialogue=sec.speech or s.spoken_dialogue,
                        visual_action=sec.action or "Demonstrating calmly",
                        camera_framing="24mm smartphone counter framing",
                        has_presenter=(sec.persona != "pov_no_presenter"),
                        presenter_sex=("m" if sec.persona == "male_specialist" else "f"),
                        language=request.language,
                        voice_lock=voice_lock,
                    )
                sec_slot_dict = {
                    "source_type": sec.source_type,
                    "media_path": sec.media_path,
                    "trim_start": float(sec.trim_start),
                    "duration_s": float(sec.duration_s),
                    "image_prompt": sec_img_p,
                    "video_prompt": sec_vid_p,
                    "speech": sec.speech,
                }

            recipe_scenes.append(
                {
                    "index": idx,
                    "number": s.number,
                    "role": s.role,
                    "dialogue": s.spoken_dialogue,
                    "speech": s.spoken_dialogue,
                    "word_count": s.word_count,
                    "duration_seconds": s.duration_seconds,
                    "action": s.visual_action,
                    "camera_framing": s.camera_framing,
                    "props_in_use": s.props_in_use,
                    "source_viral_id": piece.source_viral_id,
                    "source_label": piece.source_label,
                    "image_prompt": s.image_prompt,
                    "video_prompt": s.veo_prompt_json,
                    "veo_prompt_json": s.veo_prompt_json,
                    "veo_compact_prompt": s.veo_compact_prompt,
                    "is_cta": is_cta,
                    "is_zero_face": piece.persona == "pov_no_presenter",
                    "aspect_video": 1,
                    "aspect_image": 2,
                    "layout": piece.layout,
                    "primary_source_type": piece.primary_source_type,
                    "primary_media_path": piece.primary_media_path,
                    "primary_trim_start": float(piece.primary_trim_start),
                    "primary_duration_s": float(piece.primary_duration_s),
                    "audio_source": piece.audio_source,
                    "pip_position": piece.pip_position,
                    "secondary_slot": sec_slot_dict,
                    "sanitize_passed": s.sanitize_report.passed,
                }
            )

        recipe = FormatRecipe(
            format_id=f"FMT_{slug}",
            name=request.format_name,
            description=f"Puzzle Board mix ({len(recipe_scenes)} scenes) for {request.product_name}",
            product_name=request.product_name,
            niche=request.niche,
            language=request.language,
            model=safe_model,
            pilot_first=True,
            pilot_count=min(DEFAULT_PILOT_COUNT, int(request.pilot_count)),
            cta_mode=request.cta_mode,
            cta_keyword=request.cta_word.lower(),
            presenter_policy={
                "has_presenter": has_presenter,
                "sex": sex,
                "age": age,
                "role": role,
                "unique_per_video": True,
            },
            voice_lock=voice_lock,
            scenes=recipe_scenes,
            safety_checked=True,
            safety_findings_count=len(advisory_warnings),
            preserve_exact_copy=request.preserve_exact_copy,
            metadata={
                "source": "puzzle_board",
                "preserve_exact_copy": request.preserve_exact_copy,
                "source_virals": [p.source_viral_id for p in request.scenes if p.source_viral_id],
            },
        )

        timing_alerts = [
            {
                "scene": s.number,
                "word_count": s.word_count,
                "estimated_seconds": s.duration_seconds,
                "over_8s_warning": s.word_count > 24 or s.duration_seconds > 7.5,
            }
            for s in compiled_scenes
        ]
        return sb, recipe, {"advisory_warnings": advisory_warnings, "timing_alerts": timing_alerts}
