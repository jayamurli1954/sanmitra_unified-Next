"""Kannada and South Indian festival rules, using the shared catalogue factory.

Dates checked against Bengaluru's 2026 and 2027 Kannada calendars. Rules are
astronomical and use Amanta months unless a solar rule is explicitly indicated.
"""


def regional_festivals(festival):
    return [
        festival("Soubhagya Gowri Vrata", masa="Chaitra", paksha="Shukla", tithi="Tritiya",
                 labels=("Soubhagya Gowri Vrata", "ಸೌಭಾಗ್ಯ ಗೌರಿ ವ್ರತ", "सौभाग्य गौरी व्रत")),
        festival("Yamuna Shashthi", masa="Chaitra", paksha="Shukla", tithi="Shashthi",
                 labels=("Yamuna Shashthi", "ಯಮುನಾ ಷಷ್ಠಿ", "यमुना षष्ठी")),
        festival("Swaminarayan Jayanti", masa="Chaitra", paksha="Shukla", tithi="Navami",
                 labels=("Swaminarayan Jayanti", "ಸ್ವಾಮಿನಾರಾಯಣ ಜಯಂತಿ", "स्वामिनारायण जयन्ती")),
        festival("Basava Jayanti", masa="Vaishakha", paksha="Shukla", tithi="Tritiya",
                 labels=("Basava Jayanti", "ಬಸವ ಜಯಂತಿ", "बसव जयन्ती")),
        festival("Parashurama Jayanti", masa="Vaishakha", paksha="Shukla", tithi="Tritiya", kala="pradosha",
                 labels=("Parashurama Jayanti", "ಪರಶುರಾಮ ಜಯಂತಿ", "परशुराम जयन्ती")),
        festival("Adi Shankaracharya Jayanti", masa="Vaishakha", paksha="Shukla", tithi="Panchami",
                 labels=("Adi Shankaracharya Jayanti", "ಆದಿ ಶಂಕರಾಚಾರ್ಯ ಜಯಂತಿ", "आदि शङ्कराचार्य जयन्ती")),
        festival("Ganga Saptami", masa="Vaishakha", paksha="Shukla", tithi="Saptami",
                 labels=("Ganga Saptami", "ಗಂಗಾ ಸಪ್ತಮಿ", "गङ्गा सप्तमी")),
        festival("Sita Navami", masa="Vaishakha", paksha="Shukla", tithi="Navami", kala="madhyahna",
                 labels=("Sita Navami", "ಸೀತಾ ನವಮಿ", "सीता नवमी")),
        festival("Narada Jayanti", masa="Vaishakha", paksha="Krishna", tithi="Pratipada",
                 labels=("Narada Jayanti", "ನಾರದ ಜಯಂತಿ", "नारद जयन्ती")),
        festival("Shani Jayanti", masa="Vaishakha", paksha="Krishna", tithi="Amavasya",
                 labels=("Shani Jayanti", "ಶನಿ ಜಯಂತಿ", "शनि जयन्ती")),
        festival("Vat Purnima Vrata", masa="Jyeshtha", paksha="Shukla", tithi="Purnima",
                 labels=("Vat Purnima Vrata", "ವಟ ಪೂರ್ಣಿಮಾ ವ್ರತ", "वट पूर्णिमा व्रत")),
        festival("Bheemana Amavasya", masa="Ashadha", paksha="Krishna", tithi="Amavasya", rule="bheemana_amavasya",
                 labels=("Bheemana Amavasya (Jyotirbheemeshwara Vrata)", "ಭೀಮನ ಅಮಾವಾಸ್ಯೆ", "भीम अमावस्या"),
                 suppress_generic=["Amavasya"]),
        festival("Garuda Panchami", masa="Shravana", paksha="Shukla", tithi="Panchami",
                 labels=("Garuda Panchami", "ಗರುಡ ಪಂಚಮಿ", "गरुड पञ्चमी")),
        festival("Hariyali Teej", masa="Shravana", paksha="Shukla", tithi="Tritiya",
                 labels=("Hariyali Teej", "ಹರಿಯಾಲಿ ತೀಜ್", "हरियाली तीज")),
        festival("Kajari Teej", masa="Shravana", paksha="Krishna", tithi="Tritiya",
                 labels=("Kajari Teej", "ಕಜರಿ ತೀಜ್", "कजरी तीज")),
        festival("Mangala Gowri Vrata", masa="Shravana", weekday="Tuesday", rule="month_weekday",
                 labels=("Mangala Gowri Vrata", "ಮಂಗಳ ಗೌರಿ ವ್ರತ", "मङ्गल गौरी व्रत")),
        festival("Raghavendra Swamy Aradhana", masa="Shravana", paksha="Krishna", tithi="Dwitiya",
                 labels=("Raghavendra Swamy Aradhana", "ಶ್ರೀ ರಾಘವೇಂದ್ರ ಸ್ವಾಮಿ ಆರಾಧನೆ", "श्री राघवेन्द्र स्वामी आराधना")),
        festival("Gayatri Jayanti", masa="Shravana", paksha="Shukla", tithi="Purnima",
                 labels=("Gayatri Jayanti", "ಗಾಯತ್ರಿ ಜಯಂತಿ", "गायत्री जयन्ती")),
        festival("Balarama Jayanti", masa="Bhadrapada", paksha="Shukla", tithi="Shashthi", kala="morning",
                 labels=("Balarama Jayanti", "ಬಲರಾಮ ಜಯಂತಿ", "बलराम जयन्ती")),
        festival("Radha Ashtami", masa="Bhadrapada", paksha="Shukla", tithi="Ashtami", kala="madhyahna_prefer_sunrise",
                 labels=("Radha Ashtami", "ರಾಧಾ ಅಷ್ಟಮಿ", "राधा अष्टमी")),
        festival("Vamana Jayanti", masa="Bhadrapada", paksha="Shukla", tithi="Dwadashi", kala="madhyahna",
                 labels=("Vamana Jayanti", "ವಾಮನ ಜಯಂತಿ", "वामन जयन्ती")),
        festival("Pitru Paksha Begins", masa="Bhadrapada", paksha="Krishna", tithi="Pratipada",
                 labels=("Pitru Paksha Begins", "ಪಿತೃಪಕ್ಷ ಆರಂಭ", "पितृपक्ष आरम्भ")),
        festival("Mahalaya Amavasya", masa="Bhadrapada", paksha="Krishna", tithi="Amavasya", kala="aparahna",
                 labels=("Mahalaya Amavasya (Sarva Pitru Amavasya)", "ಮಹಾಲಯ ಅಮಾವಾಸ್ಯೆ", "महालय अमावस्या"),
                 suppress_generic=["Amavasya"]),
        festival("Saraswati Avahana", masa="Ashvina", paksha="Shukla", rule="nakshatra_day",
                 nakshatra="Moola", nakshatra_mode="required", kala="madhyahna",
                 labels=("Saraswati Avahana", "ಸರಸ್ವತಿ ಆವಾಹನೆ", "सरस्वती आवाहन")),
        festival("Saraswati Puja", masa="Ashvina", paksha="Shukla", rule="nakshatra_day",
                 nakshatra="Purva Ashadha", nakshatra_mode="required", kala="madhyahna",
                 labels=("Saraswati Puja (Navaratri)", "ಸರಸ್ವತಿ ಪೂಜೆ", "सरस्वती पूजा")),
        festival("Valmiki Jayanti", masa="Ashvina", paksha="Shukla", tithi="Purnima",
                 labels=("Valmiki Jayanti", "ವಾಲ್ಮೀಕಿ ಜಯಂತಿ", "वाल्मीकि जयन्ती")),
        festival("Govatsa Dwadashi", masa="Ashvina", paksha="Krishna", tithi="Dwadashi", kala="pradosha",
                 labels=("Govatsa Dwadashi", "ಗೋವತ್ಸ ದ್ವಾದಶಿ", "गोवत्स द्वादशी")),
        festival("Ahoi Ashtami", masa="Ashvina", paksha="Krishna", tithi="Ashtami", kala="pradosha",
                 labels=("Ahoi Ashtami", "ಅಹೋಯಿ ಅಷ್ಟಮಿ", "अहोई अष्टमी")),
        festival("Kali Chaudas", masa="Ashvina", paksha="Krishna", tithi="Chaturdashi", kala="nishita",
                 labels=("Kali Chaudas", "ಕಾಳಿ ಚೌದಸ್", "काली चौदस")),
        festival("Nagula Chavithi", masa="Kartika", paksha="Shukla", tithi="Chaturthi",
                 labels=("Nagula Chavithi", "ನಾಗುಲ ಚವಿತಿ", "नाग चतुर्थी")),
        festival("Skanda Shashthi", masa="Kartika", paksha="Shukla", tithi="Shashthi",
                 labels=("Skanda Shashthi", "ಸ್ಕಂದ ಷಷ್ಠಿ", "स्कन्द षष्ठी")),
        festival("Chhath Puja", masa="Kartika", paksha="Shukla", tithi="Shashthi", kala="pradosha",
                 labels=("Chhath Puja", "ಛಠ್ ಪೂಜೆ", "छठ पूजा")),
        festival("Kansa Vadh", masa="Kartika", paksha="Shukla", tithi="Dashami",
                 labels=("Kansa Vadh", "ಕಂಸ ವಧೆ", "कंस वध")),
        festival("Karthigai Deepam", rule="solar_nakshatra:7", nakshatra="Krittika", nakshatra_mode="required", kala="pradosha",
                 labels=("Karthigai Deepam", "ಕಾರ್ತಿಕ ದೀಪೋತ್ಸವ", "कार्त्तिक दीपम्")),
        festival("Thai Poosam", rule="solar_nakshatra:9", nakshatra="Pushya", nakshatra_mode="required", kala="madhyahna",
                 labels=("Thai Poosam", "ತೈ ಪೂಸಂ", "तै पूसम्")),
        festival("Panguni Uthiram", rule="solar_nakshatra:11", nakshatra="Uttara Phalguni", nakshatra_mode="required", kala="madhyahna",
                 labels=("Panguni Uthiram", "ಪಂಗುನಿ ಉತ್ತಿರಂ", "पङ्गुनि उत्तिरम्")),
        festival("Arudra Darshan", rule="solar_nakshatra:8", nakshatra="Ardra", nakshatra_mode="required", kala="sunrise",
                 labels=("Arudra Darshan", "ಆರುದ್ರ ದರ್ಶನ", "आर्द्रा दर्शनम्")),
        festival("Ramanuja Jayanti", rule="solar_nakshatra:0", nakshatra="Ardra", nakshatra_mode="required", kala="sunrise",
                 labels=("Ramanuja Jayanti", "ರಾಮಾನುಜ ಜಯಂತಿ", "रामानुज जयन्ती")),
        festival("Kalabhairava Jayanti", masa="Kartika", paksha="Krishna", tithi="Ashtami", kala="nishita",
                 labels=("Kalabhairava Jayanti", "ಕಾಲಭೈರವ ಜಯಂತಿ", "कालभैरव जयन्ती")),
        festival("Kanakadasa Jayanti", masa="Kartika", paksha="Krishna", tithi="Tritiya",
                 labels=("Kanakadasa Jayanti", "ಕನಕದಾಸ ಜಯಂತಿ", "कनकदास जयन्ती")),
        festival("Madhva Navami", masa="Magha", paksha="Shukla", tithi="Navami",
                 labels=("Madhva Navami", "ಮಧ್ವ ನವಮಿ", "मध्व नवमी")),
        festival("Mauni Amavasya", masa="Pausha", paksha="Krishna", tithi="Amavasya",
                 labels=("Mauni Amavasya", "ಮೌನಿ ಅಮಾವಾಸ್ಯೆ", "मौनी अमावस्या"), suppress_generic=["Amavasya"]),
        festival("Sheetala Ashtami", masa="Phalguni", paksha="Krishna", tithi="Ashtami",
                 labels=("Sheetala Ashtami", "ಶೀತಲಾ ಅಷ್ಟಮಿ", "शीतला अष्टमी")),
        festival("Vivaha Panchami", masa="Margashirsha", paksha="Shukla", tithi="Panchami",
                 labels=("Vivaha Panchami", "ವಿವಾಹ ಪಂಚಮಿ", "विवाह पञ्चमी")),
        festival("Subrahmanya Shashthi", masa="Margashirsha", paksha="Shukla", tithi="Shashthi",
                 labels=("Subrahmanya Shashthi (Champa Shashthi)", "ಸುಬ್ರಹ್ಮಣ್ಯ ಷಷ್ಠಿ", "सुब्रह्मण्य षष्ठी")),
        festival("Hanumad Vrata", masa="Margashirsha", paksha="Shukla", tithi="Trayodashi",
                 labels=("Hanumad Vrata (Karnataka Hanuman Jayanti)", "ಹನುಮದ್ ವ್ರತ (ಹನುಮ ಜಯಂತಿ)", "हनुमद् व्रत")),
        festival("Vaikuntha Ekadashi", rule="vaikuntha", tithi="Ekadashi", paksha="Shukla",
                 labels=("Vaikuntha Ekadashi / Mukkoti Ekadashi", "ವೈಕುಂಠ ಏಕಾದಶಿ", "वैकुण्ठ एकादशी"),
                 suppress_generic=["Ekadashi"]),
        festival("Padmini Ekadashi", rule="adhika_ekadashi", tithi="Ekadashi", paksha="Shukla",
                 labels=("Padmini Ekadashi", "ಪದ್ಮಿನಿ ಏಕಾದಶಿ", "पद्मिनी एकादशी"), suppress_generic=["Ekadashi"]),
        festival("Parama Ekadashi", rule="adhika_ekadashi", tithi="Ekadashi", paksha="Krishna",
                 labels=("Parama Ekadashi", "ಪರಮಾ ಏಕಾದಶಿ", "परमा एकादशी"), suppress_generic=["Ekadashi"]),
        festival("Pongal", rule="makar_sankranti",
                 labels=("Thai Pongal", "ಪೊಂಗಲ್", "पोंगल्")),
        festival("Bhogi", rule="bhogi",
                 labels=("Bhogi", "ಭೋಗಿ", "भोगी")),
        festival("Mattu Pongal / Kanuma", rule="mattu_pongal",
                 labels=("Mattu Pongal / Kanuma", "ಮಾಟ್ಟು ಪೊಂಗಲ್ / ಕನುಮ", "माट्टु पोंगल् / कनुमा")),
        festival("Vishu", rule="vishu",
                 labels=("Vishu", "ವಿಷು", "विषु")),
        festival("Vishwakarma Puja", rule="sankranti:5",
                 labels=("Vishwakarma Puja", "ವಿಶ್ವಕರ್ಮ ಪೂಜೆ", "विश्वकर्मा पूजा")),
    ]


