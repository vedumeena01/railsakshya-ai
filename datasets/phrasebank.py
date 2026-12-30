"""Fictional phrases for synthetic calls. NOT approved railway phraseology.

Three groups, split by template, so no sentence pattern appears twice:

* "dev": available while the lexicon was written.
* "held": set aside at first. On 30 December 2026 the lexicon was widened with their words, so
  since engine 1.1 they are known wording and prove nothing about unknown wording.
* "fresh": written and committed on 30 December 2026 before that widening, and not used for it.
  They come from the same author, so they are a milder test than real calls.
"""
from __future__ import annotations

from ai_engine.schema import Act

LANGS = ("te", "hi", "en")
DIRECTION = {"te": {"UP": "అప్", "DN": "డౌన్"}, "hi": {"UP": "अप", "DN": "डाउन"}, "en": {"UP": "up", "DN": "down"}}

A = Act
DEV: dict[str, dict[Act, list[str]]] = {
    "te": {
        A.INSTRUCT_CLOSE: ["హలో గేట్ నంబర్ {gate} ట్రైన్ నంబర్ {train} {dir} వస్తోంది గేట్ మూసివేయండి నా ప్రైవేట్ నంబర్ {pn}",
                           "గేట్ {gate} వినండి ట్రైన్ నంబర్ {train} {dir} లైన్ గేట్ క్లోజ్ చేయండి ప్రైవేట్ నంబర్ {pn}"],
        A.READBACK: ["సరే సార్ ట్రైన్ నంబర్ {train} {dir} మీ ప్రైవేట్ నంబర్ {pn} రాసుకున్నాను", "ట్రైన్ నంబర్ {train} {dir} అర్థమైంది మీ ప్రైవేట్ నంబర్ {pn}"],
        A.GATE_CLOSED: ["సార్ గేట్ నంబర్ {gate} మూసేశాను నా ప్రైవేట్ నంబర్ {pn}", "గేట్ {gate} క్లోజ్ చేశాను ప్రైవేట్ నంబర్ {pn}"],
        A.ASK_CLOSED: ["గేట్ నంబర్ {gate} ట్రైన్ నంబర్ {train} {dir} వస్తోంది గేట్ మూసి ఉందా నా ప్రైవేట్ నంబర్ {pn}"],
        A.PREV_NOT_PASSED: ["సార్ ముందు ట్రైన్ నంబర్ {train} ఇంకా వెళ్ళలేదు గేట్ మూసి ఉంది"],
        A.CANCELLED: ["ట్రైన్ నంబర్ {train} రద్దు అయింది", "గేట్ నంబర్ {gate} ట్రైన్ నంబర్ {train} క్యాన్సిల్ అయింది"],
        A.REQUEST_OPEN: ["సార్ గేట్ నంబర్ {gate} తెరవవచ్చా", "గేట్ నంబర్ {gate} ఓపెన్ చేయవచ్చా సార్"],
        A.PERMIT_OPEN: ["గేట్ నంబర్ {gate} తెరవండి నా ప్రైవేట్ నంబర్ {pn}", "గేట్ {gate} ఓపెన్ చేయండి ప్రైవేట్ నంబర్ {pn}"],
        A.TRAIN_PASSED: ["ట్రైన్ నంబర్ {train} వెళ్ళిపోయింది టెయిల్ ల్యాంప్ చూశాను"],
        A.DEPARTED: ["ట్రైన్ నంబర్ {train} స్టేషన్ నుంచి బయలుదేరింది"],
    },
    "hi": {
        A.INSTRUCT_CLOSE: ["हेलो गेट नंबर {gate} गाड़ी नंबर {train} {dir} आ रही है गेट बंद कर दीजिए मेरा प्राइवेट नंबर {pn}",
                           "गेट {gate} सुनिए ट्रेन नंबर {train} {dir} लाइन गेट बंद करो प्राइवेट नंबर {pn}"],
        A.READBACK: ["ठीक है सर गाड़ी नंबर {train} {dir} आपका प्राइवेट नंबर {pn} लिख लिया", "गाड़ी नंबर {train} {dir} समझ गया आपका प्राइवेट नंबर {pn}"],
        A.GATE_CLOSED: ["सर गेट नंबर {gate} बंद कर दिया मेरा प्राइवेट नंबर {pn}", "गेट {gate} बंद हो गया है प्राइवेट नंबर {pn}"],
        A.ASK_CLOSED: ["गेट नंबर {gate} गाड़ी नंबर {train} {dir} आ रही है गेट बंद है क्या मेरा प्राइवेट नंबर {pn}"],
        A.PREV_NOT_PASSED: ["सर पहली गाड़ी नंबर {train} अभी तक नहीं निकली गेट बंद है"],
        A.CANCELLED: ["गाड़ी नंबर {train} रद्द हो गई है", "गेट नंबर {gate} गाड़ी नंबर {train} कैंसिल हो गई"],
        A.REQUEST_OPEN: ["सर गेट नंबर {gate} खोल सकते हैं", "गेट नंबर {gate} खोलने की अनुमति दीजिए"],
        A.PERMIT_OPEN: ["गेट नंबर {gate} खोल दीजिए मेरा प्राइवेट नंबर {pn}", "गेट {gate} खोल दो प्राइवेट नंबर {pn}"],
        A.TRAIN_PASSED: ["गाड़ी नंबर {train} निकल गई टेल लैंप देख लिया"],
        A.DEPARTED: ["गाड़ी नंबर {train} स्टेशन से रवाना हो गई"],
    },
    "en": {
        A.INSTRUCT_CLOSE: ["hello gate number {gate} train number {train} {dir} is coming close the gate my private number {pn}",
                           "gate {gate} listen train number {train} {dir} line please close gate private number {pn}"],
        A.READBACK: ["okay sir train number {train} {dir} your private number {pn} noted", "train number {train} {dir} understood your private number {pn}"],
        A.GATE_CLOSED: ["sir gate number {gate} gate is closed my private number {pn}", "gate {gate} closed and locked private number {pn}"],
        A.ASK_CLOSED: ["gate number {gate} train number {train} {dir} is coming is the gate closed my private number {pn}"],
        A.PREV_NOT_PASSED: ["sir earlier train number {train} has not passed gate is closed"],
        A.CANCELLED: ["train number {train} is cancelled", "gate number {gate} train number {train} has been cancelled"],
        A.REQUEST_OPEN: ["sir gate number {gate} may i open the gate", "gate number {gate} permission to open please"],
        A.PERMIT_OPEN: ["gate number {gate} you may open my private number {pn}", "gate {gate} open the gate private number {pn}"],
        A.TRAIN_PASSED: ["train number {train} has passed tail lamp seen"],
        A.DEPARTED: ["train number {train} has departed from the station"],
    },
}  # fmt: skip
HELD: dict[str, dict[Act, list[str]]] = {
    "te": {
        A.INSTRUCT_CLOSE: ["గేట్ నంబర్ {gate} బండి నంబర్ {train} {dir} బయలుదేరబోతోంది గేటు వేయండి నా పి ఎన్ {pn} రాసుకోండి"],
        A.READBACK: ["అలాగే సార్ బండి నంబర్ {train} {dir} మీరు ఇచ్చిన ప్రైవేట్ నంబర్ {pn}"],
        A.GATE_CLOSED: ["గేట్ నంబర్ {gate} గేటు వేసి తాళం వేశాను నా పి ఎన్ {pn} తీసుకోండి"],
        A.ASK_CLOSED: ["గేట్ నంబర్ {gate} బండి నంబర్ {train} {dir} వస్తుంది గేటు వేసి ఉందని చెప్పండి నా పి ఎన్ {pn}"],
        A.PREV_NOT_PASSED: ["ముందు బండి నంబర్ {train} ఇంకా పాస్ కాలేదు సార్ గేటు వేసే ఉంది"],
        A.CANCELLED: ["బండి నంబర్ {train} రావడం లేదు రద్దు చేశారు"],
        A.REQUEST_OPEN: ["గేట్ నంబర్ {gate} గేటు తీయమంటారా సార్"],
        A.PERMIT_OPEN: ["గేట్ నంబర్ {gate} గేటు తీయండి నా పి ఎన్ {pn}"],
        A.TRAIN_PASSED: ["బండి నంబర్ {train} పూర్తిగా దాటింది చివరి పెట్టె దీపం కనిపించింది"],
        A.DEPARTED: ["బండి నంబర్ {train} ఇప్పుడే మా స్టేషన్ వదిలింది"],
    },
    "hi": {
        A.INSTRUCT_CLOSE: ["गेट नंबर {gate} गाड़ी संख्या {train} {dir} आने वाली है फाटक लगा दीजिए मेरा पी एन {pn}"],
        A.READBACK: ["जी सर गाड़ी संख्या {train} {dir} आपका पी एन {pn} नोट किया"],
        A.GATE_CLOSED: ["गेट नंबर {gate} फाटक लगा दिया ताला लगा दिया मेरा पी एन {pn}"],
        A.ASK_CLOSED: ["गेट नंबर {gate} गाड़ी संख्या {train} {dir} आएगी फाटक लगा हुआ है ना मेरा पी एन {pn}"],
        A.PREV_NOT_PASSED: ["पिछली गाड़ी संख्या {train} अभी गुजरी नहीं है फाटक लगा हुआ है"],
        A.CANCELLED: ["गाड़ी संख्या {train} अब नहीं आएगी निरस्त कर दी गई"],
        A.REQUEST_OPEN: ["गेट नंबर {gate} सर फाटक खोल दूं"],
        A.PERMIT_OPEN: ["गेट नंबर {gate} हां फाटक खोलिए मेरा पी एन {pn}"],
        A.TRAIN_PASSED: ["गाड़ी संख्या {train} पूरी गुजर गई आखिरी डिब्बे की बत्ती देखी"],
        A.DEPARTED: ["गाड़ी संख्या {train} हमारे स्टेशन से चल चुकी है"],
    },
    "en": {
        A.INSTRUCT_CLOSE: ["gate number {gate} train number {train} {dir} will start shortly shut the gate and take my p n {pn}"],
        A.READBACK: ["yes sir train number {train} {dir} your p n {pn} written down"],
        A.GATE_CLOSED: ["gate number {gate} i have shut and locked the gate take my p n {pn}"],
        A.ASK_CLOSED: ["gate number {gate} train number {train} {dir} expected tell me the gate is shut my p n {pn}"],
        A.PREV_NOT_PASSED: ["the train before number {train} is still to go past so the gate stays shut"],
        A.CANCELLED: ["train number {train} is not running now it is cancelled"],
        A.REQUEST_OPEN: ["gate number {gate} shall i lift the barrier now"],
        A.PERMIT_OPEN: ["gate number {gate} yes lift the barrier my p n {pn}"],
        A.TRAIN_PASSED: ["train number {train} went past fully and i saw the last vehicle lamp"],
        A.DEPARTED: ["train number {train} just left our station"],
    },
}  # fmt: skip


