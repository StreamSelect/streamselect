"""What each genre is called in other languages.

A genre is stored under ONE name, the English one below. Its names in other
languages are aliases: a source that writes "Avontuur" or "Avventura" means
Adventure, so its titles go there. English is only the language the interface
happens to use; the first name listed for a language is the one to show when the
interface is offered in it.

Where these are read: a source's genre field, and the category of a movie or
series. Never a live channel's category, where "Religious" or "Kids" is something
a user excludes (``filter_utils.recognized_genre`` keeps its own list for those).

``filter_utils._GENRE_NORM`` and ``genre_words`` hold misspellings, format words
and strings naming two genres; a name in both places must mean the same genre
(``tests/test_genre_translations.py``). A word whose genre is unclear belongs in
neither: it stays as the source wrote it until the owner has decided.
"""

from __future__ import annotations

import unicodedata

from streamselect.core.genre_words import fold_text

#: language -> genre -> its names there, separated by ";", the usual one first.
NAMES: dict[str, dict[str, str]] = {
    "en": {
        "Christmas": "christmas", "Cooking": "cooking; cookery", "Motoring": "motoring",
        "Podcast": "podcast; podcasts", "Religious": "religious; religion",
        "Science & Technology": "science & technology; science and technology", "Short Film": "short film; short films",
        "Suspense": "suspense", "Travel": "travel",
    },
    "fr": {
        "Action": "action", "Adventure": "aventure; aventures", "Animation": "animation; dessin animé; dessins animés",
        "Biography": "biographie; biographique; biopic", "Christmas": "noël", "Comedy": "comédie; comédies",
        "Concerts": "concert; concerts", "Cooking": "cuisine", "Crime": "crime; policier; policiers",
        "Documentary": "documentaire; documentaires", "Drama": "drame; drames; dramatique",
        "Family": "familial; famille", "Fantasy": "fantastique; fantaisie", "Game Show": "jeu télévisé; jeux télévisés",
        "History": "histoire; historique", "Horror": "horreur; épouvante", "Kids": "enfants; jeunesse",
        "Music": "musique; musical", "Mystery": "mystère", "News": "actualités; actualité; journal télévisé",
        "Politics": "politique", "Reality": "téléréalité; télé-réalité", "Religious": "religieux; religion",
        "Romance": "romance; romantique", "Science Fiction": "science-fiction; science fiction",
        "Short Film": "court métrage; court-métrage; courts métrages", "Sports": "sport; sports",
        "Suspense": "suspense", "TV Movie": "téléfilm; téléfilms", "Travel": "voyage; voyages",
        "Thriller": "thriller", "War": "guerre", "Western": "western",
    },
    "es": {
        "Action": "acción", "Adventure": "aventura; aventuras", "Animation": "animación; dibujos animados",
        "Biography": "biografía; biográfico; biográfica", "Christmas": "navidad; navideñas", "Comedy": "comedia; comedias",
        "Concerts": "concierto; conciertos", "Cooking": "cocina", "Crime": "crimen; policíaco; policiaca; policíaca",
        "Documentary": "documental; documentales", "Drama": "drama; dramas; dramático",
        "Family": "familia; familiar", "Fantasy": "fantasía", "Game Show": "concurso; concursos",
        "History": "historia; histórico; histórica", "Horror": "terror", "Kids": "infantil; niños",
        "Music": "música; musical", "Mystery": "misterio", "News": "noticias; informativos",
        "Politics": "política", "Reality": "telerrealidad", "Religious": "religioso; religiosa; religión",
        "Romance": "romance; romántico; romántica", "Science & Technology": "ciencia y tecnología; ciencia tecnología",
        "Science Fiction": "ciencia ficción; ciencia-ficción", "Short Film": "cortometraje; cortometrajes",
        "Soap Opera": "telenovela; telenovelas", "Sports": "deportes; deporte", "Suspense": "suspense; suspenso",
        "TV Movie": "película de tv; película de televisión; telefilme", "Travel": "viajes",
        "Thriller": "thriller", "War": "bélica; bélico; guerra", "War & Politics": "guerra y política", "Western": "western",
    },
    "pt": {
        "Action": "ação; acção", "Action & Adventure": "ação e aventura", "Adventure": "aventura; aventuras",
        "Animation": "animação; desenhos animados", "Biography": "biografia; biográfico", "Christmas": "natal",
        "Comedy": "comédia; comédias", "Cooking": "culinária", "Crime": "crime; policial",
        "Documentary": "documentário; documentários", "Drama": "drama; dramas", "Family": "família",
        "Fantasy": "fantasia", "History": "história; histórico", "Horror": "terror", "Kids": "infantil; crianças",
        "Music": "música; musical", "Mystery": "mistério", "News": "notícias; jornalismo", "Politics": "política",
        "Religious": "religioso; religião", "Romance": "romance; romântico",
        "Science Fiction": "ficção científica; ficção-científica", "Short Film": "curta-metragem; curtas-metragens",
        "Soap Opera": "novela; novelas; telenovela", "Sports": "esportes; desporto; esporte", "Suspense": "suspense",
        "TV Movie": "cinema tv; telefilme; filme de tv", "Travel": "viagem; viagens", "Thriller": "thriller",
        "War": "guerra", "War & Politics": "guerra e política", "Western": "faroeste",
    },
    "it": {
        "Action": "azione", "Action & Adventure": "azione e avventura", "Adventure": "avventura; avventure",
        "Animation": "animazione; cartoni animati", "Biography": "biografia; biografico", "Christmas": "natale; natalizi",
        "Comedy": "commedia; commedie", "Concerts": "concerto; concerti", "Cooking": "cucina", "Crime": "crimine; poliziesco",
        "Documentary": "documentario; documentari", "Drama": "dramma; drammatico; drammi", "Family": "famiglia; familiare",
        "Fantasy": "fantastico; fantasia", "History": "storia; storico", "Horror": "orrore", "Kids": "bambini",
        "Music": "musica; musicale", "Mystery": "mistero", "News": "notizie; telegiornale", "Politics": "politica",
        "Religious": "religioso; religione", "Romance": "romantico; romantici; sentimentale",
        "Science Fiction": "fantascienza", "Short Film": "cortometraggio; cortometraggi", "Sports": "sport",
        "TV Movie": "televisione film; film tv; film per la tv", "Travel": "viaggi; viaggio", "Thriller": "thriller",
        "War": "guerra", "War & Politics": "guerra e politica", "Western": "western",
    },
    "de": {
        "Action": "action", "Adventure": "abenteuer; abenteuerfilm", "Animation": "zeichentrick; animationsfilm",
        "Biography": "biografie; biographie", "Christmas": "weihnachten; weihnachtsfilme", "Comedy": "komödie; komödien",
        "Concerts": "konzert; konzerte", "Cooking": "kochen; kochshow", "Crime": "krimi; krimis",
        "Documentary": "dokumentarfilm; dokumentation; dokumentarfilme; dokumentationen; doku; dokus",
        "Drama": "drama; dramen", "Family": "familie; familienfilm; familienfilme", "Game Show": "spielshow",
        "History": "historie; geschichte; historisch", "Horror": "horror; horrorfilm; horrorfilme",
        "Kids": "kinder; kinderfilm; kinderfilme", "Music": "musik", "News": "nachrichten", "Politics": "politik",
        "Religious": "religiös; religion", "Romance": "liebesfilm; liebesfilme; romantik; romanze",
        "Science Fiction": "science-fiction", "Short Film": "kurzfilm; kurzfilme", "Soap Opera": "seifenoper",
        "Sports": "sport", "Suspense": "spannung", "TV Movie": "tv-film; fernsehfilm; fernsehfilme",
        "Travel": "reisen; reise", "Thriller": "thriller", "War": "kriegsfilm; krieg; kriegsfilme",
        "War & Politics": "krieg & politik; krieg und politik", "Western": "western",
    },
    "nl": {
        "Action": "actie; actiefilm", "Action & Adventure": "actie & avontuur; actie en avontuur",
        "Adventure": "avontuur; avonturen", "Animation": "animatie; tekenfilm; tekenfilms",
        "Biography": "biografie; biografisch", "Christmas": "kerst; kerstfilms", "Comedy": "komedie; komedies",
        "Concerts": "concert; concerten", "Cooking": "koken; kookprogramma", "Crime": "misdaad",
        "Documentary": "documentaire; documentaires", "Drama": "drama", "Family": "familie; familiefilm; familiefilms",
        "Fantasy": "fantasie", "Game Show": "spelshow; spelprogramma", "History": "historisch; geschiedenis; historische",
        "Horror": "horror", "Kids": "kinderen; jeugd; kinderfilm; kinderfilms", "Music": "muziek; muzikaal",
        "Mystery": "mysterie", "News": "nieuws; actualiteiten", "Politics": "politiek", "Religious": "religieus; religie",
        "Romance": "romantiek; romantisch; romantische", "Science Fiction": "sciencefiction; science-fiction",
        "Short Film": "korte film; korte films", "Sports": "sport", "Suspense": "spanning",
        "TV Movie": "tv film; televisiefilm", "Travel": "reizen", "Thriller": "thriller", "War": "oorlog; oorlogsfilm",
        "War & Politics": "oorlog & politiek; oorlog en politiek", "Western": "western",
    },
    "sv": {
        "Action": "action", "Action & Adventure": "action & äventyr; action och äventyr", "Adventure": "äventyr",
        "Animation": "animerat; animerad; animering; tecknat", "Biography": "biografi; biografisk", "Christmas": "jul; julfilm",
        "Comedy": "komedi; komedier", "Cooking": "matlagning", "Crime": "kriminal; brott; deckare",
        "Documentary": "dokumentär; dokumentärer", "Drama": "drama", "Entertainment": "underhållning; nöje",
        "Family": "familj; familjefilm", "Fantasy": "fantasi", "Game Show": "frågesport", "History": "historia; historisk",
        "Horror": "skräck; skräckfilm", "Kids": "barn; barnfilm", "Music": "musik", "Mystery": "mysterium; mystik",
        "News": "nyheter", "Politics": "politik", "Religious": "religiös; religion", "Romance": "romantik; romantisk; romantiskt",
        "Short Film": "kortfilm; kortfilmer", "Sports": "sport", "Suspense": "spänning", "TV Movie": "tv-film",
        "Travel": "resor", "Thriller": "thriller", "War": "krig", "War & Politics": "krig & politik; krig och politik",
        "Western": "västern; western",
    },
    "da": {
        "Action": "action", "Action & Adventure": "action & eventyr; action og eventyr", "Adventure": "eventyr",
        "Animation": "tegnefilm; animeret", "Biography": "biografi", "Christmas": "jul; julefilm",
        "Comedy": "komedie; komedier", "Cooking": "madlavning", "Crime": "kriminalitet; krimi",
        "Documentary": "dokumentar; dokumentarfilm; dokumentarer", "Entertainment": "underholdning",
        "Family": "familie; familiefilm", "History": "historie; historisk", "Horror": "gyser; gysere",
        "Kids": "børn; børnefilm", "Music": "musik", "Mystery": "mysterium; mysterie", "News": "nyheder; nyhed",
        "Politics": "politik", "Religious": "religiøs", "Romance": "romantik; romantisk",
        "Short Film": "kortfilm", "Suspense": "spænding", "TV Movie": "tv film", "Travel": "rejser",
        "War": "krig", "War & Politics": "krig & politik; krig og politik",
    },
    "no": {
        "Action": "action", "Animation": "animasjon; tegnefilm", "Biography": "biografi", "Christmas": "jul; julefilmer",
        "Comedy": "komedie; komedier", "Cooking": "matlaging", "Crime": "kriminalitet; krim",
        "Documentary": "dokumentar; dokumentarer", "Entertainment": "underholdning", "Family": "familie; familiefilm",
        "Fantasy": "fantasi", "History": "historie; historisk", "Horror": "skrekk; grøsser", "Kids": "barn; barnefilm",
        "Music": "musikk", "Mystery": "mysterium", "News": "nyheter", "Politics": "politikk", "Religious": "religiøs",
        "Romance": "romantikk; romantisk", "Short Film": "kortfilm", "Suspense": "spenning", "TV Movie": "tv-film",
        "Travel": "reiser", "War": "krig", "War & Politics": "krig & politikk; krig og politikk",
    },
    "fi": {
        "Action": "toiminta", "Action & Adventure": "toiminta & seikkailu; toiminta ja seikkailu", "Adventure": "seikkailu",
        "Animation": "animaatio; piirretty; piirretyt", "Biography": "elämäkerta", "Christmas": "joulu; jouluelokuvat",
        "Comedy": "komedia; komediat", "Cooking": "ruoanlaitto", "Crime": "rikos", "Documentary": "dokumentti; dokumentit",
        "Drama": "draama", "Entertainment": "viihde", "Family": "perhe; koko perhe", "Fantasy": "fantasia",
        "History": "historia", "Horror": "kauhu", "Kids": "lapset; lasten", "Music": "musiikki", "Mystery": "mysteeri",
        "News": "uutiset", "Politics": "politiikka", "Reality": "tosi-tv", "Romance": "romantiikka; romanttinen",
        "Science Fiction": "tieteiselokuva", "Short Film": "lyhytelokuva", "Sports": "urheilu", "TV Movie": "tv-elokuva",
        "Travel": "matkailu", "Thriller": "jännitys; trilleri", "War": "sota", "War & Politics": "sota & politiikka",
        "Western": "länkkäri; lännenelokuva",
    },
    "pl": {
        "Action": "akcja", "Action & Adventure": "akcja i przygoda", "Adventure": "przygodowy; przygodowe; przygoda",
        "Animation": "animacja; animowany; kreskówka; kreskówki", "Biography": "biograficzny; biografia",
        "Christmas": "świąteczny; świąteczne", "Comedy": "komedia; komedie; komediowy", "Concerts": "koncert; koncerty",
        "Cooking": "kulinarny; kulinarne; gotowanie", "Crime": "kryminał; kryminalny; kryminały",
        "Documentary": "dokumentalny; dokumentalne; dokument", "Drama": "dramat; dramaty", "Entertainment": "rozrywka; rozrywkowy",
        "Family": "familijny; familijne; rodzinny", "Game Show": "teleturniej; teleturnieje", "History": "historyczny; historyczne",
        "Kids": "dla dzieci; dzieci; bajki", "Motoring": "motoryzacyjny; motoryzacyjny show; motoryzacja",
        "Music": "muzyczny; muzyka", "Mystery": "tajemnica", "News": "wiadomości", "Politics": "polityczny; polityka",
        "Religious": "religijny; religijne", "Romance": "romans; romantyczny; romantyczne",
        "Short Film": "krótkometrażowy; krótkometrażowe", "Soap Opera": "telenowela; telenowele", "Sports": "sportowy; sportowe",
        "TV Movie": "film tv; film telewizyjny", "Travel": "podróżniczy; podróżnicze", "Thriller": "dreszczowiec",
        "War": "wojenny; wojenne", "War & Politics": "wojna i polityka",
    },
    "cs": {
        "Action": "akční", "Action & Adventure": "akční a dobrodružný", "Adventure": "dobrodružný; dobrodružné",
        "Animation": "animovaný; animované", "Biography": "životopisný; životopisné", "Christmas": "vánoční",
        "Comedy": "komedie", "Crime": "krimi; kriminální", "Documentary": "dokumentární; dokumenty", "Drama": "drama",
        "Family": "rodinný; rodinné", "History": "historický; historické", "Kids": "dětský; dětské; pohádky; pohádka",
        "Music": "hudební; hudba", "Mystery": "mysteriózní; záhadný", "News": "zprávy", "Romance": "romantický; romantické",
        "Science Fiction": "vědeckofantastický", "Short Film": "krátkometrážní", "Sports": "sportovní",
        "TV Movie": "televizní film", "Travel": "cestopis; cestopisný", "War": "válečný; válečné",
        "War & Politics": "válka a politika",
    },
    "sk": {
        "Action": "akčný; akčné", "Adventure": "dobrodružný", "Animation": "animovaný; animované", "Christmas": "vianočné; vianočný",
        "Comedy": "komédia; komédie", "Documentary": "dokumentárny; dokumentárne", "Family": "rodinný", "History": "historický",
        "Kids": "detské; rozprávky; rozprávka", "Music": "hudobný", "Mystery": "mysteriózny", "News": "správy",
        "Romance": "romantický", "Sports": "športový", "TV Movie": "televízny film", "War": "vojnový",
    },
    "hu": {
        "Action": "akció", "Action & Adventure": "akció és kaland", "Adventure": "kaland", "Animation": "animációs; rajzfilm",
        "Biography": "életrajzi", "Christmas": "karácsonyi", "Comedy": "vígjáték; vígjátékok", "Crime": "bűnügyi; krimi",
        "Documentary": "dokumentum; dokumentumfilm", "Drama": "dráma; drámák", "Family": "családi", "History": "történelmi",
        "Kids": "gyerek; gyermek; mese; mesék", "Music": "zenei; zene", "Mystery": "rejtély; misztikus", "News": "hírek",
        "Politics": "politikai", "Romance": "romantikus", "Short Film": "rövidfilm", "TV Movie": "tv film",
        "War": "háborús", "War & Politics": "háború és politika",
    },
    "ro": {
        "Action": "acțiune; acţiune", "Action & Adventure": "acțiune & aventuri; acțiune și aventură", "Adventure": "aventuri; aventură",
        "Animation": "animație; animaţie; desene animate", "Biography": "biografic", "Christmas": "crăciun", "Comedy": "comedie; comedii",
        "Crime": "crimă; polițist", "Documentary": "documentar; documentare", "Drama": "dramă; drame", "Family": "familie",
        "Fantasy": "fantezie", "History": "istoric; istorie", "Horror": "groază", "Kids": "copii; pentru copii", "Music": "muzică; muzical",
        "Mystery": "mister", "News": "știri; ştiri", "Politics": "politică", "Religious": "religios", "Romance": "romantic; romantice; dragoste",
        "Short Film": "scurtmetraj", "TV Movie": "film tv", "War": "război; război", "War & Politics": "război & politică",
    },
    "hr": {      # Croatian, Bosnian and Serbian in Latin letters
        "Action": "akcija; akcijski; akcioni", "Action & Adventure": "akcija i avantura",
        "Adventure": "avantura; pustolovina; avanturistički; pustolovni", "Animation": "animacija; animirani; crtani; crtići",
        "Biography": "biografija; biografski", "Christmas": "božićni; božić", "Comedy": "komedija; komedije", "Cooking": "kulinarstvo; kuhanje",
        "Crime": "kriminalistički; kriminalistika; krimić; zločin", "Documentary": "dokumentarni; dokumentarac; dokumentarci", "Drama": "drama; drame",
        "Entertainment": "zabava; zabavni", "Family": "obiteljski; porodični", "Fantasy": "fantazija", "Game Show": "kviz",
        "History": "povijesni; istorijski; povijest; istorija", "Horror": "užas; strava", "Kids": "dječji; dečiji; djeca; deca",
        "Music": "glazba; muzika; glazbeni; muzički", "Mystery": "misterija; misterij", "News": "vijesti; vesti", "Politics": "politika; politički",
        "Religious": "vjerski; verski; religijski", "Romance": "romantika; romansa; romantični; ljubavni",
        "Science Fiction": "znanstvena fantastika; naučna fantastika", "Sci-Fi & Fantasy": "naučna fantastika i fantazija",
        "Short Film": "kratki film; kratkometražni", "Soap Opera": "sapunica; telenovela", "Sports": "sport; sportski",
        "TV Movie": "tv film; televizijski film", "Travel": "putovanja; putopis", "Thriller": "triler; trileri", "War": "ratni; rat",
        "War & Politics": "rat i politika", "Western": "vestern; kaubojski",
    },
    "sl": {
        "Action": "akcijski", "Adventure": "pustolovski", "Animation": "animirani; risanke; risanka", "Christmas": "božični",
        "Comedy": "komedija", "Crime": "kriminalni", "Documentary": "dokumentarni", "Family": "družinski", "History": "zgodovinski",
        "Kids": "otroški", "Music": "glasba; glasbeni", "News": "novice", "Romance": "romantični", "War": "vojni; vojna",
    },
    "sq": {
        "Action": "aksion", "Adventure": "aventurë", "Animation": "animacion; animuar", "Comedy": "komedi", "Crime": "krim",
        "Documentary": "dokumentar", "Drama": "dramë", "Family": "familjar; familje", "History": "histori; historik", "Kids": "fëmijë; për fëmijë",
        "Music": "muzikë", "News": "lajme", "Romance": "romancë; romantik", "War": "luftë",
    },
    "tr": {
        "Action": "aksiyon", "Action & Adventure": "aksiyon & macera; aksiyon ve macera", "Adventure": "macera", "Animation": "animasyon; çizgi film",
        "Biography": "biyografi", "Comedy": "komedi", "Cooking": "yemek", "Crime": "suç; polisiye", "Documentary": "belgesel; belgeseller",
        "Drama": "dram; drama", "Entertainment": "eğlence", "Family": "aile", "Fantasy": "fantastik; fantezi", "Game Show": "yarışma",
        "History": "tarih; tarihi", "Horror": "korku", "Kids": "çocuk; çocuklar", "Music": "müzik; müzikal", "Mystery": "gizem", "News": "haber; haberler",
        "Politics": "politika; siyaset", "Reality": "gerçeklik", "Religious": "dini", "Romance": "romantik; aşk",
        "Science Fiction": "bilim-kurgu; bilim kurgu; bilimkurgu", "Sci-Fi & Fantasy": "bilim kurgu & fantazi", "Short Film": "kısa film", "Sports": "spor",
        "TV Movie": "tv film", "Travel": "seyahat; gezi", "Thriller": "gerilim", "War": "savaş", "War & Politics": "savaş & politik", "Western": "vahşi batı; vahşibatı; kovboy",
    },
    "ru": {
        "Action": "боевик; боевики; экшен", "Action & Adventure": "боевик и приключения", "Adventure": "приключения; приключение",
        "Animation": "мультфильм; мультфильмы; анимация", "Anime": "аниме", "Biography": "биография", "Christmas": "рождественские",
        "Comedy": "комедия; комедии", "Cooking": "кулинария", "Crime": "криминал; детектив; детективы", "Documentary": "документальный; документальные",
        "Drama": "драма; драмы", "Family": "семейный; семейные", "Fantasy": "фэнтези", "History": "история; исторический; исторические",
        "Horror": "ужасы; ужас", "Kids": "детский; детские; детям", "Music": "музыка; музыкальный", "Mystery": "мистика", "News": "новости",
        "Politics": "политика", "Reality": "реалити-шоу; реалити", "Religious": "религия", "Romance": "мелодрама; мелодрамы; романтика",
        "Science Fiction": "фантастика; научная фантастика", "Sci-Fi & Fantasy": "нф и фэнтези", "Short Film": "короткометражка; короткометражный",
        "Soap Opera": "мыльная опера", "Sports": "спорт", "TV Movie": "телевизионный фильм", "Talk Show": "ток-шоу", "Travel": "путешествия",
        "Thriller": "триллер; триллеры", "War": "военный; военные", "War & Politics": "война и политика", "Western": "вестерн; вестерны",
    },
    "uk": {
        "Action": "бойовик; бойовики", "Adventure": "пригоди", "Animation": "мультфільм; мультфільми; анімація", "Biography": "біографія",
        "Comedy": "комедія; комедії", "Crime": "кримінал", "Documentary": "документальний; документальні", "Family": "сімейний; сімейні",
        "Fantasy": "фентезі", "History": "історія; історичний", "Horror": "жахи", "Kids": "дитячий; дитячі", "Music": "музика", "Mystery": "містика",
        "News": "новини", "Romance": "мелодрама", "Science Fiction": "фантастика; наукова фантастика", "Thriller": "трилер", "War": "військовий; воєнний",
    },
    "bg": {
        "Action": "екшън", "Action & Adventure": "екшън и приключения", "Adventure": "приключение; приключенски", "Animation": "анимация; анимационен",
        "Biography": "биографичен", "Christmas": "коледни; коледа", "Crime": "криминален; криминални", "Documentary": "документален; документални",
        "Family": "семеен; семейни", "Fantasy": "фентъзи", "History": "исторически", "Horror": "ужаси", "Mystery": "мистерия", "News": "новини",
        "Romance": "романс; романтичен", "Science Fiction": "научна фантастика; научна-фантастика", "Thriller": "трилър", "War": "военен", "Western": "уестърн",
    },
    "sr": {      # Serbian and Macedonian in Cyrillic
        "Action": "акција; акциони", "Adventure": "авантура", "Animation": "анимација; цртани", "Comedy": "комедија", "Crime": "крими; криминалистички",
        "Documentary": "документарни; документарен", "Family": "породични; семеен", "History": "историјски; историја", "Horror": "хорор",
        "Kids": "дечији; деца", "News": "вести", "Romance": "романтика; романса", "Thriller": "трилер", "War": "ратни",
    },
    "el": {
        "Action": "δράση; δράσης", "Action & Adventure": "δράση & περιπέτεια", "Adventure": "περιπέτεια; περιπέτειες", "Animation": "κινούμενα σχέδια",
        "Biography": "βιογραφία; βιογραφική", "Christmas": "χριστουγεννιάτικα", "Comedy": "κωμωδία; κωμωδίες", "Cooking": "μαγειρική",
        "Crime": "αστυνομική; έγκλημα; αστυνομικά", "Documentary": "ντοκιμαντέρ", "Drama": "δράμα; δραματική; δράματα", "Entertainment": "ψυχαγωγία",
        "Family": "οικογενειακή; οικογενειακές", "Fantasy": "φαντασίας", "Game Show": "τηλεπαιχνίδι; τηλεπαιχνίδια", "History": "ιστορική; ιστορία; ιστορικά",
        "Horror": "τρόμου; τρόμος", "Kids": "παιδικά; παιδική", "Music": "μουσική; μουσικά", "Mystery": "μυστηρίου; μυστήριο", "News": "ειδήσεις",
        "Politics": "πολιτική", "Religious": "θρησκευτικά", "Romance": "ρομαντική; ρομαντικές; ρομαντικά", "Science Fiction": "επιστημονική φαντασία; επιστημονικής φαντασίας",
        "Sports": "αθλητικά; αθλητισμός", "Travel": "ταξίδια; ταξιδιωτικά", "Thriller": "θρίλερ", "War": "πολεμική; πολεμικές", "Western": "γουέστερν",
    },
    "he": {
        "Action": "פעולה; אקשן", "Adventure": "הרפתקאות; הרפתקה", "Animation": "אנימציה", "Comedy": "קומדיה", "Crime": "פשע", "Documentary": "דוקומנטרי; תיעודי",
        "Drama": "דרמה", "Family": "משפחה", "Fantasy": "פנטזיה", "History": "היסטוריה", "Horror": "אימה", "Kids": "ילדים", "Music": "מוזיקה; מוסיקה",
        "Mystery": "מסתורין", "News": "חדשות", "Reality": "ריאליטי", "Romance": "רומנטי; רומנטיקה", "Science Fiction": "מדע בדיוני", "Sports": "ספורט",
        "Thriller": "מתח; מותחן", "War": "מלחמה", "Western": "מערבון",
    },
    "ar": {
        "Action": "أكشن; حركة", "Adventure": "مغامرات; مغامرة", "Animation": "رسوم متحركة; كرتون", "Anime": "أنمي", "Biography": "سيرة ذاتية",
        "Comedy": "كوميديا; كوميدي", "Cooking": "طبخ; الطبخ", "Crime": "جريمة", "Documentary": "وثائقي; وثائقيات", "Drama": "دراما", "Family": "عائلي",
        "Fantasy": "فانتازيا", "Game Show": "مسابقات", "History": "تاريخي; تاريخ", "Horror": "رعب", "Kids": "أطفال", "Music": "موسيقى; موسيقي", "Mystery": "غموض",
        "News": "أخبار", "Podcast": "بودكاست; البودكاست", "Politics": "سياسي", "Reality": "تلفزيون الواقع", "Religious": "ديني; دينية; برنامج ديني; برامج دينية",
        "Romance": "رومانسي; رومانسية", "Science Fiction": "خيال علمي", "Sports": "رياضة; رياضي", "Talk Show": "توك شو", "Travel": "سفر",
        "Thriller": "إثارة; تشويق", "War": "حرب; حربي", "Western": "ويسترن",
    },
    "fa": {
        "Action": "اکشن", "Adventure": "ماجراجویی", "Animation": "انیمیشن", "Comedy": "کمدی; طنز", "Cooking": "آشپزی", "Crime": "جنایی; پلیسی",
        "Documentary": "مستند", "Drama": "درام", "Family": "خانوادگی", "Fantasy": "فانتزی", "Game Show": "مسابقه; گیم شو; گیم‌شو", "History": "تاریخی",
        "Horror": "ترسناک", "Kids": "کودک; کودکان", "Music": "موزیکال; موسیقی", "Mystery": "معمایی; رازآلود", "Politics": "سیاسی", "Religious": "مذهبی",
        "Romance": "عاشقانه", "Science Fiction": "علمی تخیلی; علمی-تخیلی", "Sports": "ورزشی", "Talk Show": "تاک شو", "Thriller": "هیجانی; هیجان انگیز", "War": "جنگی",
    },
}

