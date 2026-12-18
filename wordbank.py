"""Avalon's own word bank (hand-written, no third-party list) for Scramble and WordSeek answers.

Everyday English words in three tiers (4–10 letters). Every word here is also accepted as a valid
guess (wordlists.dictionary() includes the bank). Proper nouns are never included.
"""
import functools

EASY = """
able acid aged also area army away baby back ball band bank base bath bear beat been bell belt
best bike bill bird blow blue boat body bone book boot born boss both bowl bread brief burn
busy cake call calm came camp card care case cash cast cell chat chip city clay club coal coat
code cold come cook cool copy corn cost crew crop dark data date dawn deal dear debt deep desk
diet dirt dish door down draw drew drop drum duck dust duty each earn ease east easy edge else
even ever exit face fact fair fall farm fast fate fear feed feel feet fell felt file fill film
find fine fire firm fish five flag flat flow food foot form fort four free from fuel full fund
gain game gate gave gift girl give glad goal goes gold golf gone good gray grew grow hair half
hall hand hang hard harm hate have head hear heat held help here hero hide high hill hint hire
hold hole holy home hope horn host hour huge hung hunt idea inch iron item jazz join joke jump
jury just keen keep kept kick kind king knee knew know lack lady laid lake lamp land lane last
late lazy lead leaf lean left lend less life lift like line link lion list live load loan lock
long look lord lose loss lost loud love luck made mail main make male many mark mass meal mean
meat meet menu mild milk mill mind mine miss mode mood moon more most move much must name navy
near neck need news next nice nine none nose note okay once only open oven over pace pack page
paid pain pair palm park part pass past path peak pick pile pine pink pipe plan play plot plus
poem poet pole pool poor port post pour pray pull pure push quit race rail rain rank rare rate
read real rely rent rest rice rich ride ring rise risk road rock role roll roof room root rope
rose rule rush safe sail sake salt same sand save seat seed seek seem seen self sell send sent
ship shoe shop shot show shut sick side sign silk sing sink site size skin slip slow snow soft
soil sold sole some song soon sort soul spin spot star stay step stop such suit sure swim tail
take tale talk tall tank tape task team tear tell tend term test text than that them then they
thin this tide tidy till time tiny tone took tool tour town tree trip true tune turn twin type
unit upon used user vast very view vote wage wait wake walk wall want warm wash wave weak wear
week well went were west what when wide wife wild will wind wine wing wire wise wish with wolf
wood wool word wore work yard yarn year yell your zero zone
bigger bolder braver calmer colder darker deeper easier faster fewer finer harder higher kinder larger later
longer louder lower nicer older poorer quieter richer safer sharper shorter slower smaller softer stronger
sweeter taller thinner warmer weaker wider wiser younger
about above actor adapt adult after again agree ahead alarm album alert alike alive allow alone
along amber angel anger angle angry apple apply arena argue arise armor arrow aside asset avoid
awake award aware badge basic beach begin being below bench birth black blade blame blank blend
bless blind block bloom board boast bonus brain brave bread break brick bride brief bring broad
brown brush build bunch burst cabin cable camel candy carry catch cause chain chair chalk charm
chart chase cheap check cheek cheer chess chest chief child chill choir civil claim class clean
clear clerk click cliff climb clock close cloth cloud coach coast color coral couch count court
cover craft crane crash cream crime crisp cross crowd crown cruel crush curve cycle daily dance
death delay depth diary dirty doubt dozen draft drama dream dress drink drive eager eagle early
earth eight elbow elder empty enemy enjoy enter entry equal error essay event every exact exist
extra faint faith false fancy feast fence fever field fifth fifty fight final flame flash fleet
flesh float flock flood floor flour fluid focus force forth forty found frame fresh front frost
fruit funny ghost giant glass globe glory glove grace grade grain grand grant grape grass grave
great green greet grief group guard guess guest guide habit happy harsh heart heavy hello hobby
honey horse hotel house human humor hurry ideal image index inner input issue ivory jelly jewel
joint judge juice knife knock label labor large laser later laugh layer learn least leave lemon
level light limit linen liver local lodge logic loose lover lower loyal lucky lunch magic major
maker maple march match mayor medal media mercy merry metal might minor mixed model money month
moral motor mount mouse mouth movie music naked nerve never night noble noise north novel nurse
ocean offer often olive onion opera orbit order organ other outer owner paint panel paper party
pasta patch peace peach pearl penny phase phone photo piano piece pilot pitch place plain plane
plant plate point polar porch pound power press price pride prime print prize proof proud prove
pulse punch pupil queen quick quiet quite radio raise range rapid ratio reach ready realm relax
reply rider ridge right river roast robin robot rocky round route royal rural salad sauce scale
scene scent scope score scout sense serve seven shade shake shall shape share sharp sheep sheet
shelf shell shift shine shirt shock shore short shout sight silly skill skirt sleep slice slide
smart smell smile smoke snake solid solve sound south space spare speak speed spell spend spice
spoon sport staff stage stair stamp stand start steam steel stick still stone storm story stove
straw strip study style sugar sunny super sweet swift sword table taste teach teeth thank theme
thick thief thing think third thumb tiger toast today topic total touch tough tower track trade
trail train treat trend trial tribe trick truck truly trust truth twice uncle under union unity
until upper upset urban usual valid value video visit vital vivid voice waste watch water wheat
wheel where which while white whole woman world worry worth write wrong young youth
"""