def solar_ingresses(festival):
    # Makara and Mesha are already in the established catalogue.
    signs = [
        (1, "Vrishabha", "ವೃಷಭ", "वृषभ"), (2, "Mithuna", "ಮಿಥುನ", "मिथुन"),
        (3, "Karka", "ಕರ್ಕ", "कर्क"), (4, "Simha", "ಸಿಂಹ", "सिंह"),
        (5, "Kanya", "ಕನ್ಯಾ", "कन्या"), (6, "Tula", "ತುಲಾ", "तुला"),
        (7, "Vrishchika", "ವೃಶ್ಚಿಕ", "वृश्चिक"), (8, "Dhanu", "ಧನು", "धनु"),
        (10, "Kumbha", "ಕುಂಭ", "कुम्भ"), (11, "Meena", "ಮೀನ", "मीन"),
    ]
    return [festival(f"{name} Sankranti", rule=f"sankranti:{sign}",
                     labels=(f"{name} Sankranti", f"{kn} ಸಂಕ್ರಾಂತಿ", f"{sa} सङ्क्रान्ति"))
            for sign, name, kn, sa in signs]


def named_ekadashis(festival):
    # The three already defined in the primary catalogue retain their identities.
    rows = [
        ("Chaitra", "Shukla", "Kamada", "ಕಾಮದಾ", "कामदा"),
        ("Chaitra", "Krishna", "Varuthini", "ವರೂಥಿನಿ", "वरूथिनी"),
        ("Vaishakha", "Shukla", "Mohini", "ಮೋಹಿನಿ", "मोहिनी"),
        ("Vaishakha", "Krishna", "Apara", "ಅಪರಾ", "अपरा"),
        ("Jyeshtha", "Shukla", "Nirjala", "ನಿರ್ಜಲಾ", "निर्जला"),
        ("Jyeshtha", "Krishna", "Yogini", "ಯೋಗಿನಿ", "योगिनी"),
        ("Ashadha", "Krishna", "Kamika", "ಕಾಮಿಕಾ", "कामिका"),
        ("Shravana", "Shukla", "Shravana Putrada", "ಶ್ರಾವಣ ಪುತ್ರದಾ", "श्रावण पुत्रदा"),
        ("Shravana", "Krishna", "Aja", "ಅಜಾ", "अजा"),
        ("Bhadrapada", "Shukla", "Parivartini", "ಪರಿವರ್ತಿನಿ", "परिवर्तिनी"),
        ("Bhadrapada", "Krishna", "Indira", "ಇಂದಿರಾ", "इन्दिरा"),
        ("Ashvina", "Shukla", "Papankusha", "ಪಾಪಾಂಕುಶಾ", "पापाङ्कुशा"),
        ("Ashvina", "Krishna", "Rama", "ರಮಾ", "रमा"),
        ("Kartika", "Shukla", "Devutthana", "ದೇವುತ್ಥಾನ", "देवोत्थान"),
        ("Kartika", "Krishna", "Utpanna", "ಉತ್ಪನ್ನಾ", "उत्पन्ना"),
        ("Margashirsha", "Shukla", "Mokshada", "ಮೋಕ್ಷದಾ", "मोक्षदा"),
        ("Margashirsha", "Krishna", "Saphala", "ಸಫಲಾ", "सफला"),
        ("Pausha", "Krishna", "Shattila", "ಷಟ್ತಿಲಾ", "षट्तिला"),
        ("Magha", "Shukla", "Jaya", "ಜಯಾ", "जया"),
        ("Magha", "Krishna", "Vijaya", "ವಿಜಯಾ", "विजया"),
        ("Phalguni", "Shukla", "Amalaki", "ಆಮಲಕೀ", "आमलकी"),
        ("Phalguni", "Krishna", "Papamochani", "ಪಾಪಮೋಚನಿ", "पापमोचनी"),
    ]
    return [festival(f"{name} Ekadashi", masa=month, paksha=paksha, tithi="Ekadashi", ftype="fasting",
                     labels=(f"{name} Ekadashi", f"{kn} ಏಕಾದಶಿ", f"{sa} एकादशी"),
                     suppress_generic=["Ekadashi"])
            for month, paksha, name, kn, sa in rows]


