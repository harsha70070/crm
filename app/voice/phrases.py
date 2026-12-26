"""Multilingual phrase bank (English, Hindi, Telugu, Kannada).

Used for: default opening lines, and the offline mock agent that powers demo mode.
Hindi lines avoid gendered first-person verbs so they fit male and female personas.
Have a native speaker review these before going live - tone matters on sales calls.
"""
from __future__ import annotations

import re

P: dict[str, dict[str, str]] = {
    "opening": {
        "en": "Hello{name_part}, this is {persona}, an AI assistant calling from {company}. {pitch_en} "
              "Is this a good time to talk for two minutes? You can also speak in Hindi, Telugu, Kannada or Tamil.",
        "hi": "नमस्ते{name_part}, मेरा नाम {persona} है, मैं {company} से एक AI असिस्टेंट हूँ। {pitch_hi} "
              "क्या अभी दो मिनट बात करने का सही समय है?",
        "te": "నమస్తే{name_part}, నా పేరు {persona}, నేను {company} నుండి AI అసిస్టెంట్‌ని. {pitch_te} "
              "ఇప్పుడు రెండు నిమిషాలు మాట్లాడవచ్చా?",
        "kn": "ನಮಸ್ಕಾರ{name_part}, ನನ್ನ ಹೆಸರು {persona}, ನಾನು {company} ಕಡೆಯಿಂದ AI ಸಹಾಯಕ. {pitch_kn} "
              "ಈಗ ಎರಡು ನಿಮಿಷ ಮಾತನಾಡಬಹುದಾ?",
        "ta": "வணக்கம்{name_part}, என் பெயர் {persona}, நான் {company} சார்பா பேசுற AI உதவியாளர். {pitch_ta} "
              "இப்போ ஒரு ரெண்டு நிமிஷம் பேசலாமா?",
    },
    "pitch": {
        "en": "We help businesses like yours get more customers.",
        "hi": "हम आप जैसे बिज़नेस को ज़्यादा ग्राहक पाने में मदद करते हैं।",
        "te": "మీలాంటి వ్యాపారాలకు ఎక్కువ కస్టమర్లను పొందడంలో మేము సహాయం చేస్తాము.",
        "kn": "ನಿಮ್ಮಂತಹ ವ್ಯಾಪಾರಗಳಿಗೆ ಹೆಚ್ಚು ಗ್ರಾಹಕರನ್ನು ಪಡೆಯಲು ನಾವು ಸಹಾಯ ಮಾಡುತ್ತೇವೆ.",
        "ta": "உங்களை மாதிரி பிசினஸ்களுக்கு அதிக கஸ்டமர்களை கொண்டுவர நாங்க உதவுறோம்.",
    },
    "ask_business": {
        "en": "Great! To start, what kind of business do you run?",
        "hi": "बहुत बढ़िया! शुरुआत के लिए, आप किस तरह का बिज़नेस करते हैं?",
        "te": "చాలా బాగుంది! ముందుగా, మీరు ఏ రకమైన వ్యాపారం చేస్తున్నారు?",
        "kn": "ತುಂಬಾ ಒಳ್ಳೆಯದು! ಮೊದಲಿಗೆ, ನೀವು ಯಾವ ರೀತಿಯ ವ್ಯಾಪಾರ ಮಾಡುತ್ತೀರಿ?",
    },
    "ask_city": {
        "en": "Nice. And which city is your business in?",
        "hi": "अच्छा। और आपका बिज़नेस किस शहर में है?",
        "te": "బాగుంది. మీ వ్యాపారం ఏ నగరంలో ఉంది?",
        "kn": "ಚೆನ್ನಾಗಿದೆ. ನಿಮ್ಮ ವ್ಯಾಪಾರ ಯಾವ ಊರಿನಲ್ಲಿದೆ?",
    },
    "ask_need": {
        "en": "What would help you most right now: getting more customers, or managing the ones you have?",
        "hi": "अभी आपकी सबसे बड़ी ज़रूरत क्या है: ज़्यादा ग्राहक लाना, या मौजूदा ग्राहकों को संभालना?",
        "te": "ప్రస్తుతం మీకు ఎక్కువ అవసరం ఏమిటి: కొత్త కస్టమర్లను పొందడమా, లేదా ఉన్న కస్టమర్లను మేనేజ్ చేయడమా?",
        "kn": "ಈಗ ನಿಮಗೆ ಹೆಚ್ಚು ಅಗತ್ಯವಿರುವುದು ಏನು: ಹೊಸ ಗ್ರಾಹಕರನ್ನು ಪಡೆಯುವುದೇ, ಅಥವಾ ಇರುವ ಗ್ರಾಹಕರನ್ನು ನಿರ್ವಹಿಸುವುದೇ?",
    },
    "ask_budget": {
        "en": "Understood. Roughly what monthly budget do you have in mind for this?",
        "hi": "जी, समझ में आया। इसके लिए आपका महीने का बजट लगभग कितना है?",
        "te": "అర్థమైంది. దీని కోసం నెలకు సుమారు ఎంత బడ్జెట్ అనుకుంటున్నారు?",
        "kn": "ಅರ್ಥವಾಯಿತು. ಇದಕ್ಕೆ ತಿಂಗಳಿಗೆ ಸುಮಾರು ಎಷ್ಟು ಬಜೆಟ್ ಅಂದುಕೊಂಡಿದ್ದೀರಿ?",
    },
    "ask_timeline": {
        "en": "And how soon are you looking to get started?",
        "hi": "और आप कब तक शुरू करना चाहेंगे?",
        "te": "ఎప్పటిలోగా మొదలుపెట్టాలని అనుకుంటున్నారు?",
        "kn": "ಯಾವಾಗಿನಿಂದ ಶುರು ಮಾಡಬೇಕು ಅಂತ ಅಂದುಕೊಂಡಿದ್ದೀರಿ?",
    },
    "propose_demo": {
        "en": "That sounds like a great fit. Shall I book a free 15-minute demo with our specialist? "
              "Which day and time works for you?",
        "hi": "यह आपके लिए बिल्कुल सही रहेगा। क्या मैं हमारे एक्सपर्ट के साथ 15 मिनट का फ्री डेमो बुक कर दूँ? "
              "आपके लिए कौन सा दिन और समय ठीक रहेगा?",
        "te": "ఇది మీకు బాగా సరిపోతుంది. మా నిపుణుడితో 15 నిమిషాల ఉచిత డెమో బుక్ చేయమంటారా? "
              "మీకు ఏ రోజు, ఏ సమయం వీలవుతుంది?",
        "kn": "ಇದು ನಿಮಗೆ ಚೆನ್ನಾಗಿ ಹೊಂದುತ್ತದೆ. ನಮ್ಮ ತಜ್ಞರ ಜೊತೆ 15 ನಿಮಿಷದ ಉಚಿತ ಡೆಮೊ ಬುಕ್ ಮಾಡಲೇ? "
              "ನಿಮಗೆ ಯಾವ ದಿನ, ಯಾವ ಸಮಯ ಆಗುತ್ತದೆ?",
    },
    "ask_demo_time": {
        "en": "Sure. Which day and time would suit you best?",
        "hi": "ज़रूर। आपके लिए कौन सा दिन और समय सबसे अच्छा रहेगा?",
        "te": "తప్పకుండా. మీకు ఏ రోజు, ఏ సమయం బాగుంటుంది?",
        "kn": "ಖಂಡಿತ. ನಿಮಗೆ ಯಾವ ದಿನ, ಯಾವ ಸಮಯ ಸರಿ ಹೋಗುತ್ತದೆ?",
    },
    "confirm_demo": {
        "en": "Done! Your demo is booked for {when}. You'll get a confirmation shortly. Thank you, have a great day!",
        "hi": "हो गया! आपका डेमो {when} के लिए बुक है। जल्द ही आपको कन्फर्मेशन मिल जाएगा। धन्यवाद, आपका दिन शुभ हो!",
        "te": "అయిపోయింది! మీ డెమో {when} కి బుక్ అయింది. త్వరలో కన్ఫర్మేషన్ వస్తుంది. ధన్యవాదాలు, శుభదినం!",
        "kn": "ಆಯ್ತು! ನಿಮ್ಮ ಡೆಮೊ {when} ಗೆ ಬುಕ್ ಆಗಿದೆ. ಶೀಘ್ರದಲ್ಲೇ ದೃಢೀಕರಣ ಬರುತ್ತದೆ. ಧನ್ಯವಾದಗಳು, ಶುಭ ದಿನ!",
    },
    "ask_callback_time": {
        "en": "No problem at all. When would be a better time to call you back?",
        "hi": "कोई बात नहीं। आपको दोबारा कॉल करने के लिए कौन सा समय ठीक रहेगा?",
        "te": "పర్వాలేదు అండి. మళ్ళీ ఎప్పుడు కాల్ చేస్తే మీకు వీలవుతుంది?",
        "kn": "ಪರವಾಗಿಲ್ಲ. ಮತ್ತೆ ಯಾವಾಗ ಕಾಲ್ ಮಾಡಿದರೆ ನಿಮಗೆ ಅನುಕೂಲ?",
    },
    "confirm_callback": {
        "en": "Sure, we'll call you back {when}. Thank you!",
        "hi": "ठीक है, हम आपको {when} दोबारा कॉल करेंगे। धन्यवाद!",
        "te": "సరే, మేము మీకు {when} మళ్ళీ కాల్ చేస్తాము. ధన్యవాదాలు!",
        "kn": "ಸರಿ, ನಾವು ನಿಮಗೆ {when} ಮತ್ತೆ ಕಾಲ್ ಮಾಡುತ್ತೇವೆ. ಧನ್ಯವಾದಗಳು!",
    },
    "not_interested": {
        "en": "I understand, thank you for your time. If anything changes, we're just a call away. Have a nice day!",
        "hi": "कोई बात नहीं, आपके समय के लिए धन्यवाद। कभी ज़रूरत हो तो हमें ज़रूर याद कीजिए। आपका दिन शुभ हो!",
        "te": "అర్థమైంది అండి, మీ సమయానికి ధన్యవాదాలు. ఎప్పుడైనా అవసరమైతే మమ్మల్ని సంప్రదించండి. శుభదినం!",
        "kn": "ಅರ್ಥವಾಯಿತು, ನಿಮ್ಮ ಸಮಯಕ್ಕೆ ಧನ್ಯವಾದಗಳು. ಯಾವಾಗಲಾದರೂ ಅಗತ್ಯವಿದ್ದರೆ ನಮ್ಮನ್ನು ಸಂಪರ್ಕಿಸಿ. ಶುಭ ದಿನ!",
        "ta": "புரியுது, உங்க நேரத்துக்கு நன்றி. ஏதாவது தேவைன்னா, ஒரு கால் பண்ணுங்க. நல்ல நாளா இருக்கட்டும்!",
    },
    "opt_out": {
        "en": "Understood. I've removed your number and you won't get calls from us again. Sorry for the trouble.",
        "hi": "ठीक है। आपका नंबर हटा दिया गया है, अब आपको हमारी तरफ़ से कॉल नहीं आएगी। असुविधा के लिए खेद है।",
        "te": "సరే అండి. మీ నంబర్ తొలగించాము, ఇకపై మా నుండి కాల్స్ రావు. ఇబ్బందికి క్షమించండి.",
        "kn": "ಸರಿ. ನಿಮ್ಮ ನಂಬರ್ ತೆಗೆದುಹಾಕಿದ್ದೇವೆ, ಇನ್ನು ಮುಂದೆ ನಮ್ಮಿಂದ ಕಾಲ್ ಬರುವುದಿಲ್ಲ. ತೊಂದರೆಗೆ ಕ್ಷಮಿಸಿ.",
        "ta": "புரியுது. உங்க நம்பரை நீக்கிட்டோம், இனிமே எங்ககிட்ட இருந்து கால் வராது. சிரமத்துக்கு மன்னிக்கணும்.",
    },
    "is_ai": {
        "en": "Yes, I'm an AI assistant calling on behalf of {company}. If you prefer, I can connect you to a person on our team.",
        "hi": "जी हाँ, मैं {company} की ओर से एक AI असिस्टेंट हूँ। आप चाहें तो आपको हमारी टीम के किसी सदस्य से जोड़ा जा सकता है।",
        "te": "అవును, నేను {company} తరఫున మాట్లాడుతున్న AI అసిస్టెంట్‌ని. మీకు కావాలంటే మా టీమ్‌లోని వ్యక్తితో కనెక్ట్ చేయగలను.",
        "kn": "ಹೌದು, ನಾನು {company} ಪರವಾಗಿ ಮಾತನಾಡುತ್ತಿರುವ AI ಸಹಾಯಕ. ನಿಮಗೆ ಬೇಕಾದರೆ ನಮ್ಮ ತಂಡದ ವ್ಯಕ್ತಿಯ ಜೊತೆ ಸಂಪರ್ಕಿಸಬಹುದು.",
        "ta": "ஆமா, நான் {company} சார்பா பேசுற AI உதவியாளர். வேணும்னா, எங்க டீம்ல ஒருத்தர்கிட்ட இணைக்கிறேன்.",
    },
    "transfer": {
        "en": "Of course, connecting you to a member of our team now. Please hold.",
        "hi": "ज़रूर, आपको अभी हमारी टीम से जोड़ा जा रहा है। कृपया लाइन पर बने रहिए।",
        "te": "తప్పకుండా, మిమ్మల్ని ఇప్పుడే మా టీమ్‌కి కనెక్ట్ చేస్తున్నాను. దయచేసి లైన్‌లో ఉండండి.",
        "kn": "ಖಂಡಿತ, ನಿಮ್ಮನ್ನು ಈಗಲೇ ನಮ್ಮ ತಂಡಕ್ಕೆ ಸಂಪರ್ಕಿಸುತ್ತಿದ್ದೇನೆ. ದಯವಿಟ್ಟು ಲೈನ್‌ನಲ್ಲಿರಿ.",
        "ta": "கண்டிப்பா, இப்போவே எங்க டீம்ல ஒருத்தர்கிட்ட இணைக்கிறேன். கொஞ்சம் லைன்ல இருங்க.",
    },
    "price": {
        "en": "Our plans are affordable and depend on your needs; our specialist will share exact pricing in a quick demo.",
        "hi": "हमारे प्लान किफ़ायती हैं और आपकी ज़रूरत के हिसाब से तय होते हैं। सही कीमत हमारे एक्सपर्ट डेमो में बता देंगे।",
        "te": "మా ప్లాన్లు తక్కువ ధరలో ఉంటాయి, మీ అవసరాన్ని బట్టి మారుతాయి. సరైన ధర మా నిపుణుడు డెమోలో చెబుతారు.",
        "kn": "ನಮ್ಮ ಪ್ಲಾನ್‌ಗಳು ಕಡಿಮೆ ಬೆಲೆಯಲ್ಲಿವೆ, ನಿಮ್ಮ ಅಗತ್ಯಕ್ಕೆ ತಕ್ಕಂತೆ ಬದಲಾಗುತ್ತವೆ. ಸರಿಯಾದ ಬೆಲೆಯನ್ನು ನಮ್ಮ ತಜ್ಞರು ಡೆಮೊದಲ್ಲಿ ತಿಳಿಸುತ್ತಾರೆ.",
    },
    "voicemail": {
        "en": "Hello, this is {persona}, an AI assistant from {company}. We'll try you again later. Thank you!",
        "hi": "नमस्ते, मैं {company} से AI असिस्टेंट {persona} हूँ। हम आपको बाद में फिर कॉल करेंगे। धन्यवाद!",
        "te": "నమస్తే, నేను {company} నుండి AI అసిస్టెంట్ {persona}. మేము మీకు తర్వాత మళ్ళీ కాల్ చేస్తాము. ధన్యవాదాలు!",
        "kn": "ನಮಸ್ಕಾರ, ನಾನು {company} ಕಡೆಯಿಂದ AI ಸಹಾಯಕ {persona}. ನಾವು ನಿಮಗೆ ನಂತರ ಮತ್ತೆ ಕಾಲ್ ಮಾಡುತ್ತೇವೆ. ಧನ್ಯವಾದಗಳು!",
        "ta": "வணக்கம், நான் {persona}, {company} சார்பா பேசுற AI உதவியாளர். அப்புறம் திரும்ப கூப்பிடுறோம். நன்றி!",
    },
    "didnt_catch": {
        "en": "Sorry, I didn't quite catch that. Could you say it again?",
        "hi": "माफ़ कीजिए, आवाज़ ठीक से नहीं आई। क्या आप दोबारा बता सकते हैं?",
        "te": "క్షమించండి, సరిగ్గా వినిపించలేదు. మళ్ళీ చెప్పగలరా?",
        "kn": "ಕ್ಷಮಿಸಿ, ಸರಿಯಾಗಿ ಕೇಳಿಸಲಿಲ್ಲ. ಮತ್ತೊಮ್ಮೆ ಹೇಳುತ್ತೀರಾ?",
        "ta": "மன்னிக்கணும், சரியா கேக்கல. இன்னொரு தடவை சொல்றீங்களா?",
    },
    "tech_problem": {
        "en": "Sorry, I'm having a technical problem. Our team will call you back shortly.",
        "hi": "माफ़ कीजिए, कुछ तकनीकी दिक्कत है। हमारी टीम आपको जल्दी कॉल करेगी।",
        "te": "క్షమించండి, చిన్న టెక్నికల్ సమస్య వచ్చింది. మా టీమ్ మీకు త్వరలో కాల్ చేస్తుంది.",
        "kn": "ಕ್ಷಮಿಸಿ, ಸ್ವಲ್ಪ ತಾಂತ್ರಿಕ ತೊಂದರೆ ಆಗಿದೆ. ನಮ್ಮ ತಂಡ ನಿಮಗೆ ಬೇಗ ಕಾಲ್ ಮಾಡುತ್ತೆ.",
        "ta": "மன்னிக்கணும், ஒரு சின்ன டெக்னிக்கல் பிரச்சனை. எங்க டீம் உங்களுக்கு சீக்கிரம் கால் பண்ணுவாங்க.",
    },
    "transfer_now": {
        "en": "Sure, I'll connect you to my colleague now. Please stay on the line.",
        "hi": "ज़रूर, मैं अभी आपको अपने colleague से जोड़ रही हूँ। कृपया line पर बने रहिए।",
        "te": "తప్పకుండా, ఇప్పుడే మా colleague కి కనెక్ట్ చేస్తాను. Line లో ఉండండి.",
        "kn": "ಖಂಡಿತ, ಈಗಲೇ ನಮ್ಮ colleague ಗೆ connect ಮಾಡ್ತೀನಿ. Line ಅಲ್ಲೇ ಇರಿ.",
        "ta": "கண்டிப்பா, இப்போவே எங்க colleague-க்கு connect பண்றேன். Line-ல இருங்க.",
    },
    "person_callback": {
        "en": "I'm really sorry about that. A person from our team will call you back shortly.",
        "hi": "मुझे सच में माफ़ कीजिए। हमारी टीम से कोई आपको जल्दी कॉल करेगा।",
        "te": "నిజంగా క్షమించండి. మా team నుండి ఒకరు మీకు త్వరలో కాల్ చేస్తారు.",
        "kn": "ನಿಜವಾಗ್ಲೂ ಕ್ಷಮಿಸಿ. ನಮ್ಮ team ಇಂದ ಒಬ್ಬರು ನಿಮಗೆ ಬೇಗ ಕಾಲ್ ಮಾಡ್ತಾರೆ.",
        "ta": "ரொம்ப மன்னிக்கணும். எங்க team-ல இருந்து ஒருத்தர் சீக்கிரம் உங்களுக்கு கால் பண்ணுவாங்க.",
    },
    "offer_switch": {
        "en": "Shall we continue in English?",
        "hi": "क्या हम हिंदी में बात करें?",
        "te": "తెలుగులో మాట్లాడదామా?",
        "kn": "ಕನ್ನಡದಲ್ಲಿ ಮಾತಾಡೋಣವಾ?",
        "ta": "தமிழ்ல பேசலாமா?",
    },
    "i_hear_you": {
        "en": "Yes, I can hear you.",
        "hi": "हाँ, मुझे आपकी आवाज़ आ रही है।",
        "te": "ఆ, వినిపిస్తోంది అండి.",
        "kn": "ಹಾ, ಕೇಳಿಸ್ತಿದೆ.",
        "ta": "ஆமா, கேக்குது.",
    },
    "take_your_time": {
        "en": "No rush, take your time.",
        "hi": "कोई जल्दी नहीं, आराम से सोचिए।",
        "te": "పర్వాలేదు, నెమ్మదిగా ఆలోచించండి.",
        "kn": "ಪರವಾಗಿಲ್ಲ, ನಿಧಾನವಾಗಿ ಯೋಚಿಸಿ.",
        "ta": "பரவாயில்ல, நிதானமா யோசிங்க.",
    },
    "sure_wait": {
        "en": "Sure, I'll wait.",
        "hi": "हाँ, ज़रूर, मैं रुकती हूँ।",
        "te": "సరే, నేను వెయిట్ చేస్తాను.",
        "kn": "ಸರಿ, ನಾನು ಕಾಯ್ತೀನಿ.",
        "ta": "சரி, நான் வெயிட் பண்றேன்.",
    },
    "ack": {
        "en": "Got it, thank you.",
        "hi": "जी, धन्यवाद।",
        "te": "సరే అండి, ధన్యవాదాలు.",
        "kn": "ಸರಿ, ಧನ್ಯವಾದಗಳು.",
        "ta": "சரி, நன்றி.",
    },
}

NAME_SUFFIX = {"en": "", "hi": " जी", "te": " గారు", "kn": " ಅವರೇ", "ta": ""}


def phrase(key: str, lang: str, **kw) -> str:
    table = P.get(key, {})
    text = table.get(lang) or table.get("en", "")
    try:
        text = text.format(**kw)
    except (KeyError, IndexError):
        pass
    return re.sub(r"(?<!\.)\.\.(?!\.)", ".", text)  # "Co.." -> "Co."


def default_opening(lang: str, persona: str, company: str, lead_name: str = "", pitch: str | None = None) -> str:
    first = (lead_name or "").split()[0] if lead_name else ""
    name_part = f" {first}{NAME_SUFFIX.get(lang, '')}" if first else ""
    pitches = {f"pitch_{l}": phrase("pitch", l) for l in ("en", "hi", "te", "kn", "ta")}
    if pitch and lang == "en":
        pitches["pitch_en"] = pitch
    return phrase("opening", lang, name_part=name_part, persona=persona, company=company, **pitches)