MEDIUM = """
absent accept access across action active actual advice afford afraid agency agenda almost
amount animal annual answer anyone anyway appeal appear arrive artist aspect assist assume
attach attack attend august autumn avenue backup barely basket battle beauty become before
behave behind belong beside better beyond bitter border borrow bottle bottom bounce branch
breath breeze bridge bright broken bubble bucket budget bullet bundle burden butter button
camera candle canvas carbon career carpet castle casual center chance change charge cheese
choice choose circle client closer coffee collar column combat comedy coming commit common
cookie copper corner cotton county couple course cousin create credit crisis custom damage
dancer danger debate decade decent decide defeat defend degree demand depend desert design
desire detail device dinner direct divide doctor dollar domain double dragon drawer driver
during easily editor effect effort eighth either eleven emerge empire employ enable ending
energy engine enough ensure entire escape estate except expand expect expert export extend
fabric factor fairly family famous farmer father fellow figure filter finger finish flight
flower follow forest forget formal format former foster fourth freeze friend frozen future
galaxy garage garden gather gentle giving glance global golden govern ground growth guitar
handle happen harbor hardly health heaven height hidden holder honest horror hunger hunter
ignore impact import income indeed infant inform injury insect inside insist intend invest
island itself jacket jersey jungle junior kidney kindly kitten ladder launch lawyer leader
league legend lesson letter likely liquid listen little living lovely making manage manner
marble margin market master matter meadow medium member memory mental merely method middle
minute mirror mobile modern moment monkey mother motion murder museum mutual myself narrow
nation nature nearby nearly needle nobody normal notice number object obtain office online
option orange origin output oxygen palace parade parent parrot partly patrol pencil people
pepper period permit person phrase pickle pillow planet player please pledge plenty pocket
poetry police policy polish potato powder praise prayer prefer pretty prince prison profit
prompt proper public puppet purple puzzle rabbit racing rarely rather reader really reason
recall recent record reduce reform region relief remain remote remove repair repeat report
rescue resort result retail retire return reveal review reward rhythm ribbon rocket runner
sacred saddle safety sailor salmon sample school screen search season second secret select
seller senior series settle shadow shield shower signal silent silver simple singer single
sister sketch smooth soccer social socket sorrow source speech spirit spread spring square
stable statue steady stolen strain stream street stress strict strike string strong studio
submit sudden summer summit supply surely survey switch symbol system talent target temple
tender tennis thanks theory thirty thread threat throat ticket timber tissue toward travel
treaty trophy tunnel turtle twelve twenty unique unless update useful valley velvet vendor
vessel victim violin virtue vision visual volume voyage wallet walnut wander warmth wealth
weapon weekly weight window winner winter wisdom within wonder wooden worker writer yellow
ability absence academy account accused achieve acquire address advance adviser against
airline airport alcohol already amazing ancient another anxiety anybody anymore applied
arrange arrival article attempt attract average balance balloon bargain battery bedroom
believe beneath benefit between bicycle billion biology blanket blessed brother builder
cabinet calcium caption capture careful carrier catalog ceiling central century certain
chamber channel chapter charity chicken chimney circuit citizen classic climate clothes
coastal collect college comfort command comment company compare compass complex concept
concern concert conduct confirm connect consent consist contact contain content contest
context control convert cooking correct cottage council counter country courage cowboy
crystal culture curious current curtain cushion customer dancing dealing decline default
defense deliver density deposit derived deserve desktop despite dessert destroy develop
diamond digital dignity disease display distant diverse dolphin drawing driving dynamic
eastern economy edition elderly element emotion emperor enhance enjoyed episode equally
evening exactly examine example excited exhibit explain explore express extreme factory
failure fashion feather feature federal feeling fiction fifteen finally finance fishing
fitness foreign forever formula fortune forward founder freedom further gallery general
genuine gesture glitter gorilla gradual grammar graphic greatly grocery growing harmony
harvest heading healthy hearing heavily helpful heritage herself highway himself history
holiday horizon housing however hundred hunting husband illegal imagine improve include
initial insight inspire install instant instead intense invited jewelry journal journey
justice kitchen landing largely laundry lawsuit leading learned leather lecture library
license limited literal lobster logical machine manager mansion massive maximum meaning
measure medical meeting mention message million mineral minimum miracle missing mission
mistake mixture monitor monster morning musical mystery natural neither nervous network
neutral nothing nowhere nuclear numeral obvious offense officer opinion optical organic
outdoor outside overall package painter painful parking partner passage passion patient
pattern payment penalty pension perfect perform perhaps picture pioneer plastic pleased
popular portion poverty precise predict premier prepare present prevent primary printer
privacy private problem process produce product program project promise protect protein
provide publish purpose pyramid quality quarter radical railway rainbow reading reality
receipt receive recover reflect regular related release remains removal replace request
require reserve resolve respect respond restore retreat revenue roughly routine running
sadness satisfy scholar science section segment serious service session setting seventy
several shelter sheriff shortly silence similar sixteen society soldier somehow someone
speaker special sponsor station stomach storage strange stretch student subject success
suggest summary support supreme surface surgery survive suspect sustain teacher tension
terrain theater therapy thirsty thought through tonight totally tourist towards traffic
tragedy trainer transit trouble trumpet typical uniform unknown unusual upgrade usually
utility variety vehicle venture version veteran village vintage virtual visible visitor
volcano waiting walking warning wealthy weather website wedding weekend welcome welfare
western whisper whoever willing winning without witness worried writing written
"""