#: A genre that counts as another one too (owner, 2026-12-29): kept apart from
#: Thriller, but found under it as well.
ALSO: dict[str, str] = {"Suspense": "Thriller"}


def _plain(name: str) -> str:
    """*name* without its accents: categories are often written "ACCION", "VAHSIBATI"."""
    letters = unicodedata.normalize("NFD", name.replace("ł", "l").replace("ı", "i"))
    return "".join(c for c in letters if not unicodedata.combining(c))


def _build() -> dict[str, str]:
    exact = {fold_text(name): genre for names in NAMES.values() for genre, listed in names.items()
             for name in listed.split(";")}
    return {**{_plain(name): genre for name, genre in exact.items()}, **exact}


#: Every name above, in comparable form (:func:`fold_text`), to its genre.
TRANSLATED: dict[str, str] = _build()

#: The genres that have a name here, for the callers that ask "is this one of ours?".
TRANSLATED_GENRES: frozenset[str] = frozenset(TRANSLATED.values())


def translated_genre(name: str) -> str | None:
    """The genre *name* is a name of, in any language, or None."""
    return TRANSLATED.get(fold_text(name))


def with_also(genres: list[str]) -> list[str]:
    """*genres*, each followed by the genre it counts as too."""
    return list(dict.fromkeys(g for genre in genres for g in (genre, ALSO.get(genre)) if g))
