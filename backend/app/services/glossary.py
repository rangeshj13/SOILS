"""Tamil and Hindi farm words -> English, for search.

Matched as substrings, so Tamil words with case endings still match (தக்காளியில் -> தக்காளி).
Longer entries are tried first and the text they match is removed, so "தண்டு துளைப்பான்"
gives "stem borer" and not also "borer". Keep entries lower-risk: crops, pests, diseases
and common farm actions; a wrong match only adds a search keyword.
"""

TAMIL = {
    # crops
    "தக்காளி": "tomato", "நெல்": "paddy rice", "அரிசி": "rice", "மிளகாய்": "chilli",
    "வாழை": "banana", "தென்னை": "coconut", "தேங்காய்": "coconut", "கரும்பு": "sugarcane",
    "பருத்தி": "cotton", "நிலக்கடலை": "groundnut", "வேர்க்கடலை": "groundnut", "மணிலா": "groundnut",
    "மக்காச்சோளம்": "maize", "கத்தரி": "brinjal", "வெண்டை": "bhendi okra", "வெங்காயம்": "onion",
    "மஞ்சள்": "turmeric", "உளுந்து": "black gram", "பாசிப்பயறு": "green gram",
    # pests
    "வெள்ளை ஈ": "whitefly", "வெள்ளைஈ": "whitefly", "வெள்ளை ஈக்கள்": "whitefly",
    "இலைப்பேன்": "thrips", "அசுவினி": "aphid", "தண்டு துளைப்பான்": "stem borer",
    "தண்டுத்துளைப்பான்": "stem borer", "குருத்துப்பூச்சி": "shoot borer dead heart",
    "காய்ப்புழு": "fruit borer", "காய் துளைப்பான்": "fruit borer", "காய்த்துளைப்பான்": "fruit borer",
    "இலைச்சுருட்டுப்புழு": "leaf folder", "இலை சுருட்டுப்புழு": "leaf folder",
    "புகையான்": "brown planthopper", "தத்துப்பூச்சி": "leafhopper", "சிலந்தி": "mite",
    "சிவப்பு கூன் வண்டு": "red palm weevil", "கூன் வண்டு": "weevil",
    "காண்டாமிருக வண்டு": "rhinoceros beetle", "இளஞ்சிவப்பு காய்ப்புழு": "pink bollworm",
    "மாவுப்பூச்சி": "mealybug", "கரையான்": "termite", "நூற்புழு": "nematode",
    "படைப்புழு": "armyworm", "எலி": "rat",
    # diseases
    "குலை நோய்": "blast", "இலைக்கருகல்": "leaf blight", "இலை கருகல்": "leaf blight",
    "வாடல்": "wilt", "சாம்பல் நோய்": "powdery mildew", "வேர் அழுகல்": "root rot",
    "அழுகல்": "rot", "முடிக்கொத்து": "bunchy top", "இலைப்புள்ளி": "leaf spot",
    "இலை சுருள்": "leaf curl", "இலைச்சுருள்": "leaf curl", "தேமல்": "mosaic",
    "கருகல்": "blight", "துரு": "rust", "நோய்": "disease",
    # actions / general
    "பூச்சி": "pest insect", "கட்டுப்படுத்த": "control management", "உரம்": "fertilizer",
    "மருந்து": "pesticide", "தெளிப்பு": "spray", "தெளிக்க": "spray", "விதை": "seed",
    "நீர்ப்பாசனம்": "irrigation", "களை": "weed",
}

HINDI = {
    # crops
    "टमाटर": "tomato", "धान": "paddy rice", "चावल": "rice", "मिर्च": "chilli", "केला": "banana",
    "केले": "banana", "नारियल": "coconut", "गन्ना": "sugarcane", "गन्ने": "sugarcane",
    "कपास": "cotton", "मूंगफली": "groundnut", "मूँगफली": "groundnut", "मक्का": "maize",
    "बैंगन": "brinjal", "भिंडी": "okra bhendi", "प्याज": "onion", "हल्दी": "turmeric", "गेहूं": "wheat",
    # pests
    "सफेद मक्खी": "whitefly", "सफ़ेद मक्खी": "whitefly", "थ्रिप्स": "thrips", "माहू": "aphid",
    "चेपा": "aphid", "तना छेदक": "stem borer", "फल छेदक": "fruit borer", "गुलाबी सुंडी": "pink bollworm",
    "सुंडी": "caterpillar bollworm", "भूरा फुदका": "brown planthopper", "फुदका": "hopper",
    "मकड़ी": "mite", "लाल ताड़ घुन": "red palm weevil", "घुन": "weevil", "गैंडा भृंग": "rhinoceros beetle",
    "मिलीबग": "mealybug", "दीमक": "termite", "सूत्रकृमि": "nematode", "पत्ती लपेटक": "leaf folder",
    "तना मक्खी": "shoot fly", "फॉल आर्मीवर्म": "fall armyworm",
    # diseases
    "झुलसा": "blight", "झोंका": "blast", "उकठा": "wilt", "मुरझान": "wilt", "चूर्णिल आसिता": "powdery mildew",
    "जड़ सड़न": "root rot", "सड़न": "rot", "पत्ती मोड़": "leaf curl", "पर्ण कुंचन": "leaf curl",
    "पत्ती धब्बा": "leaf spot", "मोज़ेक": "mosaic", "मोजेक": "mosaic", "गुच्छा शीर्ष": "bunchy top",
    "रतुआ": "rust", "रोग": "disease",
    # actions / general
    "कीट": "pest insect", "नियंत्रण": "control management", "खाद": "fertilizer", "उर्वरक": "fertilizer",
    "छिड़काव": "spray", "बीज": "seed", "सिंचाई": "irrigation", "खरपतवार": "weed",
}

_ENTRIES = sorted({**TAMIL, **HINDI}.items(), key=lambda kv: len(kv[0]), reverse=True)


def keywords(text: str) -> list[str]:
    """English keywords for the farm words found in a Tamil/Hindi question, in question order."""
    found: list[tuple[int, str]] = []
    rest = text
    for native, english in _ENTRIES:
        pos = rest.find(native)
        while pos != -1:
            found.append((pos, english))
            rest = rest[:pos] + " " * len(native) + rest[pos + len(native):]
            pos = rest.find(native)
    found.sort()
    return list(dict.fromkeys(e for _, e in found))