def sankashti_labels(amanta_month, weekday):
    names = {
        "Chaitra": ("Vikata", "ವಿಕಟ", "विकट"),
        "Vaishakha": ("Ekadanta", "ಏಕದಂತ", "एकदन्त"),
        "Jyeshtha": ("Krishnapingala", "ಕೃಷ್ಣಪಿಂಗಲ", "कृष्णपिङ्गल"),
        "Ashadha": ("Gajanana", "ಗಜಾನನ", "गजानन"),
        "Shravana": ("Heramba", "ಹೇರಂಬ", "हेरम्ब"),
        "Bhadrapada": ("Vighnaraja", "ವಿಘ್ನರಾಜ", "विघ्नराज"),
        "Ashvina": ("Vakratunda", "ವಕ್ರತುಂಡ", "वक्रतुण्ड"),
        "Kartika": ("Ganadhipa", "ಗಣಾಧಿಪ", "गणाधिप"),
        "Margashirsha": ("Akhuratha", "ಅಖುರಥ", "अखुरथ"),
        "Pausha": ("Lambodara", "ಲಂಬೋದರ", "लम्बोदर"),
        "Magha": ("Dwijapriya", "ದ್ವಿಜಪ್ರಿಯ", "द्विजप्रिय"),
        "Phalguni": ("Bhalachandra", "ಭಾಲಚಂದ್ರ", "भालचन्द्र"),
    }
    name = ("Vibhuvana", "ವಿಭುವನ", "विभुवन") if amanta_month.startswith("Adhika ") else names.get(amanta_month)
    if name is None:
        return None
    english, kannada, sanskrit = name
    labels = (f"{english} Sankashti Chaturthi", f"{kannada} ಸಂಕಷ್ಟ ಚತುರ್ಥಿ", f"{sanskrit} सङ्कष्ट चतुर्थी")
    if weekday == "Tuesday":
        labels = (f"{labels[0]} / Angaraki", f"{labels[1]} / ಅಂಗಾರಕಿ", f"{labels[2]} / अङ्गारकी")
    return labels