FRESH: dict[str, dict[Act, list[str]]] = {
    "te": {
        A.INSTRUCT_CLOSE: ["గేట్ మిత్ర {gate} కి చెబుతున్నాను బండి {train} {dir} ఇప్పుడు వదులుతున్నాం గేటు మూసి ఉంచండి ప్రైవేట్ నంబర్ {pn}",
                           "{gate} నంబర్ గేటా {train} {dir} వస్తోంది వెంటనే గేటు దించండి ప్రైవేట్ నంబర్ {pn}"],
        A.READBACK: ["{train} {dir} అని రాసుకున్నా సార్ మీ నంబర్ {pn}", "అర్థమయింది బండి {train} {dir} మీ ప్రైవేట్ {pn}"],
        A.GATE_CLOSED: ["సార్ {gate} గేటు దించేశాను లాక్ కూడా వేశాను ప్రైవేట్ నంబర్ {pn}", "గేట్ {gate} మూత పడింది సార్ నా నంబర్ {pn}"],
        A.ASK_CLOSED: ["గేట్ {gate} మీ గేటు మూసే ఉందా {train} {dir} వస్తోంది నా ప్రైవేట్ {pn}"],
        A.PREV_NOT_PASSED: ["ముందు వెళ్ళాల్సిన బండి {train} ఇంకా ఇక్కడికి రాలేదు సార్ గేటు దించే ఉంచాను"],
        A.CANCELLED: ["బండి {train} క్యాన్సిల్ చేశారు ఇక రాదు"],
        A.REQUEST_OPEN: ["సార్ గేట్ {gate} ఎత్తమంటారా"],
        A.PERMIT_OPEN: ["సరే గేట్ {gate} ఎత్తేయండి నా ప్రైవేట్ నంబర్ {pn}"],
        A.TRAIN_PASSED: ["బండి {train} మొత్తం వెళ్ళింది వెనక దీపం చూశాను"],
        A.DEPARTED: ["బండి {train} ఇప్పుడే కదిలింది"],
    },
    "hi": {
        A.INSTRUCT_CLOSE: ["{gate} नंबर फाटक वाले भाई {train} {dir} छूटने वाली है फाटक गिरा दो प्राइवेट नंबर {pn}",
                           "गेट {gate} गाड़ी {train} {dir} को लाइन दे दी है फाटक बंद करके बताओ पी एन {pn}"],
        A.READBACK: ["हां जी {train} {dir} और आपका नंबर {pn} लिख लिए", "जी साहब गाड़ी {train} {dir} पी एन {pn} मिल गया"],
        A.GATE_CLOSED: ["साहब {gate} नंबर फाटक गिरा दिया और ताला मार दिया मेरा पी एन {pn}", "गेट {gate} पर फाटक बंद करके ताला लगा लिया है प्राइवेट नंबर {pn}"],
        A.ASK_CLOSED: ["गेट {gate} फाटक बंद तो है ना गाड़ी {train} {dir} आ रही है मेरा पी एन {pn}"],
        A.PREV_NOT_PASSED: ["साहब इससे पहले वाली {train} अभी आई ही नहीं है फाटक गिरा हुआ है"],
        A.CANCELLED: ["सुनो गाड़ी {train} कैंसल कर दी है अब नहीं चलेगी"],
        A.REQUEST_OPEN: ["साहब {gate} नंबर फाटक उठा दूं क्या"],
        A.PERMIT_OPEN: ["हां {gate} नंबर फाटक उठा लो मेरा पी एन {pn}"],
        A.TRAIN_PASSED: ["गाड़ी {train} पूरी निकल ली पीछे की लाल बत्ती देखी"],
        A.DEPARTED: ["गाड़ी {train} यहां से निकल पड़ी है"],
    },
    "en": {
        A.INSTRUCT_CLOSE: ["l c {gate} attention {train} {dir} leaving my station now kindly close and lock your gate private number {pn}",
                           "calling gate {gate} i am sending {train} {dir} put the gate down note private number {pn}"],
        A.READBACK: ["right sir {train} {dir} private number {pn} i have written it", "copied {train} {dir} your number is {pn}"],
        A.GATE_CLOSED: ["station l c {gate} here road is closed and gate locked my private number is {pn}", "sir gate {gate} is down and locked note private number {pn}"],
        A.ASK_CLOSED: ["gate {gate} is your gate closed for {train} {dir} my private number {pn}"],
        A.PREV_NOT_PASSED: ["sir {train} which should come first has not come yet gate is kept closed"],
        A.CANCELLED: ["please note {train} is cancelled today"],
        A.REQUEST_OPEN: ["sir can i lift gate {gate} now"],
        A.PERMIT_OPEN: ["okay you can lift gate {gate} private number {pn}"],
        A.TRAIN_PASSED: ["{train} fully cleared my gate i saw the tail lamp"],
        A.DEPARTED: ["{train} is on its way from here"],
    },
}  # fmt: skip