HARD = """
absolute academic accident accurate activity actually addition adequate advanced
adventure aircraft alphabet although altitude ambition analysis announce anything anywhere
apparent approach approval argument assembly athletic attitude audience authentic
autograph backpack baseball bathroom beautiful becoming bedtime birthday blizzard blueberry
boundary bracelet brightly broccoli brochure building bulletin business butterfly calendar
campaign capacity cardinal carefully carnival category ceremony champion chemical children
chocolate cinnamon civilian classroom clothing collapse colorful combined comeback commerce
complete computer concrete conflict congress consider constant consumer continue contract
contrast convince corridor coverage creation creative creature criminal critical crossing
cucumber cultural currency customer darkness daughter daylight deadline decision decorate
delicate delivery democracy designer detailed diagnose dialogue diameter different dinosaur
direction directly director disaster discount discover distance distinct district division
document domestic dominant doorbell dramatic dreaming duration dwelling earnings educated
election electric elephant elevator emergency emission emotional emphasis employee
encourage endless engineer enormous entrance envelope equation equipment estimate evaluate
evidence exchange exciting exercise existing expected expedition expensive explorer
exposure external facility familiar fantastic favorite festival fireworks flagship
flexible floating football forecast forehead fortress fountain fragrance freezing frequent
friendly frontier gardener generate generous genetics geometry glorious goldfish
gradually grateful greeting guardian guidance handsome happened happiness hardware
headline heritage historic homework horrible hospital humanity hurricane identity
imperial incident increase indicate industry infinity informal innocent insecure
interest interior internal internet interval intimate invisible involved irrigate
judgment keyboard kindness landmark language laughter lavender learning lemonade
leverage lifetime likewise listener literary location magazine magnetic majority
marathon marriage material medicine memorial merchant midnight military minister
moderate molecule momentum mosquito mountain movement multiple mushroom navigate
negative neighbor nightmare notebook numerous observer obstacle occasion official
operator opponent opposite optimism ordinary organize original outbreak overcome
painting pancake parallel passport patience peaceful pedestrian peninsula perceive
personal persuade physical pineapple platform pleasant pleasure politics portrait position
positive possible powerful practice precious pregnant presence preserve pressure previous
princess priority probably producer profound progress property proposal prospect
protocol provider province purchase question railroad reaction recovery reduction
register relation relative relevant reliable religion remember reminder renewable
research resident resource response restless revision romantic sandwich satisfied
scenario schedule seashell security sentence separate sequence shoulder sidewalk
skeleton snowball software solution somebody southern specific spectrum sporting
squirrel standard starfish starlight steadily strategy strength struggle stunning
suitcase sunflower sunshine supplier surprise surround survival sweater symphony
teaspoon teenager telephone telescope template terrible thankful theater thinking
thousand thriller together tomorrow tortoise township tradition training treasure
triangle tropical umbrella universe vacation valuable variable vertical vineyard
violence volleyball warranty watering whatever wherever whispered wildlife windmill
wireless wishbone wonderful workshop yourself
"""


@functools.lru_cache(maxsize=1)
def tiers() -> dict[str, list[str]]:
    out = {}
    for name, block in (("easy", EASY), ("medium", MEDIUM), ("hard", HARD)):
        seen, words = set(), []
        for w in block.split():
            w = w.lower()
            if w.isalpha() and 4 <= len(w) <= 10 and w not in seen:
                seen.add(w)
                words.append(w)
        out[name] = words
    return out