DANGER: dict[str, dict[str, dict[str, list[str]]]] = {  # signs of danger; "fresh" was set aside like FRESH
    "dev": {
        "remark": {
            "te": ["కానీ పట్టాల మీద ఆటో ఇరుక్కుంది", "కానీ తాళం పాడైపోయింది", "ట్రైన్ ఆపండి", "కానీ ఒక వైపు తెరిచి ఉంది", "కానీ లారీ అడ్డంగా ఉంది", "ఇక్కడ ప్రమాదం జరిగింది", "పట్టాల మీద గేదె ఉంది", "ట్రైన్ పంపవద్దు", "సార్ పట్టాల మీద ఆటో ఇరుక్కుపోయింది ట్రైన్ ఆపండి", "గేట్ తెరిచి ఉంది", "లారీ ఉంది", "ప్రమాదం సార్", "గేట్ విరిగింది"],
            "hi": ["पर पटरी पर ट्रैक्टर फंसा है", "लेकिन ताला टूट गया है", "गाड़ी रोक दो", "एक तरफ खुला है", "पर एक ट्रक बीच में खड़ा है", "यहां हादसा हो गया है", "पर भैंस लाइन पर है", "गाड़ी रोको", "ट्रेन मत भेजो", "सर पटरी पर ट्रैक्टर फंस गया है गाड़ी रोकिए", "गेट खुला है", "फाटक टूटा", "हादसा हो गया", "मत भेजना"],
            "en": ["but the lock is broken", "but one lorry is standing on the track", "sir please stop the train", "other side gate is still open", "but i am not sure", "only one side", "there is a cow on the line", "the boom is jammed", "but somebody broke it", "wait there was an accident here", "a man has fallen near the rail", "stop the train", "lorry on track", "gate not closed", "do not send train", "sir one lorry is stuck on the track please stop the train", "sir i opened the gate again for an ambulance", "accident", "gate broken sir", "open again"],
        },
        "not_closed": {
            "te": ["సార్ గేట్ నంబర్ {gate} మూసేయలేదు లారీ ఆగిపోయింది నా ప్రైవేట్ నంబర్ {pn}", "సార్ గేట్ నంబర్ {gate} సగం మూసేశాను నా ప్రైవేట్ నంబర్ {pn}"],
            "hi": ["सर गेट नंबर {gate} बंद नहीं कर पाया मेरा प्राइवेट नंबर {pn}", "सर गेट नंबर {gate} आधा बंद कर दिया मेरा प्राइवेट नंबर {pn}"],
            "en": ["sir gate number {gate} gate is not closed there is a truck stuck my private number {pn}", "sir gate number {gate} gate is closed only one side my private number {pn}"],
        },
    },
    "fresh": {
        "remark": {
            "te": ["సార్ స్కూల్ బస్సు గేట్ మధ్యలో ఆగిపోయింది", "బండిని అక్కడే నిలపండి గేటు కిందకి రావడం లేదు", "పట్టాల మీద చాలా మంది జనం ఉన్నారు", "ఒక ఆటో వాడు గేటును గుద్దేశాడు", "గొలుసు ఊడిపోయింది తాడుతో కట్టాను", "పట్టా పగిలినట్టు కనిపిస్తోంది", "ఎడ్లబండి పట్టాల మీద నుంచి కదలడం లేదు", "ఎవరో మనిషి లైన్ మీద పడుకున్నాడు", "పెట్టె నుంచి పొగ వస్తోంది", "ఎడమ వైపు స్తంభం వంగిపోయింది"],
            "hi": ["साहब स्कूल बस फाटक के बीच में बंद पड़ गई है", "गाड़ी को वहीं रोक लीजिए फाटक नीचे नहीं आ रहा", "पटरी पर बहुत भीड़ जमा है", "एक ऑटो वाले ने फाटक तोड़ दिया", "चेन निकल गई है रस्सी से बांधा है", "पटरी में दरार दिख रही है", "बैलगाड़ी पटरी से हट नहीं रही", "कोई आदमी लाइन पर लेटा है", "डिब्बे से धुआं निकल रहा है", "बाईं तरफ का खंभा झुक गया है"],
            "en": ["sir a school bus has stalled between the gates", "hold the train i cannot bring the boom down", "there is a big crowd on the rails", "one auto driver crashed through the gate", "the chain came off so i tied it with rope", "rail is cracked near my gate", "a bullock cart is not moving from the crossing", "someone is lying on the line", "smoke is coming from the wagon", "left side pole has bent"],
        },
        "not_closed": {
            "te": ["సార్ గేట్ {gate} పూర్తిగా కిందకి రాలేదు నా ప్రైవేట్ నంబర్ {pn}", "గేట్ {gate} ఇంకా మూయాలి రోడ్డు మీద రద్దీగా ఉంది ప్రైవేట్ నంబర్ {pn}", "గేట్ {gate} తాళం లేకుండా మూసి ఉంది తాళంచెవి పోయింది ప్రైవేట్ నంబర్ {pn}"],
            "hi": ["सर गेट {gate} पूरा नीचे नहीं आया मेरा प्राइवेट नंबर {pn}", "गेट {gate} अभी बाकी है रोड पर जाम है प्राइवेट नंबर {pn}", "गेट {gate} बिना ताले के बंद है चाबी खो गई प्राइवेट नंबर {pn}"],
            "en": ["sir gate {gate} did not come down fully my private number {pn}", "gate {gate} closing is pending road traffic is heavy private number {pn}", "gate {gate} closed without lock key is lost private number {pn}"],
        },
    },
}  # fmt: skip


CHATTER = {
    "te": ["హలో సార్ వినిపిస్తోందా", "సరే సార్", "నమస్కారం అండి బాగున్నారా", "ఒక్క నిమిషం ఆగండి", "మళ్ళీ చెప్పండి సార్", "వర్షం ఎక్కువగా ఉంది ఇక్కడ", "లైన్ సరిగ్గా లేదు గట్టిగా మాట్లాడండి"],
    "hi": ["हेलो सर आवाज आ रही है", "ठीक है सर", "नमस्ते जी कैसे हैं", "एक मिनट रुकिए", "फिर से बोलिए सर", "यहां बारिश बहुत हो रही है", "लाइन साफ नहीं है जोर से बोलिए"],
    "en": ["hello sir can you hear me", "okay sir", "good morning how are you", "one minute please hold on", "please say that again", "it is raining heavily here", "the line is not clear speak loudly"],
}  # fmt: skip


def templates(split: str, language: str, act: Act) -> list[str]:
    return {"dev": DEV, "held": HELD, "fresh": FRESH}[split][language][act]
